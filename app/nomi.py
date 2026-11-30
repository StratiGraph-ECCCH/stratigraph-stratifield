"""UN NOME SOLO — the variables are called StratiField, and the old names still work.

The component is StratiField. Until 30 November 2026 its variables carried the
nickname (`EM_CHATBOT_*`); from then on each one is `EM_STRATIFIELD_*`, and the
old spelling is an ALIAS, read second:

* the new name is read first, the old one after, in this order and never the
  other way round — so with both set the new one wins;
* no old name is removed in this round: a `.env` written this morning on a node
  at the CNR or in Poznań keeps working tomorrow without anybody knowing;
* a process that starts with ONLY old names says so in ONE line of WARNING
  (`warn_old_names`), once per process — not one per variable, not per request.

`_env` lived in `app/auth.py` and was already exactly this reader (first
non-empty among the names, in order). It moved here because the writer, the
speech engine, the intent model and `main` need it too — one reader, not two.
"""

from __future__ import annotations

import logging
import os
from typing import List, Mapping, Optional

log = logging.getLogger("stratifield.nomi")

NEW_PREFIX = "EM_STRATIFIELD_"
OLD_PREFIX = "EM_CHATBOT_"

#: Every variable this repository renamed. `TRANSLATE` is not read anywhere (the
#: translator is the intent model, see `main.TRANSLATOR`); it is listed because
#: the round's list names it, and an alias costs nothing.
RENAMED = (
    "CONTAINER", "TOKEN", "WHISPER_MODEL", "ROOM", "HANDOFF",
    "INTENT_ENDPOINT", "INTENT_MODEL", "INTENT_FALLBACK", "INTENT_TIMEOUT",
    "ALLOW_ANON", "STUDY", "CLIENT_ID", "TRANSLATE", "SCOPE", "REDIRECT_URI",
)


def _env(*names: str, environ: Optional[Mapping[str, str]] = None) -> str:
    """First non-empty value among *names*. The order is the precedence: an
    explicit StratiField variable wins over one inherited from Heriverse's realm
    configuration, and a new name wins over its old alias."""
    source = os.environ if environ is None else environ
    for name in names:
        value = (source.get(name) or "").strip()
        if value:
            return value
    return ""


def new(suffix: str) -> str:
    return NEW_PREFIX + suffix


def old(suffix: str) -> str:
    return OLD_PREFIX + suffix


def stratifield(suffix: str, environ: Optional[Mapping[str, str]] = None,
                default: str = "") -> str:
    """`EM_STRATIFIELD_<suffix>`, else `EM_CHATBOT_<suffix>`, else *default*."""
    return _env(new(suffix), old(suffix), environ=environ) or default


def read(name: str, environ: Optional[Mapping[str, str]] = None,
         default: str = "") -> str:
    """Read a variable by its NEW full name (`EM_STRATIFIELD_X`), with the old
    `EM_CHATBOT_X` as alias. For modules that keep the name in a constant."""
    if not name.startswith(NEW_PREFIX):
        return _env(name, environ=environ) or default
    return stratifield(name[len(NEW_PREFIX):], environ, default)


#: The image's own default for the container (the Dockerfile sets it). Read
#: BENEATH both names, so neither an old `.env` nor a new one is overridden by
#: the image, and a node that set nothing is not warned about a name it never
#: wrote.
CONTAINER_DEFAULT_VAR = "EM_STRATIFIELD_CONTAINER_DEFAULT"


def container_path(environ: Optional[Mapping[str, str]] = None) -> str:
    """The node's own container: new name, old name, image default, dev path."""
    return (stratifield("CONTAINER", environ)
            or _env(CONTAINER_DEFAULT_VAR, environ=environ)
            or "data/scavo.em.json")


def only_old_names(environ: Optional[Mapping[str, str]] = None) -> List[str]:
    """The old names that are set while their new name is not."""
    source = os.environ if environ is None else environ
    return [old(s) for s in RENAMED
            if (source.get(old(s)) or "").strip()
            and not (source.get(new(s)) or "").strip()]


_warned = False


def warn_old_names(environ: Optional[Mapping[str, str]] = None) -> bool:
    """One WARNING line, once per process, listing the old names found alone.
    Returns True when it spoke."""
    global _warned
    if _warned:
        return False
    found = only_old_names(environ)
    if not found:
        return False
    _warned = True
    log.warning(
        "old variable names (they still work, nothing to do today): %s — "
        "StratiField now calls them %s",
        ", ".join(found),
        ", ".join(NEW_PREFIX + n[len(OLD_PREFIX):] for n in found))
    return True


def _reset_for_tests() -> None:
    global _warned
    _warned = False

