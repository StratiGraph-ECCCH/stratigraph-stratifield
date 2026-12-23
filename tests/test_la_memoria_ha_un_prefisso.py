"""La memoria locale di StratiField ha un prefisso suo (MICRO i residui della
prova in Chrome, 23 dic 2026, punto 5).

`em.localhost` è anche l'indirizzo di EMStudio, e la memoria di un'origine è
una sola: svuotando quella di StratiField si sono svuotate le preferenze di
EMStudio. Adesso le chiavi di StratiField cominciano con `stratifield:`, una
migrazione sposta le vecchie `sg.*` una volta, e pulire StratiField tocca solo
le sue.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sorgenti                                             # noqa: E402
from test_la_cache_e_sempre_fresca import _chrome, _until   # noqa: E402
from test_la_porta_di_servizio_si_chiude import served      # noqa: E402,F401

WEB = Path(__file__).resolve().parent.parent / "web"

SEMINA = """async () => {
  localStorage.setItem("sg.locale.v1", "it");
  localStorage.setItem("sg.theme.v1", "dark");
  localStorage.setItem("stratifield:section.v1", "photos");
  localStorage.setItem("sg.section.v1", "units");          // la nuova vince
  sessionStorage.setItem("sg.silent" + "/", "1");
  localStorage.setItem("emstudio.openLast", "scavo.graphml");
  localStorage.setItem("sg-skin", "em-cool");
  await new Promise((resolve, reject) => {
    const req = indexedDB.open("sg-photos", 1);
    req.onupgradeneeded = () => req.result.createObjectStore("photos", { keyPath: "id" });
    req.onsuccess = () => {
      const tx = req.result.transaction("photos", "readwrite");
      tx.objectStore("photos").put({ id: "f1", name: "image.jpg", at: 1, state: "attesa",
                                     bytes: new Uint8Array([255, 216, 255, 217]).buffer,
                                     type: "image/jpeg" });
      tx.oncomplete = () => { req.result.close(); resolve(); };
      tx.onerror = () => reject(tx.error);
    };
    req.onerror = () => reject(req.error);
  });
}"""


def test_LE_CHIAVI_VECCHIE_SI_SPOSTANO_UNA_VOLTA_e_EMStudio_resta(served):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = _chrome(p)
        page = browser.new_context(service_workers="block").new_page()
        try:
            page.goto(served + "health")
            page.evaluate(SEMINA)
            page.goto(served)
            _until(page, "() => Boolean(window.SGMemoria)")
            foto = page.evaluate("""async () => (await (await import("/photos.js")).list())
                                      .map((v) => v.id)""")
            detto = page.evaluate("""async () => ({
              locale: localStorage.getItem("stratifield:locale.v1"),
              tema: localStorage.getItem("stratifield:theme.v1"),
              sezione: localStorage.getItem("stratifield:section.v1"),
              silenzio: sessionStorage.getItem("stratifield:silent/"),
              vecchie: Object.keys(localStorage).concat(Object.keys(sessionStorage))
                         .filter((k) => k.startsWith("sg.")),
              emstudio: localStorage.getItem("emstudio.openLast"),
              pelle: localStorage.getItem("sg-skin"),
              db: (await indexedDB.databases()).map((d) => d.name).sort(),
            })""")
            #: PULIRE StratiField: solo le sue chiavi e i suoi database
            #: (letto subito: la pagina viva riscrive le sue chiavi da sé)
            dopo = page.evaluate("""() => {
              window.SGMemoria.clearAll();
              return { tutte: Object.keys(localStorage).sort(),
                       sessione: Object.keys(sessionStorage).filter((k) => k.startsWith("stratifield:")) };
            }""")
        finally:
            browser.close()
    assert foto == ["f1"], "la foto non consegnata passa nel database nuovo"
    assert detto["locale"] == "it" and detto["tema"] == "dark"
    assert detto["sezione"] == "photos"
    assert detto["silenzio"] == "1"
    assert detto["vecchie"] == []
    assert detto["emstudio"] == "scavo.graphml" and detto["pelle"] == "em-cool"
    assert "stratifield:photos" in detto["db"] and "sg-photos" not in detto["db"]
    assert "emstudio.openLast" in dopo["tutte"] and "sg-skin" in dopo["tutte"]
    assert not [k for k in dopo["tutte"] if k.startswith("stratifield:")]
    assert dopo["sessione"] == []


def test_NESSUNA_CHIAVE_SENZA_PREFISSO_NEL_CODICE():
    """Ogni chiave che la pagina scrive comincia con `stratifield:`; `sg-skin` è
    del brand (vendorizzato, la stessa su ogni faccia dell'origine)."""
    for path in [*WEB.glob("*.js"), WEB / "index.html"]:
        codice = sorgenti.senza_prosa(path.read_text())
        vecchie = re.findall(r"""["'`]sg\.[A-Za-z]""", codice)
        assert not vecchie, f"{path.name}: {vecchie}"
    for nome, riga in (("photos.js", 'const DB = "stratifield:photos"'),
                       ("voce.js", 'const DB_NAME = "stratifield:voce"')):
        assert riga in (WEB / nome).read_text()
    assert (WEB / "index.html").read_text().index('src="./memoria.js"') \
        < (WEB / "index.html").read_text().index('const LOCALE_KEY')


def test_IL_SERVICE_WORKER_TOGLIE_SOLO_LE_SUE_CACHE():
    worker = (WEB / "sw.js").read_text()
    assert "/^sg-(shell|tiles)-/.test(k)" in worker
