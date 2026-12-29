"""The node, asked in the person's name: its MCP tools, its proposals, its
recordings, its feedback route.

Every call here goes to the server that the node itself named for this request
(`intent.asking_as`, set by `main._scope`) with the bearer of the person who is
speaking — never a service key, never written down, never sent anywhere else.
That is the rule of the MCP surface (`stratigraph-server/docs/MCP.md`, «Coming
in»): what an assistant proposes is proposed in somebody's name, and what is
written is signed by whoever confirms it.

`TRANSPORT` is the one seam: `(method, url, body, bearer) → (status, json)`.
The tests replace it; nothing else in this module touches the network.
"""

from __future__ import annotations

import itertools
import json
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote

from .intent import _ASKING  # the per-request "in whose name, and where"

log = logging.getLogger("stratifield.nodo")

_IDS = itertools.count(1)


class NodeError(RuntimeError):
    """The node said no, or did not answer. `status` and `body` are the node's,
    so the page can show its sentence and not ours."""

    def __init__(self, message: str, *, status: int = 0, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


def _urllib(method: str, url: str, body: Optional[Dict[str, Any]],
            bearer: str, timeout: float = 15.0) -> Tuple[int, Any]:
    import urllib.error
    import urllib.request

    data = None
    headers = {"Accept": "application/json"}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            raw = answer.read()
            return answer.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as refused:
        try:
            said = json.loads(refused.read() or b"{}")
        except ValueError:
            said = {}
        return refused.code, said
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise NodeError(f"the node does not answer ({type(exc).__name__})") from None


#: `(method, url, body, bearer) → (status, payload)`
TRANSPORT: Callable[..., Tuple[int, Any]] = _urllib


def where() -> Tuple[str, str, str]:
    """`(server, bearer, room)` for this request, or a NodeError naming what
    is missing."""
    asking = _ASKING.get()
    if asking is None or not asking.server:
        raise NodeError("no node is named for this request: StratiField is not "
                        "in a room of a StratiGraph node")
    if not asking.bearer:
        raise NodeError("no signature to present to the node: sign in first")
    return asking.server, asking.bearer, asking.room


def _detail(payload: Any) -> str:
    if isinstance(payload, dict):
        d = payload.get("detail")
        if isinstance(d, dict):
            return str(d.get("message") or d.get("detail") or json.dumps(d))
        if d:
            return str(d)
        if payload.get("error"):
            return str(payload.get("error"))
    return ""


def call(method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Any:
    server, bearer, _room = where()
    status, payload = TRANSPORT(method, f"{server}{path}", body, bearer)
    if status >= 400:
        raise NodeError(_detail(payload) or f"the node answered HTTP {status}",
                        status=status, body=payload)
    return payload


def room() -> str:
    _server, _bearer, here = where()
    if not here:
        raise NodeError("no room for this request: choose a room first")
    return here


def _r(path_room: str) -> str:
    return quote(path_room, safe="")


# ── MCP ──────────────────────────────────────────────────────────────────────

def mcp_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """`tools/call` on the node's MCP surface. The tool's own answer (the JSON
    in the text content), or a NodeError carrying it when the tool refused."""
    message = {"jsonrpc": "2.0", "id": next(_IDS), "method": "tools/call",
               "params": {"name": name, "arguments": arguments}}
    payload = call("POST", "/v1/mcp", message)
    if not isinstance(payload, dict):
        raise NodeError("the node's MCP surface answered with something that "
                        "is not JSON-RPC")
    if payload.get("error"):
        err = payload["error"]
        raise NodeError(str(err.get("message") if isinstance(err, dict) else err),
                        body=err)
    result = payload.get("result") or {}
    told: Any = {}
    for part in result.get("content") or []:
        if isinstance(part, dict) and part.get("type") == "text":
            try:
                told = json.loads(part.get("text") or "{}")
            except ValueError:
                told = {"text": part.get("text")}
            break
    if result.get("isError"):
        # la frase del nodo sta in `said` (gli strumenti di famiglia), o in
        # `message`/`detail`: quella si mostra, non la nostra
        said = (told or {}).get("said") if isinstance(told, dict) else ""
        raise NodeError(str(said or _detail(told) or (told or {}).get("message")
                            or "the tool refused"), body=told)
    return told if isinstance(told, dict) else {"result": told}


# ── proposals ────────────────────────────────────────────────────────────────

def proposal_act(proposal_id: str, action: str, gesture: str = "touch") -> Any:
    """Confirm or discard ONE proposal. The author is whoever's token this is."""
    return call("POST", f"/v1/rooms/{_r(room())}/proposals/{quote(proposal_id, safe='')}",
                {"action": action, "gesture": gesture})


def proposals_act(ids: Optional[List[str]], action: str = "confirm",
                  gesture: str = "touch") -> Any:
    """«Accept selected» (`ids`, confirm) or «Keep diary only» (`ids`, discard)."""
    body: Dict[str, Any] = {"action": action, "gesture": gesture}
    if ids is not None:
        body["ids"] = list(ids)
    return call("POST", f"/v1/rooms/{_r(room())}/proposals", body)


def proposals() -> List[Dict[str, Any]]:
    told = call("GET", f"/v1/rooms/{_r(room())}/proposals")
    return list((told or {}).get("proposals") or [])


# ── recordings ───────────────────────────────────────────────────────────────

def recordings() -> List[Dict[str, Any]]:
    told = call("GET", f"/v1/rooms/{_r(room())}/recordings")
    return list((told or {}).get("recordings") or [])


def address(ref: str, engine: str, seconds: int = 300) -> Dict[str, Any]:
    """An address that expires, for ONE engine to read ONE recording."""
    return call("POST", f"/v1/rooms/{_r(room())}/recordings/{quote(ref, safe=':')}/address",
                {"engine": engine, "seconds": int(seconds)})


# ── the switchboard ─────────────────────────────────────────────────────────

def ask(role: str, messages: List[Dict[str, str]]) -> Dict[str, Any]:
    """`POST /v1/ask` — one question to the node's switchboard."""
    _server, _bearer, here = where()
    body: Dict[str, Any] = {"role": role, "messages": messages, "temperature": 0}
    if here:
        body["room"] = here
    return call("POST", "/v1/ask", body)


def usage(engine: str, seconds: float) -> None:
    """Count the seconds a streaming engine listened (`POST /v1/ask/usage`).
    Never raises: a count that fails is a log line, not a failed command."""
    try:
        _server, _bearer, here = where()
        call("POST", "/v1/ask/usage", {"model": engine, "role": "transcription",
                                       "seconds": round(float(seconds), 2),
                                       **({"room": here} if here else {})})
    except Exception as exc:                      # noqa: BLE001
        log.info("the transcription count did not reach the node: %s", exc)


# ── the voice archive and «understand this command» ─────────────────────────
# `docs/VOICE-ARCHIVE-CONTRACT.md`: proposed by StratiField, adopted (or
# corrected) by the node.

def _multipart(url: str, filename: str, data: bytes, media_type: str,
               meta: Dict[str, Any], bearer: str,
               timeout: float = 30.0) -> Tuple[int, Any]:
    import secrets
    import urllib.error
    import urllib.request

    edge = "sg" + secrets.token_hex(12)
    parts = [
        (f"--{edge}\r\nContent-Disposition: form-data; name=\"meta\"\r\n"
         "Content-Type: application/json\r\n\r\n").encode("utf-8")
        + json.dumps(meta, ensure_ascii=False).encode("utf-8") + b"\r\n",
        (f"--{edge}\r\nContent-Disposition: form-data; name=\"audio\"; "
         f"filename=\"{filename}\"\r\nContent-Type: {media_type}\r\n\r\n"
         ).encode("utf-8") + data + b"\r\n",
        f"--{edge}--\r\n".encode("utf-8")]
    headers = {"Accept": "application/json",
               "Content-Type": f"multipart/form-data; boundary={edge}"}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    request = urllib.request.Request(url, data=b"".join(parts), headers=headers,
                                     method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            raw = answer.read()
            return answer.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as refused:
        try:
            said = json.loads(refused.read() or b"{}")
        except ValueError:
            said = {}
        return refused.code, said
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise NodeError(f"the node does not answer ({type(exc).__name__})") from None


#: `(url, filename, data, media_type, meta, bearer) → (status, payload)`
UPLOAD: Callable[..., Tuple[int, Any]] = _multipart


def upload(path: str, filename: str, data: bytes, media_type: str,
           meta: Dict[str, Any]) -> Any:
    """One file and its metadata (`meta`, a JSON part) to the node."""
    server, bearer, _room = where()
    status, payload = UPLOAD(f"{server}{path}", filename, data, media_type,
                             meta, bearer)
    if status >= 400:
        raise NodeError(_detail(payload) or f"the node answered HTTP {status}",
                        status=status, body=payload)
    return payload


def understand(path: str, text: str, *, language: str = "", active: str = "",
               area: str = "") -> Dict[str, Any]:
    """«Understand this command» on the node: the confirmed text in, the calls
    to the family tools out, in the shape `voce.understand_here` gives."""
    _server, _bearer, here = where()
    body: Dict[str, Any] = {"text": text, "language": language,
                            "active": active, "area": area}
    if here:
        body["room"] = here
    told = call("POST", path, body)
    if not isinstance(told, dict) or not isinstance(told.get("calls"), list):
        raise NodeError("the node's «understand» answered without calls")
    return told


# ── feedback ─────────────────────────────────────────────────────────────────

def feedback(phrase_id: str, worked: bool, *, note: str = "", text: str = "") -> Any:
    _server, _bearer, here = where()
    body: Dict[str, Any] = {"phrase_id": phrase_id, "worked": bool(worked)}
    if note:
        body["note"] = note
    if text:
        body["text"] = text
    if here:
        body["room"] = here
    return call("POST", "/v1/phrasebook/feedback", body)
