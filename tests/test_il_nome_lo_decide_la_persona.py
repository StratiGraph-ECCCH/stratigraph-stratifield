"""Il nome lo decide la persona, ORCID lo suggerisce (E.D., 2 gennaio 2027).

Dal 1 gennaio il nodo non riscrive più il nome con quello di ORCID: lo tiene come
proposta (`name_proposal` di `GET /v1/me/profile`, con `door` e `same_name` per
chi gestisce) e chi gestisce la accetta o la lascia. StratiField faceva ancora la
cosa vecchia: il `name` del gettone (che il realm riempie con ORCID) passava per
il nome della persona nella pagina, nella coda e nella carta di un modello.

Da difendere:

1. il nome è quello che il nodo tiene; quello del gettone solo se il nodo tace;
2. la proposta si mostra a parte, alla persona, e di `door`/`same_name` (cose di
   chi gestisce) non passa niente; StratiField non scrive mai la scelta;
3. in Chrome, IT ed EN: il nome sulla pagina è quello del nodo e il suggerimento
   sta sotto, a parte; un nodo che non ne ha non mostra niente.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests.test_la_cache_e_sempre_fresca import _chrome, _until  # noqa: E402
from tests.test_la_porta_di_servizio_si_chiude import ENFORCING, fake_jwt, served  # noqa: E402,F401

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
ORCID = "0000-0002-1825-0097"

#: come lo manda il nodo (stratigraph-server 91abdb2, docs/REST-API.md)
PROFILE = {
    "orcid": ORCID, "name": "Carla Rossi", "name_from": "hand", "managed_by": "Ufficio campo",
    "name_proposal": {"name": "Carla Bianchi", "current": "Carla Rossi", "source": "orcid",
                      "from": "central.example", "at": "2027-01-01T17:40:00+00:00",
                      "arrived_at": "2027-01-01T17:45:12+00:00", "waiting": True,
                      "door": {"new_words": ["Bianchi"], "lost_words": ["Rossi"]},
                      "same_name": {"reason": "same_name", "people": [{"orcid": "x", "name": "M"}]}},
}


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main, nodo
    monkeypatch.setenv("EM_SERVER_URL", "http://nodo.example")
    calls, answers = [], {}

    def transport(method, url, body, bearer, timeout=15.0):
        calls.append((method, url, body, bearer))
        said = answers.get((method, url.split("nodo.example")[1]), (404, {}))
        if isinstance(said, Exception):
            raise said
        return said

    monkeypatch.setattr(nodo, "TRANSPORT", transport)
    c = TestClient(main.app)
    c.calls, c.answers, c.token = calls, answers, fake_jwt(ORCID)
    c.hdr = {"Authorization": f"Bearer {c.token}"}
    yield c


def test_IL_NOME_E_QUELLO_DEL_NODO_e_il_suggerimento_sta_a_parte(client):
    client.answers[("GET", "/v1/me/profile")] = (200, PROFILE)
    got = client.get("/v1/me/name", headers=client.hdr).json()
    assert got["name"] == "Carla Rossi" and got["known"] is True
    assert got["proposal"]["name"] == "Carla Bianchi"
    assert got["proposal"]["current"] == "Carla Rossi"
    # chiesto col gettone di chi parla, al server dell'ambiente
    (method, url, body, bearer), = client.calls
    assert (method, url, body, bearer) == ("GET", "http://nodo.example/v1/me/profile", None, client.token)


def test_LA_PORTA_E_GLI_OMONIMI_SONO_DI_CHI_GESTISCE_non_passano(client):
    client.answers[("GET", "/v1/me/profile")] = (200, PROFILE)
    text = json.dumps(client.get("/v1/me/name", headers=client.hdr).json())
    assert "door" not in text and "same_name" not in text and "Bianchi\"]" not in text


def test_SENZA_PROPOSTA_o_gia_decisa_il_suggerimento_non_c_e(client):
    for proposal in (None, {"name": "Carla Bianchi", "current": "Carla Rossi", "waiting": False}):
        client.answers[("GET", "/v1/me/profile")] = (200, {**PROFILE, "name_proposal": proposal})
        assert client.get("/v1/me/name", headers=client.hdr).json()["proposal"] is None


@pytest.mark.parametrize("answer", [(404, {}), (500, {}), (200, []),
                                    __import__("app.nodo", fromlist=["x"]).NodeError("silent")])
def test_UN_NODO_CHE_TACE_O_NON_HA_LA_ROTTA_non_si_inventa_un_nome(client, answer):
    client.answers[("GET", "/v1/me/profile")] = answer
    got = client.get("/v1/me/name", headers=client.hdr).json()
    assert got == {"known": False, "name": "", "proposal": None}


def test_SENZA_GETTONE_non_si_chiede_niente_al_nodo(client):
    """Il banco di sviluppo non ha gettone: niente da presentare, niente da chiedere
    (con l'autenticazione accesa la rotta sta dietro `require_token`, come il resto di /v1)."""
    client.answers[("GET", "/v1/me/profile")] = (200, PROFILE)
    assert client.get("/v1/me/name").json() == {"known": False, "name": "", "proposal": None}
    assert client.calls == []


def test_LA_CARTA_DEL_MODELLO_PROPONE_IL_NOME_DEL_NODO_non_quello_di_ORCID(client, monkeypatch):
    from starlette.requests import Request

    from app import main
    client.answers[("GET", "/v1/me/profile")] = (200, PROFILE)
    monkeypatch.setattr(main.authenticator, "require_token",
                        lambda request: {"orcid": ORCID, "name": "Carla Bianchi"})
    request = Request({"type": "http", "headers": [(b"authorization", f"Bearer {client.token}".encode())]})
    assert main._signer_name(request) == "Carla Rossi"
    # il nodo tace: vale il gettone, come prima
    client.answers[("GET", "/v1/me/profile")] = (404, {})
    assert main._signer_name(request) == "Carla Bianchi"


def test_STRATIFIELD_NON_SCRIVE_LA_SCELTA_di_chi_gestisce():
    """Accettare o lasciare è di chi gestisce, dalla console del nodo: nessuna
    rotta né chiamata di StratiField porta a `name-proposal`."""
    for path in (ROOT / "app").glob("*.py"):
        assert "name-proposal" not in path.read_text(encoding="utf-8"), path.name
    assert "name-proposal" not in PAGE


def test_IL_SUGGERIMENTO_ESISTE_nelle_otto_lingue():
    from scripts.ui_strings import page_strings
    strings = page_strings(PAGE)
    for lang in ("en", "it", "ro", "el", "es", "pl", "he", "de"):
        said = strings[lang]["me.name.suggest"]
        assert "{name}" in said and "{current}" in said and "ORCID" in said, lang


# ═══ in Chrome ═══════════════════════════════════════════════════════════════

def _page(p, base, *, lang, node_answer):
    browser = _chrome(p)
    context = browser.new_context(service_workers="block")
    page = context.new_page()
    page.add_init_script(f"localStorage.setItem('stratifield:locale.v1', {json.dumps(lang)});")
    page.route("**/v1/auth-config", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({**ENFORCING, "idle_minutes": 0})))
    page.route("**/v1/entrance", lambda r: r.fulfill(
        status=200, content_type="application/json", body=json.dumps({
            "kind": "field", "parent": "", "managed_by": "", "name": "Campo",
            "field_sign_in": True, "min_length": 8})))
    page.route("**/v1/field-sign-in", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"access_token": fake_jwt(ORCID, life=900), "refresh_token": "R"})))
    page.route("**/v1/me/name", lambda r: r.fulfill(
        status=node_answer[0], content_type="application/json", body=json.dumps(node_answer[1])))
    page.route("https://kc.example/**", lambda r: r.abort())
    page.goto(base)
    _until(page, "() => !document.getElementById('field-door').hidden")
    page.fill("#field-who", "Rossi")
    page.fill("#field-pwd", "una-password")
    page.click("#field-go")
    _until(page, "() => Boolean(window.SG && window.SG.signed)")
    return browser, page


SEEN = {"it": "ORCID suggerisce «Carla Bianchi». Chi gestisce questo nodo decide se adottarlo; fino ad allora qui sei «Carla Rossi».",
        "en": "ORCID suggests «Carla Bianchi». Whoever manages this node decides whether to take it; until then you are «Carla Rossi» here."}


@pytest.mark.parametrize("lang", ["it", "en"])
def test_NEL_BROWSER_il_nome_e_del_nodo_e_il_suggerimento_di_ORCID_sta_a_parte(served, lang):
    from playwright.sync_api import sync_playwright

    mine = {"known": True, "name": "Carla Rossi",
            "proposal": {"name": "Carla Bianchi", "current": "Carla Rossi", "source": "orcid"}}
    with sync_playwright() as p:
        browser, page = _page(p, served, lang=lang, node_answer=(200, mine))
        _until(page, "() => document.getElementById('who-name').textContent === 'Carla Rossi'")
        assert page.inner_text("#who-name") == "Carla Rossi", "non «Banco», che è il nome del gettone"
        page.click("#me")
        assert page.inner_text("#me-name") == "Carla Rossi"
        assert page.inner_text("#me-suggest") == SEEN[lang]
        browser.close()


def test_NEL_BROWSER_senza_proposta_non_c_e_niente_da_mostrare(served):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page = _page(p, served, lang="it", node_answer=(
            200, {"known": True, "name": "Carla Rossi", "proposal": None}))
        _until(page, "() => document.getElementById('who-name').textContent === 'Carla Rossi'")
        page.click("#me")
        assert page.is_hidden("#me-suggest")
        browser.close()


def test_NEL_BROWSER_un_nodo_che_tace_lascia_il_nome_del_gettone(served):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, page = _page(p, served, lang="it", node_answer=(502, {}))
        assert page.inner_text("#who-name") == "Banco"
        page.click("#me")
        assert page.is_hidden("#me-suggest")
        browser.close()
