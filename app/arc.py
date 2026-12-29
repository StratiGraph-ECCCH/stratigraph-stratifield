"""ARC's two speech engines — the ONE module that knows their format.

Decided at the T7.3 meeting of 15 December 2026: ARC gives the ASR back ends,
**streaming** (WebSocket) and **offline** (REST), two separate services, two
Docker images, both Whisper. StratiField does the user experience; what was said
is interpreted by the node. **Everything that depends on the shape of ARC's
messages is in this file and nowhere else**: `app/speech.py` does not know it,
and neither does the page.

THE REAL CONTRACT (28 December 2026). ARC published both services on 23
December (`StratiGraph-ECCCH/stratigraph-asr`):

* streaming — `streaming-asr/USAGE.md` §2.2–2.6. One address,
  `ws://HOST:PORT/ws?token=…`; the first message picks the mode: `"stream"`
  (PCM16 16 kHz mono in binary pieces, `{"command":"stop"}`, replies
  `{"type":"transcript","text","is_final","words":[…]}`) or `"rec"` (the whole
  audio, base64, in the start message; one reply `{"transcription","words"}`).
  The server does not resample: `app/pcm.py` converts on the node.
* offline — `offline-asr/backend/main.py`: the audio is UPLOADED
  (`POST /upload_audio`, multipart), then `POST /transcribe/{id}?language=`,
  then `GET /asr_results/{id}` until `TRANSCRIBED`. It does not read from an
  address: that differs from the decision of 15 December, and the question is
  open with ARC (E.D., 28 December: draft issue «read audio from a URL»). Until
  then the node reads the bytes from its own expiring address and uploads them,
  and once the job is over (transcribed or failed) it deletes ARC's copy
  (`DELETE /asr_results/{id}`): on ARC's disk the audio is a passing copy, the
  diary lives in the node's bucket.

THE FAKE stays, for the tests: `stratigraph-server/dev-stack/arc-asr-mock/`
(`docs/ARC-SPEECH-MOCK.md`) speaks the provisional shape of 18 December, and a
node configured as using it speaks it back. Each engine has its own switch
(E.D., 28 December 2026): `EM_STRATIFIELD_ARC_STREAM_MOCK` and
`EM_STRATIFIELD_ARC_OFFLINE_MOCK`, so a Mac can have the real streaming engine
beside the fake offline one (the real offline worker wants a GPU);
`EM_STRATIFIELD_ARC_MOCK` stays as the shortcut that turns both on. The fake does
not listen: it renders the text it is handed, so a development run carries the
sentence beside the audio, and the page shows that box only when the node says
the engine is a fake (`mock: true`).

THE MODE FOR A COMMAND (measured 28 December on the field Mac, CPU int8,
`large-v3-turbo`, four sentences of the phrasebook of 6–12 s): `rec` on the
whole audio at release gives the text in 3.4–3.6 s; `stream` gives its final
5.7–9.9 s after the stop and its first confirmed words only 8.7 s after the
start — after a short command is over; both at once share the CPU and `rec`
falls to 8.5–21.7 s. So the default is `rec`; `stream` and `both` (caption from
the stream while speaking, then `rec` at release) are for a node with a GPU.

Configuration (all optional, none on by default — a node with no engine says so):

    EM_STRATIFIELD_ARC_STREAM_URL     ws://…:8020/ws       the streaming engine
                                      (the fake: ws://…/stream)
    EM_STRATIFIELD_ARC_TOKEN          the streaming engine's token (its
                                      SERVER_TOKEN). A secret of the node: it
                                      never reaches the phone.
    EM_STRATIFIELD_ARC_COMMAND_MODE   rec (default) | stream | both | auto.
                                      By the node's class: `rec` on a CPU
                                      (class A), `both` on a GPU (class C).
                                      ARC does not say whether its engine runs
                                      on a CPU or a GPU; the StratiGraph node's
                                      card does (`GET /v1/node` → `voice.class`,
                                      `voice.gpu`, 29 Dec 2026): `auto` reads it
                                      at every command (`app/carta.py`), and is
                                      `rec` when the card does not say.
    EM_STRATIFIELD_ARC_OFFLINE_URL    http://…:5011        the offline engine
                                      (the fake: http://…/transcribe)
    EM_STRATIFIELD_ARC_OFFLINE_TIMEOUT seconds the node waits for one diary's
                                      job (default 900). The FIRST job on a new
                                      engine downloads ~3.5 GB of models first.
    EM_STRATIFIELD_ARC_ENGINE         the engine's id on the NODE's list of models
                                      (role `transcription`) — what `source.engine`
                                      carries. Default: what the engine says it is.
    EM_STRATIFIELD_ARC_STREAM_MOCK    1 = the streaming engine is the dev
                                      stack's fake (also learnt from its own
                                      `mock: true`); 0 = real, even under the
                                      shortcut below
    EM_STRATIFIELD_ARC_OFFLINE_MOCK   the same, for the offline engine
    EM_STRATIFIELD_ARC_MOCK           the shortcut: 1 = both are fakes, unless
                                      the engine's own switch says otherwise

In production the offline engine wants a Keycloak access token
(`AUTH_MODE=keycloak`): it goes in `_http`, as `Authorization: Bearer`, obtained
by the node as a client of ARC's realm. Not implemented: the development engine
runs with `AUTH_MODE=dev`.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional

from .nomi import stratifield

log = logging.getLogger("stratifield.arc")

#: The language sent when nobody said one. NEVER left to the engine: its default
#: is Greek, and on an Italian sentence it answered «Υπότιτλοι AUTHORWAVE»
#: (28 December 2026). The route passes the page's language; this is the floor.
DEFAULT_LANGUAGE = "it"

#: How a command is heard (see the module's docstring for the measures).
COMMAND_MODES = ("rec", "stream", "both", "auto")
DEFAULT_COMMAND_MODE = "rec"

#: How long the node waits for one diary's offline job. Not 2 minutes: the
#: first job on a new engine downloads ~3.5 GB of models before it transcribes
#: (T7.3, 29 December 2026), and ARC says nothing while it does — the job is
#: just IN_PROGRESS. 15 minutes covers that download on a home line.
DEFAULT_OFFLINE_TIMEOUT = 900.0

#: 100 ms of 16 kHz mono PCM16: the piece USAGE.md §2.3 sends.
PIECE = 3200
#: 16 MiB per message (§2.6) less the base64 overhead and the JSON around it.
REC_MAX_BYTES = 12 * 1024 * 1024


@dataclass
class Heard:
    """One message from an engine, in OUR shape.

    `final` is False for a partial: a partial is only for the eye, and nothing
    is ever done with it (tavola 2/4, riquadro 7: «the live preview can still
    change»)."""

    text: str
    final: bool = False
    segments: List[Dict[str, Any]] = field(default_factory=list)
    engine: str = ""
    mock: bool = False
    language: str = ""

    def as_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"type": "final" if self.final else "partial",
                               "text": self.text}
        if self.final:
            out.update(segments=self.segments, engine=self.engine,
                       mock=self.mock)
            if self.language:
                out["language"] = self.language
        return out


class ArcError(RuntimeError):
    """The engine did not answer, or answered with something this build does not
    read. The sentence says which, because "transcription failed" sends people
    looking at the microphone."""


def tidy(text: str) -> str:
    """The engine joins Whisper's tokens with spaces, and Italian pays for it:
    «l 'unità», «42 ,35», «7 .5» (28 December 2026). Put back what the join took
    apart — nothing else: «numero, 20, 41» is how it heard the number, and the
    person corrects it in the box."""
    text = re.sub(r"(?<=\w) '(?=\w)", "'", text or "")
    text = re.sub(r"(?<=\d) ([,.])(?=\d)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _segments(raw: Any) -> List[Dict[str, Any]]:
    """Word timings in our shape: `{start, end, text}`, seconds as floats.

    Reads the fake's `{start, end, text}`, the streaming engine's
    `{start_time, end_time, word}` and the offline engine's segments
    `{start, end, text, speaker, words}` (one entry per sentence)."""
    out: List[Dict[str, Any]] = []
    for one in raw or []:
        if not isinstance(one, dict):
            continue
        try:
            start = one.get("start", one.get("start_time", 0.0))
            end = one.get("end", one.get("end_time", 0.0))
            text = one.get("text", one.get("word")) or ""
            out.append({"start": float(start or 0.0), "end": float(end or 0.0),
                        "text": str(text).strip()})
        except (TypeError, ValueError):
            continue
    return out


def _as_object(raw: Any) -> Optional[Dict[str, Any]]:
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            log.info("ARC: a message that is not JSON, skipped")
            return None
    return raw if isinstance(raw, dict) else None


def read_message(raw: Any, *, engine: str = "", mock: bool = False,
                 language: str = "") -> Optional[Heard]:
    """One streaming message from ARC → `Heard`, or None for one we skip.

    THE REAL SHAPE (USAGE.md §2.3): `{"type": "transcript", "text",
    "is_final", "transcription", "words": [{word, start_time, end_time,
    confidence}]}`. THE FAKE'S: `{"type": "partial"|"final", "text",
    "segments"?, "engine"?, "mock"?}`. A message we cannot read is skipped and
    logged, not raised: the stream goes on, and the final is what counts.
    """
    raw = _as_object(raw)
    if raw is None:
        return None
    kind = str(raw.get("type") or "")
    if kind == "transcript":
        return Heard(text=tidy(str(raw.get("text") or raw.get("transcription") or "")),
                     final=bool(raw.get("is_final")),
                     segments=_segments(raw.get("words")),
                     engine=engine, mock=mock, language=language)
    if kind not in ("partial", "final"):
        return None
    return Heard(text=str(raw.get("text") or ""), final=kind == "final",
                 segments=_segments(raw.get("segments")),
                 engine=str(raw.get("engine") or engine or ""),
                 mock=bool(raw.get("mock", mock)),
                 language=str(raw.get("language") or ""))


def read_rec(raw: Any, *, engine: str = "", language: str = "") -> Heard:
    """The batch reply (USAGE.md §2.4): `{"transcription", "words"}`, no type.
    Always final. An EMPTY reply is the engine's way of saying it ran out of
    time (§2.6: «The reply comes back empty, with no error»): it stays empty,
    and the person types."""
    raw = _as_object(raw)
    if raw is None:
        raise ArcError("the streaming engine answered the recording with "
                       "something that is not JSON")
    if raw.get("error"):
        raise ArcError(f"the streaming engine refused: {raw['error']}")
    text = raw.get("transcription")
    if text is None:
        text = raw.get("text")
    return Heard(text=tidy(str(text or "")), final=True,
                 segments=_segments(raw.get("words")), engine=engine,
                 language=language)


def read_offline_result(raw: Any, *, engine: str = "", language: str = "") -> Heard:
    """An offline job read back (`GET /asr_results/{id}`, `TRANSCRIBED`):
    `transcript` is a list of sentences `{start, end, text, speaker, words}`.
    The segments are the SENTENCES, which is what the diary proposes from."""
    if not isinstance(raw, dict):
        raise ArcError("the offline engine answered with something that is not "
                       "an object")
    sentences = raw.get("transcript") or []
    segments = _segments(sentences)
    for one in segments:
        one["text"] = tidy(one["text"])
    text = " ".join(one["text"] for one in segments if one["text"]).strip()
    return Heard(text=text, final=True, segments=segments, engine=engine,
                 language=language)


def read_offline(raw: Any, *, engine: str = "", mock: bool = False) -> Heard:
    """The offline engine's answer → `Heard` (always final).

    THE PROVISIONAL SHAPE: `{"engine", "language", "text", "segments", "mock"?}`
    or `{"error": "…"}`.
    """
    if not isinstance(raw, dict):
        raise ArcError("the offline engine answered with something that is not "
                       "an object")
    if raw.get("error"):
        raise ArcError(f"the offline engine refused: {raw['error']}")
    if "text" not in raw:
        raise ArcError("the offline engine's answer has no text")
    return Heard(text=str(raw.get("text") or ""), final=True,
                 segments=_segments(raw.get("segments")),
                 engine=str(raw.get("engine") or engine or ""),
                 mock=bool(raw.get("mock", mock)),
                 language=str(raw.get("language") or ""))


def opening(language: str, *, mock_text: str = "") -> Dict[str, Any]:
    """The first message of a stream TO THE FAKE: it reads `text`."""
    out: Dict[str, Any] = {"language": language or ""}
    if mock_text:
        out["text"] = mock_text
    return out


def stream_start(language: str) -> Dict[str, Any]:
    """The first message of a real stream (USAGE.md §2.3). The language is
    always said: see `DEFAULT_LANGUAGE`."""
    return {"command": "start", "type": "stream", "model": "generic",
            "language": language or DEFAULT_LANGUAGE,
            "return_full": True, "return_word_list": True}


def rec_start(language: str, audio: bytes) -> Dict[str, Any]:
    """The one message of a real recording (USAGE.md §2.4): the raw PCM16 at
    16 kHz mono, base64, no WAV header."""
    return {"command": "start", "type": "rec", "model": "generic",
            "language": language or DEFAULT_LANGUAGE,
            "audio_data": base64.b64encode(bytes(audio)).decode("ascii")}


STOP = {"command": "stop"}


def offline_request(url: str, language: str, *, mock_text: str = "") -> Dict[str, Any]:
    """The body of an offline transcription TO THE FAKE: the ADDRESS, never the
    bytes (E.D., 28 November; ARC, 15 December — the real engine wants the
    bytes, see the module's docstring)."""
    body: Dict[str, Any] = {"url": url, "language": language or ""}
    if mock_text:
        body["text"] = mock_text
    return body


def with_token(url: str, token: str) -> str:
    """`ws://…/ws?token=…` — the token rides in the address (§2.2). Kept out
    of every log line: `describe()` prints the address without it."""
    if not token:
        return url
    from urllib.parse import quote
    return f"{url}{'&' if '?' in url else '?'}token={quote(token, safe='')}"


def pieces(chunks: Iterable[bytes], size: int = PIECE) -> Iterator[bytes]:
    """Re-cut a stream of PCM into pieces of `size` bytes (100 ms), the last
    one shorter."""
    held = b""
    for chunk in chunks:
        if not chunk:
            continue
        held += bytes(chunk)
        while len(held) >= size:
            yield held[:size]
            held = held[size:]
    if held:
        yield held


# ── the two clients ──────────────────────────────────────────────────────────


class ArcStreaming:
    """The streaming engine, over a WebSocket.

    `listen(language, chunks)` takes 16 kHz mono PCM16 as it comes (the route
    converts what the phone sends, `app/pcm.py`) and yields what the engine
    says: partials for the eye, then ONE final. The iterator of chunks ending
    is the person's Stop. Synchronous on purpose: the room's wire already uses
    `websockets.sync.client`, and the route runs it in a thread.
    """

    name = "arc-stream"

    def __init__(self, url: str, *, engine: str = "", mock: bool = False,
                 token: str = "", mode: str = DEFAULT_COMMAND_MODE,
                 timeout: float = 20.0, rec_timeout: float = 60.0,
                 connect: Optional[Callable[..., Any]] = None) -> None:
        if not url:
            raise ValueError("ArcStreaming needs the engine's address")
        mode = (mode or DEFAULT_COMMAND_MODE).strip().lower()
        if mode not in COMMAND_MODES:
            raise ValueError(f"EM_STRATIFIELD_ARC_COMMAND_MODE: {mode!r} is not "
                             f"one of {', '.join(COMMAND_MODES)}")
        self.url = url
        self.engine = engine
        self.mock = mock
        self.mode = mode
        self.timeout = timeout
        self.rec_timeout = rec_timeout
        self._token = token
        self._connect = connect

    def describe(self) -> str:
        if self.mock:
            return f"ARC streaming ({self.url}) — FAKE"
        return f"ARC streaming ({self.url}, commands: {self.mode})"

    def _open(self) -> Any:
        connect = self._connect
        if connect is None:
            from websockets.sync.client import connect  # type: ignore
        try:
            return connect(with_token(self.url, "" if self.mock else self._token),
                           open_timeout=self.timeout, max_size=None)
        except TypeError:
            # a test's stand-in, or an older websockets: no max_size
            return connect(with_token(self.url, "" if self.mock else self._token),
                           open_timeout=self.timeout)
        except Exception as exc:                       # noqa: BLE001
            raise ArcError(f"the streaming engine at {self.url} does not "
                           f"answer ({type(exc).__name__})") from None

    def listen(self, language: str, chunks: Iterable[bytes] = (), *,
               mock_text: str = "", mode: str = "") -> Iterator[Heard]:
        """`mode` is the mode `auto` resolved to for this command (from the
        node's card); `auto` left unresolved is `rec`."""
        language = language or DEFAULT_LANGUAGE
        mode = (mode or self.mode).strip().lower()
        if mode not in ("stream", "both"):
            mode = "rec"
        if self.mock:
            yield from self._listen_fake(language, chunks, mock_text)
        elif mode == "rec":
            yield self._rec(language, b"".join(c for c in chunks if c))
        else:
            yield from self._stream(language, chunks, both=mode == "both")

    # -- the real engine ------------------------------------------------------

    def _rec(self, language: str, audio: bytes) -> Heard:
        """The whole audio in one message, one reply (USAGE.md §2.4)."""
        if not audio:
            return Heard(text="", final=True, engine=self.engine, language=language)
        if len(audio) > REC_MAX_BYTES:
            raise ArcError("the recording is too long for one message to the "
                           "engine (about six minutes at most): record the "
                           "command again, shorter, or use the diary")
        socket = self._open()
        try:
            socket.send(json.dumps(rec_start(language, audio)))
            try:
                raw = socket.recv(timeout=self.rec_timeout)
            except Exception as exc:                   # noqa: BLE001
                raise ArcError(f"the streaming engine did not answer the "
                               f"recording ({type(exc).__name__})") from None
            return read_rec(raw, engine=self.engine, language=language)
        finally:
            _close(socket)

    def _stream(self, language: str, chunks: Iterable[bytes], *,
                both: Optional[bool] = None) -> Iterator[Heard]:
        """`stream`: partials, then the engine's final after the stop.
        `both`: the partials are the caption, and at the stop the stream is
        DROPPED (on a CPU it would keep the engine busy) and the whole audio
        goes in as a recording, whose answer is the final."""
        both = self.mode == "both" if both is None else both
        kept: List[bytes] = []
        stopped = threading.Event()
        socket = self._open()

        def feed() -> None:
            # the audio goes in WHILE the engine speaks back: that is what
            # streaming is. A socket that closes under the feed ends it.
            try:
                for piece in pieces(chunks):
                    if both:
                        kept.append(piece)
                    if not stopped.is_set():
                        socket.send(piece)
            except Exception:                          # noqa: BLE001
                pass
            finally:
                stopped.set()
                if both:
                    _close(socket)
                else:
                    try:
                        socket.send(json.dumps(STOP))
                    except Exception:                  # noqa: BLE001
                        pass

        last = ""
        feeder = threading.Thread(target=feed, daemon=True)
        try:
            socket.send(json.dumps(stream_start(language)))
            feeder.start()
            while True:
                try:
                    raw = socket.recv(timeout=self.timeout if not stopped.is_set()
                                      else max(self.timeout, self.rec_timeout))
                except Exception:                      # noqa: BLE001 — closed
                    break
                heard = read_message(raw, engine=self.engine, language=language)
                if heard is None:
                    continue
                if heard.final and not both:
                    yield heard
                    return
                if heard.text and heard.text != last:
                    last = heard.text
                    yield Heard(text=heard.text, final=False)
        finally:
            _close(socket)
        if both:
            feeder.join(timeout=self.timeout)
            final = self._rec(language, b"".join(kept))
            if not final.text and last:
                final.text = last          # the engine ran out of time: the caption
            yield final
            return
        # the engine closed without a final: what was confirmed is the text
        yield Heard(text=last, final=True, engine=self.engine, language=language)

    # -- the fake ---------------------------------------------------------------

    def _listen_fake(self, language: str, chunks: Iterable[bytes],
                     mock_text: str) -> Iterator[Heard]:
        socket = self._open()

        def feed() -> None:
            try:
                for chunk in chunks:
                    if chunk:
                        socket.send(bytes(chunk))
            except Exception:                          # noqa: BLE001
                return

        try:
            socket.send(json.dumps(opening(language, mock_text=mock_text)))
            threading.Thread(target=feed, daemon=True).start()
            while True:
                try:
                    raw = socket.recv(timeout=self.timeout)
                except Exception:                      # noqa: BLE001 — closed
                    return
                heard = read_message(raw, engine=self.engine, mock=self.mock)
                if heard is None:
                    continue
                yield heard
                if heard.final:
                    return
        finally:
            _close(socket)


def _close(socket: Any) -> None:
    try:
        socket.close()
    except Exception:                                  # noqa: BLE001
        pass


#: what an offline job reports while it works, and when it is done
_OFFLINE_DONE = "TRANSCRIBED"
_OFFLINE_FAILED = "FAILED"

#: media types → the extensions the offline engine accepts (`main.py`,
#: ALLOWED_UPLOAD_EXTENSIONS). Unknown → `.webm`, which is what the page records.
_EXTENSIONS = {"audio/webm": ".webm", "video/webm": ".webm", "audio/ogg": ".ogg",
               "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
               "audio/aac": ".aac", "audio/wav": ".wav", "audio/x-wav": ".wav",
               "audio/wave": ".wav", "audio/flac": ".flac", "video/mp4": ".mp4"}


class ArcOffline:
    """The offline engine, over REST.

    `transcribe_url(address)` is the one call `app/speech.py` knows. The fake
    reads the audio from the address. The real engine wants the bytes: the node
    reads them from its own expiring address, uploads them, asks for the
    transcription and asks how it is going until it is done."""

    name = "arc-offline"

    def __init__(self, url: str, *, engine: str = "", mock: bool = False,
                 timeout: float = DEFAULT_OFFLINE_TIMEOUT, poll: float = 2.0,
                 post: Optional[Callable[[str, Dict[str, Any], float], Any]] = None,
                 http: Optional[Callable[..., Any]] = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        if not url:
            raise ValueError("ArcOffline needs the engine's address")
        self.url = url.rstrip("/") if not mock else url
        self.engine = engine
        self.mock = mock
        self.timeout = timeout
        self.poll = poll
        self._post = post or _post_json
        self._http = http or _http
        self._sleep = sleep

    def describe(self) -> str:
        return f"ARC offline ({self.url}){' — FAKE' if self.mock else ''}"

    def transcribe_url(self, address: str, *, language: str = "",
                       mock_text: str = "") -> Heard:
        if self.mock:
            return self._fake(address, language, mock_text)
        return self._real(address, language or DEFAULT_LANGUAGE)

    def _fake(self, address: str, language: str, mock_text: str) -> Heard:
        try:
            raw = self._post(self.url, offline_request(address, language,
                                                       mock_text=mock_text),
                             self.timeout)
        except ArcError:
            raise
        except Exception as exc:                       # noqa: BLE001
            raise ArcError(f"the offline engine at {self.url} does not answer "
                           f"({type(exc).__name__})") from None
        return read_offline(raw, engine=self.engine, mock=self.mock)

    def _call(self, method: str, url: str, **kw: Any) -> Any:
        try:
            return self._http(method, url, timeout=min(self.timeout, 60.0), **kw)
        except ArcError:
            raise
        except Exception as exc:                       # noqa: BLE001
            raise ArcError(f"the offline engine at {self.url} does not answer "
                           f"({type(exc).__name__})") from None

    def _real(self, address: str, language: str) -> Heard:
        if not address:
            raise ArcError("the node gave no address for the recording")
        audio, media_type = self._call("GET", address, raw=True)
        if not audio:
            raise ArcError("the recording read from the node is empty")
        ext = _EXTENSIONS.get((media_type or "").split(";")[0].strip().lower(), ".webm")
        # the interview_id is the file name: one per job, never a person's name
        name = f"stratifield-{uuid.uuid4().hex}{ext}"
        made = self._call("POST", f"{self.url}/upload_audio",
                          files={"file": (name, audio, media_type or "application/octet-stream")},
                          fields={"path": "/"})
        job = (made or {}).get("id") if isinstance(made, dict) else None
        if job is None:
            raise ArcError("the offline engine took the upload but gave no job id")
        from urllib.parse import quote
        over = True        # until the engine says it is working on it
        try:
            self._call("POST", f"{self.url}/transcribe/{job}?language={quote(language)}")
            waited = 0.0
            while True:
                told = self._call("GET", f"{self.url}/asr_results/{job}")
                status = str((told or {}).get("transcription_status") or "")
                over = status in (_OFFLINE_DONE, _OFFLINE_FAILED)
                if status == _OFFLINE_DONE:
                    return read_offline_result(told, engine=self.engine,
                                               language=language)
                if status == _OFFLINE_FAILED:
                    raise ArcError(f"the offline engine could not transcribe the "
                                   f"recording (job {job})")
                if waited >= self.timeout:
                    raise ArcError(f"the offline engine has not finished after "
                                   f"{int(waited)} s (job {job}, {status or 'no status'})")
                self._sleep(self.poll)
                waited += self.poll
        finally:
            if over:
                self._forget(job)
            else:
                # still being transcribed: deleting it under the worker would
                # leave ARC half a job. Said, with the job, for ARC's keeper.
                log.warning("ARC's copy of the recording is left behind (job %s, "
                            "still running)", job)

    def _forget(self, job: Any) -> None:
        """ARC's copy of the audio is a passing one (E.D., 28 December 2026):
        the diary lives in the node's bucket. Once the job is over —
        transcribed or failed — the node deletes it, record and files
        (`DELETE /asr_results/{id}`, ARC's `_remove_job_files`). A delete that
        does not go through never costs the transcript: it is said in the log,
        with the job, so whoever looks after ARC can remove it."""
        try:
            self._call("DELETE", f"{self.url}/asr_results/{job}")
        except ArcError as exc:
            log.warning("ARC's copy of the recording was not deleted (job %s): %s",
                        job, exc)


def _post_json(url: str, body: Dict[str, Any], timeout: float) -> Any:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return json.loads(answer.read() or b"{}")
    except urllib.error.HTTPError as refused:
        raise ArcError(f"the offline engine answered HTTP {refused.code}") from None


def _http(method: str, url: str, *, timeout: float, raw: bool = False,
          files: Optional[Dict[str, Any]] = None,
          fields: Optional[Dict[str, str]] = None) -> Any:
    """One call to the offline engine (or, `raw=True`, the node's address:
    `(bytes, media type)`). Multipart by hand: the image carries no `requests`.

    PRODUCTION: the real engine with `AUTH_MODE=keycloak` wants
    `Authorization: Bearer <access token>` here, on every call but the one to
    the node's address. Not implemented (development runs `AUTH_MODE=dev`)."""
    import urllib.error
    import urllib.request

    data: Optional[bytes] = None
    headers: Dict[str, str] = {}
    if files:
        boundary = uuid.uuid4().hex
        parts: List[bytes] = []
        for key, value in (fields or {}).items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; '
                         f'name="{key}"\r\n\r\n{value}\r\n'.encode("utf-8"))
        for key, (filename, content, media_type) in files.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; '
                         f'name="{key}"; filename="{filename}"\r\n'
                         f'Content-Type: {media_type}\r\n\r\n'.encode("utf-8")
                         + bytes(content) + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        data = b"".join(parts)
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif method == "POST":
        data = b""
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            body = answer.read()
            if raw:
                return body, answer.headers.get("Content-Type", "")
            return json.loads(body or b"{}")
    except urllib.error.HTTPError as refused:
        detail = ""
        try:
            detail = str(json.loads(refused.read() or b"{}").get("detail") or "")
        except Exception:                              # noqa: BLE001
            pass
        where = "the node" if raw else "the offline engine"
        raise ArcError(f"{where} answered HTTP {refused.code}"
                       f"{': ' + detail if detail else ''}") from None


def _truthy(value: str) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


def _mocked(which: str, env: Dict[str, str]) -> bool:
    """`EM_STRATIFIELD_ARC_<which>_MOCK` when it is said, else the shortcut
    `EM_STRATIFIELD_ARC_MOCK` (both engines). Said and false means real, even
    under the shortcut."""
    own = (stratifield(f"ARC_{which}_MOCK", env) or "").strip()
    if own:
        return _truthy(own)
    return _truthy(stratifield("ARC_MOCK", env) or "")


def streaming_from_env(environ: Optional[Dict[str, str]] = None) -> Optional[ArcStreaming]:
    env = dict(environ if environ is not None else os.environ)
    url = stratifield("ARC_STREAM_URL", env)
    if not url:
        return None
    return ArcStreaming(url, engine=stratifield("ARC_ENGINE", env) or "",
                        mock=_mocked("STREAM", env),
                        token=stratifield("ARC_TOKEN", env) or "",
                        mode=stratifield("ARC_COMMAND_MODE", env) or DEFAULT_COMMAND_MODE)


def offline_from_env(environ: Optional[Dict[str, str]] = None) -> Optional[ArcOffline]:
    env = dict(environ if environ is not None else os.environ)
    url = stratifield("ARC_OFFLINE_URL", env)
    if not url:
        return None
    said = (stratifield("ARC_OFFLINE_TIMEOUT", env) or "").strip()
    try:
        timeout = float(said) if said else DEFAULT_OFFLINE_TIMEOUT
    except ValueError:
        raise ValueError(f"EM_STRATIFIELD_ARC_OFFLINE_TIMEOUT: {said!r} is not a "
                         f"number of seconds") from None
    if timeout <= 0:
        raise ValueError("EM_STRATIFIELD_ARC_OFFLINE_TIMEOUT must be more than 0")
    return ArcOffline(url, engine=stratifield("ARC_ENGINE", env) or "",
                      mock=_mocked("OFFLINE", env), timeout=timeout)
