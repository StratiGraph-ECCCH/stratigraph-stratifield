"""Speech-to-text — an INTERFACE, because the engine is not ours.

The design note is explicit: this service does not implement speech recognition.
Whisper / whisper.cpp / Kyutai run **downstream on the Field Computing Node**,
offline-served and adapted to archaeological vocabularies, and ARC's ATRIUM
already captures voice and hands over a transcript.

THE VOICE IN TWO TIMES (18 December 2026, T7.3 meeting with ARC of 15
December). ARC gives two engines, and they stay two: **streaming** (a short
command, while the person speaks) and **offline** (a diary, transcribed
later). Their interfaces are
`StreamingSTT` and `OfflineSTT` below; the only implementation that knows ARC's
format is `app/arc.py`. Neither engine ever ACTS: what they return is a text
that a person reads back, corrects and confirms before anything is proposed.

The browser's own recogniser (Web Speech API) is gone from the page: on Chrome
it ships the audio to a server nobody in the project chose. Whisper stays, as a
DEVELOPMENT engine only, never by default — it runs when a model path is named.

Beside those, the older seam (`SpeechToText`, `/v1/listen`) and its two
implementations:

* **passthrough** — the transcript was produced elsewhere. This is not a test
  stub: it is the ATRIUM case, which is a first-class deployment, and it is why
  the whole assistant runs with no audio stack installed at all;
* **Whisper** — the node's own engine, **config-gated exactly like the S3
  store**: it exists when it is configured, it is never chosen silently, and a
  half-configuration refuses with a sentence instead of pretending.

Nothing heavy is imported at module load. A field node that only ever receives
text from ATRIUM must not need a model on disk, and the headless tests must run
on a laptop with no GPU.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional, Protocol

from .nomi import stratifield


class SpeechToText(Protocol):
    """Audio in, text out. That is the entire contract."""

    def transcribe(self, audio: bytes, *, language: str = "") -> str:
        ...


class StreamingSTT(Protocol):
    """16 kHz mono PCM16 as it comes in (the route converts what the phone
    sends, `app/pcm.py`), partials then ONE final. `app.arc.ArcStreaming`."""

    def listen(self, language: str, chunks: Any = (), *,
               mock_text: str = "") -> Any:
        ...


class OfflineSTT(Protocol):
    """An ADDRESS in, a text with timings out. `app.arc.ArcOffline`.

    The node hands out an address that expires
    (`POST /v1/rooms/{room}/recordings/{ref}/address`). The dev stack's fake
    reads the audio from there; ARC's real engine wants it uploaded, so
    `ArcOffline` reads the bytes from the address and uploads them (28 December
    2026 — whether to ask ARC for a «read from an address» option is open)."""

    def transcribe_url(self, address: str, *, language: str = "",
                       mock_text: str = "") -> Any:
        ...


def voice_from_env(environ: Optional[Dict[str, str]] = None):
    """`(streaming, offline)` — ARC's engines when the node names them, `None`
    for each it does not. Never a silent substitute: a node without a streaming
    engine says so, and the page offers typing."""
    from .arc import offline_from_env, streaming_from_env
    return streaming_from_env(environ), offline_from_env(environ)


def describe_voice(streaming: Any, offline: Any) -> Dict[str, Any]:
    """For `/health`: which engines are listening, and whether they are FAKE."""
    def one(engine: Any) -> Dict[str, Any]:
        if engine is None:
            return {"available": False, "engine": "", "mock": False}
        return {"available": True, "engine": getattr(engine, "engine", "") or "",
                "mock": bool(getattr(engine, "mock", False)),
                "describe": engine.describe()}
    return {"stream": one(streaming), "offline": one(offline)}


class PassthroughSTT:
    """The transcript already exists — ATRIUM produced it, or a person typed it.

    `transcribe` decodes the bytes as UTF-8 text, which is what a caller sending
    "the transcription is provided" actually sends. It is a deployment, not a
    fake: on a node where ARC's app does the listening, this is the correct
    implementation and the honest one.
    """

    name = "passthrough"
    available = True

    def transcribe(self, audio: bytes, *, language: str = "") -> str:
        if isinstance(audio, str):
            return audio.strip()
        try:
            return (audio or b"").decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise ValueError(
                "the passthrough engine expects a TRANSCRIPT, and these bytes "
                "are not text. Send the transcription, or — for development — "
                "configure a local engine (EM_STRATIFIELD_WHISPER_MODEL)."
            ) from exc


class WhisperSTT:
    """A DEVELOPMENT engine (18 December 2026: the node's engines are ARC's).
    Config-gated, and it fails at CONSTRUCTION.

    Same rule as the object store: a service that comes up claiming a capability
    it does not have is worse than one that refuses to come up. The model path
    is configuration; a missing library or a missing model is a sentence naming
    which, not a stack trace at the first recording.
    """

    name = "whisper"
    available = True

    def __init__(self, model_path: str, *, compute_type: str = "int8") -> None:
        if not model_path:
            raise ValueError("WhisperSTT needs a model path")
        self.model_path = model_path
        try:
            from faster_whisper import WhisperModel  # type: ignore
        except ImportError as exc:
            raise NotImplementedError(
                "the local development engine needs the `faster-whisper` extra "
                "(pip install stratifield[stt]); until then send the "
                "transcript and the passthrough engine handles it") from exc
        if not os.path.exists(model_path):
            raise NotImplementedError(
                f"no speech model at {model_path!r}. Download one onto the "
                f"field node, or unset EM_STRATIFIELD_WHISPER_MODEL to use the "
                f"transcript the client sends.")
        self._model = WhisperModel(model_path, compute_type=compute_type)

    def transcribe(self, audio: bytes, *, language: str = "") -> str:
        import io

        # `None` and not `""`: faster-whisper reads None as "detect it", and an
        # empty string is not the same request. The default used to be a
        # hard-coded "it", which is how a library signature came to assume a
        # language — the same drift we took out of the page.
        segments, _info = self._model.transcribe(io.BytesIO(audio),
                                                 language=language or None)
        return " ".join(segment.text.strip() for segment in segments).strip()


def stt_from_env(environ: Optional[Dict[str, str]] = None) -> SpeechToText:
    """Whisper when the node names a model; passthrough otherwise.

    Never a silent third thing, and never a fallback FROM Whisper: if a model is
    configured and cannot be loaded, the process refuses. An operator who put a
    model on a node believes recordings are being transcribed on it.
    """
    env = dict(environ if environ is not None else os.environ)
    model_path = stratifield("WHISPER_MODEL", env)
    if model_path:
        return WhisperSTT(model_path)
    return PassthroughSTT()


def describe(engine: Any) -> str:
    """For `/health`: which engine is actually listening."""
    if isinstance(engine, WhisperSTT):
        return f"whisper ({engine.model_path})"
    return "passthrough (the client sends the transcript — e.g. from ARC's ATRIUM tools)"
