"""L'IMPORT DI UN MODELLO CHIEDE LA SUA CARTA D'IDENTITÀ (MICRO 27 dicembre
2026, lanciato da E.D. il 25; s3Dgraphy 1.6.0.dev241, poi dev242).

1. l'import legge dal file ciò che s3Dgraphy deduce (`api.read_model_card`) e
   chiede il resto in una scheda breve: chi (proposto chi firma), quando
   (proposto dai metadati), con che strumento, che cosa rappresenta, e per
   ogni componente della collocazione misurata (da che cosa), arbitraria o
   «non so»; i campi letti dal file arrivano compilati e lo dicono;
2. la scrittura passa da `api.build_model_card_delta`, e i lettori locali di
   `app/scansione.py` si sono ritirati;
3. in «Modelli 3D» la carta si vede per ogni modello (`api.model_card_of`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sorgenti                                                  # noqa: E402
from app.contract import GraphDelta, invoke                      # noqa: E402
from tests.test_gcp_sul_campo_e_scansioni_lidar import _glb_con  # noqa: E402
from tests.test_la_serie_per_la_fotogrammetria import (          # noqa: E402,F401
    ORCID, STANZA, _vivi, node)

REPO = Path(__file__).resolve().parent.parent
WEB = REPO / "web"
needs_node = pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")

FATTO_DA = {"name": "Giulia Rossi", "orcid": "0000-0002-1825-0097"}


def _scaniverse(**extras) -> bytes:
    return _glb_con({"generator": "Scaniverse 4.1.2"},
                    {"date": "2026-12-20T09:41:00Z", "deviceModel": "iPhone 15 Pro", **extras})


def _importa(registry, raw, card=None, units=("US10",), filename="scan.glb", sha256=""):
    return invoke(registry.get("import_scan"),
                  {"scan": raw, "sha256": sha256, "filename": filename, "media_type": "",
                   "subjects": list(units), "name": "", "card": card or {}}, ORCID)


def _carta(writer, model_id):
    from app.modello import card_of
    nodi, archi = _vivi(writer)
    return card_of(model_id, nodi, archi)


# ── 1 · che cosa il file sa, e che cosa si chiede ───────────────────────────

def test_LA_LETTURA_E_QUELLA_DI_S3DGRAPHY_E_CHI_FIRMA_E_PROPOSTO():
    from app.scansione import read_card
    letto = read_card(_scaniverse(), "scan.glb",
                      signer={"name": "Emanuel Demetrescu", "orcid": ORCID})
    carta = letto["card"]
    assert carta["app"] == {"name": "Scaniverse", "version": "4.1.2"}
    assert carta["date"].startswith("2026-12-20")
    assert carta["method"] == "lidar"
    assert carta["sources"]["app"] == "file" and carta["sources"]["date"] == "file"
    assert carta["sources"]["made_by"] == "ask" and "represents" in letto["to_ask"]
    #: il file non dice chi: si propone chi firma, e lo strumento dal file
    assert letto["proposed"]["made_by"] == {"name": "Emanuel Demetrescu", "orcid": ORCID}
    assert letto["proposed"]["tool"] == "phone_lidar"
    assert letto["proposed"]["tool_source"] == "file"
    #: per ogni metodo, la collocazione che s3Dgraphy ne dedurrebbe
    assert letto["placement_by_method"]["lidar"]["scale"] == {"origin": "prior", "sensor": "lidar"}
    assert letto["placement_by_method"]["photogrammetry"] == {}
    #: un file che dice l'autore: l'autore è il suo, non chi firma
    col_nome = read_card(_scaniverse(author="Giulia Rossi"), "scan.glb",
                         signer={"name": "E.D.", "orcid": ORCID})
    assert col_nome["card"]["made_by"] == {"name": "Giulia Rossi"}
    assert "made_by" not in col_nome["proposed"]


def test_LO_STRUMENTO_PROPOSTO_DAL_PROGRAMMA_DEL_FILE():
    from app.scansione import tool_of
    assert tool_of({"app": {"name": "Agisoft Metashape"}}) == "metashape"
    assert tool_of({"software": {"name": "RealityCapture"}}) == "realityscan"
    assert tool_of({"method": "lidar"}) == "phone_lidar"
    assert tool_of({}) == ""


def test_I_LETTORI_LOCALI_SI_SONO_RITIRATI():
    src = (REPO / "app" / "scansione.py").read_text()
    for via in ("def read_glb", "def read_ply", "def read_usdz", "def placement_from",
                "import struct", "import zipfile", "bucket_acquisition"):
        assert via not in src, via
    assert "api.read_model_card" in src and "api.build_model_card_delta" in src
    pin = (REPO / "pyproject.toml").read_text()
    # la soglia porta ALMENO la dev247 (le funzioni chiamate qui); dal 29 dic
    # 2026 è la dev253, e una stringa esatta qui sarebbe rossa a ogni rialzo
    import re
    floor = re.search(r'"s3dgraphy>=1\.6\.0\.dev(\d+)"', pin)
    assert floor and int(floor.group(1)) >= 247, floor


# ── 2 · la scrittura è di s3Dgraphy ─────────────────────────────────────────

def test_LA_CARTA_DETTA_VA_NEL_GRAFO_COME_LA_SCRIVE_S3DGRAPHY(node):
    from s3dgraphy import api
    writer, registry, store = node
    carta = {"made_by": FATTO_DA, "date": "2026-12-18", "tool": "metashape",
             "placement": {"scale": "prior:measured_distance", "levelling": "arbitrary",
                           "orientation": "arbitrary", "position": "arbitrary"}}
    esito = _importa(registry, _glb_con(), carta, units=("US10", "US11"), filename="US10.glb")
    assert esito.ok, esito.message
    mid = esito.data["model_id"]
    assert mid.startswith("model.")
    nodi, archi = _vivi(writer)
    assert nodi[mid]["data"]["resource_type"] == "3d_model"
    assert store.get(nodi[mid]["data"]["checksum"])
    #: la cattura fotografica, il processo col programma, l'autore
    proc = nodi[esito.data["process_id"]]
    assert proc["data"]["software"] == [{"name": "Agisoft Metashape"}]
    assert nodi[esito.data["acquisition_id"]]["data"]["dtc_kind"] == "photo"
    autori = [nodi[e["target"]] for e in archi if e["edge_type"] == "has_author"]
    assert autori and all(a["data"].get("orcid") == FATTO_DA["orcid"] for a in autori)
    #: la collocazione: solo scala misurata, il resto arbitrario (le quattro
    #: origini dette: E.D., 27 dic 2026)
    [tid] = [e["target"] for e in archi if e["source"] == mid
             and e["edge_type"] == "has_registration_transform"]
    graph, _ = api.load_emjson({"header": {"format": "em.json", "version": "1.0"},
                                "graph": writer.section()})
    origini = api.placement_origins_of(graph, tid)
    assert origini["scale"] == "prior" and origini["orientation"] == "arbitrary"
    assert origini["levelling"] == "arbitrary" and origini["position"] == "arbitrary"
    assert nodi[tid]["data"]["scale_sensor"] == "measured_distance"
    #: le US, e l'atto di chi importa
    assert {e["source"] for e in archi if e["target"] == mid
            and e["edge_type"] == "has_linked_resource"} == {"US10", "US11"}
    assert any(n["node_type"] == "dtc_process" and n.get("name") == "import_scan"
               for n in nodi.values())
    #: la carta, riletta da s3Dgraphy, è quella detta
    letta = _carta(writer, mid)
    assert letta["made_by"] == FATTO_DA
    assert letta["date"] == "2026-12-18"
    assert letta["method"] == "photogrammetry"
    assert letta["software"] == {"name": "Agisoft Metashape"}
    assert sorted(letta["represents"]) == ["US10", "US11"]
    #: e le fonti: ciò che la persona ha detto è `declared`
    assert esito.data["card"]["sources"]["made_by"] == "declared"
    assert esito.data["card"]["sources"]["represents"] == "declared"


def test_IL_SECONDO_PASSO_NON_RIMANDA_I_BYTE(node):
    """`POST /v1/model/carta` mette i byte nello store; l'import li prende col
    digest, senza il file."""
    writer, registry, store = node
    raw = _scaniverse()
    ref = store.put(raw, "model/gltf-binary")["ref"]
    esito = _importa(registry, b"", {"tool": "phone_lidar"}, sha256=ref)
    assert esito.ok, esito.message
    nodi, _ = _vivi(writer)
    assert nodi[esito.data["model_id"]]["data"]["checksum"] == ref
    #: la data del file resta intera se la pagina rimanda lo stesso giorno
    esito = _importa(registry, b"", {"tool": "phone_lidar", "date": "2026-12-20"}, sha256=ref)
    assert esito.data["card"]["date"] == "2026-12-20T09:41:00Z"
    assert esito.data["card"]["sources"]["date"] == "file"
    #: un digest che il nodo non ha non è un file
    no = _importa(registry, b"", {}, sha256="sha256:" + "0" * 64)
    assert not no.ok and no.data["reason"] == "no-file"


def test_NON_SO_DAPPERTUTTO_NESSUNA_COLLOCAZIONE(node):
    writer, registry, _ = node
    carta = {"tool": "phone_lidar", "placement": {c: "unknown" for c in
                                                  ("scale", "levelling", "orientation", "position")}}
    esito = _importa(registry, _scaniverse(), carta)
    assert esito.ok, esito.message
    _, archi = _vivi(writer)
    assert not [e for e in archi if e["source"] == esito.data["model_id"]
                and e["edge_type"] == "has_registration_transform"]
    assert "collocazione da dire" in esito.message


def test_UNA_CARTA_NON_HA_PUNTI_DI_CONTROLLO(node):
    _, registry, _ = node
    esito = _importa(registry, _scaniverse(), {"placement": {"scale": "control"}})
    assert not esito.ok and esito.data["reason"] == "card"
    assert "control" in esito.message


def test_L_AUTORE_GIA_NELLA_STANZA_E_LO_STESSO_NODO(node):
    writer, registry, _ = node
    writer.apply(GraphDelta(nodes=[{"id": "autore.giulia", "node_type": "author",
                                    "name": "Giulia Rossi",
                                    "data": {"orcid": FATTO_DA["orcid"]}}], author=ORCID))
    esito = _importa(registry, _scaniverse(), {"made_by": FATTO_DA, "tool": "phone_lidar"})
    assert esito.ok, esito.message
    nodi, archi = _vivi(writer)
    assert {e["target"] for e in archi if e["edge_type"] == "has_author"} == {"autore.giulia"}
    assert len([n for n in nodi.values() if n["node_type"] == "author"]) == 1


def test_LE_ROTTE_DELLA_CARTA(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main
    from app.assets import InMemoryAssetStore
    from app.tools import build_registry
    from app.writer import LocalWriter

    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    writer.apply(GraphDelta(nodes=[dict(n) for n in STANZA], author=ORCID))
    store = InMemoryAssetStore()
    registry = build_registry(writer, store)
    monkeypatch.setattr(main, "STORE", store)
    monkeypatch.setattr(main, "_scope", lambda request: main.Scope(
        who=ORCID, writer=writer, registry=registry))
    client = TestClient(main.app)
    r = client.post("/v1/model/carta",
                    files={"scan": ("scan.glb", _scaniverse(), "model/gltf-binary")})
    assert r.status_code == 200, r.text
    letto = r.json()
    assert letto["ok"] and letto["sha256"].startswith("sha256:")
    assert letto["proposed"]["made_by"]["orcid"] == ORCID
    assert store.get(letto["sha256"]) == _scaniverse()
    assert not _vivi(writer)[0].get("model." + letto["sha256"][7:19])  # nel grafo niente
    no = client.post("/v1/model/carta", files={"scan": ("note.txt", b"ciao", "text/plain")})
    assert no.json()["ok"] is False and no.json()["reason"] == "not-a-scan"
    r = client.post("/v1/model/scansione", data={
        "sha256": letto["sha256"], "filename": "scan.glb", "subjects": "US10",
        "card": json.dumps({"made_by": FATTO_DA, "tool": "phone_lidar"})})
    assert r.status_code == 200 and r.json()["ok"], r.text
    src = (REPO / "app" / "main.py").read_text()
    assert '@v1.post("/model/carta"' in src and '@public.post("/model/carta"' not in src
    #: senza firma, niente lettura
    monkeypatch.setattr(main, "_scope", lambda request: main.Scope(
        who=None, writer=writer, registry=registry))
    r = client.post("/v1/model/carta",
                    files={"scan": ("scan.glb", _scaniverse(), "model/gltf-binary")})
    assert r.status_code == 401


# ── 3 · «Modelli 3D» mostra la carta ────────────────────────────────────────

def test_LA_STANZA_DA_LA_CARTA_DI_OGNI_MODELLO(node):
    from app.writer import choices_of
    writer, registry, _ = node
    esito = _importa(registry, _scaniverse(), {"made_by": FATTO_DA, "tool": "phone_lidar"})
    m = {x["id"]: x for x in choices_of(writer._read())["models"]}[esito.data["model_id"]]
    assert m["source"] == "lidar" and m["engine"] == "Scaniverse 4.1.2"
    assert m["card"]["made_by"] == FATTO_DA
    assert m["card"]["app"] == {"name": "Scaniverse", "version": "4.1.2"}
    assert m["card"]["device"]["model"] == "iPhone 15 Pro"
    assert m["card"]["represents"] == ["US10"]
    assert m["components"]["scale"] == {"origin": "prior", "sensor": "lidar"}


def test_UN_MODELLO_DEL_MOTORE_HA_LA_SUA_CARTA(node):
    """Anche un modello della fotogrammetria del nodo (`build_photogrammetry_delta`)."""
    from app.writer import choices_of
    from tests.test_ritirare_un_modello import _modello
    writer, registry, _ = node
    _modello(writer, registry, scale_origin="prior", glb="sha256:" + "b5" * 32)
    [m] = [x for x in choices_of(writer._read())["models"] if x["sha256"].startswith("sha256:b5")]
    assert m["card"]["method"] == "photogrammetry"
    assert m["card"]["software"]


def test_LA_SEZIONE_MODELLI_DISEGNA_LA_CARTA():
    js = (WEB / "scrivania.js").read_text()
    sezione = js.split("function paintModels")[1].split("\n  function ")[0]
    assert "cardRows(m.card" in sezione and "model-card" in sezione
    modelli = (WEB / "modelli.js").read_text()
    for via in ("export function cardRows", "export function cardForm",
                "export async function readCard", "/v1/model/carta"):
        assert via in modelli, via


def test_LE_PAROLE_DELLA_CARTA_NELLE_DUE_LINGUE():
    html = (WEB / "index.html").read_text()
    chiavi = ["models.card.title", "models.card.reading", "models.card.src.file",
              "models.card.src.proposed", "models.card.measured", "models.card.arbitrary",
              "models.card.unknown", "models.card.import", "models.card.heading",
              "models.card.filesaid", "models.card.nounits", "models.card.choose",
              "models.card.software.name", "models.card.src.declared",
              "models.card.raw.unit", "models.card.raw.heading"]
    chiavi += [f"models.card.ask.{k}" for k in ("made_by", "date", "tool", "represents", "placement")]
    chiavi += [f"models.card.{k}" for k in ("made_by", "date", "method", "device", "app",
                                            "software", "represents", "raw")]
    chiavi += [f"models.tool.{k}" for k in ("phone_lidar", "laser_scanner", "metashape",
                                            "realityscan", "other")]
    chiavi += [f"models.method.{k}" for k in ("lidar", "photogrammetry", "existing", "other")]
    for chiave in chiavi:
        assert html.count(f'"{chiave}"') == 2, chiave


@needs_node
def test_LA_SCHEDA_PARTE_DA_CIO_CHE_IL_FILE_DICE():
    detto = sorgenti.esegui("""
const m = await import("./web/modelli.js");
const t = (k, p) => p ? k + JSON.stringify(p) : k;
const letto = {
  card: { made_by: null, date: "2026-12-20T09:41:00Z", method: "lidar",
          app: { name: "Scaniverse", version: "4.1.2" }, device: { model: "iPhone 15 Pro" },
          placement: { scale: { origin: "prior", sensor: "lidar" }, levelling: { origin: "prior", sensor: "imu_gravity" },
                       orientation: { origin: "arbitrary" }, position: { origin: "arbitrary" } },
          sources: { "placement.scale": "file", "placement.levelling": "file",
                     "placement.orientation": "file", "placement.position": "file" } },
  proposed: { tool: "phone_lidar", tool_source: "file", made_by: { name: "E.D.", orcid: "0000-0002-1825-0097" } },
  placement_by_method: {} };
const s = m.cardStart(letto);
console.log(JSON.stringify({
  start: s,
  sent: m.collectCard({ ...s, tool: "other", software: " CloudCompare " }),
  said: m.fileSaid(letto.card),
  opts: m.placementOptions("position", t).map((o) => o.value),
  value: [m.placementValue({ origin: "prior", sensor: "gnss" }), m.placementValue({ origin: "arbitrary" }),
          m.placementValue(null), m.placementValue({ origin: "control" })],
  rows: m.cardRows({ made_by: { name: "Giulia Rossi", orcid: "0000-0002-1825-0097" }, date: "2026-12-18",
                     method: "photogrammetry", software: { name: "Agisoft Metashape" }, represents: ["US10"] },
                   t, (id) => id === "US10" ? "US 10" : id),
}));
""")
    assert detto["start"] == {
        "name": "E.D.", "orcid": "0000-0002-1825-0097", "whoSrc": "proposed",
        "date": "2026-12-20", "dateSrc": "file", "tool": "phone_lidar", "toolSrc": "file",
        "software": "",
        "placement": {"scale": "prior:lidar", "levelling": "prior:imu_gravity",
                      "orientation": "arbitrary", "position": "arbitrary"},
        "placementSrc": {"scale": "file", "levelling": "file", "orientation": "file",
                         "position": "file"}}
    assert detto["sent"]["tool"] == "other" and detto["sent"]["software_name"] == "CloudCompare"
    assert detto["sent"]["made_by"] == {"name": "E.D.", "orcid": "0000-0002-1825-0097"}
    assert detto["said"] == "Scaniverse 4.1.2 · iPhone 15 Pro"
    assert detto["opts"] == ["prior:gnss", "arbitrary", "unknown"]
    assert detto["value"] == ["prior:gnss", "arbitrary", "unknown", "unknown"]
    assert [r["key"] for r in detto["rows"]] == ["made_by", "date", "method", "software", "represents"]
    assert detto["rows"][0]["text"] == "Giulia Rossi (0000-0002-1825-0097)"
    assert detto["rows"][-1]["text"] == "US 10"


def test_IL_GENERATORE_DI_UN_PROGRAMMA_FOTOGRAMMETRICO_E_IL_PROGRAMMA(node):
    """Un glb esportato da Metashape: s3Dgraphy legge il generatore come app;
    detto «Metashape», è il programma di elaborazione, con la sua versione. E
    la cattura scritta dalla carta non è una serie della stanza."""
    from app.writer import choices_of
    writer, registry, _ = node
    raw = _glb_con({"generator": "Agisoft Metashape 2.1.3"}, {"author": "Giulia Rossi"})
    esito = _importa(registry, raw, {"tool": "metashape"}, units=("US10",))
    assert esito.ok, esito.message
    assert esito.data["card"]["software"] == {"name": "Agisoft Metashape", "version": "2.1.3"}
    assert esito.data["card"]["app"] is None
    scelte = choices_of(writer._read())
    m = {x["id"]: x for x in scelte["models"]}[esito.data["model_id"]]
    assert m["series"] is None and m["engine"] == "Agisoft Metashape 2.1.3"
    assert not [s for s in scelte["series"] if s["id"] == esito.data["acquisition_id"]]


# ── s3Dgraphy dev242: cinque ritocchi (25 dic 2026) ─────────────────────────

def test_DEV242_LA_PROVENIENZA_E_I_VALORI_GREZZI_STANNO_NEL_GRAFO(node):
    """`field_sources` sulla risorsa e sulla registrazione, `raw_values` sulla
    registrazione, la data sul passo DTC: «Modelli 3D» li rilegge dal grafo."""
    from app.writer import choices_of
    writer, registry, _ = node
    raw = _scaniverse(heading=12.5)
    esito = _importa(registry, raw, {"made_by": FATTO_DA, "tool": "phone_lidar",
                                     "date": "2026-12-20",
                                     "placement": {"scale": "prior:lidar",
                                                   "levelling": "prior:imu_gravity",
                                                   "orientation": "prior:compass",
                                                   "position": "arbitrary"}})
    assert esito.ok, esito.message
    nodi, _ = _vivi(writer)
    mid, tid = esito.data["model_id"], esito.data["transform_id"]
    assert tid
    risorsa = nodi[mid]["data"]["field_sources"]
    assert risorsa["made_by"] == "declared" and risorsa["date"] == "file"
    assert risorsa["app"] == "file" and risorsa["represents"] == "declared"
    reg = nodi[tid]["data"]
    assert reg["field_sources"]["placement.scale"] == "file"
    assert reg["raw_values"]["heading"] == 12.5
    assert nodi[esito.data["acquisition_id"]]["data"]["date"] == "2026-12-20T09:41:00Z"
    m = {x["id"]: x for x in choices_of(writer._read())["models"]}[mid]
    assert m["card"]["sources"]["made_by"] == "declared"
    assert m["card"]["sources"]["date"] == "file"
    assert m["card"]["file_hints"]["heading"] == 12.5


def test_DEV242_NIENTE_DI_MISURATO_NESSUNA_REGISTRAZIONE(node):
    writer, registry, _ = node
    carta = {"tool": "metashape", "placement": {c: "arbitrary" for c in
                                                ("scale", "levelling", "orientation", "position")}}
    esito = _importa(registry, _glb_con(), carta)
    assert esito.ok, esito.message
    assert esito.data["transform_id"] is None
    assert set(esito.data["origins"].values()) == {None}
    assert any("measured" in w for w in esito.data["warnings"])
    assert "niente di misurato" in esito.message
    _, archi = _vivi(writer)
    assert not [e for e in archi if e["source"] == esito.data["model_id"]
                and e["edge_type"] == "has_registration_transform"]


@needs_node
def test_DEV242_LE_RIGHE_DELLA_CARTA_DICONO_DA_DOVE_VENGONO():
    detto = sorgenti.esegui("""
const m = await import("./web/modelli.js");
const t = (k, p) => p ? k + JSON.stringify(p) : k;
console.log(JSON.stringify(m.cardRows({
  made_by: { name: "Giulia Rossi" }, date: "2026-12-20T09:41:00Z", app: { name: "Scaniverse" },
  unit: "m", file_hints: { heading: 12.5, latitude: 45.5, longitude: 22.7 },
  sources: { made_by: "declared", date: "file", app: "graph" } }, t)));
""")
    righe = {r["key"]: r for r in detto}
    assert righe["made_by"]["src"] == "declared" and righe["date"]["src"] == "file"
    assert righe["app"]["src"] == ""
    assert righe["raw"]["src"] == "file"
    assert righe["raw"]["text"] == ('models.card.raw.unit{"unit":"m"} · models.card.raw.heading{"deg":12.5}'
                                    ' · 45.500000, 22.700000')
