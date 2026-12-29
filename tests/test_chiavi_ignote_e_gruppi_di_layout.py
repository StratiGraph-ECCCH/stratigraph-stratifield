"""Ciò che StratiField non conosce resta com'è (allineamento a s3Dgraphy
dev252, E.D., 29 dic 2026).

StratiField non riscrive l'em.json: scrive operazioni. Ma tre suoi giri
caricano il grafo della stanza con `api.load_emjson`, lo trasformano, lo
rileggono con `api.graph_to_emjson` e mandano la differenza come operazioni —
la migrazione dei sacchetti (`app/sacchetti.py`), la traduzione
(`app/traduzione.py`), la verifica (`app/verifica.py`). Qui si prova che quel
giro:

* non toglie le chiavi di `node.data` che il datamodel non dichiara (44 di
  quelle, nelle stanze vere, sono dati: autori, date, licenze);
* non tocca `layout.groups` (né il layout della sezione né quello del file);
* non cancella un nodo che la rilettura di s3Dgraphy lascia cadere (con la
  dev252, un nodo senza `node_type`): quella differenza è della lettura, non
  della persona;
* non chiama mai `remove_undeclared`.

E una stanza che `api.validate` dà per contraddittoria (un ciclo nel tempo, dalla
dev252 `ok` falso con i `records`) si apre e si lavora: StratiField non usa la
validazione della libreria come cancello.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assets import InMemoryAssetStore                      # noqa: E402
from app.contract import invoke                                # noqa: E402
from app.tools import build_registry                           # noqa: E402
from app.writer import LocalWriter                             # noqa: E402

ORCID = "0000-0002-1825-0097"

#: chiavi che il datamodel non dichiara, come le scrive pyArchInit o un altro
#: strumento; `author` e `license` sono di quelle che la dev253 convertirà
IGNOTE = {"pyarchinit_quota": "12.40", "author": "M. Rossi",
          "license": "CC-BY-4.0", "ignota": {"annidata": [1, 2]}}

GRUPPI = [{"id": "lg1", "name": "BLOCCHI", "members": ["US12", "SF1"]},
          {"id": "lg2", "name": "DENTRO", "members": [], "parent": "lg1"}]

STANZA = {
    "nodes": [
        {"id": "US12", "node_type": "US", "name": "US 12",
         "description": "Strato di crollo", "data": {"lang": "it", **IGNOTE}},
        {"id": "c1", "node_type": "property", "name": "finds_count", "description": "12",
         "data": {"property_type": "finds_count", "container": "P031",
                  "find_class": "pottery", "cassetta_vecchia": "B7"}},
        {"id": "SF1", "node_type": "SF", "name": "F036",
         "data": {"inventario_museo": "INV-9"}},
        {"id": "fc1", "node_type": "property", "name": "from_container",
         "description": "P031", "data": {"property_type": "from_container"}},
        # un nodo che la lettura di s3Dgraphy (dev252) lascia cadere: niente node_type
        {"id": "X1", "name": "nota di un altro strumento", "data": {"chi": "altro"}},
        # un tipo che la libreria non conosce: degrada a nodo base, resta
        {"id": "X2", "node_type": "tipo_di_un_altro", "name": "x",
         "data": {"k": 1}},
    ],
    "edges": [
        {"id": "e1", "source": "US12", "edge_type": "has_property", "target": "c1"},
        {"id": "e3", "source": "SF1", "edge_type": "is_part_of", "target": "US12"},
        {"id": "e4", "source": "SF1", "edge_type": "has_property", "target": "fc1"},
        {"id": "e5", "source": "X1", "edge_type": "has_property", "target": "c1"},
        {"id": "e6", "source": "US12", "edge_type": "arco_di_un_altro", "target": "X2"},
    ],
}


@pytest.fixture()
def stanza(tmp_path):
    """Un file di stanza scritto da un altro strumento: chiavi ignote, nodi che
    la libreria non legge, gruppi di layout nella sezione e nel file."""
    path = tmp_path / "scavo.em.json"
    doc = {
        "header": {"format": "em.json", "version": "1.0", "title": "Saggio B"},
        "graphs": {"scavo": {"graph_id": "scavo", "name": "Saggio B",
                             **copy.deepcopy(STANZA),
                             "layout": {"groups": copy.deepcopy(GRUPPI),
                                        "positions": {"US12": [10, 20]}}}},
        "active_graph_id": "scavo",
        "layout": {"groups": copy.deepcopy(GRUPPI)},
    }
    path.write_text(json.dumps(doc), encoding="utf-8")
    writer = LocalWriter(str(path), study="Saggio B")
    return writer, build_registry(writer, InMemoryAssetStore()), path


def _doc(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _nodes(section):
    from s3dgraphy.crdt import live_nodes
    return {n["id"]: n for n in live_nodes(section)}


def _ignote_intatte(before, after):
    """Ogni chiave di `data` che c'era prima c'è ancora, con lo stesso valore —
    salvo `data.container` dei conteggi spostati, che è la migrazione."""
    for nid, node in before.items():
        if nid not in after:
            continue
        for key, value in (node.get("data") or {}).items():
            if key == "container":
                continue
            assert (after[nid].get("data") or {}).get(key) == value, (nid, key)


# ── la migrazione dei sacchetti ─────────────────────────────────────────────

def test_IL_PIANO_SCRIVE_SOLO_CIO_CHE_HA_DECISO(stanza):
    from app.sacchetti import plan_migration
    writer, _, _ = stanza
    plan = plan_migration(writer.section(), ts="2026-01-01T10:00:00.000Z")
    assert plan["needed"] is True
    for op in plan["ops"]:
        if op["op"] == "update_field" and op["node_id"] in STANZA_IDS:
            # su un nodo che c'era: solo data.container del conteggio spostato,
            # o i campi della vecchia proprietà che esce
            assert (op["field"] == "data.container" and op["node_id"] == "c1") \
                or op["node_id"] == "fc1", op
        assert op["op"] != "remove_node" or op.get("node_id", op.get("id")) == "fc1", op
        assert "layout" not in json.dumps(op)
    # il nodo che la rilettura lascia cadere NON esce dalla stanza
    assert plan["removed"] == ["fc1"]
    assert not [op for op in plan["ops"] if "X1" in json.dumps(op)]
    assert not [op for op in plan["ops"] if op["op"] == "remove_edge"
                and op["id"] in ("e5", "e6")]


STANZA_IDS = {n["id"] for n in STANZA["nodes"]}


def test_LA_MIGRAZIONE_CONSERVA_CHIAVI_IGNOTE_NODI_E_GRUPPI(stanza):
    writer, registry, path = stanza
    before = _nodes(writer.section())
    esito = invoke(registry.route("migrate_bags"), {}, ORCID, registry=registry)
    assert esito.ok is True, esito.message
    doc = _doc(path)
    section = doc["graphs"]["scavo"]
    after = _nodes(section)
    _ignote_intatte(before, after)
    assert after["US12"]["data"]["author"] == "M. Rossi"
    assert after["c1"]["data"]["cassetta_vecchia"] == "B7"
    assert "container" not in after["c1"]["data"]
    # chi la libreria non legge resta, con i suoi archi
    assert "X1" in after and after["X1"]["data"]["chi"] == "altro"
    assert "X2" in after
    from s3dgraphy.crdt import live_edges
    ids = {e["id"] for e in live_edges(section)}
    assert {"e5", "e6"} <= ids
    # la migrazione ha fatto il suo, e solo il suo
    assert "fc1" not in after
    # i gruppi di layout: identici, nella sezione e nel file
    assert section["layout"]["groups"] == GRUPPI
    assert section["layout"]["positions"] == {"US12": [10, 20]}
    assert doc["layout"]["groups"] == GRUPPI


def test_NESSUNO_CHIAMA_remove_undeclared():
    app = Path(__file__).resolve().parent.parent / "app"
    for py in app.rglob("*.py"):
        assert "remove_undeclared" not in py.read_text(encoding="utf-8"), py


# ── la traduzione e la verifica ─────────────────────────────────────────────

def test_LA_TRADUZIONE_NON_TOCCA_IL_NODO_TRADOTTO(stanza):
    from app.traduzione import plan_translation
    writer, _, _ = stanza
    piano = plan_translation(writer.section(), "US12", "description", "en",
                             "Collapse layer", orcid=ORCID, model="modello-x",
                             ts="2026-01-01T10:00:00.000Z")
    assert piano.ops
    for op in piano.ops:
        assert op["op"] in ("add_node", "add_edge"), op
        if op["op"] == "add_node":
            assert op["id"] not in STANZA_IDS, op
        assert "layout" not in json.dumps(op)


def test_LA_VERIFICA_FIRMA_E_BASTA(stanza):
    """La firma su una traduzione AI che porta una chiave ignota: le operazioni
    sono la firma e la persona, la chiave resta."""
    from app.traduzione import plan_translation
    from app.verifica import plan_verify
    writer, _, path = stanza
    piano = plan_translation(writer.section(), "US12", "description", "en",
                             "Collapse layer", orcid=ORCID, model="modello-x",
                             ts="2026-01-01T10:00:00.000Z")
    writer.send(piano.ops, author=ORCID)
    tid = piano.translation_id
    writer.update(tid, {"data.nota_di_un_altro": "tienila"}, author=ORCID)
    known = set(_nodes(writer.section()))
    firma = plan_verify(writer.section(), tid, orcid=ORCID,
                        ts="2026-01-01T10:01:00.000Z")
    assert firma.ops
    for op in firma.ops:
        if op["op"] == "update_field":
            assert op["node_id"] == tid
            assert op["field"] in ("data.validated_by", "data.validated_at",
                                   "data.validated_auth"), op
        else:
            assert op["op"] == "add_node" and op["id"] not in known, op
    writer.send(firma.ops, author=ORCID)
    after = _nodes(writer.section())
    assert after[tid]["data"]["nota_di_un_altro"] == "tienila"
    _ignote_intatte({k: v for k, v in _nodes(json.loads(json.dumps(
        {"nodes": STANZA["nodes"], "edges": []}))).items()}, after)
    assert _doc(path)["graphs"]["scavo"]["layout"]["groups"] == GRUPPI


# ── una stanza contraddittoria si apre e si lavora ──────────────────────────

CICLO = {
    "nodes": [{"id": "US1", "node_type": "US", "name": "US 1", "data": {}},
              {"id": "US2", "node_type": "US", "name": "US 2", "data": {}}],
    "edges": [{"id": "a", "source": "US1", "edge_type": "is_after", "target": "US2"},
              {"id": "b", "source": "US2", "edge_type": "is_after", "target": "US1"}],
}


def test_UNA_STANZA_CON_UN_CICLO_SI_APRE_E_SI_LAVORA(tmp_path):
    from s3dgraphy import api
    path = tmp_path / "ciclo.em.json"
    path.write_text(json.dumps({
        "header": {"format": "em.json", "version": "1.0", "title": "Ciclo"},
        "graphs": {"scavo": {"graph_id": "scavo", **copy.deepcopy(CICLO)}},
        "active_graph_id": "scavo"}), encoding="utf-8")
    verdetto = api.validate(api.load_emjson(
        {"graphs": {"scavo": copy.deepcopy(CICLO)}})[0])
    if "records" in verdetto:
        # dalla dev252 il ciclo è un errore della libreria …
        assert verdetto["ok"] is False
    # … e StratiField apre la stanza e ci scrive lo stesso
    writer = LocalWriter(str(path), study="Ciclo")
    registry = build_registry(writer, InMemoryAssetStore())
    assert {u["id"] for u in writer.units()} >= {"US1", "US2"}
    esito = invoke(registry.route("update_su"),
                   {"us": "1", "fields": {"colore": [{"label": "bruno"}]}},
                   ORCID, registry=registry)
    assert esito.ok is True, esito.message
    nodes = _nodes(writer.section())
    assert any(n.get("name") == "color" and n.get("description") == "bruno"
               for n in nodes.values())
