"""UN NOME SOLO (30 November 2026) — StratiField's variables, path and service name.

The component is StratiField; its variables were `EM_CHATBOT_*`. What this file
defends:

1. for every renamed variable the NEW name wins, the OLD name works alone, and
   with both set the new one wins — read in that order, never the other;
2. a process that finds only old names says so in ONE WARNING line, once;
3. the four names that keep the nickname ON PURPOSE are still literally in the
   code — a guard that fires if somebody "tidies" them;
4. `/health` says `service: "stratifield"` (and, for now, the name it had).
"""

from __future__ import annotations

import logging
import re
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import nomi                                              # noqa: E402

LISTED = ("CONTAINER", "TOKEN", "WHISPER_MODEL", "ROOM", "HANDOFF",
          "INTENT_ENDPOINT", "INTENT_MODEL", "INTENT_FALLBACK",
          "INTENT_TIMEOUT", "ALLOW_ANON", "STUDY", "CLIENT_ID", "TRANSLATE",
          "SCOPE", "REDIRECT_URI")


# ── 1. the new name wins, the old one works alone ────────────────────────────

def test_the_list_is_the_round_s_list():
    assert set(nomi.RENAMED) == set(LISTED)


@pytest.mark.parametrize("suffix", LISTED)
def test_new_wins_old_works_alone_both_new_wins(suffix):
    new, old = f"EM_STRATIFIELD_{suffix}", f"EM_CHATBOT_{suffix}"
    assert nomi.stratifield(suffix, {new: "nuovo"}) == "nuovo"
    assert nomi.stratifield(suffix, {old: "vecchio"}) == "vecchio"
    assert nomi.stratifield(suffix, {new: "nuovo", old: "vecchio"}) == "nuovo"
    # an EMPTY new name is not a value: the old one still answers
    assert nomi.stratifield(suffix, {new: "  ", old: "vecchio"}) == "vecchio"
    assert nomi.stratifield(suffix, {}) == ""
    assert nomi.read(new, {old: "vecchio"}) == "vecchio"


def test_no_module_reads_an_old_name_directly():
    """Every read goes through `app/nomi.py`. An `env.get("EM_CHATBOT_…")` left
    somewhere would be a variable whose new name silently does nothing."""
    pattern = re.compile(
        r"""(?:environ|env|source)\s*(?:\.get\(|\[)\s*["']EM_CHATBOT_""")
    offenders = [str(p.relative_to(ROOT)) for p in (ROOT / "app").rglob("*.py")
                 if pattern.search(p.read_text(encoding="utf-8"))]
    assert offenders == []


def test_the_call_sites_honour_both_names(tmp_path, monkeypatch):
    from app import auth, intent, writer

    for env in ({"EM_CHATBOT_ALLOW_ANON": "1"}, {"EM_STRATIFIELD_ALLOW_ANON": "1"}):
        assert auth.load_settings(env).anon_declared is True
    assert auth.load_settings({"EM_STRATIFIELD_ALLOW_ANON": "0",
                               "EM_CHATBOT_ALLOW_ANON": "1"}).anon_declared is False

    assert intent._timeout_from({"EM_CHATBOT_INTENT_TIMEOUT": "5"}) == 5.0
    assert intent._timeout_from({"EM_CHATBOT_INTENT_TIMEOUT": "5",
                                 "EM_STRATIFIELD_INTENT_TIMEOUT": "3"}) == 3.0

    old_c, new_c = tmp_path / "vecchio.em.json", tmp_path / "nuovo.em.json"
    w = writer.writer_from_env({"EM_CHATBOT_CONTAINER": str(old_c)})
    assert Path(w.path) == old_c
    w = writer.writer_from_env({"EM_CHATBOT_CONTAINER": str(old_c),
                                "EM_STRATIFIELD_CONTAINER": str(new_c)})
    assert Path(w.path) == new_c


def test_the_image_default_sits_beneath_both_names(tmp_path):
    image = str(tmp_path / "immagine.em.json")
    base = {nomi.CONTAINER_DEFAULT_VAR: image}
    assert nomi.container_path(base) == image
    assert nomi.container_path({**base, "EM_CHATBOT_CONTAINER": "a"}) == "a"
    assert nomi.container_path({**base, "EM_STRATIFIELD_CONTAINER": "b",
                                "EM_CHATBOT_CONTAINER": "a"}) == "b"
    # …and the image's own default is not an old name to warn about
    assert nomi.only_old_names(base) == []


# ── 2. one WARNING, once ─────────────────────────────────────────────────────

def test_old_names_alone_warn_once_in_one_line(caplog):
    nomi._reset_for_tests()
    env = {"EM_CHATBOT_ROOM": "r", "EM_CHATBOT_TOKEN": "t",
           "EM_CHATBOT_STUDY": "s", "EM_STRATIFIELD_STUDY": "s"}
    try:
        with caplog.at_level(logging.WARNING, logger="stratifield.nomi"):
            assert nomi.warn_old_names(env) is True
            assert nomi.warn_old_names(env) is False
            assert nomi.warn_old_names(env) is False
        records = [r for r in caplog.records if r.name == "stratifield.nomi"]
        assert len(records) == 1
        line = records[0].getMessage()
        assert "\n" not in line
        assert "EM_CHATBOT_ROOM" in line and "EM_STRATIFIELD_ROOM" in line
        assert "EM_CHATBOT_TOKEN" in line and "EM_STRATIFIELD_TOKEN" in line
        # STUDY has its new name too: not an old name ALONE
        assert "EM_CHATBOT_STUDY" not in line
    finally:
        nomi._reset_for_tests()


def test_new_names_only_say_nothing(caplog):
    nomi._reset_for_tests()
    with caplog.at_level(logging.WARNING, logger="stratifield.nomi"):
        assert nomi.warn_old_names({"EM_STRATIFIELD_ROOM": "r"}) is False
    assert not [r for r in caplog.records if r.name == "stratifield.nomi"]


# ── 3. the four names that stay, and stay on purpose ─────────────────────────

def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_the_id_namespace_is_untouched():
    from app.contract import TOOL_NAMESPACE
    assert '"https://w3id.org/stratigraph/chatbot/tool"' in _text("app/contract.py")
    assert TOOL_NAMESPACE == uuid.uuid5(
        uuid.NAMESPACE_URL, "https://w3id.org/stratigraph/chatbot/tool")


def test_the_oidc_audience_and_the_handoff_key_are_named_and_kept():
    handoff = _text("app/handoff.py")
    assert "`em-chatbot`" in handoff
    assert "`chatbot`" in handoff and "tool=chatbot" in handoff


def test_the_data_volume_keeps_its_name_and_its_mount_point():
    docker = _text("Dockerfile")
    assert "`chatbot_data`" in docker
    assert "/srv/chatbot-data" in docker


# ── the path ─────────────────────────────────────────────────────────────────

def test_the_workdir_is_new_and_the_old_path_is_a_link():
    docker = _text("Dockerfile")
    assert "WORKDIR /srv/stratifield\n" in docker
    assert "ln -s /srv/stratifield /srv/stratigraph-chatbot" in docker
    assert "WORKDIR /srv/stratigraph-chatbot" not in docker


# ── 4. /health ───────────────────────────────────────────────────────────────

def test_health_says_stratifield():
    from fastapi.testclient import TestClient
    from app import main as main_module
    body = TestClient(main_module.app).get("/health").json()
    assert body["service"] == "stratifield"
    assert body["service_was"] == "stratigraph-chatbot"
