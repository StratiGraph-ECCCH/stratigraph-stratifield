"""Una stanza col sacchetto del modello vecchio si migra, una volta sola
(MICRO 23 dic 2026, punto 2).

Fino a dev232 i conteggi stavano sull'unità con `data.container` e il reperto
portava `from_container`. La migrazione è quella di s3Dgraphy
(`api.migrate_bags`); qui si manda come operazioni della persona firmata, e la
DTC la registra con un D7 `migrate_bags`. Una seconda volta non parte niente.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assets import InMemoryAssetStore                      # noqa: E402
from app.contract import GraphDelta, invoke                    # noqa: E402
from app.tools import build_registry                           # noqa: E402
from app.writer import LocalWriter                             # noqa: E402

ORCID = "0000-0002-1825-0097"

VECCHIA = {
    "nodes": [
        {"id": "US12", "node_type": "US", "name": "US 12", "data": {}},
        {"id": "c1", "node_type": "property", "name": "finds_count", "description": "12",
         "data": {"property_type": "finds_count", "container": "P031",
                  "find_class": "pottery"}},
        {"id": "c2", "node_type": "property", "name": "finds_count", "description": "2",
         "data": {"property_type": "finds_count", "container": "P031",
                  "find_class": "pottery", "find_part": "rim"}},
        {"id": "SF1", "node_type": "SF", "name": "F036", "data": {}},
        {"id": "fc1", "node_type": "property", "name": "from_container",
         "description": "P031", "data": {"property_type": "from_container"}},
    ],
    "edges": [
        {"id": "e1", "source": "US12", "edge_type": "has_property", "target": "c1"},
        {"id": "e2", "source": "US12", "edge_type": "has_property", "target": "c2"},
        {"id": "e3", "source": "SF1", "edge_type": "is_part_of", "target": "US12"},
        {"id": "e4", "source": "SF1", "edge_type": "has_property", "target": "fc1"},
    ],
}


@pytest.fixture()
def node(tmp_path):
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    writer.apply(GraphDelta(nodes=[dict(n) for n in VECCHIA["nodes"]],
                            edges=[dict(e) for e in VECCHIA["edges"]], author=ORCID))
    return writer, build_registry(writer, InMemoryAssetStore())


def _live(section):
    from s3dgraphy.crdt import live_edges, live_nodes
    nodes = {n["id"]: n for n in live_nodes(section)}
    edges = {(e["source"], e["edge_type"], e["target"]) for e in live_edges(section)}
    return nodes, edges


def test_LA_STANZA_VECCHIA_SI_RICONOSCE(node):
    from app.sacchetti import needs_migration
    writer, _ = node
    assert needs_migration(writer.section()) is True


def test_LA_MIGRAZIONE_E_QUELLA_DI_s3Dgraphy_E_LA_FIRMA_CHI_LAVORA(node):
    from app.sacchetti import needs_migration
    writer, registry = node
    esito = invoke(registry.route("migrate_bags"), {}, ORCID, registry=registry)
    assert esito.ok is True, esito.message
    nodes, edges = _live(writer.section())
    bags = [n for n in nodes.values() if n["node_type"] == "finds_bag"]
    assert [b["name"] for b in bags] == ["P031"]
    bag = bags[0]["id"]
    assert (bag, "collected_from", "US12") in edges
    # gli stessi conteggi, spostati sul sacchetto, senza data.container
    assert {(bag, "has_property", "c1"), (bag, "has_property", "c2")} <= edges
    assert ("US12", "has_property", "c1") not in edges
    assert "container" not in nodes["c1"]["data"]
    # il reperto esce dal sacchetto, la vecchia proprietà esce dalla stanza
    assert ("SF1", "taken_out_of", bag) in edges
    assert "fc1" not in nodes
    assert needs_migration(writer.section()) is False
    # la DTC la registra: chi, con che cosa, che cosa è successo
    d7 = nodes[esito.data["record"]]
    assert d7["name"] == "migrate_bags"
    assert d7["data"]["created_by"] == ORCID
    migrated = d7["data"]["migrated"]
    assert migrated["by"] == ORCID and migrated["counts_moved"] == 2
    assert migrated["finds_linked"] == 1 and migrated["bags_created"] == [bag]
    assert migrated["with"].startswith("s3dgraphy.api.migrate_bags")


def test_UNA_VOLTA_SOLA(node):
    writer, registry = node
    invoke(registry.route("migrate_bags"), {}, ORCID, registry=registry)
    prima = writer.section()
    esito = invoke(registry.route("migrate_bags"), {}, ORCID, registry=registry)
    assert esito.ok is True
    assert esito.data["migrated"] is False
    assert "già" in esito.message
    assert writer.section() == prima


def test_SENZA_FIRMA_NON_SI_MIGRA(node):
    writer, registry = node
    esito = invoke(registry.route("migrate_bags"), {}, None, registry=registry)
    assert esito.ok is False
    from app.sacchetti import needs_migration
    assert needs_migration(writer.section()) is True


def test_LA_SCHEDA_SACCHETTO_MIGRA_PRIMA_DI_SCRIVERE(node):
    writer, registry = node
    esito = invoke(registry.route("update_su"),
                   {"us": "12", "scheda": "em-sacchetto-campo-2026",
                    "fields": {"contenitore": "P031",
                               "conteggi": [{"qualia": "finds_count", "value": 13,
                                             "find_class": "pottery"}]}},
                   ORCID, registry=registry)
    assert esito.ok is True, esito.message
    nodes, edges = _live(writer.section())
    bags = [n for n in nodes.values() if n["node_type"] == "finds_bag"]
    # lo stesso sacchetto: la scheda trova quello che la migrazione ha creato
    assert [b["name"] for b in bags] == ["P031"]
    bag = bags[0]["id"]
    counts = sorted((nodes[p]["description"], nodes[p]["data"].get("find_part"))
                    for s, t, p in edges if s == bag and t == "has_property")
    # la scheda riscrive i conteggi del sacchetto: sostituiti, non affiancati
    assert counts == [("13", None)]
    assert [n for n in nodes.values() if n.get("name") == "migrate_bags"]
    assert "migrata" in esito.message
