"""The phrasebook of stratigraph-templates, read on this node — and the rules
that use it.

Decided at the T7.3 meeting of 15 December 2026: **one phrasebook, in
`stratigraph-templates/phrasebook/`**, compiled into JSON that the server and
StratiField both read. It is vendored here by `sync-phrasebook.sh` into
`phrasebook/` (the same road the schede take), and nothing else in this
repository says what can be asked in the field. The local `frasario/` draft of
30 November has given way to it.

What this module does with it, for a text a person has ALREADY confirmed
(the first of the two confirmations, «Ho sentito: …»):

1. **Which tool.** The text is compared with the phrases of the phrasebook —
   content words against content words, numbers and unit names set aside — and
   the closest phrase names the tool (its `tool` column). The phrase id goes
   into `source.phrase`, so the task force can see which phrase did the work.
2. **Which arguments.** For the tools whose arguments are words of a closed
   list (the unit kinds, the stratigraphic relations, the quantities — all from
   `tools.json`), the rules fill them. For the others the rules stop and hand
   the text to the node's switchboard (`POST /v1/ask`), with that family's
   tools as a closed choice: a description in free words is a model's job, and
   a rule that pretends otherwise writes something false.
3. **Uncertain stays uncertain.** A relation said with doubt («may be»,
   «potrebbe», «still needs checking») is never an edge: it becomes a note on
   the unit. A negated one («they are not bonded») is not written at all.

Nothing here writes. The calls this module returns go to the node's MCP tools,
which PROPOSE; a person confirms with a touch.

**The spoken forms of the relations** («covers», «è coperta da») are not in
`tools.json`, which carries one label per language. They are written below as
`SAID_RELATIONS`, in English and Italian, and they belong in
stratigraph-templates (a `said:` list beside each relation): open decision in
the report of 18 December 2026.
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
PHRASEBOOK_DIR = ROOT / "phrasebook"

#: below this, no phrase is close enough to name a tool: the text goes to the
#: node's switchboard. Measured on the phrasebook v0.1 with each phrase left
#: out of its own index (`scripts/misura_frasario.py`).
THRESHOLD = 0.40


# ── reading ──────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def catalogue(directory: Optional[str] = None) -> Dict[str, Any]:
    """`tools.json`, as vendored. Empty when it is not there (and `version()`
    says so)."""
    path = pathlib.Path(directory) if directory else PHRASEBOOK_DIR
    try:
        return json.loads((path / "tools.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def phrases(directory: Optional[str] = None) -> List[Dict[str, Any]]:
    path = pathlib.Path(directory) if directory else PHRASEBOOK_DIR
    try:
        found = json.loads((path / "phrases.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [p for p in found if isinstance(p, dict)] if isinstance(found, list) else []


def version() -> Dict[str, Any]:
    told = catalogue()
    return {"version": told.get("phrasebook_version", ""),
            "digest": told.get("digest", ""),
            "phrases": len(phrases()),
            "tools": len(told.get("tools") or [])}


def tools() -> Dict[str, Dict[str, Any]]:
    return {t["name"]: t for t in catalogue().get("tools") or [] if t.get("name")}


def available_tools() -> Dict[str, Dict[str, Any]]:
    return {n: t for n, t in tools().items() if t.get("status") == "available"}


def family_of(tool: str) -> str:
    return str((tools().get(tool) or {}).get("family") or "")


def family_tools(family: str) -> List[Dict[str, Any]]:
    """The AVAILABLE tools of one family — the closed choice for the model."""
    return [t for t in available_tools().values() if t.get("family") == family]


# ── words ────────────────────────────────────────────────────────────────────

#: Words that say nothing about WHICH tool: articles, prepositions, the names
#: of a unit, the words of a place. Per language, but kept in one set — a
#: phrase in one language does not lose anything because a Spanish article is
#: dropped from it.
_STOP = frozenset("""
a al alla alle allo agli ai all an and are as at be by da dal dalla dalle dai
de del della delle dei degli di e ed el en for from i il in is it its l la las
le lo los me mi my n nel nella nelle nei negli no number numero of on or per
que se sono su that the this to un una uno unit units unita unità us su usm usd
usn stratigraphic stratigrafica stratigrafiche stratigrafico we with y area
areas sector settore saggio trench sondaggio please per favore
""".split())

_UNIT_WORD = (r"(?:u\.?\s?s\.?\s?[mnd]?|s\.?\s?u\.?|unit[aà]?|units|unità|usv[sn]?|"
              r"layer|strato|context|contesto|cut|taglio|wall|muro|floor|pavimento|"
              r"deposit|deposito|fill|riempimento)")
_NUMBER = r"(\d{1,6})"
_UNIT_REF = re.compile(_UNIT_WORD + r"\s*(?:number|numero|n\.?|nr\.?)?\s*" + _NUMBER, re.I)
_BARE_NUMBER = re.compile(r"(?<![\w.,/])" + _NUMBER + r"(?![\w/°%]|[.,]\d)"
                          r"(?!\s*(?:m²|m2|m\b|cm\b|mm\b|km\b|ml\b|millilit|metr|"
                          r"centimet|%|°|anni|years|august|agosto))")
_AREA = re.compile(r"(?:area|sector|settore|zone|zona)\s+([A-Za-z0-9]{1,4})\b", re.I)


_DA = re.compile(r"\b(?:dall'|dalla\b|dallo\b|dalle\b|dagli\b|dai\b|dal\b)\s*", re.I)
_AL = re.compile(r"\b(?:all'|alla\b|allo\b|alle\b|agli\b|ai\b|al\b)\s*", re.I)


def _fold(text: str) -> str:
    """NFKC, straight apostrophes, and the Italian articulated prepositions
    told as their bare preposition — «coperta dall'unità 2300» is «coperta da
    unità 2300» — so that one spoken form covers all of them."""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("’", "'").replace("`", "'")
    text = _DA.sub("da ", text)
    text = _AL.sub("a ", text)
    return text


def _stem(word: str) -> str:
    """A crude stem: the first six letters. Enough to put «covers» and «cover»,
    «registrate» and «registrare» together; never enough to confuse two tools,
    which is what the measurement checks."""
    return word[:6]


def content_words(text: str) -> List[str]:
    folded = _fold(text).lower()
    folded = re.sub(r"\d+([.,]\d+)?", " ", folded)
    words = re.findall(r"[^\W\d_]+", folded)
    return [_stem(w) for w in words if len(w) >= 3 and w not in _STOP]


@dataclass
class _Indexed:
    phrase: Dict[str, Any]
    words: Dict[str, float]
    norm: float


def _vector(words: Iterable[str], idf: Dict[str, float]) -> Tuple[Dict[str, float], float]:
    vec: Dict[str, float] = {}
    for w in words:
        vec[w] = vec.get(w, 0.0) + idf.get(w, 1.0)
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return vec, norm


@lru_cache(maxsize=1)
def _index() -> Tuple[Tuple[_Indexed, ...], Dict[str, float]]:
    rows = [p for p in phrases() if p.get("text")]
    df: Dict[str, int] = {}
    tokenised = []
    for p in rows:
        words = content_words(p["text"])
        tokenised.append(words)
        for w in set(words):
            df[w] = df.get(w, 0) + 1
    n = max(len(rows), 1)
    idf = {w: math.log(1 + n / c) for w, c in df.items()}
    out = []
    for p, words in zip(rows, tokenised):
        vec, norm = _vector(words, idf)
        out.append(_Indexed(p, vec, norm))
    return tuple(out), idf


def phrase_key(phrase: Dict[str, Any]) -> str:
    """`A21:it` — the id the server's feedback route and `source.phrase` take."""
    pid = str(phrase.get("id") or "")
    lang = str(phrase.get("language") or "")
    return f"{pid}:{lang}" if pid and lang else pid


def closest(text: str, *, language: str = "",
            leave_out: Optional[Dict[str, Any]] = None) -> Tuple[Optional[Dict[str, Any]], float]:
    """The phrase closest to `text`, and how close (cosine of the content
    words, weighted by how rare each word is). A phrase in the same language
    wins a tie. `leave_out` is the measurement's: a phrase is not compared with
    itself."""
    index, idf = _index()
    vec, norm = _vector(content_words(text), idf)
    if not vec:
        return None, 0.0
    best, score = None, 0.0
    for item in index:
        if leave_out is not None and item.phrase is leave_out:
            continue
        dot = sum(v * item.words.get(w, 0.0) for w, v in vec.items())
        if not dot:
            continue
        s = dot / (norm * item.norm)
        lang = str(item.phrase.get("language") or "")
        if language and lang.split("-")[0] == language.split("-")[0]:
            s += 1e-6
        if s > score:
            best, score = item.phrase, s
    return best, score


# ── the relations, as people say them ────────────────────────────────────────

#: spoken form → relation id of `tools.json`. Longest first when matched. See
#: the module's docstring: these belong in stratigraph-templates.
SAID_RELATIONS: Dict[str, str] = {
    # en
    "is overlain by": "is_overlain_by", "is covered by": "is_overlain_by",
    "overlain by": "is_overlain_by", "covered by": "is_overlain_by",
    "overlies": "overlies", "overlie": "overlies", "covers": "overlies",
    "cover": "overlies", "is above": "overlies",
    "is cut by": "is_cut_by", "cut by": "is_cut_by", "cuts": "cuts", "cut": "cuts",
    "is filled by": "is_filled_by", "filled by": "is_filled_by",
    "fills": "fills", "fill": "fills",
    "is abutted by": "is_abutted_by", "abutted by": "is_abutted_by",
    "abuts": "abuts", "abut": "abuts", "leans against": "abuts",
    "rests against": "abuts",
    "is later than": "is_after", "later than": "is_after",
    "is earlier than": "is_before", "earlier than": "is_before",
    "is the same as": "equals", "same deposit as": "equals", "same as": "equals",
    "equals": "equals", "corresponds to": "equals",
    "is bonded to": "bonded_to", "is bonded with": "bonded_to",
    "bonded to": "bonded_to", "bonded with": "bonded_to", "bonded": "bonded_to",
    "is contemporary with": "has_same_time", "contemporary with": "has_same_time",
    "is part of": "is_part_of", "part of": "is_part_of",
    # it
    "è coperta da": "is_overlain_by", "è coperto da": "is_overlain_by",
    "coperta da": "is_overlain_by", "coperto da": "is_overlain_by",
    "coperte da": "is_overlain_by", "coperti da": "is_overlain_by",
    "copre": "overlies", "coprono": "overlies",
    "è tagliata da": "is_cut_by", "è tagliato da": "is_cut_by",
    "tagliata da": "is_cut_by", "tagliato da": "is_cut_by",
    "taglia": "cuts", "tagliano": "cuts",
    "è riempita da": "is_filled_by", "è riempito da": "is_filled_by",
    "riempita da": "is_filled_by", "riempito da": "is_filled_by",
    "riempie": "fills", "riempiono": "fills",
    "gli si appoggia": "is_abutted_by",
    "si appoggia a": "abuts", "si appoggiano a": "abuts", "si addossa a": "abuts",
    "è posteriore a": "is_after", "posteriore a": "is_after",
    "è anteriore a": "is_before", "anteriore a": "is_before",
    "è uguale a": "equals", "uguale a": "equals", "corrisponde a": "equals",
    "si lega a": "bonded_to", "è legata a": "bonded_to", "è legato a": "bonded_to",
    "ammorsati": "bonded_to", "ammorsato": "bonded_to", "ammorsata": "bonded_to",
    "ammorsate": "bonded_to",
    "è contemporanea a": "has_same_time", "contemporanea a": "has_same_time",
    "contemporaneo a": "has_same_time",
    "è parte di": "is_part_of", "fa parte di": "is_part_of",
}

_SAID = sorted(SAID_RELATIONS, key=len, reverse=True)
_SAID_RE = re.compile(r"(?<![\w])(" + "|".join(re.escape(s) for s in _SAID) + r")(?![\w])",
                      re.I)

#: «not», «non»: a negated relation is not written
_NEGATION = re.compile(r"(?:\bnot\b|\bnon\b|\bno\b|n't)\s*(?:\w+\s+){0,2}$", re.I)

#: a relation said with doubt — or a sentence that says it is still to be
#: checked — stays a note, never an edge (tavola 4/4: «retain uncertainty»)
UNCERTAIN = re.compile(
    r"\b(?:may|might|perhaps|possibly|probably|maybe|uncertain|unconfirmed|"
    r"not\s+confirmed|still\s+(?:needs?|to\s+be)\s+(?:checking|checked|verified)|"
    r"needs?\s+checking|to\s+be\s+checked|to\s+be\s+verified|"
    r"potrebbe|potrebbero|forse|probabilmente|incert[oa]|non\s+confermat[oa]|"
    r"da\s+verificare|da\s+controllare|ancora\s+da)\b", re.I)

_REMOVE = re.compile(r"\b(?:remove|delete|elimina|rimuovi|cancella|togli)\b", re.I)

#: a sentence that CORRECTS what is written («correct the elevation…, not
#: 38.26»; «I said clayey silt, sorry, silty clay») is F10, and its arguments
#: (which field, which value) are the switchboard's: `correct_value` is
#: delicate, and a rule that guessed the field would overwrite the wrong one
_CORRECT = re.compile(r"\b(?:correct|correggi|corregge|correzione|sorry|scusa|"
                      r"scusate|anzi|i\s+said|ho\s+detto)\b", re.I)

#: a sentence that talks ABOUT a relationship, without naming its kind
_ABOUT_RELATION = re.compile(r"\b(?:relationship|relation|correlation|rapporto|"
                             r"relazione|correlazione)\b", re.I)


#: a bare number after these words is a place, a point, a project — not a unit.
#: «saggio» is also matched glued to what comes before it: a real voice says
#: «area B, saggio 4» and the engine writes «area bisaggio 4» — the 4 is still
#: the trench.
_NOT_A_UNIT_BEFORE = re.compile(
    r"(?:\b(?:trench|area|sector|settore|point|punto|project|"
    r"progetto|plot|quadrato|square|grid|no\.?|n\.|nr\.?|phase|fase|period|"
    r"periodo|sample|campione|photo|foto|img)|saggio|sondaggio)\s*$", re.I)

#: a bare number right after an area's letter, with no word between —
#: «area B 4» — may be the trench whose word was lost, or a unit: it is
#: neither taken as a unit nor dropped silently (E.D.'s rule: a unit number is
#: never changed nor made up).
_MAYBE_A_UNIT_BEFORE = re.compile(
    r"\b(?:area|sector|settore|zone|zona)\s+[A-Za-z]{1,2}[\s,]*$", re.I)


def _bare_numbers(text: str) -> Tuple[List[Tuple[int, str]], List[Tuple[int, str]]]:
    """The bare numbers of `text` that are units, and those that MAY be."""
    units, doubtful = [], []
    for m in _BARE_NUMBER.finditer(text):
        before = text[max(0, m.start(1) - 16):m.start(1)]
        if _NOT_A_UNIT_BEFORE.search(before):
            continue
        (doubtful if _MAYBE_A_UNIT_BEFORE.search(before) else units).append(
            (m.start(1), m.group(1)))
    return units, doubtful


def _unit_numbers(text: str) -> List[Tuple[int, str]]:
    """`[(offset, number)]` of the units named in `text`, in order."""
    seen: Dict[int, str] = {}
    for m in _UNIT_REF.finditer(text):
        seen[m.start(1)] = m.group(1)
    for pos, number in _bare_numbers(text)[0]:
        seen.setdefault(pos, number)
    return sorted(seen.items())


def _doubtful_numbers(text: str) -> List[Tuple[int, str]]:
    """The numbers that may or may not be a unit (see `_MAYBE_A_UNIT_BEFORE`),
    not already named as units with their word."""
    named = {m.start(1) for m in _UNIT_REF.finditer(text)}
    return [(pos, n) for pos, n in _bare_numbers(text)[1] if pos not in named]


def _is_noun_cut(text: str, m: re.Match) -> bool:
    """«fills cut 2303»: «cut» before a number is the noun, not the verb."""
    word = m.group(1).lower()
    if word not in ("cut", "fill", "cover"):
        return False
    return bool(re.match(r"\s*\d", text[m.end():]))


def relations_in(text: str, *, active: str = "") -> Dict[str, List[Dict[str, Any]]]:
    """The relations a sentence says: `{"calls": [...], "uncertain": [...],
    "negated": [...]}` — each `{unit, relation, other}`.

    The subject is the first unit named BEFORE the first relation word; when
    none is (`«Covers SU 106»`, `«It covers US 106»`), the ACTIVE unit — the one
    the page shows above the button — is the subject, and the call says so
    (`from_active: True`). Every relation word takes the units named after it
    up to the next relation word: «cut units 2301 and 2302» is two calls.
    """
    folded = _fold(text)
    out: Dict[str, List[Dict[str, Any]]] = {"calls": [], "uncertain": [], "negated": []}
    numbers = _unit_numbers(folded)
    marks = [m for m in _SAID_RE.finditer(folded) if not _is_noun_cut(folded, m)]
    if not marks:
        return out
    before = [n for pos, n in numbers if pos < marks[0].start()]
    doubt_before = any(pos < marks[0].start() for pos, _ in _doubtful_numbers(folded))
    subject = before[0] if before else ("" if doubt_before else str(active or ""))
    from_active = not before and not doubt_before and bool(active)
    doubtful = bool(UNCERTAIN.search(folded))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(folded)
        others = [n for pos, n in numbers if m.end() <= pos < end and n != subject]
        relation = SAID_RELATIONS.get(m.group(1).lower())
        negated = bool(_NEGATION.search(folded[max(0, m.start() - 30):m.start()]))
        if not others and not negated:
            continue
        for other in others or [""]:
            call = {"unit": subject, "relation": relation, "other": other}
            if from_active:
                call["from_active"] = True
            if not subject:
                # A RELATION WITHOUT A SUBJECT — no unit before it and no active
                # unit on the page — is not proposed, not even as a note: «the
                # drone covers an area of 200 m²» names no unit at all.
                continue
            if negated:
                out["negated"].append(call)
            elif doubtful:
                out["uncertain"].append(call)
            else:
                out["calls"].append(call)
    return out


# ── the calls ────────────────────────────────────────────────────────────────

_KINDS = {"us": "US", "su": "US", "s.u.": "US", "u.s.": "US", "unit": "US",
          "unità": "US", "unita": "US", "layer": "US", "strato": "US",
          "usm": "USM", "wall": "USM", "muro": "USM", "usn": "USN", "usd": "USD",
          "usvs": "USVs", "usvn": "USVn"}

_QUANTITIES = None


def _quantities() -> Dict[str, str]:
    global _QUANTITIES
    if _QUANTITIES is None:
        said: Dict[str, str] = {}
        for q in catalogue().get("quantities") or []:
            for lang in ("en", "it"):
                if q.get(lang):
                    said[str(q[lang]).lower()] = q["id"]
            said[str(q["id"]).lower()] = q["id"]
        _QUANTITIES = said
    return _QUANTITIES


def _kind(text: str) -> str:
    m = re.search(r"\b(usv[sn]|usm|usn|usd|u\.?s\.?|s\.?u\.?|unit[aà]?|layer|strato|wall|muro)\b",
                  _fold(text), re.I)
    if not m:
        return "US"
    word = m.group(1).lower().replace(" ", "")
    return _KINDS.get(word, _KINDS.get(word.replace(".", ""), "US"))


#: the Italian names of the letters, as an engine writes them when the letter
#: is glued to «saggio»: «area bisaggio 4», «area besaggio 4», «area ci saggio»
_LETTER_NAMES = {
    "a": "A", "bi": "B", "be": "B", "ci": "C", "ce": "C", "di": "D", "de": "D",
    "e": "E", "effe": "F", "gi": "G", "ge": "G", "acca": "H", "i": "I",
    "elle": "L", "emme": "M", "enne": "N", "o": "O", "pi": "P", "pe": "P",
    "qu": "Q", "erre": "R", "esse": "S", "ti": "T", "te": "T", "u": "U",
    "vu": "V", "vi": "V", "zeta": "Z", "cappa": "K",
}
_AREA_AND_TRENCH = re.compile(
    r"\b(?:area|sector|settore|zone|zona)\s+([a-z]{1,5}?)[\s,]*saggio\b", re.I)


def _area(text: str) -> str:
    folded = _fold(text)
    # area and trench run together: «area bisaggio 4» is area B, trench 4
    m = _AREA_AND_TRENCH.search(folded)
    if m:
        letter = m.group(1).lower()
        if len(letter) == 1:
            return letter.upper()
        if letter in _LETTER_NAMES:
            return _LETTER_NAMES[letter]
    m = _AREA.search(folded)
    return m.group(1).upper() if m and len(m.group(1)) <= 2 else (m.group(1) if m else "")


@dataclass
class Reading:
    """What the rules made of a confirmed text."""

    #: `[{tool, arguments, readback_hint?}]` for the node's MCP tools
    calls: List[Dict[str, Any]] = field(default_factory=list)
    #: the closest phrase, and how close
    phrase: Optional[Dict[str, Any]] = None
    score: float = 0.0
    #: `rules` — the calls are complete; `llm` — the tool is known (or not),
    #: and the arguments are the switchboard's job
    path: str = "rules"
    #: the family the closest phrase belongs to (the closed choice for the model)
    family: str = ""
    #: what was said and is NOT proposed: a negated relation
    held: List[Dict[str, Any]] = field(default_factory=list)
    #: why the rules stopped, in a sentence
    why: str = ""

    @property
    def phrase_id(self) -> str:
        return phrase_key(self.phrase) if self.phrase else ""

    def as_dict(self) -> Dict[str, Any]:
        return {"calls": self.calls, "phrase": self.phrase_id,
                "score": round(self.score, 3), "path": self.path,
                "family": self.family, "held": self.held, "why": self.why}


def _note_text(text: str) -> str:
    return re.sub(r"\s+", " ", _fold(text)).strip()


def read(text: str, *, language: str = "", active: str = "", area: str = "",
         leave_out: Optional[Dict[str, Any]] = None) -> Reading:
    """The rules, on one confirmed text. See the module's docstring."""
    text = _note_text(text)
    phrase, score = closest(text, language=language, leave_out=leave_out)
    tool = ""
    if phrase is not None and score >= THRESHOLD and phrase.get("tool"):
        tool = str(phrase["tool"][0])
    found = Reading(phrase=phrase if score >= THRESHOLD else None, score=score,
                    family=family_of(tool) if tool else "")
    spoken_area = _area(text) or area
    if _CORRECT.search(text) and not _REMOVE.search(text):
        found.family, found.path = "F10", "llm"
        found.why = "a correction: the field and the value are the switchboard's"
        return found
    relations = relations_in(text, active=active)

    # A RELATION said in a sentence is read as a relation whatever phrase is
    # closest: the relation words are a closed list, and the sentence that
    # names two units with one of them between is not ambiguous.
    if (relations["calls"] or relations["uncertain"] or relations["negated"]) \
            and not (tool == "create_unit" and not relations["calls"]):
        if not tool or family_of(tool) != "F03":
            tool = "remove_relation" if _REMOVE.search(text) else "add_relation"
            found.family = "F03"
        if tool == "remove_relation" and relations["calls"]:
            found.calls = [{"tool": "remove_relation",
                            "arguments": _with_area(c, spoken_area),
                            "from_active": bool(c.get("from_active"))}
                           for c in relations["calls"]]
        elif tool in ("add_relation", "remove_relation"):
            found.calls = [{"tool": "add_relation",
                            "arguments": _with_area(c, spoken_area),
                            "from_active": bool(c.get("from_active"))}
                           for c in relations["calls"]]
        for c in relations["uncertain"]:
            unit = c.get("other") or c.get("unit")
            if unit:
                found.calls.append({"tool": "describe_unit", "uncertain": True,
                                    "arguments": _clean({"unit": unit,
                                                         "area": spoken_area,
                                                         "observations": text})})
        found.held = relations["negated"]
        if found.calls or found.held:
            return found

    # SAID WITH DOUBT, about a unit, and no relation in it: a note kept
    # uncertain on that unit — never a field, never an edge.
    if tool != "create_unit" and UNCERTAIN.search(text) and (
            relations["uncertain"] or _ABOUT_RELATION.search(text)):
        kept = observations(text, area=spoken_area)
        if kept:
            found.calls = kept
            found.family = "F02"
            return found

    if tool == "create_unit":
        numbers = _unit_numbers(text)
        if numbers:
            found.calls = [{"tool": "create_unit", "arguments": _clean({
                "kind": _kind(text), "number": int(numbers[0][1]),
                "area": spoken_area})}]
            return found
        found.why = ("a number that may not be a unit: asked, not proposed"
                     if _doubtful_numbers(text) else "no number in the sentence")
    elif tool in ("open_unit", "query_units") and not _unit_numbers(_fold(text)):
        # nessuna unità nominata: è una domanda sull'elenco
        found.calls = [{"tool": "query_units", "arguments": _clean(
            {"area": spoken_area})}]
        return found
    elif tool in ("open_unit", "query_units", "missing_fields", "delete_unit"):
        tool = "open_unit" if tool == "query_units" else tool
        unit = _first_unit(text, active)
        if unit:
            found.calls = [{"tool": tool, "arguments": _clean(
                {"unit": unit, "area": spoken_area})}]
            return found
        found.why = ("a number that may not be a unit: asked, not proposed"
                     if _doubtful_numbers(_fold(text)) else "no unit in the sentence")
    elif tool == "record_measurement":
        call = _measurement(text, active, spoken_area)
        if call:
            found.calls = [call]
            return found
        found.why = "the measurement is not in a form the rules read"
    elif tool == "cancel_last_proposal":
        found.calls = [{"tool": "cancel_last_proposal", "arguments": {}}]
        return found
    if found.why.startswith("a number that may not be a unit"):
        # not handed to the model either: it could take that number for the
        # unit. Nothing is proposed; the page shows why and the person says it
        # again with the unit's word.
        return found
    found.path = "llm"
    if not found.why:
        found.why = ("no phrase of the phrasebook is close enough"
                     if not tool else f"the arguments of {tool} are free words")
    return found


def observations(text: str, *, area: str = "") -> List[Dict[str, Any]]:
    """For the DIARY: a sentence that names units with their word («SU 107»)
    and says no relation becomes an observation proposed on each of them — or,
    if it is said with doubt, a note kept uncertain. Never an edge."""
    text = _note_text(text)
    if _SAID_RE.search(text) and relations_in(text)["calls"]:
        return []
    units = []
    for m in _UNIT_REF.finditer(_fold(text)):
        if m.group(1) not in units:
            units.append(m.group(1))
    doubtful = bool(UNCERTAIN.search(text))
    return [{"tool": "describe_unit", "uncertain": doubtful,
             "arguments": _clean({"unit": u, "area": _area(text) or area,
                                  "observations": text})}
            for u in units]


def _first_unit(text: str, active: str) -> str:
    folded = _fold(text)
    numbers = _unit_numbers(folded)
    if numbers:
        return numbers[0][1]
    # a number that may be a unit is not swapped for the active unit either:
    # the field is left empty rather than filled with the wrong unit
    if _doubtful_numbers(folded):
        return ""
    return str(active or "")


_MEASURE = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(cm|mm|metri|metres|meters|metre|meter|"
                      r"centimetri|centimetres|centimeters|m)?\b", re.I)
_ABOVE_SEA = re.compile(r"sea\s+level|s\.?\s?l\.?\s?m\.?|a\.?\s?s\.?\s?l\.?|livello\s+del\s+mare", re.I)


def _measurement(text: str, active: str, area: str) -> Optional[Dict[str, Any]]:
    lowered = _fold(text).lower()
    quantity = ""
    for said, qid in sorted(_quantities().items(), key=lambda kv: -len(kv[0])):
        if re.search(r"\b" + re.escape(said) + r"\b", lowered):
            quantity = qid
            break
    if not quantity:
        return None
    unit = _first_unit(text, active)
    after = lowered.split(next(s for s, q in _quantities().items() if q == quantity
                               and s in lowered), 1)[-1]
    m = _MEASURE.search(after)
    if not unit or not m:
        return None
    value = float(m.group(1).replace(",", "."))
    units = (m.group(2) or "").lower()
    units = {"metri": "m", "metres": "m", "meters": "m", "centimetri": "cm",
             "centimetres": "cm", "centimeters": "cm"}.get(units, units)
    units = {"metre": "m", "meter": "m"}.get(units, units)
    if quantity == "elevation" and _ABOVE_SEA.search(after):
        units = "m a.s.l."
    return {"tool": "record_measurement", "arguments": _clean({
        "unit": unit, "area": area, "quantity": quantity, "value": value,
        "units": units or "m"})}


def _with_area(call: Dict[str, Any], area: str) -> Dict[str, Any]:
    out = {k: v for k, v in call.items() if k in ("unit", "relation", "other")}
    if area:
        out["area"] = area
        out["other_area"] = area
    return out


def _clean(args: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in args.items() if v not in (None, "", [])}


def sentences(text: str) -> List[Tuple[int, int, str]]:
    """`[(start, end, sentence)]` — offsets into `text`, for the diary: each
    sentence is read on its own, and its place in the text is what is mapped
    back to the seconds of the recording."""
    out = []
    for m in re.finditer(r"[^.!?;\n]+[.!?;]?", text or ""):
        chunk = m.group(0)
        if chunk.strip():
            lead = len(chunk) - len(chunk.lstrip())
            out.append((m.start() + lead, m.end(), chunk.strip()))
    return out
