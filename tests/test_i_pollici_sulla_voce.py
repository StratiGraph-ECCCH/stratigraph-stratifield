"""I pollici e i commenti su ciò che StratiField ha sentito e capito
(MICRO, 1 gennaio 2027, T7.3; contratto del server: docs/AI-FEEDBACK.md).

1. La carta del nodo (`ai_feedback`) accende i pollici, per meccanismo; senza
   il blocco, o con `on: false`, o senza il meccanismo: niente pollici.
2. `POST /v1/voce/riscontro-ai` porta il riscontro a `POST /v1/ai-feedback`
   con il riferimento giusto (audio, proposte, frase, chiamata), il commento
   solo se c'è, e senza il consenso alla voce niente parole né audio.
3. Un 409 del nodo riallinea la carta; un nodo che non risponde è 502.
4. La pagina: due giudizi distinti, un tocco, il commento se lo si vuole, la
   conferma dell'azione mai bloccata, e in coda finché il nodo non risponde.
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

from app import carta, nodo                                      # noqa: E402
from app.intent import asking_as                                 # noqa: E402
from tests.test_consenso_e_interprete import (                   # noqa: E402,F401
    ARCHIVE, PAGE, _string)
from tests.test_la_porta_di_servizio_si_chiude import served     # noqa: E402,F401

ROOM = "scavo-b"
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "web" / "voce.js").read_text(encoding="utf-8")

CARD = {"on": True, "mechanisms": ["voice.transcription", "voice.understand", "ask"],
        "submit": "/v1/ai-feedback", "mine": "/v1/me/ai-feedback",
        "comment_max": 2000, "comment_required": False,
        "verdicts": ["up", "down"], "pseudonymous": True, "anonymous": False}


class Node:
    def __init__(self, ai_feedback=CARD, *, consent=True, archive=None, down=False):
        self.ai_feedback = ai_feedback
        self.consent = consent
        self.archive = archive
        self.down = down
        self.status = 201
        self.seen: List[Dict[str, Any]] = []
        self.cards = 0

    def __call__(self, method, url, body, bearer, timeout=15.0):
        self.seen.append({"method": method, "url": url, "body": body, "bearer": bearer})
        if self.down and not url.endswith("/v1/node"):
            raise nodo.NodeError("the node does not answer (URLError)")
        if url.endswith("/v1/node"):
            self.cards += 1
            card = {"service": "stratigraph-server"}
            if self.ai_feedback is not None:
                card["ai_feedback"] = self.ai_feedback
            if self.archive:
                card["voice"] = {"class": "C", "gpu": True, "archive": self.archive}
            return 200, card
        if url.endswith("/v1/me/voice-consent"):
            return 200, {"consent": self.consent, "default": True, "said": True}
        if url.endswith("/v1/ai-feedback") and method == "POST":
            return self.status, ({"id": "fb-1", "replaced": False}
                                 if self.status < 400 else {"detail": "switched off"})
        if "/v1/ai-feedback/" in url and method == "PATCH":
            return 200, {"id": url.rsplit("/", 1)[1]}
        return 404, {"detail": "no"}

    def posts(self):
        return [s for s in self.seen if s["url"].endswith("/v1/ai-feedback")
                and s["method"] == "POST"]


@pytest.fixture(autouse=True)
def fresh_cards():
    carta.forget()
    yield
    carta.forget()


def _client(monkeypatch, fake):
    import app.main as main_module
    from fastapi.testclient import TestClient

    def scope(_request):
        asking_as(server="http://node", bearer="the-persons-token", room=ROOM)
        return main_module.Scope(who=None, room=ROOM, server="http://node")

    monkeypatch.setattr(nodo, "TRANSPORT", fake)
    monkeypatch.setattr(main_module, "_voice_scope", scope)
    monkeypatch.setattr(main_module, "_scope", scope)
    return TestClient(main_module.app)


SAY = {"mechanism": "voice.understand", "verdict": "down",
       "comment": "ha creato 106, avevo detto 105",
       "ref": {"archive": "va-20270101T091403Z-3fa2c1d09b7e", "proposals": ["p1"],
               "phrase": "F01.create_unit.it.3", "path": "rules",
               "text": "crea l'unità 105"},
       "language": "it", "engine": "arc-asr"}


# ── 1 · la carta accende i pollici ──────────────────────────────────────────

def test_the_card_lights_only_the_mechanisms_stratifield_can_judge(monkeypatch):
    fake = Node()
    got = _client(monkeypatch, fake).get("/v1/voce/nodo").json()
    assert got["ai_feedback"] == {"mechanisms": ["voice.transcription", "voice.understand"],
                                  "comment_max": 2000, "comment_required": False}


@pytest.mark.parametrize("block", [
    None, {"on": False, "mechanisms": []},
    {"on": True, "mechanisms": ["ask"], "submit": "/v1/ai-feedback"},
    {"on": True, "mechanisms": ["voice.understand"]},
])
def test_no_block_off_or_not_listed_means_no_thumbs(monkeypatch, block):
    fake = Node(block)
    client = _client(monkeypatch, fake)
    assert client.get("/v1/voce/nodo").json()["ai_feedback"] is None
    got = client.post("/v1/voce/riscontro-ai", json=SAY)
    assert got.status_code == 409
    assert fake.posts() == []


def test_a_mechanism_the_node_did_not_list_is_not_sent(monkeypatch):
    fake = Node({**CARD, "mechanisms": ["voice.understand"]})
    client = _client(monkeypatch, fake)
    got = client.post("/v1/voce/riscontro-ai", json={**SAY, "mechanism": "voice.transcription"})
    assert got.status_code == 409 and fake.posts() == []


# ── 2 · il riscontro al nodo ────────────────────────────────────────────────

def test_a_thumb_goes_to_the_node_with_its_reference(monkeypatch):
    fake = Node()
    got = _client(monkeypatch, fake).post("/v1/voce/riscontro-ai", json=SAY)
    assert got.status_code == 200, got.text
    assert got.json() == {"ok": True, "id": "fb-1", "replaced": False}
    [sent] = fake.posts()
    assert sent["bearer"] == "the-persons-token"
    body = sent["body"]
    assert body["mechanism"] == "voice.understand" and body["verdict"] == "down"
    assert body["comment"] == "ha creato 106, avevo detto 105"
    assert body["ref"] == SAY["ref"]
    assert (body["room"], body["language"], body["engine"]) == (ROOM, "it", "arc-asr")
    assert body["client"].startswith("stratifield/")


def test_a_thumb_without_a_comment_is_a_feedback_without_the_key(monkeypatch):
    fake = Node()
    got = _client(monkeypatch, fake).post("/v1/voce/riscontro-ai", json={
        "mechanism": "voice.transcription", "verdict": "up",
        "ref": {"text": "crea l'unità 105", "junk": "x", "path": "maybe"}})
    assert got.status_code == 200
    body = fake.posts()[0]["body"]
    assert "comment" not in body
    assert body["ref"] == {"text": "crea l'unità 105"}


def test_the_comment_is_cut_at_the_nodes_ceiling(monkeypatch):
    fake = Node({**CARD, "comment_max": 10})
    _client(monkeypatch, fake).post("/v1/voce/riscontro-ai", json={
        **SAY, "comment": "x" * 50})
    assert fake.posts()[0]["body"]["comment"] == "x" * 10


def test_a_wrong_verdict_is_refused_here(monkeypatch):
    fake = Node()
    got = _client(monkeypatch, fake).post("/v1/voce/riscontro-ai",
                                          json={**SAY, "verdict": "meh"})
    assert got.status_code == 400 and fake.posts() == []


def test_the_thumb_follows_the_consent_to_the_voice(monkeypatch):
    fake = Node(consent=False, archive=ARCHIVE)
    got = _client(monkeypatch, fake).post("/v1/voce/riscontro-ai", json=SAY)
    assert got.status_code == 200
    ref = fake.posts()[0]["body"]["ref"]
    assert "text" not in ref and "archive" not in ref
    assert ref["proposals"] == ["p1"] and ref["phrase"] == "F01.create_unit.it.3"


def test_with_the_consent_the_words_and_the_recording_go(monkeypatch):
    fake = Node(consent=True, archive=ARCHIVE)
    _client(monkeypatch, fake).post("/v1/voce/riscontro-ai", json=SAY)
    ref = fake.posts()[0]["body"]["ref"]
    assert ref["text"] and ref["archive"].startswith("va-")


def test_the_comment_or_the_thumb_is_changed_with_a_patch(monkeypatch):
    fake = Node()
    client = _client(monkeypatch, fake)
    got = client.patch("/v1/voce/riscontro-ai/fb-81f2", json={"comment": " meglio così "})
    assert got.status_code == 200
    [p] = [s for s in fake.seen if s["method"] == "PATCH"]
    assert p["url"] == "http://node/v1/ai-feedback/fb-81f2"
    assert p["body"] == {"comment": "meglio così"}
    assert client.patch("/v1/voce/riscontro-ai/../x", json={"comment": "a"}).status_code in (400, 404, 405)
    assert client.patch("/v1/voce/riscontro-ai/nope", json={"comment": "a"}).status_code == 400
    assert client.patch("/v1/voce/riscontro-ai/fb-1", json={}).status_code == 400


# ── 3 · quando il nodo dice no o non risponde ───────────────────────────────

def test_a_409_from_the_node_reads_the_card_again(monkeypatch):
    fake = Node()
    client = _client(monkeypatch, fake)
    client.get("/v1/voce/nodo")
    assert fake.cards == 1
    fake.status = 409
    assert client.post("/v1/voce/riscontro-ai", json=SAY).status_code == 409
    fake.ai_feedback = {"on": False, "mechanisms": []}
    assert client.get("/v1/voce/nodo").json()["ai_feedback"] is None
    assert fake.cards == 2


def test_a_node_that_does_not_answer_is_a_502_so_the_page_keeps_it_waiting(monkeypatch):
    fake = Node()
    client = _client(monkeypatch, fake)
    client.get("/v1/voce/nodo")
    fake.down = True
    assert client.post("/v1/voce/riscontro-ai", json=SAY).status_code == 502


def test_the_thumbs_never_touch_the_confirmation():
    confirm = JS.split("async function confirmAction()")[1].split("async function editAction")[0]
    assert "queueFeedback" not in confirm and "riscontro-ai" not in confirm
    assert "/v1/voce/riscontro-ai" in JS


def test_the_strings_are_in_both_languages_and_say_pseudonym_not_anonymous():
    keys = re.findall(r'"(v\.fb_[a-z_]+)"', JS)
    assert keys
    for key in set(keys):
        assert HTML.count(f'"{key}":') == 2, key
    assert "pseudonym" in _string("en", "v.fb_privacy")
    assert "pseudonimo" in _string("it", "v.fb_privacy")
    # the feedback may be linked to the voice recording, same pseudonym, only with consent
    assert "linked to it under the same pseudonym" in _string("en", "v.fb_privacy")
    assert "registrazione della voce" in _string("it", "v.fb_privacy")
    assert "stesso pseudonimo" in _string("it", "v.fb_privacy")
    assert "anonym" not in _string("en", "v.fb_privacy").replace("not anonymous", "")


# ── 4 · la pagina ───────────────────────────────────────────────────────────

KEYS = ("v.start", "v.stop", "v.confirm_text", "v.confirm", "v.again", "v.kept",
        "v.fb_heard", "v.fb_understood", "v.fb_up", "v.fb_down", "v.fb_comment",
        "v.fb_comment_edit", "v.fb_comment_ph", "v.fb_comment_send", "v.fb_privacy",
        "v.fb_thanks", "v.fb_waiting")


def _drive(served, body, *, ai=CARD, archive=True, statuses=None, lang="en"):
    from playwright.sync_api import sync_playwright
    from tests.test_la_cache_e_sempre_fresca import _chrome, _until

    strings = {k: _string(lang, k) for k in KEYS}
    sent: List[Dict[str, Any]] = []
    patched: List[Dict[str, Any]] = []
    filed: List[Dict[str, Any]] = []
    plan = list(statuses or [])

    def fulfil(route, data, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(data))

    def card(route):
        out = {"class": "C", "gpu": True, "archive": None, "consent": None,
               "ai_feedback": ai}
        if archive:
            out["archive"] = {"on": True, "disclaimer": {"version": "v", "text": "x", "url": ""}}
            out["consent"] = {"consent": True, "changeable": True}
        fulfil(route, out)

    def riscontro(route):
        if route.request.method == "PATCH":
            patched.append({"url": route.request.url.rsplit("/", 1)[1],
                            **json.loads(route.request.post_data)})
            return fulfil(route, {"ok": True})
        status = plan.pop(0) if plan else 200
        if status == 200:
            sent.append(json.loads(route.request.post_data))
            return fulfil(route, {"ok": True, "id": f"fb-{len(sent)}"})
        fulfil(route, {"detail": "no"}, status)

    with sync_playwright() as p:
        browser = _chrome(p)
        page = browser.new_context(service_workers="block").new_page()
        page.add_init_script("localStorage.setItem('stratifield:voce.mode.v1', 'command');"
                             "localStorage.setItem('stratifield:voce.notice.v1:http://node', 'v')")
        page.route("**/__voce.html", lambda r: r.fulfill(
            status=200, content_type="text/html",
            body=PAGE % {"strings": json.dumps(strings), "lang": lang}))
        page.route("**/health", lambda r: fulfil(r, {"voice": {
            "stream": {"available": True, "mock": False, "engine": "arc-asr"},
            "offline": {"available": False}}}))
        page.route("**/v1/room/places", lambda r: fulfil(r, {"places": []}))
        page.route("**/v1/voce/nodo*", card)
        page.route("**/v1/voce/riscontro-ai**", riscontro)
        page.route("**/v1/voce/proponi", lambda r: fulfil(r, {
            "text": "crea l'unità 105", "path": "llm", "phrase": "", "call_ref": "call-7",
            "proposals": [{"id": "p1", "tool": "create_unit", "readback": "US 105",
                           "arguments": {"kind": "US", "number": 105}}]}))
        page.route("**/v1/voce/proposte/p1", lambda r: fulfil(r, {"ok": True}))
        page.route("**/v1/voce/archivio", lambda r: (
            filed.append(json.loads(r.request.post_data)),
            fulfil(r, {"ok": True, "kept": True, "id": "va-20270101T091403Z-3fa2c1d09b7e"})))
        page.goto(served + "__voce.html")
        _until(page, "() => { const b = document.getElementById('voce-start');"
                     " return b && !b.disabled; }")
        body(page, _until, sent, patched, filed)
        browser.close()


def _to_text(page, _until):
    page.click("#voce-start")
    _until(page, "() => Boolean(document.getElementById('voce-stop'))")
    _until(page, "() => window.SENT.length > 0")          # the socket is open
    page.click("#voce-stop")
    _until(page, "() => Boolean(document.getElementById('voce-text'))")


def test_two_thumbs_a_tap_each_and_the_confirmation_is_never_in_the_way(served):
    def body(page, _until, sent, patched, filed):
        _to_text(page, _until)
        # the words: the first judgement, beside the heard text, before any action
        assert page.locator(".voce-ai").count() == 1
        assert page.locator(".voce-ai").get_attribute("data-mech") == "voice.transcription"
        page.click(".voce-ai [data-thumb=up]")
        _until(page, "() => document.querySelector('.voce-ai .voce-thanks')")
        page.click("#voce-confirm-text")
        _until(page, "() => Boolean(document.getElementById('voce-confirm'))")
        # the action: the second, apart, on the proposal, and Confirm still there
        assert page.locator(".voce-ai[data-mech='voice.understand']").count() == 1
        page.click(".voce-ai[data-mech='voice.understand'] [data-thumb=down]")
        _until(page, "() => document.querySelector(\".voce-ai[data-mech='voice.understand'] .voce-thanks\")")
        assert page.locator("#voce-confirm").is_enabled()
        page.click("#voce-confirm")
        _until(page, "() => Boolean(document.getElementById('voce-outcome'))")
        # the outcome shows both, already judged
        assert page.locator("#voce-outcome .voce-ai").count() == 2
        _until(page, "() => true")
        for _ in range(60):
            if len(sent) == 2:
                break
            page.wait_for_timeout(50)
        assert len(sent) == 2, sent
        heard = next(x for x in sent if x["mechanism"] == "voice.transcription")
        understood = next(x for x in sent if x["mechanism"] == "voice.understand")
        assert heard["verdict"] == "up" and heard["comment"] == ""
        assert heard["ref"] == {"text": "crea l'unità 105"}
        assert understood["verdict"] == "down"
        assert understood["ref"]["proposals"] == ["p1"]
        assert understood["ref"]["path"] == "llm" and understood["ref"]["call"] == "call-7"
        assert understood["language"] == "en"
        assert filed and filed[0]["outcome"] == "confirmed"

    _drive(served, body)


def test_the_comment_opens_only_on_request_and_is_short(served):
    def body(page, _until, sent, patched, filed):
        _to_text(page, _until)
        assert page.locator(".voce-comment").count() == 0
        page.click(".voce-ai [data-thumb=down]")
        _until(page, "() => document.querySelector('.voce-comment-open')")
        assert page.locator(".voce-comment").count() == 0          # not opened by the tap
        page.fill("#voce-text", "crea l'unità 106")               # the text being corrected
        page.click(".voce-comment-open")
        _until(page, "() => document.querySelector('.voce-comment')")
        assert page.locator(".voce-comment").get_attribute("maxlength") == "2000"
        assert page.locator(".voce-fb-privacy").count() == 1
        page.fill(".voce-comment", "sentito 105 invece di 106")
        page.click(".voce-comment-send")
        for _ in range(60):
            if patched:
                break
            page.wait_for_timeout(50)
        assert patched == [{"url": "fb-1", "verdict": "down", "comment": "sentito 105 invece di 106"}]
        assert len(sent) == 1 and sent[0]["comment"] == ""
        # the tap did not lose what the person was correcting
        assert page.locator("#voce-text").input_value() == "crea l'unità 106"

    _drive(served, body)


def test_a_node_without_feedback_shows_no_thumbs_and_nothing_is_sent(served):
    def body(page, _until, sent, patched, filed):
        _to_text(page, _until)
        page.click("#voce-confirm-text")
        _until(page, "() => Boolean(document.getElementById('voce-confirm'))")
        page.click("#voce-confirm")
        _until(page, "() => Boolean(document.getElementById('voce-outcome'))")
        assert page.locator(".voce-ai").count() == 0
        assert sent == [] and patched == []

    _drive(served, body, ai=None)


def test_without_the_network_the_thumb_waits_in_the_queue_and_goes_when_the_node_answers(served):
    def body(page, _until, sent, patched, filed):
        _to_text(page, _until)
        page.click(".voce-ai [data-thumb=up]")
        _until(page, "() => document.querySelector('.voce-ai .voce-thanks')")
        assert page.locator(".voce-ai .voce-thanks").inner_text() == _string("en", "v.fb_waiting")
        queue = json.loads(page.evaluate(
            "localStorage.getItem('stratifield:voce.riscontri.v1')"))
        assert len(queue) == 1 and queue[0]["verdict"] == "up"
        assert sent == []
        # the person adds a comment while still waiting: it joins the queued thumb
        page.click(".voce-comment-open")
        page.fill(".voce-comment", "peccato")
        page.click(".voce-comment-send")
        # the node answers again
        page.evaluate("window.dispatchEvent(new Event('online'))")
        for _ in range(60):
            if sent:
                break
            page.wait_for_timeout(50)
        assert len(sent) == 1 and sent[0]["comment"] == "peccato"
        assert patched == []
        _until(page, "() => !localStorage.getItem('stratifield:voce.riscontri.v1')")

    _drive(served, body, statuses=[502])


def test_a_409_from_the_node_hides_the_thumbs_and_drops_the_queue(served):
    def body(page, _until, sent, patched, filed):
        _to_text(page, _until)
        page.click(".voce-ai [data-thumb=down]")
        _until(page, "() => document.querySelectorAll('.voce-ai').length === 0")
        assert page.evaluate("localStorage.getItem('stratifield:voce.riscontri.v1')") is None
        page.click("#voce-confirm-text")                # the flow goes on
        _until(page, "() => Boolean(document.getElementById('voce-confirm'))")
        assert page.locator(".voce-ai").count() == 0

    _drive(served, body, statuses=[409])
