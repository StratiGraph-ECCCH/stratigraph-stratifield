"""La voce in due tempi (NIGHT 18 dicembre 2026): rileggi il testo, poi conferma
l'azione — il comando, il diario, il frasario di stratigraph-templates, ARC.

Quello che si prova qui, in ordine:

1. il frasario è quello di stratigraph-templates, vendorizzato (`phrasebook/`),
   e le regole lo leggono: lo strumento lo dice la frase più vicina;
2. le regole riempiono gli argomenti dove sono parole di un elenco chiuso
   (tipi, rapporti, misure), e si fermano dove sono parole libere — e allora il
   testo va al centralino del nodo con gli strumenti della famiglia come scelta
   chiusa;
3. un rapporto incerto resta incerto (una nota, mai un arco), uno negato non si
   scrive;
4. la proposta va allo strumento MCP del nodo, col `source` completo, a nome di
   chi parla; la conferma è un tocco, mai la voce;
5. il modo della registrazione si dichiara (`command`/`diary`) e la
   trascrizione è una versione nuova, mai una riscrittura;
6. ARC: tutto ciò che dipende dal suo formato sta in `app/arc.py`, e il finto
   del dev-stack si dice finto;
7. il riconoscitore del browser non c'è più nella pagina.
"""

from __future__ import annotations

import json
import pathlib
import sys
from typing import Any, Dict, List

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import arc, frasario, nodo, voce                       # noqa: E402
from app.intent import asking_as                                # noqa: E402

DIGEST = "sha256:" + "ab" * 32
ROOM = "scavo-b"


# ── un nodo finto, al livello del trasporto ─────────────────────────────────

class FakeNode:
    """`nodo.TRANSPORT` sostituito: registra le chiamate e risponde come il nodo
    di `stratigraph-server` (MCP2/MCP3)."""

    def __init__(self) -> None:
        self.seen: List[Dict[str, Any]] = []
        self.model_answer = {"calls": []}
        self.counter = 0

    def __call__(self, method, url, body, bearer, timeout=15.0):
        self.seen.append({"method": method, "url": url, "body": body,
                          "bearer": bearer})
        if url.endswith("/v1/mcp"):
            name = body["params"]["name"]
            args = body["params"]["arguments"]
            if name in ("open_unit", "query_units", "missing_fields"):
                told = {"tool": name, "readback": {"en": f"{name} read"}}
            else:
                self.counter += 1
                told = {"proposed": f"p{self.counter}", "tool": name,
                        "risk": "delicate" if name == "remove_relation" else "normal",
                        "applied": False,
                        "readback": {"en": f"{name} {json.dumps(args, sort_keys=True)}",
                                     "it": f"{name} (it)"}}
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {
                "content": [{"type": "text", "text": json.dumps(told)}],
                "isError": False}}
        if url.endswith("/v1/ask"):
            return 200, {"answer": json.dumps(self.model_answer),
                         "answered_by": {"id": "ministral-3:8b", "runs_at": "node"},
                         "call_ref": "2026-12-18:abc"}
        if "/proposals" in url:
            return 200, {"applied": len((body or {}).get("ids") or [1])}
        if url.endswith("/recordings"):
            return 200, {"recordings": [
                {"ref": DIGEST, "mode": "diary", "transcripts": []},
                {"ref": "sha256:" + "cd" * 32, "mode": "command"}]}
        if url.endswith("/address"):
            return 200, {"url": "http://node/bytes?pass=emr_x", "signed_by": "node",
                         "expires_in": 300}
        if url.endswith("/v1/phrasebook/feedback"):
            return 200, {"kept": True, "phrase_known": body["phrase_id"] != "path:llm"}
        return 404, {"detail": "no"}


@pytest.fixture()
def node(monkeypatch):
    fake = FakeNode()
    monkeypatch.setattr(nodo, "TRANSPORT", fake)
    asking_as(server="http://node", bearer="the-persons-token", room=ROOM)
    return fake


def _mcp_calls(fake):
    return [s["body"]["params"] for s in fake.seen if s["url"].endswith("/v1/mcp")]


# ── 1 · il frasario è quello di templates ──────────────────────────────────

def test_the_phrasebook_is_the_one_of_stratigraph_templates_vendored_here():
    told = frasario.version()
    assert told["version"] == "0.1.0"
    assert told["digest"].startswith("sha256:")
    assert told["phrases"] == 276
    assert "create_unit" in frasario.available_tools()
    assert "record_find" not in frasario.available_tools()   # F05 aspetta
    # la bozza locale ha ceduto il posto
    assert not (ROOT / "frasario" / "intenzioni.csv").exists()
    assert (ROOT / "sync-phrasebook.sh").is_file()


def test_the_closest_phrase_names_the_tool_and_its_id():
    phrase, score = frasario.closest("Create SU 105.", language="en")
    assert phrase is not None and score >= frasario.THRESHOLD
    assert phrase["tool"] == ["create_unit"]
    assert frasario.phrase_key(phrase).endswith(":en")


# ── 2 · le regole, dove l'elenco è chiuso ───────────────────────────────────

def test_create_su_105_in_area_b():
    found = frasario.read("Create SU 105 in Area B.", language="en")
    assert found.path == "rules"
    assert found.calls == [{"tool": "create_unit",
                            "arguments": {"kind": "US", "number": 105, "area": "B"}}]


def test_the_area_chosen_on_the_page_is_used_when_the_sentence_does_not_say_one():
    found = frasario.read("Crea US 105", language="it", area="B")
    assert found.calls[0]["arguments"]["area"] == "B"


def test_su_105_covers_su_106():
    found = frasario.read("Record that SU 105 covers SU 106.", language="en")
    assert found.calls == [{"tool": "add_relation", "from_active": False,
                            "arguments": {"unit": "105", "relation": "overlies",
                                          "other": "106"}}]


def test_the_active_unit_is_the_subject_when_the_sentence_has_none():
    found = frasario.read("Covers SU 106", language="en", active="105")
    call = found.calls[0]
    assert call["arguments"]["unit"] == "105" and call["from_active"] is True


def test_italian_articulated_prepositions_and_two_relations_in_one_sentence():
    found = frasario.read("L'unità 2301 copre l'unità 2302 ed è coperta dall'unità 2300.",
                          language="it")
    assert [c["arguments"] for c in found.calls] == [
        {"unit": "2301", "relation": "overlies", "other": "2302"},
        {"unit": "2301", "relation": "is_overlain_by", "other": "2300"}]


def test_a_cut_named_as_a_noun_is_not_a_relation():
    found = frasario.read("Cut 2303 cut units 2301 and 2302.", language="en")
    assert [c["arguments"]["other"] for c in found.calls] == ["2301", "2302"]
    assert all(c["arguments"]["unit"] == "2303" for c in found.calls)


def test_free_words_go_to_the_switchboard():
    found = frasario.read("Unit 2101 is dark grey silty sand, loose and moist",
                          language="en")
    assert found.path == "llm" and found.calls == []
    assert found.family == "F02"


def test_a_measurement_with_its_unit_of_measure():
    found = frasario.read("For unit 2402, the top elevation at point P12 is "
                          "42.35 metres above sea level.", language="en")
    assert found.calls[0]["arguments"] == {
        "unit": "2402", "quantity": "elevation", "value": 42.35,
        "units": "m a.s.l."}


# ── 3 · incerto resta incerto, negato non si scrive ─────────────────────────

def test_an_uncertain_relation_is_a_note_never_an_edge():
    found = frasario.read("Unit 2314 may be the same deposit as unit 2315 beyond "
                          "the baulk; keep this correlation unconfirmed.", language="en")
    assert all(c["tool"] != "add_relation" for c in found.calls)
    assert found.calls and found.calls[0]["tool"] == "describe_unit"
    assert found.calls[0]["uncertain"] is True
    assert "may be" in found.calls[0]["arguments"]["observations"]


def test_a_negated_relation_is_held_and_not_proposed():
    found = frasario.read("Wall 2310 abuts wall 2311; they are not bonded.",
                          language="en")
    assert [c["arguments"]["relation"] for c in found.calls] == ["abuts"]
    assert found.held and found.held[0]["relation"] == "bonded_to"


# ── 4 · la proposta va al nodo, la conferma è un tocco ──────────────────────

def test_a_confirmed_text_becomes_a_proposal_of_the_nodes_tool_with_a_full_source(node):
    told = voce.propose("SU 105 covers SU 106", language="en",
                        source={"object": DIGEST, "start": 0.0, "end": 2.4,
                                "transcript_version": "final", "engine": "arc-asr-mock",
                                "not_a_source_key": "dropped"})
    assert [p["tool"] for p in told["proposals"]] == ["add_relation"]
    assert told["proposals"][0]["readback"].startswith("add_relation")
    [call] = _mcp_calls(node)
    args = call["arguments"]
    assert args["room"] == ROOM and args["lang"] == "en"
    assert args["source"] == {"object": DIGEST, "start": 0.0, "end": 2.4,
                              "transcript_version": "final", "engine": "arc-asr-mock",
                              "path": "rules", "phrase": told["phrase"]}
    # a nome della persona, e di nessun altro
    assert all(s["bearer"] == "the-persons-token" for s in node.seen)


def test_seconds_without_a_recording_are_not_sent(node):
    voce.propose("Create SU 105", language="en", area="B",
                 source={"start": 1.0, "end": 2.0})
    args = _mcp_calls(node)[0]["arguments"]
    assert "start" not in args["source"] and "end" not in args["source"]
    assert args["source"]["path"] == "rules"


def test_no_phrase_goes_to_the_switchboard_with_a_closed_choice(node):
    node.model_answer = {"calls": [
        {"tool": "describe_unit", "arguments": {"unit": "2101", "color": "dark grey",
                                                "invented_field": "x"}},
        {"tool": "drop_the_database", "arguments": {}}]}
    told = voce.propose("Unit 2101 is dark grey silty sand, loose and moist",
                        language="en")
    asked = next(s for s in node.seen if s["url"].endswith("/v1/ask"))
    offered = json.loads(asked["body"]["messages"][1]["content"])["tools"]
    assert {t["name"] for t in offered} == {"describe_unit"}      # la famiglia F02
    [call] = _mcp_calls(node)
    assert call["name"] == "describe_unit"
    assert "invented_field" not in call["arguments"]
    assert call["arguments"]["model"] == "ministral-3:8b"
    assert call["arguments"]["source"]["path"] == "llm"
    assert told["refused"] and "drop_the_database" in told["refused"][0]["tool"]


def test_a_read_tool_answers_and_proposes_nothing(node):
    told = voce.propose("Open SU 105", language="en")
    assert told["proposals"] == [] and told["answers"][0]["tool"] == "open_unit"
    assert "source" not in _mcp_calls(node)[0]["arguments"]


def test_confirm_is_a_touch_on_the_nodes_proposal(node):
    voce.confirm("p1")
    sent = node.seen[-1]
    assert sent["url"] == f"http://node/v1/rooms/{ROOM}/proposals/p1"
    assert sent["body"] == {"action": "confirm", "gesture": "touch"}


# ── il diario ──────────────────────────────────────────────────────────────

SEGMENTS = [{"start": i * 0.4, "end": i * 0.4 + 0.3, "text": w} for i, w in enumerate(
    "In Sector C, we excavated SU 170. The relationship with SU 108 still "
    "needs checking.".split())]


def test_the_revised_diary_proposes_sentence_by_sentence_with_its_seconds(node):
    revised = ("In Sector C, we excavated SU 107. The relationship with SU 108 "
               "still needs checking.")
    told = voce.propose_diary(revised, language="en", recording=DIGEST,
                              version="v2", engine="arc-asr-mock", segments=SEGMENTS)
    units = [(p["arguments"]["unit"], p["uncertain"]) for p in told["proposals"]]
    assert units == [("107", False), ("108", True)]
    calls = _mcp_calls(node)
    assert all(c["name"] == "describe_unit" for c in calls)      # mai un arco
    first, second = (c["arguments"]["source"] for c in calls)
    assert first["object"] == DIGEST and first["transcript_version"] == "v2"
    assert first["start"] == 0.0 and first["end"] > first["start"]
    assert second["start"] > first["end"]                        # la seconda frase dopo
    assert calls[1]["arguments"]["note"].startswith("uncertain")


def test_accept_selected_and_keep_diary_only_are_one_gesture_each(node):
    voce.act_on(["p1", "p2"])
    assert node.seen[-1]["body"] == {"action": "confirm", "gesture": "touch",
                                     "ids": ["p1", "p2"]}
    voce.act_on(["p3"], keep_diary_only=True)
    assert node.seen[-1]["body"]["action"] == "discard"


def test_seconds_survive_a_corrected_number():
    text = "We excavated SU 107."
    got = voce.seconds_of([{"start": 0.0, "end": 0.3, "text": "We"},
                           {"start": 0.4, "end": 0.7, "text": "excavated"},
                           {"start": 0.8, "end": 1.1, "text": "SU"},
                           {"start": 1.2, "end": 1.5, "text": "170."}], text, 0, len(text))
    assert got == {"start": 0.0, "end": 1.1}


# ── 5 · il modo dichiarato, la trascrizione come versione ──────────────────

class _Store:
    def __init__(self):
        self.held = {}

    def put(self, data, media_type):
        import hashlib
        digest = hashlib.sha256(data).hexdigest()
        self.held[f"sha256:{digest}"] = data
        return {"sha256": digest, "ref": f"sha256:{digest}", "media_type": media_type}

    def get(self, ref):
        return self.held.get(ref)


class _Writer:
    def __init__(self):
        self.deltas = []

    def has_node(self, node_id):
        return False

    def apply(self, delta):
        self.deltas.append(delta)


def test_a_recording_declares_its_mode_in_the_technique():
    from app.contract import invoke
    from app.tools import make_deposit_dictation
    writer, store = _Writer(), _Store()
    result = invoke(make_deposit_dictation(writer, store),
                    {"audio": b"RIFF....WAVEfmt ", "media_type": "audio/wav",
                     "mode": "diary", "duration_seconds": 222},
                    "0000-0002-1825-0097")
    assert result.ok, result.message
    nodes = writer.deltas[0].nodes
    resource = next(n for n in nodes if n["node_type"] == "resource")
    assert resource["data"]["technique"] == "diary"
    assert resource["data"]["duration_seconds"] == 222
    assert resource["name"] == "diario"
    acquisition = [n for n in nodes if n is not resource]
    assert any("diary" in json.dumps(n) for n in acquisition)


def test_a_transcript_is_a_new_version_beside_the_old_one():
    from app.contract import invoke
    from app.tools import make_deposit_transcript
    writer, store = _Writer(), _Store()
    tool = make_deposit_transcript(writer, store)
    first = invoke(tool, {"transcript_of": DIGEST, "text": "SU 170", "version": 1,
                          "engine": "arc-asr-mock"}, "0000-0002-1825-0097")
    second = invoke(tool, {"transcript_of": DIGEST, "text": "SU 107", "version": 2,
                           "engine": "arc-asr-mock", "revision": True,
                           "previous": "v1"}, "0000-0002-1825-0097")
    assert first.ok and second.ok
    one, two = (d.nodes[0] for d in writer.deltas)
    assert one["id"] != two["id"]
    assert one["data"]["transcript_of"] == two["data"]["transcript_of"] == DIGEST
    assert (one["data"]["version"], two["data"]["version"]) == (1, 2)
    assert json.loads(store.get(one["data"]["checksum"]))["text"] == "SU 170"
    assert writer.deltas[1].process["name"] == "revise_transcript"


# ── 6 · ARC in un modulo solo, e il finto si dice ──────────────────────────

def test_arc_messages_in_our_shape():
    partial = arc.read_message('{"type": "partial", "text": "US"}')
    final = arc.read_message({"type": "final", "text": "US 105", "mock": True,
                              "engine": "arc-asr-mock",
                              "segments": [{"start": 0, "end": 0.3, "text": "US"}]})
    assert partial.final is False and partial.as_dict() == {"type": "partial", "text": "US"}
    assert final.final and final.mock and final.segments[0]["end"] == 0.3
    assert arc.read_message("not json") is None
    assert arc.read_message({"type": "noise"}) is None


def test_the_fake_offline_engine_is_given_an_address_never_bytes():
    # the FAKE's contract (18 December). The real engine wants the bytes
    # uploaded: tests/test_il_motore_vero_di_arc.py
    sent = {}

    def post(url, body, timeout):
        sent.update(url=url, body=body)
        return {"engine": "arc-asr-mock", "mock": True, "language": "en",
                "text": "SU 170", "segments": []}

    engine = arc.ArcOffline("http://arc/transcribe", mock=True, post=post)
    heard = engine.transcribe_url("http://node/bytes?pass=emr_x", language="en",
                                  mock_text="SU 170")
    assert sent["body"] == {"url": "http://node/bytes?pass=emr_x", "language": "en",
                            "text": "SU 170"}
    assert heard.text == "SU 170" and heard.mock
    with pytest.raises(arc.ArcError):
        arc.read_offline({"error": "no such address"})


def test_the_streaming_engine_partials_then_one_final():
    class Socket:
        def __init__(self):
            self.sent = []
            self.out = [json.dumps({"type": "partial", "text": "SU"}),
                        json.dumps({"type": "partial", "text": "SU 105"}),
                        json.dumps({"type": "final", "text": "SU 105 covers SU 106"})]

        def send(self, m):
            self.sent.append(m)

        def recv(self, timeout=None):
            if not self.out:
                raise EOFError
            return self.out.pop(0)

        def close(self):
            pass

    socket = Socket()
    engine = arc.ArcStreaming("ws://arc/stream", mock=True,
                              connect=lambda url, open_timeout=None: socket)
    heard = list(engine.listen("en", [], mock_text="SU 105 covers SU 106"))
    assert [h.final for h in heard] == [False, False, True]
    assert json.loads(socket.sent[0]) == {"language": "en", "text": "SU 105 covers SU 106"}


def test_nothing_outside_arc_py_knows_the_engines_message_shape():
    for path in (ROOT / "app").glob("*.py"):
        if path.name == "arc.py":
            continue
        text = path.read_text(encoding="utf-8")
        assert '"type": "partial"' not in text and "'partial'" not in text, path


def test_without_an_engine_the_node_says_so():
    from app.speech import describe_voice, voice_from_env
    streaming, offline = voice_from_env({})
    assert streaming is None and offline is None
    told = describe_voice(streaming, offline)
    assert told["stream"]["available"] is False and told["offline"]["available"] is False
    streaming, offline = voice_from_env({"EM_STRATIFIELD_ARC_STREAM_URL": "ws://arc/stream",
                                         "EM_STRATIFIELD_ARC_OFFLINE_URL": "http://arc/t",
                                         "EM_STRATIFIELD_ARC_MOCK": "1"})
    told = describe_voice(streaming, offline)
    assert told["stream"]["mock"] is True and told["offline"]["available"] is True


# ── 7 · niente riconoscitore del browser ───────────────────────────────────

def test_the_browsers_recogniser_is_gone_from_the_page():
    for path in list((ROOT / "web").glob("*.js")) + [ROOT / "web" / "index.html"]:
        text = path.read_text(encoding="utf-8")
        assert "webkitSpeechRecognition" not in text, path
        assert "new SR(" not in text, path


# ── le rotte ────────────────────────────────────────────────────────────────

@pytest.fixture()
def client(monkeypatch, node):
    from fastapi.testclient import TestClient
    import app.main as main_module

    def scope(_request):
        asking_as(server="http://node", bearer="the-persons-token", room=ROOM)
        return main_module.Scope(who="0000-0002-1825-0097", writer=_Writer(),
                                 room=ROOM, server="http://node")

    monkeypatch.setattr(main_module, "_voice_scope", scope)
    return TestClient(main_module.app)


def test_the_route_proposes_and_the_confirmation_refuses_the_voice(client, node):
    got = client.post("/v1/voce/proponi", json={"text": "Create SU 105",
                                                "language": "en", "area": "B"})
    assert got.status_code == 200, got.text
    [proposal] = got.json()["proposals"]
    refused = client.post(f"/v1/voce/proposte/{proposal['id']}",
                          json={"action": "confirm", "gesture": "voice"})
    assert refused.status_code == 400
    ok = client.post(f"/v1/voce/proposte/{proposal['id']}",
                     json={"action": "confirm", "gesture": "touch"})
    assert ok.status_code == 200, ok.text


def test_the_route_sends_feedback_without_names(client, node):
    got = client.post("/v1/voce/riscontro", json={"phrase_id": "CARD-1:en",
                                                  "worked": True, "note": " ok "})
    assert got.status_code == 200
    body = node.seen[-1]["body"]
    assert body == {"phrase_id": "CARD-1:en", "worked": True, "note": "ok",
                    "room": ROOM}


def test_the_diary_list_comes_from_the_nodes_recordings(client, node):
    got = client.get("/v1/diario").json()
    assert [d["ref"] for d in got["diaries"]] == [DIGEST]
    assert got["commands"] == 1


def test_health_says_which_engines_and_which_phrasebook():
    from fastapi.testclient import TestClient
    import app.main as main_module
    told = TestClient(main_module.app).get("/health").json()
    assert told["voice"]["phrasebook"]["version"] == "0.1.0"
    assert set(told["voice"]) >= {"stream", "offline", "phrasebook"}


# ── la pagina: le funzioni pure di `web/voce.js`, e la sua forma ───────────

sys.path.insert(0, str(ROOT / "tests"))
from sorgenti import HA_NODE, esegui                             # noqa: E402

needs_node = pytest.mark.skipif(not HA_NODE, reason="node non c'è")
VOCE = (ROOT / "web" / "voce.js").read_text(encoding="utf-8")
PAGE = (ROOT / "web" / "index.html").read_text(encoding="utf-8")


@needs_node
def test_the_pure_helpers_of_the_page():
    got = (esegui(
        "import { clock, spokenLanguage, unitLabel, changedWords, sentenceStart }"
        " from './web/voce.js';"
        "console.log(JSON.stringify({"
        " clock: clock(222), lang: [spokenLanguage('en-GB','it'), spokenLanguage('pl','it')],"
        " unit: unitLabel({kind:'US', number:105}),"
        " changed: changedWords('We excavated SU 170.', 'We excavated SU 107.'),"
        " start: sentenceStart('The relationship with SU 108', ["
        "   {start:0,end:.3,text:'In'},{start:2.4,end:2.7,text:'The'}]) }));"))
    assert got == {"clock": "03:42", "lang": ["en", "it"], "unit": "US 105",
                   "changed": [["170.", "107."]], "start": 2.4}


def test_the_page_is_drawn_as_in_daniels_plates():
    """Le parole delle tavole: Command | Diary, Start listening, Stop, la
    conferma del testo e quella dell'azione, l'unità attiva, Record, Stop and
    save, Send and transcribe, Replay, Edit, Save revision, Accept selected,
    Keep diary only — ognuna una chiave, in inglese e in italiano."""
    for key in ("v.command", "v.diary", "v.start", "v.stop", "v.heard",
                "v.confirm_text", "v.confirm", "v.edit", "v.active", "v.provisional",
                "d.record", "d.stop_save", "d.send", "d.ready", "d.draft", "d.replay",
                "d.save_rev", "d.accept", "d.keep", "d.updated"):
        assert f't("{key}"' in VOCE or f"t(\"{key}\"" in VOCE, key
        assert PAGE.count(f'"{key}":') >= 2, key
    assert 'id="voce"' in PAGE and './voce.css' in PAGE
    # la conferma dell'azione è un tocco: la pagina non manda mai `voice`
    assert 'gesture: "voice"' not in VOCE
    assert 'gesture: "touch"' in VOCE
    # il diario resta sul telefono finché non è al sicuro
    assert "indexedDB" in VOCE and "dbDelete(item.id)" in VOCE
    assert VOCE.index("dbDelete(item.id)") > VOCE.index("/trascrivi")


def test_a_phrase_is_cited_only_when_its_tool_did_the_work(node):
    """La nota incerta non deve il suo strumento alla frase più vicina (che è,
    per caso, una di `missing_fields`): `source.phrase` resta vuoto."""
    voce.propose("The relationship with SU 108 still needs checking.", language="en",
                 source={"object": DIGEST})
    [call] = _mcp_calls(node)
    assert call["name"] == "describe_unit"
    assert "phrase" not in call["arguments"]["source"]
    assert call["arguments"]["source"]["path"] == "rules"
