"""The seven tools — the first clients of the contract.

Grown from Elisa Dalla Longa's field card (design note §4): a thick forex card
with colour-coded voice commands, an accessibility artefact that doubles as the
command specification. The commands on it ARE the intents below, in the words a
person says with their hands in the soil.

| said in the field | tool | what changes |
|---|---|---|
| "crea una nuova scheda" | `create_su` | a StratigraphicUnit in the graph |
| "in che progetto sto lavorando" | `which_project` | nothing — it answers |
| "questa foto è per la US 12" | `attach_photo_to_su` | bytes in the store, a resource on the unit |
| "ti passo delle foto" | `ingest_photos` | bytes in the store, queued to a unit |
| "cosa abbiamo registrato nel saggio B" | `query_kg` | nothing — it answers from the graph |
| "costruisci il modello 3D di questa US" | `build_model` | the node reconstructs; a model and its provenance appear |

The sixth is the newest and the odd one out: it is the only tool whose service
is not this process. It ASKS the node (`/v1/photogrammetry`) and reads the answer
back — which is what a voice should do with an act that takes minutes and needs
an engine.

**Every write goes through s3Dgraphy.** Not "mostly": the domain rule about what
a stratigraphic unit is, and what a resource attached to one means, lives in the
library and is not restated here. This module builds the delta by asking the
library to do the act on a scratch graph and reading what appeared — which is
also why a change in the library's node shape does not silently diverge from
what the field assistant writes.

**Everything is attributed.** The author is the ORCID of the token, stamped by
`invoke`; the act itself is a `crmdig:D7` process node, the same genesis record
the promotion arc uses. A record without a hand behind it is one nobody can
defend three years later, when it matters.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import authorship, exif
from .contract import (GraphDelta, Slot, ToolDescriptor, ToolRegistry,
                       ToolResult, stable_id)
from .spool import verify as spool_verify

log = logging.getLogger("stratigraph.tools")

#: The DTC term for "this was made by that act". Not a word invented here: it is
#: the one `s3dgraphy.publication` already uses for a genesis event.
DTC_PROCESS = "dtc_process"

def unit_id_for(number: str) -> str:
    """The id of a stratigraphic unit, from its number — in ONE place.

    `create_su` has always used `f"US{number}"`, a readable id rather than a
    `stable_id` hash, and that is kept: it is what is already in every graph
    this assistant has written, and re-minting would orphan them.

    IT LIVES HERE because `update_su` needs the SAME answer. Written twice it
    was wrong immediately: the second copy said `stable_id("us", number)`, and
    every update was refused with «non è in questo grafo» against a unit that
    had just been created two lines above. Caught by a test; it would have been
    a scheda that silently refused to save.

    KNOWN LIMIT, inherited and declared: the id does not carry `sito`/`area`,
    though `create_su` stores both in `data`. So two areas with a unit «1» are
    one node. That is pre-existing behaviour of this service, not a decision
    taken tonight, and changing it re-mints ids.
    """
    return f"US{str(number).strip()}"


#: Il prefisso con cui QUESTO servizio conia l'id di un'unità (`unit_id_for`):
#: un client che manda l'id invece del numero («US1») sta dicendo l'unità 1.
_MINTED_PREFIX = "US"
#: Che cosa è un numero d'unità: comincia con una cifra, senza spazi —
#: «3018», «12a», «1001.2», «3014-bis». «3 · da B …» non lo è.
_UNIT_NUMBER = re.compile(r"\d+(?:[./-]?[0-9A-Za-z]+)*")


class NotAUnitNumber(ValueError):
    """Un riferimento a un'unità che non si riduce a un numero. La frase è il
    messaggio: chi la raccoglie la dice, non conia un'unità nuova."""


def unit_prefix(scheda: Any) -> str:
    """Il prefisso con cui la definizione scrive il numero: il testo del
    pattern della chiave umana PRIMA del campo dell'unità («US {us} — …» →
    «US»). Vuoto quando il pattern non comincia con l'unità (`{identifier}`)."""
    if scheda is None:
        return _MINTED_PREFIX
    pattern = str(((scheda.raw.get("identity") or {}).get("human_key") or {})
                  .get("pattern") or "")
    slot = f"{{{scheda.unit_field}}}" if scheda.unit_field else ""
    if not slot or slot not in pattern:
        return ""
    before = pattern[:pattern.index(slot)]
    return "" if "{" in before else before.strip()


def unit_number(said: Any, scheda: Any = None) -> str:
    """Il NUMERO di un'unità da come la si è scritta — in UN posto.

    «US1», «us 1», «US 1» e «1» sono la stessa unità: il prefisso della
    definizione (`unit_prefix`) e quello dell'id che questo servizio conia si
    tolgono, maiuscole o no, con o senza spazio. Lo usano la scheda
    (`operazioni._resolve_item`), la voce (`relate_su`) e il widget del
    browser, che lo chiede al servizio (`GET /v1/schede/{id}/numero`).

    **Perché qui.** Fino al 12 ottobre lo toglieva solo il widget
    (`bareNumber`); il servizio no, e «US1» mandato da un client o detto a
    voce diventava l'id `USUS1` — un'unità fantasma «segnata da compilare»,
    con l'arco che puntava lei invece della US 1 (prova 4 del tavolo).

    Un valore che non si riduce a un numero è RIFIUTATO (`NotAUnitNumber`),
    non trasformato in un'unità nuova. Una definizione il cui pattern non ha
    un prefisso (iDAI.field: `{identifier}`) ha identificativi liberi, non
    numeri: lì si toglie solo l'id coniato davanti a un numero, e il resto
    passa com'è.
    """
    text = str(said if said is not None else "").strip()
    if not text:
        raise NotAUnitNumber("un riferimento a un'unità senza numero")
    prefix = unit_prefix(scheda)
    for known in dict.fromkeys(p for p in (prefix, _MINTED_PREFIX) if p):
        if text.lower().startswith(known.lower()):
            rest = text[len(known):].strip()
            if _UNIT_NUMBER.fullmatch(rest):
                return rest
    if _UNIT_NUMBER.fullmatch(text) or not prefix:
        return text
    raise NotAUnitNumber(
        f"«{text}» non è il numero di un'unità: scrivi il numero, "
        f"«3» o «{prefix} 3». Non la segno come un'unità nuova.")


def number_from_unit_id(node_id: str, name: str = "") -> str:
    """Il numero di un'unità, dal suo id — l'inverso di `unit_id_for`.

    STA QUI accanto al suo gemello per la stessa ragione che la docstring sopra
    racconta: scritto altrove sarebbe la seconda copia, e la seconda copia era
    già sbagliata la prima volta.

    Serve a riaprire una scheda su un'unità che esiste: la superficie ha un id e
    un nome, gli attrezzi vogliono il NUMERO, e `update_su` rifiuta un numero
    che non corrisponde a nessun nodo — che è la sua virtù, non un ostacolo da
    aggirare con un'euristica.

    `""` quando l'id non è stato coniato da `unit_id_for`: succede con i grafi
    importati, e allora il numero non si indovina. Chi chiama lo dice invece di
    proporre una scheda su un'unità sbagliata.
    """
    raw = str(node_id or "").strip()
    if raw.startswith("US") and raw[2:].strip():
        return raw[2:].strip()
    # IL REPERTO coniato da una scheda dei reperti (`operazioni.mint_unit_id`,
    # 25 dicembre 2026): `SF1` è il reperto 1. Solo se dopo c'è un numero.
    if raw.startswith("SF") and _UNIT_NUMBER.fullmatch(raw[2:].strip() or "-"):
        return raw[2:].strip()
    #: la forma che `create_su` dà al NOME, quando l'id viene da altrove
    label = str(name or "").strip()
    if label.upper().startswith("US ") and label[3:].strip():
        rest = label[3:].strip()
        # «US 12 capitello» (il nome che «Aggiungi il numero» può dare, 15
        # novembre): il numero è la prima parola, non tutto il resto
        # …e «US capitello» non ne porta uno
        first = rest.split()[0]
        return first if _UNIT_NUMBER.fullmatch(first) else ""
    return ""


# ── IL NUMERO SI LEGGE DAL NOME (E.D., 12 novembre 2026) ─────────────────────
#
# In EM l'identificatore di un'unità è il suo NOME (P1 is identified by). Il
# numero non si copia in un'altra chiave: niente `data.us`, né scritto né
# letto (una stanza importata con s3Dgraphy dev103 che lo porta ancora non si
# migra: qui lo si ignora). Il nome che l'importer PyArchInit costruisce
# (`{area}.{settore}.{unita_tipo}{us}` → `1.US2`, `1.1.US1`, `1.USM12`) dice
# già tipo e numero; l'area lo rende unico (in PyArchInit la chiave è sito +
# area + numero). La regola è quella di s3Dgraphy
# (`importer/unit_numbers.number_of_name`): l'ultimo componente dopo i punti,
# codice di un'unità + numero di un'unità. Si prende da là quando c'è; questa
# copia, tenuta uguale da un test, serve a un nodo con una s3Dgraphy di prima.

#: l'ultimo componente di un nome come codice + numero (`US1`, `USM-12`)
_NAME_CODE_NUMBER = re.compile(
    r"^(?P<code>[^\W\d_]+)[\s_-]*(?P<number>\d[0-9A-Za-z]*)$", re.UNICODE)


def _number_of_name_pinned(name: Any) -> Dict[str, Any]:
    from s3dgraphy.nodes.stratigraphic_node import KIND_OF_CODE
    from .unita import not_unit_codes, unit_types

    def known(code: str, table: List[str]) -> Optional[str]:
        # esatto, altrimenti l'UNICO che differisce solo per le maiuscole
        if code in table:
            return code
        low = [k for k in table if k.lower() == code.lower()]
        return low[0] if len(low) == 1 else None

    text = str(name if name is not None else "").strip()
    m = _NAME_CODE_NUMBER.match(text.rsplit(".", 1)[-1].strip())
    if not m:
        return {"status": "ambiguous", "reason": "no code and number"}
    code, number = m.group("code"), m.group("number")
    other = known(code, list(not_unit_codes()))
    if other is not None:
        return {"status": "not_unit", "code": other}
    unit = known(code, list(dict.fromkeys([*unit_types()["units"], *KIND_OF_CODE])))
    if unit is None or not _UNIT_NUMBER.fullmatch(number):
        return {"status": "ambiguous", "reason": f"'{code}{number}'"}
    return {"status": "numbered", "number": number, "code": unit}


def _number_of_name(name: Any) -> Dict[str, Any]:
    try:
        from s3dgraphy.importer.unit_numbers import number_of_name
    except Exception:                                    # noqa: BLE001
        return _number_of_name_pinned(name)
    return number_of_name(name)


def name_number(name: Any) -> Tuple[str, str, str]:
    """`(codice, numero, prefisso)` dal NOME composto dell'importer: `1.US2` →
    `("US", "2", "1")`, `1.1.USM12` → `("USM", "12", "1.1")`. Solo un nome con
    un prefisso (il luogo che il template mette davanti): «US2» da solo, o
    «Strato 3», non è un nome dell'importer. `("", "", "")` quando il nome non
    dice un'unità numerata — non si indovina."""
    text = str(name if name is not None else "").strip()
    if "." not in text:
        return "", "", ""
    prefix = text.rsplit(".", 1)[0].strip()
    verdict = _number_of_name(text)
    if not prefix or verdict.get("status") != "numbered":
        return "", "", ""
    return str(verdict["code"]), str(verdict["number"]), prefix


#: un nome che COMINCIA con codice + numero, e dopo, se c'è, una parola libera:
#: «USM 12», «US 12 capitello», «USN-3» (15 novembre: i nomi che «Aggiungi il
#: numero» propone). Un nome dell'importer (`1.US2`) comincia con il luogo.
_HEAD_NUMBER = re.compile(
    r"^(?P<head>[^\W\d_]+[\s_-]*\d[0-9A-Za-z]*)(?:\s+(?P<rest>\S.*))?$", re.UNICODE)


def head_number(name: Any) -> Tuple[str, str]:
    """`(codice, numero)` da un nome che comincia con codice + numero di
    un'unità («USM 12», «US 12 capitello»), con la regola di s3Dgraphy
    (`number_of_name`) sulla testa; `("", "")` altrimenti — «Strato 3» no:
    «Strato» non è il codice di un'unità."""
    text = str(name if name is not None else "").split(" — ")[0].strip()
    m = _HEAD_NUMBER.match(text)
    if not m:
        return "", ""
    verdict = _number_of_name(m.group("head"))
    if verdict.get("status") != "numbered":
        return "", ""
    return str(verdict["code"]), str(verdict["number"])


def number_of_node(node: Dict[str, Any]) -> str:
    """Il NUMERO di un'unità della stanza, dal suo id e dal suo NOME: l'id
    coniato da `unit_id_for` («US3014»), il nome «US n — …» di `create_su`, e il
    nome composto dell'importer (`1.US2` → `2`). `""` quando niente di questo
    lo dice. `data.us` non si legge (E.D., 12 novembre 2026)."""
    node = node or {}
    found = number_from_unit_id(node.get("id"),
                                str(node.get("name") or "").split(" — ")[0])
    if found:
        return found
    return name_number(node.get("name"))[1] or head_number(node.get("name"))[1]


def area_of_unit(node: Dict[str, Any], nodes: Dict[str, Dict[str, Any]],
                 edges: Iterable[Dict[str, Any]]) -> Tuple[str, str]:
    """`(area, da dove)` di un'unità: il LUOGO di livello area in cui sta
    (`is_in_location` → un LocationNodeGroup con `data.level` = `area`: il suo
    nome), `"luogo"`; se il luogo non c'è, il PRIMO componente del prefisso del
    nome dell'importer (`1.1.US1` → `1`), `"nome"`; altrimenti `("", "")`."""
    nid = str((node or {}).get("id") or "")
    for e in edges:
        if e.get("edge_type") != "is_in_location" or str(e.get("source")) != nid:
            continue
        place = nodes.get(str(e.get("target"))) or {}
        data = place.get("data") if isinstance(place.get("data"), dict) else {}
        if str(data.get("level") or "") == "area" and str(place.get("name") or "").strip():
            return str(place["name"]).strip(), "luogo"
    prefix = name_number((node or {}).get("name"))[2]
    if prefix:
        return prefix.split(".")[0].strip(), "nome"
    return "", ""


#: gli zeri davanti al numero, che chi scava scrive («US 02», «US_03») e chi
#: parla non dice («la tre»)
_LEADING_ZEROS = re.compile(r"^0+(?=\d)")


def number_key(number: Any) -> str:
    """Il numero COME SI CONFRONTA (MICRO 18 dicembre 2026): senza gli zeri
    davanti, così «3» detto trova «US_03» scritto e «2» trova «US 02». Solo per
    confrontare: il nome resta come è scritto e il numero non si cambia (E.D.:
    i numeri non si cambiano e non si inventano). Lo stesso confronto della
    pagina (`widgets.numberKey`)."""
    return _LEADING_ZEROS.sub("", str(number if number is not None else "").strip())


def unit_key(node: Dict[str, Any], area: str = "") -> Tuple[str, str, str]:
    """La CHIAVE di un'unità: `(tipo, numero, area)`. Un conflitto è la stessa
    chiave su due unità: lo stesso tipo e lo stesso numero NELLA STESSA AREA
    (`1.US2` e `2.US2` non lo sono). Il tipo di un'unità coniata qui è «US»;
    `("", "", "")` per un'unità senza numero. Il numero della chiave è quello
    che si confronta (`number_key`): «US 02» e «US 2» hanno la stessa."""
    node = node or {}
    minted = number_from_unit_id(node.get("id"),
                                 str(node.get("name") or "").split(" — ")[0])
    if minted:
        return "US", number_key(minted), area
    code, number, _ = name_number(node.get("name"))
    if not number:
        code, number = head_number(node.get("name"))
    return (code, number_key(number), area) if number else ("", "", "")


def unit_label(node: Dict[str, Any], area: str = "") -> str:
    """Come si DICE un'unità importata col nome composto: «US 2 · area 1»
    (`1.US2`). `""` per ogni altra (una coniata qui si dice col prefisso della
    scheda e il numero, come prima)."""
    code, number, _ = name_number((node or {}).get("name"))
    if not number:
        return ""
    return f"{code} {number} · area {area}" if area else f"{code} {number}"


#: What `update_su` will not change, though the CRDT would let it. `name` is
#: derived from the unit number and is mentioned in other people's nodes; `id`
#: is the identity itself. Refused by name rather than silently dropped, because
#: a form that sent one and got a success would have been told a lie.
_NOT_UPDATABLE = frozenset({"name", "id", "node_type"})


def _now() -> str:
    from s3dgraphy.editorial import now_iso
    return now_iso()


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


def _note_write() -> None:
    """Questa richiesta ha scritto (`unita.wrote`): la barra dirà l'ora."""
    from .unita import note_write
    note_write()


def _process_node(kind: str, author: Optional[str], about: str,
                  detail: str = "") -> Dict[str, Any]:
    """The `crmdig:D7` that records the act.

    Deterministic id from what the act is ABOUT, so the same act asked twice is
    the same act — which is what makes a retry on a flaky field network safe.
    """
    node_id = stable_id(kind, about)
    return {
        "id": node_id,
        "node_type": DTC_PROCESS,
        "name": kind,
        "description": detail or f"{kind} · {about}",
        # `source` keeps the nickname (un nome solo, 30 November 2026): it is
        # PROVENANCE DATA written into every D7 in people's graphs and into the
        # room's oplog, not a label of this process. Changing it would split one
        # producer's history in two; it moves, if ever, with the namespace.
        # L'ATTO E IL PROGRAMMA (SF253, SF253c; E.D., 30 dicembre 2026): il
        # nome dell'atto in `act_name`, il programma che l'ha scritto in
        # `software`, e StratiField si dichiara col suo nome e la sua versione.
        # I D7 vecchi (l'atto in `software`, del 29 dicembre; `tool`, prima)
        # NON si convertono qui: li corregge `data_to_nodes.migrate` quando il
        # server o EMStudio convertono la stanza, con una versione nuova del
        # file. `act_of` li legge tutti.
        "data": {"created_by": author, "created_at": _now(),
                 "act_name": kind,
                 "software": [{"name": SOFTWARE_NAME,
                               **({"version": _app_version()} if _app_version() else {})}],
                 "source": "stratigraph-chatbot",
                 # s3Dgraphy dev28 (decision 12): the language a node is born in
                 # travels in the op, decided by its producer. This description is
                 # written by THIS code, in Italian: it is born `it`.
                 "lang": PROCESS_TEXT_LANG,
                 **_model_provenance()},
    }


#: come StratiField si dichiara nel `software` di un D7 (E.D., 30 dicembre 2026,
#: SF253c). Non è `source`, che resta il nome di prima per non spezzare la storia.
SOFTWARE_NAME = "StratiField"

#: i nomi che in `software` dicono un programma e mai un atto: StratiField, e il
#: nome che il `software` dei D7 ebbe per poche ore il 30 dicembre 2026
_PROGRAMS = frozenset({SOFTWARE_NAME, "stratigraph-chatbot"})


def _app_version() -> str:
    """La versione di StratiField, per il `software` del D7."""
    try:
        from importlib.metadata import version

        return version("stratifield")
    except Exception:  # noqa: BLE001 — una versione che non si legge non ferma un atto
        return ""


def act_of(data: Dict[str, Any]) -> str:
    """Il nome dell'atto di un D7 di questo nodo: `act_name` (SF253, 30 dicembre
    2026), e solo dopo le due forme vecchie: `software` (l'atto scritto il 29
    dicembre, prima che il programma ci andasse) e il `tool` di un D7 più
    vecchio. In `software` un programma (StratiField) non è mai l'atto: una
    stanza convertita lo porta lì (SF253c)."""
    named = (data or {}).get("act_name")
    if named:
        return str(named)
    listed = (data or {}).get("software")
    for entry in listed if isinstance(listed, list) else []:
        name = entry.get("name") if isinstance(entry, dict) else entry
        if name and str(name) not in _PROGRAMS:
            return str(name)
    tool = (data or {}).get("tool")
    return str(tool.get("name") if isinstance(tool, dict) else tool or "")


def _model_provenance() -> Dict[str, Any]:
    """CHI HA RISPOSTO, sull'atto (30 novembre 2026): se in questa richiesta
    ha risposto un modello — il nodo, o il ripiego locale — il processo lo
    porta, con la ricevuta del nodo (`model_call`) quando c'è. Gli stessi nomi
    che il nodo scrive nei fatti del DTC di un file depositato con quella
    ricevuta, così un atto e un file si leggono allo stesso modo."""
    from .intent import last_call

    call = last_call()
    if not call:
        return {}
    by = call.get("answered_by") or {}
    out: Dict[str, Any] = {}
    if by.get("id"):
        out["model"] = str(by["id"])
    if by.get("runs_at"):
        out["model_runs_at"] = str(by["runs_at"])
    if "sovereign" in by:
        out["model_sovereign"] = bool(by.get("sovereign"))
    if call.get("call_ref"):
        out["model_call"] = str(call["call_ref"])
    return out


#: the language of the sentences this service writes into its D7 (`_process_node`)
PROCESS_TEXT_LANG = "it"


# ── COME È NATO L'ARTEFATTO (1 dicembre 2026, decisioni di E.D.) ──────────────
#
# Il D7 di `_process_node` è l'atto EDITORIALE — «la foto legata alla US 12» —
# e non dice come la foto è nata. Il timbro DTC chiama `how` il processo che ha
# PRODOTTO l'artefatto (`dtc_had_output` verso la risorsa), e per un originale è
# un'acquisizione d'origine: un `dtc_acquisition` senza ingressi, la forma che
# `s3dgraphy/stamp/absorb.py` riconosce (`_is_origin_acquisition`).
#
# Per una FOTO lo dice l'EXIF, e si promuove solo questo: lo strumento (`Make`,
# `Model`, un nodo `dtc_device` con l'id che deriva s3Dgraphy, e `Software`) e
# l'istante di scatto (`DateTimeOriginal`, con l'offset se c'è) — distinto da
# `created_at`, che è quando la riga è stata scritta. La posizione resta in
# `source_fields`: senza un'incertezza dichiarata sarebbe un'asserzione più
# forte del dato (`app/exif.py`). Senza EXIF (WhatsApp, una schermata) niente
# processo: il timbro dirà che di questo artefatto non sa come è nato, ed è
# vero. Non si inventa uno strumento.
#
# Per una DETTATURA lo dice chi ha parlato: la registrazione, con la sua ora.

DTC_ACQUISITION = "dtc_acquisition"
DTC_DEVICE = "dtc_device"
EDGE_HAD_OUTPUT = "dtc_had_output"
EDGE_ON_DEVICE = "dtc_happened_on_device"

_EXIF_INSTANT = re.compile(r"(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})")
_OFFSET = re.compile(r"[+-]\d{2}:\d{2}")


def exif_instant(tags: Dict[str, Any]) -> Optional[str]:
    """`DateTimeOriginal` in ISO 8601, con `OffsetTimeOriginal` quando c'è.

    Senza offset l'istante resta SENZA fuso — è l'orologio della macchina, e
    attaccargli una `Z` vorrebbe dire dichiarare un fuso che nessuno ha detto.
    Una data storta (`0000:00:00 00:00:00`, che certe fotocamere scrivono) è
    nessuna data.
    """
    found = _EXIF_INSTANT.fullmatch(str((tags or {}).get("DateTimeOriginal") or "").strip())
    if not found or found.group(1) == "0000" or found.group(2) == "00":
        return None
    y, mo, d, h, mi, se = found.groups()
    instant = f"{y}-{mo}-{d}T{h}:{mi}:{se}"
    offset = str((tags or {}).get("OffsetTimeOriginal") or "").strip()
    return instant + offset if _OFFSET.fullmatch(offset) else instant


def _acquisition(about: str, output_id: str, author: Optional[str], *,
                 name: str, description: str, dtc_kind: Optional[str] = None,
                 technique: Optional[str] = None,
                 facts: Optional[Dict[str, Any]] = None,
                 software: Optional[List[str]] = None,
                 device: Optional[Dict[str, Any]] = None
                 ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """I nodi e gli archi dell'acquisizione d'origine che ha prodotto
    `output_id`. Id deterministico da ciò di cui parla (gli stessi byte, lo
    stesso evento): un nuovo tentativo su una rete che cade è lo stesso atto."""
    node_id = stable_id("acquisition", about)
    data: Dict[str, Any] = {"created_by": author, "created_at": _now(),
                            "source": "stratigraph-chatbot",
                            "lang": PROCESS_TEXT_LANG}
    if dtc_kind:
        data["dtc_kind"] = dtc_kind
    if technique:
        data["technique"] = technique
    if facts:
        data["acquisition"] = dict(facts)
    if software:
        data["software"] = [{"name": name_} for name_ in software]
    nodes = [{"id": node_id, "node_type": DTC_ACQUISITION, "name": name,
              "description": description, "data": data}]
    edges = [{"id": f"{node_id}__{EDGE_HAD_OUTPUT}__{output_id}",
              "source": node_id, "target": output_id,
              "edge_type": EDGE_HAD_OUTPUT}]
    if device:
        nodes.append(device)
        edges.append({"id": f"{node_id}__{EDGE_ON_DEVICE}__{device['id']}",
                      "source": node_id, "target": device["id"],
                      "edge_type": EDGE_ON_DEVICE})
    return nodes, edges


def _camera(tags: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """L'apparecchio dall'EXIF, come nodo `dtc_device` — l'id lo deriva
    s3Dgraphy (`dtc.devices.device_identity`), non questo file: due copie della
    regola darebbero due id alla stessa fotocamera."""
    from s3dgraphy.dtc.devices import device_identity

    identity = device_identity(make=tags.get("Make"), model=tags.get("Model"))
    if identity is None:
        return None
    return {"id": identity["id"], "node_type": DTC_DEVICE,
            "name": identity["label"],
            "data": {k: identity[k] for k in ("make", "model", "distinguishes")
                     if identity.get(k)}}


def shot_of(tags: Dict[str, Any], resource_id: str, digest: str,
            author: Optional[str]
            ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """L'evento di scatto, dall'EXIF — o niente.

    C'è se l'EXIF dice ALMENO lo strumento (`Make`/`Model`) o l'istante
    (`DateTimeOriginal`). Il solo `Software` non basta: è la firma di chi ha
    riesportato (un editor, un'app di messaggi), non di chi ha scattato. La
    posizione non entra, mai (vedi sopra).
    """
    tags = tags or {}
    camera = _camera(tags)
    taken_at = exif_instant(tags)
    if camera is None and taken_at is None:
        return [], []
    software = [str(tags["Software"]).strip()] \
        if str(tags.get("Software") or "").strip() else None
    return _acquisition(
        f"photo:{digest}", resource_id, author,
        name="scatto fotografico",
        description=("scatto" + (f" · {camera['name']}" if camera else "")
                     + (f" · {taken_at}" if taken_at else "")),
        dtc_kind="photo",
        facts={"taken_at": taken_at} if taken_at else None,
        software=software, device=camera)



# ── LA RICETTA: la via unica da una scheda (o da una frase) alla stanza ─────
#
# Dal 19 ottobre `create_su`, `update_su` e `relate_su` non costruiscono più
# `data.<id_campo>`: passano i valori al generatore (`app/operazioni.py`) con la
# ricetta della scheda, e mandano la lista di operazioni che ne esce con
# `graph_writer.send`. Il vecchio percorso — `writer.addressable` che prefissava
# `data.` al nome della casella — è quello che l'audit del 17 ottobre ha
# misurato: 58 chiavi, 0 archi, e una proiezione RDF senza valori.

#: La scheda con cui la VOCE compila, quando l'unità non ne dichiara una sua.
#: Una cosa del NODO, come la lingua dei comandi: un nodo che serve la ficha
#: spagnola la nomina qui.
REFERENCE_SCHEDA_VARIABLE = "STRATIGRAPH_SCHEDA_RIFERIMENTO"
REFERENCE_SCHEDA_DEFAULT = "iccd-us-2021"


def reference_scheda():
    """La scheda di riferimento del nodo, o None se il nodo non ne serve."""
    import os

    from . import scheda as schede
    wanted = (os.environ.get(REFERENCE_SCHEDA_VARIABLE) or "").strip()
    return schede.find(wanted or REFERENCE_SCHEDA_DEFAULT)


def scheda_for(graph_writer, number: str, *, scheda_id: str = "",
               version: str = "", node_id: str = ""):
    """Con quale definizione si compila questa unità.

    Chiesta esplicitamente (la scheda aperta nel modulo) vince; altrimenti
    quella che l'unità DICHIARA (`data.scheda`, B5b) se il nodo la serve;
    altrimenti la scheda di riferimento del nodo. Torna `(scheda, perché)`.
    """
    from . import scheda as schede
    from .operazioni import MARK

    if scheda_id:
        return schede.find(scheda_id, version=version or None), "chiesta"
    node = (graph_writer.node(node_id) if node_id
            else graph_writer.node(unit_id_for(number)) if number else None)
    declared = ((node or {}).get("data") or {}).get(MARK) or {}
    if isinstance(declared, dict) and declared.get("template") and not declared.get("stub"):
        found = schede.find(str(declared["template"]),
                            version=str(declared.get("version") or "") or None)
        if found is not None:
            return found, "dichiarata dall'unità"
    return reference_scheda(), "di riferimento del nodo"


def _through_the_recipe(graph_writer, scheda, values: Dict[str, Any], *,
                        number: str, create: bool, author: Optional[str],
                        kind: str, detail: str,
                        authored_by: Optional[Dict[str, str]] = None,
                        model: Optional[str] = None, additive: bool = False,
                        extra_ops: Optional[List[Dict[str, Any]]] = None,
                        relations: Optional[List[Tuple[str, str, str]]] = None,
                        lang: Optional[str] = None, node_id: str = ""):
    """Valori → operazioni → stanza, e l'esito per campo. Una sola via.

    Il D7 dell'atto va IN CODA alla lista, per la ragione che `LocalWriter.update`
    racconta: un atto che la stanza rifiuta non deve lasciare un verbale che
    dice che è avvenuto.
    """
    from s3dgraphy import api

    from .operazioni import plan as make_plan
    from .sacchetti import migrate_room, touches_bags

    # LA STANZA VECCHIA SI MIGRA PRIMA (E.D., 23 dicembre 2026): una scheda che
    # scrive sacchetti su una stanza che li ha ancora come colonna di conteggi
    # la porta prima al sacchetto nodo — con s3Dgraphy, con le operazioni di
    # chi firma, e il suo D7 — e poi scrive: così trova il sacchetto che c'era
    # invece di farne un secondo accanto
    migrated = None
    if touches_bags(scheda):
        migrated = migrate_room(graph_writer, author, ts=_op_now(), now=_now())

    stamp = _op_now()
    made = make_plan(scheda, values, number=number,
                     section=graph_writer.section(), ts=stamp, create=create,
                     authored_by=authored_by, model=model, additive=additive,
                     relations=relations, lang=lang, node_id=node_id)
    if migrated and migrated["migrated"]:
        said = migrated["report"]
        made.notes.append(
            f"la stanza aveva il sacchetto del modello vecchio: migrata prima di "
            f"scrivere ({_quanti(len(said['bags_created']), 'sacchetto', 'sacchetti')}, "
            f"{_quanti(said['counts_moved'], 'conteggio', 'conteggi')}; "
            f"atto {migrated['record']})")
    process = _process_node(kind, author, made.unit_id, detail)
    # CHI HA SCRITTO, nella forma nuova (SF253b): `has_author`, `ai_assisted`,
    # scritti da s3Dgraphy; mai più `authorship.<casella>`
    from .firma import author_ops
    signed = author_ops(graph_writer.section(), made, author=author,
                        authored_by=authored_by, model=model, ts=stamp)
    ops = list(made.ops) + signed + list(extra_ops or [])
    fields_of = list(made.op_fields) + [""] * len(signed) + [""] * len(extra_ops or [])
    ops.append(api.make_op("add_node", id=process["id"], node=process, ts=stamp))
    fields_of.append("")
    outcomes = graph_writer.send(ops, author=author)
    _note_write()

    landed, already, held = [], [], []
    for fid in made.written:
        mine = [o for i, (o, f) in enumerate(zip(outcomes, fields_of))
                if f == fid and i not in made.noop]
        if any(o["applied"] and o.get("changed", True) for o in mine):
            landed.append(fid)
        elif any(o.get("reason") == "stale" for o in mine):
            held.append({"field": fid, "applied": False, "reason": "stale"})
        else:
            already.append(fid)
    return made, process, outcomes, landed, already, held


def _nodes_of_field(graph_writer, unit_id: str, field: str) -> List[Dict[str, Any]]:
    """I nodi che la casella `field` dell'unità ha scritto (`data.scheda.of` e
    `field`): dove la forma nuova dell'autore (MICRO-SF253b) tiene `ai_assisted`."""
    from .operazioni import MARK

    found = []
    for node in (graph_writer.section().get("nodes") or []):
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        mark = data.get(MARK)
        if isinstance(mark, dict) and mark.get("of") == unit_id \
                and mark.get("field") == field:
            found.append(node)
    return found


def _is_find_type(node_type: str) -> bool:
    """Un `node_type` che il datamodel dice reperto (`…SpecialFind…`), come
    `foto.group_of` lo mette nel gruppo «find»."""
    from .foto import classes_of
    return any("SpecialFind" in c for c in classes_of(str(node_type or ""))[:1])


def _what_happened(made, landed, already, held, number: str) -> str:
    """La frase, per chi ha salvato: che cosa è entrato, che cosa no, e perché.

    IL REPERTO SI DICE COL SUO TIPO (MICRO «dopo le porte», 25 dic 2026): la
    scheda reperti n. 1 diceva «US 1: … Creata come SF.». Un reperto si chiama
    con la sigla della sua classe e il numero («SF 1», «RSF 2»), come la
    pagina lo mette fra i reperti; un'unità resta «US n»."""
    find = _is_find_type(made.node_type)
    head = f"{made.node_type} {number}" if find else f"US {number}"
    said = (f"{head}: " if number else f"«{made.name or made.unit_id}»: ") \
        + f"{len(landed)} campi aggiornati."
    if made.created:
        said += " Reperto nuovo." if find else f" Creata come {made.node_type}."
    if already:
        said += f" {len(already)} erano già così."
    if held:
        said += (f" {len(held)} non applicati (qualcun altro li ha scritti più "
                 f"di recente): {', '.join(h['field'] for h in held)}.")
    if made.refused:
        said += " Non scritti: " + "; ".join(
            f"{k} ({v})" for k, v in sorted(made.refused.items())) + "."
    outside = sorted(k for k, v in made.silent.items()
                     if not v.startswith(("compone", "decide")))
    if outside:
        said += (" Fuori dal grafo per la definizione: " + ", ".join(outside) + ".")
    if made.stubs:
        said += (" Segnate da compilare, perché un rapporto le nomina: "
                 + ", ".join(s["name"].split(" — ")[0] for s in made.stubs) + ".")
    for note in made.notes:
        said += f" ({note}.)"
    return said


def _plan_data(made, outcomes, landed, already, held) -> Dict[str, Any]:
    return {"us": made.number, "node_id": made.unit_id,
            "created": made.created, "node_type": made.node_type,
            "updated": landed, "already": already, "not_applied": held,
            "refused": dict(made.refused), "silent": dict(made.silent),
            "stubs": list(made.stubs), "notes": list(made.notes),
            "operations": made.counts(),
            "queued": any(o.get("queued") for o in outcomes)}


def _box_for_slot(scheda, slot: str) -> str:
    """La casella della scheda che uno slot della voce riempie — dalla ricetta."""
    entries = (scheda.recipe or {}).get("fields") or {}
    if slot == "description":
        for fid, entry in entries.items():
            steps = entry.get("steps") or []
            if (len(steps) == 1 and steps[0]["emit"]["op"] == "update_field"
                    and steps[0]["emit"].get("node_id", "$unit") == "$unit"
                    and steps[0]["emit"].get("field") == "description"):
                return fid
        return ""
    if slot == "interpretation":
        # ICCD 4.0.0: l'INTERPRETAZIONE è la descrizione della PropertyNode
        # della definizione (`property.described_by`), non una qualia sua
        for entry in entries.values():
            said = (entry.get("property") or {}).get("described_by")
            if said:
                return str(said)
    if slot == "sito":
        context = [f for f in scheda.human_key if f != scheda.unit_field]
        return context[0] if context else ""
    if slot in scheda._by_id:
        return slot
    for fid, entry in entries.items():
        if (entry.get("property") or {}).get("property_type") == slot:
            return fid
    return ""


# ── 1 · create_su ────────────────────────────────────────────────────────────

def make_create_su(graph_writer) -> ToolDescriptor:
    """A new stratigraphic unit, by voice.

    `graph_writer` is how this node writes: a room client, or the local
    container when the excavation is offline. The tool does not know which, and
    that is the point of §5 — convergence on the graph, not coupling.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from .operazioni import MARK, OperazioniError

        number = str(slots.get("us") or "").strip()
        unit_id = unit_id_for(number)
        if not number:
            return ToolResult(ok=False, message="Mi manca il numero dell'unità.")

        # ── GIÀ PRESENTE — a meno che sia soltanto SEGNATA da un rapporto ────
        #
        # Una US che un'altra scheda ha nominato («copre 3018») esiste come
        # stub (`app/operazioni.py`, decisione 1). Crearla davvero non è
        # crearne una seconda: è darle la sua scheda, e il generatore la
        # promuove.
        present = graph_writer.node(unit_id)
        if present is not None and not (
                ((present.get("data") or {}).get(MARK) or {}).get("stub")):
            return ToolResult(
                ok=True,
                message=f"US {number} già presente, non l'ho creata di nuovo.",
                delta=GraphDelta(),
                data={"us": number, "node_id": unit_id, "created": False})

        scheda = reference_scheda()
        if scheda is None:
            return ToolResult(
                ok=False,
                message=("Questo nodo non serve una scheda di riferimento "
                         f"({REFERENCE_SCHEDA_VARIABLE}): senza una ricetta "
                         "non so che tipo di nodo sia un'unità, né dove vadano "
                         "le cose che mi dici."),
                data={"us": number, "reason": "no-scheda"})

        # ── GLI SLOT DELLA VOCE (e degli adattatori), come caselle della scheda
        #
        # Derivati dalla ricetta, non da una tabella scritta qui:
        #   description    → la casella che la ricetta scrive in `description`
        #   interpretation → la casella la cui proprietà è `interpretation`
        #   sito           → il primo campo di contesto della chiave umana
        #                    (localita · yacimiento · lelohely: il più largo)
        #   area           → la casella che si chiama `area`, se c'è
        #
        # Il 21 agosto `interpretation` era stata decisa NOTA DI CAMPO
        # (`data.interpretation`) perché una frase non ha una catena di
        # evidenza. La ricetta ICCD dice invece `interpretazione` →
        # PropertyNode `interpretation`, e la ricetta è la fonte: la decisione
        # si è rovesciata DOVE si decide, nella definizione, non qui.
        values: Dict[str, Any] = {}
        for slot, value in (("description", slots.get("description")),
                            ("interpretation", slots.get("interpretation")),
                            ("sito", slots.get("sito")),
                            ("area", slots.get("area"))):
            if value in (None, ""):
                continue
            box = _box_for_slot(scheda, slot)
            if box:
                values[box] = str(value).strip()

        # ── ciò che gli adattatori portano e nessuno ha mappato ──────────────
        #
        # PyArchInit's `rapporti`, its `unita_misura`, whatever ATRIUM adds next
        # release. Kept under one key rather than spread across `data`, so a
        # reader can always tell what this service UNDERSTOOD from what it
        # merely carried. NOT a scheda field — which is why it is the one
        # `update_field data.…` this tool still writes by name.
        # ── una casella che va scritta SU un'altra che non c'è ──────────────
        #
        # ICCD 4.0.0: l'interpretazione è la descrizione della proprietà della
        # definizione. Un'unità nuova senza definizione non ha dove metterla:
        # il generatore la rifiuterebbe, e un import la perderebbe. Si PORTA
        # con il resto di ciò che nessuno ha mappato, e si dice.
        #
        # ICCD 4.1.0 (E.D., 30 novembre 2026): la casella che dichiara un
        # `fallback` ha dove andare anche senza la definizione — una
        # PropertyNode `interpretation` sull'unità — e passa dal generatore;
        # si porta da parte solo con una scheda che non lo dichiara.
        carried_aside: Dict[str, Any] = {}
        entries = (scheda.recipe or {}).get("fields") or {}
        for box in list(values):
            if (entries.get(box) or {}).get("fallback"):
                continue
            for step in (entries.get(box) or {}).get("steps") or []:
                host = str((step.get("emit") or {}).get("node_id") or "")
                if host.startswith("$field."):
                    needs = host.split(".")[1]
                    if needs not in values:
                        carried_aside[box] = values.pop(box)
        extra_ops: List[Dict[str, Any]] = []
        extra = dict(slots.get("extra") or {}) if isinstance(slots.get("extra"), dict) else slots.get("extra")
        if carried_aside:
            extra = {**(extra or {}), **carried_aside}
        if isinstance(extra, dict) and extra:
            from s3dgraphy import api
            extra_ops.append(api.make_op("update_field", node_id=unit_id,
                                         field="data.source_fields",
                                         value=dict(extra), ts=_op_now()))
        try:
            made, process, outcomes, landed, already, held = _through_the_recipe(
                graph_writer, scheda, values, number=number, create=True,
                author=author, kind="create_su",
                detail=f"US {number} creata a voce sul campo",
                extra_ops=extra_ops, lang=slots.get("lang"))
        except OperazioniError as wrong:
            return ToolResult(ok=False, message=str(wrong),
                              data={"us": number, "node_id": unit_id})
        unit_node = next((o["node"] for o in made.ops
                          if o["op"] == "add_node" and o.get("id") == unit_id), None)
        message = f"Ho creato la US {number}."
        if carried_aside:
            message += (" " + ", ".join(sorted(carried_aside)) + ": la scheda "
                        "la scrive sulla definizione, che manca; l'ho tenuta da "
                        "parte con i dati portati (source_fields).")
        if made.refused or made.stubs:
            message += " " + _what_happened(made, landed, already, held,
                                            number).split(": ", 1)[1]
        data = _plan_data(made, outcomes, landed, already, held)
        data["created"] = True
        return ToolResult(
            ok=True,
            # Said out loud. "US 12 creata" is what a person needs to hear to
            # know the record exists and keep digging.
            message=message,
            delta=GraphDelta(nodes=[unit_node] if unit_node else [],
                             process=process, author=author),
            data=data)

    return ToolDescriptor(
        name="create_su",
        intents=["crea una nuova scheda", "nuova scheda", "nuova unità",
                 "nuova us", "crea una us",
                 # come si dice davvero (31 ottobre, iPhone): «crea l'unità
                 # stratigrafica 220» → `intent.canonical` → «crea l us 220»
                 "crea l us", "crea la us", "crea us"],
        input_schema=[
            Slot("us", "string", True, "il numero dell'unità"),
            # Optional, all of them: a unit dictated in three words is still a
            # unit. What the adapters carry, this now honours.
            Slot("description", "string", False, "cosa c'è (crm:P3_has_note)"),
            Slot("interpretation", "string", False,
                 "cosa si pensa che sia — nota di campo, non ancora una "
                 "property con la sua catena di evidenza"),
            Slot("extra", "id", False,
                 "i campi che l'adattatore non mappa: portati, non buttati"),
            Slot("sito", "string", False, "il sito, quando il record lo dice"),
            Slot("area", "string", False, "l'area: una US è unica dentro la sua"),
        ],
        description="Una nuova unità stratigrafica nel grafo condiviso.",
        service="s3dgraphy", handler=handler)


# ── 1bis · update_su — THE EIGHTH, and the first one a SCHEDA needs ─────────

def _keep_other_readings(graph_writer: Any, scheda: Any, fields: Dict[str, Any],
                         unit_id: str) -> Dict[str, Any]:
    """UNA LETTURA PER CONDIZIONE (ICCD US 2021 5.0.0, 4 dicembre 2026).

    «Allo stato asciutto è 10YR 6/3» detto su un'unità che ha già il colore
    umido aggiunge la lettura asciutta: non toglie l'umida. Una lista di righe
    con un elemento di riga (`row_elements`, SPEC §2.4) si aggiorna PER
    CONDIZIONE — la riga detta sostituisce quella con la stessa condizione (o
    senza, se non ne dice una), le altre restano. Il modulo della scheda
    (`POST /v1/scheda`, che nomina la scheda negli slot) manda la lista intera
    e non passa di qui."""
    from .operazioni import values_from_graph
    keyed = {}
    for fid, value in fields.items():
        try:
            spec = scheda.field(fid)
        except Exception:
            continue
        if (spec.get("type") == "term_list" and spec.get("row_elements")
                and isinstance(value, list) and value):
            keyed[fid] = tuple(spec["row_elements"])
    if not keyed:
        return fields
    try:
        before = values_from_graph(scheda, graph_writer.section(), unit_id)["values"]
    except Exception:
        return fields
    out = dict(fields)
    for fid, names in keyed.items():
        said = [r for r in out[fid] if isinstance(r, dict)]
        if len(said) != len(out[fid]):
            continue
        # AL SUO POSTO: una riga è il nodo `<unità>::<campo>::<indice>`, e la
        # lettura che si cambia resta nel suo nodo (l'umida non diventa il
        # nodo che era dell'asciutta)
        key = lambda r: tuple(r.get(n) or None for n in names)  # noqa: E731
        fresh = {key(r): r for r in said}
        rows = []
        for r in before.get(fid) or []:
            if not isinstance(r, dict):
                continue
            rows.append(fresh.pop(key(r), r))
        out[fid] = rows + list(fresh.values())
    return out


def make_update_su(graph_writer) -> ToolDescriptor:
    """Correct or complete a unit that already exists.

    ## WHY THIS COULD NOT BE `create_su` WITH MORE SLOTS

    Because of one measured line. `s3dgraphy.crdt.apply_op_to_section`:

        if kind == "add_node":
            existing = by_id.get(node_id)
            if existing is None:
                nodes.append(payload)
                return OpResult(True, "added", node_id)

    **`add_node` on an id that is not there CREATES it.** So a scheda that
    corrected «US 21» when the unit in the graph is «US 12» — a mistyped number,
    a form opened against the wrong study — would not fail: it would quietly
    mint a new unit with one field in it, under the author's name, and report a
    success. `update_field` refuses the same thing with «node '…' is not here»,
    and that refusal **is** the difference between correcting a record and
    inventing one.

    So this tool is not a convenience over `create_su`. It is the only verb that
    can say «this unit already exists and I am changing it», and a scheda — which
    is opened on a unit far more often than it creates one — needs exactly that.

    ## WHAT IT DOES NOT DO

    * **it does not create.** No `add_node` for the unit, ever. If the unit is
      not there the act is refused and the person is told to create it first;
    * **it does not rename.** `name` is addressable by the CRDT and is
      deliberately refused here: «US 12» is derived from the number, and renaming
      a unit is a different act with different consequences (every mention of it
      elsewhere). Refused by name, so nobody has to wonder;
    * **it does not decide what a field means.** The names arrive from the
      scheda's definition (`app/scheda.py`), which read them from the standard.
      This tool addresses them and nothing more.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from .operazioni import OperazioniError

        number = str(slots.get("us") or "").strip()
        #: SENZA NUMERO SI SCRIVE (15 novembre 2026): un'unità importata senza
        #: numero si indirizza dal suo id. `us`, se c'è, è il numero che le si
        #: AGGIUNGE (`operazioni.plan`), mai uno che ne sostituisce un altro.
        node_id = str(slots.get("node") or "").strip()
        if not number and not node_id:
            # «A quale unità?» (30 novembre 2026): senza un numero NOMINATO
            # nella frase lo slot resta vuoto, e il nodo chiede invece di
            # scegliere (`intent.unit_mentions`).
            return ToolResult(ok=False, message="A quale unità? Mi manca il numero.")
        label = f"US {number}" if number else f"«{node_id}»"

        fields = slots.get("fields")
        if not isinstance(fields, dict) or (not fields and not (node_id and number)):
            return ToolResult(
                ok=False,
                message=f"Non mi hai detto che cosa cambiare sulla {label}.")

        refused = sorted(k for k in fields if str(k).strip() in _NOT_UPDATABLE)
        if refused:
            return ToolResult(
                ok=False,
                message=(f"Non cambio {', '.join(refused)} da qui: rinominare "
                         f"un'unità è un altro atto, perché tocca ogni posto "
                         f"che la nomina."))

        # ── QUALE RICETTA ────────────────────────────────────────────────────
        #
        # Fino al 19 ottobre qui i nomi dei campi diventavano `data.<nome>` e
        # basta. Adesso i nomi sono le caselle di UNA definizione, e la sua
        # ricetta dice che cosa ciascuna è nel grafo: la scheda aperta nel
        # modulo, oppure quella che l'unità dichiara, oppure quella di
        # riferimento del nodo (la voce).
        scheda, why = scheda_for(graph_writer, number,
                                 scheda_id=str(slots.get("scheda") or ""),
                                 version=str(slots.get("version") or ""),
                                 node_id=node_id)
        if scheda is None:
            return ToolResult(
                ok=False,
                message=("Questo nodo non serve la scheda con cui compilare "
                         f"la US {number}" + (f" («{slots.get('scheda')}» "
                                              f"{slots.get('version') or ''})"
                                              if slots.get("scheda") else "")
                         + ": senza una ricetta non so che cosa siano le "
                           "caselle nel grafo."),
                data={"us": number, "reason": "no-scheda"})

        # ── CHI HA COMPOSTO OGNI VALORE, accanto al valore ──────────────────
        #
        # Scritta nella STESSA lista di operazioni dei campi, non in un secondo
        # giro: un valore e la sua autorialità che atterrano separatamente sono
        # due scritture di cui una può fallire, e un campo AI senza il suo
        # marcatore ha l'aria di un campo qualunque — che è precisamente ciò
        # che non deve avere. È un `update_field data.authorship.<campo>` sul
        # nodo dell'unità: l'orologio per campo del CRDT, che c'era già.
        #
        # Il default è `human`: chi non dice niente ha scritto lui. Marcare AI
        # per difetto attribuirebbe a una macchina il lavoro di chi scava.
        if not slots.get("scheda"):
            # la voce (nessuna scheda nominata): una lettura per condizione.
            # Il modulo nomina la sua scheda e manda la lista INTERA.
            fields = _keep_other_readings(graph_writer, scheda, dict(fields),
                                          node_id or unit_id_for(number))
        try:
            made, process, outcomes, landed, already, held = _through_the_recipe(
                graph_writer, scheda, dict(fields), number=number,
                create=bool(slots.get("create")), author=author,
                kind="update_su",
                detail=f"{label}: {len(fields)} campi · {scheda.id} "
                       f"{scheda.version}",
                authored_by=slots.get("authored_by"), model=slots.get("model"),
                lang=slots.get("lang"), node_id=node_id)
        except OperazioniError as wrong:
            return ToolResult(ok=False, message=str(wrong),
                              data={"us": number,
                                    "node_id": node_id or unit_id_for(number),
                                    **({"conflict": [str(n.get("id")) for n in wrong.nodes]}
                                       if hasattr(wrong, "nodes") else {})})
        except Exception as exc:                                 # noqa: BLE001
            # `RoomRefused` («non puoi scrivere») arriva qui, e porta già una
            # frase per una persona: la si passa invece di sostituirla.
            return ToolResult(ok=False, message=str(exc),
                              data={"us": number,
                                    "node_id": node_id or unit_id_for(number)})

        data = _plan_data(made, outcomes, landed, already, held)
        data["name"] = made.name
        data["number"] = made.number
        data["scheda"] = {**scheda.ref, "why": why}
        # ── I TERMINI VICINI, suggeriti e non scritti (30 novembre 2026) ─────
        #
        # Una casella di TESTO che un vocabolario può classificare (ICCD 4.0.0
        # `definizione`) scritta col testo detto: accanto, i termini della
        # scheda vicini a quelle parole. Il telefono li mostra; uno si sceglie
        # con un tocco, e solo allora il termine col suo concetto si scrive.
        from .operazioni import concept_vocabulary_of
        from .scheda import near_terms_for
        from .intent import COMMAND_LANGUAGE
        near: Dict[str, Any] = {}
        for fid, said in fields.items():
            if (fid in landed and isinstance(said, str) and said.strip()
                    and concept_vocabulary_of(scheda, fid)):
                terms = near_terms_for(scheda, fid, said,
                                       str(slots.get("lang") or COMMAND_LANGUAGE))
                if terms:
                    near[fid] = {"said": said, "terms": terms}
        if near:
            data["suggerimenti"] = near
        return ToolResult(
            ok=True,
            message=_what_happened(made, landed, already, held, made.number),
            # The delta carries the ACT; the operations went on the wire.
            delta=GraphDelta(process=process, author=author),
            data=data)

    return ToolDescriptor(
        name="update_su",
        # LE FRASI SONO ANCHE QUELLE DEI CAMPI, prese dal vocabolario: la lista
        # È la mappa, per la stessa ragione per cui lo è in `relate_su` — due
        # elenchi scritti a mano divergono, e l'ho già pagato una volta con le
        # forme al femminile che la mappa conosceva e gli intenti no.
        intents=(["aggiorna la scheda", "correggi la us", "modifica la us",
                  "aggiorna la us", "correggi la scheda"]
                 + [phrase for phrases in SPOKEN_FIELDS.values()
                    for phrase in phrases]),
        input_schema=[
            # NON RICHIESTO dal contratto (15 novembre 2026): un'unità senza
            # numero si scrive dal suo id (`node`). Senza né l'uno né l'altro
            # lo dice il gestore («A quale unità?»).
            Slot("us", "string", False,
                 "il numero dell'unità da aggiornare — o, con `node`, il numero "
                 "da aggiungere a un'unità che non lo aveva"),
            Slot("node", "id", False,
                 "l'id dell'unità, per un'unità senza numero (importata): si "
                 "scrive com'è, e non se ne crea una"),
            Slot("fields", "id", True,
                 "i campi da cambiare, per nome — quelli della definizione "
                 "della scheda; un valore nullo svuota la casella"),
            Slot("authored_by", "id", False,
                 "chi ha COMPOSTO ciascun valore: `human` o `ai`. Assente "
                 "vuol dire human, perché chi non dice niente ha scritto lui"),
            Slot("model", "string", False,
                 "quale modello, per i campi marcati `ai` — è ciò che resta "
                 "leggibile dopo che una persona li ha validati"),
            Slot("scheda", "string", False,
                 "con quale definizione: assente vuol dire quella che l'unità "
                 "dichiara, o quella di riferimento del nodo"),
            Slot("version", "string", False, "quale versione di quella definizione"),
            Slot("create", "boolean", False,
                 "vero la prima volta, DETTO da chi chiama: «creala se manca» "
                 "è il modo in cui un numero sbagliato diventa un'unità nuova"),
        ],
        description="Compila i campi di un'unità attraverso la ricetta della "
                    "sua scheda.",
        service="s3dgraphy", handler=handler)


#: LE PAROLE CHE MANCAVANO — un campo detto a voce, e il campo che ne esce.
#:
#: ── LA SCOPERTA, e quanto era larga ────────────────────────────────────────
#:
#: Il 21 settembre si è visto che nessuno dei sette intenti permetteva di dire un
#: rapporto stratigrafico, ed è nato `relate_su`. **La scoperta era più larga**:
#: non c'era un modo di dire nemmeno `definizione` — che è **obbligatoria** — né
#: le quote, né le misure.
#:
#: Conseguenza misurata sulla US ICCD: i campi da trincea erano **8 su 59**. Una
#: scheda da trincea con otto caselle non è una scheda semplificata, è una scheda
#: quasi vuota. **Il collo di bottiglia non è il formato, sono le parole.**
#:
#: ── PERCHÉ NON UN TOOL NUOVO ───────────────────────────────────────────────
#:
#: `update_su` scrive già qualunque campo. Quello che mancava non era un verbo:
#: era il VOCABOLARIO che porta una frase a un campo. Un nono tool avrebbe
#: aggiunto una seconda via di scrittura per fare la stessa cosa.
#:
#: ── E IN CHE LINGUA ────────────────────────────────────────────────────────
#:
#: In quella che il nodo dichiara (`intent.COMMAND_LANGUAGE`, oggi `it`). Che
#: alcuni di questi nomi coincidano con gli id di campo della US ICCD non è
#: perché questo servizio abbia imparato l'ICCD: è perché sono le parole
#: italiane per le stesse cose. Un nodo che serve schede spagnole vorrà il suo
#: frasario, ed è una cosa del NODO — il che è già scritto in `intent.py`.
#: Ogni voce è una lista di FRASI, e il valore è ciò che le segue. Le frasi si
#: provano dalla più lunga, così «la definizione è» batte «definizione» e il
#: valore non comincia con « è ».
#:
#: L'attacco `(?:d\w+\s+(?:la\s+)?)?(?:us\s*\d+\s*)?` in mezzo è ciò che
#: regge «il colore DELLA US 12 è bruno»: fra il nome del campo e il valore una
#: persona infila il riferimento all'unità, e senza quel pezzo il valore
#: diventava «della us 12 è bruno».
SPOKEN_FIELDS: Dict[str, Tuple[str, ...]] = {
    "definizione":  ("la definizione è", "definizione", "è un", "è uno",
                     "è una"),
    "quote":        ("la quota è", "quota", "quote"),
    "misure":       ("le misure sono", "la misura è", "misure", "misura"),
    "colore":       ("il colore è", "colore"),
    "consistenza":  ("la consistenza è", "consistenza"),
}


# ── 1ter · relate_su — L'INTENTO CHE MANCAVA ────────────────────────────────
#
# Trovato marcando la scheda ICCD in `stratigraph-templates` il 22 settembre:
# **nessuno dei sette intenti permetteva di registrare un rapporto
# stratigrafico a voce.** Non era una dimenticanza — `create_su` mette
# `rapporti` di pyArchInit sotto `extra`, fra le cose «merely carried», e per
# un ingest ha ragione. Ma una persona in trincea dice «la 12 copre la 18»
# tutto il giorno, e non aveva un modo di dirlo a questo servizio.
#
# Per questo le dieci caselle dei rapporti della US ICCD sono rimaste
# `unknown` in quella definizione: marcarle `trench` senza un intento che le
# copra sarebbe stato inventare il criterio. Quando questo tool esiste, il
# marcatore si mette **là**, nella definizione, non qui.

#: I verbi che una persona dice, e l'arco che ne esce — DERIVATI DALLA RICETTA
#: della scheda di riferimento del nodo, dal 19 ottobre (audit B2).
#:
#: ── PERCHÉ NON PIÙ UN DIZIONARIO A SÉ ──────────────────────────────────────
#:
#: Fino a stanotte qui c'era una mappa scritta a mano, allineata a
#: `pyarchinit-mini/…/us_ops.py`, che diceva `copre → is_after`. La scheda ICCD
#: compilata dice `copre → overlies`, e l'audit ha misurato che la stessa frase
#: detta a voce e scritta sulla scheda produceva DUE archi diversi. E.D.:
#: **COPRE è `overlies`, POSTERIORE A è `is_after`, e non si mescolano** — le
#: relazioni fisiche giustificano quelle cronologiche, ma sono due cose.
#:
#: Quindi la frase è l'ETICHETTA della casella nella lingua dei comandi
#: («copre», «coperto da», «posteriore a»…, più il femminile dei participi),
#: e `(edge_type, direzione)` è il passo della ricetta: `$unit → $item` è
#: `forward`, `$item → $unit` è `swap`, un arco simmetrico è `symmetric`.
#:
#: ── PIÙ LE RELAZIONI DEL DATAMODEL (21 ottobre, decisione di E.D.) ────────
#:
#: Il 19 si era perso «contemporaneo a» (`has_same_time`): non è una casella
#: della US ICCD, e una frase senza casella non aveva una ricetta. Adesso la
#: voce accetta ANCHE le relazioni che s3Dgraphy dichiara fra unità
#: stratigrafiche, LETTE dal datamodel delle connessioni
#: (`operazioni.datamodel_relations`), con nomi e grafie canonici attraverso
#: `normalize_edge_name` / `spellings`. La ricetta vince sulla stessa frase: se
#: una scheda ha la casella, il rapporto passa per la casella.
#:
#: Che cosa si dice a voce resta del frasario del nodo (`RELATION_WORDS`): il
#: datamodel nomina le relazioni in inglese e per le macchine ("Has same time"),
#: non nella lingua dei comandi. Il frasario NON è un elenco di relazioni —
#: una parola legata a un nome che il datamodel non dichiara fra unità
#: stratigrafiche non entra, e `RELATIONS_REFUSED` lo dice.

#: Le parole della lingua dei comandi per le relazioni del datamodel che
#: NESSUNA casella della scheda di riferimento copre. Chiave: la frase (il
#: femminile dei participi si aggiunge da sé); valore: un nome che il datamodel
#: accetta (canonico, inverso o grafia vecchia — passa per `normalize_edge_name`).
RELATION_WORDS: Dict[str, str] = {
    "contemporaneo a": "has_same_time",
}


def _relations() -> Dict[str, Tuple[str, str]]:
    from .intent import COMMAND_LANGUAGE
    from .operazioni import (datamodel_relation_phrases, datamodel_relations,
                             relation_phrases, unsayable_words)

    scheda = reference_scheda()
    if scheda is None:
        # nessuna scheda di riferimento: nessuna via per scrivere (il
        # generatore timbra l'unità con la sua scheda), quindi nessuna frase
        return {}
    phrases = relation_phrases(scheda, COMMAND_LANGUAGE)
    for phrase, mapping in datamodel_relation_phrases(RELATION_WORDS).items():
        phrases.setdefault(phrase, mapping)
    RELATION_FIELDS.clear()
    RELATION_FIELDS.update({k: v[2] for k, v in phrases.items()})
    RELATIONS_REFUSED.clear()
    RELATIONS_REFUSED.update(unsayable_words(RELATION_WORDS))
    said = {v[0] for v in phrases.values()}
    RELATIONS_UNSAID[:] = sorted(set(datamodel_relations()) - said)
    return {k: (v[0], v[1]) for k, v in phrases.items()}


#: frase → la casella della scheda che quella frase compila ("" = nessuna:
#: una relazione del datamodel, scritta senza casella)
RELATION_FIELDS: Dict[str, str] = {}
#: parola del frasario → perché non entra (il datamodel non la dichiara così)
RELATIONS_REFUSED: Dict[str, str] = {}
#: le relazioni stratigrafiche del datamodel che nessuna frase dice ancora
RELATIONS_UNSAID: List[str] = []
RELATIONS: Dict[str, Tuple[str, str]] = _relations()


def _physical(edge_type: str) -> Optional[bool]:
    from .operazioni import datamodel_relations
    return (datamodel_relations().get(edge_type) or {}).get("physical")


def edge_id_for(source: str, edge_type: str, target: str) -> str:
    """`source__type__target` — la convenzione, non un'invenzione.

    `EMStudio/frontend/src/crdt.ts:622` compone esattamente questo quando un
    arco arriva senza id, e `us_ops.edge_id` fa lo stesso. Usare la stessa
    convenzione vuol dire che un arco detto a voce e lo stesso arco disegnato a
    mano nell'editor **sono un arco**, e il secondo si fonde invece di
    raddoppiare la freccia.
    """
    return f"{source}__{edge_type}__{target}"


def make_relate_su(graph_writer) -> ToolDescriptor:
    """«La 12 copre la 18» — un rapporto stratigrafico, a voce.

    Le due unità devono ESISTERE. Un arco fra due id che nessuno può risolvere
    è peggio di un arco che manca: la matrice lo disegna, e la freccia punta
    nel vuoto. Quindi si controlla, e se una delle due non c'è si dice quale.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from .operazioni import OperazioniError

        left = str(slots.get("us") or "").strip()
        right = str(slots.get("other") or "").strip()
        said = str(slots.get("relation") or "").strip().lower()

        if not left or not right:
            return ToolResult(
                ok=False,
                message="Mi servono due unità: «la 12 copre la 18».")
        # lo stesso numero della scheda: «la US 12 copre la us18» è la 12 e la 18
        try:
            left = unit_number(left, reference_scheda())
            right = unit_number(right, reference_scheda())
        except NotAUnitNumber as wrong:
            return ToolResult(ok=False, message=str(wrong))
        if left == right:
            return ToolResult(
                ok=False,
                message=f"La US {left} non può essere in rapporto con se stessa.")

        mapping = RELATIONS.get(said)
        if mapping is None:
            return ToolResult(
                ok=False,
                message=(f"Non conosco il rapporto «{said}». So: "
                         + ", ".join(sorted(RELATIONS)) + "."))
        edge_type, direction = mapping
        box = RELATION_FIELDS[said]

        # UNA RELAZIONE DEL DATAMODEL SENZA CASELLA («contemporaneo a»): la
        # stessa via del generatore, con un rapporto dichiarato invece che
        # una casella — stub, simmetrici ordinati, id e `noop` sono quelli.
        if not box:
            scheda = reference_scheda()
            try:
                made, process, outcomes, landed, already, held = _through_the_recipe(
                    graph_writer, scheda, {}, number=left, create=False,
                    author=author, kind="relate_su",
                    detail=f"US {left} {said} US {right}, detto sul campo",
                    relations=[(edge_type, direction, right)],
                    lang=slots.get("lang"))
            except OperazioniError as wrong:
                return ToolResult(ok=False, message=str(wrong),
                                  data={"missing": [left]})
            if made.refused:
                return ToolResult(ok=False, message="; ".join(made.refused.values()))
            box = ""
        else:
            made = None

        # LA STESSA VIA DELLA SCHEDA: «la 12 copre la 18» è la casella COPRE
        # della US 12 con dentro la 18 — e il generatore ne fa l'arco che la
        # ricetta dichiara. `additive`: una frase aggiunge UN rapporto, non
        # riscrive la casella togliendo gli altri.
        #
        # L'unità che FA l'azione deve esistere (`create=False`: è un
        # aggiornamento, e un numero sbagliato non diventa una US nuova).
        # L'ALTRA, se non c'è, si segna minima — la stessa decisione della
        # scheda (`operazioni.py`, decisione 1): un rapporto detto è
        # un'osservazione che quella unità esiste.
        if made is None:
            scheda = reference_scheda()
            try:
                made, process, outcomes, landed, already, held = _through_the_recipe(
                    graph_writer, scheda, {box: [right]}, number=left, create=False,
                    author=author, kind="relate_su",
                    detail=f"US {left} {said} US {right}, detto sul campo",
                    additive=True, lang=slots.get("lang"))
            except OperazioniError as wrong:
                return ToolResult(ok=False, message=str(wrong),
                                  data={"missing": [left]})
            if made.refused:
                return ToolResult(ok=False, message="; ".join(made.refused.values()))
        edge = next((o for o in made.ops if o["op"] == "add_edge"), None)
        message = f"Registrato: US {left} {said} US {right}."
        if made.stubs:
            message += (f" La US {right} non c'era ancora: l'ho segnata da "
                        f"compilare.")
        return ToolResult(
            ok=True,
            message=message,
            delta=GraphDelta(edges=[{k: edge[k] for k in ("id", "source",
                                                         "target", "edge_type")}]
                             if edge else [], process=process, author=author),
            data={"edge_id": edge["id"] if edge else None,
                  "edge_type": edge_type,
                  "source": edge["source"] if edge else None,
                  "target": edge["target"] if edge else None,
                  # Cosa è stato DETTO, oltre a cosa è stato scritto: chi
                  # rilegge deve poter vedere che «coperta da» è diventata un
                  # `overlies` a capi scambiati e non un tipo inverso.
                  "said": said, "direction": direction, "field": box or None,
                  # fisica (AP11) o no: la distinzione che il datamodel fa
                  "physical": _physical(edge_type),
                  "stubs": list(made.stubs)})

    return ToolDescriptor(
        name="relate_su",
        # LE FRASI SONO LE CHIAVI DELLA MAPPA, non una seconda lista.
        #
        # Scritte a mano erano subito divergenti: la mappa conosceva «coperta
        # da», «riempita da» e «contemporanea a» — le forme al femminile, che
        # sono quelle che si dicono di una US — e la lista degli intenti no,
        # quindi «la 12 è coperta dalla 18» non veniva riconosciuta affatto.
        # Trovato provando le frasi vere, non leggendo il codice.
        intents=sorted(RELATIONS) + ["rapporto fra", "metti in rapporto"],
        input_schema=[
            Slot("us", "string", True, "la prima unità — quella che fa l'azione"),
            Slot("other", "string", True, "la seconda unità"),
            Slot("relation", "string", True,
                 "il rapporto, nelle parole dette: copre, tagliato da, "
                 "uguale a…"),
        ],
        description="Registra un rapporto stratigrafico fra due unità.",
        service="s3dgraphy", handler=handler)


# ── 1quater · validate_field — la conferma umana ────────────────────────────

def make_validate_field(graph_writer) -> ToolDescriptor:
    """Una persona guarda un campo che il modello ha composto, e se lo assume.

    **LA VALIDAZIONE TRASFERISCE L'AUTORIALITÀ**: da quel momento il campo è di
    chi l'ha confermato, e il grafo lo dice. Resta scritto che il valore
    l'aveva proposto una macchina (`composed_by`), perché cancellarlo
    trasformerebbe una validazione in una riscrittura della storia.

    Non tocca il VALORE. Correggere un campo è `update_su`, e sono due atti
    diversi: «ho letto e va bene» non è «ho cambiato». Un tool che facesse
    entrambe le cose renderebbe impossibile distinguerli nel record.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        number = str(slots.get("us") or "").strip()
        wanted = slots.get("fields")
        if isinstance(wanted, str):
            wanted = [wanted]
        if not number or not wanted:
            return ToolResult(
                ok=False,
                message="Mi servono l'unità e quali campi hai controllato.")

        unit_id = unit_id_for(number)
        if not graph_writer.has_node(unit_id):
            return ToolResult(
                ok=False,
                message=f"Non trovo la US {number} in questo grafo.")

        # Lo STATO DI PRIMA, letto dal grafo (le due forme dell'autore)
        before = graph_writer.node(unit_id) or {}
        at = _now()
        todo: List[str] = []
        holders: List[str] = []
        skipped: List[str] = []
        for field in wanted:
            wrote = _nodes_of_field(graph_writer, unit_id, field)
            said = authorship.read(before, field, wrote)
            if said["by"] != authorship.AI or said["validated"]:
                # Un campo che nessun modello ha composto non ha bisogno di
                # essere validato, e dirgli di sì sarebbe mettere una spunta
                # accanto a un'affermazione che nessuno ha messo in dubbio.
                skipped.append(field)
                continue
            todo.append(field)
            # la firma sta sul NODO che la casella ha scritto (la sua
            # proprietà), o sull'unità se la casella non ha un nodo suo
            for holder in ([str(n["id"]) for n in wrote] or [unit_id]):
                if holder not in holders:
                    holders.append(holder)

        # UN NODO, UN CONTROLLO: `validated_by` sta sul nodo, non sulla casella.
        # Le caselle dell'unità che non hanno un nodo loro stanno tutte sul
        # nodo dell'unità, e firmarlo le controlla tutte: si dicono.
        if unit_id in holders:
            said_fields = ((before.get("data") or {}).get("ai_assisted") or {}).get("fields") or []
            own = [k.split(".", 1)[1] for k in (before.get("data") or {})
                   if k.startswith("authorship.")]
            for other in [*said_fields, *own]:
                if other not in todo and not _nodes_of_field(graph_writer, unit_id, other) \
                        and authorship.read(before, other)["by"] == authorship.AI \
                        and not authorship.read(before, other)["validated"]:
                    todo.append(other)

        if not todo:
            return ToolResult(
                ok=True,
                message=(f"Su US {number} non c'è niente da validare: "
                         f"{', '.join(skipped)} "
                         f"{'non è' if len(skipped) == 1 else 'non sono'} "
                         f"stat{'o' if len(skipped) == 1 else 'i'} "
                         f"compost{'o' if len(skipped) == 1 else 'i'} da un "
                         f"modello."),
                data={"us": number, "validated": [], "skipped": skipped})

        from .firma import validation_ops
        from s3dgraphy import api as _api
        stamp = _op_now()
        signed, _by = validation_ops(graph_writer.section(), holders,
                                     orcid=author or "", ts=stamp)
        if not _by:
            return ToolResult(ok=False, message="Una validazione è una firma, con "
                              "il tuo ORCID iD: questa stanza non sa chi sei.")
        process = _process_node(
            "validate_field", author, unit_id,
            f"US {number}: {len(todo)} campi validati da una persona")
        signed.append(_api.make_op("add_node", id=process["id"], node=process, ts=stamp))
        try:
            graph_writer.send(signed, author=author)
            _note_write()
        except Exception as exc:                                 # noqa: BLE001
            return ToolResult(ok=False, message=str(exc))

        return ToolResult(
            ok=True,
            message=f"US {number}: {len(todo)} campi validati.",
            delta=GraphDelta(process=process, author=author),
            data={"us": number, "validated": todo, "skipped": skipped})

    return ToolDescriptor(
        name="validate_field",
        intents=["valida", "confermo", "va bene così", "ho controllato",
                 "valida il campo", "confermo la scheda"],
        input_schema=[
            Slot("us", "string", True, "il numero dell'unità"),
            Slot("fields", "id", True, "i campi controllati"),
        ],
        description="Conferma i campi che un modello ha composto: "
                    "l'autorialità passa alla persona.",
        service="s3dgraphy", handler=handler)


# ── 2 · which_project ────────────────────────────────────────────────────────

def make_which_project(graph_writer) -> ToolDescriptor:
    """The question that orients somebody who has been digging for six hours."""

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        study = graph_writer.study_name()
        if not study:
            return ToolResult(
                ok=True,
                message="Non sto lavorando su nessuno studio: questo nodo non "
                        "ha ancora un progetto aperto.",
                data={"study": None})
        units = graph_writer.count_units()
        return ToolResult(
            ok=True,
            message=f"Stai lavorando su «{study}», "
                    f"{units} unità registrate finora.",
            data={"study": study, "units": units})

    return ToolDescriptor(
        name="which_project",
        intents=["in che progetto sto lavorando", "che progetto è questo",
                 "dove sono", "quale progetto"],
        description="Legge lo studio attivo e risponde a voce.",
        service="s3dgraphy", writes=False, handler=handler)


# ── 3 · attach_photo_to_su ───────────────────────────────────────────────────

def _stamp_it(asset_store, graph_writer, delta: GraphDelta,
              resource_id: str) -> Optional[Dict[str, Any]]:
    """Il timbro DTC della risorsa appena nata, nella dispensa accanto ai byte.

    Nel gesto e senza rete (`app/timbro.py`). Un timbro che non si emette NON
    fa fallire la foto — la foto è la cosa che serve allo scavo — ma si dice:
    `NotInTheGraph` vuol dire che si stava timbrando qualcosa che il grafo non
    conosce, e la risposta giusta è la frase, non un timbro vuoto.
    """
    from .timbro import NotInTheGraph, stamp_resource
    nodes = list(delta.nodes) + ([delta.process] if delta.process else [])
    try:
        entry = stamp_resource(asset_store, graph_writer, nodes,
                               list(delta.edges), resource_id)
    except NotInTheGraph as missing:
        log.warning("%s", missing)
        return {"ok": False, "said": str(missing)}
    except Exception as exc:              # noqa: BLE001 — la foto c'è comunque
        log.warning("timbro non emesso per %s: %s", resource_id, exc)
        return {"ok": False,
                "said": f"Il timbro della foto non è stato emesso: {exc}"}
    if entry is None:
        return None
    return {"ok": True, "state": entry.get("state"), "ref": entry.get("ref")}


def _photo_unit(graph_writer, number: str, node: str) -> Tuple[str, str, str]:
    """L'unità a cui va una foto: `(id, come si chiama, "")`, o `("", "", frase)`.

    MICRO l'iPhone sul banco (22 dicembre 2026). Fino a qui l'id era
    `f"US{number}"` e basta: «Us10» diventava `USUs10`, «US1» `USUS1`, e
    un'unità importata («US_03», `u-03`) non si trovava mai — la foto tornava
    «Non trovo la US» anche per un'unità che E.D. vedeva nell'elenco.

    Adesso, in quest'ordine: l'id del NODO, se il dispositivo lo manda (la
    scelta dall'elenco delle unità); poi il numero come lo trova la scheda
    (`operazioni._find_unit`: «US1», «us 1», «1» e «01» sono la stessa unità,
    mai la prima trovata fra due). Il nome resta com'è scritto."""
    from .operazioni import (NumberInManyAreas, UnitConflict, _Context, _find_unit,
                             _is_unit)

    def named(found: Dict[str, Any]) -> str:
        return str(found.get("name") or found.get("id") or "").split(" — ")[0].strip()

    if node:
        found = graph_writer.node(node) if graph_writer.has_node(node) else None
        if found is not None:
            # NON SOLO UN'UNITÀ (23 dicembre 2026): un reperto, un documento,
            # un luogo — ciò che il datamodel lascia legare a una risorsa
            # (`app/foto.py`). Un nodo che l'arco non ammette si dice.
            from .foto import edge_for
            if edge_for(found) is None:
                return "", "", (f"«{named(found)}» non riceve una foto: il "
                                f"datamodel non lega una risorsa a un nodo "
                                f"di tipo {found.get('node_type') or '?'}.")
            return node, named(found), ""
    if not number:
        return "", "", "Dimmi a quale unità va la foto."
    minted = unit_id_for(number)
    if graph_writer.has_node(minted):
        return minted, f"US {number}", ""
    ctx = _Context(graph_writer.section())
    #: il NOME come è scritto nell'elenco («US_03»): una sola unità che si
    #: chiama così è quella
    same = [n for n in ctx.nodes.values()
            if _is_unit(n) and named(n).lower() == number.lower()]
    if len(same) == 1:
        return str(same[0]["id"]), named(same[0]), ""
    try:
        bare = unit_number(number)
    except NotAUnitNumber:
        bare = number
    try:
        found = _find_unit(ctx, bare)
    except (UnitConflict, NumberInManyAreas) as two:
        return "", "", str(two)
    if found is None:
        return "", "", (f"Non trovo la US {number}. Creala prima, "
                        f"o dimmi un altro numero.")
    return str(found["id"]), named(found), ""


def make_attach_photo(graph_writer, asset_store) -> ToolDescriptor:
    """A photo becomes a resource of a unit.

    Two acts, in this order and not the other: the bytes go to the store FIRST,
    then the graph points at them. If the node dies in between, there is an
    orphan object in a bucket — recoverable. The other order would put a
    reference in a shared graph to bytes that do not exist, which every client
    would then fail to load.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        number = str(slots.get("us") or "").strip()
        photo = slots.get("photo")
        if not isinstance(photo, (bytes, bytearray)) or not photo:
            return ToolResult(ok=False,
                              message="Non ho ricevuto nessuna foto.")

        # IL DIGEST CHE IL CLIENT DICHIARA, verificato PRIMA di scrivere.
        #
        # Misurato: un base64 troncato a un multiplo di 4 si decodifica pulito
        # e produce mezza foto — 200 007 byte su 400 014, senza il `FFD9` che
        # chiude un JPEG — con un `ref` perfettamente valido. Una probabilità
        # su quattro, e dopo non se ne accorge più nessuno, perché il
        # content-addressing rende quel mezzo file coerente con il proprio nome.
        #
        # Chi non dichiara niente passa come prima: rifiutare chi tace
        # romperebbe in una notte ogni client che oggi manda foto. È un
        # controllo che si può fare, non un cancello che si può chiudere —
        # e la differenza è dichiarata qui e in `/health`.
        try:
            spool_verify(bytes(photo), str(slots.get("sha256") or ""))
        except ValueError as storto:
            return ToolResult(ok=False, message=str(storto),
                              data={"us": number, "reason": "digest-mismatch"})
        unit_id, unit_name, why = _photo_unit(
            graph_writer, number, str(slots.get("node") or "").strip())
        if not unit_id:
            # Not an error, and not a silent creation either: saying it is what
            # lets somebody fix the number they just spoke.
            return ToolResult(ok=False, message=why,
                              data={"us": number, "reason": "unknown-unit"})

        stored = asset_store.put(bytes(photo),
                                 str(slots.get("media_type") or "image/jpeg"))
        digest = stored["sha256"]
        resource_id = f"{unit_id}.photo.{digest[:12]}"

        resource = {
            "id": resource_id, "node_type": "resource",
            "name": str(slots.get("filename") or f"foto {unit_name}"),
            "data": {"url": stored.get("url") or stored["ref"],
                     "checksum": stored["ref"], "residency": "reference",
                     "media_type": stored.get("media_type"),
                     "created_by": author, "created_at": _now()},
        }

        # ── quello che la foto porta con sé, TRASPORTATO e non capito ───────
        #
        # Stessa regola dei `rapporti` di pyArchInit qui sopra: sotto una chiave
        # sola, così chi legge distingue sempre quello che questo servizio ha
        # CAPITO da quello che ha soltanto portato. Dal 1 dicembre (decisione
        # di E.D.) DUE cose si promuovono, e solo quelle: lo strumento e
        # l'istante di scatto, nell'evento di acquisizione (`shot_of`, sotto).
        # Il resto resta qui — la posizione per prima: misurata su ventuno
        # foto vere, **zero** l'avevano, e senza incertezza non entra.
        #
        # `created_at` qui sopra è QUANDO LA RIGA È STATA SCRITTA. Non è la
        # stessa cosa di `DateTimeOriginal`, e sulla foto misurata stanotte
        # fra i due ci sono cinque anni.
        portati = exif.read(bytes(photo))
        if portati:
            resource["data"]["source_fields"] = {"exif": portati}
        # L'ARCO CHE IL DATAMODEL PREVEDE per quel tipo (`foto.edge_for`):
        # oggi `has_linked_resource` per ogni tipo che riceve una foto
        from .foto import PHOTO_EDGE, edge_for
        linked = edge_for(graph_writer.node(unit_id)) or PHOTO_EDGE
        edge = {"id": f"{unit_id}__{linked}__{resource_id}",
                "source": unit_id, "target": resource_id,
                "edge_type": linked}
        process = _process_node("attach_photo_to_su", author,
                                f"{unit_id}:{digest[:12]}",
                                (f"foto legata alla US {number}"
                                 if unit_id == unit_id_for(number)
                                 else f"foto legata a {unit_name}"))
        # COME È NATA (1 dicembre): l'evento di scatto, se l'EXIF lo dice. Entra
        # nella stessa delta, cioè nelle stesse operazioni firmate.
        scatto_nodi, scatto_archi = shot_of(portati, resource_id, digest, author)
        delta = GraphDelta(nodes=[resource, *scatto_nodi],
                           edges=[edge, *scatto_archi], process=process,
                           author=author)
        graph_writer.apply(delta)
        _note_write()
        timbro = _stamp_it(asset_store, graph_writer, delta, resource_id)
        return ToolResult(
            ok=True,
            message=(f"Foto allegata alla US {number}." if unit_id == unit_id_for(number)
                     else f"Foto allegata a {unit_name}.")
                    + ("" if not timbro or timbro.get("ok", True)
                       else f" {timbro['said']}"),
            delta=delta,
            data={"us": number, "unit": unit_id, "resource_id": resource_id,
                  "sha256": stored["ref"], "created": stored.get("created"),
                  **({"stamp": timbro} if timbro else {})})

    return ToolDescriptor(
        name="attach_photo_to_su",
        intents=["questa foto è per la us", "questa foto va sulla us",
                 "allega la foto alla us", "foto per la us"],
        input_schema=[Slot("us", "string", True, "il numero dell'unità"),
                      Slot("photo", "bytes", True, "i byte dell'immagine"),
                      Slot("node", "string", False,
                           "l'id del nodo dell'unità, scelta dall'elenco"),
                      Slot("filename", "string", False, "il nome del file"),
                      Slot("media_type", "string", False, "il tipo MIME"),
                      Slot("sha256", "string", False,
                           "il digest che il client si aspetta, verificato "
                           "prima di scrivere")],
        description="La foto va nell'object store e diventa una risorsa "
                    "dell'unità.",
        service="s3dgraphy", handler=handler)


def _bytes_by_the_node(graph_writer, withdraw, record_id: str,
                       retracted: Dict[str, Any], data: Dict[str, Any], *,
                       queued: bool, author: Optional[str]) -> ToolResult:
    """Dopo i due atti e il D7: i byte li chiede al server chi ritira, e il D7
    dice la risposta (`update_field data.retracted`).

    Un ritiro che la stanza non ha ancora preso (in coda, senza rete) non
    chiede niente: il server risponderebbe 409, perché la stanza nomina ancora
    quei byte. Restano, e il D7 lo dice."""
    from s3dgraphy import api

    from .foto import bytes_from_node
    if queued:
        said = {"bytes": "kept",
                "kept_because": ["la stanza non ha ancora preso il ritiro"],
                "sentence": "Il file resta: il ritiro aspetta la rete, e i byte "
                            "si chiedono al nodo quando la stanza l'ha preso."}
    else:
        from .foto import references, withdraw_settled
        try:
            answer = withdraw_settled(
                withdraw, retracted["sha256"], room=getattr(graph_writer, "room_id", None),
                still_named=lambda: bool(references(graph_writer.section(),
                                                    retracted["sha256"])))
        except Exception as exc:                                 # noqa: BLE001
            log.warning("ritiro: il nodo non ha risposto per %s: %s",
                        retracted["sha256"], exc)
            answer = None
        said = bytes_from_node(answer)
    fatto = {**{k: v for k, v in retracted.items() if k != "bytes"},
             **{k: v for k, v in said.items() if k != "sentence"}}
    try:
        graph_writer.send([api.make_op("update_field", node_id=record_id,
                                       field="data.retracted", value=fatto,
                                       ts=_op_now())], author=author)
    except Exception as exc:                                     # noqa: BLE001
        log.warning("ritiro: il D7 %s non dice ancora dei byte: %s", record_id, exc)
    data.update({k: v for k, v in said.items() if k != "sentence"})
    return ToolResult(ok=True, data=data, message=(
        "Foto ritirata: è uscita da questa stanza. " + said["sentence"]))


# ── 3bis · retract_photo — una foto mandata per errore (23 dicembre 2026) ───

def make_retract_photo(graph_writer, asset_store) -> ToolDescriptor:
    """Una foto mandata per errore esce dalla stanza, e la DTC lo registra.

    Il piano è di `app/foto.py::plan_retract` (i due atti di `retract_ops` del
    server per la risorsa e lo scatto, `remove_edge` per i loro archi); qui si
    decide chi può, si chiede la conferma in più per una foto già verificata,
    si manda la lista con `graph_writer.send` (la sola via al grafo), e poi i
    byte:

    * **in una stanza li toglie il server** (`withdraw_asset` della stanza,
      `DELETE /v1/rooms/{id}/asset/{ref}`, 23 dicembre 2026): solo lui sa
      quante stanze nominano quel digest. Il D7 nasce con i due atti
      (`bytes: asked`) e poi dice la risposta (`bytes: kept` con le stanze,
      o `removed`);
    * **nel contenitore locale** (nessuna stanza) escono dallo store di questo
      nodo, solo se nessun'altra risorsa del contenitore li nomina.

    Chi può: chi l'ha mandata (`data.created_by` == chi firma), o chi la rotta
    dice che può per ruolo (`foto.MAY_ANY`, letto dalla stanza: owner, admin).
    Per i byte il server rifà la sua domanda, con la firma di chi ritira.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from .foto import MAY_ANY, bytes_from_node, plan_retract

        digest = str(slots.get("sha256") or "").strip()
        node_id = str(slots.get("node_id") or "").strip()
        if not digest and not node_id:
            return ToolResult(ok=False, message="Dimmi quale foto ritirare.")
        plan = plan_retract(graph_writer.section(), digest=digest, node_id=node_id)
        if not plan["resources"]:
            return ToolResult(ok=False,
                              message="Non trovo questa foto nella stanza: forse "
                                      "è già stata ritirata.",
                              data={"reason": "not-found", "sha256": plan["digest"]})
        mine = all(a and a == author for a in plan["authors"])
        if not mine and not MAY_ANY.get():
            return ToolResult(ok=False,
                              message="Ritira una foto chi l'ha mandata, o chi ha "
                                      "nella stanza il ruolo per farlo (owner, admin).",
                              data={"reason": "not-yours", "sha256": plan["digest"]})
        if plan["verified"] and not slots.get("confirm"):
            chi = ", ".join(sorted({v["by"] for v in plan["verified"]}))
            return ToolResult(ok=False,
                              message=f"Questa foto è già stata verificata da {chi}: "
                                      f"ritirandola esce anche la sua verifica. "
                                      f"Conferma, e la ritiro.",
                              data={"reason": "verified", "needs_confirm": True,
                                    "verified": plan["verified"],
                                    "sha256": plan["digest"]})
        #: I BYTE: in una stanza li conta e li toglie il server; nel
        #: contenitore locale restano se un'altra risorsa li nomina
        withdraw = getattr(graph_writer, "withdraw_asset", None)
        in_room = callable(withdraw)
        kept_because: List[str] = []
        if not in_room:
            kept_because = [f"nella stanza: {o}" for o in plan["others"]]
            if not callable(getattr(asset_store, "delete", None)) and not kept_because:
                kept_because.append("lo store di questo nodo non sa togliere byte")
        at = _now()
        record = _process_node(
            "retract_photo", author, f"{plan['digest']}:{','.join(plan['resources'])}",
            f"foto ritirata · {plan['digest'][:19]}…")
        retracted: Dict[str, Any] = {
            "sha256": plan["digest"], "resources": plan["resources"],
            "on": plan["on"], "by": author, "at": at,
            "was_verified": bool(plan["verified"])}
        if in_room:
            retracted["bytes"] = "asked"
        else:
            retracted["bytes"] = "kept" if kept_because else "removed"
            if kept_because:
                retracted["kept_because"] = kept_because
        record["data"]["retracted"] = retracted
        # GLI OROLOGI: una rimozione si timbra prima di applicarla (s3Dgraphy
        # crdt), e il relay onora il `ts` del client.
        #
        # …e le RIMOZIONI un millisecondo DOPO l'ultimo orologio del nodo: un
        # campo con lo stesso istante e un autore che vince il pareggio
        # (`crdt.clock_order`) farebbe risorgere il nodo — misurato con una
        # verifica scritta nello stesso millisecondo.
        from .foto import timed_ops
        stamp = _op_now()
        ops = timed_ops(graph_writer.section(), plan, stamp)
        from s3dgraphy import api
        ops.append(api.make_op("add_node", id=record["id"], node=record, ts=stamp))
        try:
            outcomes = graph_writer.send(ops, author=author)
            _note_write()
        except Exception as exc:                                 # noqa: BLE001
            return ToolResult(ok=False, message=str(exc),
                              data={"reason": "room", "sha256": plan["digest"]})
        refused = [o for o in outcomes if not o.get("applied")
                   and o.get("reason") not in ("queued", "idempotent", "stale")]
        queued = any(o.get("queued") for o in outcomes)
        data: Dict[str, Any] = {"sha256": plan["digest"], "resources": plan["resources"],
                                "record": record["id"], "queued": queued}
        if refused:
            data["refused"] = refused
            return ToolResult(ok=False, data={**data, "reason": "room"}, message=(
                f"La stanza non ha preso il ritiro: {refused[0].get('reason')}."))
        if in_room:
            return _bytes_by_the_node(graph_writer, withdraw, record["id"], retracted,
                                      data, queued=queued, author=author)
        if kept_because:
            data.update(bytes="kept", kept_because=kept_because)
            return ToolResult(ok=True, data=data, message=(
                "Foto ritirata dalla stanza. I suoi byte restano: "
                + "; ".join(kept_because) + "."))
        try:
            esito = asset_store.delete(plan["digest"])
        except Exception as exc:                                 # noqa: BLE001
            data.update(bytes="kept", kept_because=[f"lo store non ha risposto: {exc}"])
            return ToolResult(ok=True, data=data, message=(
                f"Foto ritirata dalla stanza. I suoi byte restano: lo store non "
                f"ha risposto ({exc})."))
        data.update(bytes="removed", store=esito)
        return ToolResult(ok=True, data=data,
                          message="Foto ritirata: è uscita dalla stanza e dallo store.")

    return ToolDescriptor(
        name="retract_photo",
        intents=["ritira la foto"],
        input_schema=[Slot("sha256", "string", False, "il digest della foto"),
                      Slot("node_id", "string", False, "la risorsa da ritirare"),
                      Slot("confirm", "boolean", False,
                           "sì anche se la foto è già stata verificata")],
        description="Una foto mandata per errore esce dalla stanza (due atti), "
                    "la DTC registra il ritiro, i byte li toglie il server se nessuna "
                    "stanza li nomina più.",
        service="s3dgraphy", handler=handler)


# ── 3ter · migrate_bags — il sacchetto del modello vecchio (23 dicembre 2026) ─

def _quanti(n: int, one: str, many: str) -> str:
    """«1 sacchetto», «2 sacchetti»."""
    return f"{n} {one if n == 1 else many}"


def make_migrate_bags(graph_writer) -> ToolDescriptor:
    """Una stanza col sacchetto del modello vecchio si porta al sacchetto nodo.

    La regola è di s3Dgraphy (`api.migrate_bags`); il piano e il D7 sono di
    `app/sacchetti.py`. Qui si dice chi può (una persona firmata: l'atto porta
    il suo nome) e che cosa è successo. Una stanza già migrata non manda niente.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from .sacchetti import migrate_room

        if not author:
            return ToolResult(ok=False, data={"reason": "unsigned"},
                              message="Migra la stanza una persona firmata: "
                                      "l'atto porta il suo nome.")
        try:
            done = migrate_room(graph_writer, author, ts=_op_now(), now=_now())
            _note_write()
        except Exception as exc:                                 # noqa: BLE001
            return ToolResult(ok=False, message=str(exc), data={"reason": "room"})
        if not done["migrated"]:
            return ToolResult(ok=True, data={"migrated": False},
                              message="La stanza ha già il sacchetto come nodo: "
                                      "niente da migrare.")
        refused = [o for o in done["outcomes"] if not o.get("applied")
                   and o.get("reason") not in ("queued", "idempotent", "stale")]
        said = done["report"]
        data = {"migrated": True, "record": done["record"], **said}
        if refused:
            return ToolResult(ok=False, data={**data, "refused": refused, "reason": "room"},
                              message=f"La stanza non ha preso la migrazione: "
                                      f"{refused[0].get('reason')}.")
        message = (f"Sacchetti migrati: "
                   f"{_quanti(len(said['bags_created']), 'sacchetto nato', 'sacchetti nati')}, "
                   f"{_quanti(said['counts_moved'], 'conteggio spostato', 'conteggi spostati')}, "
                   f"{_quanti(said['finds_linked'], 'reperto legato', 'reperti legati')} "
                   f"al suo sacchetto.")
        if said["left"]:
            message += f" Restano come erano: {len(said['left'])} (il perché è nell'atto)."
        return ToolResult(ok=True, data=data, message=message)

    return ToolDescriptor(
        name="migrate_bags",
        intents=["migra i sacchetti"],
        input_schema=[],
        description="Una stanza col sacchetto del modello vecchio passa al "
                    "sacchetto nodo (s3Dgraphy migrate_bags), una volta sola, "
                    "e la DTC lo registra.",
        service="s3dgraphy", handler=handler)


# ── 4 · ingest_photos ────────────────────────────────────────────────────────

def make_ingest_photos(graph_writer, asset_store) -> ToolDescriptor:
    """Several photos at once, queued to a unit.

    The same act as `attach_photo_to_su`, repeated — and it reuses that tool's
    handler rather than growing a second write path, because two implementations
    of "a photo belongs to a unit" would eventually disagree about what one is.
    """
    single = make_attach_photo(graph_writer, asset_store)

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        photos = slots.get("photos") or []
        if not isinstance(photos, list) or not photos:
            return ToolResult(ok=False, message="Non ho ricevuto nessuna foto.")
        nodes: List[Dict[str, Any]] = []
        edges: List[Dict[str, Any]] = []
        stored = 0
        for index, photo in enumerate(photos):
            one = single.handler({**slots, "photo": photo,
                                  "filename": f"foto {index + 1} "
                                              f"US {slots.get('us')}"}, author)
            if not one.ok:
                return one            # the first refusal is the answer
            nodes.extend(one.delta.nodes)
            edges.extend(one.delta.edges)
            stored += 1
        number = str(slots.get("us") or "").strip()
        process = _process_node("ingest_photos", author,
                                f"US{number}:{stored}",
                                f"{stored} foto in coda alla US {number}")
        return ToolResult(
            ok=True,
            message=f"Ho messo {stored} foto sulla US {number}.",
            delta=GraphDelta(nodes=nodes, edges=edges, process=process,
                             author=author),
            data={"us": number, "stored": stored})

    return ToolDescriptor(
        name="ingest_photos",
        intents=["ti passo delle foto", "prendo delle foto",
                 "queste foto sono per la us"],
        input_schema=[Slot("us", "string", True, "il numero dell'unità"),
                      Slot("photos", "bytes", True, "le immagini")],
        description="Più foto nello store, in coda a un'unità.",
        service="s3dgraphy", handler=handler)


# ── 4b · la dettatura, depositata (1 dicembre 2026) ─────────────────────────

#: Quale caricamento È una registrazione. Il passthrough riceve il TESTO già
#: trascritto (ATRIUM, o una persona che scrive) sulla stessa porta, e un testo
#: non è un documento audio da tenere: si deposita solo ciò che suona.
_AUDIO_SUFFIXES = (".webm", ".ogg", ".oga", ".opus", ".wav", ".mp3", ".m4a",
                   ".aac", ".flac", ".3gp", ".amr", ".caf")


def is_recording(raw: bytes, media_type: Optional[str] = None,
                 filename: Optional[str] = None) -> bool:
    """Questi byte sono una registrazione (e non un testo già trascritto)?

    Il tipo dichiarato decide quando dice qualcosa (`audio/*`, `video/webm` —
    è il contenitore di `MediaRecorder` in Chrome — contro `text/*`); poi
    l'estensione; poi i byte: un testo UTF-8 leggibile è una trascrizione.
    """
    kind = str(media_type or "").split(";")[0].strip().lower()
    if not raw:
        return False
    if kind.startswith("audio/") or kind == "video/webm":
        return True
    if kind.startswith("text/"):
        return False
    if str(filename or "").lower().endswith(_AUDIO_SUFFIXES):
        return True
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        return True
    return any(not (c.isprintable() or c.isspace()) for c in text)


def recording_media_type(media_type: Optional[str],
                         filename: Optional[str]) -> str:
    """Il tipo da scrivere sulla risorsa: quello dichiarato, se dice audio;
    altrimenti dall'estensione; altrimenti `application/octet-stream` — un tipo
    inventato sarebbe un'affermazione sul formato che nessuno ha fatto."""
    kind = str(media_type or "").split(";")[0].strip().lower()
    if kind.startswith("audio/") or kind == "video/webm":
        return "audio/webm" if kind == "video/webm" else kind
    name = str(filename or "").lower()
    for suffix, guess in ((".webm", "audio/webm"), (".ogg", "audio/ogg"),
                          (".oga", "audio/ogg"), (".opus", "audio/ogg"),
                          (".wav", "audio/wav"), (".mp3", "audio/mpeg"),
                          (".m4a", "audio/mp4"), (".aac", "audio/aac"),
                          (".flac", "audio/flac"), (".3gp", "audio/3gpp"),
                          (".amr", "audio/amr"), (".caf", "audio/x-caf")):
        if name.endswith(suffix):
            return guess
    return "application/octet-stream"


_ISO_INSTANT = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})?")


#: i due modi della voce (riunione T7.3 del 15 dicembre 2026), come li legge il
#: nodo (`MODE_WORDS` di `stratigraph-server/app/recordings.py`)
VOICE_MODES = ("command", "diary")


def make_deposit_transcript(graph_writer, asset_store) -> ToolDescriptor:
    """Una TRASCRIZIONE, depositata come versione nuova — mai una riscrittura.

    Il testo (e i tempi delle parole, che servono a rileggerlo contro l'audio)
    va nella dispensa come un file JSON, e nasce una risorsa che lo punta con i
    tre dati che l'elenco delle registrazioni del nodo legge: `transcript_of`
    (il digest dell'audio), `engine` (chi l'ha fatta: il motore, o la persona
    che l'ha corretta) e `version`. La versione di prima resta com'era: una
    revisione è un file nuovo e una risorsa nuova (tavola 4/4, «Save revision»).

    Il D7 dice chi: la prima versione è del motore, chiesta da chi registra;
    una revisione è di chi l'ha corretta. La derivazione nel DTC (decisione 4
    di E.D. del 15 dicembre) resta da scrivere: oggi il nodo legge questi tre
    campi sulla risorsa, e il referto del 18 dicembre lo dice.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        of = str(slots.get("transcript_of") or "").strip()
        if not of.startswith("sha256:"):
            return ToolResult(ok=False, message="Di quale registrazione è questa trascrizione?")
        text = str(slots.get("text") or "")
        if not text.strip():
            return ToolResult(ok=False, message="La trascrizione è vuota: non la deposito.")
        try:
            version = int(slots.get("version") or 1)
        except (TypeError, ValueError):
            version = 1
        engine = str(slots.get("engine") or "").strip()
        body = {"transcript_of": of, "version": version, "engine": engine,
                "language": str(slots.get("language") or ""),
                "text": text, "segments": list(slots.get("segments") or []),
                "revised_by": author if slots.get("revision") else None,
                "previous": slots.get("previous") or None}
        raw = json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8")
        stored = asset_store.put(raw, "application/json")
        digest = stored["sha256"]
        resource_id = f"stanza.transcript.{digest[:12]}"
        data: Dict[str, Any] = {
            "url": stored.get("url") or stored["ref"], "checksum": stored["ref"],
            "residency": "reference", "media_type": "application/json",
            "transcript_of": of, "version": version, "engine": engine,
            "created_by": author, "created_at": _now()}
        if slots.get("previous"):
            data["previous"] = str(slots["previous"])
        resource = {"id": resource_id, "node_type": "resource",
                    "name": f"trascrizione v{version}", "data": data}
        process = _process_node(
            "revise_transcript" if slots.get("revision") else "deposit_transcript",
            author, resource_id,
            (f"trascrizione v{version} di {of[:19]}…"
             + (" — rivista" if slots.get("revision") else f" — motore {engine}")))
        delta = GraphDelta(nodes=[resource], edges=[], process=process,
                           author=author)
        graph_writer.apply(delta)
        _note_write()
        return ToolResult(ok=True, message=f"Trascrizione v{version} depositata.",
                          delta=delta,
                          data={"resource_id": resource_id, "sha256": stored["ref"],
                                "version": version, "engine": engine})

    return ToolDescriptor(
        name="deposit_transcript", intents=[], input_schema=[
            Slot("transcript_of", "id", True, "il digest della registrazione"),
            Slot("text", "text", True, "il testo")],
        description="Una trascrizione, come versione nuova accanto alle altre.",
        service="local", handler=handler)


def make_deposit_dictation(graph_writer, asset_store) -> ToolDescriptor:
    """L'audio di una dettatura diventa una RISORSA del grafo di qui.

    La stessa strada di una foto, e non una seconda: i byte nella dispensa
    (`asset_store.put`, nessuna rete nel gesto), una risorsa che li punta, un
    `has_linked_resource` dall'unità detta — o nessun arco, se l'unità non
    c'è: la risorsa sta nel grafo della stanza, ed è lì che la si ritrova —,
    il D7 editoriale, l'acquisizione d'origine (`how` = la registrazione, con
    la sua ora e chi ha parlato) e il timbro emesso offline (`_stamp_it`). Poi
    i byte salgono e il timbro si lega come per le foto.

    **Non è un comando**: non sta nel registro della voce (nessuna frase lo
    chiama). Lo chiama `/v1/listen` quando quello che arriva suona. Non chiama
    ARC e non tocca la trascrizione: è il primo passo del flusso concordato —
    l'audio nel bucket prima, l'indirizzo al servizio di trascrizione dopo.

    **Il genere manca, e si dice.** Il vocabolario `dtc_kinds` di s3Dgraphy non
    ha (1.6.0.dev152) una cattura audio fra le acquisizioni — `photo`,
    `laserscanner`, … `recording_sheet` è una scheda — e un genere inventato qui
    allargherebbe un vocabolario che non è di questo servizio. Il processo porta
    allora la `technique` («dettatura») e non il `dtc_kind`: il timbro dice
    quale operazione, e non l'asse controllato.

    La licenza non si dichiara: nessuno l'ha detta.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        audio = slots.get("audio")
        if not isinstance(audio, (bytes, bytearray)) or not audio:
            return ToolResult(ok=False, message="Non ho ricevuto nessuna registrazione.")
        # L'AUDIO DI UN COMANDO NON SI CONSERVA (E.D., 28 dicembre 2026, che
        # supera la decisione 5 del 15 dicembre): è una copia volante, vive in
        # memoria il tempo di sentirlo e di confermarlo. Restano il testo
        # confermato e la proposta. Si conserva il diario.
        if str(slots.get("mode") or "").strip().lower() == "command":
            return ToolResult(ok=False, data={"reason": "command-audio-not-kept"},
                              message="L'audio di un comando non si conserva: "
                                      "restano il testo confermato e la proposta.")
        try:
            spool_verify(bytes(audio), str(slots.get("sha256") or ""))
        except ValueError as storto:
            return ToolResult(ok=False, message=str(storto),
                              data={"reason": "digest-mismatch"})
        number = str(slots.get("us") or "").strip()
        unit_id = f"US{number}" if number else ""
        linked = bool(unit_id) and graph_writer.has_node(unit_id)
        media_type = recording_media_type(slots.get("media_type"),
                                          slots.get("filename"))
        stored = asset_store.put(bytes(audio), media_type)
        digest = stored["sha256"]
        resource_id = f"{unit_id if linked else 'stanza'}.dictation.{digest[:12]}"
        # IL MODO, DICHIARATO (18 dicembre 2026; decisione 3 di E.D. del 15):
        # `command` o `diary` nella `technique` dell'atto — e la stessa parola
        # sulla risorsa, che è dove l'elenco delle registrazioni del nodo la
        # legge (`stratigraph-server/app/recordings.py`). Senza modo resta
        # «dettatura», come prima: il nodo dice `unknown`, e non indovina.
        mode = str(slots.get("mode") or "").strip().lower()
        mode = mode if mode in VOICE_MODES else ""
        technique = mode or "dettatura"
        data: Dict[str, Any] = {
            "url": stored.get("url") or stored["ref"],
            "checksum": stored["ref"], "residency": "reference",
            "media_type": stored.get("media_type") or media_type,
            "created_by": author, "created_at": _now()}
        if mode:
            data["technique"] = mode
        try:
            seconds = float(slots.get("duration_seconds") or 0)
        except (TypeError, ValueError):
            seconds = 0.0
        if seconds > 0:
            data["duration_seconds"] = round(seconds, 2)
        recorded = str(slots.get("recorded_at") or "").strip()
        if _ISO_INSTANT.fullmatch(recorded):
            data["recorded_at"] = recorded
        # LA RICEVUTA DEL MODELLO (decisione del 30 novembre): se a capire la
        # frase è stato il nodo, la sua `call_ref` viaggia con la risorsa.
        call_ref = str(slots.get("model_call") or "").strip()
        if call_ref:
            data["transformation"] = {"model_call": call_ref}
        word = {"command": "comando", "diary": "diario"}.get(mode, "dettatura")
        resource = {"id": resource_id, "node_type": "resource",
                    "name": (f"{word} US {number}" if linked else word),
                    "data": data}
        edges: List[Dict[str, Any]] = []
        if linked:
            edges.append({"id": f"{unit_id}__has_linked_resource__{resource_id}",
                          "source": unit_id, "target": resource_id,
                          "edge_type": "has_linked_resource"})
        recorded_at = str(slots.get("recorded_at") or "").strip()
        facts = {"recorded_at": recorded_at} \
            if _ISO_INSTANT.fullmatch(recorded_at) else None
        rec_nodes, rec_edges = _acquisition(
            f"dictation:{digest}", resource_id, author,
            name="registrazione della dettatura",
            description=("dettatura" + (f" · US {number}" if linked else "")
                         + (f" · {recorded_at}" if facts else "")),
            technique=technique, facts=facts)
        process = _process_node(
            "deposit_dictation", author,
            f"{resource_id}",
            f"dettatura depositata" + (f" sulla US {number}" if linked else
                                        " nella stanza"))
        delta = GraphDelta(nodes=[resource, *rec_nodes],
                           edges=[*edges, *rec_edges], process=process,
                           author=author)
        graph_writer.apply(delta)
        _note_write()
        timbro = _stamp_it(asset_store, graph_writer, delta, resource_id)
        where = (f"sulla US {number}" if linked else
                 (f"nella stanza: la US {number} non c'è" if number else
                  "nella stanza"))
        return ToolResult(
            ok=True, message=f"Dettatura depositata {where}.", delta=delta,
            data={"resource_id": resource_id, "sha256": stored["ref"],
                  "us": number if linked else None,
                  "media_type": data["media_type"],
                  **({"stamp": timbro} if timbro else {})})

    return ToolDescriptor(
        name="deposit_dictation",
        intents=[],
        input_schema=[Slot("audio", "bytes", True, "la registrazione"),
                      Slot("us", "string", False, "l'unità detta"),
                      Slot("media_type", "string", False, "il tipo MIME"),
                      Slot("filename", "string", False, "il nome del file"),
                      Slot("recorded_at", "string", False,
                           "quando è cominciata la registrazione (ISO 8601)"),
                      Slot("model_call", "string", False,
                           "la ricevuta del nodo, se un modello ha capito"),
                      Slot("sha256", "string", False, "il digest atteso"),
                      Slot("mode", "string", False,
                           "diary — il modo della voce, dichiarato (l'audio "
                           "di un comando non si deposita)"),
                      Slot("duration_seconds", "number", False,
                           "quanto dura la registrazione, in secondi")],
        description="La registrazione nella dispensa, risorsa dell'unità o "
                    "della stanza, col suo timbro.",
        service="s3dgraphy", handler=handler)


# ── 5 · query_kg ─────────────────────────────────────────────────────────────

def make_query_kg(graph_writer) -> ToolDescriptor:
    """A question, answered from the graph, out loud.

    Deliberately small: it answers what the graph plainly says (how many units,
    what is in an epoch or an activity, what a unit is). A retrieval model over
    the documentation is ARC's Document Analysis, and it plugs in as its OWN
    tool — which is exactly what the contract is for.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        question = str(slots.get("question") or "").strip()
        answer = graph_writer.answer(question)
        return ToolResult(ok=True, message=answer,
                          data={"question": question})

    return ToolDescriptor(
        name="query_kg",
        intents=["cosa abbiamo registrato", "quante unità",
                 "cosa c'è", "dimmi"],
        input_schema=[Slot("question", "string", False, "la domanda")],
        description="Una risposta parlata, letta dal grafo.",
        service="s3dgraphy", writes=False, handler=handler)


# ── 6 · build_model ──────────────────────────────────────────────────────────

def make_build_model(graph_writer, asset_store) -> ToolDescriptor:
    """"costruisci il modello 3D di questa US dalle foto" — said out loud.

    The voice does not reconstruct anything. It ASKS the node, which is the
    whole point of the three layers: the meaning of the act is s3Dgraphy's, the
    engine and the store are StratiGraph Server's, and what lives here is one
    sentence turned into one request and one answer read back to somebody whose
    hands are in the soil.

    **It refuses off a room, and says why.** Reconstruction needs the engine and
    the object store, both of which are the NODE's. A field assistant writing to
    its own local container has photographs and no engine — telling somebody
    "I'll build it" and silently doing nothing is the worst of the three
    possible answers.

    **It does not wait.** The engine takes minutes; a person standing over a
    trench does not hold a phone to their ear for them. The tool reports the job
    id, which is what the endpoint's 202 means. Asking «a che punto è il
    modello» OUT LOUD is a tool of its own and is not built here — the poll is
    `GET /v1/photogrammetry/{job_id}` for now, and saying otherwise would be
    promising a sentence that does nothing.

    `asset_store` is taken and not used, deliberately: every tool in this
    registry has the same signature, and the photographs are ALREADY in the
    node's store (that is what `ingest_photos` did). Staging them again from
    here would upload the same bytes twice.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        number = str(slots.get("us") or "").strip()
        cluster = str(slots.get("cluster") or "").strip()
        if not number and not cluster:
            return ToolResult(ok=False,
                              message="Di quale US devo costruire il modello?")
        unit_id = f"US{number}" if number else ""
        target = cluster or unit_id

        room = getattr(graph_writer, "room_id", None)
        caller = getattr(graph_writer, "call", None)
        if not room or caller is None:
            return ToolResult(
                ok=False,
                message="Da qui non posso: il modello lo costruisce il nodo, e "
                        "questo assistente sta scrivendo sul contenitore locale. "
                        "Collegati a una stanza e riprova.",
                data={"reason": "no-room", "target": target})

        mode = str(slots.get("mode") or "local").strip().lower()
        payload: Dict[str, Any] = {"room_id": room, "cluster": target,
                                   "mode": mode}
        if unit_id:
            payload["subject"] = unit_id
        gcps = slots.get("gcps")
        if gcps:
            # a control set arrives as data (from a survey, an import), never
            # dictated: pixels and coordinates are not things anybody says
            payload["gcps"] = gcps
            payload["mode"] = "absolute"

        answer = caller("/v1/photogrammetry", payload)
        if answer is None:
            return ToolResult(
                ok=False,
                message="Non riesco a raggiungere il nodo. Le foto sono al "
                        "sicuro: riprova quando torna la rete.",
                data={"reason": "unreachable", "target": target})
        if answer.get("detail"):
            # the endpoint's own refusal, read out in its own words rather than
            # replaced by a friendlier one that says less
            return ToolResult(ok=False,
                              message=f"Il nodo ha rifiutato: {answer['detail']}",
                              data={"reason": "refused", "target": target,
                                    "detail": answer["detail"]})

        job_id = str(answer.get("job_id") or "")
        count = int(answer.get("image_count") or 0)
        where = ("georeferenziato" if payload["mode"] == "absolute"
                 else "in coordinate locali")
        # NOT promising a phrase that does nothing: asking «a che punto è il
        # modello» out loud needs a tool of its own, and it is not this one. The
        # job id is reported instead, which is what the node's own poll takes.
        return ToolResult(
            ok=True,
            message=(f"Ho avviato la ricostruzione di {target} da {count} foto, "
                     f"{where}. Ci vogliono alcuni minuti; il lavoro è "
                     f"{job_id[:8]}."),
            data={"job_id": job_id, "target": target, "room": room,
                  "mode": payload["mode"], "image_count": count,
                  "status": answer.get("status")})

    return ToolDescriptor(
        name="build_model",
        intents=["costruisci il modello 3d", "costruisci il modello",
                 "fai il modello 3d", "ricostruisci la us",
                 "modello 3d di questa us", "modello dalle foto"],
        input_schema=[Slot("us", "string", False, "il numero dell'unità"),
                      Slot("cluster", "string", False,
                           "l'acquisizione o la risorsa da cui partire"),
                      Slot("mode", "string", False,
                           "local (scala) o absolute (georeferenziato con GCP)"),
                      Slot("gcps", "object", False,
                           "i punti di controllo, se ci sono")],
        description="Le foto già caricate diventano un modello 3D sul nodo, "
                    "con la sua provenienza nel grafo.",
        service="rest", handler=handler)


# ── 7 · open_in_emstudio ─────────────────────────────────────────────────────

def make_open_in_emstudio(graph_writer, asset_store) -> ToolDescriptor:
    """"apri questa stanza in EMStudio" — the round-trip, from the trench.

    Not a transfer and not an export: the graph lives in the ROOM, so opening it
    elsewhere is another client joining the same room. Somebody standing over a
    unit says this, and the person at the laptop finds the study already there.

    **The link names a place and never a permission.** It comes from the node's
    own handoff contract (`GET /v1/rooms/{id}/open`), asked for the room this
    assistant is connected to, and EMStudio signs itself in when it opens.

    Reads nothing and writes nothing — `writes=False`, so the core's no-author
    refusal does not fire: asking where a room can be opened is not an act on
    the record.
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        room = getattr(graph_writer, "room_id", None)
        reader = getattr(graph_writer, "read", None)
        if not room or reader is None:
            return ToolResult(
                ok=False,
                message="Non sono in una stanza: non c'è niente da aprire "
                        "altrove. Questo nodo sta scrivendo sul contenitore "
                        "locale.",
                data={"reason": "no-room"})

        answer = reader(f"/v1/rooms/{room}/open")
        if answer is None:
            return ToolResult(
                ok=False,
                message="Non riesco a raggiungere il nodo per chiedere come si "
                        "apre la stanza. Riprova quando torna la rete.",
                data={"reason": "unreachable", "room": room})
        if answer.get("detail"):
            return ToolResult(ok=False,
                              message=f"Il nodo ha rifiutato: {answer['detail']}",
                              data={"reason": "refused", "room": room})

        card = (answer.get("tools") or {}).get("emstudio") or {}
        # The browser door when the deployment hosts a web build, the desktop
        # scheme otherwise — the same two doors the room browser offers, and the
        # same rule: no door at all beats a door that fails after the click.
        browser = card.get("browser")
        scheme = card.get("scheme") or answer.get("scheme")
        link = browser or scheme
        if not link:
            return ToolResult(
                ok=False,
                message="Questo nodo non sa dire come aprire EMStudio.",
                data={"reason": "no-door", "room": room})

        where = "nel browser" if browser else "in EMStudio"
        return ToolResult(
            ok=True,
            message=f"Ecco il link per aprire la stanza {room} {where}. "
                    f"Non contiene nessun token: EMStudio ti fa entrare da sé.",
            data={"room": room, "link": link,
                  "kind": "browser" if browser else "scheme",
                  "web": answer.get("web"),
                  "carries_token": bool(answer.get("carries_token"))})

    return ToolDescriptor(
        name="open_in_emstudio",
        intents=["apri questa stanza in emstudio", "apri in emstudio",
                 "apri lo studio sul computer", "passa a emstudio"],
        input_schema=[],
        description="Il link per aprire la STESSA stanza in EMStudio — il grafo "
                    "è della stanza, quindi non si trasferisce niente.",
        service="rest", writes=False, handler=handler)


# ── 1quinquies · translate_text — «Traduci», accanto e mai sopra ────────────

def make_translate_text(graph_writer, translator=None) -> ToolDescriptor:
    """Il modello del nodo traduce un testo; nasce una TRADUZIONE, non un valore.

    Un `TranslationNode` con `method: ai` e `ai_assisted` (s3Dgraphy
    `api.add_translation`, via `app/traduzione.py`), raggiunto dall'originale
    con `has_translation` e firmato da chi l'ha chiesta. **L'originale non si
    tocca**: nessuna operazione della lista lo nomina. E la traduzione aspetta
    una persona (`api.to_review`, ragione `ai`) finché qualcuno non la firma —
    oggi in EMStudio (`api.verify`): `validate_field` qui accanto valida le
    CASELLE composte da un modello (`data.authorship.<casella>`), che è
    un'altra cosa, e non si allarga a un nodo per somiglianza.

    Senza un modello sul nodo il tool c'è e lo dice: «If the node has an AI you
    have functions; if it does not, you do not — and the surface says so.»
    """

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from . import traduzione as T
        from .scheda import SchedaError

        lang = str(slots.get("lang") or "").strip()
        field = str(slots.get("field") or "").strip()
        number = str(slots.get("us") or "").strip()
        node_id = str(slots.get("node_id") or "").strip()
        if translator is None or not callable(getattr(translator, "translate", None)):
            return ToolResult(
                ok=False,
                message=("Questo nodo non ha un modello che traduca "
                         "(EM_STRATIFIELD_INTENT_MODEL, EM_STRATIFIELD_INTENT_ENDPOINT): "
                         "una traduzione la puoi scrivere tu, in EMStudio."),
                data={"reason": "no-model"})
        if not (number or node_id):
            return ToolResult(ok=False,
                              message="Mi serve l'unità, o il nodo, da tradurre.")

        section = graph_writer.section()
        try:
            if node_id:
                where, what = node_id, field
            else:
                unit_id = unit_id_for(number)
                if not graph_writer.has_node(unit_id):
                    return ToolResult(
                        ok=False,
                        message=f"Non trovo la US {number} in questo grafo.")
                try:
                    scheda, _why = scheda_for(
                        graph_writer, number,
                        scheda_id=str(slots.get("scheda") or ""),
                        version=str(slots.get("version") or ""))
                except SchedaError:
                    scheda = None
                if scheda is not None and field in scheda._by_id:
                    where, what = T.address_of_box(scheda, section, unit_id, field)
                else:
                    where, what = unit_id, field or "description"
            source = T.source_of(section, where, what)
        except T.TraduzioneError as wrong:
            return ToolResult(ok=False, message=str(wrong))

        from .intent import ExternalModelWarning, _ASKING
        asking = _ASKING.get()
        if asking is not None and asking.accept_external is False:
            return ToolResult(
                ok=False,
                message=("Non l'ho mandato fuori dall'ecosistema: nessun "
                         "modello l'ha letto, e nessuna traduzione è scritta."),
                data={"reason": "declined-external",
                      "avviso_esterno": {"declined": True}})
        try:
            said = translator.translate(source["text"],
                                        source=source["from_lang"] or "und",
                                        target=lang)
        except ExternalModelWarning as warned:
            # L'AVVISO SI MOSTRA, NON SI INGOIA: il ruolo è coperto solo da un
            # servizio di terzi e il nodo non l'ha chiamato. La frase del nodo
            # così com'è; un sì rimanda con `accept_external: true`.
            return ToolResult(ok=False, message=warned.message,
                              data={"reason": "external-warning",
                                    "avviso_esterno": warned.as_dict()})
        if not said or not str(said).strip():
            return ToolResult(
                ok=False,
                message="Il modello non ha risposto: nessuna traduzione scritta.",
                data={"reason": "model-silent"})

        model = str(getattr(translator, "model", "") or type(translator).__name__)
        stamp = _op_now()
        try:
            made = T.plan_translation(section, where, source["field"], lang,
                                      str(said).strip(), orcid=author or "",
                                      model=model, ts=stamp)
        except T.TraduzioneError as wrong:
            return ToolResult(ok=False, message=str(wrong))

        data = {"translation_id": made.translation_id, "of": made.of,
                "field": made.field, "lang": made.lang,
                "from_lang": made.from_lang, "method": T.METHOD,
                "model": model, "text": str(said).strip(),
                "to_review": True, "already": made.already,
                "minted": list(made.minted)}
        if made.already:
            return ToolResult(
                ok=True,
                message=(f"Questa traduzione in {made.lang} c'è già: non ne "
                         f"scrivo un'altra."),
                data=data)

        from s3dgraphy import api
        process = _process_node(
            "translate_text", author, made.translation_id,
            f"{made.of}.{made.field} tradotto in {made.lang} da {model}")
        ops = list(made.ops) + [api.make_op("add_node", id=process["id"],
                                            node=process, ts=stamp)]
        try:
            outcomes = graph_writer.send(ops, author=author)
            _note_write()
        except Exception as exc:                                 # noqa: BLE001
            return ToolResult(ok=False, message=str(exc))
        data["queued"] = any(o.get("queued") for o in outcomes)
        refused = [o for o in outcomes if not o.get("applied")
                   and o.get("reason") not in ("queued",)]
        if refused:
            data["refused"] = refused
            return ToolResult(ok=False, message=(
                f"La stanza non ha preso la traduzione: "
                f"{refused[0].get('reason')}."), data=data)
        return ToolResult(
            ok=True,
            message=(f"Tradotto in {made.lang}: «{data['text']}». L'ha fatto "
                     f"{model}: resta da verificare, e l'originale è com'era."),
            delta=GraphDelta(process=process, author=author),
            data=data)

    return ToolDescriptor(
        name="translate_text",
        intents=["traduci"],
        input_schema=[
            Slot("lang", "string", True, "la lingua in cui tradurre (it, en, he…)"),
            Slot("us", "string", False, "il numero dell'unità"),
            Slot("field", "string", False,
                 "la casella della scheda, o il campo del grafo "
                 "(description, data.<chiave>)"),
            Slot("node_id", "string", False, "il nodo, se non è un'unità"),
        ],
        description="Traduce un testo col modello del nodo: nasce una "
                    "traduzione AI accanto all'originale, da verificare.",
        service="s3dgraphy", handler=handler)


# ── 1sexies · verify_node — «Verifica», la firma nella stanza ───────────────

def make_verify_node(graph_writer) -> ToolDescriptor:
    """Una persona firma ciò che aspettava lei: s3Dgraphy `api.verify`, nella
    stanza (E.D., 1 ott 2026, decisione 15 del referto dev27).

    `data.validated_by` / `validated_at` sul nodo (contenuto AI, revisione
    chiesta, una traduzione AI), e l'`AuthorNode` se la stanza non l'aveva.
    Il modo d'accesso lo timbra il relay dal token, non questo tool. Un testo
    da riallineare non si chiude con una firma: lo dice, «si riallinea in
    EMStudio». Una CASELLA composta da un modello resta di `validate_field`."""

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from . import verifica as V

        node_id = str(slots.get("node_id") or "").strip()
        if not node_id:
            return ToolResult(ok=False, message="Mi serve il nodo da verificare.")
        stamp = _op_now()
        try:
            made = V.plan_verify(graph_writer.section(), node_id,
                                 orcid=author or "", ts=stamp)
        except V.VerificaError as wrong:
            realign = "riallinea" in str(wrong)
            return ToolResult(ok=False, message=str(wrong),
                              data={"node_id": node_id,
                                    **({"realign": V.REALIGN_ELSEWHERE} if realign else {})})
        try:
            outcomes = graph_writer.send(list(made.ops), author=author)
            _note_write()
        except Exception as exc:                                 # noqa: BLE001
            return ToolResult(ok=False, message=str(exc))
        data = {"node_id": node_id, "validated_by": made.by, "validated_at": made.at,
                "reasons": made.reasons, "minted": made.minted,
                "queued": any(o.get("queued") for o in outcomes)}
        #: «idempotent» is the empty validated_auth on a field that was empty:
        #: nothing to change, not a refusal (a relay writes it from the token)
        refused = [o for o in outcomes if not o.get("applied")
                   and o.get("reason") not in ("queued", "idempotent")]
        if refused:
            data["refused"] = refused
            return ToolResult(ok=False, message=(
                f"La stanza non ha preso la firma: {refused[0].get('reason')}."), data=data)
        return ToolResult(ok=True, message=f"Verificato: {node_id}, firmato da te.",
                          data=data)

    return ToolDescriptor(
        name="verify_node",
        intents=["verifica"],
        input_schema=[Slot("node_id", "string", True, "il nodo che aspetta una persona")],
        description="Firma, nella stanza, un nodo che aspetta una persona (AI, "
                    "revisione chiesta): s3Dgraphy api.verify.",
        service="s3dgraphy", handler=handler)


# ── 1septies · number_unit — «Aggiungi il numero» (15 novembre 2026) ─────────

def make_number_unit(graph_writer) -> ToolDescriptor:
    """Il numero a un'unità che non lo ha: il NOME cambia (`app/numero.py`, la
    scelta di chi scava fra le proposte), e la parola di prima va nella
    descrizione se si è scelto così. Un'operazione firmata della stanza; il
    verbale D7 dice il nome di prima, che resta anche nella cronologia della
    stanza. Mai `data.us` (E.D., 12 novembre 2026)."""

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from s3dgraphy import api

        from . import numero as N
        from .operazioni import OperazioniError

        node_id = str(slots.get("node") or "").strip()
        if not node_id:
            return ToolResult(ok=False, message="Mi serve l'unità (il suo id).")
        stamp = _op_now()
        try:
            made = N.plan_number(graph_writer.section(), node_id,
                                 str(slots.get("number") or ""),
                                 str(slots.get("choice") or ""), ts=stamp,
                                 name=str(slots.get("name") or ""))
        except N.NumberTaken as taken:
            return ToolResult(ok=False, message=str(taken), data={
                "node": node_id, "conflict": [
                    {"id": str(o.get("id")), "name": str(o.get("name") or "")}
                    for o in taken.others]})
        except (N.NumeroError, OperazioniError) as wrong:
            return ToolResult(ok=False, message=str(wrong), data={"node": node_id})
        detail = (f"numero aggiunto: nome «{made.before}» → «{made.name}»"
                  + (" (la parola di prima nella descrizione)"
                     if made.description != made.description_before else ""))
        process = _process_node("number_unit", author,
                                f"{node_id}:{made.name}", detail)
        ops = list(made.ops) + [api.make_op("add_node", id=process["id"],
                                            node=process, ts=stamp)]
        try:
            outcomes = graph_writer.send(ops, author=author)
            _note_write()
        except Exception as exc:                                 # noqa: BLE001
            return ToolResult(ok=False, message=str(exc))
        data = {"node": node_id, "us": made.number, "code": made.code,
                "choice": made.choice, "before": made.before, "name": made.name,
                "description": made.description, "process": process["id"],
                "queued": any(o.get("queued") for o in outcomes)}
        refused = [o for o in outcomes if not o.get("applied")
                   and o.get("reason") not in ("queued", "idempotent")]
        if refused:
            data["refused"] = refused
            return ToolResult(ok=False, data=data, message=(
                f"La stanza non ha preso il nome nuovo: {refused[0].get('reason')}."))
        return ToolResult(ok=True, data=data, message=(
            f"«{made.before}» ora si chiama «{made.name}»."))

    return ToolDescriptor(
        name="number_unit",
        # nessuna frase: si chiede dal pannello della scheda, che sa l'unità
        intents=[],
        input_schema=[Slot("node", "string", True, "l'unità senza numero (il suo id)"),
                      Slot("number", "string", False, "il numero"),
                      Slot("choice", "string", False, "sposta | accoda | solo | libero"),
                      Slot("name", "string", False, "il nome scritto da chi scava (libero)")],
        description="Aggiunge il numero a un'unità che non lo ha: il nome "
                    "cambia secondo la scelta, la parola di prima va nella "
                    "descrizione o resta nel nome.",
        service="s3dgraphy", handler=handler)


# ── 1octies · create_place — «Nuova area» (25 dicembre 2026) ─────────────────

def make_create_place(graph_writer) -> ToolDescriptor:
    """Un luogo nuovo nella stanza: un `LocationNodeGroup` col suo livello,
    `is_in_location` il padre (`app/luoghi.py`). Operazioni firmate della
    stanza, e il verbale D7 dice chi, quale luogo, dove."""

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from s3dgraphy import api

        from .luoghi import LuogoError, plan_place

        stamp = _op_now()
        try:
            made = plan_place(graph_writer.section(), str(slots.get("name") or ""),
                              str(slots.get("level") or ""), str(slots.get("parent") or ""),
                              ts=stamp)
        except LuogoError as wrong:
            return ToolResult(ok=False, message=str(wrong),
                              data={"level": slots.get("level"), "parent": slots.get("parent")})
        node = made.node
        where = f" in «{made.parent.get('name')}»" if made.parent else ""
        detail = f"luogo creato: «{node['name']}» ({node['data']['level']}){where}"
        process = _process_node("create_place", author,
                                f"{node['id']}:{node['name']}", detail)
        ops = list(made.ops) + [api.make_op("add_node", id=process["id"],
                                            node=process, ts=stamp)]
        try:
            outcomes = graph_writer.send(ops, author=author)
            _note_write()
        except Exception as exc:                                 # noqa: BLE001
            return ToolResult(ok=False, message=str(exc))
        data = {"place": {"id": node["id"], "name": node["name"],
                          "level": node["data"]["level"], "kind": node["data"]["kind"],
                          "parent": made.parent.get("id") if made.parent else None},
                "process": process["id"],
                "queued": any(o.get("queued") for o in outcomes)}
        refused = [o for o in outcomes if not o.get("applied")
                   and o.get("reason") not in ("queued", "idempotent")]
        if refused:
            data["refused"] = refused
            return ToolResult(ok=False, data=data, message=(
                f"La stanza non ha preso il luogo: {refused[0].get('reason')}."))
        return ToolResult(ok=True, data=data,
                          message=f"«{node['name']}» è nello scavo{where}.")

    return ToolDescriptor(
        name="create_place",
        # nessuna frase: si chiede dalla sezione «Scavo», che sa livelli e padri
        intents=[],
        input_schema=[Slot("name", "string", True, "il nome del luogo, come è scritto"),
                      Slot("level", "string", True,
                           "il livello (em-place-level: sito, area, saggio…)"),
                      Slot("parent", "string", False,
                           "il luogo in cui sta (il suo id); vuoto solo per il sito")],
        description="Crea un luogo dello scavo (LocationNodeGroup col suo "
                    "livello) dentro il suo luogo padre, is_in_location.",
        service="s3dgraphy", handler=handler)


# ── the five, registered ─────────────────────────────────────────────────────

def build_registry(graph_writer, asset_store, *, translator=None) -> ToolRegistry:
    """The registry. Adding a partner's capability is one more line here plus a
    descriptor — which is the whole claim of the contract, and `build_model`
    (2026-08-29) is the first time somebody else's capability was added by
    exactly those two lines."""
    registry = ToolRegistry()
    registry.register(make_create_su(graph_writer))
    registry.register(make_update_su(graph_writer))
    registry.register(make_relate_su(graph_writer))
    registry.register(make_validate_field(graph_writer))
    registry.register(make_translate_text(graph_writer, translator))
    registry.register(make_verify_node(graph_writer))
    registry.register(make_number_unit(graph_writer))
    registry.register(make_create_place(graph_writer))
    registry.register(make_which_project(graph_writer))
    registry.register(make_attach_photo(graph_writer, asset_store))
    registry.register(make_ingest_photos(graph_writer, asset_store))
    registry.register(make_retract_photo(graph_writer, asset_store))
    registry.register(make_migrate_bags(graph_writer))
    registry.register(make_query_kg(graph_writer))
    registry.register(make_build_model(graph_writer, asset_store))
    registry.register(make_open_in_emstudio(graph_writer, asset_store))
    # LA SERIE PER LA FOTOGRAMMETRIA (23 dicembre 2026): `app/serie.py`
    from .serie import (make_close_series, make_read_survey, make_reconstruct_series,
                        make_series_shot)
    registry.register(make_series_shot(graph_writer, asset_store))
    registry.register(make_close_series(graph_writer, asset_store))
    registry.register(make_reconstruct_series(graph_writer, asset_store))
    # I CAPISALDI DA UN RILIEVO E LA SCANSIONE LIDAR (26 dicembre 2026)
    registry.register(make_read_survey(graph_writer, asset_store))
    from .scansione import make_import_scan
    registry.register(make_import_scan(graph_writer, asset_store))
    # RITIRARE UN MODELLO (23 dicembre 2026): `app/modello.py`
    from .modello import make_retract_model
    registry.register(make_retract_model(graph_writer, asset_store))
    return registry
