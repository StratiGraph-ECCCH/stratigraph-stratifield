"""L'autore si scrive nei nodi, mai nelle caselle (MICRO SF253b, fase B).

`sign_new` quando si crea, `add_reviser` quando si modifica il contenuto di un
nodo di un altro, `ai_assisted` sul testo di un modello, `validated_by` per il
controllo di una persona; mai più `authorship.<casella>`, che si continua a
leggere (tests/test_l_autore_dei_nodi.py).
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


def test_UN_TESTO_DI_UN_MODELLO_PORTA_AI_ASSISTED_E_IL_MODELLO_COME_AUTORE(tmp_path):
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


def test_IL_CONTROLLO_DI_UNA_PERSONA_E_VALIDATED_BY_E_NON_LA_FA_AUTRICE(tmp_path):
    w = _writer(tmp_path)
    make_create_su(w).handler({"us": "12"}, ORCID)
    make_update_su(w).handler(
        {"us": "12", "fields": {"descrizione": "crollo"},
         "authored_by": {"descrizione": "ai"}, "model": "m"}, ORCID)
    assert make_validate_field(w).handler(
        {"us": "12", "fields": ["descrizione"]}, ALTRO).ok
    unit = w.node("US12")
    assert unit["data"]["validated_by"] and unit["data"]["validated_at"]
    said = authorship.read(unit, "descrizione")
    assert said["validated"] is True
    authors, _ = _authors(w, "US12")
    assert ALTRO not in authors, "chi controlla non diventa autore (domanda aperta per E.D.)"
    _has_no_old_form(w)


def test_UN_TESTO_NUOVO_DEL_MODELLO_TOGLIE_LA_VERIFICA_DI_PRIMA(tmp_path):
    w = _writer(tmp_path)
    make_create_su(w).handler({"us": "12"}, ORCID)
    ai = {"authored_by": {"descrizione": "ai"}, "model": "m"}
    make_update_su(w).handler({"us": "12", "fields": {"descrizione": "uno"}, **ai}, ORCID)
    make_validate_field(w).handler({"us": "12", "fields": ["descrizione"]}, ALTRO)
    make_update_su(w).handler({"us": "12", "fields": {"descrizione": "due"}, **ai}, ORCID)
    said = authorship.read(w.node("US12"), "descrizione")
    assert said["validated"] is False, "un testo nuovo aspetta una persona"


def test_LA_SOGLIA_DI_S3DGRAPHY_E_LA_DEV254():
    import re

    text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'"s3dgraphy>=1\.6\.0\.dev254"', text)
