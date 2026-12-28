"""Le risposte di E.D. sulla voce vera (MICRO, 28 dicembre 2026, sera).

1. Two lives for the audio: a command's audio is a passing copy and is NEVER
   written (no file, no bucket, no record); the diary lives in the node's
   bucket, and ARC's copy is deleted once its job is over.
2. Two switches for the fakes: `EM_STRATIFIELD_ARC_STREAM_MOCK` and
   `EM_STRATIFIELD_ARC_OFFLINE_MOCK`, with `EM_STRATIFIELD_ARC_MOCK` as the
   shortcut for both; the page says in orange which one is fake.
"""

from __future__ import annotations

import pathlib
import re
import sys
from typing import Any, Dict, List

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import arc                                             # noqa: E402

STREAM = "ws://arc:8020/ws"
OFFLINE = "http://arc:5011"


# ── 1 · two switches for the fakes ─────────────────────────────────────────

def _engines(**env: str):
    base = {"EM_STRATIFIELD_ARC_STREAM_URL": STREAM,
            "EM_STRATIFIELD_ARC_OFFLINE_URL": OFFLINE}
    base.update({f"EM_STRATIFIELD_{k}": v for k, v in env.items()})
    return arc.streaming_from_env(base), arc.offline_from_env(base)


@pytest.mark.parametrize("env, stream_fake, offline_fake", [
    ({}, False, False),
    ({"ARC_MOCK": "1"}, True, True),                     # the shortcut: both
    ({"ARC_STREAM_MOCK": "1"}, True, False),
    ({"ARC_OFFLINE_MOCK": "1"}, False, True),            # the Mac: real stream
    ({"ARC_MOCK": "1", "ARC_STREAM_MOCK": "0"}, False, True),
    ({"ARC_MOCK": "1", "ARC_OFFLINE_MOCK": "false"}, True, False),
    ({"ARC_MOCK": "0", "ARC_OFFLINE_MOCK": "yes"}, False, True),
])
def test_each_engine_has_its_own_switch_and_the_old_one_turns_both_on(
        env, stream_fake, offline_fake):
    streaming, offline = _engines(**env)
    assert streaming.mock is stream_fake
    assert offline.mock is offline_fake


def test_a_real_stream_beside_a_fake_offline_carries_the_token_only_to_the_real_one():
    streaming, offline = _engines(ARC_OFFLINE_MOCK="1", ARC_TOKEN="node-secret")
    assert not streaming.mock and streaming._token == "node-secret"
    assert "node-secret" not in streaming.describe()
    assert offline.mock and "FAKE" in offline.describe()
    assert "FAKE" not in streaming.describe()


def test_health_says_which_of_the_two_is_fake():
    from app.speech import describe_voice
    streaming, offline = _engines(ARC_OFFLINE_MOCK="1")
    told = describe_voice(streaming, offline)
    assert told["stream"]["mock"] is False and told["offline"]["mock"] is True


def test_the_page_says_in_orange_which_engine_is_fake_in_both_languages():
    js = (ROOT / "web" / "voce.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "voce.css").read_text(encoding="utf-8")
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "function fakeLine()" in js and "fakeLine()" in js.split("function paint()")[1]
    assert re.search(r"\.voce-fake\s*\{[^}]*--sg-warn", css)
    for key in ("v.fakes", "v.fakes_both", "v.fake_stream", "v.fake_offline", "d.mock"):
        assert html.count(f'"{key}":') == 2, key           # STRINGS.en and .it


# ── 2 · the diary: ARC's copy is deleted once the job is over ──────────────

def _offline(statuses: List[str], calls: List[Dict[str, Any]], *,
             delete_fails: bool = False, timeout: float = 120.0):
    answers = iter(statuses)

    def http(method, url, *, timeout, raw=False, files=None, fields=None):
        calls.append({"method": method, "url": url})
        if raw:
            return b"OggS", "audio/webm"
        if url.endswith("/upload_audio"):
            return {"id": 9, "transcription_status": "NOT_TRANSCRIBED"}
        if "/transcribe/" in url:
            return {"message": "ok"}
        if method == "DELETE":
            if delete_fails:
                raise arc.ArcError("the offline engine answered HTTP 403")
            return {"message": "ASR result with id 9 has been deleted"}
        status = next(answers)
        told: Dict[str, Any] = {"id": 9, "transcription_status": status}
        if status == "TRANSCRIBED":
            told["transcript"] = [{"start": 0.0, "end": 1.0, "text": " US 105."}]
        return told

    return arc.ArcOffline(OFFLINE, http=http, sleep=lambda s: None, timeout=timeout,
                          poll=2)


def test_after_transcribed_the_node_deletes_arcs_copy():
    calls: List[Dict[str, Any]] = []
    heard = _offline(["IN_PROGRESS", "TRANSCRIBED"], calls).transcribe_url(
        "http://node/bytes?pass=emr_x", language="it")
    assert heard.text == "US 105."
    assert calls[-1] == {"method": "DELETE", "url": f"{OFFLINE}/asr_results/9"}
    assert sum(c["method"] == "DELETE" for c in calls) == 1


def test_after_failed_the_copy_is_deleted_too_and_the_failure_is_still_said():
    calls: List[Dict[str, Any]] = []
    with pytest.raises(arc.ArcError, match="could not transcribe"):
        _offline(["FAILED"], calls).transcribe_url("http://node/a")
    assert calls[-1]["method"] == "DELETE"


def test_a_job_still_running_is_not_deleted_under_the_worker(caplog):
    calls: List[Dict[str, Any]] = []
    with pytest.raises(arc.ArcError, match="not finished"):
        _offline(["IN_PROGRESS"] * 5, calls, timeout=4).transcribe_url("http://node/a")
    assert not any(c["method"] == "DELETE" for c in calls)
    assert "left behind (job 9" in caplog.text


def test_a_delete_that_does_not_go_through_never_costs_the_transcript(caplog):
    calls: List[Dict[str, Any]] = []
    heard = _offline(["TRANSCRIBED"], calls, delete_fails=True).transcribe_url(
        "http://node/a")
    assert heard.text == "US 105."
    assert "not deleted (job 9)" in caplog.text


def test_the_fake_offline_engine_is_never_sent_a_delete():
    seen: List[Any] = []
    engine = arc.ArcOffline("http://fake/transcribe", mock=True,
                            post=lambda url, body, timeout: seen.append(body) or
                            {"text": "US 1", "segments": [], "mock": True},
                            http=lambda *a, **k: pytest.fail("the fake has no DELETE"))
    assert engine.transcribe_url("http://node/a", mock_text="US 1").text == "US 1"


# ── 3 · a command's audio is never written ─────────────────────────────────

class _NoStore:
    """A pantry that fails the test if anything is put in it."""

    def put(self, *a, **k):
        pytest.fail("a command's audio reached the pantry")

    def __getattr__(self, name):
        pytest.fail(f"a command's audio touched the pantry ({name})")


class _Writer:
    def has_node(self, _id):
        return True

    def __getattr__(self, name):
        pytest.fail(f"a command's audio touched the graph ({name})")


def test_the_deposit_tool_refuses_a_commands_audio_before_touching_anything():
    from app.tools import make_deposit_dictation
    tool = make_deposit_dictation(_Writer(), _NoStore())
    told = tool.handler({"audio": b"RIFF....WAVEfmt ", "mode": "command",
                         "us": "105"}, "0000-0002-1825-0097")
    assert not told.ok and told.data["reason"] == "command-audio-not-kept"
    for spelled in ("Command", " COMMAND "):
        assert not tool.handler({"audio": b"x", "mode": spelled}, None).ok


@pytest.fixture()
def guarded(monkeypatch):
    """The app, with a pantry and a deposit that fail the test when touched."""
    import app.main as main_module

    def scope(_request):
        return main_module.Scope(who="0000-0002-1825-0097", writer=_Writer(),
                                 room="scavo-b", server="http://node")

    def no_deposit(*a, **k):
        pytest.fail("a command's audio reached the deposit")

    monkeypatch.setattr(main_module, "_voice_scope", scope)
    monkeypatch.setattr(main_module, "STORE", _NoStore())
    monkeypatch.setattr(main_module, "make_deposit_dictation", no_deposit)
    return main_module


def test_the_route_refuses_a_commands_audio_and_writes_nothing(guarded):
    from fastapi.testclient import TestClient
    client = TestClient(guarded.app)
    got = client.post("/v1/voce/registrazione", data={"mode": "command"},
                      files={"audio": ("command.webm", b"\x1aE\xdf\xa3webm", "audio/webm")})
    assert got.status_code == 400
    assert "non si conserva" in got.json()["detail"]


def test_listening_to_a_command_writes_nothing_anywhere(guarded, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    import builtins

    class Engine:
        mock = False
        engine = "arc-streaming"

        def listen(self, language, chunks, *, mock_text=""):
            b"".join(chunks)
            yield arc.Heard(text="Crea US 105", final=True, engine=self.engine)

    real_open = builtins.open
    written: List[str] = []

    def watching_open(file, mode="r", *a, **k):
        if any(m in str(mode) for m in "wax+"):
            written.append(str(file))
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(guarded, "STREAMING", Engine())
    client = TestClient(guarded.app)
    monkeypatch.setattr(builtins, "open", watching_open)
    with client.websocket_connect("/v1/voce/ascolto") as socket:
        socket.send_json({"token": "", "language": "it",
                          "audio": {"encoding": "pcm16", "rate": 16000, "channels": 1}})
        socket.send_bytes(b"\x01\x00" * 1600)
        socket.send_json({"stop": True})
        final = socket.receive_json()
    monkeypatch.setattr(builtins, "open", real_open)
    assert final["text"] == "Crea US 105"
    assert written == []


def test_the_page_has_no_recorder_and_no_deposit_for_a_command():
    js = (ROOT / "web" / "voce.js").read_text(encoding="utf-8")
    command = js.split("async function startListening()")[1].split(
        "// ── IL DIARIO")[0]
    assert "MediaRecorder" not in command
    assert "/v1/voce/registrazione" not in command
    assert "command.webm" not in js and "depositCommand" not in js
    assert 'form.append("mode", "command")' not in js
    # the diary keeps its own recorder, and declares itself
    assert 'form.append("mode", "diary")' in js
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert '"v.audio_linked"' not in html
