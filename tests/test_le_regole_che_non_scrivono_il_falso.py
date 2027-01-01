"""Le regole che non scrivono il falso (30 novembre 2026).

Il banco di prova di WP7/T7.3 — 224 frasi in sette lingue, `tests/dati/frasi-t73.csv`
— ha misurato quattro modi in cui `rules_parse` scriveva il falso nel grafo di
qualcuno: un numero d'unità preso dalle cifre di un codice Munsell (S4), un
rapporto AGGIUNTO da una frase che chiedeva di toglierlo (A57), una parola
trovata dentro un'altra (A54, e «verificăm» in rumeno), una descrizione libera
scritta nella definizione, che è un vocabolario chiuso (A32, A18, S3). E il
valore che si portava dietro il resto della frase (A55, A56, A26, A28), e i
rapporti dopo il primo che si perdevano (S2).

**Meglio un «non ho capito» onesto che una scrittura sbagliata.**

L'esito atteso di ogni frase sta in `tests/dati/frasi_t73_attese.csv`, non in
`frasi-t73.csv`, che resta la copia delle frasi dei partner. Lo riscrive
`scripts/misura_frasario.py --attese` — e va riletto a mano, riga per riga,
perché un atteso scritto dal codice dà lo stesso verde di uno giusto.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from app.intent import (extract_relations, extract_spoken_field,   # noqa: E402
                        extract_spoken_fields, extract_us, rules_parse,
                        understand)
from app.tools import build_registry                               # noqa: E402

import misura_frasario                                             # noqa: E402

ORCID = "0000-0002-1825-0097"
ATTESE = ROOT / "tests" / "dati" / "frasi_t73_attese.csv"
FRASI = ROOT / "tests" / "dati" / "frasi-t73.csv"


def _rows(path):
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


EXPECTED = _rows(ATTESE)


@pytest.fixture(scope="module")
def registry():
    return build_registry(None, None)


# ── 0 · ogni frase del banco, con il suo esito ──────────────────────────────

def test_every_sentence_of_the_bench_has_its_expected_outcome():
    """Le 224 frasi, una per una: nessuna resta senza atteso."""
    said = {misura_frasario.key(r) for r in _rows(FRASI)}
    expected = {misura_frasario.key(r) for r in EXPECTED}
    assert len(said) == 224
    assert said == expected


@pytest.mark.parametrize(
    "row", EXPECTED,
    ids=[f"{r['frase_id']}-{r['lingua']}-{i}" for i, r in enumerate(EXPECTED)])
def test_the_sentence_has_the_outcome_it_is_expected_to_have(registry, row):
    got = misura_frasario.parse(row["testo"], registry)
    assert row["esito"] in ("giusta", "proposta", "non capita", "fermata",
                            "sbagliata")
    assert got["esito"] == row["esito"], (row["testo"], got)
    assert got["strumento"] == row["strumento"], (row["testo"], got)
    assert misura_frasario._same_slots(got["slot"], row["slot"]), (row["testo"], got)


def test_no_sentence_in_another_language_writes_or_proposes():
    """`COMMAND_LANGUAGE` è `it`: una frase in un'altra lingua non è capita, o è
    fermata — mai una scrittura."""
    for row in EXPECTED:
        if row["lingua"] != "it":
            assert row["esito"] in ("non capita", "fermata"), row


def test_no_sentence_of_the_bench_is_expected_to_be_wrong():
    assert not [r for r in EXPECTED if r["esito"] == "sbagliata"]


# ── la guardia trasversale ──────────────────────────────────────────────────

#: Scritta qui, A PARTE dalle regole, perché una guardia che riusa il codice che
#: guarda dà lo stesso verde quando il codice sbaglia: un numero è NOMINATO
#: quando sta da solo (niente codice, decimale, ora o misura attaccati) ed è
#: preceduto da una parola che nomina un'unità, da un articolo, da un verbo di
#: rapporto o da una congiunzione dentro una lista.
_BEFORE = (r"(?:us|u\.s\.|usm|usn|unità|stratigrafica|muraria|scheda|numero|taglio|muro|"
           r"pavimento|riempimento|strato|crollo|la|il|lo|le|l'|alla|dalla|della|al|dal|"
           r"del|all'|dall'|dell'|nell'|sull'|copre|taglia|riempie|da|a|e|ed|,)")


def _named(number: str, text: str) -> bool:
    text = text.replace("’", "'").lower()
    pattern = (_BEFORE + r"\s*" + r"(?<![\w/.,:\-])" + re.escape(number)
               + r"(?![\w/%°]|[.,:]\d)(?!\s*(?:cm|m|mm|metri|kg|ml|litri)\b)")
    return re.search(pattern, text) is not None


def _units_written(found) -> list:
    if found is None or found.stopped:
        return []
    calls = found.proposal or [{"tool": found.tool, "slots": found.slots}]
    out = []
    for call in calls:
        for slot in ("us", "other"):
            if (call.get("slots") or {}).get(slot):
                out.append(str(call["slots"][slot]))
    return out


_CANCEL = re.compile(r"(?<!\w)(?:elimina|togli|cancella|rimuovi|annulla)\w*", re.I)
_NEGATED = re.compile(r"(?<!\w)non\s+(?:(?:è|sono|si)\s+)*(?:copr|tagli|riemp|"
                      r"appogg|ammorsat|leg|ugual|contempora|anterior|posterior)", re.I)


@pytest.mark.parametrize("row", _rows(FRASI),
                         ids=[f"{r['frase_id']}-{r['lingua']}-{i}"
                              for i, r in enumerate(_rows(FRASI))])
def test_GUARD_no_unit_nobody_named_and_no_addition_from_a_removal(registry, row):
    """In nessuna lingua: nessuno slot d'unità che la frase non nomina, e
    nessuna aggiunta da una frase di cancellazione o di negazione."""
    found = rules_parse(row["testo"], registry)
    for number in _units_written(found):
        assert _named(number, row["testo"]), (number, row["testo"])
    if _CANCEL.search(row["testo"]):
        assert found is None or found.stopped or not found.tool, row["testo"]
        assert found is None or not found.proposal, row["testo"]
    if found is not None and _NEGATED.search(row["testo"]):
        for call in (found.proposal or [{"tool": found.tool, "slots": found.slots}]):
            relation = (call.get("slots") or {}).get("relation") or ""
            if relation:
                assert not re.search(r"non\s+(?:(?:è|sono|si)\s+)*" + re.escape(relation.split()[0]),
                                     row["testo"].lower()), (relation, row["testo"])


def test_the_guard_bites():
    """Il difetto di S4, rimesso a mano: la guardia lo deve vedere."""
    assert not _named("2", "colore Munsell: 10YR 3/2")
    assert not _named("5", "colore Munsell 7.5YR 4/6")
    assert not _named("30", "interrotto alle 16:30")
    assert _named("105", "la 105 copre la 106")
    assert _named("1031", "L'Unità 1024 copre 1031, riempie il taglio 1035")


# ── 1 · S4 · il numero solo dove la frase nomina l'unità ────────────────────

@pytest.mark.parametrize("said", [
    "colore Munsell: 10YR 3/2",
    "colore Munsell 7.5YR 4/6",
    "colore 2.5Y 5/2",
    "spessore massimo 25 cm",
    "la quota è 42,35 m",
    "interrotto alle 16:30",
    "la data di scavo al 13 ottobre 2026",
    "il reperto F032 è un chiodo",
    "prendo un campione di carbone, campione numero 7",
    "crea un nuovo blocco, numero Ca152",
    "il 45% della superficie",
])
def test_the_digits_of_a_code_a_measure_or_a_date_are_not_a_unit(said):
    assert extract_us(said) is None, said


@pytest.mark.parametrize("said, number", [
    ("la US 105 è uno strato", "105"),
    ("unità 105", "105"),
    ("unità stratigrafica, numero 2041", "2041"),
    ("scheda 105", "105"),
    ("numero 105", "105"),
    ("la 105 copre la 106", "105"),
    ("il colore della us 12 è 2.5Y 5/2", "12"),
    ("il taglio 2303 taglia la 2301", "2303"),
])
def test_a_named_unit_is_found(said, number):
    assert extract_us(said) == number


def test_without_a_named_unit_the_slot_is_empty_and_the_node_asks(registry):
    found = rules_parse("colore Munsell: 10YR 3/2", registry)
    assert found.tool == "update_su"
    assert "us" not in found.slots
    from app.contract import invoke
    result = invoke(registry.get("update_su"), found.slots, ORCID, registry=registry)
    assert not result.ok and "A quale unità?" in result.message


# ── 2 · A57 · cancellazione e negazione fermano la scrittura ────────────────

@pytest.mark.parametrize("said", [
    "Elimina il rapporto stratigrafico secondo cui l'unità 2903 copre l'unità 2904",
    "togli il rapporto: la 12 copre la 18",
    "cancella la quota della us 12",
    "rimuovi la us 12",
    "annulla l'ultima modifica alla us 12",
])
def test_a_removal_is_stopped_and_writes_nothing(registry, said):
    found = understand(said, registry)
    assert found.stopped and found.tool is None and not found.proposal, found.as_dict()
    assert "scheda" in found.stopped


@pytest.mark.parametrize("said", [
    "la 12 non copre la 18",
    "la US 12 non è coperta dalla US 18",
    "i muri 2310 e 2311 non sono ammorsati",
])
def test_a_negated_relation_is_stopped(registry, said):
    found = rules_parse(said, registry)
    assert found is not None and found.stopped and found.tool is None, said


def test_a_negated_clause_beside_a_true_one_is_held_out_of_the_proposal(registry):
    found = rules_parse("Il muro 2310 si appoggia al muro 2311; i due muri non "
                        "sono ammorsati.", registry)
    assert found.proposal == [{"tool": "relate_su", "slots": {
        "us": "2310", "relation": "si appoggia a", "other": "2311"}}]
    assert found.held and "ammorsati" in found.held[0]


# ── 3 · A54, S6 · parole intere ─────────────────────────────────────────────

@pytest.mark.parametrize("said", [
    "verificare la sezione orientale prima della ripresa dei lavori",
    "mâine verificăm profilul de vest",
    "mâine vom verifica secțiunea de pe latura de vest",
    "il peso non è stato misurato",
    "la us 12 è tagliata",
])
def test_a_phrase_inside_another_word_or_inside_a_dictation_is_not_a_command(registry, said):
    found = rules_parse(said, registry)
    assert found is None or found.tool not in ("verify_node", "update_su"), found.as_dict()


def test_a_one_word_command_still_works_at_the_head_of_the_sentence(registry):
    assert rules_parse("verifica la us 12", registry).tool == "verify_node"


# ── 4 · A32, A18, S3 · «è un / è una» e la definizione ──────────────────────

def test_e_un_opens_the_definition_only_with_a_term_of_its_vocabulary():
    assert extract_spoken_field("la us 12 è uno strato di crollo") == {
        "field": "definizione", "value": "strato di crollo"}
    assert extract_spoken_field("Il reperto F032 dell'unità 2502 è un chiodo di "
                                "ferro corroso") is None
    assert extract_spoken_field("L'unità 2206 è un sottile rivestimento di "
                                "intonaco") is None
    assert extract_spoken_field("È uno strato di limo argilloso marrone scuro, "
                                "compatto") is None


def test_the_definition_said_by_name_stays_verbatim():
    """«la definizione è …» detto per nome non passa dal vocabolario: la
    persona ha nominato la casella, e una parola fuori elenco è accettata
    (`test_i_vocabolari_della_scheda`)."""
    assert extract_spoken_field("la definizione della us 12 è muro")["value"] == "muro"


# ── 5 · A55, A56, A26, A28 · il valore si taglia al suo campo ───────────────

@pytest.mark.parametrize("said, field, value", [
    ("la quota della us 12 è 145,30", "quote", "145,30"),
    ("us 12 quota 145,30", "quote", "145,30"),
    ("Correggi la quota superiore dell'unità 2901 a 38,62 m sul livello del "
     "mare, non 38,26.", "quote", "38,62 m sul livello del mare"),
    ("il colore della us 12 è bruno scuro, compatto, con carbone", "colore",
     "bruno scuro"),
    ("presenta consistenza polverulenta ed è asciutto", "consistenza",
     "polverulenta"),
    ("la us 12 misura 2 per 1,5 metri", "misure", "2 per 1,5 metri"),
    ("il colore della us 12 è bruno invece di grigio", "colore", "bruno"),
])
def test_the_value_ends_where_its_field_ends(said, field, value):
    found = extract_spoken_field(said)
    assert found == {"field": field, "value": value}


def test_a_field_to_keep_is_not_rewritten():
    """A56: «ho detto limo argilloso, scusa, argilla limosa; mantieni il colore
    bruno scuro» riscriveva il colore — quello da mantenere."""
    said = ("Per l'unità 2902, ho detto limo argilloso, scusa, argilla limosa; "
            "mantieni il colore bruno scuro.")
    assert extract_spoken_fields(said) == []


def test_two_elevations_in_one_sentence_are_two_rows(registry):
    found = rules_parse(
        "Per l'unità 2402, la quota superiore nel punto P12 è di 42,35 m sul "
        "livello del mare e la quota inferiore nello stesso punto è di 42,08 m.",
        registry)
    values = [p["slots"]["fields"]["quote"][0]["value"] for p in found.proposal]
    assert values == ["42,35 m sul livello del mare", "42,08 m"]


# ── 6 · S2 · più rapporti nella stessa frase ────────────────────────────────

def test_every_relation_of_a_sentence_with_its_inverse_kept():
    said = ("L'US 1024 copre l'US 1031, riempie il taglio 1035 ed è tagliata "
            "dall'US 1017.")
    assert extract_relations(said)["said"] == [
        {"us": "1024", "relation": "copre", "other": "1031"},
        {"us": "1024", "relation": "riempie", "other": "1035"},
        # l'inverso resta inverso: è l'errore che cambia la sequenza
        {"us": "1024", "relation": "tagliata da", "other": "1017"},
    ]


def test_bare_numbers_after_the_verb_are_the_units_it_names():
    said = "L'Unità 1024 copre 1031, riempie il taglio 1035 ed è tagliata da 1017."
    assert [r["other"] for r in extract_relations(said)["said"]] == ["1031", "1035", "1017"]


def test_a_list_after_the_verb_gives_one_relation_each():
    assert extract_relations("Il taglio 2303 taglia le unità 2301 e 2302.")["said"] == [
        {"us": "2303", "relation": "taglia", "other": "2301"},
        {"us": "2303", "relation": "taglia", "other": "2302"}]


def test_a_new_subject_takes_over_and_the_old_one_does_not_leak():
    assert extract_relations("la 12 copre la 18 e la 20 copre la 21")["said"] == [
        {"us": "12", "relation": "copre", "other": "18"},
        {"us": "20", "relation": "copre", "other": "21"}]
    # il soggetto sottinteso si eredita dalla STESSA frase, mai da una precedente
    assert extract_relations("la 12 copre la 18. Riempie la 30.")["said"] == [
        {"us": "12", "relation": "copre", "other": "18"}]


def test_la_105_copre_la_106_is_still_a_short_command(registry):
    found = rules_parse("la 105 copre la 106", registry)
    assert (found.tool, found.slots) == ("relate_su", {
        "us": "105", "relation": "copre", "other": "106"})


# ── 7 · la dettatura lunga resta separata dal comando breve ─────────────────

def test_a_short_command_writes_as_before(registry):
    assert rules_parse("il colore della us 12 è bruno", registry).tool == "update_su"
    assert rules_parse("la 12 è coperta dalla 18", registry).tool == "relate_su"


def test_two_relations_are_a_proposal_not_a_write(registry):
    found = rules_parse("L'unità 2301 copre l'unità 2302 ed è coperta dall'unità 2300.",
                        registry)
    assert found.tool is None and found.intent == "proposta"
    assert [p["slots"] for p in found.proposal] == [
        {"us": "2301", "relation": "copre", "other": "2302"},
        {"us": "2301", "relation": "coperta da", "other": "2300"}]
    assert "Confermi?" in found.message


def test_a_long_dictation_with_one_field_is_a_proposal(registry):
    found = rules_parse(
        "L'unità 2104 è un sottile strato discontinuo di cenere grigio chiaro, con "
        "lenti di carbone; presenta consistenza polverulenta ed è asciutto.", registry)
    assert found.tool is None and found.proposal == [{"tool": "update_su", "slots": {
        "us": "2104", "fields": {"consistenza": {"label": "polverulenta"}}}}]


# ── e sulla rotta: la proposta non scrive finché non è confermata ──────────

@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as M
    from app.assets import InMemoryAssetStore
    from app.tools import make_create_su
    from app.writer import LocalWriter

    monkeypatch.delenv("STRATIGRAPH_SCHEDE_DIR", raising=False)
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Banco")
    for number in ("1024", "2402"):
        assert make_create_su(writer).handler({"us": number}, ORCID).ok
    monkeypatch.setattr(M, "WRITER", writer)
    monkeypatch.setattr(M, "STORE", InMemoryAssetStore())
    monkeypatch.setattr(M, "REGISTRY", build_registry(writer, M.STORE))
    monkeypatch.setattr(M, "_author", lambda request: ORCID)
    return TestClient(M.app), writer


S2 = "L'US 1024 copre l'US 1031, riempie il taglio 1035 ed è tagliata dall'US 1017."


def _edges(writer):
    return sorted((e["source"], e["edge_type"], e["target"])
                  for e in writer.section()["edges"]
                  if e["edge_type"] != "has_author")


def test_the_proposal_writes_nothing_until_it_is_confirmed(client):
    c, writer = client
    before = _edges(writer)
    answer = c.post("/v1/say", json={"transcript": S2}).json()
    assert answer["intent"] == "proposta" and answer["tool"] is None
    assert len(answer["data"]["proposta"]) == 3
    assert _edges(writer) == before

    done = c.post("/v1/say", json={"transcript": S2,
                                   "slots": {"conferma": True}}).json()
    assert done["ok"], done
    assert [r["ok"] for r in done["data"]["scritto"]] == [True, True, True]
    added = set(_edges(writer)) - set(before)
    assert len(added) == 3
    # «è tagliata dall'US 1017»: l'arco va DALLA 1017 alla 1024
    assert any(src.endswith("1017") and tgt.endswith("1024") for src, _t, tgt in added), added


def test_only_the_confirmed_pieces_are_written(client):
    c, writer = client
    before = _edges(writer)
    done = c.post("/v1/say", json={"transcript": S2, "slots": {"conferma": [0]}}).json()
    assert done["ok"] and len(done["data"]["scritto"]) == 1
    assert len(set(_edges(writer)) - set(before)) == 1


def test_two_rows_of_the_same_box_are_written_together(client):
    c, writer = client
    said = ("Per l'unità 2402, la quota superiore nel punto P12 è di 42,35 m sul "
            "livello del mare e la quota inferiore nello stesso punto è di 42,08 m.")
    done = c.post("/v1/say", json={"transcript": said,
                                   "slots": {"conferma": True}}).json()
    assert done["ok"], done
    assert len(done["data"]["scritto"]) == 1
    rows = done["data"]["scritto"][0]["slots"]["fields"]["quote"]
    assert [r["value"] for r in rows] == ["42,35 m sul livello del mare", "42,08 m"]


def test_a_removal_on_the_route_writes_nothing(client):
    c, writer = client
    before = (_edges(writer), len(writer.section()["nodes"]))
    answer = c.post("/v1/say", json={
        "transcript": "Elimina il rapporto secondo cui l'unità 1024 copre l'unità 2402",
        "slots": {"conferma": True}}).json()
    assert not answer["ok"] and answer["intent"] == "fermata"
    assert (_edges(writer), len(writer.section()["nodes"])) == before
