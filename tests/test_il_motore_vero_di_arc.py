"""StratiField speaks to ARC's REAL engines (MICRO, 28 December 2026).

ARC published its two speech services on 23 December
(`StratiGraph-ECCCH/stratigraph-asr`). What this file holds down:

1. the streaming engine's replies, as `streaming-asr/USAGE.md` §2.3–2.4 prints
   them, become our `Heard` — `final` is `is_final`, `segments` are `words`;
2. the start messages are the documented ones, the LANGUAGE is always said
   (the engine's default is Greek), and the token rides in the address;
3. a command is heard in the mode the node chose: `rec` (the default, measured
   on CPU), `stream`, or `both`;
4. the phone's PCM at 44.1/48 kHz is turned into 16 kHz mono by the node, and
   the route does it before the engine sees a byte;
5. the offline engine is given the BYTES (upload, transcribe, ask until
   TRANSCRIBED) behind the same `transcribe_url` the diary already calls;
6. the fake of the dev stack still works, for every other test.

No test here talks to the real engine: the fixtures are ARC's own examples.
"""

from __future__ import annotations

import array
import base64
import json
import math
import pathlib
import sys
from typing import Any, Dict, List

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import arc, pcm                                       # noqa: E402

# ── ARC's own examples, from streaming-asr/USAGE.md (28 December 2026) ──────

USAGE_PARTIAL = """
{"type": "transcript", "text": "Διανύουμε την", "is_final": false,
 "transcription": "Διανύουμε την",
 "words": [{"start_time": 0.75, "end_time": 1.75, "word": "Διανύουμε", "confidence": 0.981},
           {"start_time": 1.75, "end_time": 1.89, "word": "την", "confidence": 0.964}]}
"""

USAGE_FINAL = """
{"type": "transcript", "text": "Διανύουμε την τελευταία και πιο ευαίσθητη φάση … η συντριπτική...",
 "is_final": true,
 "transcription": "Διανύουμε την τελευταία και πιο ευαίσθητη φάση … η συντριπτική...",
 "words": [{"start_time": 0.75, "end_time": 1.75, "word": "Διανύουμε", "confidence": 0.981},
           "… 144 entries in all, one per word"]}
"""

USAGE_REC = """
{"transcription": "Διανύουμε την τελευταία και πιο ευαίσθητη φάση του πολέμου με τον κορονοϊό. Ξέρω ότι υπάρχει μεγάλη κούραση. …",
 "words": [{"start_time": 1.06, "end_time": 1.74, "word": "Διανύουμε", "confidence": 0.948},
           {"start_time": 1.74, "end_time": 1.88, "word": "την", "confidence": 0.9995},
           {"start_time": 1.88, "end_time": 2.4, "word": "τελευταία", "confidence": 0.9998},
           "… 145 entries in all, one per word"]}
"""


# ── 1 · the replies in our shape ────────────────────────────────────────────

def test_a_streaming_partial_of_usage_md_is_a_partial():
    heard = arc.read_message(USAGE_PARTIAL, language="el")
    assert heard is not None and heard.final is False
    assert heard.text == "Διανύουμε την"
    assert heard.segments == [{"start": 0.75, "end": 1.75, "text": "Διανύουμε"},
                              {"start": 1.75, "end": 1.89, "text": "την"}]
    assert heard.as_dict() == {"type": "partial", "text": "Διανύουμε την"}


def test_the_streaming_final_of_usage_md_is_the_final_and_skips_what_is_not_a_word():
    heard = arc.read_message(USAGE_FINAL, engine="arc-streaming", language="el")
    assert heard.final is True
    assert heard.text.startswith("Διανύουμε την τελευταία")
    assert heard.segments == [{"start": 0.75, "end": 1.75, "text": "Διανύουμε"}]
    told = heard.as_dict()
    assert told["type"] == "final" and told["engine"] == "arc-streaming"
    assert told["mock"] is False and told["language"] == "el"


def test_the_batch_reply_of_usage_md_has_no_type_and_is_always_final():
    heard = arc.read_rec(USAGE_REC, language="el")
    assert heard.final and heard.text.startswith("Διανύουμε την τελευταία")
    assert [s["text"] for s in heard.segments] == ["Διανύουμε", "την", "τελευταία"]
    assert heard.segments[2] == {"start": 1.88, "end": 2.4, "text": "τελευταία"}


def test_an_empty_batch_reply_is_an_empty_text_not_an_error():
    # §2.6: past 30 s per model call «the reply comes back empty, with no error»
    assert arc.read_rec('{"transcription": "", "words": []}').text == ""
    with pytest.raises(arc.ArcError):
        arc.read_rec("not json")


def test_the_join_of_the_engine_is_undone_and_nothing_else():
    # what the engine returned on the field Mac, 28 December 2026
    assert arc.tidy("L 'unità 2301 copre l 'unità 2302") == "L'unità 2301 copre l'unità 2302"
    assert arc.tidy("di 42 ,35 metri, Munsell 7 .5 YR") == "di 42,35 metri, Munsell 7.5 YR"
    assert arc.tidy("numero, 20, 41") == "numero, 20, 41"      # heard that way


# ── 2 · the start messages ──────────────────────────────────────────────────

def test_the_start_messages_are_the_documented_ones_and_always_say_the_language():
    assert arc.stream_start("it") == {"command": "start", "type": "stream",
                                      "model": "generic", "language": "it",
                                      "return_full": True, "return_word_list": True}
    assert arc.stream_start("")["language"] == arc.DEFAULT_LANGUAGE == "it"
    rec = arc.rec_start("", b"\x01\x00\x02\x00")
    assert rec["type"] == "rec" and rec["language"] == "it"
    assert base64.b64decode(rec["audio_data"]) == b"\x01\x00\x02\x00"
    assert arc.STOP == {"command": "stop"}


def test_the_token_rides_in_the_address_and_never_in_the_description():
    assert arc.with_token("ws://h:8020/ws", "s3cr3t") == "ws://h:8020/ws?token=s3cr3t"
    assert arc.with_token("ws://h/ws?x=1", "a b") == "ws://h/ws?x=1&token=a%20b"
    engine = arc.ArcStreaming("ws://h:8020/ws", token="s3cr3t")
    assert "s3cr3t" not in engine.describe() and "rec" in engine.describe()


def test_the_pieces_are_100_ms():
    assert [len(p) for p in arc.pieces([b"x" * 5000, b"y" * 3000])] == [3200, 3200, 1600]


# ── 3 · the three modes, against a socket that answers like ARC ─────────────

class Socket:
    def __init__(self, replies: List[Any]) -> None:
        self.url = ""
        self.sent: List[Any] = []
        self.replies = list(replies)
        self.closed = False

    def send(self, message):
        if self.closed:
            raise ConnectionError("closed")
        self.sent.append(message)

    def recv(self, timeout=None):
        if self.replies:
            nxt = self.replies[0]
            if callable(nxt):               # wait for a condition, like a real socket
                if not nxt(self):
                    import time
                    time.sleep(0.01)
                    return self.recv(timeout)
                self.replies.pop(0)
                return self.recv(timeout)
            return self.replies.pop(0)
        raise EOFError

    def close(self):
        self.closed = True


def _connector(sockets: List[Socket]):
    def connect(url, open_timeout=None, max_size=None):
        socket = sockets.pop(0)
        socket.url = url
        return socket
    return connect


def test_rec_sends_the_whole_audio_once_with_the_language_and_the_token():
    socket = Socket([USAGE_REC])
    engine = arc.ArcStreaming("ws://arc:8020/ws", token="tk", mode="rec",
                              engine="arc-streaming", connect=_connector([socket]))
    heard = list(engine.listen("el", [b"\x00\x01" * 800, b"\x02\x03" * 800]))
    assert [h.final for h in heard] == [True]
    assert socket.url == "ws://arc:8020/ws?token=tk"
    [start] = socket.sent
    start = json.loads(start)
    assert start["type"] == "rec" and start["language"] == "el"
    assert len(base64.b64decode(start["audio_data"])) == 3200
    assert heard[0].engine == "arc-streaming" and heard[0].language == "el"


def test_rec_with_no_audio_asks_nothing():
    engine = arc.ArcStreaming("ws://arc/ws", mode="rec", connect=_connector([]))
    [heard] = list(engine.listen("it", []))
    assert heard.final and heard.text == ""


def test_stream_sends_pieces_then_stop_and_ends_on_is_final():
    stopped = lambda s: json.dumps(arc.STOP) in s.sent        # noqa: E731
    socket = Socket([USAGE_PARTIAL, USAGE_PARTIAL, stopped, USAGE_FINAL])
    engine = arc.ArcStreaming("ws://arc/ws", mode="stream", connect=_connector([socket]))
    heard = list(engine.listen("el", [b"\x00" * 6400]))
    # the same partial twice is shown once
    assert [h.final for h in heard] == [False, True]
    assert json.loads(socket.sent[0]) == arc.stream_start("el")
    assert [len(m) for m in socket.sent[1:3]] == [3200, 3200]
    assert json.loads(socket.sent[-1]) == arc.STOP


def test_both_captions_from_the_stream_and_takes_the_text_from_rec():
    stream = Socket([USAGE_PARTIAL, lambda s: s.closed])
    rec = Socket(['{"transcription": "L \'unità 2301 copre l \'unità 2302", "words": []}'])
    engine = arc.ArcStreaming("ws://arc/ws", mode="both", connect=_connector([stream, rec]))
    heard = list(engine.listen("it", [b"\x00" * 3200]))
    assert [h.final for h in heard] == [False, True]
    assert heard[-1].text == "L'unità 2301 copre l'unità 2302"
    # the stream is dropped at the stop, never told to stop: on a CPU it would
    # keep the engine busy while the recording waits
    assert json.dumps(arc.STOP) not in stream.sent and stream.closed
    assert json.loads(rec.sent[0])["type"] == "rec"


def test_an_unknown_mode_refuses_at_construction():
    with pytest.raises(ValueError):
        arc.ArcStreaming("ws://arc/ws", mode="whisper")


def test_the_node_reads_token_and_mode_from_its_environment():
    engine = arc.streaming_from_env({"EM_STRATIFIELD_ARC_STREAM_URL": "ws://arc:8020/ws",
                                     "EM_STRATIFIELD_ARC_TOKEN": "tk",
                                     "EM_STRATIFIELD_ARC_COMMAND_MODE": "both"})
    assert engine.mode == "both" and engine._token == "tk" and not engine.mock
    assert arc.streaming_from_env({"EM_STRATIFIELD_ARC_STREAM_URL": "ws://x/ws"}).mode == "rec"


def test_the_fake_still_gets_its_own_opening_and_no_token():
    socket = Socket(['{"type": "final", "text": "US 105", "mock": true}'])
    engine = arc.ArcStreaming("ws://mock/stream", mock=True, token="tk",
                              connect=_connector([socket]))
    [heard] = list(engine.listen("it", [], mock_text="US 105"))
    assert heard.mock and heard.text == "US 105"
    assert socket.url == "ws://mock/stream"
    assert json.loads(socket.sent[0]) == {"language": "it", "text": "US 105"}


# ── 4 · the phone's audio, converted by the node ────────────────────────────

def _tone(rate: int, seconds: float, channels: int = 1) -> bytes:
    n = int(rate * seconds)
    out = array.array("h")
    for i in range(n):
        v = int(8000 * math.sin(2 * math.pi * 440 * i / rate))
        out.extend([v] * channels)
    return out.tobytes()


def test_48_khz_becomes_16_khz_in_chunks_without_losing_time():
    raw = _tone(48000, 1.0)
    converted = b"".join(pcm.to_target((raw[i:i + 9601] for i in range(0, len(raw), 9601)),
                                       48000))
    samples = len(converted) // 2
    assert abs(samples - 16000) < 20


def test_44_1_khz_stereo_becomes_16_khz_mono():
    converted = pcm.Resampler(44100, 2).feed(_tone(44100, 0.5, channels=2))
    assert abs(len(converted) // 2 - 8000) < 20
    peak = max(abs(v) for v in array.array("h", converted))
    assert 7000 < peak <= 8100                   # the tone survives the filter


def test_16_khz_mono_passes_untouched_and_a_strange_rate_is_refused():
    raw = _tone(16000, 0.1)
    assert pcm.Resampler(16000).feed(raw) == raw
    with pytest.raises(ValueError):
        pcm.Resampler(4000)


def test_the_route_converts_the_phones_audio_before_the_engine_hears_it(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main_module

    got: Dict[str, Any] = {}

    class Engine:
        mock = False
        engine = "arc-streaming"

        def listen(self, language, chunks, *, mock_text=""):
            got["language"] = language
            got["audio"] = b"".join(chunks)
            got["mock_text"] = mock_text
            yield arc.Heard(text="US 105", final=True, engine=self.engine)

    monkeypatch.setattr(main_module, "STREAMING", Engine())
    client = TestClient(main_module.app)
    raw = _tone(48000, 0.5)
    with client.websocket_connect("/v1/voce/ascolto") as socket:
        socket.send_json({"token": "", "language": "it", "mock_text": "ignored",
                          "audio": {"encoding": "pcm16", "rate": 48000, "channels": 1}})
        for i in range(0, len(raw), 4800):
            socket.send_bytes(raw[i:i + 4800])
        socket.send_json({"stop": True})
        final = socket.receive_json()
    assert final["type"] == "final" and final["text"] == "US 105"
    assert abs(len(got["audio"]) // 2 - 8000) < 20       # 0.5 s at 16 kHz
    assert got["mock_text"] == ""                          # never to a real engine


def test_the_route_refuses_audio_it_cannot_read(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main_module

    monkeypatch.setattr(main_module, "STREAMING", type("E", (), {"mock": False})())
    client = TestClient(main_module.app)
    with client.websocket_connect("/v1/voce/ascolto") as socket:
        socket.send_json({"token": "", "audio": {"encoding": "opus", "rate": 48000}})
        told = socket.receive_json()
    assert told["type"] == "error" and "PCM16" in told["message"]


# ── 5 · the offline engine: upload, transcribe, ask ─────────────────────────

def test_the_real_offline_engine_is_given_the_bytes_and_asked_until_transcribed():
    calls: List[Dict[str, Any]] = []
    answers = iter([{"transcription_status": "IN_PROGRESS"},
                    {"id": 7, "transcription_status": "TRANSCRIBED", "transcript": [
                        {"start": 0.5, "end": 2.0, "text": " L 'unità 2301 copre la 2302.",
                         "speaker": None, "words": [{"word": "L", "start": 0.5}]},
                        {"start": 2.0, "end": 3.1, "text": " Spessore 42 ,35 metri.",
                         "speaker": None}]}])

    def http(method, url, *, timeout, raw=False, files=None, fields=None):
        calls.append({"method": method, "url": url, "raw": raw, "files": files,
                      "fields": fields})
        if raw:
            return b"OggS-audio-bytes", "audio/webm;codecs=opus"
        if url.endswith("/upload_audio"):
            return {"id": 7, "transcription_status": "NOT_TRANSCRIBED"}
        if "/transcribe/" in url:
            return {"message": "Transcription requested for AsrResult with ID 7"}
        return next(answers)

    engine = arc.ArcOffline("http://arc:5011/", engine="arc-offline", http=http,
                            sleep=lambda s: None)
    heard = engine.transcribe_url("http://node/bytes?pass=emr_x", language="it")
    assert [c["method"] for c in calls] == ["GET", "POST", "POST", "GET", "GET", "DELETE"]
    assert calls[0]["url"] == "http://node/bytes?pass=emr_x" and calls[0]["raw"]
    upload = calls[1]
    assert upload["url"] == "http://arc:5011/upload_audio"
    [(name, content, media_type)] = upload["files"].values()
    assert name.startswith("stratifield-") and name.endswith(".webm")
    assert content == b"OggS-audio-bytes" and upload["fields"] == {"path": "/"}
    assert calls[2]["url"] == "http://arc:5011/transcribe/7?language=it"
    assert calls[3]["url"] == "http://arc:5011/asr_results/7"
    assert heard.final and heard.language == "it" and heard.engine == "arc-offline"
    assert heard.text == "L'unità 2301 copre la 2302. Spessore 42,35 metri."
    assert heard.segments == [{"start": 0.5, "end": 2.0, "text": "L'unità 2301 copre la 2302."},
                              {"start": 2.0, "end": 3.1, "text": "Spessore 42,35 metri."}]


def test_a_failed_or_endless_offline_job_says_so():
    def failing(method, url, *, timeout, raw=False, files=None, fields=None):
        if raw:
            return b"x", "audio/webm"
        if url.endswith("/upload_audio"):
            return {"id": 3}
        return {"transcription_status": "FAILED"}

    with pytest.raises(arc.ArcError, match="could not transcribe"):
        arc.ArcOffline("http://arc", http=failing, sleep=lambda s: None).transcribe_url("http://n/a")

    def slow(method, url, *, timeout, raw=False, files=None, fields=None):
        if raw:
            return b"x", "audio/webm"
        if url.endswith("/upload_audio"):
            return {"id": 3}
        return {"transcription_status": "IN_PROGRESS"}

    with pytest.raises(arc.ArcError, match="not finished"):
        arc.ArcOffline("http://arc", http=slow, timeout=4, poll=2,
                       sleep=lambda s: None).transcribe_url("http://n/a")
