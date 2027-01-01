"""Chi ha scritto un nodo, nelle DUE forme (MICRO autore-d7-serie-sf253b, fase A).

La forma vecchia è `authorship.<casella>`; la nuova è `has_author` sul nodo,
con ruolo (il revisore non è l'autore), eredità (grafo → unità → proprietà),
sostituzione (l'esplicito prende il posto dell'ereditato) e revisori (si
sommano). `app/autori.py` copia la semantica di `authors_of` (s3Dgraphy
60b0f1ea); queste prove la tengono ferma.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import authorship                                       # noqa: E402
from app.assets import InMemoryAssetStore                        # noqa: E402
from app.autori import Autori, ai_boxes, old_form_marks           # noqa: E402
from app.tools import (act_of, build_registry, make_create_su,    # noqa: E402
                       make_update_su, RELATION_FIELDS)
from app.writer import LocalWriter                               # noqa: E402

ORCID = "0000-0002-1825-0097"


def _section(extra_nodes=(), extra_edges=()):
    nodes = [
        {"id": "g", "node_type": "graph", "name": "scavo"},
        {"id": "grp", "node_type": "ParadataNodeGroup", "name": "paradati"},
        {"id": "gen", "node_type": "author", "name": "Generale", "data": {}},
        {"id": "pers", "node_type": "author", "name": "Persona",
         "data": {"orcid": "0000-0002-1825-0097"}},
        {"id": "pers2", "node_type": "author", "name": "Persona bis",
         "data": {"orcid": "https://orcid.org/0000-0002-1825-0097"}},
        {"id": "rev", "node_type": "author", "name": "Revisore", "data": {}},
        {"id": "u1", "node_type": "StratigraphicUnit", "name": "US1"},
        {"id": "u2", "node_type": "StratigraphicUnit", "name": "US2"},
        {"id": "p1", "node_type": "property", "name": "def"},
        {"id": "p2", "node_type": "property", "name": "col"},
    ]
    edges = [
        {"id": "e1", "source": "g", "edge_type": "has_paradata_nodegroup", "target": "grp"},
        {"id": "e2", "source": "gen", "edge_type": "is_in_paradata_nodegroup", "target": "grp"},
        {"id": "e3", "source": "u1", "edge_type": "has_property", "target": "p1"},
        {"id": "e4", "source": "u2", "edge_type": "has_property", "target": "p2"},
    ]
    return {"nodes": nodes + list(extra_nodes), "edges": edges + list(extra_edges)}


def _has(edge_id, source, target, role=None):
    e = {"id": edge_id, "source": source, "edge_type": "has_author", "target": target}
    if role:
        e["attributes"] = {"role": role}
    return e


def test_EREDITA_DAL_GRAFO_UNITA_E_PROPRIETA():
    said = Autori(_section()).authors_of("p1")
    assert said["authors"] == ["gen"] and said["level"] == "graph"
    assert said["explicit"] == [] and said["inherited"] == ["gen"]


def test_L_AUTORE_ESPLICITO_PRENDE_IL_POSTO_DELL_EREDITATO():
    a = Autori(_section(extra_edges=[_has("h1", "u1", "pers")]))
    assert a.authors_of("u1")["authors"] == ["pers"]
    # la proprietà eredita dall'unità, non più dal grafo
    assert a.authors_of("p1")["authors"] == ["pers"]
    # l'altra unità resta del grafo
    assert a.authors_of("u2")["authors"] == ["gen"]
    # e una proprietà con un autore suo lo tiene
    b = Autori(_section(extra_edges=[_has("h1", "u1", "pers"), _has("h2", "p1", "rev")]))
    assert b.authors_of("p1")["authors"] == ["rev"]


def test_IL_REVISORE_NON_E_L_AUTORE_E_NON_PASSA_ALLE_PROPRIETA():
    a = Autori(_section(extra_edges=[_has("h1", "u1", "rev", role="revisore")]))
    said = a.authors_of("u1")
    assert said["authors"] == ["gen"], "il revisore non toglie e non diventa l'autore"
    assert said["revisers"] == ["rev"]
    assert a.authors_of("p1")["revisers"] == []
    who = a.who("u1")
    assert [p["id"] for p in who["authors"]] == ["gen"]
    assert [p["id"] for p in who["revisers"]] == ["rev"]
    assert who["inherited"] is True


def test_I_REVISORI_SI_SOMMANO_E_UNA_PERSONA_E_UN_NODO():
    a = Autori(_section(extra_edges=[
        _has("h1", "u1", "pers"), _has("h2", "u1", "pers2"),
        _has("h3", "u1", "rev", role="revisore"),
        _has("h4", "u1", "gen", role="revisore")]))
    said = a.authors_of("u1")
    assert said["authors"] == ["pers"], "due nodi con lo stesso ORCID sono uno"
    assert sorted(said["revisers"]) == ["gen", "rev"]


def test_LA_FORMA_VECCHIA_SI_LEGGE_ANCORA():
    node = {"id": "u1", "data": {"authorship.definizione": {"by": "ai", "model": "m"},
                                 "authorship.colore": {"by": "human"}}}
    assert sorted(old_form_marks(node)) == ["colore", "definizione"]
    assert ai_boxes(node) == 1
    assert authorship.read(node, "definizione")["by"] == "ai"


def test_LA_FORMA_NUOVA_AI_ASSISTED_SENZA_VALIDAZIONE_ASPETTA_UNA_PERSONA():
    unit = {"id": "u1", "data": {}}
    prop = {"id": "p1", "data": {"ai_assisted": {"model": "m"}}}
    assert ai_boxes(prop) == 1
    said = authorship.read(unit, "definizione", [prop])
    assert said["by"] == "ai" and said["validated"] is False
    prop["data"]["validated_by"] = "0000-0002-1825-0097"
    said = authorship.read(unit, "definizione", [prop])
    assert said["validated"] is True
    assert ai_boxes(prop) == 0


def test_D7_NOME_DELL_ATTO_IN_ACT_NAME_E_PROGRAMMA_IN_SOFTWARE(tmp_path):
    w = LocalWriter(str(tmp_path / "s.em.json"), study="Saggio")
    res = make_create_su(w).handler({"us": "12"}, ORCID)
    assert res.ok
    d7 = res.delta.process["data"]
    assert d7["act_name"] == "create_su"
    # SF253c: StratiField si dichiara col suo nome; `source` resta quello di prima
    assert d7["software"][0]["name"] == "StratiField"
    assert d7["source"] == "stratigraph-chatbot"
    assert "tool" not in d7
    assert act_of(d7) == "create_su"


def test_ACT_OF_LEGGE_ACT_NAME_POI_SOFTWARE_POI_TOOL():
    assert act_of({"act_name": "a", "software": [{"name": "b"}], "tool": "c"}) == "a"
    assert act_of({"software": [{"name": "b"}], "tool": "c"}) == "b"
    assert act_of({"tool": "c"}) == "c"
    assert act_of({"tool": {"name": "d"}}) == "d"
    # un programma in `software` non è mai l'atto (una stanza convertita, SF253c)
    assert act_of({"software": [{"name": "StratiField", "version": "1"}]}) == ""
    assert act_of({"software": [{"name": "stratigraph-chatbot"}], "tool": "c"}) == "c"


def test_REGOLA_9_UN_RAPPORTO_DI_UN_MODELLO_NON_SI_SCRIVE_FINCHE_NESSUNO_LO_CONFERMA(tmp_path):
    w = LocalWriter(str(tmp_path / "s.em.json"), study="Saggio")
    build_registry(w, InMemoryAssetStore())
    assert make_create_su(w).handler({"us": "12"}, ORCID).ok
    assert make_create_su(w).handler({"us": "13"}, ORCID).ok
    box = RELATION_FIELDS["copre"]
    update = make_update_su(w)

    proposed = update.handler({"us": "12", "fields": {box: ["13"]},
                               "authored_by": {box: "ai"}, "model": "m"}, ORCID)
    edges = [e for e in w.section()["edges"] if e.get("edge_type") == "overlies"]
    assert edges == [], "il modello ha proposto: nessun arco"
    assert box in proposed.data["refused"] and "persona" in proposed.data["refused"][box]

    # la persona conferma, a suo nome: l'arco c'è e porta chi l'ha scritto
    other = "0000-0001-5109-3700"
    confirmed = update.handler({"us": "12", "fields": {box: ["13"]}}, other)
    assert confirmed.ok, confirmed.message
    edges = [e for e in w.section()["edges"] if e.get("edge_type") == "overlies"]
    assert len(edges) == 1
    stamp = (edges[0].get("attributes") or {}).get("created_by")
    assert stamp == other, f"il timbro dell'arco è di chi conferma: {edges[0]}"
