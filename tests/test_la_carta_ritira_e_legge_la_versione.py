"""LA CARTA RITIRA LA COLLOCAZIONE E MOSTRA LA VERSIONE LETTA (MICRO 27
dicembre 2026, lanciato da E.D. il 25; s3Dgraphy 1.6.0.dev243).

1. in un export di Metashape il programma e la sua versione letti dal file
   sono «dal file», non «detto», anche se passano da app a programma; così
   il metodo che lo strumento nominato dal file porta con sé;
2. un file già collocato, reimportato con una carta che non misura nulla,
   RITIRA la collocazione (s3Dgraphy `build_model_card_delta(graph=…)`, col
   vicinato del modello): «Modelli 3D» lo mostra da collocare e dice chi l'ha
   ritirata e quando; la collocazione ritirata resta nel grafo;
3. l'unità del file si vede nella carta anche senza registrazione.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sorgenti                                                  # noqa: E402
from tests.test_gcp_sul_campo_e_scansioni_lidar import _glb_con  # noqa: E402
from tests.test_l_import_chiede_la_carta_d_identita import (     # noqa: E402
    FATTO_DA, _carta, _importa, _scaniverse)
from tests.test_la_serie_per_la_fotogrammetria import _vivi, node  # noqa: E402,F401

needs_node = pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")
TUTTE = ("scale", "levelling", "orientation", "position")
MISURATA = {"made_by": FATTO_DA, "tool": "phone_lidar",
            "placement": {"scale": "prior:lidar", "levelling": "prior:imu_gravity",
                          "orientation": "prior:compass", "position": "arbitrary"}}


def _modello(writer, model_id):
    from app.writer import choices_of
    return {m["id"]: m for m in choices_of(writer._read())["models"]}[model_id]


# ── 1 · la versione letta dal file ──────────────────────────────────────────

def test_IL_PROGRAMMA_E_LA_VERSIONE_DI_METASHAPE_SONO_DAL_FILE(node):
    writer, registry, _ = node
    raw = _glb_con({"generator": "Agisoft Metashape 2.1.3"}, {"author": "Giulia Rossi"})
    esito = _importa(registry, raw, {"tool": "metashape"})
    assert esito.ok, esito.message
    carta = esito.data["card"]
    assert carta["software"] == {"name": "Agisoft Metashape", "version": "2.1.3"}
    assert carta["sources"]["software"] == "file"
    assert carta["sources"]["method"] == "file"
    assert carta["sources"].get("app") != "declared"
    nodi, _ = _vivi(writer)
    fonti = nodi[esito.data["model_id"]]["data"]["field_sources"]
    assert fonti["software"] == "file" and fonti["method"] == "file"
    assert "app" not in fonti
    letta = _carta(writer, esito.data["model_id"])
    assert letta["sources"]["software"] == "file"


def test_METASHAPE_DETTO_SENZA_CHE_IL_FILE_LO_NOMINI_E_DETTO(node):
    """Se il file non nomina il programma, sceglierlo è dirlo."""
    writer, registry, _ = node
    esito = _importa(registry, _glb_con(), {"tool": "metashape"})
    assert esito.ok, esito.message
    assert esito.data["card"]["software"] == {"name": "Agisoft Metashape"}
    assert esito.data["card"]["sources"]["software"] == "declared"
    assert esito.data["card"]["sources"]["method"] == "declared"


def test_UNO_STRUMENTO_DIVERSO_DA_QUELLO_DEL_FILE_E_DETTO(node):
    """Il file dice Metashape, la persona dice RealityScan: il programma è
    detto (e quello del file resta l'app che il file nomina)."""
    _, registry, _ = node
    raw = _glb_con({"generator": "Agisoft Metashape 2.1.3"})
    esito = _importa(registry, raw, {"tool": "realityscan"})
    assert esito.ok, esito.message
    carta = esito.data["card"]
    assert carta["software"] == {"name": "RealityScan"}
    assert carta["sources"]["software"] == "declared"
    assert carta["sources"]["method"] == "declared"
    assert carta["app"]["version"] == "2.1.3" and carta["sources"]["app"] == "file"


# ── 2 · la correzione che non misura nulla ritira ───────────────────────────

@pytest.mark.parametrize("dopo", ["arbitrary"])
def test_REIMPORTARE_SENZA_NULLA_DI_MISURATO_RITIRA_LA_COLLOCAZIONE(node, dopo):
    """Tutte e quattro ARBITRARIE: l'atto di ritiro ha le sue quattro origini.
    Con «non so» non si ritira più (E.D., 27 dic 2026: nessuna registrazione
    senza origini) — `test_le_origini_sempre.py`."""
    writer, registry, _ = node
    raw = _scaniverse(heading=12.5)
    prima = _importa(registry, raw, MISURATA)
    assert prima.ok, prima.message
    vecchia = prima.data["transform_id"]
    assert vecchia
    time.sleep(1.1)                     # il ritiro dev'essere più tardo (timbri al secondo)
    poi = _importa(registry, raw, {"made_by": FATTO_DA, "tool": "phone_lidar",
                                   "placement": {c: dopo for c in TUTTE}})
    assert poi.ok, poi.message
    assert poi.data["withdrawn_id"] == vecchia
    assert poi.data["transform_id"] and poi.data["transform_id"] != vecchia
    assert "ritirata" in poi.message
    atteso = "arbitrary" if dopo == "arbitrary" else None
    assert set(poi.data["origins"].values()) == {atteso}
    nodi, archi = _vivi(writer)
    mid = poi.data["model_id"]
    # la collocazione ritirata resta, intatta, come provenienza
    assert vecchia in nodi
    assert nodi[vecchia]["data"].get("scale_origin") == "prior"
    regs = {e["target"] for e in archi if e["source"] == mid
            and e["edge_type"] == "has_registration_transform"}
    assert regs == {vecchia, poi.data["transform_id"]}
    m = _modello(writer, mid)
    assert m["placement"] == "to_place"
    assert {c["origin"] for c in m["components"].values()} == {atteso}
    ritiro = m["card"]["withdrawn"]
    assert ritiro["placement"] == vecchia and ritiro["act"] == poi.data["transform_id"]
    assert ritiro["by_name"] == "Giulia Rossi"
    assert ritiro["at"] and "withdraws the placement" in ritiro["why"]
    assert m["card"]["placed"] is False


def test_RIPETERE_LA_CORREZIONE_NON_RITIRA_DUE_VOLTE(node):
    writer, registry, _ = node
    raw = _scaniverse()
    assert _importa(registry, raw, MISURATA).ok
    time.sleep(1.1)
    arbitraria = {"tool": "phone_lidar", "placement": {c: "arbitrary" for c in TUTTE}}
    primo = _importa(registry, raw, arbitraria)
    assert primo.data["withdrawn_id"]
    secondo = _importa(registry, raw, arbitraria)
    assert secondo.ok, secondo.message
    assert secondo.data["withdrawn_id"] is None and secondo.data["transform_id"] is None
    assert any("measures nothing already" in w for w in secondo.data["warnings"])


def test_UN_FILE_NUOVO_SENZA_NULLA_DI_MISURATO_NON_RITIRA_NULLA(node):
    _, registry, _ = node
    esito = _importa(registry, _scaniverse(), {"placement": {c: "arbitrary" for c in TUTTE}})
    assert esito.ok, esito.message
    assert esito.data["withdrawn_id"] is None and esito.data["transform_id"] is None
    assert "nessuna collocazione scritta" in esito.message


@needs_node
def test_LA_RIGA_DELLA_COLLOCAZIONE_RITIRATA():
    detto = sorgenti.esegui("""
const m = await import("./web/modelli.js");
const t = (k, p) => p ? k + JSON.stringify(p) : k;
console.log(JSON.stringify([
  m.withdrawnLine({ withdrawn: { placement: "r1", act: "r2", by: "0000-0002-1825-0097",
                                 by_name: "Giulia Rossi", at: "2026-12-25T10:00:00Z" } }, t),
  m.withdrawnLine({ withdrawn: { placement: "r1", at: "2026-12-25T10:00:00Z" } }, t),
  m.withdrawnLine({ withdrawn: { placement: "r1" } }, t),
  m.withdrawnLine({ withdrawn: null }, t),
  m.withdrawnLine(null, t)]));
""")
    assert detto == ['models.withdrawn.by{"who":"Giulia Rossi","when":"2026-12-25"}',
                     'models.withdrawn.at{"when":"2026-12-25"}', "models.withdrawn", "", ""]


def test_LE_PAROLE_DEL_RITIRO_NELLE_DUE_LINGUE():
    html = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text("utf-8")
    for chiave in ("models.withdrawn", "models.withdrawn.at", "models.withdrawn.by"):
        assert html.count(f'"{chiave}":') == 2, chiave
    js = (Path(__file__).resolve().parent.parent / "web" / "scrivania.js").read_text("utf-8")
    assert "withdrawnLine(m.card" in js and "model-withdrawn" in js


# ── 3 · l'unità del file, senza registrazione ───────────────────────────────

def test_L_UNITA_SI_VEDE_ANCHE_SENZA_REGISTRAZIONE(node):
    writer, registry, _ = node
    esito = _importa(registry, _scaniverse(), {"placement": {c: "unknown" for c in TUTTE}})
    assert esito.ok, esito.message
    assert esito.data["transform_id"] is None
    nodi, _ = _vivi(writer)
    risorsa = nodi[esito.data["model_id"]]["data"]
    assert risorsa["unit"] == "m" and risorsa["field_sources"]["unit"] == "file"
    m = _modello(writer, esito.data["model_id"])
    assert m["card"]["unit"] == "m" and m["card"]["sources"]["unit"] == "file"
    assert m["card"]["withdrawn"] is None


@needs_node
def test_LA_RIGA_IL_FILE_DICEVA_CON_LA_SOLA_UNITA():
    detto = sorgenti.esegui("""
const m = await import("./web/modelli.js");
const t = (k, p) => p ? k + JSON.stringify(p) : k;
console.log(JSON.stringify(m.cardRows({ unit: "m", file_hints: {}, sources: { unit: "file" } }, t)));
""")
    assert detto == [{"key": "raw", "label": "models.card.raw",
                      "text": 'models.card.raw.unit{"unit":"m"}', "src": "file"}]
