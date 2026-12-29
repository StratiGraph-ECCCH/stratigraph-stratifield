"""Il modo della voce secondo la classe del nodo, e il primo diario che scarica
(MICRO, 29 dicembre 2026, T7.3).

1. The command mode depends on the node's class: `rec` on a CPU (class A),
   `both` on a GPU (class C). Written in the guide with the measures. ARC
   does not say anywhere whether its engine runs on a CPU or a GPU, and the
   node does not guess from timings; `auto` came in the afternoon, from the
   StratiGraph node's card.
2. The first diary on a new node makes ARC download ~3.5 GB of models before
   it transcribes. The node waits long enough for that (15 minutes, not 2),
   and the page says why it may take minutes instead of looking stuck.
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
from typing import Any, Dict, List

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import arc                                             # noqa: E402
from tests.test_la_porta_di_servizio_si_chiude import served   # noqa: E402,F401

OFFLINE = "http://arc:5011"
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")


# ── 1 · the mode by the node's class ───────────────────────────────────────

def test_auto_came_later_from_the_nodes_card_and_a_wrong_mode_is_still_refused():
    # 29 Dec 2026, afternoon: ARC still does not say CPU or GPU, but the
    # StratiGraph node's card does (`voice.class`, `voice.gpu`): `auto` reads it
    # (tests/test_consenso_e_interprete.py). A mode not on the list is refused.
    assert arc.COMMAND_MODES == ("rec", "stream", "both", "auto")
    assert arc.DEFAULT_COMMAND_MODE == "rec"
    with pytest.raises(ValueError, match="not one of rec, stream, both, auto"):
        arc.streaming_from_env({"EM_STRATIFIELD_ARC_STREAM_URL": "ws://arc:8020/ws",
                                "EM_STRATIFIELD_ARC_COMMAND_MODE": "gpu"})


@pytest.mark.parametrize("doc", ["VOICE.md", "RUNNING.md"])
def test_the_guide_says_which_mode_for_which_class_with_the_measures(doc):
    text = (ROOT / "docs" / doc).read_text(encoding="utf-8")
    assert "EM_STRATIFIELD_ARC_COMMAND_MODE" in text
    for measure in ("3.49 s", "0.73 s", "0.56 s", "4.9 s"):
        assert measure in text, (doc, measure)
    assert re.search(r"class A[^\n]*`rec`", text), doc
    assert re.search(r"class C[^\n]*`both`", text), doc


# ── 2 · the first diary: the node waits for the model ─────────────────────

def _offline(statuses: List[str], calls: List[Dict[str, Any]], **kw: Any):
    answers = iter(statuses)
    waited: List[float] = []

    def http(method, url, *, timeout, raw=False, files=None, fields=None):
        calls.append({"method": method, "url": url})
        if raw:
            return b"OggS", "audio/webm"
        if url.endswith("/upload_audio"):
            return {"id": 7, "transcription_status": "NOT_TRANSCRIBED"}
        if "/transcribe/" in url:
            return {"message": "ok"}
        if method == "DELETE":
            return {"message": "deleted"}
        status = next(answers)
        told: Dict[str, Any] = {"id": 7, "transcription_status": status}
        if status == "TRANSCRIBED":
            told["transcript"] = [{"start": 0.0, "end": 2.0, "text": " US 105 copre US 106."}]
        return told

    engine = arc.ArcOffline(OFFLINE, http=http, sleep=waited.append, poll=2, **kw)
    return engine, waited


def test_the_default_wait_covers_a_first_job_that_downloads_the_model():
    """Simulated: ARC keeps the job IN_PROGRESS for 8 minutes (the model being
    downloaded), then transcribes. The old 2-minute wait gave up at 120 s."""
    calls: List[Dict[str, Any]] = []
    engine, waited = _offline(["IN_PROGRESS"] * 240 + ["TRANSCRIBED"], calls)
    assert engine.timeout == arc.DEFAULT_OFFLINE_TIMEOUT == 900.0
    heard = engine.transcribe_url("http://node/a", language="it")
    assert heard.text == "US 105 copre US 106."
    assert sum(waited) == 480
    assert calls[-1]["method"] == "DELETE"          # ARC's copy goes, as before


def test_a_job_longer_than_the_wait_still_says_so_and_is_left_to_arc():
    calls: List[Dict[str, Any]] = []
    engine, _ = _offline(["IN_PROGRESS"] * 1000, calls, timeout=60)
    with pytest.raises(arc.ArcError, match="has not finished after 60 s"):
        engine.transcribe_url("http://node/a")
    assert not any(c["method"] == "DELETE" for c in calls)


@pytest.mark.parametrize("said, expected", [("", 900.0), ("1800", 1800.0), ("45.5", 45.5)])
def test_the_wait_is_a_setting_of_the_node(said, expected):
    env = {"EM_STRATIFIELD_ARC_OFFLINE_URL": OFFLINE}
    if said:
        env["EM_STRATIFIELD_ARC_OFFLINE_TIMEOUT"] = said
    assert arc.offline_from_env(env).timeout == expected


@pytest.mark.parametrize("said", ["ten minutes", "0", "-5"])
def test_a_wait_that_is_not_seconds_is_refused_at_start(said):
    with pytest.raises(ValueError, match="EM_STRATIFIELD_ARC_OFFLINE_TIMEOUT"):
        arc.offline_from_env({"EM_STRATIFIELD_ARC_OFFLINE_URL": OFFLINE,
                              "EM_STRATIFIELD_ARC_OFFLINE_TIMEOUT": said})


def test_the_waiting_text_is_in_both_languages():
    for key in ("d.waited", "d.first_model"):
        assert HTML.count(f'"{key}":') == 2, key           # STRINGS.en and .it
    assert "3.5 GB" in _string("en", "d.first_model")
    assert "3,5 GB" in _string("it", "d.first_model")
    assert "{s}" in _string("en", "d.waited") and "{s}" in _string("it", "d.waited")


def _string(lang: str, key: str) -> str:
    # STRINGS.en comes first in index.html, STRINGS.it second
    found = re.findall(rf'^\s*"{re.escape(key)}": "(.*)",$', HTML, re.M)
    return found[0 if lang == "en" else 1]


# ── 2 · the page, against a fake offline engine that takes its time ──────

PAGE = """<!doctype html><meta charset="utf-8"><div id="voce"></div>
<script>
  const STR = %(strings)s;
  window.SG = {
    locale: "%(lang)s", node: ".", where: () => ({ room: "saggio-b" }),
    t: (k, v) => (STR[k] || k).replace(/\\{(\\w+)\\}/g, (_, n) => (v || {})[n]),
    request: (path, init) => fetch(path, init),
  };
</script>
<script type="module">
  import { mount } from "./voce.js";
  window.VOCE = mount({ host: document.getElementById("voce") });
</script>"""


@pytest.mark.parametrize("lang", ["en", "it"])
def test_the_page_says_why_the_first_diary_takes_minutes(served, lang):
    from playwright.sync_api import sync_playwright
    from tests.test_la_cache_e_sempre_fresca import _chrome, _until

    strings = {k: _string(lang, k) for k in
               ("d.record", "d.stop_save", "d.send", "d.transcribing",
                "d.waited", "d.first_model", "d.ready")}
    held: List[Any] = []

    def fulfil(route, body):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    with sync_playwright() as p:
        browser = _chrome(p)
        page = browser.new_context(service_workers="block").new_page()
        page.add_init_script("localStorage.setItem('stratifield:voce.mode.v1', 'diary')")
        page.route("**/__voce.html", lambda r: r.fulfill(
            status=200, content_type="text/html",
            body=PAGE % {"strings": json.dumps(strings), "lang": lang}))
        page.route("**/health", lambda r: fulfil(r, {"voice": {
            "stream": {"available": False},
            "offline": {"available": True, "mock": False}}}))
        page.route("**/v1/room/places", lambda r: fulfil(r, {"places": []}))
        page.route("**/v1/diario", lambda r: fulfil(r, {"diaries": [], "commands": 0}))
        page.route("**/v1/voce/registrazione", lambda r: fulfil(r, {"ref": "rec-1"}))
        # the fake offline engine: it does not answer until the test says so
        page.route("**/v1/diario/rec-1/trascrivi", lambda r: held.append(r))
        page.clock.install()
        page.goto(served + "__voce.html")

        _until(page, "() => Boolean(document.getElementById('voce-record'))")
        page.click("#voce-record")
        _until(page, "() => Boolean(document.getElementById('voce-stop-save'))")
        page.click("#voce-stop-save")
        _until(page, "() => { const b = document.getElementById('voce-send');"
                     " return b && !b.disabled; }")
        page.click("#voce-send")
        _until(page, "() => Boolean(document.getElementById('voce-wait'))")
        assert held, "the page asked the node to transcribe"

        # the first seconds: a clock, not yet the reason
        page.clock.run_for(3000)
        wait = page.locator("#voce-wait")
        assert wait.get_attribute("role") == "status"
        assert strings["d.waited"].replace("{s}", "3") in wait.inner_text()
        assert page.locator(".voce-first-model").is_hidden()

        # minutes into the first job: the reason is said, the seconds go on
        page.clock.run_for(180_000)
        assert strings["d.waited"].replace("{s}", "183") in wait.inner_text()
        assert page.locator(".voce-first-model").is_visible()
        assert page.locator(".voce-first-model").inner_text() == strings["d.first_model"]

        # the engine answers: the wait goes, the draft comes
        fulfil(held[0], {"ok": True, "ref": "rec-1", "version": 1, "engine": "arc",
                         "text": "US 105 copre US 106.", "segments": []})
        _until(page, "() => Boolean(document.getElementById('voce-transcript'))")
        assert page.locator("#voce-wait").count() == 0
        assert page.evaluate("document.getElementById('voce-transcript').innerText") \
            .startswith(strings["d.ready"])
        browser.close()
