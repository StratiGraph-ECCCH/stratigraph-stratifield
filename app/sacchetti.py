"""UNA STANZA COL SACCHETTO DEL MODELLO VECCHIO SI MIGRA, UNA VOLTA SOLA.

E.D., 23 dicembre 2026 (MICRO «il sacchetto nodo in StratiField», punto 2):
fino a s3Dgraphy dev232 il sacchetto era una colonna di conteggi — i
`finds_count` sull'unità con `data.container`, e `from_container` come
proprietà del reperto estratto. Da dev233 è un nodo, `FindsBagNode`. Una stanza
scritta prima ha ancora il modello vecchio.

## CHI MIGRA: s3Dgraphy, NON QUESTO FILE

La migrazione è `s3dgraphy.api.migrate_bags`: crea un sacchetto per contenitore
`collected_from` la sua unità, vi sposta i conteggi (le STESSE PropertyNode,
senza `data.container`), lega ogni reperto `taken_out_of` il suo sacchetto e
toglie la vecchia proprietà; non inventa niente (ciò che non sa collocare lo
lascia, e lo dice in `left`). Qui non si riscrive quella regola: la si fa
girare su una copia del grafo della stanza e si legge che cosa è cambiato.

## CHE COSA VA NELLA STANZA: OPERAZIONI, DELLA PERSONA FIRMATA

La stanza non si sovrascrive: si mandano le operazioni che portano dal prima
al dopo, firmate da chi sta lavorando (`graph_writer.send(..., author=…)`),
come ogni altra scrittura:

* `add_node` per ogni sacchetto nato;
* `add_edge` per gli archi nuovi (`collected_from`, `has_property` dal
  sacchetto, `taken_out_of`);
* `update_field data.container` tolto dai conteggi spostati;
* `remove_edge` per gli archi che la migrazione ha tolto (il `has_property`
  dall'unità al conteggio, gli archi della vecchia proprietà);
* per la proprietà `from_container`: i campi svuotati e poi `remove_node`, i
  due atti di `retract_ops` del server, con le rimozioni un millisecondo dopo
  l'ultimo orologio del nodo (`foto.after_clocks`), o il nodo risorge.

## LA DTC LA REGISTRA, E UNA VOLTA SOLA

In coda alla lista un `crmdig:D7` `migrate_bags` con chi, quando, con quale
s3Dgraphy e che cosa è successo (`data.migrated`: sacchetti nati, conteggi
spostati, reperti legati, ciò che è rimasto e perché). L'id dell'atto viene da
ciò di cui parla (`tools._process_node`): la stessa migrazione chiesta due volte
è lo stesso atto. E una stanza già migrata non ha più niente da migrare
(`needs_bag_migration` è falso): la seconda volta non parte nessuna operazione.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Set

#: Gli archi che la migrazione tocca. Una differenza su un altro arco è una
#: differenza della lettura (un arco che il lettore declassa), non della
#: migrazione, e non si manda.
_EDGES = frozenset({"collected_from", "has_property", "taken_out_of"})

#: I campi che il primo atto svuota sulla vecchia proprietà `from_container`.
_PROPERTY_FIELDS = ("name", "description", "data.property_type", "data.value")


def _graph(section: Dict[str, Any]):
    """Una copia del grafo della stanza, solo ciò che è vivo."""
    from s3dgraphy import api
    from s3dgraphy.crdt import live_edges, live_nodes

    live = {"nodes": copy.deepcopy(live_nodes(section)),
            "edges": copy.deepcopy(live_edges(section))}
    graph, _warnings = api.load_emjson({"graphs": {"stanza": live}})
    return graph


def needs_migration(section: Optional[Dict[str, Any]]) -> bool:
    """La stanza ha ancora il sacchetto del modello vecchio?"""
    from s3dgraphy import api
    if not section or not section.get("nodes"):
        return False
    return bool(api.needs_bag_migration(_graph(section)))


def plan_migration(section: Dict[str, Any], *, ts: str) -> Dict[str, Any]:
    """Le operazioni che portano la stanza al sacchetto nodo. Non scrive.

    Torna `{needed, ops, report, bags, removed}`: `report` è quello di
    `s3dgraphy.api.migrate_bags`, `bags` gli id dei sacchetti nati, `removed`
    i nodi che escono (le vecchie proprietà `from_container`)."""
    from s3dgraphy import api
    from s3dgraphy.crdt import _section_language, live_edges, live_nodes

    from .foto import after_clocks, retract_field_ops
    from .tools import edge_id_for

    graph = _graph(section)
    if not api.needs_bag_migration(graph):
        return {"needed": False, "ops": [], "report": None, "bags": [], "removed": []}
    # le vecchie proprietà `from_container`, prima della migrazione: le sole
    # che possono uscire dalla stanza (vedi `removed` più sotto)
    from s3dgraphy.nodes.property_node import PropertyNode
    from s3dgraphy.sampling import FROM_CONTAINER
    old_properties = {n.node_id for n in graph.nodes if isinstance(n, PropertyNode)
                      and (n.property_type or n.name) == FROM_CONTAINER}
    old_edges = {str(e.edge_id) for e in graph.edges}
    report = api.migrate_bags(graph)
    born = api.graph_to_emjson(graph)
    after = born.get("graph") or next(iter((born.get("graphs") or {}).values()), {})

    before_nodes = {str(n.get("id")): n for n in live_nodes(section)}
    after_nodes = {str(n.get("id")): n for n in after.get("nodes") or []}
    triple = lambda e: (str(e.get("source")), str(e.get("edge_type")),  # noqa: E731
                        str(e.get("target")))
    before_edges = {triple(e): e for e in live_edges(section)}
    after_edges = {triple(e) for e in after.get("edges") or []}

    lang = _section_language(section) or "und"
    ops: List[Dict[str, Any]] = []
    bags: List[str] = []
    # i sacchetti nati: quelli che la migrazione dice di aver creato (la
    # rilettura del grafo aggiunge nodi suoi, come la posizione di servizio,
    # che non sono della migrazione e non si mandano)
    created = {str(x) for x in (report.get("bags_created") or [])}
    for nid, node in after_nodes.items():
        if nid in before_nodes or nid not in created:
            continue
        node = copy.deepcopy(node)
        node["data"] = {**(node.get("data") or {})}
        node["data"].setdefault("lang", lang)
        ops.append(api.make_op("add_node", id=nid, node=node, ts=ts))
        bags.append(nid)
    # i conteggi spostati: senza data.container
    moved: Set[str] = set()
    for nid, node in after_nodes.items():
        was = before_nodes.get(nid)
        if was is None:
            continue
        if "container" in ((was.get("data") or {})) \
                and "container" not in (node.get("data") or {}):
            ops.append(api.make_op("update_field", node_id=nid, field="data.container",
                                   remove=True, ts=ts))
            moved.add(nid)
    # gli archi nuovi
    known = set(before_nodes) | set(bags)
    for src, kind, dst in sorted(after_edges - set(before_edges)):
        if kind not in _EDGES or src not in known or dst not in known:
            continue
        ops.append(api.make_op("add_edge", id=edge_id_for(src, kind, dst), source=src,
                               edge_type=kind, target=dst, ts=ts))
    # ciò che esce: le vecchie proprietà che la migrazione ha tolto dal grafo, e
    # gli archi che ha tolto. NON «ciò che manca dopo la rilettura»: la lettura
    # di s3Dgraphy lascia cadere ciò che non sa leggere (un nodo senza
    # node_type, con la dev252), e quella differenza non è della migrazione né
    # della persona — mandarla cancellerebbe dalla stanza dati che StratiField
    # non conosce (E.D., 29 dic 2026, allineamento alla dev252)
    removed = [nid for nid in before_nodes
               if nid in old_properties and graph.find_node_by_id(nid) is None]
    # gli archi: quelli che la migrazione ha tolto dal grafo (per id), non
    # quelli che la rilettura non ha riportato
    still = {str(e.edge_id) for e in graph.edges}
    taken = old_edges - still
    gone_edges = [e for t, e in before_edges.items()
                  if str(e.get("id")) in taken and t[1] in _EDGES
                  and (t[0] in removed or t[2] in removed or t[2] in moved)]
    stamp = after_clocks(section, {"resources": removed}, ts)
    for edge in gone_edges:
        ops.append(api.make_op("remove_edge", id=str(edge.get("id")), source=edge["source"],
                               edge_type=edge["edge_type"], target=edge["target"], ts=stamp))
    for nid in removed:
        for op in retract_field_ops(nid, _PROPERTY_FIELDS):
            ops.append({**op, "ts": stamp if op["op"] == "remove_node" else ts})
    return {"needed": True, "ops": ops, "report": report, "bags": bags,
            "removed": removed}


def migrate_room(graph_writer: Any, author: Optional[str], *,
                 ts: str, now: str) -> Dict[str, Any]:
    """Migra la stanza, se serve, con le operazioni di `author`, e la DTC lo
    registra. Torna `{migrated, record, report, outcomes}`; `migrated` falso
    = non c'era niente da migrare (e non parte niente)."""
    from s3dgraphy import api

    from .tools import _process_node

    section = graph_writer.section()
    plan = plan_migration(section, ts=ts)
    if not plan["needed"]:
        return {"migrated": False, "record": "", "report": None, "outcomes": []}
    if not author:
        raise PermissionError("Migra la stanza una persona firmata: l'atto porta il suo nome.")
    report = plan["report"] or {}
    about = "bags:" + ",".join(sorted(plan["bags"] + plan["removed"]
                                      + [o.get("node_id", "") for o in plan["ops"]
                                         if o.get("op") == "update_field"]))
    record = _process_node(
        "migrate_bags", author, about,
        f"sacchetti diventati nodi · {len(plan['bags'])} sacchetti, "
        f"{report.get('counts_moved', 0)} conteggi, {report.get('finds_linked', 0)} reperti")
    import importlib.metadata as meta
    try:
        version = meta.version("s3dgraphy")
    except meta.PackageNotFoundError:                       # pragma: no cover
        version = ""
    record["data"]["migrated"] = {
        "by": author, "at": now, "with": f"s3dgraphy.api.migrate_bags {version}".strip(),
        "bags_created": list(plan["bags"]), "counts_moved": report.get("counts_moved", 0),
        "finds_linked": report.get("finds_linked", 0),
        "properties_removed": list(plan["removed"]),
        "left": list(report.get("left") or [])}
    ops = list(plan["ops"]) + [api.make_op("add_node", id=record["id"], node=record, ts=ts)]
    outcomes = graph_writer.send(ops, author=author)
    return {"migrated": True, "record": record["id"], "report": record["data"]["migrated"],
            "outcomes": outcomes}


def touches_bags(scheda: Any) -> bool:
    """Questa scheda scrive sacchetti (un nodo `FindsBagNode` in una casella)?"""
    for entry in ((getattr(scheda, "recipe", None) or {}).get("fields") or {}).values():
        if (entry.get("node") or {}).get("class") == "FindsBagNode":
            return True
    return False


__all__ = ["needs_migration", "plan_migration", "migrate_room", "touches_bags"]
