"""Where a tool's delta actually lands — the room, or the node's own container.

Design note §5: the assistant is **not** integrated inside EMStudio. It is
another client of the shared room on the Field Computing Node, exactly like
EMStudio and EMtools. It writes units and photos to the shared graph; EMStudio
joins the same room and sees them appear. **Convergence on the graph, not
coupling** — and the difference matters, because a coupling would mean the field
assistant could only work when the desk application is running.

Two implementations of one seam, and which one is used is a property of the
excavation rather than a setting somebody chose:

* **`RoomWriter`** — there is an StratiGraph Server on the node. The delta goes onto the
  wire as CRDT operations, and EMStudio sees the unit appear while the person
  who spoke it is still holding the trowel;
* **`LocalWriter`** — there is no room (a trench with no network, a node not yet
  started). The delta goes into the node's own container, and syncs later. This
  is not a degraded mode: offline-first means the field case is the base case,
  and the room is what adds reach.

Both answer the same three questions a tool asks — *does this unit exist*, *what
study is this*, *what does the graph say* — so a tool never learns which one it
is talking to.

**Nothing here decides anything about stratigraphy.** The delta arrives built by
the tools (which asked s3Dgraphy); this puts it somewhere and reads it back.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Tuple

from .bridge import Bridge, bridge_for
from .contract import GraphDelta
from .nomi import container_path, stratifield
from .spool import Spool, spool_from_env
from .session import RoomSession, SessionClosed, SessionRefused

log = logging.getLogger("stratigraph.writer")

#: The wire version this client speaks (ADR-002 / WIRE 2). Stated here rather
#: than imported: StratiField does not depend on StratiGraph Server's package, and
#: a mismatch is answered by the relay with a sentence naming both numbers.
WIRE = 2


class RoomRefused(RuntimeError):
    """The room said no — a role that may not write, a stale operation, a wire
    it does not speak.

    Its own exception, and NOT the same thing as an unreachable node: a refusal
    is the room applying a rule correctly, and quietly writing the delta to the
    local container instead would hide that rule and produce two copies of a
    study that disagree. Unreachable falls back; refused is raised.
    """


class AccessRefused(RoomRefused):
    """La stanza ha detto di no **a questa persona** — un ruolo in sola lettura,
    un accesso revocato, una firma che non vale più (4401/4403, 401/403).

    Distinta da un'operazione rifiutata perché `stale`, che riguarda il VALORE e
    non chi scrive: quella è il merge che funziona, questa è una frase che la
    persona deve leggere, e una coda che deve restare dov'è invece di sembrare
    consegnata. Dal 25 ottobre il browser la riconosce (`Answer.refused`).
    """


class BytesFirst(RuntimeError):
    """C'è una foto che non ha ancora raggiunto lo store condiviso.

    Non è un guasto e non è un rifiuto della stanza: è **l'ordine**. Un'
    operazione che cita dei byte non deve partire prima dei byte, altrimenti
    ogni presente vede un riferimento a un oggetto che non esiste. Sale come
    un'eccezione perché `apply` sa già cosa fare con una consegna che non passa
    — la mette sul ponte e la tiene nel container locale — e questa è
    esattamente la cosa giusta da fare anche qui.
    """


#: The fields a CRDT operation can address, MEASURED rather than assumed:
#: `s3dgraphy.crdt.apply_op_to_section` refuses anything that is not `name`,
#: `description`, or a `data.` path —
#:
#:     if not name or (name != "name" and name != "description"
#:                     and not name.startswith("data.")):
#:         return OpResult(False, f"'{name}' is not an addressable field")
#:
#: so a writer that sent `sito` instead of `data.sito` would collect a refusal
#: per field and report a successful save. The prefixing happens in ONE place
#: (`addressable`) for that reason.
_DIRECT_FIELDS = ("name", "description")
_DATA_PREFIX = "data."


def addressable(name: str) -> str:
    """A field name as an operation must spell it.

    **Not the road of a scheda any more (2026-10-19).** A scheda's boxes go
    through the recipe (`app/operazioni.py`), which spells its own fields —
    `description`, `data.scheda`, `data.authorship.<box>`. This stays for
    `update`, which `validate_field` uses for the authorship marks: metadata
    ABOUT a box, never the box's value.

    `descrizione` → `data.descrizione`; `description` → `description`. Not a
    convenience: the CRDT's own refusal list is the authority, and a second
    spelling of it somewhere else would be a rule that agrees today.
    """
    clean = str(name or "").strip()
    if not clean:
        raise ValueError("a field with no name cannot be addressed")
    if clean in _DIRECT_FIELDS or clean.startswith(_DATA_PREFIX):
        return clean
    return f"{_DATA_PREFIX}{clean}"


#: The room door's default batch (`stratigraph-server` `OPS_BATCH_MAX`).
OPS_BATCH_DEFAULT = 1000


class BatchTooLarge(RuntimeError):
    """The door said 413 and named its limit: send smaller, same order."""

    def __init__(self, limit: int) -> None:
        super().__init__(f"the room accepts {limit} operations per request")
        self.limit = limit


def _said(raw: str) -> str:
    """La frase di una risposta d'errore, non il suo JSON: FastAPI risponde
    `{"detail": "…"}`, e una persona deve leggere i puntini, non le graffe."""
    try:
        detail = json.loads(raw).get("detail")
        return str(detail) if detail else raw
    except Exception:                                  # noqa: BLE001
        return raw


def _declared_batch(detail: str) -> Optional[int]:
    """The number in «…and this node accepts N.» — the door's own words."""
    import re

    found = re.search(r"accepts (\d+)", detail or "")
    return int(found.group(1)) if found else None


class FieldRefused(RuntimeError):
    """An `update_field` the room would not apply — and which one, and why.

    Separate from `RoomRefused` because the two need different answers: a role
    that may not write is about the person, a field the room refused is about
    one value. `outcomes` carries them per field so a form can mark the boxes
    that did not land instead of showing one red banner over a page.
    """

    def __init__(self, message: str, outcomes: List[Dict[str, Any]]) -> None:
        super().__init__(message)
        self.outcomes = outcomes


def _now() -> str:
    """The instant a field write claims. From s3Dgraphy, like everything else.

    MEASURED, and it is why this function exists at all:

        def op_clock(op):
            return Clock(ts=(str(op["ts"]) if op.get("ts") else None), …)

    **An operation with no `ts` carries a clock with no timestamp**, and a
    clock with no timestamp LOSES against any stamped state. The first version
    of `update` left it out and every single field came back `stale` against a
    unit created two lines earlier — a save that reported success and wrote
    nothing. It is the contract's own rule seen from the writing side: if you
    write a field, stamp it.
    """
    from s3dgraphy.editorial import now_iso
    return now_iso()


def section_after(section: Dict[str, Any], ops: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Una COPIA della sezione con le operazioni applicate, per leggere come
    sarebbe (`app/firma.py`): il CRDT si invoca da qui e da nessun altro posto,
    e le operazioni non si toccano (la libreria stampa i nodi che riceve)."""
    import copy

    from s3dgraphy.crdt import apply_op_to_section

    after = copy.deepcopy(section)
    for op in ops:
        apply_op_to_section(after, copy.deepcopy(op))
    return after


def _op_now() -> str:
    """L'orologio di un'OPERAZIONE, al millisecondo (s3Dgraphy, E.D. 12 ottobre
    2026): due mani nello stesso secondo — una parola e poi il suo concetto,
    una traduzione e poi la sua verifica — si ordinano per l'istante e non per
    il valore. Al secondo, il 6 novembre 2026, la correzione fatta subito dopo
    perdeva («tie-value») e la scheda diceva «erano già così». I timbri
    editoriali (`created_at`) restano al secondo: `_now()`."""
    try:
        from s3dgraphy.editorial import now_op_iso
    except ImportError:                      # una s3Dgraphy di prima del 12/10
        return _now()
    return now_op_iso()


def _absent(outcomes: List[Dict[str, Any]]) -> bool:
    """Did the room (or the container) say the node is not here?"""
    return any(not o["applied"] and "is not here" in str(o.get("reason") or "")
               for o in outcomes)


def _raise_if_absent(node_id: str, outcomes: List[Dict[str, Any]]) -> None:
    """«node '…' is not here» is not a failure to report quietly.

    It means somebody is correcting a unit that does not exist — a mistyped
    number, or a form opened against a study it does not belong to — and the
    honest answer is a refusal, not a save that wrote nothing. Read from the
    CRDT's own `reason` string rather than pre-checked, so a unit removed
    between the check and the write is caught too.

    A `stale` or `idempotent` field is NOT this: those are the merge working,
    and they come back in the outcomes for the form to show.
    """
    if _absent(outcomes):
        raise FieldRefused(
            f"L'unità «{node_id}» non è in questo grafo: non posso aggiornare "
            f"una scheda che non esiste. Creala prima.", outcomes)


def outcome_of(op: Dict[str, Any], applied: bool, reason: Any,
               fields: Any = None) -> Dict[str, Any]:
    """One operation's answer, in ONE shape for the three transports.

    A MERGE NEEDS READING. `add_node` on an id that is there answers
    `applied: True, merged` whether it changed anything or not, and with the
    fields the clocks had to decide: when every one of them was won by the
    state already there (`winner.side == "mine"`), the operation arrived
    OLDER than what somebody else wrote — which is `stale`, said as such, not
    a success. No decided field at all is «it was already so».
    """
    reason = str(reason or "")
    changed = bool(applied)
    # `fields=None`: the transport did not say (the relay's `op_result` carries
    # no merge detail). Unknown is not «unchanged»: the plan's own `noop`
    # (decided against the state it read) is what tells the two apart there.
    if applied and reason == "merged" and fields is not None:
        sides = [((f.get("winner") if isinstance(f, dict) else f.winner) or {}).get("side")
                 for f in (fields or [])]
        if not sides:
            changed = False
        elif all(side == "mine" for side in sides):
            changed, reason = False, "stale"
    return {"op": op.get("op"),
            "id": op.get("id") or op.get("node_id"),
            "field": op.get("field"),
            "applied": bool(applied), "reason": reason,
            "changed": changed}


def active_section(doc: Dict[str, Any]) -> Dict[str, Any]:
    """The active graph of a container (`{graphs: {…}, active_graph_id}`)."""
    graphs = (doc or {}).get("graphs") or {}
    key = (doc or {}).get("active_graph_id") or next(iter(graphs), None)
    return graphs.get(key) or {"nodes": [], "edges": []}


class GraphWriter(Protocol):
    def apply(self, delta: GraphDelta) -> None: ...
    #: THE SECOND VERB OF THE SAME SEAM, and why it has to exist.
    #:
    #: `apply` puts NODES and EDGES somewhere: it is the shape
    #: `s3dgraphy.contract.core.Delta` can express (`nodes`, `edges`, `author`,
    #: `process`, `volatile` — measured, there is no room for a field write).
    #: An UPDATE is not a set of nodes, it is a set of field writes with their
    #: own clocks, and the difference is not cosmetic: `add_node` on an id that
    #: is not there CREATES it, while `update_field` refuses with
    #: «node '…' is not here». That refusal is the whole distinction between
    #: correcting a unit and inventing one.
    #:
    #: So the seam grew a verb rather than the delta growing a field: the
    #: `Delta` is the SHARED contract's and changing it is another repository's
    #: decision (reported in tonight's end-of, not taken here), while
    #: `GraphWriter` is this file's own protocol.
    #:
    #: NOT a second road to the graph: both verbs are on this one seam, both are
    #: implemented by both writers, and nothing else in `app/` opens a socket.
    def update(self, node_id: str, fields: Dict[str, Any], *,
               author: Optional[str],
               process: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]: ...
    #: THE THIRD VERB, and since 2026-10-19 the one a scheda uses: A LIST OF
    #: OPERATIONS, already built (`app/operazioni.py`), delivered as they are.
    #: The two above are kept for what is not a scheda (a photo, a D7, the
    #: authorship marks of a validation), and they are the same five
    #: operations underneath. One list, three transports — seated on the
    #: socket, correspondent through the bridge and the room's REST door, or
    #: the local container — and no `if` for the transport in whoever built it.
    def send(self, ops: List[Dict[str, Any]], *,
             author: Optional[str]) -> List[Dict[str, Any]]: ...
    #: THE STATE A RECIPE RESOLVES AGAINST: the active graph section, read.
    #: The generator finds the other unit of a relation, a place, an author in
    #: here before minting one.
    def section(self) -> Dict[str, Any]: ...
    def has_node(self, node_id: str) -> bool: ...
    #: THE READING VERB. Validating a field has to know how the value arrived
    #: — a validation that did not read the previous authorship would erase
    #: the memory that a model had proposed it. `has_node` answers «is it
    #: there»; this answers «what does it say».
    def node(self, node_id: str) -> Optional[Dict[str, Any]]: ...
    def study_name(self) -> Optional[str]: ...
    def count_units(self) -> int: ...
    def answer(self, question: str) -> str: ...


def _is_unit(node: Dict[str, Any]) -> bool:
    """UN'UNITÀ STRATIGRAFICA, con i tipi del datamodel di s3Dgraphy
    (`app/unita.py`, 14 novembre). Prima era una tupla di prefissi scritta qui,
    che prendeva per unità i nodi di continuità (`BR`) e gli eventi (`SE`), e
    i documenti importati come US (`1.DOC4001`)."""
    from .unita import is_unit

    return is_unit(node)


class Units(list):
    """L'elenco delle unità, e accanto ciò che è RIMASTO FUORI (14 novembre):
    i nodi di tipo unità che il nome dice essere altro (`unita.left_out`),
    contati per classe del datamodel. Una lista come prima per chi la legge
    come lista; `left_out` per l'elenco, che lo dice una volta."""

    left_out: Dict[str, int]


def units_of(document: Dict[str, Any]) -> List[Dict[str, Any]]:
    """LE SCHEDE DI UN DOCUMENTO — cioè le unità che ci sono già.

    Una sola funzione per i due scrivani: la forma di un'unità è una sola, e due
    copie sarebbero due risposte il giorno che qualcuno ne tocca una.

    **Dal 19 ottobre un'unità REGISTRA con quale scheda è stata compilata**
    (`data.scheda = {template, version, digest}`, audit B5b), e qui lo si dice
    (`scheda`): riaprirla con la definizione giusta non è più un'indovinello.
    Un'unità che nessuna scheda ha compilato (dettata, importata) torna senza,
    e quale standard riaprirla lo decide ancora chi la riapre. Uno STUB — una
    unità che esiste solo perché un rapporto la nomina — si dice (`stub`).

    I CAMPI SCRITTI non sono più le chiavi di `data` (una casella è un nodo,
    un arco, `description`): sono i marcatori di chi li ha composti
    (`authorship.<casella>`), che il generatore scrive per ogni casella che
    tocca, più ciò che un'unità vecchia porta ancora in `data`.
    """
    from .conversazione import is_message
    from .autori import Autori, ai_boxes
    from .unita import origin_of, to_refine, words

    fuori: List[Dict[str, Any]] = []
    for section in (document.get("graphs") or {}).values():
        #: i nomi dei nodi della sezione, per dire l'AREA di un'unità dal suo
        #: puntatore per ruolo (`scheda_links.area`) e non dall'arco: lo stesso
        #: arco `is_in_location` porta località, area e saggio.
        nomi = {str(n.get("id")): str(n.get("name") or "")
                for n in section.get("nodes") or []}
        livelli = {str(n.get("id")): str((n.get("data") or {}).get("level") or "")
                   for n in section.get("nodes") or []
                   if n.get("node_type") == "LocationNodeGroup"}
        #: tutti i nodi e gli archi della sezione, per l'AREA di un'unità
        #: (`tools.area_of_unit`)
        nodi = {str(n.get("id")): n for n in section.get("nodes") or []}
        archi = list(section.get("edges") or [])
        #: chi ha scritto, nelle due forme (`app/autori.py`): la forma nuova è
        #: `has_author` sul nodo, la vecchia `authorship.<casella>` nei dati
        autori = Autori(section)
        #: le caselle che le proprietà di ogni unità dicono scritte
        #: (`data.scheda.field`): dove la forma nuova non ha più
        #: `authorship.<casella>`, le caselle si contano da qui
        caselle: Dict[str, set] = {}
        for e in archi:
            if e.get("edge_type") == "has_property":
                mark = (nodi.get(str(e.get("target"))) or {}).get("data") or {}
                field = (mark.get("scheda") or {}).get("field") \
                    if isinstance(mark.get("scheda"), dict) else None
                if field:
                    caselle.setdefault(str(e.get("source")), set()).add(str(field))
        luoghi: Dict[str, List[str]] = {}
        for e in section.get("edges") or []:
            if e.get("edge_type") == "is_in_location":
                luoghi.setdefault(str(e.get("source")), []).append(str(e.get("target")))
        for node in section.get("nodes") or []:
            if is_message(node):
                continue              # una frase non è una scheda
            if not _is_unit(node):
                # SOLO LE UNITÀ (19 ottobre). Una scheda ora scrive quello che
                # la ricetta dice — misurato sulla US 3014: 65 nodi, fra
                # proprietà, luoghi, documenti, autori — e l'elenco li avrebbe
                # mostrati tutti come «schede». Lo faceva già coi `dtc_process`
                # di ogni atto, che nessuno riapre.
                continue
            data = node.get("data") if isinstance(node.get("data"), dict) else {}
            if data.get("removed"):
                continue              # un tombstone non è un'unità
            #: i campi CHE QUALCUNO HA SCRITTO: i timbri e gli orologi sono del
            #: sistema, e contarli direbbe che una scheda vuota è piena
            scritti = sorted({k.split(".", 1)[1] if k.startswith("authorship.") else k
                              for k in data
                              if k not in _META and not k.startswith("_")
                              and not k.startswith("scheda_links.")
                              and not k.startswith("written_in.")
                              and k not in ("scheda", "source_fields")}
                             | caselle.get(str(node.get("id")), set()))
            #: `description` sta sul NODO e non in `data` (misurato in
            #: `create_su`): contarlo lì e non qui direbbe che un'unità
            #: dettata in tre parole è vuota, che è il contrario di vero.
            if (str(node.get("description") or "").strip()
                    and not any(k.startswith("authorship.") for k in data)
                    and "description" not in scritti):
                scritti.append("description")
                scritti.sort()
            compilata = data.get("scheda") if isinstance(data.get("scheda"), dict) else {}
            #: IL NUMERO, che è quello che gli attrezzi vogliono — e non si
            #: indovina qui: lo ricava l'inverso di `unit_id_for`, che vive
            #: accanto a lui. `""` quando l'id viene da un grafo importato, e
            #: allora la superficie lo dice invece di proporre una scheda su
            #: un'unità sbagliata.
            #: …e dal 12 novembre (E.D.) dal NOME composto dell'importer
            #: (`1.US2` → 2), mai da `data.us` (`tools.number_of_node`)
            from .tools import (area_of_unit, name_number, number_of_node,
                                unit_id_for, unit_key, unit_label)
            area_said, area_from = area_of_unit(node, nodi, archi)
            fuori.append({
                "id": str(node.get("id")),
                "number": number_of_node(node),
                #: LA CHIAVE (tipo, numero, area): un conflitto è la stessa
                #: chiave su due unità; l'area dal luogo `is_in_location` di
                #: livello area, o dal prefisso del nome (`area_from`)
                "key": list(unit_key(node, area_said)),
                "area_from": area_from,
                #: come si dice un'unità importata: «US 2 · area 1»
                "label": unit_label(node, area_said),
                #: un'unità dal nome composto si APRE DAL SUO ID: il numero da
                #: solo non la indirizza (lo stesso numero in un'altra area)
                #: …e dal 15 novembre ogni unità il cui numero viene dal NOME
                #: e non dall'id coniato qui («capitello» diventata «US 12»):
                #: il suo id resta quello di prima
                "by_id": bool(name_number(node.get("name"))[1]
                              or (number_of_node(node) and str(node.get("id"))
                                  != unit_id_for(number_of_node(node)))),
                "name": str(node.get("name") or node.get("id") or ""),
                "node_type": str(node.get("node_type") or ""),
                "description": str(node.get("description") or ""),
                "fields": len(scritti),
                "field_names": scritti,
                "created_by": data.get("created_by"),
                "modified_at": data.get("modified_at") or data.get("created_at"),
                "scheda": ({k: compilata[k] for k in ("template", "version")
                            if compilata.get(k)}
                           if compilata and not compilata.get("stub") else None),
                "stub": bool(compilata.get("stub")),
                # ── PER MUOVERSI FRA LE UNITÀ E FILTRARLE (22 ottobre) ──────
                #: la DEFINIZIONE, che è ciò che si cerca insieme al numero: un
                #: elemento del nodo (`data.definition`, ricetta ICCD 1.0.1),
                #: letto all'indirizzo del CRDT
                "definition": _definition_of(node, section),
                #: le aree dal puntatore per ruolo, per i gettoni dei filtri
                #: …e se l'unità non le dice per ruolo (un grafo importato), i
                #: luoghi di livello AREA in cui sta (14 novembre, la colonna
                #: «Area» della tabella)
                "area": ([nomi[i] for i in _links(data, "area") if nomi.get(i)]
                         or [nomi[i] for i in luoghi.get(str(node.get("id")), [])
                             if livelli.get(i) == "area" and nomi.get(i)]),
                #: I LUOGHI in cui l'unità sta (`is_in_location`: sito, area,
                #: saggio), per l'elenco filtrato che un clic sulla mappa apre
                #: (12 novembre): l'id, perché due luoghi possono chiamarsi «1»
                "places": luoghi.get(str(node.get("id")), []),
                #: quante caselle un MODELLO ha proposto e nessuno ha validato
                #: (le due forme: `authorship.*` con `by: ai`, e `ai_assisted`
                #: senza `validated_by` sull'unità o sulle sue proprietà)
                "ai": ai_boxes(node) + sum(
                    ai_boxes(nodi[str(e.get("target"))]) for e in archi
                    if e.get("edge_type") == "has_property"
                    and str(e.get("source")) == str(node.get("id"))
                    and str(e.get("target")) in nodi),
                #: DI CHI È, e a parte chi l'ha modificata: l'autore ereditato
                #: dal grafo o scritto sull'unità, e i revisori
                "who": autori.who(str(node.get("id"))),
                # ── DOVE È STATA SCRITTA, e quanto (14 novembre, CHNT) ──────
                #: `trench`, `desk`, `both`, o None se non si sa
                #: (`app/unita.py`: la fonte e quanto è affidabile)
                "written_in": origin_of(node),
                #: le parole della descrizione, che sta sul nodo
                "words": words(node.get("description")),
                "to_refine": to_refine(origin_of(node),
                                       words(node.get("description"))),
            })
    fuori.sort(key=lambda u: (u["node_type"], u["name"], u["id"]))
    #: UNA CHIAVE DI DUE UNITÀ (15 novembre; la chiave dal 12 novembre di
    #: E.D.): lo stesso tipo e lo stesso numero NELLA STESSA AREA — una coniata
    #: qui e una importata, o due importate. `1.US2` e `2.US2` non lo sono. Si
    #: dice su ciascuna (`conflict`: quante sono), e nessuna si sceglie al posto
    #: di chi scava (`operazioni.UnitConflict` rifiuta di scriverci per numero).
    quante: Dict[tuple, int] = {}
    for unit in fuori:
        if unit["number"]:
            k = tuple(unit["key"])
            quante[k] = quante.get(k, 0) + 1
    for unit in fuori:
        n = quante.get(tuple(unit["key"]), 0) if unit["number"] else 0
        unit["conflict"] = n if n > 1 else 0
    from .unita import left_out

    elenco = Units(fuori)
    elenco.left_out = {}
    for section in (document.get("graphs") or {}).values():
        for klass, n in left_out(section.get("nodes") or []).items():
            elenco.left_out[klass] = elenco.left_out.get(klass, 0) + n
    return elenco


def _links(data: Dict[str, Any], role: str) -> List[str]:
    said = data.get(f"scheda_links.{role}")
    if said is None and isinstance(data.get("scheda_links"), dict):
        said = data["scheda_links"].get(role)
    return [str(x) for x in said] if isinstance(said, list) else []


def _definition_of(node: Dict[str, Any],
                   section: Optional[Dict[str, Any]] = None) -> str:
    """La definizione di un'unità, o `""`: il VALORE della sua PropertyNode
    `definition` (s3Dgraphy nodi 1.6.48, ICCD US 4.0.0), e per le unità
    scritte prima l'elemento deprecato `data.definition` — lo stesso lettore
    di s3Dgraphy (`s3dgraphy.definition.of_unit_emjson`)."""
    from s3dgraphy.crdt import get_field

    if section is not None:
        try:
            from s3dgraphy.definition import of_unit_emjson
        except ImportError:                       # s3Dgraphy prima della 1.6.48
            of_unit_emjson = None
        if of_unit_emjson is not None:
            said = of_unit_emjson(section, str(node.get("id")))
            text = said.get("value") or said.get("concept_label") or said.get("concept")
            if text:
                return str(text)
    said = get_field(node, "data.definition")
    if isinstance(said, dict):
        return str(said.get("label") or said.get("concept") or "")
    return str(said or "")


def choices_of(document: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """CIÒ FRA CUI SI SCEGLIE in una scheda, da quello che la stanza ha già.

    Periodi e fasi (`EpochNode`), attività (`ActivityNodeGroup`), e le FOTO: i
    `resource` che `attach_photo_to_su` lega a un'unità e i `document` che una
    casella FOTOGRAFIE ha scritto. Di una foto conta `data.url`, perché è ciò
    che la ricetta cerca (`find: {node_type: document, url: $item}`): scegliere
    una foto della stanza scrive lo stesso riferimento che il grafo ha già.

    Una lettura e nient'altro: non c'è una gemella che scrive.
    """
    from s3dgraphy.crdt import live_edges

    from .conversazione import is_message
    from .foto import photo_targets

    from .serie import members_of_series, models_of, series_of

    out: Dict[str, List[Dict[str, Any]]] = {"epochs": [], "activities": [],
                                            "photos": [], "targets": [],
                                            "series": [], "models": []}
    seen = set()
    for section in (document.get("graphs") or {}).values():
        #: LE SERIE PER LA FOTOGRAMMETRIA (23 dicembre 2026): una riga ciascuna,
        #: e i loro scatti NON fra le foto — sono la serie (`app/serie.py`)
        out["series"].extend(series_of(section))
        scatti = members_of_series(section)
        #: I MODELLI 3D (23 dicembre 2026): non fra le foto, in una lista loro,
        #: con motore, data, serie e US (`app/serie.py::models_of`)
        modelli = models_of(section)
        #: il documento che porta un modello da collocare non è una foto
        from .modello import carriers
        scatti = scatti | carriers(section)
        #: A CHE COSA SI LEGA UNA FOTO in questa stanza (23 dicembre 2026):
        #: unità, reperti, documenti, luoghi — quello che il datamodel ammette
        out["targets"].extend(photo_targets(section))
        nomi = {str(n.get("id")): str(n.get("name") or "").split(" — ")[0].strip()
                for n in section.get("nodes") or []}
        dove: Dict[str, str] = {}
        #: solo gli archi VIVI: un arco tolto resta col suo tombstone
        #: (`attributes.removed`) e non dice più dove sta una foto
        for edge in live_edges(section):
            if edge.get("edge_type") in ("has_linked_resource", "has_documentation"):
                dove.setdefault(str(edge.get("target")), str(edge.get("source")))
        for node in section.get("nodes") or []:
            if is_message(node):
                continue
            data = node.get("data") if isinstance(node.get("data"), dict) else {}
            if data.get("removed"):
                continue
            kind = str(node.get("node_type") or "")
            nid = str(node.get("id"))
            if kind == "EpochNode":
                out["epochs"].append({"id": nid, "name": str(node.get("name") or nid)})
            elif kind == "ActivityNodeGroup":
                out["activities"].append({"id": nid, "name": str(node.get("name") or nid)})
            elif kind in ("resource", "document") and data.get("url") and nid not in scatti:
                url = str(data["url"])
                if url in seen:
                    continue
                seen.add(url)
                if nid in modelli:
                    out["models"].append(modelli[nid])
                    continue
                out["photos"].append({"id": nid, "url": url,
                                      "name": str(node.get("name") or url),
                                      "unit": dove.get(nid, ""),
                                      #: il nome di ciò a cui è legata, come è
                                      #: scritto: anche un documento o un luogo
                                      "unit_name": nomi.get(dove.get(nid, ""), ""),
                                      #: chi l'ha mandata e chi l'ha verificata:
                                      #: «Ritira» li chiede (23 dicembre 2026)
                                      "by": str(data.get("created_by") or ""),
                                      "sha256": str(data.get("checksum") or ""),
                                      "verified": str(data.get("validated_by") or "")})
    for key in ("epochs", "activities"):
        out[key].sort(key=lambda x: x["name"])
    return out


def _refused_answer(refusal: Any) -> Dict[str, Any]:
    """Il rifiuto HTTP di un nodo come risposta: `{detail, status}`. La frase
    è quella del nodo (`detail` di FastAPI), o il corpo così com'è."""
    try:
        body = refusal.read().decode("utf-8", "replace")
    except Exception:                              # noqa: BLE001
        body = ""
    detail: Any = ""
    try:
        parsed = json.loads(body) if body else {}
        detail = parsed.get("detail", "") if isinstance(parsed, dict) else parsed
    except ValueError:
        detail = body
    if not isinstance(detail, str):
        detail = json.dumps(detail, ensure_ascii=False)
    return {"detail": detail or f"HTTP {refusal.code}", "status": int(refusal.code)}


class LocalWriter:
    """The node's own container — the offline case, which is the base case.

    A file, written atomically, holding one em.json container. When the room
    comes back the container is merged in by the ordinary machinery (dated
    field-level merge): nothing here has to reconcile anything, which is the
    whole reason the CRDT exists.
    """

    def __init__(self, path: str, *, study: str = "Scavo") -> None:
        self.path = Path(path)
        self._study = study
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write({
                "header": {"format": "em.json", "version": "1.0",
                           "visibility": "restricted", "title": study},
                "graphs": {"scavo": {"graph_id": "scavo", "name": study,
                                     "nodes": [], "edges": []}},
                "active_graph_id": "scavo",
            })

    # ── the file ─────────────────────────────────────────────────────────────

    def _read(self) -> Dict[str, Any]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, doc: Dict[str, Any]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        tmp.replace(self.path)

    def _section(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        graphs = doc.get("graphs") or {}
        key = doc.get("active_graph_id") or next(iter(graphs), "scavo")
        return graphs.setdefault(key, {"graph_id": key, "nodes": [],
                                       "edges": []})

    def units(self) -> List[Dict[str, Any]]:
        """Le unità del CONTAINER. Stessa forma di quelle della stanza: un nodo
        che parte headless e uno che arriva da un link rispondono la stessa
        cosa, e la superficie non deve sapere quale dei due sta parlando."""
        return units_of(self._read())

    def choices(self) -> Dict[str, List[Dict[str, Any]]]:
        """Periodi, attività e foto del CONTAINER (`choices_of`)."""
        return choices_of(self._read())

    def mappa(self) -> Dict[str, Any]:
        """I luoghi e i tagli del CONTAINER, con le impronte (`mappa.map_of`)."""
        from .mappa import map_of
        return map_of(self._read())

    def document(self) -> Dict[str, Any]:
        """Il container, per chi deve leggerne un nodo (il file di scambio)."""
        return self._read()

    # ── the seam ─────────────────────────────────────────────────────────────

    def apply(self, delta: GraphDelta) -> None:
        with self._lock:
            doc = self._read()
            section = self._section(doc)
            nodes = section.setdefault("nodes", [])
            edges = section.setdefault("edges", [])
            by_id = {n.get("id"): n for n in nodes}
            for node in delta.nodes + ([delta.process] if delta.process else []):
                if node.get("id") in by_id:
                    by_id[node["id"]].update(node)   # idempotent by id
                else:
                    nodes.append(node)
                    by_id[node["id"]] = node
            known = {e.get("id") for e in edges}
            for edge in delta.edges:
                if edge.get("id") not in known:
                    edges.append(edge)
            self._write(doc)

    def update(self, node_id: str, fields: Dict[str, Any], *,
               author: Optional[str],
               process: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Field writes into the node's own container — through the CRDT itself.

        `s3dgraphy.crdt.apply_op_to_section` is called rather than reimplemented,
        which is the same choice `tools.py` makes when it asks the library to
        perform an act on a scratch graph and reads what appeared. The clocks,
        the last-writer-wins per field, the tombstone of an emptied field and the
        refusal for a node that is not here are the library's — and a local save
        that merged by hand would diverge from the room on the first conflict,
        which is the one place the two must agree.
        """
        from s3dgraphy.crdt import apply_op_to_section

        outcomes: List[Dict[str, Any]] = []
        with self._lock:
            doc = self._read()
            section = self._section(doc)
            stamp = _op_now()

            # THE FIELDS FIRST, AND THE D7 LAST — and the order is the point.
            #
            # The first version recorded the act before attempting it, and a
            # refused update left behind a `dtc_process` node saying «US 21: 1
            # campi aggiornati» about a unit that does not exist. **A record of
            # an act that did not happen is worse than no record**: it is a
            # claim nobody can defend, in the one place built to hold claims
            # somebody can. Caught by a test that counted the nodes after a
            # refusal.
            for name, value in fields.items():
                op = {"op": "update_field", "node_id": node_id,
                      "field": addressable(name), "author": author,
                      "ts": stamp}
                if value is None:
                    op["remove"] = True
                else:
                    op["value"] = value
                result = apply_op_to_section(section, op)
                outcomes.append({"field": addressable(name),
                                 "applied": bool(result.applied),
                                 "reason": result.reason})

            if _absent(outcomes):
                # NOTHING is written: `doc` is a value read from the file and
                # dropping it on the floor is how a local writer rolls back.
                _raise_if_absent(node_id, outcomes)

            if process:
                apply_op_to_section(section, {"op": "add_node",
                                              "id": process["id"],
                                              "node": process,
                                              "author": author, "ts": stamp})
            self._write(doc)
        return outcomes

    def send(self, ops: List[Dict[str, Any]], *,
             author: Optional[str]) -> List[Dict[str, Any]]:
        """The list, into the node's own container — through the CRDT itself.

        One read, the ops in order, one write: `apply_op_to_section` decides
        each one (clocks, merge, tombstones) exactly as the room would, which is
        what makes the local copy and the room converge on the same list.
        The author is stamped HERE because there is no token doing it: it is
        the identity this process was handed, the same one `update` stamps.
        """
        from s3dgraphy.crdt import apply_op_to_section

        outcomes: List[Dict[str, Any]] = []
        with self._lock:
            doc = self._read()
            section = self._section(doc)
            for op in ops:
                stamped = dict(op)
                if author:
                    stamped["author"] = author
                result = apply_op_to_section(section, stamped)
                outcomes.append(outcome_of(op, result.applied, result.reason,
                                           result.fields))
            self._write(doc)
        return outcomes

    def section(self) -> Dict[str, Any]:
        return self._section(self._read())

    def has_node(self, node_id: str) -> bool:
        section = self._section(self._read())
        return any(n.get("id") == node_id for n in section.get("nodes") or [])

    def node(self, node_id: str) -> Optional[Dict[str, Any]]:
        section = self._section(self._read())
        return next((n for n in section.get("nodes") or []
                     if n.get("id") == node_id), None)

    def study_name(self) -> Optional[str]:
        doc = self._read()
        header = doc.get("header") or {}
        return (header.get("title")
                or self._section(doc).get("name") or self._study)

    def count_units(self) -> int:
        section = self._section(self._read())
        return sum(1 for n in section.get("nodes") or [] if _is_unit(n))

    def answer(self, question: str) -> str:
        """What the graph plainly says. Small on purpose — a retrieval model
        over the documentation is a DIFFERENT tool, and the contract is what
        lets it be one."""
        section = self._section(self._read())
        nodes = section.get("nodes") or []
        units = [n for n in nodes if _is_unit(n)]
        asked = (question or "").lower()

        if "quant" in asked:
            if not units:
                return "Non è ancora stata registrata nessuna unità."
            return (f"Sono registrate {len(units)} unità: "
                    + ", ".join(str(u.get("name") or u.get("id"))
                                for u in units[:8])
                    + ("…" if len(units) > 8 else "") + ".")
        if "foto" in asked or "immagin" in asked:
            photos = [n for n in nodes if n.get("node_type") == "resource"]
            return (f"Ci sono {len(photos)} risorse allegate."
                    if photos else "Non c'è ancora nessuna foto.")
        if not units:
            return (f"Su «{self.study_name()}» non è ancora stata registrata "
                    f"nessuna unità.")
        return (f"Su «{self.study_name()}» ci sono {len(units)} unità. "
                f"L'ultima è {units[-1].get('name') or units[-1].get('id')}.")


#: Quello che sta in `data` e non l'ha scritto nessuno: i timbri editoriali, gli
#: orologi del CRDT, il marcatore di volatilità, le tracce dell'importazione.
#: Contarli come campi direbbe che una scheda vuota è piena.
_META = frozenset({
    "created_at", "created_by", "modified_at", "modified_by",
    "field_clocks", "removed", "aux_volatile", "em_volatile_aux",
    "original_id", "original_emid", "graph_id",
})


#: ── I DUE MODI DI STARE NELLA STANZA (1 dicembre 2026) ───────────────────
#:
#: **Seduto** — il computer a bordo campo: il socket resta aperto fra un atto e
#: l'altro, il nodo è nel roster e batte `still_here`. Lo si DICHIARA, e la
#: dichiarazione scade se nessuno la rinnova: un posto che sopravvive a chi lo
#: ha chiesto è un fantasma nel roster degli altri.
#:
#: **A raffiche** — il telefono, e il difetto: il socket si apre per un atto e
#: si chiude alla fine della richiesta che l'ha voluto. Nessuna riga nel roster
#: fra un atto e l'altro; chi vuole sapere chi c'è lo chiede (`/who`).
#:
#: Mai dedotto dalla rete che regge o dallo schermo grande: un nodo che si crede
#: seduto quando non lo è rimette in piedi il difetto che le raffiche evitano.
SEATED = "seated"
BURSTS = "bursts"
SEAT_MODES = (SEATED, BURSTS)


def seat_mode_from_env(environ: Optional[Dict[str, str]] = None) -> str:
    """Il modo dello scrivano DEL NODO (headless), dalla sua configurazione:
    `EM_STRATIFIELD_SEAT=seated`. Qualunque altra cosa, o niente, è a raffiche:
    un nodo che non dichiara niente non occupa un posto nella stanza."""
    env = environ if environ is not None else os.environ
    said = (stratifield("SEAT", env) or "").strip().lower()
    return SEATED if said == SEATED else BURSTS


class RoomWriter:
    """An StratiGraph Server room: what is written here appears in EMStudio, live.

    The delta becomes CRDT operations on the wire the ecosystem already speaks
    (WIRE 2 / ADR-002). Nothing about the protocol is invented here — this is a
    client, and being a client rather than a peer is the point of §5.

    **Fixed 2026-08-29, and the bug is worth keeping written down.** This used
    to POST each operation to `/v1/rooms/{room}/op` — an endpoint that has never
    existed. Room operations travel on the room's WebSocket and always have
    (`app/ws.py`, ADR-002): every write from a field node failed against a real
    server, silently falling back to the local container, and the only reason
    nothing looked broken is that the fallback is good. Found by reading, not by
    a bug report, which is the worst way for it to have been found.

    **Two ways of being in the room, declared, never inferred** (1 Dec 2026,
    `SEATED` / `BURSTS` above). A field assistant on a phone speaks in bursts
    minutes apart, and a connection held open across them would be a presence
    claim ("somebody is in this room") that is not true — a phone in a pocket
    must not appear in the roster. So by default the socket is opened for an act
    and closed when the request that wanted it ends (`pass_by`).

    The computer at the edge of the trench is another animal: it stays on, it has
    power and network, and somebody sits in front of it working in the graph.
    There presence is TRUE, and it is exactly what the others need to know. That
    one declares itself seated (`declare_seated`): the socket stays open, the
    node beats `still_here` at the cadence the room declared, and the seat lasts
    as long as the declaration is renewed — not one second longer.

    This object keeps its session open after an act either way; WHEN it closes
    is decided by the mode, at the boundary of a request.
    """

    def __init__(self, base_url: str, room_id: str, token: str, *,
                 fallback: Optional[GraphWriter] = None,
                 bridge: Optional[Bridge] = None,
                 spool: Optional[Any] = None,
                 timeout: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.room_id = room_id
        self._token = token          # in memory only, never on disk
        self.timeout = timeout
        #: When the room cannot be reached, the delta must not be lost: it goes
        #: to the node's own container and syncs later. Offline-first means the
        #: network is the optional part.
        self.fallback = fallback
        #: IL POSTO A SEDERE. Aperto pigramente alla prima consegna e poi
        #: TENUTO: fino al 26 settembre ogni consegna apriva e chiudeva una
        #: connessione, e fra una consegna e l'altra questo servizio non era
        #: nella stanza — nessuno nella stanza sapeva che esistesse.
        #:
        #: L'indirizzo è una funzione e non una stringa perché il token scade e
        #: una sessione che si riapre deve poter chiedere quello aggiornato.
        self.session = RoomSession(self._ws_url, timeout=timeout,
                                   saves_itself=False)
        #: IL PONTE. Quello che si scrive mentre la stanza non c'è aspetta qui e
        #: rientra alla prima sessione utile. Senza, il lavoro si posava nel
        #: container locale e da lì non partiva più — un esito che assomiglia a
        #: un successo, che è il peggiore dei tre.
        #:
        #: **Passato, non dedotto qui.** La prima versione se lo costruiva da
        #: sé quando c'era un `fallback`, e allora `bridge=None` non poteva più
        #: voler dire «senza ponte» — cioè il caso che serve a misurare il
        #: difetto non era esprimibile. Lo monta `writer_from_env`, dove si
        #: legge la configurazione: è lì che si decide cosa questo nodo ha.
        self.bridge = bridge
        #: LA DISPENSA — i byte che devono ancora raggiungere lo store
        #: condiviso. Sta accanto al ponte e non dentro, e l'ordine fra le due
        #: è la regola della notte del 30 settembre:
        #:
        #:     finché la dispensa non è vuota, il ponte non si attraversa.
        #:
        #: Perché un'operazione che cita una foto e arriva prima dei byte
        #: mette nel grafo di TUTTI un riferimento a un oggetto che non esiste,
        #: subito, col fan-out — mentre byte che arrivano prima della loro
        #: operazione sono solo byte che per un istante nessuno cita.
        #: Il cancello che lo dimostra è in `tests/test_le_foto_e_la_scheda.py`.
        self.spool = spool
        self.degraded = False
        #: WHY the last write did not go through, if it did not. `describe()`
        #: reads it: "degraded" without a reason is a status light with no label.
        self.last_refusal: Optional[str] = None
        #: l'ultima consegna della coda — quante, quando, da quale via — perché
        #: una coda che parte da sola si deve poter leggere (`_delivered`)
        self.last_delivery: Optional[Dict[str, Any]] = None
        #: HOW MANY OPERATIONS ONE REST REQUEST MAY CARRY — the room's door
        #: declares it (`OPS_BATCH_MAX`, 1000 by default, `stratigraph-server/
        #: app/main.py`) and says the number in its 413. Started at the
        #: default and LOWERED to what a 413 says, never guessed upward.
        self.ops_batch = OPS_BATCH_DEFAULT
        #: what the last REST delivery did, for `/health` and for the tests
        self.last_rest: Optional[Dict[str, Any]] = None

    def _post(self, path: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        import urllib.error
        import urllib.request

        request = urllib.request.Request(
            f"{self.base_url}{path}", method="POST",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as answer:
                raw = answer.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as refusal:
            # IL NODO HA RISPOSTO, e ha detto no (23 dicembre 2026): un 503
            # «nessun motore», un 404 «questi byte non li ho», un 403. Era
            # catturato come `URLError` (ne è una sottoclasse) e diventava
            # «non raggiungo il nodo»: la sua frase si perdeva.
            return _refused_answer(refusal)
        except (urllib.error.URLError, OSError):
            return None

    def call(self, path: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """One POST to the node's own API, with the token this session holds.

        Exposed because a room is not only somewhere to write NODES: the
        processing connector (`/v1/photogrammetry`) is a capability of the same
        node, reached with the same identity and the same refusals. `None` means
        the node could not be reached — the caller says so out loud rather than
        pretending something is running.
        """
        return self._post(path, payload)

    def read(self, path: str) -> Optional[Dict[str, Any]]:
        """One GET, for polling a job the node is running."""
        import urllib.error
        import urllib.request

        request = urllib.request.Request(
            f"{self.base_url}{path}", method="GET",
            headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as answer:
                raw = answer.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as refusal:
            return _refused_answer(refusal)
        except (urllib.error.URLError, OSError):
            return None

    def asset_bytes(self, ref: str) -> Optional[bytes]:
        """I BYTE DI UNA RISORSA DELLA STANZA, con la firma di chi guarda
        (`GET /v1/rooms/{id}/asset/{ref}`; MICRO la serie vista dall'iPad, 23
        dicembre 2026). Serve al glb di un modello, che il server scrive nel
        suo store e che il nodo da campo può non avere. `None` per un rifiuto
        o una rete che non risponde: chi chiede dice «non ho i byte»."""
        return self.asset_answer(ref)[0]

    def asset_answer(self, ref: str) -> Tuple[Optional[bytes], Optional[Dict[str, Any]]]:
        """Come `asset_bytes`, e in più IL FILE IN VIAGGIO (27 dic 2026,
        `app/in_viaggio.py`): `(byte, None)`, `(None, segno)` quando il server
        risponde 404 con `state: in_transit`, `(None, None)` per ogni altro
        rifiuto, il 404 di sempre, o una rete che non risponde."""
        import urllib.error
        import urllib.parse
        import urllib.request

        from .in_viaggio import transit_of

        request = urllib.request.Request(
            f"{self.base_url}/v1/rooms/{urllib.parse.quote(self.room_id, safe='')}"
            f"/asset/{urllib.parse.quote(ref, safe=':')}", method="GET",
            headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(request, timeout=max(self.timeout, 60)) as answer:
                return answer.read(), None
        except urllib.error.HTTPError as refused:
            body: Any = None
            try:
                raw = refused.read()
                body = json.loads(raw) if raw else None
            except (ValueError, OSError):
                body = None
            return None, transit_of(refused.code, body, refused.headers)
        except (urllib.error.URLError, OSError):
            return None, None

    def withdraw_asset(self, ref: str) -> Optional[Dict[str, Any]]:
        """I BYTE DI UNA FOTO RITIRATA li toglie il server (23 dicembre 2026).

        `DELETE /v1/rooms/{id}/asset/{ref}` con la firma di chi ritira: è il
        nodo che conta le stanze (e il corpus residente) che nominano il
        digest, perché questo client ne vede una sola. Torna la risposta con
        `status` (200: `withdrawn`, `purge_after`, `uploaded_by`), il rifiuto
        come `{detail, status}` (409 con le stanze, 403 per una foto altrui),
        o `None` quando il nodo non risponde."""
        import urllib.error
        import urllib.parse
        import urllib.request

        request = urllib.request.Request(
            f"{self.base_url}/v1/rooms/{urllib.parse.quote(self.room_id, safe='')}"
            f"/asset/{urllib.parse.quote(ref, safe=':')}", method="DELETE",
            headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as answer:
                raw = answer.read()
                body = json.loads(raw) if raw else {}
                return {**(body if isinstance(body, dict) else {}),
                        "status": int(answer.status)}
        except urllib.error.HTTPError as refusal:
            return _refused_answer(refusal)
        except (urllib.error.URLError, OSError):
            return None

    # ── the room's own wire ──────────────────────────────────────────────
    #
    # WIRE 2 (ADR-002): `{"v": 2, "type": …, "payload": {…}}`. The relay stamps
    # the author from the TOKEN and drops any the client wrote, so nothing here
    # names an author — that is the property the merge depends on (P4.1b), and a
    # client that filled it in would be lying to everyone downstream.

    #: what the relay sends on JOIN, in this order, always: a client knows it has
    #: arrived without counting (`ws.py`: "three frames, always the same three")
    JOIN_FRAMES = ("host_info", "snapshot", "presence")

    def _ws_url(self) -> str:
        base = self.base_url
        if base.startswith("https://"):
            base = "wss://" + base[len("https://"):]
        elif base.startswith("http://"):
            base = "ws://" + base[len("http://"):]
        # the token goes in the query because a browser cannot set a header on a
        # WebSocket and the relay accepts both — this client could use the header,
        # and uses the query so there is ONE spelling to debug across clients
        return f"{base}/v1/rooms/{self.room_id}/ws?token={self._token}"

    def apply(self, delta: GraphDelta) -> None:
        """Write the delta into the room, over the socket the ecosystem speaks.

        One connection for the whole act, one `op` frame per change, and each
        one's `op_result` read before the next is sent. Reading the ack is the
        difference between "sent" and "landed": the relay answers
        `applied: false` for a stale or refused operation, and a client that did
        not look would report a success the room never had.

        Any failure — unreachable, refused, denied by role — falls back to the
        local container. Offline-first means the network is the optional part,
        and a photograph somebody took must not be lost to a dropped connection.
        """
        # ── UN SOLO OROLOGIO PER UN SOLO ORDINAMENTO ────────────────────────
        #
        # `apply` non timbrava: le sue operazioni partivano senza `ts`, e il
        # relay ne metteva uno suo. `update` invece timbra col clock di QUESTO
        # client. Due orologi decidono un ordinamento, e il risultato si è visto
        # nel giro vero del 23 settembre — una scheda che crea l'unità e la
        # riempie nella stessa richiesta:
        #
        #     created_at   2026-09-04T21:51:08Z   (payload, clock del client)
        #     modified_at  2026-09-04T21:51:09Z   (op, clock del relay)
        #     → i cinque campi tornano tutti `stale`, contro un nodo creato
        #       nella stessa richiesta, e la scheda non salva NIENTE
        #
        # Il campo senza orologio proprio ricade sul timbro del NODO (la regola
        # del fallback di P4.1), quindi un nodo timbrato un secondo avanti
        # rifiuta ogni campo che arriva con l'ora giusta.
        #
        # Timbrare qui non risolve la sincronia fra macchine diverse — quello è
        # l'ADR-003, ed è di WP6 — ma toglie il caso in cui **lo stesso client,
        # nella stessa richiesta**, si contraddice da solo.
        #
        # IL TEMPO SÌ, L'IDENTITÀ NO, e la differenza non è nostra: il relay fa
        # `pop("author")` e `setdefault("ts")`. Cioè un `ts` del client viene
        # ONORATO — deve esserlo, perché una nota dettata in trincea alle 10 e
        # sincronizzata alle 18 porta le 10 — mentre un `author` del client
        # viene buttato, perché l'identità è quella del TOKEN e un client che la
        # dichiarasse starebbe mentendo a valle. La prima versione di questa
        # riga mandava anche l'autore; l'ha fermata
        # `test_no_author_is_sent_because_the_relay_takes_it_from_the_token`,
        # che esisteva già ed è precisamente il test che serviva.
        stamp = _op_now()
        ops: List[Dict[str, Any]] = []
        for node in delta.nodes + ([delta.process] if delta.process else []):
            ops.append({"op": "add_node", "id": node["id"], "node": node,
                        "ts": stamp})
        for edge in delta.edges:
            ops.append({"op": "add_edge", "id": edge.get("id"),
                        "source": edge["source"], "target": edge["target"],
                        "edge_type": edge.get("edge_type"), "ts": stamp})
        if not ops:
            return

        try:
            self._send_ops(ops)
        except RoomRefused as refusal:
            # The room said no, and that is NOT a network problem: writing the
            # delta locally would hide a rule the room applied correctly. Said,
            # and the caller decides.
            self.degraded = True
            self.last_refusal = str(refusal)
            raise
        except Exception as exc:                      # unreachable, timeout, TLS
            self.degraded = True
            self.last_refusal = f"{type(exc).__name__}: {exc}"
            # IL PONTE PRIMA DEL RIPIEGO, e l'ordine conta: se mettere in coda
            # fallisce si vede subito, mentre un container locale scritto e una
            # coda vuota è esattamente il buco di ieri.
            self._to_the_bridge(ops, why=self.last_refusal)
            if self.fallback is not None:
                self.fallback.apply(delta)
            # IN CAMPO LA PORTA REST, come fa già `send`: senza, un'unità
            # dettata con il websocket assente restava sul ponte finché
            # qualcuno non chiedeva «consegna ora» — misurato il 28 settembre.
            # Un rifiuto qui (ruolo tolto) lascia la coda dov'è e si conta.
            try:
                self.last_rest = self.deliver_by_rest()
            except Exception as rest:     # noqa: BLE001 — la coda resta lì
                log.info("la porta REST non ha preso la coda: %s", rest)
            return
        self.degraded = False
        self.last_refusal = None

    def _send_ops(self, ops: List[Dict[str, Any]]) -> None:
        """Consegna DENTRO la sessione già aperta, e leggi ogni ack.

        Era: apri, entra, manda, chiudi. Adesso la sessione c'è già — o si apre
        adesso e resta — e la consegna passa da lì.
        """
        self._seated()
        self._bytes_before_words()
        for op in ops:
            self.session.send("op", op)
            self._result_of(op)

    # ── rileggere cosa ci si è detti ────────────────────────────────────────

    def conversation(self) -> Dict[str, Any]:
        """La conversazione della stanza, chiesta alla stanza.

        Sta qui e non nella rotta per la ragione che `test_one_write_path`
        esiste per far dire: **questo oggetto è già quello che parla con la
        stanza** e già tiene il token. Una `urlopen` in `main.py` avrebbe fatto
        del front-end un secondo interlocutore della stanza, e il cancello è
        scattato appena l'ho scritta — che è esattamente il suo mestiere.

        Non sul socket: è una LETTURA, e il socket porta operazioni. Una domanda
        che non cambia niente non ha ragione di passare per la via che scrive.
        """
        url = (f"{self.base_url}/v1/rooms/"
               f"{urllib.parse.quote(self.room_id)}/chat")
        chiesta = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self._token}"})
        with urllib.request.urlopen(chiesta, timeout=self.timeout) as risposta:
            return json.loads(risposta.read().decode("utf-8"))

    def who_is_here(self, *, since: str = "") -> Dict[str, Any]:
        """Chi c'è nella stanza: `GET /v1/rooms/{room}/who`, con la firma di chi
        scrive. Dalla porta REST e non dal socket, per la stessa ragione di
        `chat`: è una lettura — e chiederla sedendosi metterebbe chi chiede fra
        quelli che ci sono. Un 401/403 è un rifiuto della persona."""
        import urllib.error

        url = (f"{self.base_url}/v1/rooms/"
               f"{urllib.parse.quote(self.room_id)}/who")
        if since:
            url += "?" + urllib.parse.urlencode({"since": since})
        chiesta = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(chiesta, timeout=self.timeout) as risposta:
                return json.loads(risposta.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as rifiuto:
            if rifiuto.code in (401, 403):
                detail = _said(rifiuto.read().decode("utf-8", "replace"))[:200]
                raise self._access(f"la stanza non ti dice chi c'è "
                                   f"({rifiuto.code}): {detail}") from None
            raise

    # ── il token della persona ─────────────────────────────────────────────

    def renew(self, token: str) -> None:
        """Il token più recente di chi scrive con questo scrivano.

        Dal 25 ottobre uno scrivano è di UNA persona in UNA stanza
        (`app/scrivani.py`), e ogni richiesta di quella persona porta il suo
        token. Se è cambiato — il browser l'ha rinnovato — la sessione aperta
        con quello vecchio si chiude qui e si riapre al prossimo uso con il
        nuovo: il relay rilegge la scadenza a ogni scrittura, e una sessione
        tenuta col token di un'ora fa verrebbe chiusa a metà di una scheda.
        Il token resta in memoria, come prima: mai su disco.
        """
        token = (token or "").strip()
        if not token or token == self._token:
            return
        self._token = token
        if self.session.seated:
            self.session.close(quiet=True)

    @property
    def role(self) -> Optional[str]:
        """Il ruolo che la stanza ha detto alla porta, se ci si è seduti."""
        return (getattr(self, "host_info", None) or {}).get("role")

    @property
    def can_write(self) -> Optional[bool]:
        """Se la stanza lascia scrivere questa persona; None se non si sa."""
        host = getattr(self, "host_info", None) or {}
        return host.get("can_write") if "can_write" in host else None

    # ── cosa è successo DURANTE QUESTA richiesta ───────────────────────────

    def _here(self) -> Any:
        """Lo stato di QUESTO thread: una richiesta è un thread.

        Misurato nel browser il 28 settembre: un contatore per scrivano veniva
        incrementato dal battito della pagina (`GET /v1/room`, che riceveva 403)
        mentre un'altra richiesta della stessa persona dettava, e la dettatura
        risultava `refused` per un rifiuto non suo. Le due domande che una rotta
        fa — «la stanza ha detto di no?» e «è finito in coda?» — sono della sua
        richiesta, non dello scrivano.
        """
        here = self.__dict__.get("_thread_state")
        if here is None:
            here = self.__dict__.setdefault("_thread_state", threading.local())
        return here

    def refusals_here(self) -> int:
        return int(getattr(self._here(), "refusals", 0))

    def queued_here(self) -> int:
        return int(getattr(self._here(), "queued", 0))

    def _access(self, message: str) -> "AccessRefused":
        """Un rifiuto che riguarda la persona: contato, e tenuto come frase.

        Il contatore (per thread, `_here`) è ciò che una rotta legge per sapere
        se, DURANTE la sua richiesta, la stanza ha detto di no a chi scrive
        (`main._refusals`): i tool trasformano l'eccezione in una frase, e senza
        il contatore il browser non saprebbe distinguere «non puoi» da «non ho
        capito».
        """
        here = self._here()
        here.refusals = getattr(here, "refusals", 0) + 1
        self.access_refusals = getattr(self, "access_refusals", 0) + 1
        self.last_access_refusal = message
        return AccessRefused(message)

    def _may_write(self) -> None:
        """Il rifiuto di un ruolo in sola lettura, prima di qualunque
        operazione. LA FRASE È QUELLA DI SEMPRE, parola per parola: era alla
        porta della sessione, e si è spostata qui perché un viewer ora si siede
        per LEGGERE."""
        host = getattr(self, "host_info", None) or {}
        if host.get("can_write") is False:
            raise self._access(f"this room is read-only for you "
                               f"(role {host.get('role') or 'unknown'})")

    def _seated(self, *, write: bool = True) -> None:
        """Assicura la sessione, riaprendola se è caduta.

        **La caduta è normale, non eccezionale**: in modalità telefono la rete
        va e viene, e ogni consegna può trovarsi il posto vuoto. Chi chiama non
        se ne accorge — se non si riesce a rientrare, l'eccezione risale, il
        lavoro va sul ponte e il container locale lo tiene a portata di mano.

        **E il rientro attraversa il ponte prima di ogni cosa nuova.** Quella
        riga è il difetto di ieri chiuso: da ieri c'era un posto a sedere e sotto
        non c'era niente.
        """
        # UN RIENTRO ALLA VOLTA: il sorvegliante (`keep_seated`) e una richiesta
        # che trovano il posto vuoto insieme aprirebbero due posti e
        # attraverserebbero il ponte in due, leggendo l'uno gli ack dell'altro
        with self._seat_lock():
            self._seated_locked(write=write)

    def _seat_lock(self) -> Any:
        # pigro, come `_here`: i test costruiscono scrivani senza `__init__`
        lock = self.__dict__.get("_seat_lock_")
        if lock is None:
            lock = self.__dict__.setdefault("_seat_lock_", threading.RLock())
        return lock

    def keep_seated(self) -> None:
        """Resta seduto, e al rientro CONSEGNA.

        Il sorvegliante della sessione rientra con `_seated`, che attraversa
        dispensa e ponte nell'ordine della regola: la coda parte quando la
        stanza torna, senza aspettare «consegna ora» né la prossima scheda.
        Misurato il 12 ottobre (prova 8): rete ricucita, 10 s, niente; poi
        `POST /room/deliver` → «Consegnate 12».
        """
        self.session.keep_seated(reopen=self._reseat)

    # ── seduto o a raffiche ─────────────────────────────────────────────────

    @property
    def seat_mode(self) -> str:
        return self.__dict__.get("_seat_mode", BURSTS)

    @seat_mode.setter
    def seat_mode(self, mode: str) -> None:
        self.__dict__["_seat_mode"] = SEATED if mode == SEATED else BURSTS

    def _still_seated(self) -> bool:
        """Vale ancora la dichiarazione? Letta dal sorvegliante a ogni giro."""
        if self.seat_mode != SEATED:
            return False
        until = self.__dict__.get("_seat_until")
        return until is None or time.monotonic() < until

    def declare_seated(self, lease: Optional[float] = None) -> Dict[str, Any]:
        """SONO SEDUTO A QUESTO COMPUTER. Il posto si prende e si tiene.

        `lease` è per quanti secondi vale la dichiarazione: la pagina la rinnova
        mentre è aperta, e quando smette (chiusa, crollata, rete caduta fra la
        pagina e il nodo) il sorvegliante si alza da solo allo scadere. `None`
        vuol dire «finché qualcuno non chiude»: è il nodo headless, che l'ha
        scritto nella sua configurazione.

        Prendere il posto può fallire (stanza giù): la dichiarazione resta, e il
        sorvegliante rientra col suo backoff finché vale — non oltre.
        """
        self.seat_mode = SEATED
        self.__dict__["_seat_until"] = (None if lease is None
                                        else time.monotonic() + float(lease))
        self.session.keep_seated(reopen=self._reseat, while_=self._still_seated)
        return self.seat_state()

    def rearm(self) -> None:
        """Il sorvegliante di un seduto, rimesso se qualcuno l'ha spento
        (`sweep`, un'uscita) e la dichiarazione vale ancora. A raffiche, niente."""
        if self._still_seated():
            self.session.keep_seated(reopen=self._reseat,
                                     while_=self._still_seated)

    def declare_bursts(self) -> Dict[str, Any]:
        """CONSEGNO E ME NE VADO. Il posto si lascia ADESSO e non si riprende
        in sottofondo. Anche se un'altra richiesta della stessa persona sta
        scrivendo: chi se ne va ha detto di andarsene, e quella scrittura, se
        perde il socket a metà, finisce in coda — non persa."""
        self.seat_mode = BURSTS
        self.__dict__["_seat_until"] = None
        self.session.stop_keeping()
        self.session.close()
        return self.seat_state()

    def seat_state(self) -> Dict[str, Any]:
        """Come sta questo scrivano nella stanza, per chi chiede."""
        until = self.__dict__.get("_seat_until")
        left = (None if until is None
                else max(0.0, round(until - time.monotonic(), 1)))
        return {"mode": self.seat_mode, "seated": bool(self.session.seated),
                "lease_left": left,
                "beat_every": self.session.beat_every,
                "beats": self.session.beats}

    # ── il confine di una richiesta ─────────────────────────────────────────

    def _busy_lock(self) -> Any:
        lock = self.__dict__.get("_busy_lock_")
        if lock is None:
            lock = self.__dict__.setdefault("_busy_lock_", threading.Lock())
        return lock

    @property
    def busy(self) -> int:
        return int(self.__dict__.get("_busy", 0))

    def enter_request(self) -> None:
        with self._busy_lock():
            self.__dict__["_busy"] = self.busy + 1

    def leave_request(self) -> int:
        with self._busy_lock():
            self.__dict__["_busy"] = max(0, self.busy - 1)
            return self.busy

    def pass_by(self) -> bool:
        """La fine di un atto, A RAFFICHE: il socket si chiude e la riga esce
        dal roster. Torna vero se ha chiuso qualcosa.

        Se resta del lavoro in coda, parte il corriere (`keep_delivering`):
        consegnare è un atto, e la coda deve partire da sola quando la stanza
        torna — ma senza tenere il posto fra una consegna e l'altra.
        """
        if self.seat_mode == SEATED or self.busy:
            return False
        closed = bool(self.session.seated)
        self.session.stop_keeping()
        if closed:
            self.session.close()
        self.keep_delivering()
        return closed

    def _queued_ops(self) -> int:
        return len(self.bridge) if self.bridge is not None else 0

    def keep_delivering(self) -> None:
        """Il corriere delle raffiche: finché la coda di QUESTA persona non è
        vuota, prova a consegnarla, e dopo ogni tentativo lascia il posto.

        È quello che il sorvegliante faceva per tutti (la prova 8 del 12
        ottobre: la coda parte da sola al ritorno della stanza) senza la parte
        che non vale per un telefono — restare seduti. Ha un backoff suo,
        perché `deliver_pending` ripiega sulla porta REST e una stanza giù non
        va martellata. Si ferma da solo a coda vuota, o a una porta chiusa.
        """
        if self.seat_mode == SEATED or not self._queued_ops():
            return
        courier = self.__dict__.get("_courier")
        if courier is not None and courier.is_alive():
            return
        courier = threading.Thread(target=self._deliver_while_queued,
                                   name="room-courier", daemon=True)
        self.__dict__["_courier"] = courier
        courier.start()

    #: l'attesa del corriere fra due tentativi a vuoto: raddoppia fino al tetto
    COURIER_WAIT = (2.0, 60.0)

    def _deliver_while_queued(self) -> None:
        wait, ceiling = self.COURIER_WAIT
        first = True
        while self.seat_mode != SEATED and self._queued_ops():
            if not first:
                time.sleep(wait)
            first = False
            if self.busy:
                continue
            before = self._queued_ops()
            try:
                self.deliver_pending()
            except AccessRefused:
                return            # una porta chiusa non si riapre insistendo
            except Exception:     # noqa: BLE001 — riproverà
                pass
            if self.seat_mode != SEATED and not self.busy and self.session.seated:
                self.session.close()
            wait = (self.COURIER_WAIT[0] if self._queued_ops() < before
                    else min(wait * 2, ceiling))

    def _reseat(self) -> None:
        """Il rientro del sorvegliante. Una porta chiusa gli si dice come
        `SessionRefused`, così smette di bussare: è una regola, non la rete."""
        try:
            self._seated(write=False)
        except AccessRefused as refusal:
            raise SessionRefused(str(refusal)) from None

    def _delivered(self, before: int, via: str) -> None:
        """Ciò che una consegna ha tolto dalla coda, tenuto per chi chiede; e
        il rifiuto di prima spento quando la coda è vuota. Misurato il 12
        ottobre: dopo «Consegnate 12» `GET /room` diceva ancora
        «SessionClosed: la stanza non risponde: riprovo fra 1s»."""
        if self.bridge is None:
            return
        left = len(self.bridge)
        if before > left:
            self.last_delivery = {"count": before - left, "left": left,
                                  "via": via, "at": _now(),
                                  "hhmm": time.strftime("%H:%M")}
            log.info("consegnate %d dalla coda (%s), ne restano %d",
                     before - left, via, left)
        if before and not left:
            self.last_refusal = None
            self.degraded = False

    def _seated_locked(self, *, write: bool = True) -> None:
        if self.session.seated:
            if write:
                self._may_write()
            return
        try:
            host = self.session.open()
        except SessionRefused as refusal:
            # UNA PORTA CHIUSA NON È UNA RETE CHE MANCA. `apply` ricade sul
            # container locale per qualunque eccezione che non sia `RoomRefused`,
            # e senza questa traduzione un ruolo in sola lettura sarebbe
            # diventato una scrittura locale che nessuno avrebbe mai potuto
            # consegnare.
            raise self._access(str(refusal)) from None
        # QUELLO CHE IL RELAY DICE ALLA PORTA, tenuto: da ieri contiene anche
        # se dei salvataggi si occupa lui (`keeping.host_keeps`).
        self.host_info = host
        if host.get("can_write") is False:
            # seduti per leggere: niente ponte né dispensa da attraversare, e
            # se si voleva scrivere, la frase.
            if write:
                self._may_write()
            return
        # …e SUBITO il ponte, prima che il chiamante mandi la sua roba nuova.
        # Un fallimento qui non fa fallire la consegna in corso: la coda resta
        # dov'è, `bridge.last_refusal` dice perché, e si riprova al prossimo
        # rientro. Bloccare una scheda nuova per una vecchia in coda sarebbe
        # scambiare un ritardo per una perdita.
        #
        # PRIMA I BYTE, POI LE PAROLE. La dispensa sale per prima, e se resta
        # qualcosa in attesa il ponte NON si attraversa: consegnare
        # un'operazione che cita una foto che non è ancora nello store
        # condiviso mette un riferimento vuoto nel grafo di tutti i presenti.
        try:
            self._larder = self._cross_the_larder()
        except Exception as exc:          # noqa: BLE001
            log.warning("la dispensa non è salita: %s", exc)
        if self._byte_in_attesa():
            log.info("il ponte aspetta: %d byte devono ancora salire",
                     len(self.spool))
            return
        before = len(self.bridge) if self.bridge is not None else 0
        try:
            self._crossed = self._cross_the_bridge()
        except Exception as exc:          # noqa: BLE001
            log.warning("il ponte non si è attraversato: %s", exc)
        self._delivered(before, "socket")

    def _to_the_bridge(self, ops: List[Dict[str, Any]], *, why: str) -> None:
        """Mettere in coda non deve poter far fallire una consegna.

        Se il ponte stesso non scrive — disco pieno, permessi — la cosa si
        registra e si continua: il container locale resta la seconda rete, e un
        `except` qui è meglio di una scheda che esplode in mano a chi scava.
        """
        if self.bridge is None:
            return
        try:
            self.bridge.keep(ops, why=why)
            here = self._here()
            here.queued = getattr(here, "queued", 0) + len(ops)
        except Exception as exc:          # noqa: BLE001
            log.warning("il ponte non ha preso %d operazioni: %s", len(ops), exc)

    def _bytes_before_words(self) -> None:
        """Nessuna parola sul filo finché ci sono byte in attesa.

        Sale come `BytesFirst`, che `apply` e `update` trattano come
        qualunque consegna che non passa: le operazioni vanno sul ponte, con la
        ragione scritta accanto, e ripartiranno nell'ordine giusto quando la
        dispensa sarà salita. Non è un ripiego: è la regola.
        """
        if not self._byte_in_attesa():
            return
        quanti = len(self.spool)
        perche = self.spool.last_refusal or "lo store condiviso non risponde"
        raise BytesFirst(
            f"{quanti} foto devono ancora raggiungere lo store condiviso "
            f"({perche}): le operazioni aspettano, perché citarle adesso "
            f"metterebbe nel grafo un riferimento a byte che non ci sono.")

    def _byte_in_attesa(self) -> bool:
        """C'è ancora qualche foto che non ha raggiunto lo store condiviso?

        Se sì, nessuna operazione parte. Vedi `self.spool`: è la regola in una
        riga, e questo metodo è il posto in cui è vera.
        """
        return bool(self.spool is not None and len(self.spool))

    def _cross_the_larder(self) -> Optional[Dict[str, Any]]:
        """Fai salire i byte che aspettano, **prima** di qualunque parola.

        Chiamata da `_seated()` appena la sessione si apre, come il ponte e
        subito prima di lui. Un fallimento non fa fallire la consegna in corso:
        la dispensa resta dov'è, `spool.last_refusal` dice perché, e le
        operazioni aspettano — che è il comportamento giusto, non un ripiego.
        """
        esito = None
        if self.spool is not None and len(self.spool):
            esito = self.spool.deliver()
        # IL SECONDO TEMPO: i timbri, DOPO i byte e per gli stessi motivi per
        # cui `_collect` aspetta un `head`. Mai un'eccezione da qui: un timbro
        # che non si lega non ferma né la dispensa né il ponte.
        self.bind_stamps()
        return esito

    def bind_stamps(self) -> Optional[Dict[str, Any]]:
        """Lega al nodo i timbri che questa persona ha emesso in questa stanza.

        Solo i suoi, solo qui: la voce nella dispensa porta server, stanza e
        persona, e il token è quello di questo scrivano — che esiste solo per
        un server nominato dal nodo (`app/scrivani.py`). I byte ancora nella
        dispensa non si chiedono: il nodo direbbe 404, e lo sappiamo già.
        """
        timbri = getattr(getattr(self, "spool", None), "timbri", None)
        if timbri is None or not len(timbri):
            return None
        from .timbro import node_stamp, post_stamp
        try:
            esito = timbri.bind(
                server=self.base_url, room=self.room_id,
                who=getattr(self, "who", None),
                post=post_stamp(self.base_url, self.room_id, self._token,
                                timeout=self.timeout),
                not_yet=self.spool.waiting(),
                # a un 409, il timbro che il nodo ha già: per la mensola, che
                # li mostra uno accanto all'altro (una lettura, mai una
                # sostituzione)
                theirs=node_stamp(self.base_url, self.room_id, self._token,
                                  timeout=self.timeout))
        except Exception as exc:          # noqa: BLE001 — legare non è urgente
            log.warning("i timbri non si sono legati: %s", exc)
            return None
        self.last_stamps = esito
        return esito

    def _cross_the_bridge(self) -> Optional[Dict[str, Any]]:
        """Consegna quello che aspettava, **prima** di qualunque cosa nuova.

        Prima, perché l'ordine è la sola cosa che il CRDT non può ricostruire da
        solo: una correzione di ieri consegnata dopo quella di oggi perderebbe
        contro di essa, e sarebbe la risposta giusta a una domanda posta male.

        Chiamata da `_seated()` appena la sessione si apre — cioè al rientro, che
        è l'unico momento in cui ha senso.
        """
        if self.bridge is None or not self.bridge.pending():
            return None

        def manda(op: Dict[str, Any]):
            self.session.send("op", op)
            esito = self._outcome_of(op)
            return bool(esito.get("applied")), str(esito.get("reason") or "")

        return self.bridge.deliver(manda)

    def _result_of(self, op: Dict[str, Any]) -> None:
        """L'ack di QUESTA operazione, o l'eccezione che dice perché no."""
        payload = self._outcome_of(op)
        if payload.get("applied"):
            return
        raise RoomRefused(
            f"the room did not apply {op.get('op')} {op.get('id')}: "
            f"{payload.get('reason') or 'no reason given'}")

    def _outcome_of(self, op: Dict[str, Any]) -> Dict[str, Any]:
        def is_ours(message: Dict[str, Any]) -> bool:
            """L'`op_result` di QUESTA operazione e non di un'altra.

            Il relay rimanda l'operazione dentro la risposta (`payload.op`), e
            questa è la ragione per cui quel campo vale la pena: in una sessione
            tenuta le risposte possono accumularsi, e contare invece di
            riconoscere produce uno sfasamento di uno — misurato."""
            answered = (message.get("payload") or {}).get("op")
            if not isinstance(answered, dict):
                # un relay che non rimanda l'operazione: si torna a contare, che
                # è quello che si faceva prima e che qui è il ripiego onesto
                return True
            return (answered.get("op") == op.get("op")
                    and answered.get("id") == op.get("id")
                    and answered.get("node_id") == op.get("node_id")
                    and answered.get("field") == op.get("field"))

        message = self.session.await_answer("op_result", matches=is_ours)
        payload = message.get("payload") or {}
        kind = message.get("type")
        if kind == "denied":
            raise self._access(payload.get("reason")
                               or "the room refused the write")
        if kind == "error":
            raise RoomRefused(payload.get("detail") or "the room errored")
        return payload

    def close(self) -> None:
        """Lascia il tavolo. Esplicito, perché il ciclo di vita lo è."""
        self.session.close()

    def _drain_join(self, socket: Any) -> Optional[Dict[str, Any]]:
        """Read the three join frames, BELIEVE the first, and KEEP the snapshot.

        `host_info.can_write` is the room telling you at the door what you may
        do. Checking it turns "the assistant said it saved and nothing appeared"
        into a sentence somebody can act on — and it costs one field of a frame
        we have to read anyway.

        AND THE SNAPSHOT IS RETURNED rather than discarded. It was being thrown
        away, and the cost of that showed up in the live round of 23 September:
        validating a field in a ROOM answered «non trovo la US 3015 in questo
        grafo», because `has_node`/`node` fell through to the local container —
        which of course does not have a unit that was written to the room. The
        room sends its whole document at the door; not reading it meant opening
        a second, impossible question.
        """
        snapshot = None
        for _ in self.JOIN_FRAMES:
            message = self._recv(socket)
            if message.get("type") == "snapshot":
                snapshot = message.get("payload") or {}
                continue
            if message.get("type") != "host_info":
                continue
            payload = message.get("payload") or {}
            if payload.get("can_write") is False:
                raise self._access(
                    f"this room is read-only for you (role "
                    f"{payload.get('role') or 'unknown'})")
        return snapshot

    def _await_result(self, socket: Any, op: Dict[str, Any]) -> None:
        """Read until THIS operation is answered.

        The relay fans out other people's operations and presence on the same
        socket, so the answer is not necessarily the next frame. Skipping until
        `op_result` is what makes this correct in a room with somebody else in it
        — and a room with somebody else in it is the whole point of a room.
        """
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            message = self._recv(socket)
            kind = message.get("type")
            payload = message.get("payload") or {}
            if kind == "op_result":
                if payload.get("applied"):
                    return
                raise RoomRefused(
                    f"the room did not apply {op.get('op')} {op.get('id')}: "
                    f"{payload.get('reason') or 'no reason given'}")
            if kind == "denied":
                raise self._access(payload.get("reason")
                                   or "the room refused the write")
            if kind == "error":
                raise RoomRefused(payload.get("detail") or "the room errored")
            # anything else is somebody else's news: not ours to act on
        raise TimeoutError(
            f"no answer from the room for {op.get('op')} {op.get('id')} "
            f"within {self.timeout}s")

    @staticmethod
    def _recv(socket: Any) -> Dict[str, Any]:
        raw = socket.recv()
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8", "replace")
        try:
            message = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        return message if isinstance(message, dict) else {}

    # Reads go to the fallback when there is one: on a field node the local
    # container is the copy that is always there.
    def update(self, node_id: str, fields: Dict[str, Any], *,
               author: Optional[str],
               process: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Field writes into the room — one connection, one ack read per field.

        THE DIFFERENCE FROM `apply`, and it is why this does not reuse
        `_await_result`: for a creation a refused operation is a failure, and
        raising is right. For an update a refused field is often the merge
        WORKING — `stale` means somebody else wrote that box more recently and
        the room is correct to keep their value; `idempotent` means the value is
        already what we are sending. Aborting a whole scheda on the first
        `stale` would throw away eleven good fields because of one.

        So the outcomes are COLLECTED and handed back, and only two things
        raise: a node that is not there (`_raise_if_absent` — that is an update
        of something that does not exist, not a merge) and a refusal about the
        person rather than the value (`denied`, which `_await_outcome` lets
        through as `RoomRefused`).

        Unreachable falls back to the local container, exactly as `apply` does:
        offline-first means the network is the optional part.
        """
        # ONE stamp for the whole act, not one per field: a scheda saved in one
        # gesture is one moment, and giving twelve fields twelve timestamps
        # would invent an order between boxes that nobody filled in sequence.
        stamp = _op_now()
        ops: List[Dict[str, Any]] = []
        for name, value in fields.items():
            op: Dict[str, Any] = {"op": "update_field", "node_id": node_id,
                                  "field": addressable(name), "ts": stamp}
            if value is None:
                op["remove"] = True
            else:
                op["value"] = value
            ops.append(op)
        if not ops:
            return []
        # …and the D7 LAST, for the reason `LocalWriter.update` states at
        # length: an act that the room refuses must not leave a record saying it
        # happened. Sent last means never sent at all in that case.
        if process:
            ops.append({"op": "add_node", "id": process["id"], "node": process,
                        "ts": stamp})

        try:
            outcomes = self._send_updates(ops)
        except RoomRefused as refusal:
            self.degraded = True
            self.last_refusal = str(refusal)
            raise
        except Exception as exc:                      # unreachable, timeout, TLS
            self.degraded = True
            self.last_refusal = f"{type(exc).__name__}: {exc}"
            self._to_the_bridge(ops, why=self.last_refusal)
            if self.fallback is not None:
                return self.fallback.update(node_id, fields, author=author,
                                            process=process)
            raise
        self.degraded = False
        self.last_refusal = None
        _raise_if_absent(node_id, outcomes)
        return outcomes

    def _send_updates(self, ops: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Come sopra, ma un campo rifiutato NON solleva: torna nell'esito."""
        self._seated()
        self._bytes_before_words()
        outcomes: List[Dict[str, Any]] = []
        for op in ops:
            if op["op"] == "add_node" and _absent(outcomes):
                # the unit is not in the room: the act did not happen, so
                # its record does not get sent. The caller raises.
                break
            self.session.send("op", op)
            payload = self._outcome_of(op)
            if op["op"] == "update_field":
                outcomes.append({"field": op["field"],
                                 "applied": bool(payload.get("applied")),
                                 "reason": payload.get("reason")})
            elif not payload.get("applied"):
                # the D7 that records the act. A refused process node means
                # the act itself did not get recorded, and an unattributable
                # change is the one thing this service does not produce.
                raise RoomRefused(
                    f"the room did not record the act: "
                    f"{payload.get('reason') or 'no reason given'}")
        return outcomes

    def _await_outcome(self, socket: Any, op: Dict[str, Any]) -> Dict[str, Any]:
        """Read until THIS operation is answered, and RETURN the answer.

        `_await_result`'s twin, and deliberately a twin rather than a flag on
        it: that one's contract is «raise unless it landed» and `apply` depends
        on exactly that. What is shared is the skipping — the relay fans out
        other people's operations and presence on the same socket, so the answer
        is not necessarily the next frame.
        """
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            message = self._recv(socket)
            kind = message.get("type")
            payload = message.get("payload") or {}
            if kind == "op_result":
                return payload
            if kind == "denied":
                # about the PERSON, not the value: it aborts.
                raise self._access(payload.get("reason")
                                   or "the room refused the write")
            if kind == "error":
                raise RoomRefused(payload.get("detail") or "the room errored")
        raise TimeoutError(
            f"no answer from the room for {op.get('op')} "
            f"{op.get('node_id') or op.get('id')} within {self.timeout}s")

    # ── LA LISTA DI OPERAZIONI: seduti, o da corrispondente ────────────────

    @property
    def posture(self) -> str:
        """`desk` se la sessione è tenuta, `field` altrimenti — la stessa
        lettura di `postureOf` (web/room.js) su `/health.seated`."""
        return "desk" if self.session.seated else "field"

    def send(self, ops: List[Dict[str, Any]], *,
             author: Optional[str]) -> List[Dict[str, Any]]:
        """La lista, nella stanza — per la via che la postura consente.

        **Seduti**: sul socket della sessione tenuta, un `op` per volta e il suo
        `op_result` letto prima del successivo, come `update`. Un rifiuto per
        campo (`stale`, `idempotent`) torna nell'esito e non interrompe: è il
        merge che funziona. `denied` solleva: riguarda la persona.

        **Corrispondente** (la sessione non si apre: rete, relay giù): la lista
        va IN CODA sul ponte — pari pari, con il suo `ts` —, nel container
        locale perché il nodo sappia rispondere su ciò che ha appena scritto, e
        poi si prova a consegnare la coda dalla porta REST della stanza
        (`POST /v1/rooms/{id}/ops`) a pacchi della dimensione che la porta
        dichiara. Se nemmeno la porta risponde, la coda aspetta il prossimo
        rientro, che la attraversa prima di ogni cosa nuova.

        Nessuna delle due vie cambia la lista: è la stessa, e la stanza la
        applica con lo stesso `em.apply_op`.
        """
        if not ops:
            return []
        try:
            outcomes = self._send_seated(ops)
        except RoomRefused as refusal:
            self.degraded = True
            self.last_refusal = str(refusal)
            raise
        except Exception as exc:                      # unreachable, timeout, TLS
            self.degraded = True
            self.last_refusal = f"{type(exc).__name__}: {exc}"
            return self._send_as_correspondent(ops, author=author,
                                               why=self.last_refusal)
        self.degraded = False
        self.last_refusal = None
        return outcomes

    def _send_seated(self, ops: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        self._seated()
        self._bytes_before_words()
        outcomes: List[Dict[str, Any]] = []
        for op in ops:
            self.session.send("op", op)
            payload = self._outcome_of(op)
            outcomes.append(outcome_of(op, payload.get("applied"),
                                       payload.get("reason"),
                                       payload.get("fields")))
        return outcomes

    def _send_as_correspondent(self, ops: List[Dict[str, Any]], *,
                               author: Optional[str],
                               why: str) -> List[Dict[str, Any]]:
        """In coda, nel container, e poi dalla porta REST se risponde."""
        self._to_the_bridge(ops, why=why)
        outcomes: List[Dict[str, Any]] = []
        if self.fallback is not None:
            outcomes = self.fallback.send(ops, author=author)
        else:
            outcomes = [outcome_of(op, False, "queued") for op in ops]
        try:
            self.last_rest = self.deliver_by_rest()
        except Exception as exc:          # noqa: BLE001 — la coda resta lì
            log.info("la porta REST non ha preso la coda: %s", exc)
            self.last_rest = {"delivered": 0, "stopped": f"{type(exc).__name__}: {exc}"}
        for item in outcomes:
            item["queued"] = True
        return outcomes

    def role_by_rest(self) -> Dict[str, Any]:
        """Il ruolo di questa persona chiesto alla porta REST (`GET
        /v1/rooms/{id}` → `your_role`), per quando il socket non si apre.

        È il caso del CAMPO: una rete che lascia passare l'HTTP e non il
        websocket, o un telefono che consegna e se ne va. Senza questa domanda
        «entrare» falliva come una rete che manca anche con la porta aperta.
        Torna `{status, role}`; status 0 = nessuna risposta.
        """
        import urllib.error

        request = urllib.request.Request(
            f"{self.base_url}/v1/rooms/{urllib.parse.quote(self.room_id)}",
            headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as answer:
                body = json.loads(answer.read() or b"{}")
                return {"status": answer.status, "role": body.get("your_role")}
        except urllib.error.HTTPError as refusal:
            detail = _said(refusal.read().decode("utf-8", "replace"))[:200]
            if refusal.code in (401, 403):
                self._access(f"la porta REST della stanza ha rifiutato "
                             f"({refusal.code}): {detail}")
            return {"status": refusal.code, "role": None, "detail": detail}
        except (urllib.error.URLError, OSError):
            return {"status": 0, "role": None}

    def deliver_pending(self) -> Dict[str, Any]:
        """Consegna ADESSO la coda di questa persona per questa stanza.

        Seduti se la porta si apre (il rientro attraversa ponte e dispensa,
        nell'ordine della regola), dalla porta REST se il socket non c'è. Il
        token è quello dell'ultima richiesta (`renew`): una coda accodata ieri
        parte con la firma di oggi, e se la firma di oggi non basta più — ruolo
        tolto — la coda RESTA, e il rifiuto sale come `AccessRefused` perché la
        persona lo legga.
        """
        # UNA CONSEGNA ALLA VOLTA per scrivano: il corriere delle raffiche
        # (`keep_delivering`) e un «consegna ora» che partono insieme dalla
        # porta REST leggerebbero la stessa coda e la manderebbero due volte.
        with self._deliver_lock():
            return self._deliver_pending_locked()

    def _deliver_lock(self) -> Any:
        lock = self.__dict__.get("_deliver_lock_")
        if lock is None:
            lock = self.__dict__.setdefault("_deliver_lock_", threading.RLock())
        return lock

    def _deliver_pending_locked(self) -> Dict[str, Any]:
        # «consegna ora» vale anche per i timbri. Prima di tutto e senza
        # condizioni: quelli i cui byte sono ancora nella dispensa restano
        # indietro da soli (`not_yet`), e il rientro qui sotto li riprende.
        self.bind_stamps()
        before = len(self.bridge) if self.bridge is not None else 0
        if not before:
            return {"delivered": 0, "left": 0, "via": None, "stopped": None}
        refusals = getattr(self, "access_refusals", 0)
        via = "socket"
        try:
            with self._seat_lock():
                was = self.session.seated
                self._seated()
                if was and not self._byte_in_attesa():
                    self._crossed = self._cross_the_bridge()
        except AccessRefused:
            raise
        except Exception:                 # noqa: BLE001 — il socket non c'è
            via = "rest"
            self.last_rest = self.deliver_by_rest()
        self._delivered(before, via)
        left = len(self.bridge)
        stopped = self.bridge.last_refusal
        if getattr(self, "access_refusals", 0) > refusals:
            raise AccessRefused(self.last_access_refusal or stopped
                                or "the room refused the queue")
        return {"delivered": before - left, "left": left, "via": via,
                "stopped": stopped}

    def deliver_by_rest(self) -> Optional[Dict[str, Any]]:
        """Consegna la coda del ponte dalla porta REST, a pacchi, in ordine.

        La porta risponde 200 anche per ciò che rifiuta (`refused` nel corpo:
        «a refusal is not an error» — `stale` e `idempotent` SONO la risposta
        convergente, e rimandarli li farebbe rifiutare per sempre). Quindi un
        pacco che ha avuto un 200 esce dalla coda tutto; un 413 abbassa la
        dimensione al numero che la porta dice e riprova; qualunque altra
        cosa ferma la coda dov'è.
        """
        if self.bridge is None or not len(self.bridge):
            return None
        if self._byte_in_attesa():
            # PRIMA I BYTE, POI LE PAROLE — la stessa regola del socket
            return {"delivered": 0, "stopped": "bytes first"}

        def post(batch: List[Dict[str, Any]]) -> Dict[str, Any]:
            return self._post_ops(batch)

        return self.bridge.deliver_batches(post, size=lambda: self.ops_batch)

    def _post_ops(self, batch: List[Dict[str, Any]]) -> Dict[str, Any]:
        import urllib.error

        url = (f"{self.base_url}/v1/rooms/"
               f"{urllib.parse.quote(self.room_id)}/ops")
        request = urllib.request.Request(
            url, method="POST",
            data=json.dumps({"ops": batch}).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as answer:
                raw = answer.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as refusal:
            detail = refusal.read().decode("utf-8", "replace")
            if refusal.code == 413:
                declared = _declared_batch(detail)
                if declared and declared < len(batch):
                    self.ops_batch = declared
                    raise BatchTooLarge(declared) from None
            if refusal.code in (401, 403):
                raise self._access(f"la porta REST della stanza ha rifiutato "
                                   f"({refusal.code}): {_said(detail)[:200]}") from None
            raise

    def has_node(self, node_id: str) -> bool:
        """Asks the ROOM first — see `node` for the round trip that showed why."""
        return self.node(node_id) is not None

    def _document(self) -> Dict[str, Any]:
        """Il documento della stanza, chiesto dalla sessione che c'è già.

        Estratto da `_snapshot_node` il 6 ottobre, quando la seconda domanda sul
        documento è arrivata: due `request_snapshot` scritti a mano sono due
        posti da cui sbagliare la forma della risposta.
        """
        self._seated(write=False)
        self.session.send("request_snapshot", {})
        answer = self.session.await_answer("snapshot")
        if answer.get("type") == "denied":
            raise self._access(str((answer.get("payload") or {}).get("reason")
                                   or "the room refused to send its document"))
        if answer.get("type") == "error":
            # un documento negato NON è un documento vuoto: un elenco di zero
            # unità che sembra vero è la bugia peggiore che una lettura possa dire
            raise RoomRefused(str((answer.get("payload") or {}).get("reason")
                                  or (answer.get("payload") or {}).get("detail")
                                  or "the room refused to send its document"))
        return ((answer.get("payload") or {}).get("doc")) or {}

    def units(self) -> List[Dict[str, Any]]:
        """Le unità della STANZA. La forma la decide `units_of`."""
        return units_of(self._document())

    def choices(self) -> Dict[str, List[Dict[str, Any]]]:
        """Periodi, attività e foto della STANZA (`choices_of`)."""
        return choices_of(self._document())

    def mappa(self) -> Dict[str, Any]:
        """I luoghi e i tagli della STANZA, con le impronte (`mappa.map_of`)."""
        from .mappa import map_of
        return map_of(self._document())

    def document(self) -> Dict[str, Any]:
        """Il documento della STANZA, per chi deve leggerne un nodo."""
        return self._document()

    def section(self) -> Dict[str, Any]:
        """La sezione attiva della STANZA; il container locale se non risponde.

        È lo stato su cui la ricetta si risolve: la 3018 che una scheda cita
        si cerca dove la 3018 è — nella stanza.
        """
        try:
            return active_section(self._document())
        except RoomRefused:
            # UNA PORTA CHIUSA NON SI RIEMPIE COL CONTAINER LOCALE: a chi la
            # stanza ha detto di no non si risponde con un altro grafo.
            raise
        except Exception:                             # unreachable
            if self.fallback is not None:
                return self.fallback.section()
            raise

    def _snapshot_node(self, node_id: str) -> Optional[Dict[str, Any]]:
        """Un nodo, letto dal documento della stanza.

        **Questa docstring diceva il contrario fino al 26 settembre**, e vale la
        pena tenerne la frase: «one socket per read is the same posture the
        writes take: this assistant is a CORRESPONDENT, it does not keep a seat
        in the room, and holding a socket open to answer a question later would
        put a phone in a pocket into the roster».

        Era coerente e sbagliata. Un telefono in tasca **deve** stare nel
        roster: è quello che rende sensata la parola «stanza», ed è l'invariante
        di progetto. Adesso la sessione c'è, e la domanda si fa da dentro:
        `request_snapshot` invece di una connessione nuova.
        """
        doc = self._document()
        for section in (doc.get("graphs") or {}).values():
            for node in section.get("nodes") or []:
                if node.get("id") == node_id:
                    return node
        return None

    def node(self, node_id: str) -> Optional[Dict[str, Any]]:
        """From the ROOM, and only from the local container when it cannot.

        Until 23 September this read the local container always, and the
        consequence was measured rather than imagined: validating a field on a
        unit that lives in the room answered «non trovo la US 3015 in questo
        grafo». The room is where the unit is; the room is what gets asked.

        Unreachable falls back, like everything else here: offline-first means
        the network is the optional part.
        """
        try:
            found = self._snapshot_node(node_id)
        except RoomRefused:
            raise
        except Exception:                             # unreachable
            return self.fallback.node(node_id) if self.fallback else None
        if found is not None:
            return found
        return self.fallback.node(node_id) if self.fallback else None

    def study_name(self) -> Optional[str]:
        return self.fallback.study_name() if self.fallback else self.room_id

    def count_units(self) -> int:
        return self.fallback.count_units() if self.fallback else 0

    def answer(self, question: str) -> str:
        if self.fallback:
            return self.fallback.answer(question)
        return "Non riesco a leggere il grafo da qui."


def writer_from_env(environ: Optional[Dict[str, str]] = None, *,
                    spool: Optional[Spool] = None,
                    local: Optional["LocalWriter"] = None) -> GraphWriter:
    """A room when the node names one, the local container otherwise.

    Never silent in either direction: `/health` says which is answering, because
    "did what I just said reach the others?" is the first question anybody asks
    about a field assistant.
    """
    env = dict(environ if environ is not None else os.environ)
    # LA DISPENSA, se questo nodo ne ha una. PASSATA, non dedotta qui: è la
    # stessa lezione del ponte due notti fa. `main.py` la costruisce una volta
    # sola e la dà sia allo scrivano sia ai tool, perché due istanze sulla
    # stessa directory sarebbero due processi con la stessa coda — il difetto
    # che il `flock` di `bridge.py` esiste per chiudere, riaperto un metro più
    # in là. Costruita qui solo se nessuno l'ha passata (un nodo che non usa
    # `main.py`, e i test).
    if spool is None:
        spool = spool_from_env(env)
    # IL CONTAINER LOCALE È UNO SOLO, e dal 2 ottobre si può passare: la rotta
    # che ripunta il nodo costruisce uno scrivano nuovo e deve dargli **lo
    # stesso** container, non un secondo oggetto sullo stesso file. Due
    # `LocalWriter` sullo stesso `em.json` sono due lettori-scrittori senza un
    # lucchetto fra loro, che è il difetto che `bridge.py` ha già pagato una
    # volta.
    if local is None:
        local = LocalWriter(container_path(env),
                            study=stratifield("STUDY", env) or "Scavo")

    # A HANDOFF LINK is the way in now (`app/handoff.py`): one string, no
    # credential, and the node signs in for itself. It wins over the split
    # variables because it is the thing a person was HANDED — if both are set,
    # the link is the more recent intention.
    link = stratifield("HANDOFF", env)
    if link:
        from .handoff import HandoffError, parse as parse_handoff
        try:
            where = parse_handoff(link)
        except HandoffError as exc:
            raise RuntimeError(
                f"EM_STRATIFIELD_HANDOFF is not a handoff link: {exc}") from None
        token = stratifield("TOKEN", env)
        if not token:
            # Deliberately NOT signing in from here: `writer_from_env` is called
            # at import on a node that may be headless, and opening a browser as
            # a side effect of a module load is the kind of thing that hangs a
            # service at boot. The sign-in belongs to the command that follows a
            # link (`handoff.writer_from_link`), where a person is present.
            raise RuntimeError(
                "a handoff link is configured but no token: run the assistant's "
                "sign-in (it follows the link and gets one), or set "
                "EM_STRATIFIELD_TOKEN for a headless node.")
        made = RoomWriter(where["server"], where["room"], token, fallback=local,
                          bridge=bridge_for(local.path, where["room"]),
                          spool=spool)
        made.seat_mode = seat_mode_from_env(env)
        return made

    base = (env.get("EM_SERVER_URL") or "").strip()
    room = stratifield("ROOM", env)
    token = stratifield("TOKEN", env)
    if base and room:
        if not token:
            raise RuntimeError(
                "a room is configured but no token: the assistant writes as a "
                "verified person or it does not write. Set EM_STRATIFIELD_TOKEN, "
                "or unset EM_SERVER_URL to work on the local container.")
        # IL PONTE ACCANTO AL CONTAINER: le due cose vivono la stessa vita, e
        # un nodo di cui si salva il volume si porta dietro sia la copia sia
        # quello che deve ancora partire.
        made = RoomWriter(base, room, token, fallback=local,
                          bridge=bridge_for(local.path, room), spool=spool)
        made.seat_mode = seat_mode_from_env(env)
        return made
    return local


def describe(writer: Any) -> str:
    if isinstance(writer, RoomWriter):
        # "degraded" with no reason is a status light with no label: the first
        # question anybody asks a field node is WHY, and `/health` is where they
        # ask it.
        state = ""
        if writer.degraded:
            why = f": {writer.last_refusal}" if writer.last_refusal else ""
            state = f" (degraded, writing locally{why})"
        # IL PONTE VA DETTO, e non solo quando è vuoto: una coda che non si
        # svuota è un lavoro che non è ancora arrivato a nessuno, e finché
        # nessuno la nomina somiglia a un servizio che funziona. Se non c'è
        # affatto — un `RoomWriter` costruito a mano, senza container locale —
        # lo dice anche quello, perché «nessun ponte» è una configurazione e non
        # un dettaglio.
        # LA DISPENSA VA DETTA COME IL PONTE, e per lo stesso motivo: dei byte
        # che non sono ancora saliti sono un lavoro che non è arrivato a
        # nessuno, e finché nessuno li nomina somiglia a un servizio che
        # funziona. In più tengono ferme le operazioni, e chi legge `/health`
        # deve poter capire PERCHÉ la coda non si svuota.
        dispensa = ""
        if writer.spool is not None and len(writer.spool):
            stato = writer.spool.describe()
            fermo = (f", ferma su {stato['stuck_because']}"
                     if stato["stuck_because"] else "")
            dispensa = (f" · larder: {stato['waiting']} photos waiting "
                        f"({stato['bytes'] / 1024:.0f} KB){fermo}")
        if writer.bridge is None:
            ponte = " · no bridge (a dropped write is lost)"
        else:
            in_attesa = len(writer.bridge)
            ponte = ""
            if in_attesa:
                perche = writer.bridge.last_refusal
                ponte = (f" · bridge: {in_attesa} waiting"
                         + (f", stuck on {perche}" if perche else ""))
        return f"room {writer.room_id} at {writer.base_url}{state}{dispensa}{ponte}"
    if isinstance(writer, LocalWriter):
        return f"local container ({writer.path})"
    return type(writer).__name__


def rooms_listed(dial: str, bearer: str, timeout: float = 8.0):
    """Le stanze in cui chi porta questo token ha un ruolo (`GET /v1/rooms` del
    server, già filtrato dall'ACL). Una LETTURA, non una via al grafo: sta qui
    perché questo modulo è quello che parla con la stanza (test_one_write_path).
    Torna `(status, elenco)`; status 0 = nessuna risposta."""
    import urllib.error

    asked = urllib.request.Request(f"{dial.rstrip('/')}/v1/rooms",
                                   headers={"Authorization": f"Bearer {bearer}",
                                            "Accept": "application/json"})
    try:
        with urllib.request.urlopen(asked, timeout=timeout) as answer:
            return answer.status, json.loads(answer.read() or b"[]")
    except urllib.error.HTTPError as no:
        return no.code, []
    except (urllib.error.URLError, OSError):
        return 0, []
