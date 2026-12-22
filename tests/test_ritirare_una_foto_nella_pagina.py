"""«Ritira» nella pagina (MICRO 23 dic 2026, punto 2, il lato del telefono).

Una foto arrivata al nodo porta nella striscia un «ritira»: un bottone di
conferma, e — se il nodo risponde che qualcuno l'ha già verificata — una
seconda conferma con la frase del nodo. Dopo il ritiro la foto sparisce dalla
striscia del telefono, e la sezione Foto e la scheda rileggono la stanza.

Il nodo qui è simulato sulla rete (le rotte `photo` e `photo/retract`): quello
vero è provato in `test_ritirare_una_foto.py`. Qui si prova la pagina.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import sorgenti                                                    # noqa: E402
from tests.test_la_porta_di_servizio_si_chiude import (            # noqa: E402
    _chrome, fake_jwt, served)                                      # noqa: F401
from tests.test_la_cache_e_sempre_fresca import _until             # noqa: E402

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"
DIGEST = "sha256:" + "ab" * 32
#: dove vanno le schermate: una cartella temporanea, o quella che si chiede
#: (`SF_SCHERMATE`, per il referto)
SCHERMATE = os.environ.get("SF_SCHERMATE", "")


def test_RITIRA_CHIEDE_E_POI_CHIEDE_ANCORA_SE_VERIFICATA(served, tmp_path):
    from playwright.sync_api import sync_playwright

    OUT = pathlib.Path(SCHERMATE) if SCHERMATE else tmp_path

    chieste = []

    def foto(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True, "tool": "attach_photo_to_su", "message": "Foto allegata alla US 10.",
            "data": {"sha256": DIGEST, "resource_id": "US10.photo.abababababab"}}))

    def ritira(route):
        corpo = json.loads(route.request.post_data or "{}")
        chieste.append(corpo)
        if not corpo.get("confirm"):
            detto = {"ok": False, "tool": "retract_photo",
                     "message": "Questa foto è già stata verificata da 0000-0001-5109-3700: "
                                "ritirandola esce anche la sua verifica. Conferma, e la ritiro.",
                     "data": {"reason": "verified", "needs_confirm": True}}
        else:
            detto = {"ok": True, "tool": "retract_photo",
                     "message": "Foto ritirata: è uscita dalla stanza e dallo store.",
                     "data": {"bytes": "removed"}}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(detto))

    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block",
                                      viewport={"width": 390, "height": 844}, has_touch=True)
        page = context.new_page()
        page.route("**/v1/photo", foto)
        page.route("**/v1/photo/retract", ritira)
        page.goto(served + "?token=" + fake_jwt("0000-0002-1825-0097"))
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        page.evaluate("""async () => {
          const m = await import("./photos.js");
          const f = new File([new Uint8Array([255, 216, 1, 2, 255, 217])], "image.jpg",
                             { type: "image/jpeg" });
          const v = await m.keep(f);
          await m.link(v.id, "10");
          await m.deliver(window.SG);
        }""")
        _until(page, "() => Boolean(document.querySelector('#photos .shot-retract'))", timeout=8)
        page.locator("#photos").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / "1-arrivata-con-ritira.png"), full_page=False)
        page.click("#photos .shot-retract")
        domanda = page.inner_text("#photos .shot-panel .hint")
        page.screenshot(path=str(OUT / "2-ritiro-la-foto.png"), full_page=False)
        page.click("#photos .shot-retract-yes")
        _until(page, "() => (document.querySelector('#photos .shot-panel .hint') || {})"
                     ".textContent?.includes('verificata')", timeout=5)
        seconda = page.inner_text("#photos .shot-panel .hint")
        bottone = page.inner_text("#photos .shot-retract-yes")
        page.screenshot(path=str(OUT / "3-verificata-chiede-ancora.png"), full_page=False)
        page.click("#photos .shot-retract-yes")
        _until(page, "() => !document.querySelector('#photos .shot-retract')", timeout=5)
        page.screenshot(path=str(OUT / "4-ritirata.png"), full_page=False)
        browser.close()
    assert "Ritiro questa foto?" in domanda
    assert "già stata verificata" in seconda
    assert bottone == "Ritira lo stesso"
    assert chieste == [{"sha256": DIGEST, "node_id": "US10.photo.abababababab"},
                       {"sha256": DIGEST, "node_id": "US10.photo.abababababab",
                        "confirm": True}]


@pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")
def test_LA_DOMANDA_SEGUE_LA_VERIFICA():
    detto = sorgenti.esegui("""
globalThis.indexedDB = {};
const m = await import("./web/photos.js");
const t = (k, v) => v ? `${k} ${JSON.stringify(v)}` : k;
console.log(JSON.stringify({ semplice: m.retractAsk({}, t),
                             verificata: m.retractAsk({ verified: "0000-0001" }, t) }));
""")
    assert detto["semplice"] == "photos.retract.ask"
    assert detto["verificata"] == 'photos.retract.ask.verified {"who":"0000-0001"}'


def test_LA_SEZIONE_FOTO_OFFRE_RITIRA_A_CHI_PUO():
    sorgente = (WEB / "scrivania.js").read_text(encoding="utf-8")
    assert "p.can_retract" in sorgente and "askRetract(" in sorgente
    widgets = (WEB / "widgets.js").read_text(encoding="utf-8")
    assert '"sg:photo-retracted"' in widgets
