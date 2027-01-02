"""I vocabolari della scheda US: concetti con un URI, al posto delle parole
(notte del 23 ottobre; decisione di E.D. del 27 settembre).

I cinque campi a vocabolario della US ICCD 2021 citano schemi `declared`, e
fino a ieri il widget scriveva una parola senza concetto: la DEFINIZIONE non
entrava nel triple store (`definition.rdf.label_only` = null, e il caso si
conta). Da stanotte per quegli schemi risponde un modulo originato `em-us-*`
(stratigraph-templates SPEC §3.2): questo file misura, dalla porta vera, che il
nodo lo offre, che il widget scrive `{concept, label}`, e che l'esportatore RDF
di s3Dgraphy ne ricava le due triple. La parola libera resta possibile, e resta
senza tripla.
"""

from __future__ import annotations

import json

import pytest

from app import scheda as S

from test_i_widget_strutturati import BASE, client, post  # noqa: F401  (la fixture)

CROLLO = "https://w3id.org/extendedmatrix/vocab/us-definizione/strato-di-crollo"
CRM = "http://www.cidoc-crm.org/cidoc-crm/"
BOXES = {"definizione": "em-us-definizione", "consistenza": "em-us-consistenza",
         "colore": "em-us-colore", "stato_conservazione": "em-us-stato-conservazione",
         "affidabilita": "em-us-affidabilita"}
#: ICCD US 4.0.0: la DEFINIZIONE è testo che un vocabolario PUÒ classificare
#: (`concept_vocabulary`); le altre quattro sono termini (`vocabulary`)
TEXT_CLASSIFIED = {"definizione"}


def _key(fid):
    return "concept_vocabulary" if fid in TEXT_CLASSIFIED else "vocabulary"


def test_the_five_boxes_are_offered_the_concepts_of_the_stand_in(client):
    c, _ = client
    served = {f["id"]: f for f in S.find("iccd-us-2021").for_browser("it")["fields"]}
    assert served["definizione"]["type"] == "text"
    assert "vocabulary" not in served["definizione"], "la definizione non è un termine"
    for fid, scheme in BOXES.items():
        assert served[fid][_key(fid)] == scheme, fid
        assert served[fid][_key(fid) + "_norm"] == "iccd-" + scheme[3:], "la norma resta citata"
        voc = c.get(f"/v1/vocabolario/{scheme}?lang=it").json()
        assert voc["status"] == "resolvable" and voc["concepts"], fid
        assert voc["provisional_for"] == "iccd-" + scheme[3:]
        assert all(x["label"] for x in voc["concepts"]), "ogni concetto ha la sua parola in it"
        assert voc["unverified"] is False, "l'italiano viene dalle fonti"
    en = c.get("/v1/vocabolario/em-us-definizione?lang=en").json()
    assert en["unverified"] is True, "l'inglese è una bozza, e il nodo lo dice"
    crollo = {x["concept"]: x["label"] for x in en["concepts"]}[CROLLO]
    assert crollo == "collapse layer"


def _triples(path):
    """Il documento della stanza, letto da s3Dgraphy e proiettato in RDF.

    L'esportatore RDF di s3Dgraphy vuole `rdflib`, che è un extra di s3Dgraphy
    e non una dipendenza del nodo: senza, questi test si saltano e lo dicono."""
    pytest.importorskip("rdflib", reason="rdflib (extra RDF di s3Dgraphy) non è installato")
    from rdflib import ConjunctiveGraph
    from s3dgraphy.exporter.rdf_exporter import RDFExporter
    from s3dgraphy.importer.emjson_importer import parse_emjson

    graph, _ = parse_emjson(json.loads(path.read_text(encoding="utf-8")))
    out = path.with_suffix(".ttl")
    exporter = RDFExporter(str(out), format="turtle")
    exporter.export_single_graph(graph)
    store = ConjunctiveGraph()
    store.parse(str(out), format="turtle")
    return store, exporter.stats


def _definition_triples(store):
    from rdflib import URIRef
    has_type = URIRef(CRM + "P2_has_type")
    return {(s, o) for s, o in store.subject_objects(has_type)
            if str(o).startswith("https://w3id.org/extendedmatrix/vocab/us-definizione/")}


def _definition_prop(writer, unit_id):
    section = writer.section()
    nodes = {n["id"]: n for n in section["nodes"]}
    (prop,) = [nodes[e["target"]] for e in section["edges"]
               if e["source"] == unit_id and e["edge_type"] == "has_property"
               and nodes[e["target"]].get("name") == "definition"]
    return prop


def test_US_3014_strato_di_crollo_round_trip_before_and_after(client, tmp_path):
    """PRIMA: il testo detto → il VALORE della PropertyNode `definition`, nessuna
    tripla di tipo (una frase non è un concetto). DOPO, scelto il termine
    suggerito: il concetto in `data.concept` della stessa proprietà →
    `<US3014> crm:P2_has_type <…/strato-di-crollo>` e
    `<…/strato-di-crollo> a crm:E55_Type` (ICCD US 4.0.0, s3Dgraphy 1.6.48)."""
    c, writer = client
    pytest.importorskip("rdflib", reason="rdflib (extra RDF di s3Dgraphy) non è installato")
    from rdflib import URIRef
    from rdflib.namespace import RDF
    assert post(c, "3014", {**BASE, "definizione": "strato di crollo"})["ok"]
    prop = _definition_prop(writer, "US3014")
    assert prop["data"]["value"] == "strato di crollo" and "concept" not in prop["data"]
    store, stats = _triples(tmp_path / "scavo.em.json")
    assert _definition_triples(store) == set()
    before = len(store)

    # il nodo SUGGERISCE il termine vicino; sceglierlo è un tocco
    near = c.get("/v1/schede/iccd-us-2021/vicini",
                 params={"campo": "definizione", "testo": "strato di crollo"}).json()
    term = {k: near["terms"][0][k] for k in ("concept", "label")}
    assert term == {"concept": CROLLO, "label": "strato di crollo"}
    answer = c.post("/v1/scheda/iccd-us-2021",
                    json={"us": "3014", "values": {**BASE, "definizione": term}})
    assert answer.json()["ok"], answer.json()["message"]
    unit = next(n for n in writer.section()["nodes"] if n["id"] == "US3014")
    assert "definition" not in unit["data"], "l'elemento è deprecato: niente lì"
    prop = _definition_prop(writer, "US3014")
    assert prop["data"]["concept"] == term, "nel grafo va il CONCETTO, con la parola"
    assert prop["data"]["value"] == "strato di crollo"
    back = c.get("/v1/scheda/iccd-us-2021/unita?us=3014").json()["values"]
    assert back["definizione"] == term

    store, stats = _triples(tmp_path / "scavo.em.json")
    # s3Dgraphy (rdf_exporter.py, MICRO-PT82, «the term of a value is a
    # relation»): the term types the unit AND the property that carries it, so
    # there are two P2_has_type to the same term, one on US3014 and one on
    # US3014::definizione. The library declares both; this is not a doubling.
    pairs = _definition_triples(store)
    assert {o for _, o in pairs} == {URIRef(CROLLO)}
    assert len({s for s, _ in pairs}) == 2, pairs
    assert (URIRef(CROLLO), RDF.type, URIRef(CRM + "E55_Type")) in store
    assert stats["definitions_label_only"] == 0
    # two P2_has_type (unit, property; MICRO-PT82) + the E55_Type of the term
    # + its rdfs:label
    assert len(store) - before == 4, (before, len(store))


def test_a_word_outside_the_list_is_still_accepted_and_still_has_no_triple(client, tmp_path):
    c, writer = client
    assert post(c, "3005", {**BASE, "definizione": "piano pavimentale"})["ok"]
    unit = next(n for n in writer.section()["nodes"] if n["id"] == "US3005")
    assert "definition" not in unit["data"]
    prop = _definition_prop(writer, "US3005")
    assert prop["data"]["value"] == "piano pavimentale" and "concept" not in prop["data"]
    store, stats = _triples(tmp_path / "scavo.em.json")
    assert _definition_triples(store) == set() and stats["definitions_label_only"] == 0


def test_the_suggestion_never_writes_and_the_said_text_stays(client):
    """Decisione 1 (30 novembre): suggerire non è scrivere. Il testo detto
    resta finché una persona non sceglie; il suggerimento è spiegabile."""
    c, writer = client
    assert post(c, "3006", {**BASE, "definizione": "crollo di tegole e pietrame"})["ok"]
    near = c.get("/v1/schede/iccd-us-2021/vicini",
                 params={"campo": "definizione",
                         "testo": "crollo di tegole e pietrame"}).json()["terms"]
    assert near[0]["label"] == "strato di crollo"
    assert "crollo" in near[0]["why"]
    prop = _definition_prop(writer, "US3006")
    assert prop["data"]["value"] == "crollo di tegole e pietrame"
    assert "concept" not in prop["data"]
    # e un testo che non somiglia a niente non ha suggerimenti
    assert c.get("/v1/schede/iccd-us-2021/vicini",
                 params={"campo": "definizione", "testo": "chiodo di ferro"}).json()["terms"] == []


def test_writing_new_text_drops_the_term_chosen_before(client):
    c, writer = client
    term = {"concept": CROLLO, "label": "strato di crollo"}
    assert post(c, "3007", {**BASE, "definizione": term})["ok"]
    assert _definition_prop(writer, "US3007")["data"]["concept"] == term
    assert c.post("/v1/scheda/iccd-us-2021",
                  json={"us": "3007",
                        "values": {"definizione": "crollo di tegole"}}).json()["ok"]
    prop = _definition_prop(writer, "US3007")
    assert prop["data"]["value"] == "crollo di tegole"
    assert not prop["data"].get("concept"), "un testo nuovo non porta il termine di prima"


def test_the_interpretation_is_the_description_of_the_definition(client):
    """ICCD 4.0.0: INTERPRETAZIONE = descrizione della PropertyNode della
    definizione; riscrivere la sola definizione non la cancella."""
    c, writer = client
    assert post(c, "3008", {**BASE, "definizione": "strato di crollo",
                            "interpretazione": "crollo del tetto"})["ok"]
    prop = _definition_prop(writer, "US3008")
    assert prop["description"] == "crollo del tetto"
    unit = next(n for n in writer.section()["nodes"] if n["id"] == "US3008")
    assert unit.get("description") != "crollo del tetto"
    assert c.post("/v1/scheda/iccd-us-2021",
                  json={"us": "3008",
                        "values": {"definizione": "crollo di tegole"}}).json()["ok"]
    back = c.get("/v1/scheda/iccd-us-2021/unita?us=3008").json()["values"]
    assert back["definizione"] == "crollo di tegole"
    assert back["interpretazione"] == "crollo del tetto"


@pytest.mark.parametrize("fid,concept,qualia", [
    ("consistenza", "https://w3id.org/extendedmatrix/vocab/us-consistenza/friabile", "texture"),
    ("colore", "https://w3id.org/extendedmatrix/vocab/us-colore/marrone-scuro", "color"),
])
def test_a_qualia_box_lands_its_concept_as_the_property_value(client, fid, concept, qualia):
    c, writer = client
    assert post(c, "3014", {**BASE, fid: {"concept": concept, "label": "x"}})["ok"]
    section = writer.section()
    nodes = {n["id"]: n for n in section["nodes"]}
    props = [nodes[e["target"]] for e in section["edges"]
             if e["source"] == "US3014" and e["edge_type"] == "has_property"]
    (prop,) = [p for p in props if p["name"] == qualia]
    assert prop["description"] == concept, "il valore della PropertyNode è l'URI, non la parola"
