"""Chi ha scritto quel campo — e le due prove che il prompt dice che nessuno fa.

La prima è facile: un campo passato dal modello porta l'autore AI.

**La seconda è quella che di solito nessuno fa**: un campo dettato e
trascritto VERBATIM non cambia autore. Sarebbe stato comodo marcare AI tutto
ciò che entra da un microfono — e avrebbe attribuito a una macchina ogni parola
detta sullo scavo.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import authorship                                       # noqa: E402
from app.assets import InMemoryAssetStore                        # noqa: E402
from app.intent import understand                                # noqa: E402
from app.tools import (build_registry, make_create_su,            # noqa: E402
                       make_update_su, make_validate_field, unit_id_for)
from app.writer import LocalWriter                               # noqa: E402
from app.tools import act_of  # noqa: E402

ORCID = "0000-0002-1825-0097"
ALTRO = "0000-0001-5109-3700"


@pytest.fixture
def writer(tmp_path):
    w = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    assert make_create_su(w).handler({"us": "12"}, ORCID).ok
    # ICCD US 4.0.0: l'INTERPRETAZIONE è la descrizione della PropertyNode della
    # DEFINIZIONE, e senza definizione non ha dove andare. Fino al 30 novembre
    # questi test la scrivevano per errore sulla descrizione dell'unità.
    assert make_update_su(w).handler({"us": "12", "fields": {"definizione": "strato"}},
                                     ORCID).ok
    return w


def node(writer):
    return writer.node("US12")


def reads(writer, field):
    """Che cosa dice il grafo di una casella, nelle due forme: l'unità e i
    nodi che la casella ha scritto (la forma nuova sta sul nodo)."""
    from app.tools import _nodes_of_field

    return authorship.read(node(writer), field, _nodes_of_field(writer, "US12", field))


def orcid_of(writer, author_id):
    """L'ORCID iD dell'`AuthorNode` che una firma nomina."""
    found = writer.node(author_id) or {}
    return (found.get("data") or {}).get("orcid")


# ── 0 · il datamodel, misurato ──────────────────────────────────────────────

def test_an_ai_author_is_a_type_the_datamodel_already_declares():
    """Nessun tipo di nodo nuovo: il recinto lo vieta, e non serve.

    **Il numero scritto se n'è andato (19 ottobre).** Il test diceva
    `len(targets) == 32`, ed era rosso da quando s3Dgraphy ne dichiara 31: un
    numero scritto a mano è un'affermazione su una versione che nessuno ha
    nominato. Adesso la versione è nominata DA QUALCUNO — la testata della
    scheda compilata e vendorata (`schede/…`, `header.datamodel`) dice contro
    quale datamodel dei nodi la ricetta è stata verificata — e il test chiede
    che l's3Dgraphy che gira sia quello. Se diverge, il rosso dice le due
    versioni, che è l'allarme utile; il conteggio non lo era."""
    import json
    import pathlib

    import s3dgraphy
    from s3dgraphy.mappings.authoring import target_groups

    from app.tools import reference_scheda

    declared = reference_scheda().datamodel["nodes"]
    running = json.loads((pathlib.Path(s3dgraphy.__file__).parent / "JSON_config"
                          / "s3Dgraphy_node_datamodel.json").read_text(
        encoding="utf-8"))["s3Dgraphy_data_model_version"]
    assert running == declared, (
        f"s3Dgraphy dichiara i nodi {running}, la scheda compilata è stata "
        f"verificata contro {declared}: ricompila e rivendora (sync-schede.sh)")

    # Il fatto che il test custodisce: l'autore AI è un tipo che il datamodel
    # GIÀ dichiara, e non un tipo di nodo nuovo. QUALE classe sia non lo scrive
    # questo test: la legge dalla dichiarazione di `AuthorAINode` nel datamodel
    # dei nodi. Fino a 1.6.79 era `E39 Actor`; da 1.6.80 (s3Dgraphy MICRO-PT71/
    # PT73, decisione di E.D. 18–19 dicembre) è `prov:SoftwareAgent` — un
    # agente AI non è un attore CIDOC, e chi risponde del suo lavoro è una
    # persona (`validated_by`). Il test era rosso perché diceva a mano la
    # classe vecchia: adesso segue quella dichiarata.
    from s3dgraphy.mappings.authoring import cidoc_index

    datamodel = json.loads((pathlib.Path(s3dgraphy.__file__).parent / "JSON_config"
                            / "s3Dgraphy_node_datamodel.json").read_text(
        encoding="utf-8"))
    entries = [sec[authorship.AI_AUTHOR_NODE_TYPE] for sec in datamodel.values()
               if isinstance(sec, dict)
               and isinstance(sec.get(authorship.AI_AUTHOR_NODE_TYPE), dict)
               and sec[authorship.AI_AUTHOR_NODE_TYPE].get("class")
               == authorship.AI_AUTHOR_NODE_TYPE]
    assert len(entries) == 1, "il datamodel deve dichiarare AuthorAINode una volta"
    ai_class = entries[0]["mapping"]["cidoc"]
    assert ai_class

    targets = [t for g in target_groups() for t in g["targets"]]
    ai = [t for t in targets
          if authorship.AI_AUTHOR_NODE_TYPE in (t.get("em_candidates") or [])]
    assert len(ai) == 1
    assert ai[0]["cidoc"] == ai_class
    declared_ai = [c for c in cidoc_index()["classes"].get(ai_class, [])
                   if c["em_type"] == authorship.AI_AUTHOR_NODE_TYPE]
    assert len(declared_ai) == 1
    assert declared_ai[0]["label"] == entries[0]["label"]


def test_the_authorship_key_collides_with_nothing_the_crdt_reserves():
    """Guardato, non sperato."""
    from s3dgraphy.crdt import META_KEYS

    assert authorship.PREFIX not in META_KEYS
    assert authorship.field_key("colore") not in META_KEYS


def test_authorship_of_two_fields_merges_independently(writer):
    """La ragione della chiave nidificata: due persone che validano due campi
    diversi non si sovrascrivono. Il CRDT dà a `data.authorship.X` un orologio
    di campo suo, e questo è il test di quel fatto."""
    writer.update("US12", {"colore": "bruno",
                           authorship.field_key("colore"): {"by": "ai"}},
                  author=ORCID)
    writer.update("US12", {"misure": "0,25",
                           authorship.field_key("misure"): {"by": "human"}},
                  author=ALTRO)

    clocks = node(writer)["data"]["field_clocks"]
    assert "data.authorship.colore" in clocks
    assert "data.authorship.misure" in clocks
    assert clocks["data.authorship.colore"]["by"] == ORCID
    assert clocks["data.authorship.misure"]["by"] == ALTRO


# ── 1 · UN CAMPO COMPOSTO DAL MODELLO LO PORTA SCRITTO ─────────────────────

def test_a_field_the_model_composed_carries_the_ai_author(writer):
    result = make_update_su(writer).handler(
        {"us": "12",
         "fields": {"interpretazione": "crollo del tetto"},
         "authored_by": {"interpretazione": "ai"},
         "model": "llama-3.2-3b"}, ORCID)
    assert result.ok, result.message

    said = reads(writer, "interpretazione")
    assert said["by"] == authorship.AI
    assert said["model"] == "llama-3.2-3b"
    assert said["validated"] is False
    assert said["declared"] is True


def test_a_verbatim_field_does_NOT_change_author(writer):
    """**LA PROVA CHE DI SOLITO NESSUNO FA.**

    Lo stesso atto, lo stesso microfono, la stessa persona — e nessun modello
    di mezzo. Il campo resta suo. Se questo test diventasse rosso, ogni parola
    detta sullo scavo sarebbe attribuita a una macchina.
    """
    result = make_update_su(writer).handler(
        {"us": "12", "fields": {"descrizione": "terra bruna con inclusi"}},
        ORCID)
    assert result.ok, result.message

    said = reads(writer, "descrizione")
    assert said["by"] == authorship.HUMAN
    assert said["validated"] is False
    assert "model" not in said or said["model"] is None


def test_the_two_kinds_of_field_sit_side_by_side_on_one_unit(writer):
    """Il caso normale, non l'eccezione: undici campi di una persona e uno del
    modello. È il motivo per cui l'autorialità è per CAMPO."""
    make_update_su(writer).handler(
        {"us": "12",
         "fields": {"descrizione": "terra bruna", "interpretazione": "crollo"},
         "authored_by": {"interpretazione": "ai"},
         "model": "llama-3.2-3b"}, ORCID)

    stored = node(writer)
    assert authorship.read(stored, "descrizione")["by"] == authorship.HUMAN
    assert authorship.read(stored, "interpretazione")["by"] == authorship.AI
    assert authorship.needs_validation(
        stored, ["descrizione", "interpretazione"]) == ["interpretazione"]


def test_transcription_alone_is_not_the_criterion():
    """Whisper trascrive, non compone. Il criterio è `Intent.via`, che vale
    `rules` quando nessun modello di intento è stato coinvolto — ed è ciò che
    `intent.py` dichiara di riportare proprio per questo."""
    import tempfile

    w = LocalWriter(tempfile.mkdtemp() + "/s.em.json")
    registry = build_registry(w, InMemoryAssetStore())
    understood = understand("crea una nuova scheda per la us 12", registry)
    assert understood.via == "rules", (
        "se questa frase passasse dal modello, il criterio dovrebbe essere "
        "ridiscusso: verrebbe marcata AI una dettatura verbatim")


def test_a_field_written_before_this_mechanism_existed_reads_as_human(writer):
    """Nessuna riscrittura della storia: le schede già compilate non
    diventano AI perché il marcatore non c'era."""
    writer.update("US12", {"colore": "bruno"}, author=ORCID)
    said = reads(writer, "colore")
    assert said["by"] == authorship.HUMAN
    assert said["declared"] is False, (
        "un campo senza marcatore non deve sembrare uno marcato `human`: "
        "la differenza è fra «nessuno l'ha detto» e «qualcuno l'ha detto»")


def test_an_author_that_is_neither_is_refused():
    with pytest.raises(ValueError) as refusal:
        authorship.stamp("chatgpt")
    assert "human" in str(refusal.value) and "ai" in str(refusal.value)


def test_the_marks_do_not_get_counted_as_fields(writer):
    """Chi ha compilato due caselle deve leggere «2 campi aggiornati», non
    quattro."""
    result = make_update_su(writer).handler(
        {"us": "12", "fields": {"colore": "bruno",
                                "misure": [{"qualia": "thickness",
                                            "value": "0,25", "unit": "m"}]},
         "authored_by": {"colore": "ai"}}, ORCID)
    assert result.ok
    assert len(result.data["updated"]) == 2, result.data["updated"]
    assert "2 campi aggiornati" in result.message


# ── 2 · LA VALIDAZIONE TRASFERISCE L'AUTORIALITÀ ───────────────────────────

def test_validating_transfers_the_authorship_to_the_person(writer):
    """PRIMA e DOPO, sul grafo."""
    make_update_su(writer).handler(
        {"us": "12", "fields": {"interpretazione": "crollo del tetto"},
         "authored_by": {"interpretazione": "ai"},
         "model": "llama-3.2-3b"}, ORCID)

    prima = reads(writer, "interpretazione")
    assert prima["by"] == authorship.AI and not prima["validated"]

    result = make_validate_field(writer).handler(
        {"us": "12", "fields": ["interpretazione"]}, ALTRO)
    assert result.ok, result.message
    assert result.data["validated"] == ["interpretazione"]

    # MICRO-SF253b fase B: la firma è `validated_by`/`validated_at` sul nodo che
    # la casella ha scritto; chi controlla NON diventa l'autore (domanda aperta
    # per E.D.), e il modello resta scritto com'era
    dopo = reads(writer, "interpretazione")
    assert dopo["validated"] is True
    assert orcid_of(writer, dopo["validated_by"]) == ALTRO
    assert dopo["validated_at"]
    assert dopo["by"] == authorship.AI


def test_validation_keeps_the_memory_of_how_the_value_arrived(writer):
    """Cancellarla trasformerebbe una validazione in una riscrittura della
    storia: fra tre anni nessuno saprebbe più che quel testo l'aveva proposto
    una macchina."""
    make_update_su(writer).handler(
        {"us": "12", "fields": {"interpretazione": "crollo"},
         "authored_by": {"interpretazione": "ai"},
         "model": "llama-3.2-3b"}, ORCID)
    make_validate_field(writer).handler(
        {"us": "12", "fields": ["interpretazione"]}, ALTRO)

    stored = reads(writer, "interpretazione")
    assert stored["by"] == authorship.AI
    assert stored["model"] == "llama-3.2-3b"
    assert stored["validated"] is True


def test_validation_does_not_touch_the_value(writer):
    """«Ho letto e va bene» non è «ho cambiato». Un tool che facesse entrambe
    le cose renderebbe impossibile distinguerle nel record."""
    make_update_su(writer).handler(
        {"us": "12", "fields": {"interpretazione": "crollo del tetto"},
         "authored_by": {"interpretazione": "ai"}}, ORCID)
    from app.operazioni import values_from_graph
    from app.tools import reference_scheda

    make_validate_field(writer).handler(
        {"us": "12", "fields": ["interpretazione"]}, ALTRO)
    # il valore è la PropertyNode della ricetta, riletta con la stessa ricetta
    back = values_from_graph(reference_scheda(), writer.section(), "US12")
    assert back["values"]["interpretazione"] == "crollo del tetto"
    assert back["authored_by"]["interpretazione"] == "human"
    assert back["validated"] == ["interpretazione"]


def test_validating_a_field_nobody_composed_is_not_a_tick(writer):
    """Nessuna spunta accanto a un'affermazione che nessuno ha messo in
    dubbio: un campo scritto da una persona non ha bisogno di validazione, e
    dirgli di sì sarebbe un'affermazione che nessuno ha fatto."""
    make_update_su(writer).handler(
        {"us": "12", "fields": {"descrizione": "terra bruna"}}, ORCID)

    result = make_validate_field(writer).handler(
        {"us": "12", "fields": ["descrizione"]}, ALTRO)
    assert result.ok
    assert result.data["validated"] == []
    assert result.data["skipped"] == ["descrizione"]
    assert "niente da validare" in result.message

    said = reads(writer, "descrizione")
    assert said["validated"] is False
    assert said["by"] == authorship.HUMAN


def test_validating_twice_is_not_a_second_validation(writer):
    make_update_su(writer).handler(
        {"us": "12", "fields": {"interpretazione": "crollo"},
         "authored_by": {"interpretazione": "ai"}}, ORCID)
    tool = make_validate_field(writer)
    first = tool.handler({"us": "12", "fields": ["interpretazione"]}, ALTRO)
    second = tool.handler({"us": "12", "fields": ["interpretazione"]}, ORCID)
    assert first.data["validated"] == ["interpretazione"]
    assert second.data["validated"] == []
    # …e il primo validatore resta quello
    assert orcid_of(writer, reads(writer, "interpretazione")["validated_by"]) == ALTRO


def test_validating_on_a_unit_that_is_not_there_is_refused(writer):
    result = make_validate_field(writer).handler(
        {"us": "99", "fields": ["colore"]}, ORCID)
    assert not result.ok
    assert "99" in result.message


def test_the_act_of_validating_is_recorded(writer):
    make_update_su(writer).handler(
        {"us": "12", "fields": {"interpretazione": "crollo"},
         "authored_by": {"interpretazione": "ai"}}, ORCID)
    make_validate_field(writer).handler(
        {"us": "12", "fields": ["interpretazione"]}, ALTRO)

    doc = json.loads(writer.path.read_text(encoding="utf-8"))
    section = next(iter(doc["graphs"].values()))
    tools = {act_of(n["data"]) for n in section["nodes"]
             if n.get("node_type") == "dtc_process"}
    assert "validate_field" in tools
