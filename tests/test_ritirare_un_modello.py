"""Ritirare un modello, e il modello da collocare (MICRO 23 dic 2026).

La proposta del referto «la serie vista dall'iPad», approvata da E.D. il 23
dicembre 2026 così com'è:

1. ritira chi ha chiesto la ricostruzione (`created_by` del D7) o chi ha il
   ruolo nella stanza, come per le foto;
2. escono dalla stanza la risorsa del modello e la sua registrazione
   (`RegistrationTransformNode`, l'eventuale `GCPSet`), coi due atti di
   `retract_ops`. Il D7 di ricostruzione RESTA, e un D7 di ritiro lo cita. La
   serie e i suoi scatti restano;
3. i byte li toglie il server (`DELETE /v1/rooms/{id}/asset/{ref}`), anche i
   prodotti secondari in `data.products` del D7;
4. la domanda: «Ritira il modello? La serie resta, e puoi ricostruirlo»;
5. il bottone sta nella scheda del modello e nella riga della serie, che poi
   torna a offrire «Ricostruisci».

E il modello da collocare (decisione di E.D., 23 dic): un modello non scalato
né georiferito atterra come DOCUMENTO; qui si leggono tutte e due le forme
(quella vecchia, RM con una registrazione senza scala, e la nuova).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.contract import GraphDelta, invoke   # noqa: E402
from app.foto import MAY_ANY                  # noqa: E402
from tests.test_field_signature import LOCALES   # noqa: E402
from tests.test_la_serie_per_la_fotogrammetria import (   # noqa: E402,F401
    ORCID, _chiudi, _deposita, _jpeg, _sha, node)
from app.tools import act_of                  # noqa: E402

ALTRO = "0000-0001-5109-3700"
WEB = Path(__file__).resolve().parent.parent / "web"
GLB = "sha256:" + "cd" * 32
MESH = "sha256:" + "ee" * 32
CAMERE = "sha256:" + "ca" * 32


def _serie(writer, registry):
    raw = _jpeg(b"m" * 30)
    _deposita(registry, raw)
    return _chiudi(registry, [{"sha256": _sha(raw)}]).data["acquisition_id"], raw


def _modello(writer, registry, *, chi=ORCID, scale_origin=None, gcp=False,
             products=True, glb=GLB):
    from s3dgraphy.nodes.georeferencing_node import GCPSetNode
    from s3dgraphy.photogrammetry.delta import ProducedModel, build_photogrammetry_delta
    acq, _ = _serie(writer, registry)
    extra = {}
    if gcp:
        extra = {"mode": "absolute", "gcp_set": GCPSetNode(
            "gcp.serie", crs="EPSG:6708",
            points=[{"id": f"g{i}", "world": [i, i * 2.0, 1.0],
                     "observations": [{"image": "a.jpg", "pixel": [1.0, 2.0]}]}
                    for i in range(3)])}
    fatto = build_photogrammetry_delta(
        input_resources=[], acquisition=acq, subject="US10", author=chi,
        at="2026-12-23T17:21:00Z", tool={"name": "NodeODM", "version": "3.5.4"},
        scale_origin=scale_origin,
        products=([{"role": "mesh", "checksum": MESH, "media_type": "model/obj"},
                   {"role": "cameras", "checksum": CAMERE,
                    "media_type": "application/json"}] if products else None),
        output_model=ProducedModel(checksum=glb, name="NodeODM model",
                                   media_type="model/gltf-binary"), **extra)
    assert fatto.ok, fatto.message
    writer.apply(GraphDelta(nodes=fatto.delta.nodes, edges=fatto.delta.edges,
                            process=fatto.delta.process, author=chi))
    return acq, fatto


def _documento(writer, registry):
    """LA FORMA NUOVA (s3Dgraphy, MICRO «il modello non collocato è un
    documento»): la risorsa glb sotto un DocumentNode legato alle US, senza
    registrazione."""
    acq, _ = _serie(writer, registry)
    model = {"id": "model.doc", "node_type": "resource", "name": "NodeODM model",
             "data": {"url": GLB, "checksum": GLB, "media_type": "model/gltf-binary",
                      "resource_type": "3d_model", "created_by": ORCID,
                      "created_at": "2026-12-23T18:00:00Z"}}
    doc = {"id": "doc.model", "node_type": "document", "name": "Modello della serie",
           "data": {"created_by": ORCID}}
    proc = {"id": "d7.doc", "node_type": "dtc_process", "name": "NodeODM reconstruction",
            "data": {"dtc_kind": "photogrammetry", "tool": {"name": "NodeODM"},
                     "created_by": ORCID}}
    writer.apply(GraphDelta(nodes=[model, doc, proc], edges=[
        {"id": "e1", "source": "doc.model", "target": "model.doc",
         "edge_type": "has_linked_resource"},
        {"id": "e2", "source": "US10", "target": "doc.model",
         "edge_type": "has_documentation"},
        {"id": "e3", "source": "d7.doc", "target": "model.doc", "edge_type": "dtc_had_output"},
        {"id": "e4", "source": "d7.doc", "target": acq, "edge_type": "dtc_had_input"}],
        author=ORCID))
    return acq


def _vivi(writer):
    from s3dgraphy.crdt import is_removed

    from app.foto import edge_gone
    sezione = writer.section()
    return ({n["id"]: n for n in sezione["nodes"] if not is_removed(n)},
            [e for e in sezione["edges"] if not edge_gone(e)])


def _ritira(registry, model_id, chi=ORCID):
    return invoke(registry.get("retract_model"), {"node_id": model_id}, chi,
                  registry=registry)


# ── 1 · che cosa esce, che cosa resta ───────────────────────────────────────

def test_IL_MODELLO_E_LA_SUA_REGISTRAZIONE_ESCONO_il_D7_e_la_serie_restano(node):
    from app.writer import choices_of
    writer, registry, store = node
    acq, fatto = _modello(writer, registry)
    vivi, _ = _vivi(writer)
    scatti = [n for n in vivi.values() if n.get("node_type") == "resource"
              and n["id"] != fatto.model_id]
    esito = _ritira(registry, fatto.model_id)
    assert esito.ok, esito.message
    vivi, archi = _vivi(writer)
    assert fatto.model_id not in vivi
    assert fatto.transform_id not in vivi
    #: il D7 di ricostruzione resta, la serie e i suoi scatti restano
    assert fatto.process_id in vivi and acq in vivi
    assert all(s["id"] in vivi for s in scatti)
    #: nessun arco vivo nomina ciò che è uscito
    usciti = {fatto.model_id, fatto.transform_id}
    assert not [e for e in archi if {e.get("source"), e.get("target")} & usciti]
    #: il PRIMO atto: il contenuto non resta sotto il tombstone
    morto = next(n for n in writer.section()["nodes"] if n["id"] == fatto.model_id)
    assert not morto.get("name") and not (morto.get("data") or {}).get("checksum")
    #: la stanza non lo elenca più, e la serie torna «da ricostruire»
    scelte = choices_of(writer._read())
    assert scelte["models"] == []
    [riga] = [s for s in scelte["series"] if s["id"] == acq]
    assert riga["model"] is None


def test_UN_D7_DI_RITIRO_CITA_IL_D7_DI_RICOSTRUZIONE(node):
    writer, registry, _ = node
    _, fatto = _modello(writer, registry)
    esito = _ritira(registry, fatto.model_id)
    vivi, archi = _vivi(writer)
    d7 = vivi[esito.data["record"]]
    assert d7["node_type"] == "dtc_process" and act_of(d7["data"]) == "retract_model"
    assert d7["data"]["created_by"] == ORCID
    fatto_detto = d7["data"]["retracted"]
    assert fatto_detto["model"] == fatto.model_id and fatto_detto["sha256"] == GLB
    assert fatto_detto["process"] == fatto.process_id
    assert set(fatto_detto["products"]) == {MESH, CAMERE}
    #: lo cita con un arco: un evento DTC prende in ingresso un evento DTC
    assert {"source": d7["id"], "target": fatto.process_id, "edge_type": "dtc_had_input"} \
        in [{k: e[k] for k in ("source", "target", "edge_type")} for e in archi]


def test_LA_REGISTRAZIONE_ASSOLUTA_ESCE_COL_SUO_GCPSET(node):
    writer, registry, _ = node
    _, fatto = _modello(writer, registry, gcp=True)
    assert fatto.gcp_set_id
    assert _ritira(registry, fatto.model_id).ok
    vivi, _ = _vivi(writer)
    assert fatto.gcp_set_id not in vivi and fatto.transform_id not in vivi


def test_LA_FORMA_DOCUMENTO_ESCE_COL_SUO_DOCUMENTO(node):
    from app.writer import choices_of
    writer, registry, _ = node
    acq = _documento(writer, registry)
    assert _ritira(registry, "model.doc").ok
    vivi, archi = _vivi(writer)
    assert "model.doc" not in vivi and "doc.model" not in vivi
    assert "d7.doc" in vivi and acq in vivi and "US10" in vivi
    assert not [e for e in archi if "doc.model" in (e["source"], e["target"])]
    assert choices_of(writer._read())["models"] == []


# ── 2 · chi può ─────────────────────────────────────────────────────────────

def test_RITIRA_CHI_HA_CHIESTO_LA_RICOSTRUZIONE_o_chi_ha_il_ruolo(node):
    writer, registry, _ = node
    _, fatto = _modello(writer, registry)
    altro = _ritira(registry, fatto.model_id, chi=ALTRO)
    assert not altro.ok and altro.data["reason"] == "not-yours"
    assert fatto.model_id in _vivi(writer)[0]
    token = MAY_ANY.set(True)
    try:
        assert _ritira(registry, fatto.model_id, chi=ALTRO).ok
    finally:
        MAY_ANY.reset(token)


def test_UN_MODELLO_CHE_NON_C_E_SI_DICE(node):
    writer, registry, _ = node
    esito = _ritira(registry, "model.nessuno")
    assert not esito.ok and esito.data["reason"] == "not-found"
    _, fatto = _modello(writer, registry)
    assert _ritira(registry, fatto.model_id).ok
    di_nuovo = _ritira(registry, fatto.model_id)
    assert not di_nuovo.ok and di_nuovo.data["reason"] == "not-found"


def test_UNA_FOTO_NON_SI_RITIRA_COME_MODELLO(node):
    writer, registry, _ = node
    _, raw = _serie(writer, registry)
    vivi, _ = _vivi(writer)
    [scatto] = [n["id"] for n in vivi.values() if n.get("node_type") == "resource"]
    esito = _ritira(registry, scatto)
    assert not esito.ok and esito.data["reason"] == "not-found"


# ── 3 · i byte ──────────────────────────────────────────────────────────────

def test_NEL_CONTENITORE_LOCALE_ESCONO_ANCHE_I_PRODOTTI_SECONDARI(node):
    writer, registry, store = node
    _, fatto = _modello(writer, registry)
    tolti = []
    store.delete = lambda ref: tolti.append(ref) or {"removed": True}
    esito = _ritira(registry, fatto.model_id)
    assert esito.ok, esito.message
    assert sorted(tolti) == sorted([GLB, MESH, CAMERE])
    assert esito.data["bytes"] == "removed"


class _StanzaCheConta:
    """Una stanza (LocalWriter) con la porta dei byte del server, finta: dice
    che cosa le si è chiesto e risponde come il server vero."""

    def __init__(self, writer, risposte):
        self.writer, self.risposte, self.chieste = writer, risposte, []

    def __call__(self, ref):
        from app.foto import references
        #: quando si chiede, la stanza deve aver già staccato il modello
        assert references(self.writer.section(), ref) == []
        self.chieste.append(ref)
        return self.risposte.get(ref, {"status": 200, "withdrawn": True})


def test_IN_UNA_STANZA_I_BYTE_LI_TOGLIE_IL_SERVER_modello_e_prodotti(node):
    writer, registry, store = node
    _, fatto = _modello(writer, registry)
    porta = _StanzaCheConta(writer, {MESH: {"status": 409, "detail": (
        "these bytes are still named and stay where they are. Rooms: saggio-b. "
        "A photograph is named by its content")}})
    writer.withdraw_asset = porta
    esito = _ritira(registry, fatto.model_id)
    assert esito.ok, esito.message
    assert porta.chieste == [GLB, MESH, CAMERE]
    from s3dgraphy.crdt import is_removed
    d7 = next(n for n in writer.section()["nodes"]
              if n["id"] == esito.data["record"] and not is_removed(n))
    detto = d7["data"]["retracted"]["bytes_of"]
    assert detto[GLB]["bytes"] == "removed"
    assert detto[MESH]["bytes"] == "kept" and detto[MESH]["rooms"] == ["saggio-b"]
    assert "Modello ritirato" in esito.message


def test_SE_UN_ALTRO_NOMINA_GLI_STESSI_BYTE_NEL_CONTENITORE_RESTANO(node):
    writer, registry, store = node
    _, fatto = _modello(writer, registry, products=False)
    writer.apply(GraphDelta(nodes=[{"id": "doc-glb", "node_type": "document",
                                    "name": "copia", "data": {"url": GLB}}], author=ORCID))
    tolti = []
    store.delete = lambda ref: tolti.append(ref) or {"removed": True}
    esito = _ritira(registry, fatto.model_id)
    assert esito.ok and tolti == []
    assert esito.data["bytes"] == "kept"


def test_DOPO_IL_RITIRO_LA_SERIE_NON_DICE_PIU_IL_LAVORO_FINITO(node):
    from app import serie
    writer, registry, _ = node
    acq, fatto = _modello(writer, registry)
    serie.JOBS[acq] = {"job_id": "j1", "status": "done"}
    try:
        assert _ritira(registry, fatto.model_id).ok
        assert acq not in serie.JOBS
    finally:
        serie.JOBS.pop(acq, None)


# ── 4 · collocato o da collocare ────────────────────────────────────────────

def test_COLLOCATO_O_DA_COLLOCARE_nelle_due_forme(node):
    from app.writer import choices_of
    writer, registry, _ = node
    _modello(writer, registry, scale_origin="arbitrary", glb="sha256:" + "a1" * 32)
    _modello(writer, registry, products=False, glb="sha256:" + "a2" * 32)
    _modello(writer, registry, scale_origin="prior", glb="sha256:" + "a3" * 32)
    _modello(writer, registry, gcp=True, glb="sha256:" + "a4" * 32)
    _documento(writer, registry)
    modelli = {m["sha256"][7:9]: m for m in choices_of(writer._read())["models"]}
    assert modelli["a1"]["placement"] == "to_place"     # RM senza scala (vecchia)
    assert modelli["a2"]["placement"] == "to_place"     # scala non dichiarata
    #: scala nota (prior) ma nient'altro: da collocare. Dal 26 dicembre 2026
    #: «collocato» vuol dire quattro componenti misurate (s3Dgraphy dev235,
    #: `api.is_placed`; `test_gcp_sul_campo_e_scansioni_lidar.py`)
    assert modelli["a3"]["placement"] == "to_place"
    assert modelli["a4"]["placement"] == "placed"       # GCP (control)
    doc = modelli["cd"]
    assert doc["placement"] == "to_place" and doc["document"] == "doc.model"
    assert doc["series"] and doc["engine"] == "NodeODM"
    #: il documento che porta il modello non è una foto della stanza
    assert choices_of(writer._read())["photos"] == []


# ── 5 · la rotta e la pagina ────────────────────────────────────────────────

def test_LA_ROTTA_E_FIRMATA():
    from app import main
    src = Path(main.__file__).read_text()
    assert '@v1.post("/model/retract"' in src
    assert '@public.post("/model/retract"' not in src


def test_LA_STANZA_DICE_A_CHI_OFFRIRE_RITIRA(tmp_path, monkeypatch):
    from app import main
    from app.writer import LocalWriter
    from app.tools import build_registry
    from app.assets import InMemoryAssetStore
    from tests.test_la_serie_per_la_fotogrammetria import STANZA
    writer = LocalWriter(str(tmp_path / "s.em.json"), study="S")
    writer.apply(GraphDelta(nodes=[dict(n) for n in STANZA], author=ORCID))
    registry = build_registry(writer, InMemoryAssetStore())
    acq, fatto = _modello(writer, registry)
    scelte = main.mark_retractable(writer.choices(), who=ORCID, anyone=False)
    [m] = scelte["models"]
    assert m["can_retract"] is True
    [riga] = [s for s in scelte["series"] if s["id"] == acq]
    assert riga["model"]["can_retract"] is True
    altro = main.mark_retractable(writer.choices(), who=ALTRO, anyone=False)
    assert altro["models"][0]["can_retract"] is False


def test_LA_PAGINA_OFFRE_RITIRA_NELLA_SCHEDA_E_NELLA_RIGA():
    scrivania = (WEB / "scrivania.js").read_text(encoding="utf-8")
    body = scrivania[scrivania.index("function paintModels("):]
    body = body[:body.index("\n  }\n") + 4]
    assert "askRetractModel" in body and "m.can_retract" in body
    #: da collocare: la riga che dice come, e «Apri in EMStudio»
    assert 'models.to_place' in body and "emStudioWays" in body
    serie = (WEB / "serie.js").read_text(encoding="utf-8")
    assert "askRetractModel" in serie and "r.model.can_retract" in serie
    modelli = (WEB / "modelli.js").read_text(encoding="utf-8")
    assert '"/v1/model/retract"' in modelli


def test_LE_PAROLE():
    it, en = LOCALES["it"], LOCALES["en"]
    assert it["models.retract.ask"] == "Ritira il modello? La serie resta, e puoi ricostruirlo."
    assert it["models.to_place.how"] == "Trascinalo nello spazio 3D in EMStudio."
    for key in ("models.retract", "models.retract.yes", "models.placed",
                "models.to_place", "models.to_place.how", "models.retract.ask"):
        assert it.get(key) and en.get(key), key


# ── 6 · lo snapshot del server che non si è ancora salvato (banco, 23 dic) ──
#
# Il banco in Chrome: il glb è rimasto con «lo usa anche «scavo-b»», cioè la
# stanza stessa, che lo aveva già staccato. Il server conta sullo snapshot
# SALVATO, e la stanza si salva dopo due secondi di quiete: lo stesso DELETE,
# pochi secondi dopo, è passato. Il ritiro riprova, e solo in quel caso.

def _409(stanze):
    return {"status": 409, "detail": (
        f"these bytes are still named and stay where they are. Rooms: {stanze}. "
        "A photograph is named by its content")}


def test_UN_409_CHE_NOMINA_SOLO_QUESTA_STANZA_SI_RIPROVA(node, monkeypatch):
    from app import foto
    writer, registry, _ = node
    _, fatto = _modello(writer, registry, products=False)
    attese = []
    monkeypatch.setattr(foto, "_sleep", attese.append)
    writer.room_id = "scavo-b"
    risposte = [_409("scavo-b"), {"status": 200, "withdrawn": True}]
    writer.withdraw_asset = lambda ref: risposte.pop(0)
    esito = _ritira(registry, fatto.model_id)
    assert esito.ok and esito.data["bytes"] == "removed", esito.data
    assert attese == [foto.SETTLE_WAITS[0]]


def test_UN_409_CHE_NOMINA_UN_ALTRA_STANZA_NON_SI_RIPROVA(node, monkeypatch):
    from app import foto
    writer, registry, _ = node
    _, fatto = _modello(writer, registry, products=False)
    attese = []
    monkeypatch.setattr(foto, "_sleep", attese.append)
    writer.room_id = "scavo-b"
    chieste = []
    writer.withdraw_asset = lambda ref: chieste.append(ref) or _409("scavo-b, saggio-c")
    esito = _ritira(registry, fatto.model_id)
    assert esito.ok and esito.data["bytes"] == "kept"
    assert attese == [] and chieste == [GLB]


def test_ANCHE_LA_FOTO_RIPROVA(node, monkeypatch):
    from app import foto
    writer, registry, _ = node
    raw = b"\xff\xd8una foto\xff\xd9"
    mandata = invoke(registry.route("attach_photo_to_su"),
                     {"photo": raw, "us": "US10", "node": "US10"}, ORCID, registry=registry)
    assert mandata.ok, mandata.message
    attese = []
    monkeypatch.setattr(foto, "_sleep", attese.append)
    writer.room_id = "scavo-b"
    risposte = [_409("scavo-b"), _409("scavo-b"), {"status": 200, "withdrawn": True}]
    writer.withdraw_asset = lambda ref: risposte.pop(0)
    esito = invoke(registry.get("retract_photo"), {"sha256": mandata.data["sha256"]}, ORCID,
                   registry=registry)
    assert esito.ok and esito.data["bytes"] == "removed", esito.message
    assert attese == list(foto.SETTLE_WAITS[:2])
