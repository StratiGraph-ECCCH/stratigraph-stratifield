"""Il motivo accanto a un valore resta (allineamento a s3Dgraphy dev253, E.D.,
29 dic 2026, sera; MICRO-LOS1 di s3Dgraphy).

Una proprietà tiene il valore in `data.value` e lo ripete in `description`.
Quando la descrizione dice anche perché — «1400 — Data messa d'ufficio: da
ricontrollare.» — è il motivo del valore (`s3Dgraphy/docs/data-to-nodes.md`,
«The value and its reason»): se il valore diventa 1450, la descrizione diventa
«1450 — Data messa d'ufficio…».

La scheda di StratiField legge le sue proprietà dalla descrizione e le
riscrive con un `add_node` che la porta. Prima di oggi la casella mostrava il
testo intero come se fosse il valore, e salvare cancellava il motivo. Qui:

* la casella mostra il valore, e il motivo torna a parte (`reasons`);
* riscrivere il valore riattacca il motivo; riscrivere lo stesso non cambia niente;
* una descrizione che dice il valore in un'altra grafia non è un motivo;
* la pagina mostra il motivo sotto la casella, nella lingua della pagina.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests.test_la_porta_di_servizio_si_chiude import (  # noqa: E402
    _chrome, fake_jwt, served)                            # noqa: F401
from tests.test_la_cache_e_sempre_fresca import _until    # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ORCID = "0000-0002-1825-0097"
MOTIVO = "Data messa d'ufficio: da ricontrollare."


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
    esito = invoke(reg.get("update_su"), {"us": "2404", "fields": fields}, ORCID,
                   registry=reg)
    assert esito.ok, esito.message
    return esito


def _dating(writer):
    """La proprietà della DATAZIONE dell'unità (viva)."""
    from s3dgraphy.crdt import live_edges, live_nodes
    section = writer.section()
    nodes = {n["id"]: n for n in live_nodes(section)}
    found = [nodes[e["target"]] for e in live_edges(section)
             if e["source"] == "US2404" and e["edge_type"] == "has_property"
             and e["target"] in nodes
             and (nodes[e["target"]].get("data") or {}).get("property_type") == "dating"]
    assert len(found) == 1, found
    return found[0]


def _read(writer):
    from app.operazioni import values_from_graph
    from app.tools import reference_scheda
    return values_from_graph(reference_scheda(), writer.section(), "US2404")


def _say_reason(unit, text):
    """Un'altra pagina (EMStudio, l'ufficio) scrive il motivo accanto al valore."""
    writer, _ = unit
    node = _dating(writer)
    # la libreria tiene il valore anche in `data.value` (lo specchio): la scheda
    # di StratiField no, e lo scrive solo nella descrizione
    writer.update(node["id"], {"data.value": "1400", "description": text}, author=ORCID)


# ── la regola, da sola ──────────────────────────────────────────────────────

@pytest.mark.parametrize("value, description, expected", [
    ("1400", f"1400 — {MOTIVO}", ("1400", f" — {MOTIVO}")),
    (1400, f"1400 — {MOTIVO}", ("1400", f" — {MOTIVO}")),
    (1400.0, f"1400 — {MOTIVO}", ("1400", f" — {MOTIVO}")),
    ("1400", "1400", ("", "")),                 # lo specchio del valore
    ("145.3", "145,30", ("", "")),              # un'altra grafia, non un motivo
    ("1400", "1500", ("", "")),                 # un numero nudo rimasto indietro
    ("1400", "un testo suo", ("", "")),         # senza lineetta: la libreria lo tiene, non è un motivo
    ("1400", "1400 —", ("", "")),               # la lineetta senza motivo
    (None, f"1400 — {MOTIVO}", ("", "")),       # senza valore
])
def test_IL_MOTIVO_E_LA_FORMA_CHE_LA_LIBRERIA_SEGUE(value, description, expected):
    from app.operazioni import reason_of
    node = {"id": "p", "node_type": "property", "description": description,
            "data": {"property_type": "dating", "value": value}}
    assert reason_of(node) == expected


def test_RIATTACCARE_IL_MOTIVO():
    from app.operazioni import keep_reason
    before = {"node_type": "property", "description": f"1400 — {MOTIVO}",
              "data": {"value": "1400"}}
    assert keep_reason(before, "1450") == f"1450 — {MOTIVO}"
    assert keep_reason(before, f"1450 — {MOTIVO}") == f"1450 — {MOTIVO}"
    assert keep_reason(before, "") == ""
    assert keep_reason({"node_type": "property", "description": "1400",
                        "data": {"value": "1400"}}, "1450") == "1450"
    assert keep_reason({"node_type": "US", "description": f"1400 — {MOTIVO}",
                        "data": {"value": "1400"}}, "1450") == "1450"


def test_LA_STESSA_REGOLA_DELLA_LIBRERIA():
    """Sulla dev253 `PropertyNode` fa la stessa cosa: un valore nuovo sposta solo
    il valore in testa. Su una libreria di prima il motivo si perde alla
    lettura, e questo test non ha niente da confrontare."""
    from s3dgraphy.nodes.property_node import PropertyNode

    from app.operazioni import keep_reason
    prop = PropertyNode("p", "dating", description=f"1400 — {MOTIVO}", value="1400",
                        property_type="dating")
    if not hasattr(prop, "own_text"):
        pytest.skip("s3dgraphy prima di MICRO-LOS1")
    before = {"node_type": "property", "description": prop.description,
              "data": {"value": prop.value}}
    prop.value = "1450"
    assert keep_reason(before, "1450") == prop.description


# ── la scheda: rileggere e riscrivere ───────────────────────────────────────

def test_LA_CASELLA_MOSTRA_IL_VALORE_E_IL_MOTIVO_TORNA_A_PARTE(unit):
    writer, _ = unit
    _update(unit, {"datazione": "1400"})
    _say_reason(unit, f"1400 — {MOTIVO}")
    read = _read(writer)
    assert read["values"]["datazione"] == "1400"
    assert read["reasons"] == {"datazione": [f"1400 — {MOTIVO}"]}


def test_RISCRIVERE_IL_VALORE_TIENE_IL_MOTIVO(unit):
    writer, _ = unit
    _update(unit, {"datazione": "1400"})
    _say_reason(unit, f"1400 — {MOTIVO}")
    _update(unit, {"datazione": "1450"})
    node = _dating(writer)
    assert node["data"]["value"] == "1450"
    assert node["description"] == f"1450 — {MOTIVO}"
    assert _read(writer)["values"]["datazione"] == "1450"
    # lo stesso valore, riscritto: niente cambia
    _update(unit, {"datazione": "1450"})
    assert _dating(writer)["description"] == f"1450 — {MOTIVO}"


def test_IL_VALORE_DELLA_LIBRERIA_SEGUE_LA_SCHEDA(unit):
    """Una proprietà che porta `data.value` (scritta da s3Dgraphy) e che la
    scheda riscrive: il valore cambia nei due posti, anche senza motivo. Prima
    cambiava solo la descrizione, e chi legge `value` vedeva il valore di prima."""
    writer, _ = unit
    _update(unit, {"datazione": "1400"})
    node = _dating(writer)
    writer.update(node["id"], {"data.value": "1400"}, author=ORCID)
    _update(unit, {"datazione": "1450"})
    node = _dating(writer)
    assert (node["description"], node["data"]["value"]) == ("1450", "1450")


def test_SENZA_MOTIVO_LA_SCHEDA_SCRIVE_COME_PRIMA(unit):
    writer, _ = unit
    _update(unit, {"datazione": "1400"})
    _update(unit, {"datazione": "1450"})
    node = _dating(writer)
    assert node["description"] == "1450" and "value" not in node["data"]
    assert "reasons" not in _read(writer)


# ── la pagina ───────────────────────────────────────────────────────────────

def test_LA_PAGINA_TIENE_IL_MOTIVO_DALLA_RILETTURA():
    shell = (WEB / "shell.js").read_text(encoding="utf-8")
    assert "state.reasons = read.reasons || {};" in shell
    scheda = (WEB / "scheda.js").read_text(encoding="utf-8")
    assert "export function reasonLine(field, state)" in scheda
    assert scheda.count("reasonLine(field, state)") == 3       # la definizione, Campi, il widget
    assert "reasonLine(field, state)" in (WEB / "foglio.js").read_text(encoding="utf-8")
    page = (WEB / "index.html").read_text(encoding="utf-8")
    for lang in ("en", "it"):
        block = page.split(f"\n  {lang}: {{", 1)[1].split("\n  },", 1)[0]
        assert '"scheda.reason"' in block and "{text}" in block.split('"scheda.reason"')[1].split("\n")[0], lang


@pytest.mark.parametrize("lingua, detto", [
    ("en", "Written beside the value: "), ("it", "Scritto accanto al valore: ")])
def test_IL_MOTIVO_SI_VEDE_SOTTO_LA_CASELLA(served, lingua, detto):
    """Nel browser vero: la riga che la casella mette sotto il valore, con le
    stringhe della pagina."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block", locale=lingua)
        page = context.new_page()
        page.add_init_script(
            f"localStorage.setItem('stratifield:locale.v1', '{lingua}')")
        page.goto(served + "?token=" + fake_jwt(ORCID))
        _until(page, "() => Boolean(window.SG && window.SG.signed && window.SG.t)")
        assert page.evaluate("() => window.SG.locale") == lingua
        said = page.evaluate("""async () => {
          const m = await import('/scheda.js');
          const none = m.reasonLine({ id: 'datazione' }, { reasons: {} });
          const p = m.reasonLine({ id: 'datazione' },
                                 { reasons: { datazione: ['1400 — %s'] } });
          return { none, cls: p.className, field: p.dataset.reason, text: p.textContent };
        }""" % MOTIVO.replace("'", "\\'"))
        browser.close()
    assert said["none"] is None
    assert said["cls"] == "help reason" and said["field"] == "datazione"
    assert said["text"] == f"{detto}1400 — {MOTIVO}", said
