"""La migrazione dei sacchetti non converte le 44 chiavi (allineamento a
s3Dgraphy dev253, E.D., 29 dic 2026, sera).

La dev253 (MICRO-PYA8, `s3Dgraphy/docs/data-to-nodes.md`) toglie da
`node.data` 44 chiavi che dicono qualcosa del mondo — l'autore, la data, la
licenza, lo strumento, la nota — e ne fa nodi, archi o campi dichiarati.
Converte chi APRE un file (`load_emjson_file`, `load_container`,
`load_container_file`) o chi chiama `data_to_nodes.migrate`; `api.load_emjson`
legge un documento già in memoria com'è.

La regola di E.D. (`docs/TOOL-CONTRACT.md`, «Only the operations it decided»):
StratiField non scrive nella stanza una conversione che nessuno ha chiesto. La
stanza la converte il server, quando la apre. Qui si prova, su una stanza in
forma vecchia con un sacchetto da migrare, che:

* il piano della migrazione dei sacchetti manda solo le operazioni dei
  sacchetti: nessun autore, dispositivo, licenza, nota, data come nodo o arco;
  nessun `update_field` sui nodi in forma vecchia;
* dopo la migrazione ogni chiave in forma vecchia è nel `data` com'era;
* nessun file di `app/` chiama `migrate` o apre un file con le strade che
  convertono.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assets import InMemoryAssetStore                      # noqa: E402
from app.contract import invoke                                # noqa: E402
from app.tools import build_registry                           # noqa: E402
from app.writer import LocalWriter                             # noqa: E402

ORCID = "0000-0002-1825-0097"
APP = Path(__file__).resolve().parent.parent / "app"

#: nodo → le chiavi in forma vecchia che `data_to_nodes.migrate` sposterebbe
VECCHIE = {
    "US12": {"author": "M. Rossi"},
    "acq1": {"operator": "G. Verdi", "device": "Nikon D850", "tool": "Metashape",
             "license": "CC-BY-4.0", "date_first": "2024-06-12", "method": "rilievo"},
    "proc1": {"tool": {"name": "NodeODM", "version": "3.5.4"},
              "performed_at": "2024-06-13", "notes": "allineamento rifatto"},
    "doc1": {"date": "1400"},
    "ext1": {"note": "da ricontrollare"},
}

STANZA = {
    "nodes": [
        {"id": "US12", "node_type": "US", "name": "US 12", "description": "Crollo",
         "data": {"lang": "it", **VECCHIE["US12"]}},
        # il sacchetto vecchio: un conteggio col contenitore, una proprietà
        # `from_container` su un reperto
        {"id": "c1", "node_type": "property", "name": "finds_count", "description": "12",
         "data": {"property_type": "finds_count", "container": "P031",
                  "find_class": "pottery"}},
        {"id": "SF1", "node_type": "SF", "name": "F036", "data": {}},
        {"id": "fc1", "node_type": "property", "name": "from_container",
         "description": "P031", "data": {"property_type": "from_container"}},
        # la DTC, il documento e l'estrattore scritti da un'altra pagina, prima
        {"id": "acq1", "node_type": "dtc_acquisition", "name": "Rilievo 2024",
         "data": {"dtc_kind": "photo", **VECCHIE["acq1"]}},
        {"id": "proc1", "node_type": "dtc_process", "name": "Ricostruzione",
         "data": {"dtc_kind": "photogrammetry", **VECCHIE["proc1"]}},
        {"id": "doc1", "node_type": "document", "name": "D.1", "data": dict(VECCHIE["doc1"])},
        {"id": "ext1", "node_type": "extractor", "name": "D.1.1", "data": dict(VECCHIE["ext1"])},
    ],
    "edges": [
        {"id": "e1", "source": "US12", "edge_type": "has_property", "target": "c1"},
        {"id": "e3", "source": "SF1", "edge_type": "is_part_of", "target": "US12"},
        {"id": "e4", "source": "SF1", "edge_type": "has_property", "target": "fc1"},
        {"id": "e7", "source": "proc1", "edge_type": "dtc_had_input", "target": "acq1"},
        {"id": "e8", "source": "ext1", "edge_type": "extracted_from", "target": "doc1"},
    ],
}
OLD_IDS = set(VECCHIE)
#: gli archi che la conversione farebbe, e che la migrazione dei sacchetti no
ARCHI_DELLA_CONVERSIONE = {"has_author", "dtc_happened_on_device", "has_license",
                           "is_about", "crm:P105_right_held_by", "has_property"}


@pytest.fixture()
def stanza(tmp_path):
    path = tmp_path / "vecchia.em.json"
    path.write_text(json.dumps({
        "header": {"format": "em.json", "version": "1.0", "title": "Saggio C"},
        "graphs": {"scavo": {"graph_id": "scavo", "name": "Saggio C",
                             **copy.deepcopy(STANZA)}},
        "active_graph_id": "scavo"}), encoding="utf-8")
    writer = LocalWriter(str(path), study="Saggio C")
    return writer, build_registry(writer, InMemoryAssetStore()), path


def _nodes(section):
    from s3dgraphy.crdt import live_nodes
    return {n["id"]: n for n in live_nodes(section)}


def test_LA_STANZA_E_DAVVERO_IN_FORMA_VECCHIA():
    """La premessa, sulla libreria che gira: le chiavi della stanza sono di
    quelle che `migrate` sposta (su una libreria prima della dev253 la
    conversione non esiste, e il resto dei test vale lo stesso)."""
    d2n = pytest.importorskip("s3dgraphy.data_to_nodes")
    if not hasattr(d2n, "movable"):
        pytest.skip("s3dgraphy senza la conversione delle 44 chiavi")
    types = {n["id"]: n["node_type"] for n in STANZA["nodes"]}
    for nid, keys in VECCHIE.items():
        for key in keys:
            assert d2n.movable(types[nid], key), (types[nid], key)


def test_IL_PIANO_DEI_SACCHETTI_NON_CONVERTE(stanza):
    from app.sacchetti import plan_migration
    writer, _, _ = stanza
    plan = plan_migration(writer.section(), ts="2026-01-01T10:00:00.000Z")
    assert plan["needed"] is True
    assert plan["removed"] == ["fc1"]
    made = {op["id"] for op in plan["ops"] if op["op"] == "add_node"}
    assert made, "la migrazione ha fatto il sacchetto"
    for op in plan["ops"]:
        said = json.dumps(op, ensure_ascii=False)
        # nessuna operazione su un nodo in forma vecchia, né che lo nomini
        for nid in OLD_IDS - {"US12"}:
            assert nid not in said, (nid, op)
        if op["op"] == "update_field":
            assert (op["node_id"], op["field"]) == ("c1", "data.container") \
                or op["node_id"] == "fc1", op
        if op["op"] == "add_node":
            kind = (op.get("node") or {}).get("node_type")
            assert kind not in ("author", "device", "dtc_device", "comment", "license"), op
        if op["op"] == "add_edge":
            edge = op.get("edge") or op
            assert edge.get("edge_type") not in ARCHI_DELLA_CONVERSIONE - {"has_property"} \
                or edge.get("source") not in OLD_IDS, op
        # i valori delle chiavi vecchie non compaiono in nessuna operazione
        for keys in VECCHIE.values():
            for value in keys.values():
                if isinstance(value, str):
                    assert value not in said, (value, op)


def test_ANCHE_SE_LA_LETTURA_CONVERTISSE_IL_PIANO_E_LO_STESSO(stanza, monkeypatch):
    """Se un giorno `api.load_emjson` convertisse (come fa l'apertura di un
    file), il piano non cambierebbe: manda ciò che `migrate_bags` dichiara, non
    la differenza fra prima e dopo la lettura."""
    d2n = pytest.importorskip("s3dgraphy.data_to_nodes")
    if not hasattr(d2n, "migrate"):
        pytest.skip("s3dgraphy senza la conversione delle 44 chiavi")
    from s3dgraphy import api

    from app.sacchetti import plan_migration
    writer, _, _ = stanza
    TS = "2026-01-01T10:00:00.000Z"
    as_is = plan_migration(writer.section(), ts=TS)
    reads = api.load_emjson
    converted = []

    def converting(doc, *args, **kwargs):
        graph, warnings = reads(doc, *args, **kwargs)
        converted.append(d2n.migrate(graph)["moved"])
        return graph, warnings

    monkeypatch.setattr(api, "load_emjson", converting)
    after = plan_migration(writer.section(), ts=TS)
    assert converted and any(converted), "la lettura truccata ha convertito"
    assert after["ops"] == as_is["ops"]
    assert after["removed"] == as_is["removed"]


def test_DOPO_LA_MIGRAZIONE_LA_FORMA_VECCHIA_E_COM_ERA(stanza):
    writer, registry, path = stanza
    esito = invoke(registry.route("migrate_bags"), {}, ORCID, registry=registry)
    assert esito.ok is True, esito.message
    section = json.loads(path.read_text(encoding="utf-8"))["graphs"]["scavo"]
    after = _nodes(section)
    for nid, keys in VECCHIE.items():
        for key, value in keys.items():
            assert after[nid]["data"].get(key) == value, (nid, key)
        # e nessun campo della forma nuova è comparso su quei nodi
        for new in ("software", "technique", "act_start", "date"):
            if new not in keys:
                assert new not in after[nid]["data"], (nid, new)
    from s3dgraphy.crdt import live_edges
    for edge in live_edges(section):
        ends = {edge.get("source"), edge.get("target")}
        if ends & (OLD_IDS - {"US12"}):
            assert edge["id"] in {"e7", "e8"}, edge
        if "US12" in ends:
            # il sacchetto nuovo si lega all'US (`collected_from`); l'autore no
            assert edge["edge_type"] not in ARCHI_DELLA_CONVERSIONE - {"has_property"}, edge
    assert "fc1" not in after
    assert "container" not in after["c1"]["data"]


#: le strade della libreria che convertono, e la conversione stessa
CONVERTONO = re.compile(r"\b(load_emjson_file|load_container_file|load_container|"
                        r"data_to_nodes|migrate)\s*\(|from\s+s3dgraphy\.data_to_nodes|"
                        r"import\s+data_to_nodes")


#: gli atti di autore di `data_to_nodes`, e solo quelli (SF253b, fase B)
ALLA_FIRMA = re.compile(r"from\s+s3dgraphy\.data_to_nodes\s+import\s+\(?\s*"
                        r"(CONTENT_FIELDS|add_reviser|authors_of|ensure_ai_author|sign_new)\b")


def test_NESSUNO_IN_APP_CONVERTE():
    """`api.load_emjson` sì (legge com'è); le strade che convertono no. La
    migrazione dei sacchetti di s3Dgraphy si chiama `migrate_bags`, e non è
    questa: il controllo è sul nome intero."""
    found = []
    for py in APP.rglob("*.py"):
        for n, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            # `app/firma.py` chiama gli atti che FIRMANO (`sign_new`,
            # `add_reviser`…), non quelli che convertono: si nominano uno per uno
            if py.name in ("firma.py", "autori.py") and ALLA_FIRMA.search(code):
                continue
            if CONVERTONO.search(code):
                found.append(f"{py.name}:{n}: {line.strip()}")
    assert not found, found
