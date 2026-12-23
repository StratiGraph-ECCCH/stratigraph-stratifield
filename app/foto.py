"""A CHE COSA SI LEGA UNA FOTO (MICRO la foto si collega e si ritira, 23 dic 2026).

E.D., 22 dicembre 2026: la foto si deve poter collegare **anche ad altro oltre
alle unità stratigrafiche**. Fino a qui il pannello di «altro numero» offriva
solo le unità (`room/units`), e lo strumento (`tools.attach_photo_to_su`)
legava la risorsa a qualunque id gli arrivasse, senza chiedere se quel nodo
potesse riceverla.

## CHI DECIDE: IL DATAMODEL DI s3Dgraphy, NON QUESTO FILE

L'arco è `has_linked_resource` (connections datamodel, CIDOC P67 refers to,
CRMdig L19 stores). Le classi che possono esserne la SORGENTE stanno in
`allowed_connections.source`, e la gerarchia delle classi in
`node_registry.generated.json` (`parent`): un tipo può ricevere una foto se
una delle sue classi antenate è fra le sorgenti, e `node_type_restrictions`
non gliela toglie (`denied_edges`). Letto una volta, dal datamodel che questo
nodo usa: il giorno che s3Dgraphy allarga o stringe l'arco, il pannello segue.

Misurato su dev231 (connections 1.6.x, data model 1.6.83): ricevono una foto
le unità stratigrafiche (tutta la famiglia `StratigraphicNode`: US, USV, USD,
e i reperti SF/RSF/VSF), i documenti (`DocumentNode`), i luoghi
(`LocationNodeGroup`: sito, area, saggio), le unità di paesaggio (UT, UT0,
distretto), e i modelli e le regioni d'annotazione. Allora non la ricevevano
il campione e il sacchetto, che non era un nodo: le due mancanze erano nel
referto come proposta per E.D.

Su dev233 (E.D., 23 dicembre 2026) s3Dgraphy le ha chiuse: il SACCHETTO è un
nodo (`FindsBagNode`) e con il CAMPIONE (`SampleNode`) è fra le sorgenti di
`has_linked_resource`. Il pannello li offre nei loro gruppi, Sacchetti e
Campioni; qui non si è aggiunto nessun arco, li ha aggiunti il datamodel.

## CHE COSA SI OFFRE NEL CAMPO

Il datamodel dice che cosa è *permesso*; il pannello offre ciò che *serve* a
chi scava, raggruppato per tipo: unità, reperti, sacchetti, campioni,
documenti, luoghi, unità di paesaggio. Le parti interne del paradato (proprietà, estrattori,
combinatori), i modelli 3D e le regioni d'annotazione sono permessi e non si
offrono dal telefono: si legano dove si costruiscono (EMStudio). Ogni gruppo
passa comunque dal datamodel: un tipo che l'arco non ammette più sparisce dal
pannello anche se il gruppo resta qui.
"""

from __future__ import annotations

import json
import pathlib
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

#: L'arco con cui una risorsa fotografica si lega al nodo che documenta.
PHOTO_EDGE = "has_linked_resource"

#: I gruppi del pannello, nell'ordine in cui si mostrano.
GROUPS = ("unit", "find", "bag", "sample", "document", "place", "landscape")


def _config_dir() -> pathlib.Path:
    import s3dgraphy
    return pathlib.Path(s3dgraphy.__file__).parent / "JSON_config"


@lru_cache(maxsize=1)
def _model() -> Dict[str, Any]:
    """La gerarchia delle classi, le sorgenti dell'arco, le restrizioni."""
    base = _config_dir()
    registry = json.loads((base / "node_registry.generated.json")
                          .read_text(encoding="utf-8"))["node_types"]
    connections = json.loads((base / "s3Dgraphy_connections_datamodel.json")
                             .read_text(encoding="utf-8"))
    edge = (connections.get("edge_types") or {}).get(PHOTO_EDGE) or {}
    sources = set((edge.get("allowed_connections") or {}).get("source") or [])
    by_type: Dict[str, str] = {}
    for cls, info in registry.items():
        kind = (info or {}).get("node_type")
        if kind:
            by_type.setdefault(str(kind), cls)
        by_type.setdefault(cls, cls)
    return {"registry": registry, "sources": sources, "by_type": by_type,
            "restrictions": connections.get("node_type_restrictions") or {}}


def classes_of(node_type: str) -> List[str]:
    """La classe di un `node_type` e le sue antenate, dalla più vicina."""
    model = _model()
    cls = model["by_type"].get(str(node_type or ""))
    out: List[str] = []
    while cls and cls in model["registry"] and cls not in out:
        out.append(cls)
        cls = (model["registry"][cls] or {}).get("parent")
    return out


def edge_for(node: Optional[Dict[str, Any]]) -> Optional[str]:
    """L'arco con cui una foto si lega a questo nodo, o None se il datamodel
    non lo prevede per il suo tipo."""
    if not node:
        return None
    kind = str(node.get("node_type") or "")
    ancestors = classes_of(kind)
    if not ancestors or not (set(ancestors) & _model()["sources"]):
        return None
    rule = _model()["restrictions"].get(kind) or {}
    if PHOTO_EDGE in (rule.get("denied_edges") or []):
        return None
    #: un `allowed_edges` con `scope` stringe solo quella famiglia di archi
    #: (USNt: solo le relazioni stratigrafiche); senza `scope` stringe tutto
    if rule.get("allowed_edges") and not rule.get("scope") \
            and PHOTO_EDGE not in rule["allowed_edges"]:
        return None
    return PHOTO_EDGE


def _named(node: Dict[str, Any]) -> str:
    """Il nome come è scritto (la testa prima di « — »)."""
    return str(node.get("name") or node.get("id") or "").split(" — ")[0].strip()


def group_of(node: Dict[str, Any]) -> Optional[str]:
    """In quale gruppo del pannello sta un nodo, o None se non si offre."""
    from .conversazione import is_message
    from .unita import is_unit

    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    if is_message(node) or data.get("removed") or edge_for(node) is None:
        return None
    ancestors = classes_of(str(node.get("node_type") or ""))
    if is_unit(node):
        return "find" if any("SpecialFind" in c for c in ancestors[:1]) else "unit"
    if "FindsBagNode" in ancestors:
        return "bag"
    if "SampleNode" in ancestors:
        return "sample"
    if "DocumentNode" in ancestors:
        return "document"
    if "LocationNodeGroup" in ancestors:
        return "place"
    if "LandscapeUnitNode" in ancestors:
        return "landscape"
    return None


def photo_targets(section: Dict[str, Any]) -> List[Dict[str, Any]]:
    """I nodi della stanza a cui si può legare una foto, per gruppo e per nome:
    `[{id, name, group, node_type}]`."""
    out = []
    for node in section.get("nodes") or []:
        group = group_of(node)
        if group is None:
            continue
        out.append({"id": str(node.get("id")), "name": _named(node),
                    "group": group, "node_type": str(node.get("node_type") or "")})
    order = {g: i for i, g in enumerate(GROUPS)}
    out.sort(key=lambda t: (order[t["group"]], _natural(t["name"])))
    return out


def _natural(text: str) -> Tuple[Any, ...]:
    import re
    return tuple(int(p) if p.isdigit() else p.casefold()
                 for p in re.split(r"(\d+)", text))


# ════════════════════════════════════════════════════════════════════════════
# ## RITIRARE UNA FOTO MANDATA PER ERRORE (punto 2)
#
# E.D., 22 dicembre 2026: serve un modo per cancellare una foto mandata per
# errore, anche quando il nodo l'ha già tenuta. Tre atti, in quest'ordine:
#
# (a) **i nodi e gli archi che la foto ha creato escono dalla stanza** con lo
#     schema in due atti del server (`stratigraph-server/app/conversation.py`,
#     `retract_ops`), preceduto dai `remove_edge`: prima gli archi della risorsa
#     (in entrata e in uscita), poi i campi vuoti, poi `remove_node`. Il solo
#     `remove_node` mette il tombstone e lascia il contenuto nello snapshot.
#     Escono: la risorsa, i suoi archi (`has_linked_resource` dal nodo che
#     documentava, `had_output` dallo scatto) e lo scatto (`dtc_acquisition`,
#     con l'istante e lo strumento) se nessun'altra risorsa della stanza ha
#     gli stessi byte. Un arco tolto resta nella sezione col suo tombstone
#     (`attributes.removed`): è la forma CRDT della rimozione, e chi legge il
#     grafo legge `live_edges` (la prova in Chrome del 23 dicembre l'ha visto
#     in una vista che non filtra). Restano l'apparecchio (`dtc_device`: è un fatto della
#     fotocamera, non di questa foto) e il D7 del collegamento, che è la
#     traccia che la foto è stata caricata;
# (b) **la DTC registra il ritiro**: un D7 nuovo, `retract_photo`, con chi,
#     quando, quale digest, quali risorse, e che cosa è successo ai byte;
# (c) **i byte li toglie chi può contarne i riferimenti.** In una stanza è il
#     server (`DELETE /v1/rooms/{id}/asset/{ref}`, stratigraph-server c83e67b,
#     23 dic 2026): una foto è indirizzata dal suo contenuto, la stessa foto
#     mandata in due stanze è un solo oggetto, e questo client ne vede una
#     sola. Il nodo conta le stanze e il corpus residente, e rifiuta con 409 e
#     i nomi quando qualcuno li nomina ancora; quando li toglie li mette nel
#     cestino. Nel contenitore locale del nodo (nessuna stanza) i byte escono
#     dallo store solo se nessun'altra risorsa del contenitore li nomina. Il
#     D7 dice che cosa è successo.
#
# Quello che resta comunque, detto (come in `conversation.py`): il registro
# delle operazioni del server (`oplog.py`) conserva l'operazione originale
# finché non esce dalla finestra. La promessa è «smette di esserci», non «non
# c'è mai stata».
# ════════════════════════════════════════════════════════════════════════════

import contextvars  # noqa: E402
import re  # noqa: E402

#: CHI PUÒ PER RUOLO: lo dice la ROTTA (`POST /v1/photo/retract`), che sa la
#: stanza, e non uno slot — uno slot lo può mandare chiunque scriva a `/v1/chat`.
MAY_ANY: contextvars.ContextVar = contextvars.ContextVar("foto_may_any", default=False)


_ROOMS_SAID = re.compile(r"Rooms: (.*?)(?:\. And the resident corpus|\. A photograph|\.?$)")


def bytes_from_node(answer: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Che cosa il server ha fatto dei byte (`RoomWriter.withdraw_asset`), nella
    forma del D7: `{bytes: removed|kept, rooms?, corpus?, kept_because?,
    purge_after?, sentence}`. `sentence` è la frase dello schermo, affermativa:
    la foto è già uscita dalla stanza, qui si dice soltanto dei byte."""
    if answer is None:
        return {"bytes": "kept", "kept_because": ["il nodo non ha risposto"],
                "sentence": "Il file resta: il nodo non ha risposto, e i byte li "
                            "toglie lui."}
    status = int(answer.get("status") or 0)
    if status == 200:
        if answer.get("withdrawn"):
            out = {"bytes": "removed", "sentence": "Il file è nel cestino del nodo."}
            if answer.get("purge_after"):
                out["purge_after"] = str(answer["purge_after"])
                out["sentence"] = (f"Il file è nel cestino del nodo, e si riprende "
                                   f"fino al {str(answer['purge_after'])[:10]}.")
            return out
        out = {"bytes": "removed", "already": True,
               "sentence": "Il file non era più sul nodo."}
        if answer.get("purge_after"):
            out["purge_after"] = str(answer["purge_after"])
            out["sentence"] = "Il file era già nel cestino del nodo."
        return out
    detail = str(answer.get("detail") or "")
    if status == 409:
        found = _ROOMS_SAID.search(detail)
        rooms = [r.strip() for r in (found.group(1) if found else "").split(",")
                 if r.strip() and r.strip() != "—"]
        corpus = "resident corpus" in detail
        dove = [f"«{r}»" for r in rooms] + (["il corpus residente"] if corpus else [])
        return {"bytes": "kept", "rooms": rooms, "corpus": corpus,
                "kept_because": [f"lo usa anche {d}" for d in dove] or [detail],
                "sentence": ("Il file resta perché lo usano anche "
                             + (", ".join(dove) if dove else "altre stanze") + ".")}
    return {"bytes": "kept", "kept_because": [detail or f"HTTP {status}"],
            "sentence": f"Il file resta: il nodo ha detto «{detail or f'HTTP {status}'}»."}

#: QUANTO SI ASPETTA IL SALVATAGGIO DELLA STANZA (banco del 23 dic 2026, MICRO
#: ritirare un modello). Il server conta chi nomina un digest sullo snapshot
#: SALVATO (`_who_mentions` legge `snapshot_store()`), e la stanza si salva
#: dopo due secondi di quiete (`keeping.SAVE_AFTER_QUIET`): chiesto subito dopo
#: i due atti, risponde 409 nominando QUESTA stanza, che ha già staccato. Misurato:
#: lo stesso DELETE pochi secondi dopo passa. Le attese, in secondi.
SETTLE_WAITS = (1.0, 1.5, 2.5)
_sleep = __import__("time").sleep


def withdraw_settled(withdraw, ref: str, *, room: Optional[str],
                     still_named) -> Optional[Dict[str, Any]]:
    """`withdraw(ref)`, ripetuto finché il 409 nomina soltanto `room` e la
    sezione viva non nomina più i byte (`still_named()` falso): è lo snapshot
    del server che non si è ancora salvato, non un altro che li usa."""
    answer = withdraw(ref)
    for wait in SETTLE_WAITS:
        if not answer or int(answer.get("status") or 0) != 409 or not room:
            return answer
        said = bytes_from_node(answer)
        if said.get("rooms") != [room] or said.get("corpus") or still_named():
            return answer
        _sleep(wait)
        answer = withdraw(ref)
    return answer


#: I campi che una risorsa fotografica porta, e che il primo atto svuota.
_RESOURCE_FIELDS = ("name", "description", "data.url", "data.checksum",
                    "data.media_type", "data.source_fields", "data.residency")
#: I campi dello scatto (l'istante, lo strumento, il software).
_SHOT_FIELDS = ("name", "description", "data.acquisition", "data.software",
                "data.technique")


def _hex(ref: str) -> str:
    ref = str(ref or "").strip().lower()
    return ref.split(":", 1)[1] if ":" in ref else ref


def _gone(node: Dict[str, Any]) -> bool:
    from s3dgraphy.crdt import is_removed
    return is_removed(node)


def edge_gone(edge: Dict[str, Any]) -> bool:
    """Un arco tolto: il CRDT lo tiene, col tombstone in `attributes.removed`."""
    attrs = edge.get("attributes") if isinstance(edge.get("attributes"), dict) else {}
    return isinstance(attrs.get("removed"), dict)


def retract_field_ops(node_id: str, fields: Tuple[str, ...]) -> List[Dict[str, Any]]:
    """I DUE atti di `retract_ops` (server, `conversation.py`) per un nodo:
    prima ogni campo vuoto, poi `remove_node`."""
    from s3dgraphy import api
    ops: List[Dict[str, Any]] = [api.make_op("update_field", node_id=node_id,
                                             field=f, value="") for f in fields]
    ops.append(api.make_op("remove_node", node_id=node_id))
    return ops


def references(section: Dict[str, Any], digest: str, *,
               skip: Tuple[str, ...] = ()) -> List[str]:
    """Gli id dei nodi vivi della sezione che nominano questi byte, fuori da
    `skip`: un'altra risorsa, un documento con lo stesso url o checksum."""
    hexd = _hex(digest)
    if not hexd:
        return []
    out = []
    for node in section.get("nodes") or []:
        nid = str(node.get("id"))
        if nid in skip or _gone(node):
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        said = " ".join(str(data.get(k) or "") for k in ("url", "checksum"))
        if hexd in said.lower():
            out.append(nid)
    return out


def plan_retract(section: Dict[str, Any], *, digest: str = "",
                 node_id: str = "") -> Dict[str, Any]:
    """Che cosa esce dalla stanza per ritirare una foto. Non scrive.

    `node_id` ritira QUELLA risorsa; `digest` (`sha256:<hex>` o il solo hex)
    ogni risorsa viva della stanza con quei byte. Torna `{digest, resources,
    authors, verified, ops, others}`: `others` sono i nodi che dopo il ritiro
    nominano ancora gli stessi byte (allora i byte restano)."""
    from .contract import stable_id

    nodes = {str(n.get("id")): n for n in section.get("nodes") or []}
    hexd = _hex(digest)
    if node_id:
        found = nodes.get(node_id)
        chosen = [found] if found is not None and not _gone(found) \
            and found.get("node_type") == "resource" else []
        if chosen and not hexd:
            hexd = _hex((chosen[0].get("data") or {}).get("checksum") or "")
    else:
        chosen = [n for n in nodes.values() if n.get("node_type") == "resource"
                  and not _gone(n) and hexd
                  and _hex((n.get("data") or {}).get("checksum") or "") == hexd]
    ids = tuple(str(n["id"]) for n in chosen)
    ops: List[Dict[str, Any]] = []
    edges = [e for e in section.get("edges") or []
             if not edge_gone(e) and (str(e.get("target")) in ids or str(e.get("source")) in ids)]
    others = references(section, hexd, skip=ids)
    shot = stable_id("acquisition", f"photo:{hexd}") if hexd else ""
    shot_goes = bool(shot) and shot in nodes and not _gone(nodes[shot]) \
        and not any(nodes.get(o, {}).get("node_type") == "resource" for o in others)
    if shot_goes:
        edges += [e for e in section.get("edges") or []
                  if not edge_gone(e) and str(e.get("source")) == shot and e not in edges]
    from s3dgraphy import api
    for edge in edges:
        ops.append(api.make_op("remove_edge", id=str(edge.get("id")),
                               source=edge.get("source"), edge_type=edge.get("edge_type"),
                               target=edge.get("target")))
    for rid in ids:
        ops += retract_field_ops(rid, _RESOURCE_FIELDS)
    if shot_goes:
        ops += retract_field_ops(shot, _SHOT_FIELDS)
    verified = [{"id": str(n["id"]), "by": str((n.get("data") or {}).get("validated_by"))}
                for n in chosen if (n.get("data") or {}).get("validated_by")]
    linked = {str(e.get("target")): str(e.get("source")) for e in edges
              if e.get("edge_type") == PHOTO_EDGE}
    return {"digest": f"sha256:{hexd}" if hexd else "", "resources": list(ids),
            "on": [linked.get(r, "") for r in ids],
            "authors": [str((n.get("data") or {}).get("created_by") or "") for n in chosen],
            "verified": verified, "ops": ops, "others": others,
            "shot": shot if shot_goes else ""}


def after_clocks(section: Dict[str, Any], plan: Dict[str, Any], stamp: str) -> str:
    """Un istante un millisecondo dopo `stamp` e dopo ogni orologio dei nodi
    che il piano toglie: il tombstone deve venire DOPO ogni campo, o il nodo
    risorge (`s3dgraphy.crdt.is_removed`)."""
    from datetime import datetime, timedelta, timezone

    def parse(ts: str):
        try:
            return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        except ValueError:
            return None

    gone = set(plan.get("resources") or []) | ({plan["shot"]} if plan.get("shot") else set())
    latest = parse(stamp) or datetime.now(timezone.utc)
    for node in section.get("nodes") or []:
        if str(node.get("id")) not in gone:
            continue
        clocks = ((node.get("data") or {}).get("field_clocks") or {})
        for clock in clocks.values():
            when = parse((clock or {}).get("ts") or "") if isinstance(clock, dict) else None
            if when and when > latest:
                latest = when
    after = latest + timedelta(milliseconds=1)
    return after.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") \
        + f"{after.microsecond // 1000:03d}Z"


def timed_ops(section: Dict[str, Any], plan: Dict[str, Any], stamp: str) -> List[Dict[str, Any]]:
    """Le operazioni del piano con i loro orologi: i campi a `stamp`, le
    rimozioni dopo ogni orologio dei nodi tolti (`after_clocks`)."""
    dopo = after_clocks(section, plan, stamp)
    return [{**op, "ts": dopo if str(op.get("op", "")).startswith("remove") else stamp}
            for op in plan["ops"]]
