"""Il nome dell'unità come è scritto — MICRO del 18 dicembre 2026 (osservazione
di E.D., chat Cowork «StratiGraph» del 16 dicembre).

Nell'elenco ogni nome diventava «US xx»: «US_03» → «US 03», «SF01» → «US 01»
(e la stessa unità compariva due volte, come reperto e come US). Le regole:

1. l'identità è l'id; il NOME si mostra come è scritto («US 02», «US_03»,
   «SF01»); il numero si legge dal nome solo per ordinare e per trovare;
2. il tipo viene dal nodo: un SF resta SF, e sta UNA volta, nella sua famiglia;
3. l'ordine numerico regge con gli zeri: 02 < 03 < 10;
4. «US 3» detto trova «US_03» scritto, «2» trova «US 02»: il confronto per
   numero resta (senza gli zeri davanti), solo la resa cambia; i numeri non si
   cambiano e non si inventano;
5. spazi finali puliti in silenzio.
"""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app import operazioni as O                                  # noqa: E402
from app import scheda as S                                      # noqa: E402
from app.tools import number_key, unit_key                       # noqa: E402
from app.writer import units_of                                  # noqa: E402
from sorgenti import HA_NODE, esegui                             # noqa: E402

needs_node = pytest.mark.skipif(not HA_NODE, reason="node non c'è")
TS = "2026-12-18T10:00:00Z"


def unit(nid, name, kind="US"):
    return {"id": nid, "node_type": kind, "name": name, "data": {}}


#: i quattro casi, con id che non dicono niente (l'identità è l'id)
FOUR = [unit("u-02", "US 02"), unit("u-03", "US_03"),
        unit("u-sf", "SF01", "SF"), unit("u-10", "US 10 ")]


def room(*more):
    return {"graphs": {"scavo": {"nodes": [dict(n) for n in FOUR] + list(more),
                                 "edges": []}}}


def section(*more):
    return room(*more)["graphs"]["scavo"]


# ── 1 · il nodo dà il nome intatto, e il numero per ordinare ─────────────────

def test_the_node_gives_the_name_as_written_and_the_number_to_sort():
    got = {u["id"]: (u["name"], u["number"], u["node_type"], u["label"])
           for u in units_of(room())}
    assert got["u-02"] == ("US 02", "02", "US", "")
    assert got["u-03"] == ("US_03", "03", "US", "")
    assert got["u-sf"] == ("SF01", "01", "SF", "")          # un SF resta SF
    assert got["u-10"][1:] == ("10", "US", "")


def test_the_number_compares_without_leading_zeros_and_is_not_changed():
    assert number_key("03") == number_key("3") == "3"
    assert number_key("0") == "0" and number_key("012a") == "12a"
    assert number_key("1001.2") == "1001.2"
    # la chiave confronta, il nome no: «US 02» e «US 2» sono la stessa chiave
    assert unit_key(unit("x", "US 02"))[1] == unit_key(unit("y", "US 2"))[1] == "2"
    assert unit_key(unit("z", "SF01", "SF"))[:2] == ("SF", "1")


# ── 2 · il servizio trova per numero, come prima ─────────────────────────────

def test_said_numbers_find_the_units_written_with_zeros():
    ctx = O._Context(section())
    assert O._find_unit(ctx, "3")["id"] == "u-03"
    assert O._find_unit(ctx, "03")["id"] == "u-03"
    assert O._find_unit(ctx, "2")["id"] == "u-02"
    assert O._find_unit(ctx, "10")["id"] == "u-10"
    assert O._find_unit(ctx, "4") is None


def test_the_same_number_written_twice_is_a_conflict_not_a_choice():
    with pytest.raises(O.UnitConflict):
        O._find_unit(O._Context(section(unit("u-3", "US 3"))), "3")
    keys = {u["id"]: u["conflict"] for u in units_of(room(unit("u-3", "US 3")))}
    assert keys["u-3"] == keys["u-03"] == 2 and keys["u-02"] == 0


def test_a_relation_said_by_number_lands_on_the_written_units():
    scheda = S.find("iccd-us-2021", {})
    if scheda is None or scheda.recipe is None:
        pytest.skip("la scheda ICCD compilata non è qui")
    from app.tools import RELATION_FIELDS
    box = RELATION_FIELDS["copre"]
    plan = O.plan(scheda, {box: ["2"]}, number="3", section=section(), ts=TS,
                  additive=True)
    assert plan.unit_id == "u-03"
    added = [op["node"]["id"] for op in plan.ops if op.get("op") == "add_node"
             and (op.get("node") or {}).get("node_type") == "US"]
    # nessuna «US2» o «US3» nuova: le unità sono quelle scritte
    assert added == []
    edges = [(op.get("source"), op.get("target")) for op in plan.ops
             if op.get("op") == "add_edge"]
    assert edges == [("u-03", "u-02")]
    # e il nome non si tocca
    assert not any(op.get("field") == "name" for op in plan.ops)


# ── 3 · nell'interfaccia ────────────────────────────────────────────────────

@needs_node
def test_the_list_shows_the_name_as_written_in_number_order_one_family_each():
    units = sorted(units_of(room(unit("US3014", "US 3014 — Area 3000 (Leopoli)"))),
                   key=lambda u: u["id"])
    got = esegui(
        "import { unitLabel, unitFor, toFill } from './web/widgets.js';"
        "import { byNumber, familyOrder } from './web/indice.js';"
        f"const u = {json.dumps(units)};"
        "const by = (id) => u.find((x) => x.id === id);"
        "const sorted = u.slice().sort(byNumber);"
        "const id = (x) => x && (x.conflict ? 'conflict' : x.id);"
        "console.log(JSON.stringify({"
        " labels: ['u-02', 'u-03', 'u-sf', 'u-10', 'US3014'].map((k) => unitLabel(by(k), 'US ')),"
        " field: familyOrder(sorted, false).map((x) => x.name.trim()),"
        " desk: familyOrder(sorted, true).map((x) => x.name.trim()),"
        " found: [id(unitFor('US 3', '3', u)), id(unitFor('2', '2', u)),"
        "         id(unitFor('US_03', 'US_03', u)), id(unitFor('SF01', 'SF01', u))],"
        " fill: [toFill('3', u), toFill('02', u), toFill('4', u)] }));")
    # 1 · il nome come è scritto, gli spazi finali tolti; del nome di
    #     `create_su` la testa
    assert got["labels"] == ["US 02", "US_03", "SF01", "US 10", "US 3014"]
    # 2-3 · per numero (02 < 03 < 10), il reperto UNA volta, nella sua famiglia:
    #       in campo in fondo, alla scrivania in Materiali e non qui
    assert got["field"] == ["US 02", "US_03", "US 10", "US 3014 — Area 3000 (Leopoli)", "SF01"]
    assert got["desk"] == ["US 02", "US_03", "US 10", "US 3014 — Area 3000 (Leopoli)"]
    # 4 · «US 3» trova «US_03», «2» trova «US 02»
    assert got["found"] == ["u-03", "u-02", "u-03", "u-sf"]
    assert got["fill"] == [False, False, True]


def test_the_list_no_longer_recomposes_prefix_and_number():
    widgets = (ROOT / "web" / "widgets.js").read_text(encoding="utf-8")
    body = widgets[widgets.index("export function unitLabel"):]
    body = body[:body.index("\n}\n")]
    # il prefisso resta solo per l'unità senza nome
    assert "u.label || written || `${prefix}${u.number}`" in body
    scrivania = (ROOT / "web" / "scrivania.js").read_text(encoding="utf-8")
    assert "filter(isFind)" in scrivania and "!isFind(u)" in scrivania
