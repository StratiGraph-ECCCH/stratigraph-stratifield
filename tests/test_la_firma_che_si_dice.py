"""La firma che si dice (decisione di E.D., 22 dicembre 2026).

Sul banco con l'iPhone: con una sessione Keycloak già valida, «Firma per
iniziare» firmava con un tocco e nessuna password. La decisione:

* **parte da sé** — all'apertura la pagina chiede al realm `prompt=none`: se la
  sessione c'è torna un codice, se non c'è torna `login_required` e si resta
  alla porta senza frasi d'errore; una volta per scheda del browser;
* **e lo dice** — «Firmi come <nome> · non sei tu? cambia firma», una riga
  sempre in vista; «cambia firma» passa da «Esci» del foglio delle iniziali
  (con il suo avviso sulle consegne in sospeso), che chiude anche la sessione
  del realm e riporta alla porta;
* **scade se il telefono resta sul tavolo** — dopo `idle_minutes` senza uso
  (`EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES`, 30 se non è scritta, 0 = mai) la
  pagina chiude la firma anche nel realm, così la firma silenziosa non la
  riprende come la stessa persona;
* **le letture firmate aspettano la firma** — alla riapertura `stamps`,
  `room/choices` e `room/places` tornavano 401 prima che il turno fosse
  ripreso: `request` aspetta `SETTLING`.
"""

from __future__ import annotations

import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import sorgenti                                        # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
PAGE = (WEB / "index.html").read_text(encoding="utf-8")


def _fn(src: str, head: str) -> str:
    body = src[src.index(head):]
    return body[:body.index("\n}\n") + 2]


# ═══ 1 · il nodo dice dopo quanto la firma scade ═════════════════════════════

@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app import main as main_module
    return TestClient(main_module.app)


def test_IL_NODO_PUBBLICA_I_MINUTI_trenta_se_non_e_scritto(client, monkeypatch):
    monkeypatch.delenv("EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES", raising=False)
    monkeypatch.delenv("EM_CHATBOT_SIGNATURE_IDLE_MINUTES", raising=False)
    assert client.get("/v1/auth-config").json()["idle_minutes"] == 30
    monkeypatch.setenv("EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES", "10")
    assert client.get("/v1/auth-config").json()["idle_minutes"] == 10
    monkeypatch.setenv("EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES", "0")
    assert client.get("/v1/auth-config").json()["idle_minutes"] == 0
    monkeypatch.setenv("EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES", "mezz'ora")
    assert client.get("/v1/auth-config").json()["idle_minutes"] == 30


def test_IL_README_LA_SCRIVE():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "`EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES`" in readme
    assert "default **30**" in readme


# ═══ 2 · le due regole, eseguite ═════════════════════════════════════════════

@pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")
def test_LE_REGOLE_PURE_eseguite():
    js = (_fn(PAGE, "function idleOver(") + _fn(PAGE, "function silentWorth(") + """
const MIN = 60000;
console.log(JSON.stringify({
  idle: [idleOver(0, 100 * MIN, 30),            // nessun uso registrato: mai
         idleOver(1, 30 * MIN, 30),             // proprio al limite: no
         idleOver(1, 31 * MIN + 2, 30),         // oltre: sì
         idleOver(1, 999 * MIN, 0)],            // 0 minuti: mai
  silent: [silentWorth({ signed: false, canSign: true, tried: false, returning: false }),
           silentWorth({ signed: true,  canSign: true, tried: false, returning: false }),
           silentWorth({ signed: false, canSign: false, tried: false, returning: false }),
           silentWorth({ signed: false, canSign: true, tried: true,  returning: false }),
           silentWorth({ signed: false, canSign: true, tried: false, returning: true })],
}));
""")
    detto = sorgenti.esegui(js)
    assert detto["idle"] == [False, False, True, False]
    assert detto["silent"] == [True, False, False, False, False]


# ═══ 3 · i gesti, sul sorgente della pagina ══════════════════════════════════

def test_LA_FIRMA_SILENZIOSA_CHIEDE_prompt_none_UNA_VOLTA():
    sign_in = _fn(PAGE, "async function signIn(")
    assert 'if (silent) url.searchParams.set("prompt", "none");' in sign_in
    assert "verifier, state, silent" in sign_in
    boot = _fn(PAGE, "async function boot()")
    assert "silentWorth({" in boot and "SILENT_KEY" in boot
    assert "await signIn({ silent: true });" in boot
    #: …e il «no» del realm alla firma silenziosa non è un errore
    back = _fn(PAGE, "async function signInReturn()")
    assert "saved.silent && SILENT_NO.has(error)" in back
    assert back.index("SILENT_NO.has(error)") < back.index("if (error) return fail(")
    #: il bottone «Firma per iniziare» non passa l'evento come opzione
    assert '$("signin").addEventListener("click", () => { void signIn(); });' in PAGE


def test_LA_FIRMA_SI_DICE_e_si_cambia_da_Esci():
    sig = sorgenti.dentro(PAGE, '<div class="signature" id="signature"')
    assert 'id="who-name"' in sig and 'id="change-signer"' in sig
    assert '"signer.as": "Firmi come"' in PAGE
    assert '"signer.change": "non sei tu? cambia firma"' in PAGE
    assert '$("change-signer").addEventListener("click", () => { openMe(true); $("me-signout").click(); });' in PAGE
    #: …la riga non è più nascosta (SF-05 superata)
    css = (WEB / "scheda.css").read_text(encoding="utf-8")
    assert "#signature { display: none !important; }" not in css
    assert "#signature #signout { display: none; }" in css


def test_LA_FIRMA_SCADE_SENZA_USO_e_chiude_anche_il_realm():
    expire = _fn(PAGE, "function expireIfIdle()")
    assert "idleOver(lastActive(), Date.now(), idleMinutes())" in expire
    assert "signOut();" in expire                       # il logout del realm
    check = _fn(PAGE, "async function check()")
    assert "if (expireIfIdle())" in check
    boot = _fn(PAGE, "async function boot()")
    assert boot.index("expireIfIdle()") < boot.index("readShift()) {")
    assert "idleMinutes = () => Number((AUTHCFG && AUTHCFG.idle_minutes) || 0)" in PAGE


def test_LE_LETTURE_ASPETTANO_LA_FIRMA():
    req = _fn(PAGE, "async function request(")
    assert req.index("if (SETTLING) await SETTLING;") < req.index("await freshToken();")
    #: SETTLING nasce prima di `boot()`, cioè prima che i moduli chiedano
    assert PAGE.index("SETTLING = new Promise(") < PAGE.index("\nboot();\n")
    boot = _fn(PAGE, "async function boot()")
    assert "if (!leaving) { SETTLED(); SETTLING = null; }" in boot
    check = _fn(PAGE, "async function check()")
    assert "await settle(resumeShift())" in check


# ═══ 4 · nel browser, di capo a coda ═════════════════════════════════════════
#
# Il banco di `test_la_porta_di_servizio_si_chiude.py`: il nodo vero su una
# porta libera, un realm finto (`kc.example`) fatto di rotte di Playwright.

from tests.test_la_porta_di_servizio_si_chiude import (  # noqa: E402
    ENFORCING, _page, fake_jwt, served)                   # noqa: F401
from tests.test_la_cache_e_sempre_fresca import _until    # noqa: E402

ORCID = "0000-0002-1825-0097"


def _realm(page, served, *, session: bool, seen: list):
    """`/auth`: con `prompt=none` torna alla pagina con un codice (sessione
    valida) o con `login_required`; senza, risponde e basta (la sonda)."""
    from urllib.parse import parse_qs, urlparse

    def auth(route):
        q = parse_qs(urlparse(route.request.url).query)
        seen.append(q.get("prompt", [""])[0])
        if q.get("prompt") != ["none"]:
            return route.fulfill(status=200, body="")
        back = q["redirect_uri"][0]
        tail = (f"code=c&state={q['state'][0]}" if session
                else f"error=login_required&state={q['state'][0]}")
        return route.fulfill(status=302, headers={"Location": back + "?" + tail})
    page.route("https://kc.example/**/auth*", auth)


def test_NEL_BROWSER_con_una_sessione_FIRMA_DA_SE_e_lo_dice(served):
    from playwright.sync_api import sync_playwright

    seen: list = []
    with sync_playwright() as p:
        browser, page = _page(p, served, auth_config=ENFORCING,
                              token_answers=lambda form: {
                                  "access_token": fake_jwt(ORCID), "refresh_token": "r"})
        _realm(page, served, session=True, seen=seen)
        page.goto(served)
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        assert "none" in seen, seen
        assert page.evaluate("window.SG.subject") == ORCID
        _until(page, "() => !document.getElementById('signature').hidden")
        assert page.inner_text("#who-name") == "Banco"
        assert page.is_visible("#change-signer")
        assert page.is_hidden("#gate")
        browser.close()


def test_NEL_BROWSER_senza_sessione_LA_PORTA_e_nessun_errore(served):
    from playwright.sync_api import sync_playwright

    seen: list = []
    with sync_playwright() as p:
        browser, page = _page(p, served, auth_config=ENFORCING)
        _realm(page, served, session=False, seen=seen)
        page.goto(served)
        _until(page, "() => !document.getElementById('gate').hidden")
        assert seen.count("none") == 1, seen
        assert page.evaluate("window.SG.signed") is False
        assert page.is_visible("#signin")
        assert page.is_hidden("#answer"), "il «no» del realm non è un errore da dire"
        #: …e una seconda apertura nella stessa scheda non rimbalza di nuovo
        page.reload()
        _until(page, "() => !document.getElementById('gate').hidden")
        assert seen.count("none") == 1, seen
        browser.close()


def test_NEL_BROWSER_dopo_l_inattivita_SI_TORNA_ALLA_PORTA(served):
    """Un turno salvato, l'ultimo uso di un'ora fa, il nodo che dice 30 minuti:
    la firma non si riprende, e la pagina lo dice."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page = _page(p, served, auth_config={**ENFORCING, "idle_minutes": 30},
                              token_answers=lambda form: {
                                  "access_token": fake_jwt(ORCID), "refresh_token": "r"})
        page.route("https://kc.example/**/auth*", lambda r: r.fulfill(status=200, body=""))
        #: prima che la pagina parta: un turno di oggi, l'ultimo uso un'ora fa,
        #: e la firma silenziosa già tentata in questa scheda
        page.add_init_script("""(() => {
          if (location.hostname !== "127.0.0.1") return;
          sessionStorage.setItem('stratifield:silent' + location.pathname, '1');
          localStorage.setItem('stratifield:shift.v1', JSON.stringify({ refresh: 'r', id: '',
            until: Date.now() + 3600000, subject: '%s' }));
          localStorage.setItem('stratifield:active.v1', String(Date.now() - 3600000));
        })()""" % ORCID)
        page.goto(served)
        _until(page, "() => !document.getElementById('gate').hidden")
        assert page.evaluate("window.SG.signed") is False
        assert page.evaluate("localStorage.getItem('stratifield:shift.v1')") is None
        assert "30" in page.inner_text("#answer")
        browser.close()
