"""Il consenso degli audio, l'interprete sul nodo, il modo dalla carta del nodo
(MICRO, 29 dicembre 2026, T7.3; docs/VOICE-ARCHIVE-CONTRACT.md).

1. The node's card (`GET /v1/node` → `voice`) is read, believed a minute, and a
   card without it is a node of yesterday: rec, the phrasebook here, no archive.
2. `EM_STRATIFIELD_ARC_COMMAND_MODE=auto` takes the mode from the card: a GPU →
   `both`, otherwise (or nothing said) → `rec`.
3. Archive announced: a command's audio is held IN MEMORY between the first
   word and the outcome, and goes to the node's archive with the heard text,
   the confirmed text, the phrase and the outcome — once, for the person who
   spoke it, never on disk. Not announced, off, or no consent: nothing is held.
4. The consent is the node's, read and changed through StratiField.
5. «Understand this command» in two roads with ONE shape: the node when the
   card announces it (or when forced), `app/frasario.py` otherwise; the 38
   Italian commands of 28 December give 36 right on either road.
6. The page: the node's disclaimer at the first use, «Voice settings», the
   «Recording kept» sign, the outcome filed (Playwright).
"""

from __future__ import annotations

import io
import json
import pathlib
import re
import sys
import wave
from typing import Any, Dict, List

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import arc, carta, nodo, voce                            # noqa: E402
from app.intent import asking_as                                  # noqa: E402
from tests.test_la_porta_di_servizio_si_chiude import served     # noqa: E402,F401

HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
ROOM = "scavo-b"
NOTICE_IT = "TESTO DEL NODO: le registrazioni si tengono 18 mesi, pseudonime."
NOTICE_EN = "THE NODE'S TEXT: recordings are kept 18 months, pseudonymised."

ARCHIVE = {"on": True, "until": "2028-06-30", "retention_days": 540,
           "disclaimer": {"version": "2026-12-29",
                          "text": {"it": NOTICE_IT, "en": NOTICE_EN}, "url": ""},
           "consent": "/v1/me/voice-consent", "consent_default": True,
           "deposit": "/v1/rooms/{room}/voice-archive"}


class Node:
    """The StratiGraph node, at the transport: its card, the consent, the
    archive, «understand», and the MCP tools that propose."""

    def __init__(self, voice: Dict[str, Any] = None, *, understand=None,
                 consent: bool = True, deposit_status: int = 201) -> None:
        self.voice = voice
        self.understand = understand
        self.consent = consent
        self.deposit_status = deposit_status
        self.seen: List[Dict[str, Any]] = []
        self.uploads: List[Dict[str, Any]] = []
        self.counter = 0

    def __call__(self, method, url, body, bearer, timeout=15.0):
        self.seen.append({"method": method, "url": url, "body": body})
        if url.endswith("/v1/node"):
            return 200, ({"service": "stratigraph-server", "version": "x",
                          **({"voice": self.voice} if self.voice is not None else {})})
        if url.endswith("/v1/me/voice-consent"):
            if method == "PUT":
                self.consent = bool(body["consent"])
                return 200, {"consent": self.consent, "default": True, "said": True,
                             "disclaimer_version": body.get("disclaimer_version")}
            return 200, {"consent": self.consent, "default": True, "said": False}
        if url.endswith("/v1/phrasebook/understand"):
            if self.understand is None:
                return 404, {"detail": "Not Found"}
            return self.understand(body)
        if url.endswith("/v1/mcp"):
            self.counter += 1
            name = body["params"]["name"]
            told = {"proposed": f"p{self.counter}", "tool": name,
                    "readback": {"it": f"{name} letto"}}
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {
                "content": [{"type": "text", "text": json.dumps(told)}],
                "isError": False}}
        return 404, {"detail": "no"}

    def upload(self, url, filename, data, media_type, meta, bearer, timeout=30.0):
        self.uploads.append({"url": url, "filename": filename, "data": data,
                             "media_type": media_type, "meta": meta,
                             "bearer": bearer})
        if self.deposit_status >= 400:
            return self.deposit_status, {"detail": "consent withdrawn"}
        return 201, {"id": "va_1", "expires": "2028-06-30"}


@pytest.fixture(autouse=True)
def fresh_cards():
    carta.forget()
    yield
    carta.forget()


@pytest.fixture()
def node(monkeypatch):
    fake = Node(voice={"class": "C", "gpu": True, "archive": ARCHIVE})
    monkeypatch.setattr(nodo, "TRANSPORT", fake)
    monkeypatch.setattr(nodo, "UPLOAD", fake.upload)
    asking_as(server="http://node", bearer="the-persons-token", room=ROOM)
    return fake


# ── 1 · the card ────────────────────────────────────────────────────────────

def test_a_card_without_voice_is_a_node_of_yesterday(monkeypatch):
    monkeypatch.setattr(nodo, "TRANSPORT", Node(voice=None))
    v = carta.voice("http://node")
    assert (v.klass, v.gpu, v.understand, v.keeps) == ("", None, "", False)
    assert carta.mode_for(v) == "rec"
    assert v.as_dict()["archive"] is None


def test_a_node_that_does_not_answer_is_a_node_of_yesterday(monkeypatch):
    def down(*a, **k):
        raise nodo.NodeError("the node does not answer (URLError)")
    monkeypatch.setattr(nodo, "TRANSPORT", down)
    assert carta.card("http://node") == {}
    assert carta.voice("http://node").keeps is False


def test_the_card_is_believed_a_minute_then_read_again(monkeypatch, node):
    now = [1000.0]
    monkeypatch.setattr(carta, "NOW", lambda: now[0])
    carta.card("http://node")
    carta.card("http://node")
    assert sum(s["url"].endswith("/v1/node") for s in node.seen) == 1
    now[0] += carta.CARD_SECONDS + 1
    carta.card("http://node")
    assert sum(s["url"].endswith("/v1/node") for s in node.seen) == 2


def test_an_archive_without_a_disclaimer_or_a_deposit_is_not_an_archive():
    for missing in ("disclaimer", "deposit"):
        v = carta.voice_of({"voice": {"archive": {k: v for k, v in ARCHIVE.items()
                                                  if k != missing}}})
        assert not v.keeps, missing
    assert not carta.voice_of({"voice": {"archive": {**ARCHIVE, "on": False}}}).keeps
    assert carta.voice_of({"voice": {"archive": ARCHIVE}}).keeps


# ── 2 · the mode from the card ─────────────────────────────────────────────

@pytest.mark.parametrize("said, mode", [
    ({}, "rec"),
    ({"class": "A"}, "rec"),
    ({"class": "B"}, "rec"),
    ({"class": "below_A"}, "rec"),
    ({"class": "C"}, "both"),
    ({"class": "c"}, "both"),
    ({"gpu": True}, "both"),
    ({"class": "C", "gpu": False}, "rec"),          # the GPU flag wins
    ({"class": "A", "gpu": True}, "both"),
])
def test_auto_reads_the_gpu_then_the_class(said, mode):
    assert carta.mode_for(carta.voice_of({"voice": said})) == mode


def test_auto_is_accepted_and_alone_it_is_rec():
    engine = arc.streaming_from_env({"EM_STRATIFIELD_ARC_STREAM_URL": "ws://arc:8020/ws",
                                     "EM_STRATIFIELD_ARC_COMMAND_MODE": "auto"})
    assert engine.mode == "auto" and "commands: auto" in engine.describe()
    seen: List[str] = []
    engine._rec = lambda language, audio: seen.append("rec") or arc.Heard(
        text="x", final=True)
    engine._stream = lambda language, chunks, both=None: iter(
        [seen.append(f"stream both={both}") or arc.Heard(text="y", final=True)])
    list(engine.listen("it", [b"\x00\x00"]))
    list(engine.listen("it", [b"\x00\x00"], mode="both"))
    list(engine.listen("it", [b"\x00\x00"], mode="rec"))
    assert seen == ["rec", "stream both=True", "rec"]


class Engine:
    """The streaming engine, as the route sees it: it records the mode."""

    def __init__(self, mode="auto", mock=False):
        self.mode = mode
        self.mock = mock
        self.engine = "arc-asr"
        self.modes: List[str] = []

    def listen(self, language, chunks, *, mock_text="", mode=""):
        b"".join(chunks)
        self.modes.append(mode)
        yield arc.Heard(text="crea l'unità 105", final=True, engine=self.engine)


@pytest.fixture()
def app_main(monkeypatch, node):
    import app.main as main_module

    def scope(_request):
        asking_as(server="http://node", bearer="the-persons-token", room=ROOM)
        return main_module.Scope(who=None, room=ROOM, server="http://node")

    def no_deposit(*a, **k):
        pytest.fail("a command's audio reached the room's deposit")

    monkeypatch.setattr(main_module, "_voice_scope", scope)
    monkeypatch.setattr(main_module, "_scope", scope)
    monkeypatch.setattr(main_module, "make_deposit_dictation", no_deposit)
    return main_module


def _listen(main_module, *, keep: bool, seconds: float = 0.5):
    from fastapi.testclient import TestClient
    client = TestClient(main_module.app)
    told: List[Dict[str, Any]] = []
    with client.websocket_connect("/v1/voce/ascolto") as socket:
        socket.send_json({"token": "", "language": "it", "room": ROOM,
                          "server": "http://node", "keep": keep,
                          "audio": {"encoding": "pcm16", "rate": 16000, "channels": 1}})
        socket.send_bytes(b"\x01\x00" * int(16000 * seconds))
        socket.send_json({"stop": True})
        while True:
            m = socket.receive_json()
            told.append(m)
            if m.get("type") in ("final", "error") or m.get("final"):
                break
    return client, told


@pytest.mark.parametrize("voice, mode", [
    ({"class": "C", "gpu": True}, "both"),
    ({"class": "A", "gpu": False}, "rec"),
    (None, "rec"),
])
def test_the_route_hands_the_engine_the_mode_of_the_card(app_main, monkeypatch, node,
                                                          voice, mode):
    node.voice = voice
    engine = Engine("auto")
    monkeypatch.setattr(app_main, "STREAMING", engine)
    _listen(app_main, keep=False)
    assert engine.modes == [mode]


def test_a_mode_set_by_hand_is_not_overridden_by_the_card(app_main, monkeypatch, node):
    engine = Engine("rec")
    monkeypatch.setattr(app_main, "STREAMING", engine)
    _listen(app_main, keep=False)
    assert engine.modes == [""]                     # the engine's own `rec`
    assert not any(s["url"].endswith("/v1/node") for s in node.seen)


# ── 3 · the archive: held in memory, filed with the outcome ────────────────

def test_with_the_archive_the_audio_is_held_and_filed_once_with_its_outcome(
        app_main, monkeypatch, node):
    import builtins

    monkeypatch.setattr(app_main, "STREAMING", Engine("rec"))
    real_open = builtins.open
    written: List[str] = []

    def watching_open(file, mode="r", *a, **k):
        if any(m in str(mode) for m in "wax+"):
            written.append(str(file))
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", watching_open)
    client, told = _listen(app_main, keep=True, seconds=1.0)
    monkeypatch.setattr(builtins, "open", real_open)
    assert written == [], "a command's audio touched the disk"
    [keeping] = [m for m in told if m.get("type") == "keeping"]
    assert told[-1]["text"] == "crea l'unità 105"
    assert carta.holding() == 1

    got = client.post("/v1/voce/archivio", json={
        "ref": keeping["ref"], "outcome": "corrected",
        "heard": "crea l'unità 105", "text": "crea l'unità 106",
        "phrase": "F01.create_unit.it.1", "path": "rules", "interpreter": "local",
        "proposals": ["p7"]})
    assert got.status_code == 200, got.text
    assert got.json() == {"ok": True, "kept": True, "id": "va_1",
                          "expires": "2028-06-30"}
    [up] = node.uploads
    assert up["url"] == f"http://node/v1/rooms/{ROOM}/voice-archive"
    assert up["bearer"] == "the-persons-token"
    assert up["media_type"] == "audio/wav"
    with wave.open(io.BytesIO(up["data"])) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert w.getnframes() == 16000
    meta = up["meta"]
    assert meta["mode"] == "command" and meta["outcome"] == "corrected"
    assert (meta["heard"], meta["text"]) == ("crea l'unità 105", "crea l'unità 106")
    assert meta["phrase"] == "F01.create_unit.it.1" and meta["path"] == "rules"
    assert meta["proposals"] == ["p7"] and meta["engine"] == "arc-asr"
    assert meta["language"] == "it" and meta["disclaimer_version"] == "2026-12-29"
    assert meta["seconds"] == 1.0
    assert "orcid" not in json.dumps(meta).lower()

    again = client.post("/v1/voce/archivio", json={"ref": keeping["ref"],
                                                   "outcome": "confirmed"})
    assert again.json()["kept"] is False and len(node.uploads) == 1
    assert carta.holding() == 0


def test_without_the_archive_nothing_is_held_as_on_28_december(app_main, monkeypatch,
                                                               node):
    node.voice = {"class": "A"}
    monkeypatch.setattr(app_main, "STREAMING", Engine("rec"))
    _client, told = _listen(app_main, keep=True)
    assert not any(m.get("type") == "keeping" for m in told)
    assert carta.holding() == 0 and node.uploads == []


def test_the_page_not_asking_to_keep_holds_nothing(app_main, monkeypatch, node):
    monkeypatch.setattr(app_main, "STREAMING", Engine("rec"))
    _client, told = _listen(app_main, keep=False)
    assert not any(m.get("type") == "keeping" for m in told)
    assert carta.holding() == 0


def test_the_node_refusing_the_deposit_keeps_nothing_and_says_it(app_main, monkeypatch,
                                                                 node):
    node.deposit_status = 403
    monkeypatch.setattr(app_main, "STREAMING", Engine("rec"))
    client, told = _listen(app_main, keep=True)
    ref = next(m["ref"] for m in told if m.get("type") == "keeping")
    got = client.post("/v1/voce/archivio", json={"ref": ref, "outcome": "cancelled"})
    assert got.status_code == 200
    assert got.json()["kept"] is False and "consent" in got.json()["why"]


def test_a_wrong_outcome_is_refused(app_main):
    from fastapi.testclient import TestClient
    got = TestClient(app_main.app).post("/v1/voce/archivio",
                                        json={"ref": "x", "outcome": "maybe"})
    assert got.status_code == 400


def test_a_held_audio_is_only_for_who_spoke_it_and_expires(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(carta, "NOW", lambda: now[0])
    ref, _held = carta.hold(who="0000-0001", server="http://node", room=ROOM,
                            rate=16000, channels=1, language="it")
    assert carta.take(ref, "0000-0002") is None
    now[0] += carta.HOLD_SECONDS + 1
    assert carta.take(ref, "0000-0001") is None
    assert carta.holding() == 0


def test_the_command_still_never_enters_the_rooms_deposit():
    # the two lives of 28 December stay: /v1/voce/registrazione refuses
    # mode=command (tests/test_le_risposte_di_ed_sulla_voce_vera.py)
    src = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    route = src.split('@v1.post("/voce/registrazione"')[1].split("@v1.")[0]
    assert '== "command"' in route and "status_code=400" in route


# ── 4 · the consent, on the node ───────────────────────────────────────────

def test_the_voice_card_carries_the_nodes_disclaimer_in_the_language_asked(app_main):
    from fastapi.testclient import TestClient
    client = TestClient(app_main.app)
    it = client.get("/v1/voce/nodo", params={"language": "it"}).json()
    en = client.get("/v1/voce/nodo", params={"language": "en"}).json()
    assert it["archive"]["disclaimer"]["text"] == NOTICE_IT
    assert en["archive"]["disclaimer"]["text"] == NOTICE_EN
    assert it["consent"] == {"consent": True, "default": True, "said": False,
                             "changeable": True, "disclaimer_version": ""}
    assert it["class"] == "C" and it["gpu"] is True


def test_the_consent_is_changed_on_the_node(app_main, node):
    from fastapi.testclient import TestClient
    got = TestClient(app_main.app).put("/v1/voce/consenso", json={"consent": False})
    assert got.status_code == 200, got.text
    assert got.json()["consent"] is False and node.consent is False
    [put] = [s for s in node.seen if s["method"] == "PUT"]
    assert put["url"] == "http://node/v1/me/voice-consent"
    assert put["body"] == {"consent": False, "disclaimer_version": "2026-12-29"}


def test_no_archive_no_consent_to_give(app_main, node):
    from fastapi.testclient import TestClient
    node.voice = {"class": "A"}
    client = TestClient(app_main.app)
    assert client.get("/v1/voce/nodo").json()["archive"] is None
    assert client.put("/v1/voce/consenso", json={"consent": True}).status_code == 409


def test_without_a_consent_route_the_default_is_the_consent(node):
    v = carta.voice_of({"voice": {"archive": {k: v for k, v in ARCHIVE.items()
                                              if k != "consent"}}})
    assert carta.consent(v) == {"consent": True, "default": True, "said": False,
                                "changeable": False}


# ── 5 · «understand this command»: two roads, one shape ────────────────────

def _as_node(body):
    """A node's «understand» that answers as `app/frasario.py` does."""
    return 200, voce.understand_here(body["text"], language=body.get("language", ""),
                                     active=body.get("active", ""),
                                     area=body.get("area", ""))


def test_the_card_announcing_the_step_sends_the_command_to_the_node(node, monkeypatch):
    monkeypatch.delenv("EM_STRATIFIELD_INTERPRETER", raising=False)
    node.voice = {"understand": "/v1/phrasebook/understand"}
    node.understand = _as_node
    told = voce.propose("crea l'unità 105 nell'area B", language="it", area="B")
    assert told["interpreter"] == "node"
    [asked] = [s for s in node.seen if s["url"].endswith("/understand")]
    assert asked["body"] == {"text": "crea l'unità 105 nell'area B", "language": "it",
                             "active": "", "area": "B", "room": ROOM}
    [p] = told["proposals"]
    assert p["tool"] == "create_unit" and p["arguments"]["number"] == 105
    mcp = [s["body"]["params"] for s in node.seen if s["url"].endswith("/v1/mcp")]
    assert mcp[0]["arguments"]["source"]["path"] == "rules"
    assert mcp[0]["arguments"]["source"]["phrase"] == told["phrase"] != ""


def test_the_same_proposal_on_either_road(node, monkeypatch):
    node.voice = {"understand": "/v1/phrasebook/understand"}
    node.understand = _as_node
    for road in ("node", "local"):
        monkeypatch.setenv("EM_STRATIFIELD_INTERPRETER", road)
        node.seen.clear()
        told = voce.propose("la 105 copre la 106", language="it")
        assert told["interpreter"] == road
        mcp = [s["body"]["params"] for s in node.seen if s["url"].endswith("/v1/mcp")]
        assert [(m["name"], m["arguments"]["unit"], m["arguments"]["other"])
                for m in mcp] == [("add_relation", "105", "106")], road
        assert any(s["url"].endswith("/understand") for s in node.seen) is (road == "node")


def test_without_the_step_on_the_card_the_command_is_read_here(node, monkeypatch):
    monkeypatch.delenv("EM_STRATIFIELD_INTERPRETER", raising=False)
    node.voice = {"class": "A"}
    told = voce.propose("crea l'unità 105", language="it")
    assert told["interpreter"] == "local"
    assert not any(s["url"].endswith("/understand") for s in node.seen)


def test_auto_falls_back_here_when_the_step_fails_and_says_it(node, monkeypatch, caplog):
    monkeypatch.delenv("EM_STRATIFIELD_INTERPRETER", raising=False)
    node.voice = {"understand": "/v1/phrasebook/understand"}
    node.understand = lambda body: (500, {"detail": "the model is down"})
    told = voce.propose("crea l'unità 105", language="it")
    assert told["interpreter"] == "local" and told["proposals"]
    assert "understand» failed" in caplog.text


def test_forced_node_has_no_fallback_and_finds_the_step_without_the_card(node,
                                                                         monkeypatch):
    monkeypatch.setenv("EM_STRATIFIELD_INTERPRETER", "node")
    node.voice = None                               # an old card: not announced
    with pytest.raises(nodo.NodeError, match="Not Found"):
        voce.propose("crea l'unità 105", language="it")
    node.understand = _as_node                      # the step, not yet announced
    assert voce.propose("crea l'unità 105", language="it")["interpreter"] == "node"


def test_a_wrong_road_is_refused():
    with pytest.raises(ValueError, match="not one of auto, node, local"):
        carta.interpreter_road({"EM_STRATIFIELD_INTERPRETER": "cloud"})
    assert carta.interpreter_road({}) == "auto"


def test_an_answer_without_calls_is_refused(node, monkeypatch):
    monkeypatch.setenv("EM_STRATIFIELD_INTERPRETER", "node")
    node.understand = lambda body: (200, {"path": "rules"})
    with pytest.raises(nodo.NodeError, match="without calls"):
        voce.propose("crea l'unità 105", language="it")


def test_the_contract_shape_is_the_shape_of_the_local_road():
    told = voce.understand_here("la 105 copre la 106 forse", language="it")
    assert set(told) >= {"text", "language", "path", "phrase", "score", "family",
                         "why", "calls", "held", "dropped", "answered_by", "call_ref"}
    for c in told["calls"]:
        assert set(c) == {"tool", "arguments", "by_phrase", "uncertain", "from_active"}
    doc = (ROOT / "docs" / "VOICE-ARCHIVE-CONTRACT.md").read_text(encoding="utf-8")
    for key in ("by_phrase", "uncertain", "from_active", "held", "dropped",
                "answered_by", "call_ref", "/v1/phrasebook/understand",
                "/v1/me/voice-consent", "/v1/rooms/{room}/voice-archive",
                "consent_default", "disclaimer", "gpu"):
        assert key in doc, key


# the 38 Italian commands read aloud on 28 December 2026

ROWS = json.loads((ROOT / "tests" / "dati" / "voci_vere_38_it.json")
                  .read_text(encoding="utf-8"))["rows"]


def _calls(told):
    return [(c["tool"], {k: v for k, v in c["arguments"].items() if k != "observations"})
            for c in told["calls"]] if told["path"] == "rules" else None


def _expected(row):
    return [(c["tool"], c["arguments"]) for c in row["expected"]]


@pytest.mark.parametrize("road", ["node", "local"])
def test_the_38_real_voices_give_36_right_on_either_road(node, monkeypatch, road):
    monkeypatch.setenv("EM_STRATIFIELD_INTERPRETER", road)
    node.understand = _as_node
    assert len(ROWS) == 38
    right = []
    for row in ROWS:
        told = voce.understand(row["heard"], language="it")
        assert told["interpreter"] == road
        right.append(_calls(told) == _expected(row))
    assert sum(right) >= 36, [r["id"] for r, ok in zip(ROWS, right) if not ok]
    # …and the same 36 on both roads
    assert sum(right) == sum(_calls(voce.understand_here(r["heard"], language="it"))
                             == _expected(r) for r in ROWS)


# ── 6 · the page ────────────────────────────────────────────────────────────

def test_the_strings_are_in_both_languages_and_the_disclaimer_is_not_ours():
    for key in ("v.kept", "v.settings", "v.consent", "v.consent_fixed",
                "v.consent_unknown", "v.notice", "v.disclaimer_title",
                "v.disclaimer_link", "v.disclaimer_ok", "v.disclaimer_no",
                "v.disclaimer_back"):
        assert HTML.count(f'"{key}":') == 2, key
    assert '"v.disclaimer_text"' not in HTML
    js = (ROOT / "web" / "voce.js").read_text(encoding="utf-8")
    assert "d.text" in js.split("function noticeView()")[1].split("function ")[0]


def _string(lang: str, key: str) -> str:
    found = re.findall(rf'^\s*"{re.escape(key)}": "(.*)",$', HTML, re.M)
    return found[0 if lang == "en" else 1]


PAGE = """<!doctype html><meta charset="utf-8"><div id="voce"></div>
<script>
  const STR = %(strings)s;
  window.SENT = [];
  // the node's streaming route, faked: «keeping» when asked to keep, then the
  // final at Stop
  window.WebSocket = class {
    constructor(url) { this.url = url; this.readyState = 0;
      setTimeout(() => { this.readyState = 1; this.onopen && this.onopen(); }, 0); }
    send(data) {
      if (typeof data !== "string") return;
      const m = JSON.parse(data); window.SENT.push(m);
      const say = (o) => setTimeout(() => this.onmessage && this.onmessage({ data: JSON.stringify(o) }), 0);
      if (m.token !== undefined && m.keep) say({ type: "keeping", ref: "cmd_1" });
      if (m.stop) say({ type: "final", final: true, text: "crea l'unità 105", engine: "arc-asr" });
    }
    close() { this.readyState = 3; }
  };
  window.SG = {
    locale: "%(lang)s", node: ".", where: () => ({ room: "saggio-b", server: "http://node" }),
    t: (k, v) => (STR[k] || k).replace(/\\{(\\w+)\\}/g, (_, n) => (v || {})[n]),
    request: (path, init) => fetch(path, init),
  };
</script>
<script type="module">
  import { mount } from "./voce.js";
  window.VOCE = mount({ host: document.getElementById("voce") });
</script>"""


@pytest.mark.parametrize("lang", ["en", "it"])
def test_the_page_shows_the_nodes_notice_keeps_and_files_the_outcome(served, lang):
    from playwright.sync_api import sync_playwright
    from tests.test_la_cache_e_sempre_fresca import _chrome, _until

    keys = ("v.kept", "v.settings", "v.consent", "v.notice", "v.disclaimer_title",
            "v.disclaimer_ok", "v.disclaimer_no", "v.start", "v.stop",
            "v.confirm_text", "v.confirm", "v.again")
    strings = {k: _string(lang, k) for k in keys}
    notice = NOTICE_IT if lang == "it" else NOTICE_EN
    state = {"consent": True}
    filed: List[Dict[str, Any]] = []
    consents: List[Any] = []

    def fulfil(route, body):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    def card(route):
        fulfil(route, {"class": "C", "gpu": True, "mode": "both", "interpreter": "local",
                       "archive": {"on": True, "disclaimer": {"version": "2026-12-29",
                                                              "text": notice, "url": ""}},
                       "consent": {"consent": state["consent"], "changeable": True}})

    def consent(route):
        state["consent"] = json.loads(route.request.post_data)["consent"]
        consents.append(state["consent"])
        fulfil(route, {"consent": state["consent"], "changeable": True})

    with sync_playwright() as p:
        browser = _chrome(p)
        page = browser.new_context(service_workers="block").new_page()
        page.add_init_script("localStorage.setItem('stratifield:voce.mode.v1', 'command')")
        page.route("**/__voce.html", lambda r: r.fulfill(
            status=200, content_type="text/html",
            body=PAGE % {"strings": json.dumps(strings), "lang": lang}))
        page.route("**/health", lambda r: fulfil(r, {"voice": {
            "stream": {"available": True, "mock": False, "engine": "arc-asr"},
            "offline": {"available": False}}}))
        page.route("**/v1/room/places", lambda r: fulfil(r, {"places": []}))
        page.route("**/v1/voce/nodo*", card)
        page.route("**/v1/voce/consenso", consent)
        page.route("**/v1/voce/proponi", lambda r: fulfil(r, {
            "text": "crea l'unità 106", "path": "rules", "phrase": "F01.create_unit.it.1",
            "interpreter": "local",
            "proposals": [{"id": "p1", "tool": "create_unit", "readback": "US 106",
                           "arguments": {"kind": "US", "number": 106}}]}))
        page.route("**/v1/voce/proposte/p1", lambda r: fulfil(r, {"ok": True}))
        page.route("**/v1/voce/archivio", lambda r: (
            filed.append(json.loads(r.request.post_data)),
            fulfil(r, {"ok": True, "kept": True})))
        page.goto(served + "__voce.html")

        # the first use: the node's notice, before any listening
        _until(page, "() => { const b = document.getElementById('voce-start');"
                     " return b && !b.disabled; }")
        assert page.locator("#voce-settings summary").inner_text() == strings["v.settings"]
        page.click("#voce-start")
        _until(page, "() => Boolean(document.getElementById('voce-disclaimer'))")
        assert page.locator(".voce-disclaimer-text").inner_text() == notice
        assert page.evaluate("window.SENT.length") == 0
        page.click("#voce-notice-ok")

        # listening, kept: the discreet sign
        _until(page, "() => Boolean(document.getElementById('voce-kept'))")
        assert page.locator("#voce-kept").inner_text() == strings["v.kept"]
        assert page.evaluate("window.SENT[0].keep") is True
        assert page.locator("#voce-kept").count() == 1
        page.click("#voce-stop")
        _until(page, "() => Boolean(document.getElementById('voce-text'))")
        page.fill("#voce-text", "crea l'unità 106")
        page.click("#voce-confirm-text")
        _until(page, "() => Boolean(document.getElementById('voce-confirm'))")
        page.click("#voce-confirm")
        _until(page, "() => Boolean(document.getElementById('voce-outcome'))")
        for _ in range(50):
            if filed:
                break
            page.wait_for_timeout(50)
        assert filed == [{"ref": "cmd_1", "outcome": "corrected",
                          "heard": "crea l'unità 105", "text": "crea l'unità 106",
                          "phrase": "F01.create_unit.it.1", "path": "rules",
                          "interpreter": "local", "proposals": ["p1"]}]

        # the consent taken back in the settings: the next command is not kept
        page.click("#voce-next")
        page.click("#voce-settings summary")
        page.uncheck("#voce-consent")
        _until(page, "() => document.getElementById('voce-consent')"
                     " && !document.getElementById('voce-consent').checked")
        assert consents == [False]
        sent = page.evaluate("window.SENT.length")
        page.click("#voce-start")              # the notice is not shown again
        _until(page, "() => Boolean(document.getElementById('voce-stop'))")
        _until(page, f"() => window.SENT.length > {sent}")
        assert page.locator("#voce-disclaimer").count() == 0
        assert page.evaluate("window.SENT[window.SENT.length - 1].keep") is False
        assert page.locator("#voce-kept").count() == 0
        browser.close()


def test_the_page_on_a_node_of_yesterday_shows_no_notice_and_keeps_nothing(served):
    from playwright.sync_api import sync_playwright
    from tests.test_la_cache_e_sempre_fresca import _chrome, _until

    strings = {k: _string("en", k) for k in ("v.start", "v.stop")}

    def fulfil(route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    with sync_playwright() as p:
        browser = _chrome(p)
        page = browser.new_context(service_workers="block").new_page()
        page.route("**/__voce.html", lambda r: r.fulfill(
            status=200, content_type="text/html",
            body=PAGE % {"strings": json.dumps(strings), "lang": "en"}))
        page.route("**/health", lambda r: fulfil(r, {"voice": {
            "stream": {"available": True, "mock": False}, "offline": {}}}))
        page.route("**/v1/room/places", lambda r: fulfil(r, {"places": []}))
        page.route("**/v1/voce/nodo*", lambda r: fulfil(r, {
            "class": "", "gpu": None, "archive": None, "consent": None}))
        page.goto(served + "__voce.html")
        _until(page, "() => { const b = document.getElementById('voce-start');"
                     " return b && !b.disabled; }")
        assert page.locator("#voce-settings").count() == 0
        page.click("#voce-start")
        _until(page, "() => Boolean(document.getElementById('voce-stop'))")
        assert page.locator("#voce-disclaimer").count() == 0
        _until(page, "() => window.SENT.length > 0")
        assert page.evaluate("window.SENT[0].keep") is False
        browser.close()
