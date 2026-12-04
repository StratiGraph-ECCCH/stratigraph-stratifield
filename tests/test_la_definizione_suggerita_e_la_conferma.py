"""La definizione detta e suggerita, la conferma a pezzi, A28 (30 novembre 2026).

Decisioni di E.D.:

1. la DEFINIZIONE (ICCD US 4.0.0, `text`) si detta come testo e si scrive così
   com'è; accanto, il nodo SUGGERISCE i termini vicini del vocabolario della
   scheda, che una persona sceglie con un tocco. Il suggerimento non scrive
   niente. «È un / è una» senza il nome del campo resta com'era stamattina:
   solo un termine del vocabolario, altrimenti niente (A32).
2. (in `test_il_nodo_al_posto_dell_endpoint.py`) un ripiego non locale è un
   caveat, non un rifiuto.

E la pagina: la proposta si conferma pezzo per pezzo; A28 non perde il secondo
colore.
"""

from __future__ import annotations

import pathlib

import pytest

from app.intent import confirmed_calls, extract_spoken_fields, rules_parse
from app.tools import build_registry

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"
PAGE = (WEB / "index.html").read_text(encoding="utf-8")
ORCID = "0000-0002-1825-0097"
A28 = ("Il colore dell'unità 2404 allo stato umido è Munsell 7.5YR 4/3; "
       "allo stato asciutto è 10YR 6/3.")


@pytest.fixture(scope="module")
def registry():
    return build_registry(None, None)


# ── 1 · il parser ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("said, value", [
    ("la definizione della US 12 è crollo di tegole", "crollo di tegole"),
    ("definizione della us 12 strato di limo argilloso", "strato di limo argilloso"),
    ("la definizione della us 12 è muro", "muro"),
])
def test_a_NAMED_definition_is_free_text(registry, said, value):
    found = rules_parse(said, registry)
    assert found.tool == "update_su"
    assert found.slots["fields"] == {"definizione": value}


@pytest.mark.parametrize("said", ["la US 2502 è un chiodo di ferro",
                                  "la us 12 è uno strato di limo"])
def test_E_UN_without_the_field_name_still_takes_only_a_term(registry, said):
    """A32 non si riapre: il soggetto di «è un» può essere un reperto."""
    assert rules_parse(said, registry) is None


# ── 2 · A28: il secondo colore ──────────────────────────────────────────────

def test_A28_keeps_BOTH_colours_with_their_condition(registry):
    """ICCD 5.0.0 (4 dicembre 2026): la qualificazione è la CONDIZIONE della
    riga, un valore di em-reading-condition — non più testo dentro il colore."""
    spoken = extract_spoken_fields(A28)
    assert [(s["value"], s["qualifier"]) for s in spoken] == [
        ("Munsell 7.5YR 4/3", "allo stato umido"),
        ("10YR 6/3", "allo stato asciutto")]
    found = rules_parse(A28, registry)
    assert found.tool is None and len(found.proposal) == 2
    rows = [p["slots"]["fields"]["colore"] for p in found.proposal]
    assert rows == [[{"label": "Munsell 7.5YR 4/3", "reading_condition": "moist"}],
                    [{"label": "10YR 6/3", "reading_condition": "dry"}]]
    assert all(p["slots"]["us"] == "2404" for p in found.proposal)
    assert "«Munsell 7.5YR 4/3 (umido)»" in found.message
    assert "«10YR 6/3 (asciutto)»" in found.message


def test_A28_confirmed_whole_is_ONE_call_with_TWO_rows(registry):
    """COLORE è una lista di letture: le due righe vanno nella stessa chiamata,
    ciascuna con il suo stato."""
    found = rules_parse(A28, registry)
    (call,) = confirmed_calls(found, True, {})
    assert call["slots"]["fields"]["colore"] == [
        {"label": "Munsell 7.5YR 4/3", "reading_condition": "moist"},
        {"label": "10YR 6/3", "reading_condition": "dry"}]
    (only_dry,) = confirmed_calls(found, [1], {})
    assert only_dry["slots"]["fields"]["colore"] == [
        {"label": "10YR 6/3", "reading_condition": "dry"}]


def test_a_semicolon_clause_without_the_shape_is_nobodys(registry):
    """Solo «<qualificazione> è <valore>» dopo «;» continua il campo."""
    spoken = extract_spoken_fields(
        "il colore della US 12 allo stato umido è bruno; poi abbiamo scavato")
    assert [s["value"] for s in spoken] == ["bruno"]


# ── 3 · sulla rotta ─────────────────────────────────────────────────────────

@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as M
    from app.assets import InMemoryAssetStore
    from app.tools import make_create_su
    from app.writer import LocalWriter

    monkeypatch.delenv("STRATIGRAPH_SCHEDE_DIR", raising=False)
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Banco")
    for number in ("12", "2404"):
        assert make_create_su(writer).handler({"us": number}, ORCID).ok
    monkeypatch.setattr(M, "WRITER", writer)
    monkeypatch.setattr(M, "STORE", InMemoryAssetStore())
    monkeypatch.setattr(M, "REGISTRY", build_registry(writer, M.STORE))
    monkeypatch.setattr(M, "_author", lambda request: ORCID)
    return TestClient(M.app), writer


def _prop(writer, unit, name):
    section = writer.section()
    nodes = {n["id"]: n for n in section["nodes"]}
    found = [nodes[e["target"]] for e in section["edges"]
             if e["source"] == unit and e["edge_type"] == "has_property"
             and nodes[e["target"]].get("name") == name]
    return found[0] if found else None


def test_the_voice_writes_the_text_and_SUGGESTS_the_terms(client):
    c, writer = client
    answer = c.post("/v1/say", json={
        "transcript": "la definizione della US 12 è crollo di tegole"}).json()
    assert answer["ok"], answer
    prop = _prop(writer, "US12", "definition")
    assert prop["data"]["value"] == "crollo di tegole"
    assert "concept" not in prop["data"], "il suggerimento non scrive da solo"
    near = answer["data"]["suggerimenti"]["definizione"]
    assert near["said"] == "crollo di tegole"
    first = near["terms"][0]
    assert first["label"] == "strato di crollo" and "crollo" in first["why"]
    # …il tocco: la pagina manda il termine alla scheda dell'unità
    chosen = c.post("/v1/scheda/" + answer["data"]["scheda"]["template"], json={
        "us": "12", "version": answer["data"]["scheda"]["version"],
        "values": {"definizione": {"concept": first["concept"],
                                   "label": first["label"]}}}).json()
    assert chosen["ok"], chosen
    prop = _prop(writer, "US12", "definition")
    assert prop["data"]["value"] == "strato di crollo"
    assert prop["data"]["concept"]["concept"] == first["concept"]


def _props(writer, unit, name):
    section = writer.section()
    nodes = {n["id"]: n for n in section["nodes"]}
    return [nodes[e["target"]] for e in section["edges"]
            if e["source"] == unit and e["edge_type"] == "has_property"
            and nodes[e["target"]].get("name") == name]


def test_A28_on_the_route_writes_TWO_colour_nodes_with_their_condition(client):
    c, writer = client
    asked = c.post("/v1/say", json={"transcript": A28}).json()
    assert asked["intent"] == "proposta" and len(asked["data"]["proposta"]) == 2
    assert _prop(writer, "US2404", "color") is None, "la proposta non scrive"
    done = c.post("/v1/say", json={"transcript": A28,
                                   "slots": {"conferma": [0, 1]}}).json()
    assert done["ok"], done
    assert len(done["data"]["scritto"]) == 1
    colours = sorted((p["description"], p["data"].get("reading_condition"))
                     for p in _props(writer, "US2404", "color"))
    assert colours == [("10YR 6/3", "dry"), ("Munsell 7.5YR 4/3", "moist")]
    from app.operazioni import values_from_graph
    from app.tools import reference_scheda
    back = values_from_graph(reference_scheda(), writer.section(), "US2404")["values"]
    assert back["colore"] == [
        {"label": "Munsell 7.5YR 4/3", "reading_condition": "moist"},
        {"label": "10YR 6/3", "reading_condition": "dry"}]


def test_an_interpretation_without_a_definition_LANDS_not_lost(tmp_path):
    """ICCD 4.0.0: l'interpretazione è la descrizione della definizione, e
    un'unità senza definizione (un import ATRIUM) la portava in
    `source_fields`. E.D., 30 novembre 2026: un'interpretazione senza
    definizione è ACCETTATA — ICCD 4.1.0 dice dove (`fallback`): una
    PropertyNode `interpretation` sull'unità. Si scrive, si rilegge, e la
    descrizione dell'unità resta sua (4 dicembre 2026)."""
    from app.assets import InMemoryAssetStore
    from app.contract import invoke
    from app.operazioni import values_from_graph
    from app.tools import reference_scheda
    from app.writer import LocalWriter

    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Banco")
    reg = build_registry(writer, InMemoryAssetStore())
    result = invoke(reg.get("create_su"),
                    {"us": "12", "description": "Muro in opus mixtum.",
                     "interpretation": "Fondazione del portico."}, ORCID, registry=reg)
    assert result.ok and "source_fields" not in result.message
    unit = writer.node("US12")
    assert unit["description"] == "Muro in opus mixtum."
    assert "interpretazione" not in (unit["data"].get("source_fields") or {})
    back = values_from_graph(reference_scheda(), writer.section(), "US12")["values"]
    assert back["interpretazione"] == "Fondazione del portico."
    assert "definizione" not in back


# ── 4 · la pagina ───────────────────────────────────────────────────────────

def test_the_page_confirms_piece_by_piece_and_cancel_sends_nothing():
    assert "function renderProposal(answer, body, describe)" in PAGE
    assert "const slots = { conferma: indices };" in PAGE
    assert 'tick.type = "checkbox";' in PAGE and "tick.checked = true;" in PAGE
    # «Annulla» non chiama il nodo: toglie la carta e lo dice
    cancel = PAGE.split('cancel.addEventListener("click", () => {', 1)[1].split("});", 1)[0]
    assert "send(" not in cancel and "post(" not in cancel
    # «A quale unità?» con il campo per il numero, sulla riga che non ce l'ha
    assert 't("prop.which_unit")' in PAGE and 'input.inputMode = "numeric";' in PAGE
    for lang in ("en", "it"):
        block = PAGE.split(f"\n  {lang}: {{", 1)[1].split("\n  },", 1)[0]
        for key in ("prop.confirm", "prop.cancel", "prop.which_unit", "near.title",
                    "near.keep"):
            assert f'"{key}"' in block, (lang, key)


def test_the_page_offers_the_near_terms_and_writes_only_on_a_tap():
    assert "function renderNearTerms(answer)" in PAGE
    tap = PAGE.split('chip.addEventListener("click", async () => {', 1)[1].split("});", 1)[0]
    assert 'send("/v1/scheda/"' in tap and "concept: term.concept" in tap
    keep = PAGE.split('keep.addEventListener("click", () => box.remove());', 1)
    assert len(keep) == 2, "«Tieni il mio testo» non manda niente: il testo è già scritto"
    css = (WEB / "shell.css").read_text(encoding="utf-8")
    assert ".proposal-row" in css and ".nearchip" in css
