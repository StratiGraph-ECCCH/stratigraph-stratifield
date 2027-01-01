"""Le quattro frasi dell'accesso (E.D., 1 gennaio 2027, MICRO le quattro frasi).

Il nodo da campo risponde a `POST /v1/field-sign-in` con un codice `reason`
(`stratigraph-server` 85a96a3) e la frase in it e en. La schermata d'ingresso di
StratiField mostra le stesse quattro frasi di EMStudio: fuori elenco · password
diversa · prima volta · provvisoria; più l'attesa, coi secondi che mancano. Un
nodo che non manda `reason` resta com'era: si legge il suo `detail`.

Tre cose da difendere:

1. il browser parla con StratiField, e StratiField gira la domanda **al server
   che il nodo ha nell'ambiente**, senza toccare stato e corpo, e senza scrivere
   la password da nessuna parte;
2. la carta (`GET /v1/node`: tipo, figlio di, chi gestisce) arriva alla porta;
3. in Chrome, IT ed EN, le quattro strade danno le quattro frasi del nodo, e a
   un telefono la frase si vede senza scorrere.
"""

from __future__ import annotations

import json
import logging
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import sorgenti                                        # noqa: E402
from tests.test_la_cache_e_sempre_fresca import _chrome, _until  # noqa: E402
from tests.test_la_porta_di_servizio_si_chiude import ENFORCING, served  # noqa: E402,F401

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web" / "index.html").read_text(encoding="utf-8")

#: le quattro frasi, come il nodo le manda (85a96a3, `app/field_entry.py:phrase`)
NOT_LISTED = {
    "reason": "not_listed",
    "it": "Su questo nodo «Demetrescu» manca dall'elenco. Chiedi a chi gestisce il nodo di aggiungerti. Lo gestisce: Ufficio campo.",
    "en": "«Demetrescu» is missing from this node's list. Ask whoever manages the node to add you. It is managed by: Ufficio campo.",
}
WRONG = {
    "reason": "wrong_password",
    "it": "Demetrescu è in elenco; la password è un'altra. Riprova, oppure chiedi a chi gestisce il nodo di rimetterla.",
    "en": "Demetrescu is on the list; the password is a different one. Try again, or ask whoever manages the node to reset it.",
}
FIRST = {
    "reason": "first_time", "card_code": True,
    "it": "È la prima volta su questo nodo: scegli ora la tua password e tienila a mente. Ti serve il codice della cartolina.",
    "en": "First time on this node: choose your password now and remember it. You need the code on your card.",
}
TEMPORARY = {
    "reason": "must_choose", "must_choose": True, "min_length": 8,
    "it": "Il gestore ti ha dato una password provvisoria: sceglierne una tua è il prossimo passo, qui.",
    "en": "The manager gave you a temporary password: choosing your own is the next step, here.",
}
WAITING = {
    "reason": "too_many", "retry_after": 30,
    "it": "Dopo tante prove il nodo ti fa aspettare: riprova fra 30 secondi, oppure chiedi a chi gestisce il nodo di togliere l'attesa.",
    "en": "After many tries the node makes you wait: try again in 30 seconds, or ask whoever manages the node to lift the wait.",
}
CARD = {"kind": "field", "parent": "CNR-ISPC", "managed_by": "Ufficio campo",
        "name": "Campo Gallese",
        "sign_in": {"regime": "field", "by_name": True, "min_length": 8}}


# ═══ 1 · StratiField gira la domanda al nodo, senza toccarla ═════════════════

@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from app import carta, main, nodo
    monkeypatch.setenv("EM_SERVER_URL", "http://nodo.example")
    carta.forget()
    calls = []
    answers = {}

    def transport(method, url, body, bearer, timeout=15.0):
        calls.append((method, url, body, bearer))
        said = answers.get((method, url.split("nodo.example")[1]))
        if isinstance(said, Exception):
            raise said
        return said

    monkeypatch.setattr(nodo, "TRANSPORT", transport)
    c = TestClient(main.app)
    c.calls, c.answers = calls, answers
    yield c
    carta.forget()


def test_LA_CARTA_ARRIVA_ALLA_PORTA_tipo_figlio_di_e_chi_gestisce(client):
    client.answers[("GET", "/v1/node")] = (200, CARD)
    told = client.get("/v1/entrance").json()
    assert told == {"kind": "field", "parent": "CNR-ISPC", "managed_by": "Ufficio campo",
                    "name": "Campo Gallese", "field_sign_in": True, "min_length": 8,
                    "choose_password_url": ""}


@pytest.mark.parametrize("url, kept", [
    ("https://nodo.example/scegli", "https://nodo.example/scegli"),
    ("javascript:alert(1)", ""), ("//nodo.example/x", ""), ("", ""), (None, "")])
def test_LA_PAGINA_DOVE_SCEGLIERE_LA_PASSWORD_passa_solo_se_e_un_indirizzo_web(client, url, kept):
    sign = dict(CARD["sign_in"], choose_password_url=url)
    client.answers[("GET", "/v1/node")] = (200, dict(CARD, sign_in=sign))
    assert client.get("/v1/entrance").json()["choose_password_url"] == kept


def test_UN_NODO_DI_IERI_non_offre_la_porta_col_cognome(client):
    client.answers[("GET", "/v1/node")] = (200, {"kind": "institutional",
                                                  "sign_in": {"regime": "institutional",
                                                              "by_name": False}})
    told = client.get("/v1/entrance").json()
    assert told["field_sign_in"] is False and told["kind"] == "institutional"
    from app import carta
    carta.forget()
    client.answers[("GET", "/v1/node")] = (404, {})
    assert client.get("/v1/entrance").json()["field_sign_in"] is False


@pytest.mark.parametrize("status, body", [
    (401, NOT_LISTED), (401, WRONG), (401, FIRST), (409, TEMPORARY),
    (429, WAITING), (409, {"reason": "same_name", "it": "x", "en": "y", "detail": "y"}),
    (401, {"detail": "not right"}),                      # un nodo di ieri
    (200, {"access_token": "T", "refresh_token": "R", "orcid": "0000-0002-1825-0097"}),
])
def test_STATO_E_CORPO_DEL_NODO_TORNANO_COM_ERANO(client, status, body):
    client.answers[("POST", "/v1/field-sign-in")] = (status, body)
    out = client.post("/v1/field-sign-in", json={"who": "Demetrescu", "password": "x" * 9})
    assert out.status_code == status
    assert out.json() == body
    if status == 429:
        assert out.headers["retry-after"] == "30"
    method, url, sent, bearer = client.calls[-1]
    assert (method, url) == ("POST", "http://nodo.example/v1/field-sign-in")
    assert sent == {"who": "Demetrescu", "password": "x" * 9} and bearer == ""


def test_LA_NUOVA_PASSWORD_VIAGGIA_SOLO_SE_C_E(client):
    client.answers[("POST", "/v1/field-sign-in")] = (409, TEMPORARY)
    client.post("/v1/field-sign-in", json={"who": "a", "password": "p", "new_password": "nuova"})
    assert client.calls[-1][2] == {"who": "a", "password": "p", "new_password": "nuova"}


def test_IL_RINNOVO_PASSA_DAL_NODO(client):
    client.answers[("POST", "/v1/field-sign-in/refresh")] = (200, {"access_token": "T2"})
    out = client.post("/v1/field-sign-in/refresh", json={"refresh_token": "R"})
    assert out.json() == {"access_token": "T2"}
    assert client.calls[-1][1] == "http://nodo.example/v1/field-sign-in/refresh"


def test_UN_NODO_CHE_NON_RISPONDE_e_un_502_con_parole(client):
    from app import nodo
    client.answers[("POST", "/v1/field-sign-in")] = nodo.NodeError("the node does not answer")
    out = client.post("/v1/field-sign-in", json={"who": "a", "password": "p"})
    assert out.status_code == 502 and out.json()["reason"] == "no_answer"


def test_SENZA_UN_NODO_NELL_AMBIENTE_non_si_chiede_a_nessuno(client, monkeypatch):
    monkeypatch.delenv("EM_SERVER_URL", raising=False)
    out = client.post("/v1/field-sign-in", json={"who": "a", "password": "p"})
    assert out.status_code == 503 and client.calls == []


def test_LA_PASSWORD_NON_SI_SCRIVE_NEL_LOG(client, caplog):
    secret = "parola-segreta-di-prova"
    client.answers[("POST", "/v1/field-sign-in")] = (401, WRONG)
    with caplog.at_level(logging.DEBUG):
        client.post("/v1/field-sign-in", json={"who": "a", "password": secret})
    assert secret not in caplog.text


# ═══ 2 · la scelta della frase, eseguita ═════════════════════════════════════

def _fn(head: str) -> str:
    body = PAGE[PAGE.index(head):]
    return body[:body.index("\n}\n") + 2]


@pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")
def test_LA_FRASE_SI_SCEGLIE_DAL_CODICE_nella_lingua_di_chi_legge():
    js = _fn("function fieldOutcome(") + f"""
const bodies = {json.dumps({"nl": NOT_LISTED, "wr": WRONG, "ft": FIRST, "tmp": TEMPORARY,
                            "wait": WAITING, "old": {"detail": "not right"}})};
const out = {{}};
for (const [k, b] of Object.entries(bodies)) out[k] = [fieldOutcome(401, b, "it"), fieldOutcome(401, b, "en"), fieldOutcome(401, b, "de")];
console.log(JSON.stringify(out));
"""
    got = sorgenti.esegui(js)
    for key, body in (("nl", NOT_LISTED), ("wr", WRONG), ("ft", FIRST), ("tmp", TEMPORARY),
                      ("wait", WAITING)):
        it, en, de = got[key]
        assert it["sentence"] == body["it"] and en["sentence"] == body["en"]
        assert de["sentence"] == body["en"], "le altre lingue leggono l'inglese del nodo"
        assert it["reason"] == body["reason"]
    assert got["ft"][0]["tone"] == got["tmp"][0]["tone"] == "info"
    assert got["nl"][0]["tone"] == got["wr"][0]["tone"] == got["wait"][0]["tone"] == "warn"
    assert got["tmp"][0]["choose"] and got["tmp"][0]["minLength"] == 8
    assert got["wait"][0]["wait"] == 30
    # un nodo che non manda `reason` resta com'era: il suo `detail`
    old = got["old"][0]
    assert old["reason"] == "" and old["sentence"] == "not right" and old["tone"] == "warn"


# ═══ 3 · in Chrome: le quattro strade, IT ed EN, e il telefono ═══════════════

def _door(p, base, *, lang, answer, phone=False, extra=None):
    """La pagina vera davanti a un nodo da campo finto: carta e ingresso sono
    instradati, il realm dice `enforcing` come sul campo."""
    browser = _chrome(p)
    kw = {"service_workers": "block"}
    if phone:
        kw.update(viewport={"width": 375, "height": 667}, has_touch=True, is_mobile=True)
    context = browser.new_context(**kw)
    page = context.new_page()
    page.add_init_script(f"localStorage.setItem('stratifield:locale.v1', {json.dumps(lang)});")
    page.route("**/v1/auth-config", lambda r: r.fulfill(
        status=200, content_type="application/json", body=json.dumps({**ENFORCING,
                                                                      "idle_minutes": 0})))
    page.route("**/v1/entrance", lambda r: r.fulfill(
        status=200, content_type="application/json", body=json.dumps({
            "kind": "field", "parent": "CNR-ISPC", "managed_by": "Ufficio campo",
            "name": "Campo Gallese", "field_sign_in": True, "min_length": 8,
            **(extra or {})})))
    sent = []

    def sign(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        status, body = answer(len(sent))
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    page.route("**/v1/field-sign-in", sign)
    page.route("https://kc.example/**", lambda r: r.abort())
    return browser, page, sent


def _type(page, who="Demetrescu", password="una-password"):
    page.fill("#field-who", who)
    page.fill("#field-pwd", password)
    page.click("#field-go")


CASES = (("not_listed", 401, NOT_LISTED), ("wrong_password", 401, WRONG),
         ("first_time", 401, FIRST), ("must_choose", 409, TEMPORARY))


@pytest.mark.parametrize("lang", ["it", "en"])
@pytest.mark.parametrize("reason, status, body", CASES)
def test_NEL_BROWSER_le_quattro_strade_danno_le_quattro_frasi(served, lang, reason, status, body):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page, sent = _door(p, served, lang=lang, answer=lambda n: (status, body))
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        # la carta: il tipo e «figlio di», in piccolo
        kind = {"it": "nodo da campo · figlio di CNR-ISPC",
                "en": "field node · child of CNR-ISPC"}[lang]
        assert page.inner_text("#field-kind") == kind
        _type(page)
        _until(page, "() => !document.getElementById('field-said').hidden")
        assert page.inner_text("#field-said") == body[lang]
        assert sent == [{"who": "Demetrescu", "password": "una-password"}]
        if reason == "must_choose":
            assert page.is_visible("#field-new"), "la propria password si sceglie qui"
        else:
            assert page.is_hidden("#field-new-wrap")
        # nessuna firma data: la porta resta chiusa
        assert page.evaluate("window.SG.signed") is False
        browser.close()


def test_NEL_BROWSER_la_password_provvisoria_si_cambia_da_qui_e_si_entra(served):
    from playwright.sync_api import sync_playwright

    def answer(n):
        if n == 1:
            return 409, TEMPORARY
        return 200, {"access_token": _jwt(), "refresh_token": "R", "expires_in": 900,
                     "orcid": "0000-0002-1825-0097", "name": "Emanuel Demetrescu"}

    with sync_playwright() as p:
        browser, page, sent = _door(p, served, lang="it", answer=answer)
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        _type(page, password="provvisoria")
        _until(page, "() => !document.getElementById('field-new-wrap').hidden")
        page.fill("#field-new", "la-mia-nuova")
        page.click("#field-go")
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        assert sent[1] == {"who": "Demetrescu", "password": "provvisoria",
                           "new_password": "la-mia-nuova"}
        # la password non resta nei campi, e il turno dice che si rinnova dal nodo
        assert page.input_value("#field-pwd") == "" and page.input_value("#field-new") == ""
        shift = json.loads(page.evaluate("localStorage.getItem('stratifield:shift.v1')"))
        assert shift["via"] == "node" and shift["refresh"] == "R"
        assert "la-mia-nuova" not in json.dumps(shift) and "provvisoria" not in json.dumps(shift)
        browser.close()


def test_NEL_BROWSER_l_attesa_dice_i_secondi_e_ferma_il_bottone(served):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page, sent = _door(p, served, lang="it",
                                    answer=lambda n: (429, {**WAITING, "retry_after": 3}))
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        _type(page)
        _until(page, "() => document.getElementById('field-go').textContent.includes('(')")
        assert page.evaluate("document.getElementById('field-go').disabled")
        page.click("#field-go", force=True)
        assert len(sent) == 1, "durante l'attesa il nodo non viene disturbato"
        _until(page, "() => !document.getElementById('field-go').disabled", timeout=8.0)
        assert page.inner_text("#field-go") == "Accedi"
        browser.close()


def test_NEL_BROWSER_DOVE_SI_ENTRA_COL_NOME_il_bottone_del_realm_non_c_e(served):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page, _sent = _door(p, served, lang="it", answer=lambda n: (401, WRONG))
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        assert page.is_hidden("#signin"), "una sola strada per chi è sul campo"
        browser.close()


def test_NEL_BROWSER_UN_NODO_SENZA_PORTA_COL_NOME_tiene_il_bottone_del_realm(served):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page, _sent = _door(p, served, lang="it", answer=lambda n: (401, WRONG))
        page.route("**/v1/entrance", lambda r: r.fulfill(
            status=200, content_type="application/json",
            body=json.dumps({"kind": "institutional", "field_sign_in": False})))
        page.goto(served)
        _until(page, "() => document.getElementById('signin') && !document.getElementById('signin').hidden")
        assert page.is_hidden("#field-door")
        browser.close()


@pytest.mark.parametrize("lang, label", [("it", "Scegli la tua password"),
                                         ("en", "Choose your password")])
def test_NEL_BROWSER_PRIMA_VOLTA_col_campo_nella_carta_c_e_il_bottone_che_apre_la_pagina(served, lang, label):
    from playwright.sync_api import sync_playwright

    url = "https://nodo.example/scegli?k=1"
    with sync_playwright() as p:
        browser, page, _sent = _door(p, served, lang=lang, answer=lambda n: (401, FIRST),
                                     extra={"choose_password_url": url})
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        assert page.is_hidden("#field-choose"), "non prima della frase"
        _type(page)
        _until(page, "() => !document.getElementById('field-said').hidden")
        assert page.is_visible("#field-choose")
        assert page.inner_text("#field-choose") == label
        assert page.get_attribute("#field-choose", "href") == url
        assert page.get_attribute("#field-choose", "target") == "_blank"
        assert "noopener" in page.get_attribute("#field-choose", "rel")
        browser.close()


@pytest.mark.parametrize("extra, body", [({}, FIRST), ({"choose_password_url": "https://n.example/s"}, WRONG),
                                         ({"choose_password_url": "https://n.example/s"}, TEMPORARY)])
def test_NEL_BROWSER_IL_BOTTONE_DELLA_PASSWORD_non_c_e_senza_campo_o_fuori_dalla_prima_volta(served, extra, body):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page, _sent = _door(p, served, lang="it", answer=lambda n: (401 if body is not TEMPORARY else 409, body),
                                     extra=extra)
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        _type(page)
        _until(page, "() => !document.getElementById('field-said').hidden")
        assert page.is_hidden("#field-choose")
        browser.close()


def test_NEL_BROWSER_UN_NODO_CHE_NON_MANDA_REASON_resta_com_era(served):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page, _sent = _door(p, served, lang="it",
                                     answer=lambda n: (401, {"detail": "not right"}))
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        _type(page)
        _until(page, "() => !document.getElementById('field-said').hidden")
        assert page.inner_text("#field-said") == "not right"
        browser.close()


def test_SUL_TELEFONO_un_pollice_tastiera_giusta_e_la_frase_si_vede(served):
    """375×667: campi e bottone da 44px almeno, il tipo di tastiera dice cognome
    e password, e la frase cade dentro lo schermo senza scorrere."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page, _sent = _door(p, served, lang="it", phone=True,
                                     answer=lambda n: (401, NOT_LISTED))
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        attrs = page.evaluate("""() => {
          const a = (id) => document.getElementById(id);
          return { who: [a('field-who').autocomplete, a('field-who').autocapitalize, a('field-who').enterKeyHint],
                   pwd: [a('field-pwd').type, a('field-pwd').autocomplete, a('field-pwd').enterKeyHint] };
        }""")
        assert attrs["who"] == ["username", "words", "next"]
        assert attrs["pwd"] == ["password", "current-password", "go"]
        for sel in ("#field-who", "#field-pwd", "#field-go"):
            assert page.locator(sel).bounding_box()["height"] >= 44, sel
        _type(page)
        _until(page, "() => !document.getElementById('field-said').hidden")
        page.wait_for_timeout(150)
        box = page.locator("#field-said").bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] <= 667, box
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), \
            "niente scorrimento di lato"
        browser.close()


def test_CHI_E_GIA_DENTRO_NON_VEDE_LA_PORTA(served):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page, _sent = _door(p, served, lang="it",
                                     answer=lambda n: (200, {"access_token": _jwt()}))
        page.goto(served)
        _until(page, "() => !document.getElementById('field-door').hidden")
        _type(page)
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        assert page.is_hidden("#field-door") and page.is_hidden("#gate")
        browser.close()


def _jwt() -> str:
    from tests.test_la_porta_di_servizio_si_chiude import fake_jwt
    return fake_jwt("0000-0002-1825-0097", life=900)
