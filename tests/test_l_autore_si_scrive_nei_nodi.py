"""L'autore si scrive nei nodi, mai nelle caselle (MICRO SF253b, fase B).

`sign_new` quando si crea, `add_reviser` quando si modifica il contenuto di un
nodo di un altro, `ai_assisted` sul testo di un modello, `validated_by` per il
controllo di una persona; mai più `authorship.<casella>`, che si continua a
leggere (tests/test_l_autore_dei_nodi.py).

SF253c (E.D., 30 dicembre 2026, 10:35): un modello è un SUPPORTO, mai un
autore; chi è già autore e modifica resta autore e non diventa revisore.
SF253d (E.D., 1 gennaio 2027, 08:15, prevale su SF253c): accanto al modello
c'è sempre la persona che ha usato lo strumento, ed è lei l'autrice di ciò che
il modello ha scritto intero; chi verifica senza cambiare NON diventa autore.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import authorship                                       # noqa: E402
from app.autori import Autori                                    # noqa: E402
from app.tools import (make_create_su, make_update_su,           # noqa: E402
                       make_validate_field)
from app.writer import LocalWriter                               # noqa: E402

ORCID = "0000-0002-1825-0097"
ALTRO = "0000-0001-5109-3700"


def _writer(tmp_path):
    return LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")


def _authors(writer, node_id):
    a = Autori(writer.section())
    said = a.authors_of(node_id)
    orcid = lambda i: ((writer.node(i) or {}).get("data") or {}).get("orcid")   # noqa: E731
    return ([orcid(i) for i in said["authors"]], [orcid(i) for i in said["revisers"]])


def _supports(writer, node_id):
    return Autori(writer.section()).authors_of(node_id)["supported_by"]


def _has_no_old_form(writer):
    for node in writer.section()["nodes"]:
        assert not [k for k in (node.get("data") or {}) if k.startswith("authorship.")], node["id"]


def test_CHI_CREA_FIRMA_L_UNITA_E_LE_SUE_PROPRIETA_LA_EREDITANO(tmp_path):
    w = _writer(tmp_path)
    assert make_create_su(w).handler({"us": "12"}, ORCID).ok
    assert make_update_su(w).handler(
        {"us": "12", "fields": {"definizione": "strato", "colore": "bruno"}}, ORCID).ok
    authors, revisers = _authors(w, "US12")
    assert authors == [ORCID] and revisers == []
    # un solo arco sull'unità: le proprietà ereditano, non si firmano una a una
    signed = [e for e in w.section()["edges"] if e["edge_type"] == "has_author"]
    assert [e["source"] for e in signed] == ["US12"], signed
    _has_no_old_form(w)


def test_CHI_MODIFICA_IL_CONTENUTO_DI_UN_ALTRO_E_REVISORE(tmp_path):
    w = _writer(tmp_path)
    make_create_su(w).handler({"us": "12"}, ORCID)
    assert make_update_su(w).handler(
        {"us": "12", "fields": {"descrizione": "terra bruna"}}, ALTRO).ok
    authors, revisers = _authors(w, "US12")
    assert authors == [ORCID], "il revisore non è l'autore"
    assert revisers == [ALTRO]
    edge = next(e for e in w.section()["edges"]
                if e["edge_type"] == "has_author"
                and (e.get("attributes") or {}).get("role"))
    assert edge["attributes"]["role"] == "revisore"
    # e la stessa persona che torna a modificare non diventa revisora di se stessa
    make_update_su(w).handler({"us": "12", "fields": {"descrizione": "terra nera"}}, ORCID)
    assert _authors(w, "US12") == ([ORCID], [ALTRO])


def test_UN_TESTO_DI_UN_MODELLO_PORTA_AI_ASSISTED_E_IL_MODELLO_E_UN_SUPPORTO(tmp_path):
    w = _writer(tmp_path)
    make_create_su(w).handler({"us": "12"}, ORCID)
    assert make_update_su(w).handler(
        {"us": "12", "fields": {"descrizione": "crollo del tetto"},
         "authored_by": {"descrizione": "ai"}, "model": "llama-3.2-3b"}, ORCID).ok
    unit = w.node("US12")
    marker = unit["data"]["ai_assisted"]
    assert marker["model"] == "llama-3.2-3b" and marker["fields"] == ["descrizione"]
    kinds = {n["id"]: n["node_type"] for n in w.section()["nodes"]}
    assert kinds[marker["by"]] == "author_ai"
    assert "validated_by" not in unit["data"]
    _has_no_old_form(w)
    said = authorship.read(unit, "descrizione")
    assert said["by"] == authorship.AI and said["validated"] is False
    # il modello non è autore né revisore: è un supporto; la persona resta l'autore
    assert _authors(w, "US12") == ([ORCID], [])
    assert _supports(w, "US12") == [marker["by"]]
    to_model = [e for e in w.section()["edges"]
                if e["edge_type"] == "has_author" and e["target"] == marker["by"]]
    assert to_model and not any((e.get("attributes") or {}).get("role") for e in to_model), \
        "l'arco verso un modello non ha ruolo, anche se ha cambiato un testo che c'era"
    who = Autori(w.section()).who("US12")
    assert [p.get("ai") for p in who["authors"]] == [None]
    assert who["supported_by"] and who["supported_by"][0]["ai"] is True


def test_CHI_VERIFICA_SENZA_CAMBIARE_NON_DIVENTA_AUTORE(tmp_path):
    w = _writer(tmp_path)
    make_create_su(w).handler({"us": "12"}, ORCID)
    make_update_su(w).handler(
        {"us": "12", "fields": {"descrizione": "crollo"},
         "authored_by": {"descrizione": "ai"}, "model": "m"}, ORCID)
    edges = sorted(e["id"] for e in w.section()["edges"] if e["edge_type"] == "has_author")
    assert make_validate_field(w).handler(
        {"us": "12", "fields": ["descrizione"]}, ALTRO).ok
    unit = w.node("US12")
    assert unit["data"]["validated_by"] and unit["data"]["validated_at"]
    assert authorship.read(unit, "descrizione")["validated"] is True
    assert _authors(w, "US12") == ([ORCID], []), "chi verifica non è autore né revisore"
    assert sorted(e["id"] for e in w.section()["edges"]
                  if e["edge_type"] == "has_author") == edges, "nessun arco d'autore"
    assert _supports(w, "US12"), "il modello resta, come supporto"
    assert (w.node(unit["data"]["validated_by"]).get("data") or {}).get("orcid") == ALTRO
    _has_no_old_form(w)


def test_CIO_CHE_IL_MODELLO_CREA_E_DI_CHI_HA_USATO_LO_STRUMENTO(tmp_path):
    w = _writer(tmp_path)
    make_create_su(w).handler({"us": "12"}, ORCID)
    # ALTRO lancia la scheda sulla US di ORCID, e il modello scrive una proprietà nuova
    assert make_update_su(w).handler(
        {"us": "12", "fields": {"colore": "bruno"},
         "authored_by": {"colore": "ai"}, "model": "m"}, ALTRO).ok
    prop = next(n for n in w.section()["nodes"]
                if ((n.get("data") or {}).get("scheda") or {}).get("field") == "colore")
    assert _authors(w, prop["id"]) == ([ALTRO], []), \
        "l'autore è la persona accanto al modello, mai il modello"
    assert _authors(w, "US12") == ([ORCID], []), "l'unità resta del suo autore"
    assert _supports(w, "US12"), "il modello è il supporto"
    kinds = {n["id"]: n["node_type"] for n in w.section()["nodes"]}
    assert not [e for e in w.section()["edges"] if e["edge_type"] == "has_author"
                and kinds.get(e["target"]) == "author_ai"
                and (e.get("attributes") or {}).get("role")]


def test_CHI_E_GIA_AUTORE_E_MODIFICA_RESTA_AUTORE_E_NON_REVISORE(tmp_path):
    w = _writer(tmp_path)
    make_create_su(w).handler({"us": "12"}, ORCID)
    make_update_su(w).handler({"us": "12", "fields": {"descrizione": "uno"}}, ALTRO)
    make_update_su(w).handler({"us": "12", "fields": {"descrizione": "due"}}, ORCID)
    make_update_su(w).handler({"us": "12", "fields": {"descrizione": "tre"}}, ALTRO)
    assert _authors(w, "US12") == ([ORCID], [ALTRO])
    roles = [(e.get("attributes") or {}).get("role") for e in w.section()["edges"]
             if e["edge_type"] == "has_author"]
    assert roles.count("revisore") == 1, roles


def test_UN_TESTO_NUOVO_DEL_MODELLO_TOGLIE_LA_VERIFICA_DI_PRIMA(tmp_path):
    w = _writer(tmp_path)
    make_create_su(w).handler({"us": "12"}, ORCID)
    ai = {"authored_by": {"descrizione": "ai"}, "model": "m"}
    make_update_su(w).handler({"us": "12", "fields": {"descrizione": "uno"}, **ai}, ORCID)
    make_validate_field(w).handler({"us": "12", "fields": ["descrizione"]}, ALTRO)
    make_update_su(w).handler({"us": "12", "fields": {"descrizione": "due"}, **ai}, ORCID)
    said = authorship.read(w.node("US12"), "descrizione")
    assert said["validated"] is False, "un testo nuovo aspetta una persona"


def test_LA_SOGLIA_DI_S3DGRAPHY_E_LA_DEV255_CON_SF253D():
    import re

    text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'"s3dgraphy>=1\.6\.0\.dev255"', text)
    from s3dgraphy.ai_validation import models_without_person  # noqa: F401 — SF253d
