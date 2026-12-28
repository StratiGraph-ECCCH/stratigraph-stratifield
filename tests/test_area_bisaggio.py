"""«area bisaggio 4» non apre l'unità 4 (E.D., 28 dicembre 2026, sera).

Con voci vere, «nell'Area B, Saggio 4» arriva dal motore come «nell'area
bisaggio 4» (IT-A, frasi A02 e A04 del kit da 60). L'interprete prendeva il 4
del saggio per un numero d'unità: A04 diventava `open_unit 4` invece
dell'elenco dell'Area B, A02 perdeva l'area.

Le regole:
- un numero dopo «saggio», anche fuso («bisaggio», «besaggio», «b saggio»),
  è il saggio; area e saggio fusi si separano;
- un numero che può essere un'unità o no («area B 4») non diventa un'unità,
  e non viene sostituito dall'unità attiva: un numero d'unità non si cambia
  né si inventa.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import frasario  # noqa: E402


def _calls(text, **kw):
    r = frasario.read(text, language="it", **kw)
    return r, [(c["tool"], c["arguments"]) for c in r.calls]


# the texts exactly as heard (report 2026-12-28, voci vere al motore, IT-A)
A02_HEARD = "apri la scheda dell'unità 2041 nell'area bisaggio 4"
A04_HEARD = "Mostrami tutte le unità registrate nell'area bisaggio 4."


def test_a02_come_sentita_apre_la_2041_nell_area_b():
    r, calls = _calls(A02_HEARD)
    assert r.path == "rules"
    assert calls == [("open_unit", {"unit": "2041", "area": "B"})]


def test_a04_come_sentita_e_l_elenco_dell_area_b_non_l_unita_4():
    r, calls = _calls(A04_HEARD)
    assert r.path == "rules"
    assert calls == [("query_units", {"area": "B"})]


def test_a01_come_sentita_crea_la_2041_e_non_la_4():
    _, calls = _calls("Crea una nuova unità statigrafica numero 2041 nell'area bisaggio 4.")
    assert calls == [("create_unit", {"kind": "US", "number": 2041, "area": "B"})]


@pytest.mark.parametrize("heard", [
    "Mostrami tutte le unità registrate nell'area besaggio 4.",
    "Mostrami tutte le unità registrate nell'area b saggio 4.",
    "Mostrami tutte le unità registrate nell'area bi saggio 4.",
    "Mostrami tutte le unità registrate nell'area B, saggio 4.",
])
def test_le_altre_forme_fuse(heard):
    _, calls = _calls(heard)
    assert calls == [("query_units", {"area": "B"})]


def test_apri_l_unita_2041_continua_a_funzionare():
    r, calls = _calls("apri l'unità 2041")
    assert r.path == "rules"
    assert calls == [("open_unit", {"unit": "2041"})]


def test_il_riferimento_scritto_non_cambia():
    _, calls = _calls("Apri la scheda dell'unità 2041 nell'Area B, Saggio 4.")
    assert calls == [("open_unit", {"unit": "2041", "area": "B"})]


def test_un_numero_dubbio_non_diventa_l_unita_ne_quella_attiva():
    # «area B 4»: the trench's word is lost — the 4 may be the trench
    _, calls = _calls("apri la scheda nell'area B 4", active="2000")
    assert all("unit" not in a for _, a in calls)
    assert frasario._first_unit("misura nell'area B 4", "2000") == ""


def test_un_numero_dubbio_non_va_al_modello():
    r = frasario.read("crea una nuova unità nell'area B 4", language="it")
    assert r.calls == []
    assert r.path == "rules"
    assert r.why.startswith("a number that may not be a unit")
