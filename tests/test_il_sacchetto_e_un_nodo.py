"""La scheda sacchetto scrive sul NODO sacchetto (MICRO 23 dic 2026, punto 2).

E.D., 23 dicembre 2026: il sacchetto è un nodo di s3Dgraphy (FindsBagNode,
dev233). La scheda `em-sacchetto-campo-2026` 1.2.0 si apre dall'unità: la
casella CONTENITORE nomina il sacchetto, trovato fra i sacchetti di QUELL'unità
o creato `collected_from` l'unità; conteggi e osservazioni sono suoi. Un'unità
ha più sacchetti, uno per record. La scheda reperto 1.1.0 dice da quale
sacchetto è uscito il pezzo con l'arco `taken_out_of`.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import operazioni as O                                # noqa: E402
from app import scheda as S                                    # noqa: E402

TS = "2026-12-23T10:00:00.000Z"
BAG = "em-sacchetto-campo-2026"
FIND = "em-reperto-campo-2026"


def _apply(section, ops):
    from s3dgraphy import api
    for op in ops:
        api.apply_op(section, op)
    return section


def _room():
    return {"nodes": [{"id": "US12", "node_type": "US", "name": "US 12", "data": {}},
                      {"id": "US14", "node_type": "US", "name": "US 14", "data": {}}],
            "edges": []}


def _bag(section, us, name, rows, **more):
    sc = S.find(BAG)
    values = {"us": us, "contenitore": name, "conteggi": rows, **more}
    made = O.plan(sc, values, number=us, section=section, ts=TS)
    return made, _apply(section, made.ops)


def _live(section):
    from app.foto import edge_gone, _gone
    nodes = {n["id"]: n for n in section["nodes"] if not _gone(n)}
    edges = {(e["source"], e["edge_type"], e["target"]) for e in section["edges"]
             if not edge_gone(e)}
    return nodes, edges


def _bags(section, unit):
    nodes, edges = _live(section)
    return {nodes[s]["name"]: s for s, t, u in edges
            if t == "collected_from" and u == unit and s in nodes}


def _counts(section, bag_id):
    nodes, edges = _live(section)
    return sorted((nodes[p]["description"], nodes[p]["data"].get("find_class"),
                   nodes[p]["data"].get("find_part"))
                  for s, t, p in edges if s == bag_id and t == "has_property"
                  and p in nodes and nodes[p]["data"].get("property_type") == "finds_count")


ROWS = [{"qualia": "finds_count", "value": 12, "find_class": "pottery"},
        {"qualia": "finds_count", "value": 2, "find_class": "pottery", "find_part": "rim"}]


def test_LE_SCHEDE_SERVITE_SONO_QUELLE_DEL_SACCHETTO_NODO():
    # la 1.2 del sacchetto e la 1.1 del reperto, o una loro PATCH: il 29 dic
    # 2026 la 1.2.2 e la 1.1.1, ricompilate sul datamodel della dev253 con le
    # stesse caselle e gli stessi valori
    def minor(version):
        return tuple(int(x) for x in version.split(".")[:2])
    assert minor(S.find(BAG).version) == (1, 2) and S.find(BAG).version >= "1.2.1"
    assert minor(S.find(FIND).version) == (1, 1)


def test_IL_SACCHETTO_NASCE_DALL_UNITA_E_PORTA_I_SUOI_CONTEGGI():
    made, room = _bag(_room(), "12", "P031", ROWS, osservazioni="un orlo annerito")
    assert not made.refused, made.refused
    bags = _bags(room, "US12")
    assert list(bags) == ["P031"]
    nodes, edges = _live(room)
    bag = nodes[bags["P031"]]
    assert bag["node_type"] == "finds_bag"
    assert _counts(room, bag["id"]) == [("12", "pottery", None), ("2", "pottery", "rim")]
    # nessun conteggio sull'unità, nessun data.container
    assert not [p for s, t, p in edges if s == "US12" and t == "has_property"
                and nodes[p]["data"].get("property_type") == "finds_count"]
    assert all("container" not in n["data"] for n in nodes.values())
    # le osservazioni sono del sacchetto
    obs = [nodes[p] for s, t, p in edges if s == bag["id"] and t == "has_property"
           and nodes[p]["data"].get("property_type") == "observations"]
    assert [o["description"] for o in obs] == ["un orlo annerito"]
    # la scheda si segna sul sacchetto: l'unità resta di chi l'ha scritta
    assert bag["data"]["scheda"]["template"] == BAG
    assert (nodes["US12"]["data"].get("scheda") or {}).get("template") != BAG


def test_UN_ALTRO_SACCHETTO_DELLA_STESSA_UNITA_NON_TOCCA_IL_PRIMO():
    _, room = _bag(_room(), "12", "P031", ROWS)
    _, room = _bag(room, "12", "P032", [{"qualia": "finds_count", "value": 3,
                                         "find_class": "animal_bone"}])
    bags = _bags(room, "US12")
    assert sorted(bags) == ["P031", "P032"]
    assert _counts(room, bags["P031"]) == [("12", "pottery", None), ("2", "pottery", "rim")]
    assert _counts(room, bags["P032"]) == [("3", "animal_bone", None)]


def test_LO_STESSO_NUMERO_IN_DUE_UNITA_SONO_DUE_SACCHETTI():
    _, room = _bag(_room(), "12", "1", ROWS)
    _, room = _bag(room, "14", "1", [{"qualia": "finds_count", "value": 5,
                                      "find_class": "animal_bone"}])
    assert _bags(room, "US12")["1"] != _bags(room, "US14")["1"]
    assert _counts(room, _bags(room, "US14")["1"]) == [("5", "animal_bone", None)]


def test_RISCRIVERE_UN_SACCHETTO_LO_AGGIORNA():
    _, room = _bag(_room(), "12", "P031", ROWS)
    first = _bags(room, "US12")["P031"]
    _, room = _bag(room, "12", "P031", ROWS[:1])
    assert _bags(room, "US12") == {"P031": first}
    assert _counts(room, first) == [("12", "pottery", None)]


def test_IL_SACCHETTO_SI_RILEGGE_DAL_GRAFO():
    _, room = _bag(_room(), "12", "P031", ROWS)
    _, room = _bag(room, "12", "P032", [{"qualia": "finds_count", "value": 3,
                                         "find_class": "animal_bone"}])
    sc = S.find(BAG)
    read = O.values_from_graph(sc, room, "US12", record="P032")
    assert read["values"]["contenitore"] == "P032"
    assert read["values"]["conteggi"] == [
        {"qualia": "finds_count", "value": "3", "find_class": "animal_bone"}]
    assert read["records"] == {"contenitore": ["P031", "P032"]}
    first = O.values_from_graph(sc, room, "US12")
    assert first["values"]["contenitore"] == "P031"
    rows = first["values"]["conteggi"]
    assert {"qualia": "finds_count", "value": "2", "find_class": "pottery",
            "find_part": "rim"} in rows


# ── il reperto esce dal sacchetto ────────────────────────────────────────────

def _find(section, values):
    sc = S.find(FIND)
    made = O.plan(sc, {"natura": "mobile", **values}, number=values["numero"],
                  section=section, ts=TS, create=True)
    return made, _apply(section, made.ops)


def test_IL_REPERTO_VA_TAKEN_OUT_OF_IL_SUO_SACCHETTO():
    _, room = _bag(_room(), "12", "P031", ROWS)
    bag = _bags(room, "US12")["P031"]
    made, room = _find(room, {"numero": "F036", "unita": ["12"], "dal_sacchetto": "P031"})
    assert not made.refused, made.refused
    _, edges = _live(room)
    assert (made.unit_id, "taken_out_of", bag) in edges
    assert "from_container" not in str(room)
    read = O.values_from_graph(S.find(FIND), room, made.unit_id)
    assert read["values"]["dal_sacchetto"] == "P031"


def test_UN_SACCHETTO_CHE_NON_C_E_SI_CREA_DALLA_SUA_UNITA():
    made, room = _find(_room(), {"numero": "F037", "unita": ["14"], "dal_sacchetto": "P040"})
    assert not made.refused, made.refused
    bags = _bags(room, "US14")
    assert list(bags) == ["P040"]
    _, edges = _live(room)
    assert (made.unit_id, "taken_out_of", bags["P040"]) in edges


def test_UN_REPERTO_VIENE_DA_UN_SOLO_SACCHETTO():
    _, room = _bag(_room(), "12", "P031", ROWS)
    _, room = _bag(room, "12", "P032", ROWS[:1])
    made, room = _find(room, {"numero": "F036", "unita": ["12"], "dal_sacchetto": "P031"})
    made, room = _find(room, {"numero": "F036", "unita": ["12"], "dal_sacchetto": "P032"})
    bags = _bags(room, "US12")
    _, edges = _live(room)
    assert (made.unit_id, "taken_out_of", bags["P032"]) in edges
    assert (made.unit_id, "taken_out_of", bags["P031"]) not in edges


def test_SENZA_UNITA_IL_SACCHETTO_NON_SI_INDOVINA():
    made, _ = _find(_room(), {"numero": "F038", "unita": [], "dal_sacchetto": "P031"})
    assert "dal_sacchetto" in made.refused
