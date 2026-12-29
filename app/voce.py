"""The voice in two times: read the text back, then confirm the act.

Decided after the T7.3 meeting with ARC (15 December 2026) and drawn by Daniel
Tejerina in the four plates «StratiField at the excavation». **A voice never
becomes an operation in one go.**

1. **The text is confirmed.** The final transcript is an editable box («Ho
   sentito: …»). The person reads it, corrects with a finger a number heard
   wrong, and confirms THE TEXT. Nothing is proposed before that — this module
   is only ever handed a text somebody has confirmed.
2. **The act is confirmed.** From the confirmed text the proposal is born — the
   rules of the phrasebook (`app/frasario.py`) or, when no phrase fits, the
   node's switchboard with the family's tools as a closed choice — and it is
   made by the node's MCP tool, which builds the sentence to read back («SU 105
   covers SU 106»). Only the confirmation writes, with the person as author.
   A delicate operation is confirmed with a touch, never with the voice.

Both roads end in the same proposal, with a complete `source`: the recording,
the seconds, the transcript's version, the engine, the road (`rules`/`llm`)
and the phrase.

THE DIARY (plates 3/4 and 4/4) goes the same way, sentence by sentence, once
its transcript has been revised: each sentence is read, each proposal carries
the seconds of that sentence in the recording, and the person accepts a
selection or keeps the diary only.

Nothing here talks to ARC: that is `app/arc.py`.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from . import frasario, nodo

log = logging.getLogger("stratifield.voce")

#: the role of the switchboard that reads a command (the same `intent.py` asks)
PARSE_ROLE = "sheet_and_commands"

#: the source keys the node accepts (`stratigraph-server/app/mcp.py`)
SOURCE_KEYS = ("object", "start", "end", "transcript_version", "engine", "path",
               "phrase")


def _readback(told: Dict[str, Any], language: str) -> str:
    rb = told.get("readback")
    if isinstance(rb, dict):
        lang = (language or "en").split("-")[0]
        return str(rb.get(lang) or rb.get("en") or next(iter(rb.values()), ""))
    return str(rb or told.get("said") or "")


def source_of(raw: Optional[Dict[str, Any]], *, path: str, phrase: str) -> Dict[str, Any]:
    """The `source` of a proposal, with only the keys the node takes."""
    out = {k: v for k, v in (raw or {}).items()
           if k in SOURCE_KEYS and v not in (None, "")}
    if not out.get("object"):
        out.pop("start", None)
        out.pop("end", None)
    out["path"] = path
    if phrase:
        out["phrase"] = phrase
    return out


#: THE KEY THE NODE WRITES THE PROVENANCE UNDER (stratigraph-server `b1c53d1`,
#: `app/mcp.py::PROVENANCE`). Two words for two things: the tools take the
#: argument `source` (what we SEND, `source_of` above, unchanged), the node
#: writes it as `provenance` on every operation (what we READ back). Inside an
#: operation `source` belongs to an edge: where it starts.
PROVENANCE = "provenance"


def provenance_of(op: Dict[str, Any]) -> Dict[str, Any]:
    """Where a written (or proposed) operation came from: the recording, the
    seconds of the sentence, the engine, the path, the phrase. `{}` if none.

    Reads `provenance`; falls back on a `source` that is a DICT — the rows
    written before 15 December 2026 (the bench of the 18th). A `source` that is
    a string is the origin of an edge, ALWAYS, and is never read as provenance.
    Every reader in StratiField goes through here."""
    found = (op or {}).get(PROVENANCE)
    if isinstance(found, dict):
        return dict(found)
    old = (op or {}).get("source")
    return dict(old) if isinstance(old, dict) else {}


# ── the model, when no phrase fits ───────────────────────────────────────────

def _tool_card(tool: Dict[str, Any]) -> Dict[str, Any]:
    catalogue = frasario.catalogue()
    fields = []
    for f in tool.get("fields") or []:
        card = {"name": f.get("name"), "type": f.get("type"),
                "required": bool(f.get("required"))}
        source = f.get("from")
        if source == "unit_kinds":
            card["one_of"] = sorted(catalogue.get("unit_kinds") or {})
        elif source in ("relations", "quantities", "correctable"):
            card["one_of"] = [r.get("id") for r in catalogue.get(source) or []]
        fields.append(card)
    return {"name": tool.get("name"),
            "summary": (tool.get("summary") or {}).get("en", ""),
            "fields": fields}


SYSTEM = (
    "You read ONE sentence said by an archaeologist on an excavation, already "
    "checked by them, and choose the tools of a StratiGraph node that do what "
    "it says. The tools are a CLOSED list: never name another. Fill only what "
    "the sentence says; never invent a number, a unit, or a value. A "
    "relationship said with doubt is NOT a relation: put the sentence in the "
    "`observations` of describe_unit instead. Answer with JSON only: "
    '{"calls": [{"tool": "<name>", "arguments": {…}}]} — or {"calls": []} '
    "when no tool fits.")


def model_calls(text: str, reading: frasario.Reading, *, language: str,
                active: str, area: str) -> Dict[str, Any]:
    """The switchboard, asked for the calls (`POST /v1/ask`). The tools of the
    family the closest phrase names, or every available tool when none does.
    Returns `{calls, answered_by, call_ref}`; a call outside the closed list,
    or an argument the tool does not declare, is dropped and said."""
    choice = (frasario.family_tools(reading.family) if reading.family
              else list(frasario.available_tools().values()))
    cards = [_tool_card(t) for t in choice if t.get("risk") != "read"
             or reading.family in ("F01", "F11", "F10")]
    context = {"active_unit": active or None, "area": area or None,
               "language": language or None}
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps(
            {"tools": cards, "context": context, "sentence": text},
            ensure_ascii=False)}]
    told = nodo.ask(PARSE_ROLE, messages)
    answer = str(told.get("answer") or "")
    calls: List[Dict[str, Any]] = []
    dropped: List[str] = []
    parsed = _json_in(answer)
    allowed = {c["name"]: {f["name"] for f in c["fields"]} for c in cards}
    for one in (parsed or {}).get("calls") or []:
        if not isinstance(one, dict):
            continue
        name = str(one.get("tool") or "")
        if name not in allowed:
            dropped.append(name or "?")
            continue
        args = one.get("arguments") if isinstance(one.get("arguments"), dict) else {}
        calls.append({"tool": name, "arguments": {
            k: v for k, v in args.items() if k in allowed[name]
            and v not in (None, "", [])}})
    return {"calls": calls, "dropped": dropped,
            "answered_by": told.get("answered_by") or {},
            "call_ref": str(told.get("call_ref") or "")}


def _json_in(answer: str) -> Optional[Dict[str, Any]]:
    m = re.search(r"\{.*\}", answer or "", re.S)
    if not m:
        return None
    try:
        found = json.loads(m.group(0))
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


# ── «understand this command»: here, or on the node ─────────────────────────
#
# E.D., 29 December 2026: the step moves to the node (the AI chat builds it
# there, `POST /v1/phrasebook/understand`, docs/VOICE-ARCHIVE-CONTRACT.md §3).
# While it moves, two roads with ONE shape: `understand_here` is what the node
# is asked to answer, and `propose` reads either the same way, so the page
# does not change.

def understand_here(text: str, *, language: str = "", active: str = "",
                    area: str = "",
                    reading: Optional[frasario.Reading] = None) -> Dict[str, Any]:
    """The rules of `app/frasario.py`, and the switchboard when they stop, in
    the shape of the node's «understand this command». A model that does not
    answer leaves `failed` with its sentence (the node would answer an HTTP
    error)."""
    reading = reading or frasario.read(text, language=language, active=active,
                                       area=area)
    said_by = (reading.phrase or {}).get("tool") or []
    told: Dict[str, Any] = {
        "text": text, "language": language, "path": reading.path,
        "phrase": reading.phrase_id, "score": round(reading.score, 3),
        "family": reading.family, "why": reading.why, "held": reading.held,
        "dropped": [], "answered_by": {}, "call_ref": ""}
    calls = list(reading.calls)
    if reading.path == "llm":
        try:
            asked = model_calls(text, reading, language=language, active=active,
                                area=area)
        except nodo.NodeError as exc:
            told.update(calls=[], failed=str(exc))
            return told
        calls = asked["calls"]
        told.update(answered_by=asked["answered_by"], call_ref=asked["call_ref"],
                    dropped=asked["dropped"])
    # UNA FRASE SI CITA SOLO SE HA FATTO IL LAVORO: la frase più vicina entra in
    # `source.phrase` quando il suo strumento è quello della chiamata. Un
    # rapporto letto dalle parole del rapporto, o una nota incerta, non devono
    # il loro strumento a quella frase.
    told["calls"] = [{"tool": c["tool"], "arguments": dict(c.get("arguments") or {}),
                      "by_phrase": c["tool"] in said_by,
                      "uncertain": bool(c.get("uncertain")),
                      "from_active": bool(c.get("from_active"))} for c in calls]
    return told


#: the path of the step when the card does not name it but the tests force it
UNDERSTAND_PATH = "/v1/phrasebook/understand"


def understand(text: str, *, language: str = "", active: str = "",
               area: str = "") -> Dict[str, Any]:
    """The road `EM_STRATIFIELD_INTERPRETER` says. `auto`: the node when its
    card announces the step, and here when it does not or when the step fails
    (said in the log); `node`: the node only, no fallback; `local`: here."""
    from . import carta

    road = carta.interpreter_road()
    if road != "local":
        try:
            server, _bearer, _room = nodo.where()
        except nodo.NodeError:
            if road == "node":
                raise
            server = ""
        path = ((carta.voice(server).understand if server else "")
                or (UNDERSTAND_PATH if road == "node" else ""))
        if path:
            try:
                told = nodo.understand(path, text, language=language,
                                       active=active, area=area)
                return {**told, "interpreter": "node"}
            except nodo.NodeError as exc:
                if road == "node":
                    raise
                log.warning("the node's «understand» failed (%s): the command "
                            "is read here", exc)
    return {**understand_here(text, language=language, active=active, area=area),
            "interpreter": "local"}


# ── the proposal ─────────────────────────────────────────────────────────────

def propose(text: str, *, language: str = "", active: str = "", area: str = "",
            source: Optional[Dict[str, Any]] = None,
            reading: Optional[frasario.Reading] = None) -> Dict[str, Any]:
    """A CONFIRMED text → proposals on the node, each with its readback.

    `{text, path, phrase, why, interpreter, proposals: [{id, tool, readback,
    risk, uncertain, arguments}], answers: [...], refused: [...], held: [...],
    answered_by, call_ref}`. Never writes. `reading` (the diary) reads here.
    """
    text = (text or "").strip()
    out: Dict[str, Any] = {"text": text, "language": language, "proposals": [],
                           "answers": [], "refused": [], "held": [],
                           "answered_by": {}, "call_ref": ""}
    if not text:
        out["why"] = "empty"
        return out
    if reading is not None:
        told = {**understand_here(text, language=language, active=active,
                                  area=area, reading=reading),
                "interpreter": "local"}
    else:
        told = understand(text, language=language, active=active, area=area)
    path = str(told.get("path") or "rules")
    phrase = str(told.get("phrase") or "")
    out.update(path=path, phrase=phrase, why=str(told.get("why") or ""),
               family=str(told.get("family") or ""),
               held=list(told.get("held") or []),
               interpreter=told.get("interpreter", "local"))
    if told.get("failed"):
        out["refused"].append({"tool": "", "message": str(told["failed"])})
        return out
    out.update(answered_by=dict(told.get("answered_by") or {}),
               call_ref=str(told.get("call_ref") or ""))
    if told.get("dropped"):
        out["refused"].append({"tool": ", ".join(map(str, told["dropped"])),
                               "message": "outside the closed list of tools"})
    room = nodo.room()
    tools = frasario.tools()
    for call in told.get("calls") or []:
        if not isinstance(call, dict) or not call.get("tool"):
            continue
        name = str(call["tool"])
        given = dict(call.get("arguments") or {})
        args = dict(given)
        args["room"] = room
        if language:
            args["lang"] = language.split("-")[0]
        risk = (tools.get(name) or {}).get("risk", "normal")
        if risk != "read":
            src = source_of(source, path=path,
                            phrase=phrase if call.get("by_phrase") else "")
            if src:
                args["source"] = src
            if path == "llm" and out["answered_by"].get("id"):
                args["model"] = str(out["answered_by"]["id"])
            if call.get("uncertain"):
                args["note"] = "uncertain: kept as a note, not as a relation"
        try:
            node_told = nodo.mcp_tool(name, args)
        except nodo.NodeError as exc:
            out["refused"].append({"tool": name, "arguments": given,
                                   "message": str(exc)})
            continue
        if node_told.get("proposed"):
            out["proposals"].append({
                "id": str(node_told["proposed"]), "tool": name,
                "readback": _readback(node_told, language),
                "risk": str(node_told.get("risk") or risk),
                "uncertain": bool(call.get("uncertain")),
                "from_active": bool(call.get("from_active")),
                "arguments": given,
                **({"overwrites": node_told["overwrites"]} if node_told.get("overwrites") else {}),
                **({"before": node_told["before"]} if node_told.get("before") else {})})
        else:
            out["answers"].append({"tool": name, "arguments": given,
                                   "readback": _readback(node_told, language),
                                   "data": node_told})
    return out


def confirm(proposal_id: str, *, gesture: str = "touch") -> Dict[str, Any]:
    """Confirm ONE proposal. The node writes, with the person as author."""
    told = nodo.proposal_act(proposal_id, "confirm", gesture)
    return {"ok": True, "id": proposal_id, "node": told}


def discard(proposal_id: str) -> Dict[str, Any]:
    told = nodo.proposal_act(proposal_id, "discard", "touch")
    return {"ok": True, "id": proposal_id, "node": told}


# ── the diary ────────────────────────────────────────────────────────────────

def seconds_of(segments: List[Dict[str, Any]], text: str,
               start: int, end: int) -> Dict[str, float]:
    """Where in the recording a stretch of the text was said, from the word
    timings of the transcript the text came from.

    The words of the stretch are looked up in order among the segments; a
    revised word that is not in the segments («170» corrected to «107») does not
    break the run — its neighbours carry the time. Nothing found → `{}`, and the
    proposal carries the recording without seconds."""
    words = [w for w in re.findall(r"[\w']+", text[start:end].lower())]
    if not words or not segments:
        return {}
    said = [(re.sub(r"[^\w']", "", str(s.get("text") or "").lower()), s)
            for s in segments]
    hits = []
    i = 0
    for w in words:
        for j in range(i, len(said)):
            if said[j][0] == w:
                hits.append(said[j][1])
                i = j + 1
                break
    if not hits:
        return {}
    return {"start": float(hits[0].get("start", 0.0)),
            "end": float(hits[-1].get("end", hits[-1].get("start", 0.0)))}


def propose_diary(text: str, *, language: str = "", area: str = "",
                  recording: str = "", version: str = "", engine: str = "",
                  segments: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """A REVISED diary → proposals, sentence by sentence (tavola 4/4, 15).

    A sentence with a relation proposes the relation; one said with doubt keeps
    the doubt (a note on the unit, never an edge); one that names units and says
    no relation proposes its words as observations on them. Every proposal
    carries the recording, the seconds of its sentence, the transcript's
    version and its engine."""
    out: Dict[str, Any] = {"proposals": [], "refused": [], "held": [],
                           "answers": [], "sentences": 0}
    for start, end, sentence in frasario.sentences(text):
        out["sentences"] += 1
        reading = frasario.read(sentence, language=language, area=area)
        if reading.path == "llm" or not reading.calls:
            kept = frasario.observations(sentence, area=area)
            if not kept:
                continue
            reading = frasario.Reading(calls=kept, phrase=reading.phrase,
                                       score=reading.score, path="rules",
                                       family="F02")
        elif reading.family not in ("F02", "F03", "F04", "F08"):
            # in a diary a sentence is not a command to open or list
            continue
        src = {"object": recording, "transcript_version": version,
               "engine": engine, **seconds_of(segments or [], text, start, end)}
        told = propose(sentence, language=language, area=area, source=src,
                       reading=reading)
        for p in told["proposals"]:
            p["sentence"] = sentence
            p["seconds"] = {k: src[k] for k in ("start", "end") if k in src}
        out["proposals"].extend(told["proposals"])
        out["refused"].extend(told["refused"])
        out["held"].extend(told["held"])
    return out


def act_on(ids: Optional[List[str]], *, keep_diary_only: bool = False) -> Dict[str, Any]:
    """«Accept selected» or «Keep diary only», in one gesture (a touch)."""
    if keep_diary_only:
        return {"ok": True, "node": nodo.proposals_act(ids, "discard", "touch")}
    return {"ok": True, "node": nodo.proposals_act(ids, "confirm", "touch")}
