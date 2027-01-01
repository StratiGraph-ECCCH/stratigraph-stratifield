"""The node's card, as the voice reads it (E.D., 29 December 2026).

`GET /v1/node` is the node's public card. Its `voice` block
(`docs/VOICE-ARCHIVE-CONTRACT.md`) says three things StratiField adapts to:

* the node's CLASS (and whether its speech engine runs on a GPU), from which
  `EM_STRATIFIELD_ARC_COMMAND_MODE=auto` picks `rec` or `both`;
* whether the node has the step «understand this command», which takes the
  place of `app/frasario.py` when it is there;
* the VOICE ARCHIVE: switched on or off by the node, its disclaimer (the
  node's text, never ours), where the consent of each person lives and where
  one recording goes.

A card without `voice`, or a node that does not answer, is a node of
yesterday: rec, the phrasebook here, no archive — StratiField works as it did
on 28 December. Nothing here guesses.

This module also HOLDS the audio of a command, in memory only, between the
first word and the outcome, when the archive is announced and the person has
not taken their consent back (`Held`). Never on disk: a recording that is not
filed within `HOLD_SECONDS` is dropped.
"""

from __future__ import annotations

import io
import logging
import secrets
import threading
import time
import wave
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import nodo

log = logging.getLogger("stratifield.carta")

#: how long a card is believed, per node
CARD_SECONDS = 60.0
#: how long a command's audio may wait for its outcome, in memory
HOLD_SECONDS = 15 * 60.0
#: how many commands may wait at once (the oldest goes first)
HOLD_MAX = 64

#: `EM_STRATIFIELD_INTERPRETER`
INTERPRETER_ROADS = ("auto", "node", "local")
DEFAULT_INTERPRETER = "auto"

#: the outcomes of a command, as the archive records them
OUTCOMES = ("confirmed", "corrected", "cancelled")

_CARDS: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_LOCK = threading.Lock()

#: the clock, a seam for the tests
NOW: Callable[[], float] = time.monotonic


def forget() -> None:
    """Drop every card believed (the tests, and a node that changed)."""
    with _LOCK:
        _CARDS.clear()


def card(server: str) -> Dict[str, Any]:
    """The node's public card, believed for `CARD_SECONDS`. `{}` when the node
    does not answer or answers with something else: a node of yesterday."""
    server = (server or "").rstrip("/")
    if not server:
        return {}
    now = NOW()
    with _LOCK:
        kept = _CARDS.get(server)
        if kept and now - kept[0] < CARD_SECONDS:
            return kept[1]
    try:
        status, told = nodo.TRANSPORT("GET", f"{server}/v1/node", None, "")
    except Exception as exc:                           # noqa: BLE001
        log.info("the node's card did not come (%s): the voice as before", exc)
        status, told = 0, {}
    found = told if (200 <= status < 300 and isinstance(told, dict)) else {}
    with _LOCK:
        _CARDS[server] = (now, found)
    return found


@dataclass
class Voice:
    """The `voice` block of a card, read once."""

    klass: str = ""
    gpu: Optional[bool] = None
    understand: str = ""
    archive: Dict[str, Any] = field(default_factory=dict)

    @property
    def keeps(self) -> bool:
        """The archive is announced, switched on, and has a deposit and a
        disclaimer: only then is a command's audio held."""
        a = self.archive
        d = a.get("disclaimer") if isinstance(a.get("disclaimer"), dict) else {}
        return bool(a.get("on") and a.get("deposit")
                    and (d.get("text") or d.get("url")))

    def as_dict(self) -> Dict[str, Any]:
        return {"class": self.klass, "gpu": self.gpu,
                "understand": bool(self.understand),
                "archive": self.archive if self.keeps else None}


def voice_of(found: Dict[str, Any]) -> Voice:
    raw = (found or {}).get("voice")
    if not isinstance(raw, dict):
        return Voice()
    gpu = raw.get("gpu")
    archive = raw.get("archive") if isinstance(raw.get("archive"), dict) else {}
    return Voice(klass=str(raw.get("class") or "").strip(),
                 gpu=gpu if isinstance(gpu, bool) else None,
                 understand=str(raw.get("understand") or "").strip(),
                 archive=dict(archive))


def voice(server: str) -> Voice:
    return voice_of(card(server))


# ── the thumbs: `ai_feedback` in the card (docs/AI-FEEDBACK.md of the server) ──

#: what StratiField can judge: the words heard and the action understood
FEEDBACK_MECHANISMS = ("voice.transcription", "voice.understand")
FEEDBACK_VERDICTS = ("up", "down")
#: the node's ceiling for a comment, when the card does not say
COMMENT_MAX = 2000


@dataclass
class Feedback:
    """The `ai_feedback` block of a card, read once. A card without it, or
    with `on: false`, or without our mechanisms, shows no thumbs."""

    mechanisms: Tuple[str, ...] = ()
    submit: str = ""
    comment_max: int = COMMENT_MAX
    comment_required: bool = False

    @property
    def on(self) -> bool:
        return bool(self.mechanisms and self.submit)

    def as_dict(self) -> Dict[str, Any]:
        return {"mechanisms": list(self.mechanisms),
                "comment_max": self.comment_max,
                "comment_required": self.comment_required}


def feedback_of(found: Dict[str, Any]) -> Feedback:
    raw = (found or {}).get("ai_feedback")
    if not isinstance(raw, dict) or not raw.get("on"):
        return Feedback()
    listed = raw.get("mechanisms")
    ours = tuple(m for m in FEEDBACK_MECHANISMS
                 if isinstance(listed, list) and m in listed)
    submit = str(raw.get("submit") or "").strip()
    try:
        cmax = int(raw.get("comment_max") or COMMENT_MAX)
    except (TypeError, ValueError):
        cmax = COMMENT_MAX
    return Feedback(mechanisms=ours if submit else (), submit=submit,
                    comment_max=max(1, cmax),
                    comment_required=bool(raw.get("comment_required")))


def feedback(server: str) -> Feedback:
    return feedback_of(card(server))


def feedback_body(fb: Feedback, *, mechanism: str, verdict: str, comment: str,
                  ref: Dict[str, Any], language: str, room: str,
                  engine: str, client: str) -> Dict[str, Any]:
    """The body of `POST /v1/ai-feedback`, with only what the page knows and
    the contract takes. Raises ValueError for a shape the node would refuse."""
    if mechanism not in FEEDBACK_MECHANISMS:
        raise ValueError(f"mechanism: {' | '.join(FEEDBACK_MECHANISMS)}")
    verdict = {"true": "up", "false": "down"}.get(str(verdict).lower(), verdict)
    if verdict not in FEEDBACK_VERDICTS:
        raise ValueError("verdict: up | down")
    comment = (comment or "").strip()[:fb.comment_max]
    if fb.comment_required and not comment:
        raise ValueError("this node asks for a comment")
    clean: Dict[str, Any] = {}
    ref = ref or {}
    for key in ("archive", "call", "phrase", "recording", "transcript_version"):
        if ref.get(key):
            clean[key] = str(ref[key])
    if ref.get("path") in ("rules", "llm"):
        clean["path"] = ref["path"]
    if ref.get("proposals"):
        clean["proposals"] = [str(p) for p in ref["proposals"]][:50]
    if ref.get("text"):
        clean["text"] = str(ref["text"])[:1000]
    body: Dict[str, Any] = {"mechanism": mechanism, "verdict": verdict,
                            "ref": clean, "client": client}
    if comment:
        body["comment"] = comment
    for key, value in (("language", language), ("room", room), ("engine", engine)):
        if value:
            body[key] = value
    return body


def mode_for(v: Voice) -> str:
    """`auto` → the command mode: `both` on a GPU, `rec` otherwise. Without
    `gpu`, class C is the GPU class; nothing said is `rec`."""
    if v.gpu is not None:
        return "both" if v.gpu else "rec"
    return "both" if v.klass.upper() == "C" else "rec"


def interpreter_road(environ: Optional[Dict[str, str]] = None) -> str:
    import os

    env = os.environ if environ is None else environ
    road = (env.get("EM_STRATIFIELD_INTERPRETER") or DEFAULT_INTERPRETER).strip().lower()
    if road not in INTERPRETER_ROADS:
        raise ValueError(f"EM_STRATIFIELD_INTERPRETER: {road!r} is not one of "
                         f"{', '.join(INTERPRETER_ROADS)}")
    return road


def disclaimer_text(archive: Dict[str, Any], language: str) -> str:
    d = archive.get("disclaimer") if isinstance(archive.get("disclaimer"), dict) else {}
    text = d.get("text")
    if isinstance(text, dict):
        lang = (language or "en").split("-")[0]
        return str(text.get(lang) or text.get("en") or next(iter(text.values()), ""))
    return str(text or "")


# ── the consent, on the node ────────────────────────────────────────────────

def consent(v: Voice) -> Dict[str, Any]:
    """The person's consent, read from the node. Without a consent route the
    default is the consent, and it cannot be changed from the field."""
    default = v.archive.get("consent_default")
    default = True if default is None else bool(default)
    path = str(v.archive.get("consent") or "")
    if not path:
        return {"consent": default, "default": default, "said": False,
                "changeable": False}
    told = nodo.call("GET", path) or {}
    return {"consent": bool(told.get("consent", default)),
            "default": bool(told.get("default", default)),
            "said": bool(told.get("said")), "changeable": True,
            "disclaimer_version": str(told.get("disclaimer_version") or "")}


def set_consent(v: Voice, given: bool) -> Dict[str, Any]:
    path = str(v.archive.get("consent") or "")
    if not path:
        raise nodo.NodeError("this node does not let the consent be changed "
                             "from the field", status=409)
    version = str(((v.archive.get("disclaimer") or {}) if isinstance(
        v.archive.get("disclaimer"), dict) else {}).get("version") or "")
    told = nodo.call("PUT", path, {"consent": bool(given),
                                   "disclaimer_version": version}) or {}
    return {"consent": bool(told.get("consent", given)),
            "default": bool(told.get("default", True)),
            "said": bool(told.get("said", True)), "changeable": True,
            "disclaimer_version": str(told.get("disclaimer_version") or version)}


# ── a command's audio, held in memory until its outcome ─────────────────────

@dataclass
class Held:
    who: str
    server: str
    room: str
    rate: int
    channels: int
    language: str
    began: float
    pcm: List[bytes] = field(default_factory=list)
    engine: str = ""
    seconds: float = 0.0
    recorded_at: str = ""

    def wav(self) -> bytes:
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(self.channels)
            w.setsampwidth(2)
            w.setframerate(self.rate)
            w.writeframes(b"".join(self.pcm))
        return out.getvalue()


_HELD: Dict[str, Held] = {}


def _sweep(now: float) -> None:
    for ref in [r for r, h in _HELD.items() if now - h.began > HOLD_SECONDS]:
        _HELD.pop(ref, None)
    while len(_HELD) >= HOLD_MAX:
        _HELD.pop(min(_HELD, key=lambda r: _HELD[r].began), None)


def hold(*, who: str, server: str, room: str, rate: int, channels: int,
         language: str) -> Tuple[str, Held]:
    """A place in memory for one command's audio. The ref goes to the page,
    which files the outcome with it."""
    from datetime import datetime, timezone

    now = NOW()
    held = Held(who=who or "", server=server, room=room, rate=rate,
                channels=channels, language=language, began=now,
                recorded_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    ref = "cmd_" + secrets.token_urlsafe(12)
    with _LOCK:
        _sweep(now)
        _HELD[ref] = held
    return ref, held


def take(ref: str, who: str) -> Optional[Held]:
    """The held audio, ONCE, for the person who spoke it. None when it is gone
    (filed, expired) or was somebody else's."""
    with _LOCK:
        _sweep(NOW())
        held = _HELD.get(ref or "")
        if held is None or held.who != (who or ""):
            return None
        return _HELD.pop(ref)


def holding() -> int:
    with _LOCK:
        return len(_HELD)


def file_command(held: Held, v: Voice, meta: Dict[str, Any]) -> Dict[str, Any]:
    """One command's audio to the node's archive, with its outcome. The node
    checks the consent again; its refusal (403/409) is returned, not raised."""
    path = str(v.archive.get("deposit") or "")
    if not path or not held.pcm:
        return {"ok": False, "kept": False, "why": "nothing to file"}
    from urllib.parse import quote

    path = path.replace("{room}", quote(held.room, safe=""))
    body = {"mode": "command", "engine": held.engine, "language": held.language,
            "recorded_at": held.recorded_at, "seconds": round(held.seconds, 2),
            "disclaimer_version": str(((v.archive.get("disclaimer") or {})
                                       if isinstance(v.archive.get("disclaimer"), dict)
                                       else {}).get("version") or ""),
            **meta}
    try:
        told = nodo.upload(path, "command.wav", held.wav(), "audio/wav", body)
    except nodo.NodeError as exc:
        if exc.status in (403, 409):
            return {"ok": True, "kept": False, "why": str(exc)}
        raise
    return {"ok": True, "kept": True, "id": str((told or {}).get("id") or ""),
            "expires": str((told or {}).get("expires") or "")}
