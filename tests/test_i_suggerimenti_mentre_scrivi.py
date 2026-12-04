"""I suggerimenti mentre scrivi, senza rete e coi sinonimi; l'interpretazione
senza definizione (NIGHT del 4 dicembre 2026).

* UNA REGOLA dei termini vicini: i parametri in `app/vicini_regola.json`, il
  codice in `app/vicini.py` e in `web/vicini.js` — due copie perché nessuna
  delle due lingue genera l'altra — e qui il test che le confronta su TUTTI i
  termini e i sinonimi dei vocabolari vendorizzati, in ogni lingua.
* La regola viaggia DENTRO il vocabolario (`near_rule`), che il telefono tiene
  in cache: la pagina suggerisce anche senza rete.
* I sinonimi (`skos:altLabel`, vendorizzati come `altLabels`) entrano nei
  suggerimenti, a parole intere.
* L'interpretazione senza definizione (E.D., 30 novembre; ICCD US 4.1.0
  `fallback`): atterra su una PropertyNode `interpretation` dell'unità, e
  quando la definizione arriva passa sulla sua descrizione.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess

import pytest

from app import scheda as S
from app import vicini as V

ROOT = pathlib.Path(__file__).resolve().parent.parent
ORCID = "0000-0002-1825-0097"

needs_node = pytest.mark.skipif(shutil.which("node") is None,
                                reason="node non è installato")


# ── 1 · una regola, due copie: il confronto ─────────────────────────────────

def _every_vocabulary():
    """Ogni vocabolario vendorizzato con concetti, in ogni lingua che dichiara,
    nella forma che la pagina tiene in cache (`scheda.vocabulary`)."""
    out = []
    for path in sorted((ROOT / "vocabolari").rglob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not doc.get("concepts"):
            continue
        sid = (doc["scheme"] if path.parent.name == "vocabolari"
               else f"{path.parent.name}:{path.stem}")
        for lang in doc.get("languages") or []:
            voc = S.vocabulary(sid, lang)
            if voc and voc["concepts"]:
                out.append(voc)
    return out


def _probes(voc):
    """Le prove per un vocabolario: ogni etichetta e ogni sinonimo, interi, in
    una frase, la prima e l'ultima parola, ogni parola troncata a 4 e 5 lettere
    e al plurale grossolano — dove la regola decide fra «=», radice e niente."""
    probes = set()
    for c in voc["concepts"]:
        for said in [c.get("label") or ""] + list(c.get("altLabels") or []):
            if not said:
                continue
            words = said.split()
            probes.update({said, words[0], words[-1], f"lo {said} sopra"})
            for w in words:
                probes.update({w[:5], w[:4], w + "i"})
    return sorted(probes)


@needs_node
def test_the_two_copies_of_the_rule_agree_on_every_term_and_synonym():
    cases = [{"voc": voc, "probes": _probes(voc)} for voc in _every_vocabulary()]
    assert len(cases) >= 20, "i vocabolari vendorizzati non sono stati trovati"
    python = [[V.near([c["voc"]], p, limit=8) for p in c["probes"]] for c in cases]
    done = subprocess.run(["node", "--input-type=module", "-e", """
import { nearTerms } from './web/vicini.js';
import fs from 'fs';
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(cases.map((c) =>
  c.probes.map((p) => nearTerms([c.voc], p, c.voc.near_rule, 8)))));
"""], input=json.dumps(cases), capture_output=True, text=True, cwd=str(ROOT))
    assert done.returncode == 0, done.stderr
    javascript = json.loads(done.stdout)
    differ = [(c["voc"]["scheme"], c["voc"]["lang"], p, a, b)
              for c, xs, ys in zip(cases, python, javascript)
              for p, a, b in zip(c["probes"], xs, ys) if a != b]
    total = sum(len(c["probes"]) for c in cases)
    assert total > 1000
    assert not differ, f"{len(differ)} prove su {total} divergono: {differ[:3]}"
    # e la regola non è vuota: le prove trovano qualcosa
    assert sum(1 for xs in python for x in xs if x) > total // 2


def test_the_rule_is_ONE_file_and_travels_with_every_vocabulary():
    rule = json.loads((ROOT / "app" / "vicini_regola.json").read_text(encoding="utf-8"))
    voc = S.vocabulary("em-us-definizione", "it")
    assert voc["near_rule"] == {k: v for k, v in rule.items() if k != "_"}
    # nessun parametro della regola scritto a mano in una delle due copie
    js = (ROOT / "web" / "vicini.js").read_text(encoding="utf-8")
    py = (ROOT / "app" / "vicini.py").read_text(encoding="utf-8")
    for literal in ('"strato"', "0.8", "100.0", '"crollo"'):
        assert literal not in js and literal not in py.split('"""', 2)[-1], literal


# ── 2 · i sinonimi ──────────────────────────────────────────────────────────

def test_the_vocabulary_serves_its_synonyms_in_the_language_asked():
    voc = S.vocabulary("em-us-definizione", "it")
    crollo = next(c for c in voc["concepts"] if c["concept"].endswith("/strato-di-crollo"))
    assert crollo["altLabels"] == ["crollo"]
    en = S.vocabulary("em-us-definizione", "en")
    assert "altLabels" not in next(c for c in en["concepts"]
                                   if c["concept"].endswith("/strato-di-crollo"))


@pytest.mark.parametrize("scheme,said,concept", [
    ("em-us-colore", "terra rossa", "/rosso"),
    ("em-us-colore", "argilla grigia scura", "/grigio-scuro"),
    ("em-us-consistenza", "strato compatto", "/compatta"),
    ("em-us-definizione", "cenere vulcanica", "/strato-di-cenere-vulcanica"),
    ("em-us-definizione", "crollo", "/strato-di-crollo"),
])
def test_a_declared_synonym_finds_its_term(scheme, said, concept):
    near = S.near_terms([scheme], said, "it")
    assert near and near[0]["concept"].endswith(concept), near


def test_a_synonym_matches_whole_words_only():
    """«ta» non è dentro «strato»: prima del 4 dicembre la prova era su una
    sottostringa, e una sigla di due lettere avrebbe acceso mezzo vocabolario."""
    voc = {"scheme": "x", "near_rule": V.rule(), "concepts": [
        {"concept": "x/taglio", "label": "taglio", "altLabels": ["ta"]}]}
    assert V.near([voc], "strato di terra") == []
    assert V.near([voc], "ta")[0]["concept"] == "x/taglio"


# ── 3 · la pagina, senza rete ───────────────────────────────────────────────

@needs_node
def test_the_form_suggests_from_the_CACHED_vocabulary_with_no_network():
    """`nearChoices` è ciò che la casella chiama a ogni lettera: lavora sul
    vocabolario così com'è nella cache del telefono, senza nessuna richiesta."""
    vocs = [S.vocabulary("em-us-definizione", "it"), S.vocabulary("iccd-us-definizione", "it")]
    done = subprocess.run(["node", "--input-type=module", "-e", """
import fs from 'fs';
globalThis.fetch = () => { throw new Error('la rete non c\\'è'); };
const { nearChoices } = await import('./web/scheda.js');
const vocs = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify([nearChoices(vocs, 'crollo di tegole'),
                            nearChoices(vocs, ''), nearChoices([], 'crollo')]));
"""], input=json.dumps(vocs), capture_output=True, text=True, cwd=str(ROOT))
    assert done.returncode == 0, done.stderr
    crollo, empty, none = json.loads(done.stdout)
    assert crollo[0]["label"] == "strato di crollo" and "crollo" in crollo[0]["why"]
    assert crollo == S.near_terms(["em-us-definizione", "iccd-us-definizione"],
                                  "crollo di tegole", "it")
    assert empty == [] and none == []


def test_the_form_draws_near_terms_under_a_classifiable_text_box():
    js = (ROOT / "web" / "scheda.js").read_text(encoding="utf-8")
    assert "if (field.concept_vocabulary && kind" in js
    body = js.split("function nearWhileWriting", 1)[1].split("\n}\n", 1)[0]
    # i vocabolari dalla cache del telefono, non dalla rotta /vicini
    assert "vocabularyFor(s, lang)" in body and "/vicini" not in body
    # un tocco scrive il termine col suo concetto; il testo riscritto lo toglie
    assert "writeValue(state, field.id, { concept: term.concept, label: term.label })" in body
    assert 'input.addEventListener("input", paint)' in body
    widgets = (ROOT / "web" / "widgets.js").read_text(encoding="utf-8")
    assert "nearTerms([voc], q, voc.near_rule" in widgets


# ── 4 · l'interpretazione senza definizione ─────────────────────────────────

@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as M
    from app.assets import InMemoryAssetStore
    from app.tools import build_registry
    from app.writer import LocalWriter

    monkeypatch.delenv("STRATIGRAPH_SCHEDE_DIR", raising=False)
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Cencelle")
    monkeypatch.setattr(M, "WRITER", writer)
    monkeypatch.setattr(M, "STORE", InMemoryAssetStore())
    monkeypatch.setattr(M, "REGISTRY", build_registry(writer, M.STORE))
    monkeypatch.setattr(M, "_author", lambda request: ORCID)
    return TestClient(M.app), writer


BASE = {"localita": "Leopoli-Cencelle", "area": "Area 3000"}


def _post(c, values, create=False):
    answer = c.post("/v1/scheda/iccd-us-2021",
                    json={"us": "7", "values": {**BASE, "us": "7", **values},
                          "create": create})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["ok"], body
    return body


def _props(writer):
    section = writer.section()
    # un nodo tolto resta come tomba del CRDT (`data.removed`): non c'è più
    return {n["id"]: n for n in section["nodes"]
            if n.get("node_type") == "property" and not (n.get("data") or {}).get("removed")}


def _back(writer):
    from app.operazioni import values_from_graph
    from app.scheda import find
    return values_from_graph(find("iccd-us-2021"), writer.section(), "US7")["values"]


def test_without_a_definition_the_interpretation_lands_and_then_MOVES_onto_it(client):
    c, writer = client
    _post(c, {"interpretazione": "Forse la fossa di spoliazione del muro."}, create=True)
    props = _props(writer)
    aside = [p for p in props.values() if p["data"].get("property_type") == "interpretation"]
    assert len(aside) == 1 and aside[0]["description"] == "Forse la fossa di spoliazione del muro."
    assert _back(writer)["interpretazione"] == "Forse la fossa di spoliazione del muro."
    import s3dgraphy.definition as D
    read = D.of_unit_emjson(writer.section(), "US7")
    assert read["value"] == "" and read["interpretation_from"] == "legacy_property"

    # la definizione arriva: l'interpretazione passa sulla sua descrizione
    _post(c, {"definizione": "taglio di spoliazione"})
    props = _props(writer)
    assert not [p for p in props.values() if p["data"].get("property_type") == "interpretation"]
    definition = next(p for p in props.values() if p["data"].get("property_type") == "definition")
    assert definition["data"]["value"] == "taglio di spoliazione"
    assert definition["description"] == "Forse la fossa di spoliazione del muro."
    back = _back(writer)
    assert back["definizione"] == "taglio di spoliazione"
    assert back["interpretazione"] == "Forse la fossa di spoliazione del muro."
    read = D.of_unit_emjson(writer.section(), "US7")
    assert read["interpretation_from"] == "description"


def test_with_a_definition_the_interpretation_stays_on_it_and_no_second_place(client):
    c, writer = client
    _post(c, {"interpretazione": "Prima lettura."}, create=True)
    _post(c, {"definizione": "strato di crollo", "interpretazione": "Crollo del tetto."})
    props = _props(writer)
    assert not [p for p in props.values() if p["data"].get("property_type") == "interpretation"]
    definition = next(p for p in props.values() if p["data"].get("property_type") == "definition")
    assert definition["description"] == "Crollo del tetto."
    assert _back(writer)["interpretazione"] == "Crollo del tetto."


def test_a_definition_nobody_marked_is_still_the_host(client):
    """Una definizione già sull'unità senza il marchio della casella (un
    GraphML di EM, EMStudio): l'interpretazione va su quella, non accanto."""
    from app.operazioni import MARK
    c, writer = client
    _post(c, {"definizione": "muro"}, create=True)
    doc = writer._read()
    for node in writer._section(doc)["nodes"]:
        if node.get("node_type") == "property":
            node["data"].pop(MARK, None)
    writer._write(doc)
    _post(c, {"interpretazione": "Muro di terrazzamento."})
    props = _props(writer)
    assert not [p for p in props.values() if p["data"].get("property_type") == "interpretation"]
    definition = next(p for p in props.values() if p["data"].get("property_type") == "definition")
    assert definition["description"] == "Muro di terrazzamento."
