"""ARC's two speech engines — the ONE module that knows their format.

Decided at the T7.3 meeting of 15 December 2026: ARC gives the ASR back ends,
**streaming** (WebSocket: partials, then a final) and **offline** (REST, reading
the audio from an address the node hands out), two separate services, two
Docker images, both Whisper. StratiField does the user experience; what was said
is interpreted by the node.

ARC's own documentation is expected about a week after that meeting. Until it
arrives this module speaks to the fake of the server's dev stack,
`stratigraph-server/dev-stack/arc-asr-mock/`, whose contract is declared
provisional (`docs/ARC-SPEECH-MOCK.md`). **Everything that depends on the shape
of ARC's messages is in this file and nowhere else**: when the real contract
lands, this file changes, `app/speech.py` does not, and neither does the page.

What the fake does and the real engine will not: it does not listen. It renders
the text it is handed (`{"text": …}` as the first message of the stream, or
`text` in the body of `/transcribe`), because a fake that improvises makes a test
pass that the real engine would fail. So a development run carries the sentence
to be "heard" beside the audio, and the page shows that box only when the node
says the engine is a fake (`mock: true`).

Configuration (all optional, none on by default — a node with no engine says so):

    EM_STRATIFIELD_ARC_STREAM_URL     ws://…/stream        the streaming engine
    EM_STRATIFIELD_ARC_OFFLINE_URL    http://…/transcribe  the offline engine
    EM_STRATIFIELD_ARC_ENGINE         the engine's id on the NODE's list of models
                                      (role `transcription`) — what `source.engine`
                                      carries. Default: what the engine says it is.
    EM_STRATIFIELD_ARC_MOCK           1 = the engine is the dev stack's fake
                                      (also learnt from its own `mock: true`)
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional

from .nomi import stratifield

log = logging.getLogger("stratifield.arc")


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


def _segments(raw: Any) -> List[Dict[str, Any]]:
    """Word timings in our shape: `{start, end, text}`, seconds as floats."""
    out: List[Dict[str, Any]] = []
    for one in raw or []:
        if not isinstance(one, dict):
            continue
        try:
            out.append({"start": float(one.get("start", 0.0)),
                        "end": float(one.get("end", 0.0)),
                        "text": str(one.get("text") or "")})
        except (TypeError, ValueError):
            continue
    return out


def read_message(raw: Any, *, engine: str = "", mock: bool = False) -> Optional[Heard]:
    """One streaming message from ARC → `Heard`, or None for one we skip.

    THE PROVISIONAL SHAPE (the fake's): `{"type": "partial"|"final", "text",
    "segments"?, "engine"?, "mock"?}`. A message we cannot read is skipped and
    logged, not raised: the stream goes on, and the final is what counts.
    """
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            log.info("ARC stream: a message that is not JSON, skipped")
            return None
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("type") or "")
    if kind not in ("partial", "final"):
        return None
    return Heard(text=str(raw.get("text") or ""), final=kind == "final",
                 segments=_segments(raw.get("segments")),
                 engine=str(raw.get("engine") or engine or ""),
                 mock=bool(raw.get("mock", mock)),
                 language=str(raw.get("language") or ""))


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
    """The first message of a stream. The fake reads `text`; the real engine
    will read whatever ARC documents (the language, the audio format) — and
    that is a change here only."""
    out: Dict[str, Any] = {"language": language or ""}
    if mock_text:
        out["text"] = mock_text
    return out


def offline_request(url: str, language: str, *, mock_text: str = "") -> Dict[str, Any]:
    """The body of an offline transcription: the ADDRESS, never the bytes
    (E.D., 28 November; ARC, 15 December)."""
    body: Dict[str, Any] = {"url": url, "language": language or ""}
    if mock_text:
        body["text"] = mock_text
    return body


# ── the two clients ──────────────────────────────────────────────────────────


class ArcStreaming:
    """The streaming engine, over a WebSocket.

    `listen(language, chunks)` sends the opening, then the audio as it comes,
    and yields what the engine says. Synchronous on purpose: the room's wire
    already uses `websockets.sync.client`, and the route runs it in a thread.
    """

    name = "arc-stream"

    def __init__(self, url: str, *, engine: str = "", mock: bool = False,
                 timeout: float = 20.0,
                 connect: Optional[Callable[..., Any]] = None) -> None:
        if not url:
            raise ValueError("ArcStreaming needs the engine's address")
        self.url = url
        self.engine = engine
        self.mock = mock
        self.timeout = timeout
        self._connect = connect

    def describe(self) -> str:
        return f"ARC streaming ({self.url}){' — FAKE' if self.mock else ''}"

    def listen(self, language: str, chunks: Iterable[bytes] = (), *,
               mock_text: str = "") -> Iterator[Heard]:
        connect = self._connect
        if connect is None:
            from websockets.sync.client import connect  # type: ignore
        try:
            socket = connect(self.url, open_timeout=self.timeout)
        except Exception as exc:                       # noqa: BLE001
            raise ArcError(f"the streaming engine at {self.url} does not "
                           f"answer ({type(exc).__name__})") from None
        import threading

        def feed() -> None:
            # the audio goes in WHILE the engine speaks back: that is what
            # streaming is. A socket that closes under the feed ends it.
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
            try:
                socket.close()
            except Exception:                          # noqa: BLE001
                pass


class ArcOffline:
    """The offline engine, over REST: it reads the audio from an address."""

    name = "arc-offline"

    def __init__(self, url: str, *, engine: str = "", mock: bool = False,
                 timeout: float = 120.0,
                 post: Optional[Callable[[str, Dict[str, Any], float], Any]] = None) -> None:
        if not url:
            raise ValueError("ArcOffline needs the engine's address")
        self.url = url
        self.engine = engine
        self.mock = mock
        self.timeout = timeout
        self._post = post or _post_json

    def describe(self) -> str:
        return f"ARC offline ({self.url}){' — FAKE' if self.mock else ''}"

    def transcribe_url(self, address: str, *, language: str = "",
                       mock_text: str = "") -> Heard:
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


def _truthy(value: str) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


def streaming_from_env(environ: Optional[Dict[str, str]] = None) -> Optional[ArcStreaming]:
    env = dict(environ if environ is not None else os.environ)
    url = stratifield("ARC_STREAM_URL", env)
    if not url:
        return None
    return ArcStreaming(url, engine=stratifield("ARC_ENGINE", env) or "",
                        mock=_truthy(stratifield("ARC_MOCK", env) or ""))


def offline_from_env(environ: Optional[Dict[str, str]] = None) -> Optional[ArcOffline]:
    env = dict(environ if environ is not None else os.environ)
    url = stratifield("ARC_OFFLINE_URL", env)
    if not url:
        return None
    return ArcOffline(url, engine=stratifield("ARC_ENGINE", env) or "",
                      mock=_truthy(stratifield("ARC_MOCK", env) or ""))
