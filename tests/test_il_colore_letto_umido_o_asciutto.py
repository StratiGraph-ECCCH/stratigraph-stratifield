"""Il colore letto umido o asciutto (MICRO del 4 dicembre 2026, parte 3).

Decisione di E.D.: la condizione in cui si legge il colore è un campo della
PropertyNode (`data.reading_condition`, node datamodel 1.6.58, s3dgraphy
1.6.0.dev158). Resta UNA qualia `color`. ICCD US 2021 5.0.0: COLORE è una
lista di letture, ciascuna con il valore e la sua condizione (`row_element`,
SPEC §2.4), vocabolario `em-reading-condition` (moist · dry).

Qui: la scrittura (due righe → due PropertyNode `color`, ciascuna con la sua
condizione), la rilettura, il cambio di condizione su una riga che c'era, la
voce che aggiunge una lettura senza togliere l'altra, la casella per la pagina
e il widget che la mostra e la cambia con un tocco.
"""

from __future__ import annotations

import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ORCID = "0000-0002-1825-0097"


@pytest.fixture
def unit(tmp_path):
    from app.assets import InMemoryAssetStore
    from app.tools import build_registry, make_create_su
    from app.writer import LocalWriter

    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Banco")
    assert make_create_su(writer).handler({"us": "2404"}, ORCID).ok
    return writer, build_registry(writer, InMemoryAssetStore())


def _update(unit, fields):
    from app.contract import invoke
    writer, reg = unit
    return invoke(reg.get("update_su"), {"us": "2404", "fields": fields}, ORCID,
                  registry=reg)


def _colours(writer):
    """I colori VIVI dell'unità: un nodo tolto resta come tombstone."""
    from s3dgraphy.crdt import live_edges, live_nodes
    section = writer.section()
    nodes = {n["id"]: n for n in live_nodes(section)}
    found = [nodes[e["target"]] for e in live_edges(section)
             if e["target"] in nodes
             and e["source"] == "US2404" and e["edge_type"] == "has_property"
             and nodes[e["target"]].get("name") == "color"]
    return sorted((n["description"], n["data"].get("reading_condition")) for n in found)


def _back(writer):
    from app.operazioni import values_from_graph
    from app.tools import reference_scheda
    return values_from_graph(reference_scheda(), writer.section(), "US2404")["values"]


# ── 0 · ciò che lo stratifield richiede ─────────────────────────────────────

def test_the_node_runs_the_datamodel_with_the_field_and_serves_iccd_5():
    import s3dgraphy
    from app.tools import reference_scheda
    dm = pathlib.Path(s3dgraphy.__file__).parent / "JSON_config"
    qualia = json.loads((dm / "em_qualia_types.json").read_text(encoding="utf-8"))
    assert "reading_condition" in json.dumps(qualia), "s3dgraphy senza data.reading_condition"
    # Legati alla FONTE, non a un numero scritto il 4 dicembre: la versione
    # servita è l'ultima dello snapshot vendorizzato (`schede/index.json`), e
    # deve essere almeno la 5.0.0, la prima con COLORE come lista di letture;
    # il pin del pyproject è quello che c'è, e deve essere almeno dev158, la
    # prima s3dgraphy con `data.reading_condition`.
    import re

    from packaging.version import Version
    scheda = reference_scheda()
    index = json.loads((ROOT / "schede" / "index.json").read_text(encoding="utf-8"))
    assert scheda.id == "iccd-us-2021"
    assert scheda.version == index["schede"]["iccd-us-2021"]["latest"]
    assert Version(scheda.version) >= Version("5.0.0")
    assert scheda.field("colore")["type"] == "term_list"
    pin = re.search(r'"s3dgraphy>=([^"]+)"',
                    (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pin, "pyproject.toml senza il pin di s3dgraphy"
    assert Version(pin.group(1)) >= Version("1.6.0.dev158")


# ── 1 · la scrittura e la rilettura ─────────────────────────────────────────

def test_two_readings_are_TWO_colour_nodes_each_with_its_condition(unit):
    writer, _ = unit
    done = _update(unit, {"colore": [
        {"label": "Munsell 7.5YR 4/3", "reading_condition": "moist"},
        {"label": "10YR 6/3", "reading_condition": "dry"}]})
    assert done.ok and not done.data.get("refused"), done.message
    assert _colours(writer) == [("10YR 6/3", "dry"), ("Munsell 7.5YR 4/3", "moist")]
    assert _back(writer)["colore"] == [
        {"label": "Munsell 7.5YR 4/3", "reading_condition": "moist"},
        {"label": "10YR 6/3", "reading_condition": "dry"}]


def test_a_reading_without_a_condition_does_not_write_the_key(unit):
    writer, _ = unit
    assert _update(unit, {"colore": [{"label": "bruno"}]}).ok
    assert _colours(writer) == [("bruno", None)]
    assert _back(writer)["colore"] == [{"label": "bruno"}]


def test_a_condition_the_vocabulary_does_not_have_is_refused(unit):
    writer, _ = unit
    done = _update(unit, {"colore": [{"label": "bruno", "reading_condition": "saturo"}]})
    assert "colore" in (done.data.get("refused") or {})
    assert "em-reading-condition" in done.data["refused"]["colore"]
    assert _colours(writer) == []


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as M
    from app.assets import InMemoryAssetStore
    from app.tools import build_registry, make_create_su
    from app.writer import LocalWriter

    monkeypatch.delenv("STRATIGRAPH_SCHEDE_DIR", raising=False)
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Banco")
    assert make_create_su(writer).handler({"us": "2404"}, ORCID).ok
    monkeypatch.setattr(M, "WRITER", writer)
    monkeypatch.setattr(M, "STORE", InMemoryAssetStore())
    monkeypatch.setattr(M, "REGISTRY", build_registry(writer, M.STORE))
    monkeypatch.setattr(M, "_author", lambda request: ORCID)
    return TestClient(M.app), writer


def test_the_form_changes_the_condition_of_a_row_and_can_unsay_it(client):
    """Il tocco sul Foglio o nei «Campi»: la stessa riga, umido → asciutto →
    non detta. Il modulo manda la lista intera, e la chiave che non c'è più si
    TOGLIE dal nodo (un add_node che fonde non la toglierebbe)."""
    c, writer = client
    from app.tools import reference_scheda
    scheda = reference_scheda()

    def form(rows):
        answer = c.post(f"/v1/scheda/{scheda.id}", json={
            "us": "2404", "version": scheda.version,
            "values": {"colore": rows}}).json()
        assert answer["ok"], answer
        return answer

    form([{"label": "10YR 6/3", "reading_condition": "moist"},
          {"label": "7.5YR 4/3", "reading_condition": "dry"}])
    assert _colours(writer) == [("10YR 6/3", "moist"), ("7.5YR 4/3", "dry")]
    form([{"label": "10YR 6/3", "reading_condition": "dry"},
          {"label": "7.5YR 4/3", "reading_condition": "dry"}])
    assert _colours(writer) == [("10YR 6/3", "dry"), ("7.5YR 4/3", "dry")]
    form([{"label": "10YR 6/3"}, {"label": "7.5YR 4/3", "reading_condition": "dry"}])
    assert _colours(writer) == [("10YR 6/3", None), ("7.5YR 4/3", "dry")]
    assert _back(writer)["colore"] == [
        {"label": "10YR 6/3"}, {"label": "7.5YR 4/3", "reading_condition": "dry"}]
    # una riga tolta: il suo nodo se ne va, l'altra lettura resta
    form([{"label": "7.5YR 4/3", "reading_condition": "dry"}])
    assert _colours(writer) == [("7.5YR 4/3", "dry")]


# ── 2 · la voce ─────────────────────────────────────────────────────────────

def test_the_voice_adds_the_dry_reading_and_KEEPS_the_moist_one(unit):
    """Una lettura per condizione: «allo stato asciutto è …» detto dopo
    «allo stato umido è …» aggiunge, non sostituisce."""
    from app.intent import rules_parse
    writer, reg = unit
    from app.contract import invoke
    for said in ("il colore della us 2404 allo stato umido è 7.5YR 4/3",
                 "il colore della us 2404 allo stato asciutto è 10YR 6/3"):
        found = rules_parse(said, reg)
        assert found.tool == "update_su", said
        assert invoke(reg.get(found.tool), found.slots, ORCID, registry=reg).ok
    assert _colours(writer) == [("10YR 6/3", "dry"), ("7.5YR 4/3", "moist")]
    # di nuovo umido, con un altro valore: cambia la lettura umida, sola
    found = rules_parse("il colore della us 2404 allo stato umido è 7.5YR 5/4", reg)
    assert invoke(reg.get(found.tool), found.slots, ORCID, registry=reg).ok
    assert _colours(writer) == [("10YR 6/3", "dry"), ("7.5YR 5/4", "moist")]


@pytest.mark.parametrize("words, key", [
    ("allo stato umido", "moist"), ("allo stato asciutto", "dry"),
    ("da bagnato", "moist"), ("secco", "dry"), ("umido", "moist"),
])
def test_the_condition_is_read_from_the_vocabulary_words(words, key):
    from app.operazioni import row_elements_from_words
    from app.tools import reference_scheda
    assert row_elements_from_words(reference_scheda(), "colore", words, "it") == {
        "reading_condition": key}


def test_words_that_are_no_condition_give_nothing():
    from app.operazioni import row_elements_from_words
    from app.tools import reference_scheda
    scheda = reference_scheda()
    assert row_elements_from_words(scheda, "colore", "della parete nord", "it") == {}
    assert row_elements_from_words(scheda, "definizione", "allo stato umido", "it") == {}


# ── 3 · la pagina ───────────────────────────────────────────────────────────

def test_the_box_carries_the_condition_values_in_the_card_language():
    from app.tools import reference_scheda
    scheda = reference_scheda()
    field = next(f for f in scheda.for_browser("it")["fields"] if f["id"] == "colore")
    assert field["row_elements"] == {"reading_condition": {
        "scheme": "em-reading-condition",
        "values": [{"key": "dry", "label": "asciutto"},
                   {"key": "moist", "label": "umido"}]}}


def test_the_widget_shows_the_condition_beside_the_value_and_a_tap_changes_it():
    js = (WEB / "widgets.js").read_text(encoding="utf-8")
    # il Foglio: la casella mostra «10YR 6/3 (asciutto)»
    assert "export function rowText(item, field)" in js
    assert 'field.type === "term_list" ? rowText(item, field)' in js
    # i «Campi» e il pannello del Foglio: il bottone accanto al valore
    assert "function rowElementButtons(item, field, onChange)" in js
    assert "...rowElementButtons(term, field," in js
    assert 'tr("w.row_unsaid")' in js and 'tr("w.row_condition")' in js
    # togliere una riga non toglie l'altra lettura dello stesso colore
    assert "chosen.filter((_, j) => j !== i)" in js
    page = (WEB / "index.html").read_text(encoding="utf-8")
    # en e it scritte qui; le altre lingue vengono dall'xlsx dei partner
    # (scripts/ui_strings.py) e fino ad allora ricadono sull'inglese
    for lang in ("en", "it"):
        block = page.split(f"\n  {lang}: {{", 1)[1].split("\n  },", 1)[0]
        assert '"w.row_condition"' in block and '"w.row_unsaid"' in block, lang
    css = (WEB / "scheda.css").read_text(encoding="utf-8")
    assert ".w .w-cond" in css
