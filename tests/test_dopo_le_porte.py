"""Dopo le porte (MICRO del 25 dicembre 2026, decisioni di E.D.).

2 · Quante foto ha usato il motore: la riga della serie diceva «20 shots»,
    l'atto del motore `image_count: 18`. Quando il modello c'è e il motore ne
    ha usate meno di quelle consegnate, la riga lo dice.

3 · Il messaggio del reperto: salvando la scheda reperti n. 1 la frase diceva
    «US 1: … Creata come SF.». Un reperto si dice col suo tipo e numero.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from sorgenti import esegui                                    # noqa: E402
from tests.test_le_tre_porte_spente import client, served      # noqa: E402,F401


# ── 2 · quante foto ha usato il motore ──────────────────────────────────────

def _section(image_count):
    from app.serie import SERIES_TECHNIQUE
    shots = [{"id": f"shot{i}", "node_type": "resource", "name": f"DSC_{i}.JPG",
              "data": {}} for i in range(20)]
    proc_data = {"dtc_kind": "photogrammetry", "tool": {"name": "NodeODM", "version": "3.6.2"}}
    if image_count is not None:
        proc_data["image_count"] = image_count
    nodes = [{"id": "serie1", "node_type": "dtc_acquisition", "name": "SU001",
              # una serie ha sempre le sue US (`subjects`): da questo la riconosce
              # `is_series`, non la cattura di una carta d'identità (27 dic)
              "data": {"technique": SERIES_TECHNIQUE, "subjects": [],
                       "created_at": "2026-12-25T10:00:00Z"}},
             {"id": "proc1", "node_type": "dtc_process", "name": "NodeODM reconstruction",
              "data": proc_data},
             {"id": "model1", "node_type": "resource", "name": "NodeODM model",
              "data": {"resource_type": "3d_model"}}, *shots]
    edges = [{"id": f"e{i}", "source": "serie1", "target": f"shot{i}",
              "edge_type": "dtc_had_output"} for i in range(20)]
    edges += [{"id": "ein", "source": "proc1", "target": "serie1", "edge_type": "dtc_had_input"},
              {"id": "eout", "source": "proc1", "target": "model1", "edge_type": "dtc_had_output"}]
    return {"nodes": nodes, "edges": edges}


def test_LA_RIGA_DELLA_SERIE_PORTA_LE_FOTO_CHE_IL_MOTORE_HA_USATO():
    from app.serie import series_of
    [row] = series_of(_section(18), jobs={})
    assert row["count"] == 20
    assert row["model"]["id"] == "model1"
    assert row["model"]["used"] == 18
    # un atto che non le conta non inventa un numero
    [row] = series_of(_section(None), jobs={})
    assert "used" not in row["model"]


def test_LA_PAGINA_DICE_QUANTE_FOTO_HA_USATO_SOLO_SE_SONO_MENO():
    got = esegui("""
      import { rowState } from "./web/serie.js";
      const t = (k, v) => k + JSON.stringify(v || {});
      const m = (used) => ({ count: 20, model: { id: "m", name: "NodeODM model", used } });
      console.log(JSON.stringify([rowState(m(18), null, t), rowState(m(20), null, t),
                                  rowState(m(undefined), null, t)]));""")
    assert got[0] == ('serie.model{"name":"NodeODM model"} · '
                      'serie.model.used{"used":18,"n":20}')
    assert got[1] == 'serie.model{"name":"NodeODM model"}'
    assert got[2] == 'serie.model{"name":"NodeODM model"}'


def test_LA_FRASE_DEL_MOTORE_E_NELLE_DUE_LINGUE():
    sys.path.insert(0, str(ROOT / "scripts"))
    from ui_strings import page_strings
    strings = page_strings((ROOT / "web" / "index.html").read_text(encoding="utf-8"))
    for lang in ("en", "it"):
        said = strings[lang]["serie.model.used"]
        assert "{used}" in said and "{n}" in said, (lang, said)


# ── 3 · il messaggio del reperto ────────────────────────────────────────────

def test_IL_REPERTO_SALVATO_SI_DICE_COL_SUO_TIPO_E_NUMERO(client):
    c, _ = client
    assert c.post("/v1/scheda/iccd-us-2021", json={"us": "1", "values": {"descrizione": "strato"},
                                                   "create": True, "lang": "it"}).json()["ok"]
    r = c.post("/v1/scheda/em-reperto-campo-2026",
               json={"us": "1", "values": {"numero": "1", "natura": "mobile", "unita": ["1"],
                                           "oggetto": "orlo"},
                     "create": True, "lang": "it"}).json()
    assert r["ok"], r
    assert r["message"].startswith("SF 1: "), r["message"]
    assert "US 1:" not in r["message"] and "Creata come SF" not in r["message"]
    # un'unità resta «US n»
    u = c.post("/v1/scheda/iccd-us-2021", json={"us": "2", "values": {"descrizione": "x"},
                                                "create": True, "lang": "it"}).json()
    assert u["message"].startswith("US 2: ") and "Creata come US" in u["message"]
