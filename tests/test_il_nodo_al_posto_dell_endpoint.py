"""Il nodo al posto dell'endpoint (30 novembre 2026): StratiField chiede un
RUOLO, non un modello.

Il nodo ha un centralino (`stratigraph-server`, REST-API, «Asking a model
something»): `POST /v1/ask` col token della persona, `{role, …}`, e la risposta
dice chi ha risposto. Qui si prova il lato StratiField:

1. il fornitore `node:` nel seam che c'era (`<provider>:<model>`);
2. il nodo per primo, l'endpoint locale come ripiego, e un ripiego NON locale
   rifiutato all'avvio;
3. l'avviso di uscita (409) diventa una domanda: un no non chiama nessuno, un
   sì ripete con `accept_external: true`;
4. chi ha risposto si vede nella risposta;
5. la ricevuta (`call_ref`) arriva fino all'atto scritto e al deposito;
6. la firma della persona non compare nei log.
"""

from __future__ import annotations

import json
import logging
import pathlib
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main_module                                   # noqa: E402
from app import intent as I                                      # noqa: E402
from app.intent import (INTENT_ENDPOINT_VAR, INTENT_FALLBACK_VAR,  # noqa: E402
                        INTENT_MODEL_VAR, IntentModelError, NodeFirst,
                        intent_model_from_env, understand)

TOKEN = "eyJ.la-firma-di-chi-scava.non-va-nei-log"
ORCID = "0000-0002-1825-0097"
OUTSIDE = "mi serve una scheda nuova per lo strato di crollo"
REF = "2026-11-30:9f2c1ab4de775031"
WARNING = {
    "message": ("claude-sonnet is a third party's service (anthropic): what you "
                "send leaves the ecosystem and is read by whoever runs it. This "
                "room holds material still under embargo, deposited by Daniel "
                "Tejerina. Repeat the question with `accept_external: true` to "
                "go on"),
    "warning": {"external": True, "model": "claude-sonnet",
                "provider": "anthropic", "room": "saggio-iii",
                "embargo_holders": ["Daniel Tejerina"]},
}


# ── un nodo finto, e un modello locale finto ────────────────────────────────

class _Node(BaseHTTPRequestHandler):
    """Il centralino della misura del contratto: `POST /v1/ask`."""

    mode = "ok"            # ok · warn (409 senza accept_external) · down (500)
    seen: list = []
    answered_by = {"id": "mistral-small:24b", "runs_at": "node",
                   "sovereign": True, "provider": "ollama"}

    def do_POST(self):                                        # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        _Node.seen.append({"path": self.path, "body": body,
                           "auth": self.headers.get("Authorization")})
        if _Node.mode == "down":
            return self._send(500, {"detail": "boom"})
        if _Node.mode == "warn" and not body.get("accept_external"):
            return self._send(409, {"detail": WARNING})
        answered_by = dict(_Node.answered_by)
        if _Node.mode == "warn":
            answered_by = {"id": "claude-sonnet", "runs_at": "external",
                           "sovereign": False, "provider": "anthropic"}
        answer = (json.dumps({"tool": "create_su", "slots": {"us": "77"}})
                  if body.get("role") == "sheet_and_commands"
                  else "a layer of brown earth")
        self._send(200, {"answer": answer, "answered_by": answered_by,
                         "role": body.get("role"), "call_ref": REF,
                         "seconds": 0.1, "tokens": {"in": 3, "out": 2}})

    def _send(self, status, payload):
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):                             # noqa: A003
        pass


class _Local(BaseHTTPRequestHandler):
    """L'endpoint OpenAI-compatibile del telefono: il ripiego."""

    seen: list = []

    def do_POST(self):                                        # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        _Local.seen.append(json.loads(self.rfile.read(length) or b"{}"))
        content = json.dumps({"tool": "create_su", "slots": {"us": "88"}})
        raw = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):                             # noqa: A003
        pass


def _serve(handler):
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address[:2]
    return server, f"http://{host}:{port}"


@pytest.fixture()
def node():
    _Node.mode, _Node.seen = "ok", []
    server, url = _serve(_Node)
    yield url
    server.shutdown()


@pytest.fixture()
def local():
    _Local.seen = []
    server, url = _serve(_Local)
    yield url + "/v1"
    server.shutdown()


@pytest.fixture(autouse=True)
def _fresh_context():
    """Ogni prova comincia senza nessuno a nome di cui chiedere."""
    I._ASKING.set(None)
    I._LAST.set(None)
    yield
    I._ASKING.set(None)
    I._LAST.set(None)


def _node_model(fallback_endpoint: str = "") -> NodeFirst:
    env = {INTENT_MODEL_VAR: "node:"}
    if fallback_endpoint:
        env.update({INTENT_FALLBACK_VAR: "openai:llama3.2",
                    INTENT_ENDPOINT_VAR: fallback_endpoint})
    return intent_model_from_env(env)


# ── 1 · il fornitore `node:` ────────────────────────────────────────────────

def test_node_is_a_provider_of_the_seam_and_names_no_model():
    model = _node_model()
    assert isinstance(model, NodeFirst)
    assert model.fallback is None
    assert "node" in I.describe(model) and "il modello lo sceglie il nodo" in I.describe(model)
    assert model.local is True


@pytest.mark.parametrize("env, says", [
    ({INTENT_MODEL_VAR: "node:mistral-small:24b"}, "does not know"),
    ({INTENT_MODEL_VAR: "node:", INTENT_ENDPOINT_VAR: "http://127.0.0.1:11434/v1"},
     INTENT_FALLBACK_VAR),
    ({INTENT_MODEL_VAR: "openai:llama3.2", INTENT_ENDPOINT_VAR: "http://127.0.0.1:1/v1",
      INTENT_FALLBACK_VAR: "openai:llama3.2"}, "no node to fall back from"),
    ({INTENT_MODEL_VAR: "node:", INTENT_FALLBACK_VAR: "openai:llama3.2"},
     "NO DEFAULT"),
])
def test_a_half_node_configuration_refuses_with_a_sentence(env, says):
    with pytest.raises(IntentModelError) as refusal:
        intent_model_from_env(env)
    assert says in str(refusal.value)


def test_a_NON_LOCAL_fallback_is_a_CAVEAT_not_a_refusal(monkeypatch, caplog):
    """Decisione di E.D. del 30 novembre 2026 (rovescia la mattina): un ripiego
    non locale accanto a `node:` non rifiuta l'avvio. Si avvia, il log e
    `/health` lo dicono chiaramente, e `local` è falso."""
    import logging
    with caplog.at_level(logging.WARNING, logger=I.log.name):
        model = intent_model_from_env({INTENT_MODEL_VAR: "node:",
                                       INTENT_FALLBACK_VAR: "openai:gpt-4o",
                                       INTENT_ENDPOINT_VAR: "https://api.example.com/v1"})
    assert model.local is False
    assert model.fallback is not None and model.fallback.local is False
    assert any("FALLBACK" in r.getMessage() and "NOT local" in r.getMessage()
               for r in caplog.records), [r.getMessage() for r in caplog.records]
    assert "NOT LOCAL" in I.describe(model)
    monkeypatch.setattr(main_module, "INTENT_MODEL", model)
    said = next(c for c in main_module._capabilities() if c.name == "intent")
    assert any("FALLBACK" in m and "NOT local" in m for m in said.missing), said.missing


def test_a_LOCAL_fallback_beside_the_node_says_nothing(monkeypatch):
    model = intent_model_from_env({INTENT_MODEL_VAR: "node:",
                                   INTENT_FALLBACK_VAR: "openai:llama3.2",
                                   INTENT_ENDPOINT_VAR: "http://127.0.0.1:11434/v1"})
    assert model.local is True
    monkeypatch.setattr(main_module, "INTENT_MODEL", model)
    said = next(c for c in main_module._capabilities() if c.name == "intent")
    assert not any("NOT local" in m for m in said.missing)


def test_an_answer_from_the_NON_LOCAL_fallback_carries_the_external_mark():
    """Ogni risposta che arriva dal ripiego esterno porta il segno: `runs_at`
    «external» e `sovereign` falso — che il telefono mostra come «servizio
    ESTERNO» (`answeredBy`)."""
    model = intent_model_from_env({INTENT_MODEL_VAR: "node:",
                                   INTENT_FALLBACK_VAR: "openai:gpt-4o",
                                   INTENT_ENDPOINT_VAR: "https://api.example.com/v1"})
    by = model.fallback._answered_by()
    assert by["runs_at"] == "external" and by["sovereign"] is False
    page = (pathlib.Path(__file__).resolve().parent.parent / "web" / "index.html"
            ).read_text(encoding="utf-8")
    assert 'if (by.runs_at === "external") return t("ask.by.external"' in page


def test_the_old_openai_seam_is_untouched(local):
    model = intent_model_from_env({INTENT_MODEL_VAR: "llama3.2",
                                   INTENT_ENDPOINT_VAR: local})
    found = understand(OUTSIDE, main_module.REGISTRY, model=model)
    assert found.tool == "create_su" and found.slots == {"us": "88"}
    assert found.answered_by["id"] == "llama3.2"
    assert found.answered_by["sovereign"] is False
    assert found.call_ref == ""


# ── 2 · il nodo per primo, il ripiego dopo ──────────────────────────────────

def test_with_the_node_reachable_the_sentence_goes_to_v1_ask(node, local):
    I.asking_as(server=node, bearer=TOKEN, room="saggio-iii")
    found = understand(OUTSIDE, main_module.REGISTRY, model=_node_model(local))
    assert found.via == "llm" and found.tool == "create_su"
    assert found.slots == {"us": "77"}
    assert found.answered_by == _Node.answered_by
    assert found.call_ref == REF
    asked = _Node.seen[0]
    assert asked["path"] == "/v1/ask"
    assert asked["auth"] == f"Bearer {TOKEN}"
    assert asked["body"]["role"] == "sheet_and_commands"
    assert asked["body"]["room"] == "saggio-iii"
    assert "model" not in asked["body"], "the app named a model"
    assert "accept_external" not in asked["body"]
    assert _Local.seen == [], "the local endpoint was asked while the node answered"


def test_the_rules_still_go_first(node):
    I.asking_as(server=node, bearer=TOKEN)
    found = understand("crea una nuova scheda, US 12", main_module.REGISTRY,
                       model=_node_model())
    assert found.via == "rules"
    assert _Node.seen == []


def test_with_the_node_off_the_local_endpoint_answers(local):
    I.asking_as(server="http://127.0.0.1:1", bearer=TOKEN)
    found = understand(OUTSIDE, main_module.REGISTRY, model=_node_model(local))
    assert found.tool == "create_su" and found.slots == {"us": "88"}
    assert found.answered_by["id"] == "llama3.2"
    assert found.answered_by["runs_at"] == "local"
    assert found.answered_by["sovereign"] is False
    assert found.call_ref == "", "a receipt the node never wrote"
    assert len(_Local.seen) == 1


def test_a_node_that_errors_also_falls_back(node, local):
    _Node.mode = "down"
    I.asking_as(server=node, bearer=TOKEN)
    found = understand(OUTSIDE, main_module.REGISTRY, model=_node_model(local))
    assert found.slots == {"us": "88"}


def test_with_the_node_off_and_no_local_endpoint_nothing_is_understood():
    I.asking_as(server="http://127.0.0.1:1", bearer=TOKEN)
    found = understand(OUTSIDE, main_module.REGISTRY, model=_node_model())
    assert found.tool is None and found.via == "none"


def test_without_a_signature_the_node_is_not_asked(node, local):
    I.asking_as(server=node, bearer="")
    found = understand(OUTSIDE, main_module.REGISTRY, model=_node_model(local))
    assert _Node.seen == []
    assert found.slots == {"us": "88"}


# ── 3 · l'avviso si mostra, non si ingoia ───────────────────────────────────

def test_a_409_becomes_a_question_and_does_NOT_fall_back(node, local):
    _Node.mode = "warn"
    I.asking_as(server=node, bearer=TOKEN, room="saggio-iii")
    found = understand(OUTSIDE, main_module.REGISTRY, model=_node_model(local))
    assert found.tool is None
    assert found.intent == "avviso_esterno"
    assert found.external["message"] == WARNING["message"]
    assert found.external["service"] == "claude-sonnet"
    assert found.external["warning"]["embargo_holders"] == ["Daniel Tejerina"]
    assert _Local.seen == [], "the warning was walked around with another model"


def test_a_no_calls_nobody(node, local):
    _Node.mode = "warn"
    I.asking_as(server=node, bearer=TOKEN, accept_external=False)
    found = understand(OUTSIDE, main_module.REGISTRY, model=_node_model(local))
    assert found.tool is None and found.via == "none"
    assert _Node.seen == [] and _Local.seen == []


def test_a_yes_repeats_with_accept_external(node):
    _Node.mode = "warn"
    I.asking_as(server=node, bearer=TOKEN, accept_external=True)
    found = understand(OUTSIDE, main_module.REGISTRY, model=_node_model())
    assert _Node.seen[-1]["body"]["accept_external"] is True
    assert found.tool == "create_su"
    assert found.answered_by["sovereign"] is False
    assert found.answered_by["runs_at"] == "external"


def test_translation_asks_the_translation_role(node):
    I.asking_as(server=node, bearer=TOKEN)
    model = _node_model()
    assert model.translate("strato di terra bruna", source="it", target="en") \
        == "a layer of brown earth"
    assert _Node.seen[0]["body"]["role"] == "translation"
    assert model.model == "mistral-small:24b"


def test_a_translation_warning_is_raised_not_swallowed(node):
    _Node.mode = "warn"
    I.asking_as(server=node, bearer=TOKEN)
    with pytest.raises(I.ExternalModelWarning):
        _node_model().translate("strato", source="it", target="en")


# ── 4 · 5 · dal telefono: chi ha risposto, e la ricevuta fino all'atto ──────

@pytest.fixture
def client(tmp_path, monkeypatch, node):
    from fastapi.testclient import TestClient

    from app.assets import InMemoryAssetStore
    from app.tools import build_registry
    from app.writer import LocalWriter

    monkeypatch.delenv("STRATIGRAPH_SCHEDE_DIR", raising=False)
    monkeypatch.setenv("EM_SERVER_URL", node)
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Cencelle")
    monkeypatch.setattr(main_module, "WRITER", writer)
    monkeypatch.setattr(main_module, "STORE", InMemoryAssetStore())
    monkeypatch.setattr(main_module, "REGISTRY", build_registry(writer, main_module.STORE))
    monkeypatch.setattr(main_module, "INTENT_MODEL", _node_model())
    monkeypatch.setattr(main_module, "_author", lambda request: ORCID)
    c = TestClient(main_module.app)
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return c, writer


def test_the_phone_sees_who_answered_and_the_receipt_reaches_the_act(client):
    c, writer = client
    said = c.post("/v1/say", json={"transcript": OUTSIDE}).json()
    assert said["via"] == "llm"
    assert said["answered_by"]["id"] == "mistral-small:24b"
    assert said["answered_by"]["sovereign"] is True
    assert said["call_ref"] == REF
    assert said["data"]["transformation"] == {"model_call": REF}
    processes = [n for n in writer.section()["nodes"]
                 if n.get("node_type") == "dtc_process"]
    assert processes, said
    data = processes[-1]["data"]
    assert data["model_call"] == REF
    assert data["model"] == "mistral-small:24b"
    assert data["model_sovereign"] is True
    assert data["model_runs_at"] == "node"


def test_a_rules_answer_carries_no_model(client):
    c, writer = client
    said = c.post("/v1/say", json={"transcript": "crea una nuova scheda, US 12"}).json()
    assert said["via"] == "rules"
    assert said["answered_by"] == {} and said["call_ref"] == ""
    assert _Node.seen == []
    for n in writer.section()["nodes"]:
        assert "model_call" not in (n.get("data") or {})


def test_the_phone_gets_the_warning_and_a_no_calls_nobody(client):
    c, _writer = client
    _Node.mode = "warn"
    said = c.post("/v1/say", json={"transcript": OUTSIDE}).json()
    assert said["ok"] is False
    assert said["intent"] == "avviso_esterno"
    assert said["message"] == WARNING["message"]
    assert said["data"]["avviso_esterno"]["service"] == "claude-sonnet"
    calls = len(_Node.seen)
    no = c.post("/v1/say", json={"transcript": OUTSIDE,
                                 "slots": {"accept_external": False}}).json()
    assert len(_Node.seen) == calls, "a no called the node"
    assert no["ok"] is False and no["tool"] is None
    assert "accept_external" not in no["slots"]


def test_the_phone_says_yes_and_the_external_answer_does_not_look_sovereign(client):
    c, _writer = client
    _Node.mode = "warn"
    yes = c.post("/v1/say", json={"transcript": OUTSIDE,
                                  "slots": {"accept_external": True}}).json()
    assert _Node.seen[-1]["body"]["accept_external"] is True
    assert yes["answered_by"]["id"] == "claude-sonnet"
    assert yes["answered_by"]["sovereign"] is False
    assert "accept_external" not in yes["slots"], "a dialog answer reached a tool"


# ── 6 · nessuna firma nei log ───────────────────────────────────────────────

def test_the_signature_never_reaches_the_log(caplog, local):
    caplog.set_level(logging.DEBUG)
    asking = I.asking_as(server="http://127.0.0.1:1", bearer=TOKEN)
    understand(OUTSIDE, main_module.REGISTRY, model=_node_model(local))
    _Node.mode = "down"
    server, url = _serve(_Node)
    try:
        I.asking_as(server=url, bearer=TOKEN)
        understand(OUTSIDE, main_module.REGISTRY, model=_node_model(local))
    finally:
        server.shutdown()
    assert TOKEN not in caplog.text
    assert TOKEN not in repr(asking)


def test_the_app_carries_no_service_key():
    source = (ROOT / "app" / "intent.py").read_text(encoding="utf-8")
    assert "EM_MODEL_KEY" not in source
    assert "api_key" not in source.lower()


def test_the_page_asks_before_leaving_and_shows_who_answered():
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "function askBeforeLeaving" in page
    assert "accept_external: true" in page
    assert "function answeredBy" in page
    assert '"ask.by.external"' in page and '"ask.declined"' in page
