"""«container locale» si legge come un bottone (MICRO l'iPhone sul banco, 22 dic 2026).

Sul banco E.D. non ha trovato la scelta della stanza: stava sotto una scritta
piccola con la sottolineatura a puntini. Adesso il nome della stanza è una
pastiglia col bordo e la freccia che apre, e sul telefono un bersaglio da
pollice (44 px di altezza). Misurato nel browser, non sul CSS.

E si vede SUBITO: misurato qui, a freddo il primo battito poteva arrivare prima
che `shell.js` montasse la stanza, e il nome — cioè il bottone — restava vuoto
fino al battito dopo, 20 s.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests.test_la_porta_di_servizio_si_chiude import (  # noqa: E402
    _chrome, fake_jwt, served)                            # noqa: F401
from tests.test_la_cache_e_sempre_fresca import _until    # noqa: E402

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"


@pytest.mark.parametrize("largo, alto, minimo", [(390, 844, 44), (1280, 860, 34)])
def test_LA_STANZA_E_UN_BOTTONE_DA_TOCCARE(served, largo, alto, minimo):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block",
                                      viewport={"width": largo, "height": alto},
                                      has_touch=largo < 600)
        page = context.new_page()
        page.goto(served + "?token=" + fake_jwt("0000-0002-1825-0097"))
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        #: entro pochi secondi, non al battito dopo (20 s)
        _until(page, "() => document.getElementById('room-name').textContent.trim() !== ''",
               timeout=8)
        misura = page.evaluate("""() => {
          const b = document.getElementById('room-name');
          const s = getComputedStyle(b), r = b.getBoundingClientRect();
          return { alto: r.height, bordo: parseFloat(s.borderTopWidth),
                   sotto: s.textDecorationLine, stile: s.textDecorationStyle,
                   freccia: getComputedStyle(b, '::after').content,
                   modo: document.getElementById('surface').dataset.sgMode };
        }""")
        browser.close()
    assert misura["alto"] >= minimo, misura
    assert misura["bordo"] >= 1, misura
    assert misura["sotto"] == "none", misura
    assert misura["freccia"] == '"▾"', misura


def test_LA_SOTTOLINEATURA_A_PUNTINI_NON_C_E_PIU():
    css = (WEB / "scrivania.css").read_text(encoding="utf-8")
    regola = css[css.index(".whoroom button.room {"):]
    regola = regola[:regola.index("}")]
    assert "dotted" not in regola and "border-radius: var(--sg-radius-pill)" in regola
