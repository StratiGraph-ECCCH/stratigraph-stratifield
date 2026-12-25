"""I GCP sul campo e le scansioni LiDAR (MICRO 26 dic 2026, lanciato il 24).

Prerequisito: s3Dgraphy 1.6.0.dev235, con le quattro componenti della
collocazione (scala, orizzontamento, orientamento, posizione), ognuna con la sua
origine (`control`, `prior`, `arbitrary`, o non detta) e, per un `prior`, il
sensore; e il legame GCP ↔ rilievo (`api.gcp_set_from_survey`,
`has_linked_resource` dal set al file).

1. il bozzetto dei marker nella serie: dove metterli, in prosa e in uno schema;
2. i capisaldi esistenti: un rilievo (CSV) caricato, i punti cercati per nome,
   quelli trovati sullo scavo segnati con nome e foto del marker, che entrano
   nel set di GCP della serie;
3. una scansione LiDAR (glb, usdz, ply) importata come modello della stanza:
   scala e orizzontamento `prior`, orientamento e posizione `arbitrary`, salvo
   dati migliori nel file;
4. «Modelli 3D» dice lo stato delle quattro componenti.
"""

from __future__ import annotations

import base64
import json
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sorgenti                                                  # noqa: E402
from app.contract import GraphDelta, invoke                      # noqa: E402
from tests.glb_di_prova import cube_glb                          # noqa: E402
from tests.test_la_serie_per_la_fotogrammetria import (          # noqa: E402,F401
    ORCID, STANZA, _chiudi, _deposita, _jpeg, _sha, _vivi, node)

REPO = Path(__file__).resolve().parent.parent
WEB = REPO / "web"
needs_node = pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")

RILIEVO = ("Nome;Est;Nord;Quota\n"
           "CS100;2380512,431;4612003,118;101,250\n"
           "CS101;2380520,002;4612001,940;101,312\n"
           "CS102;2380516,770;4612011,505;101,198\n"
           "PF7;2380600,000;4612100,000;99,000\n")


def _glb_con(asset_extra=None, extras=None) -> bytes:
    """Il cubo di prova con altro nell'`asset` (il generatore dell'app) e negli
    `extras` della scena (quello che un'app scrive di meglio)."""
    raw = cube_glb()
    n = struct.unpack("<I", raw[12:16])[0]
    doc = json.loads(raw[20:20 + n].rstrip(b" "))
    doc["asset"].update(asset_extra or {})
    if extras:
        doc["scenes"][0]["extras"] = extras
    body = raw[20 + n:]
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + len(body)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON")
            + js + body)


# ── 1 · il bozzetto dei marker ──────────────────────────────────────────────

@needs_node
def test_IL_CONSIGLIO_SUI_MARKER_CONTA_E_GUARDA_SE_SONO_ALLINEATI():
    detto = sorgenti.esegui("""
globalThis.indexedDB = {};
const m = await import("./web/serie.js");
const M = (name, x, y, z) => ({ name, x: String(x), y: String(y), z: String(z) });
console.log(JSON.stringify({
  nessuno: m.markerAdvice([]),
  due: m.markerAdvice([M("A", 0, 0, 0), M("B", 5, 0, 0)]),
  allineati: m.markerAdvice([M("A", 0, 0, 0), M("B", 5, 0.01, 0), M("C", 10, 0, 0)]),
  bene: m.markerAdvice([M("A", 0, 0, 0), M("B", 5, 0, 0), M("C", 2, 4, 0)]),
  senza: m.markerAdvice([{ name: "A" }, { name: "B" }, { name: "C" }]),
}));
""")
    assert detto["nessuno"]["level"] == "few" and detto["nessuno"]["n"] == 0
    assert detto["due"]["level"] == "few" and detto["due"]["n"] == 2
    assert detto["allineati"]["level"] == "aligned"
    assert detto["bene"]["level"] == "good"
    #: tre marker senza coordinate: il numero basta, la forma la dice la scrivania
    assert detto["senza"]["level"] == "unmeasured"


@needs_node
def test_LO_SCHEMA_HA_TRE_MARKER_NON_ALLINEATI_ATTORNO_ALLE_US():
    detto = sorgenti.esegui("""
globalThis.indexedDB = {};
const m = await import("./web/serie.js");
const svg = m.markerSketch((k) => k);
console.log(JSON.stringify({ svg }));
""")
    svg = detto["svg"]
    assert svg.startswith("<svg") and 'role="img"' in svg
    assert svg.count('class="sk-marker"') >= 3
    assert 'class="sk-us"' in svg and 'class="sk-cam"' in svg
    assert "serie.sketch.alt" in svg


def test_LA_PROSA_DEL_BOZZETTO_NELLE_DUE_LINGUE():
    html = (WEB / "index.html").read_text()
    for chiave in ("serie.sketch.title", "serie.sketch.prose", "serie.sketch.alt",
                   "serie.advice.few", "serie.advice.aligned", "serie.advice.good",
                   "serie.advice.unmeasured"):
        assert html.count(f'"{chiave}"') == 2, chiave
    assert "almeno tre" in html and "non allineati" in html
    js = (WEB / "serie.js").read_text()
    assert "markerSketch(" in js.split("export function markersPanel")[1]
    assert "markerAdvice(" in js.split("export function markersPanel")[1]


# ── 2 · i capisaldi da un rilievo ───────────────────────────────────────────

def test_IL_RILIEVO_SI_LEGGE_CON_LA_REGOLA_DI_S3DGRAPHY(node):
    writer, registry, _ = node
    esito = invoke(registry.get("read_survey"),
                   {"text": RILIEVO, "filename": "capisaldi.csv"}, ORCID)
    assert esito.ok, esito.message
    punti = {p["id"]: p for p in esito.data["points"]}
    assert set(punti) == {"CS100", "CS101", "CS102", "PF7"}
    assert punti["CS100"]["world"] == [2380512.431, 4612003.118, 101.25]
    assert esito.data["delimiter"] == ";"
    #: niente nella stanza: leggere un rilievo non è un atto
    assert esito.delta is None or not esito.delta.nodes
    vuoto = invoke(registry.get("read_survey"), {"text": "nome;x\n", "filename": "x.csv"}, ORCID)
    assert not vuoto.ok and vuoto.data["reason"] == "no-points"


@needs_node
def test_I_PUNTI_DEL_RILIEVO_SI_CERCANO_PER_NOME():
    detto = sorgenti.esegui("""
globalThis.indexedDB = {};
const m = await import("./web/serie.js");
const P = [{ id: "CS100" }, { id: "CS101" }, { id: "cs102" }, { id: "PF7" }];
console.log(JSON.stringify({
  cs: m.searchSurvey(P, "cs10").map((p) => p.id),
  uno: m.searchSurvey(P, " 101 ").map((p) => p.id),
  tutti: m.searchSurvey(P, "").length,
  niente: m.searchSurvey(P, "zz").length,
}));
""")
    assert detto == {"cs": ["CS100", "CS101", "cs102"], "uno": ["CS101"], "tutti": 4, "niente": 0}


def test_I_CAPISALDI_TROVATI_ENTRANO_NEL_SET_DELLA_SERIE_LEGATO_AL_RILIEVO(node):
    from s3dgraphy import api
    writer, registry, store = node
    scatto = _jpeg(b"scatto" * 9)
    marker = _jpeg(b"marker CS100" * 3)
    for raw in (scatto, marker):
        assert _deposita(registry, raw).ok
    markers = [
        {"name": "CS100", "x": "2380512.431", "y": "4612003.118", "z": "101.25",
         "from": "survey", "photo": _sha(marker)},
        {"name": "CS101", "x": "2380520.002", "y": "4612001.94", "z": "101.312",
         "from": "survey", "photo": _sha(marker)},
        {"name": "M1"},                                   # a mano, senza coordinate
    ]
    esito = _chiudi(registry, [{"sha256": _sha(scatto)}, {"sha256": _sha(marker)}],
                    markers=markers, crs="EPSG:6875",
                    survey={"filename": "capisaldi.csv", "text": RILIEVO})
    assert esito.ok, esito.message
    nodi, archi = _vivi(writer)
    [acq] = [n for n in nodi.values() if n["node_type"] == "dtc_acquisition"]
    gcps = acq["data"]["gcps"]
    #: il file del rilievo è una risorsa della stanza, coi suoi byte nello store
    rilievo = nodi[gcps["survey"]]
    assert rilievo["node_type"] == "resource" and rilievo["name"] == "capisaldi.csv"
    assert store.head(rilievo["data"]["checksum"]) is not None
    assert store.get(rilievo["data"]["checksum"]) == RILIEVO.encode()
    #: il set: SOLO i punti con coordinate (i due trovati), legato al rilievo
    insieme = nodi[gcps["gcp_set"]]
    assert insieme["node_type"] == "GCPSetNode" or insieme["node_type"].lower().startswith("gcp")
    assert [p["id"] for p in insieme["data"]["points"]] == ["CS100", "CS101"]
    assert insieme["data"]["crs"] == "EPSG:6875"
    assert {"source": insieme["id"], "target": rilievo["id"],
            "edge_type": "has_linked_resource"} in [
        {k: e[k] for k in ("source", "target", "edge_type")} for e in archi]
    graph, _ = api.load_emjson({"header": {"format": "em.json", "version": "1.0"},
                                "graph": writer.section()})
    assert api.surveys_of(graph, insieme["id"]) == [rilievo["id"]]
    #: la foto del marker è uno scatto della serie, e il punto la nomina
    punti = {p["id"]: p for p in gcps["points"]}
    foto = punti["CS100"]["photo"]
    assert nodi[foto]["data"]["checksum"] == _sha(marker)
    assert any(e["source"] == acq["id"] and e["target"] == foto
               and e["edge_type"] == "dtc_had_output" for e in archi)
    assert punti["CS100"]["from"] == "survey" and punti["M1"]["world"] == []


def test_AL_MOTORE_I_PUNTI_VANNO_NELLA_FORMA_CHE_IL_SERVER_LEGGE():
    from app.serie import engine_gcps
    gcps = {"name": "x", "crs": "EPSG:6875", "survey": "r", "gcp_set": "g",
            "points": [{"id": f"P{i}", "world": [i, i * 2.0, 1.0], "from": "survey",
                        "photo": "foto", "observations": [{"image": "a.jpg", "pixel": [1, 2]}]}
                       for i in range(3)]}
    pronti, perche = engine_gcps(gcps)
    assert perche == "" and pronti
    assert set(pronti) <= {"id", "name", "crs", "points"}
    for p in pronti["points"]:
        assert set(p) <= {"id", "world", "observations", "uncertainty"}


def test_LA_ROTTA_DEL_RILIEVO(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main
    from app.assets import InMemoryAssetStore
    from app.tools import build_registry
    from app.writer import LocalWriter

    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    writer.apply(GraphDelta(nodes=[dict(n) for n in STANZA], author=ORCID))
    registry = build_registry(writer, InMemoryAssetStore())
    monkeypatch.setattr(main, "_scope", lambda request: main.Scope(
        who=ORCID, writer=writer, registry=registry))
    r = TestClient(main.app).post("/v1/serie/rilievo",
                                  json={"text": RILIEVO, "filename": "capisaldi.csv"})
    assert r.status_code == 200 and r.json()["ok"], r.text
    assert len(r.json()["data"]["points"]) == 4
    src = (REPO / "app" / "main.py").read_text()
    assert '@v1.post("/serie/rilievo"' in src and '@public.post("/serie/rilievo"' not in src


def test_IL_PANNELLO_DEI_MARKER_CARICA_IL_RILIEVO_E_FOTOGRAFA_IL_MARKER():
    js = (WEB / "serie.js").read_text()
    pannello = js.split("export function markersPanel")[1].split("\nexport ")[0]
    assert "/v1/serie/rilievo" in js
    assert "searchSurvey(" in pannello and "keepShot(" in js
    assert 'capture: "environment"' in pannello
    #: alla chiusura il rilievo parte con la serie
    chiusura = js.split("export async function close")[1].split("\nexport ")[0]
    assert "survey:" in chiusura
    html = (WEB / "index.html").read_text()
    for chiave in ("serie.survey.load", "serie.survey.search", "serie.survey.found",
                   "serie.survey.photo"):
        assert html.count(f'"{chiave}"') == 2, chiave


# ── 3 · la scansione LiDAR ──────────────────────────────────────────────────

def _importa(registry, raw, filename, media_type="", units=("US10",)):
    return invoke(registry.get("import_scan"),
                  {"scan": raw, "filename": filename, "media_type": media_type,
                   "subjects": list(units), "name": ""}, ORCID)


def _collocazione(writer, model_id):
    from s3dgraphy import api
    graph, _ = api.load_emjson({"header": {"format": "em.json", "version": "1.0"},
                                "graph": writer.section()})
    nodi, archi = _vivi(writer)
    [tid] = [e["target"] for e in archi if e["source"] == model_id
             and e["edge_type"] == "has_registration_transform"]
    return graph, api.placement_origins_of(graph, tid), nodi[tid]


def test_UNA_SCANSIONE_LIDAR_E_UN_MODELLO_IN_SCALA_DA_COLLOCARE(node):
    from s3dgraphy import api
    writer, registry, store = node
    raw = _glb_con({"generator": "Scaniverse 4.1.2"})
    esito = _importa(registry, raw, "US10 scan.glb")
    assert esito.ok, esito.message
    mid = esito.data["model_id"]
    nodi, archi = _vivi(writer)
    modello = nodi[mid]
    assert modello["data"]["resource_type"] == "3d_model"
    assert modello["data"]["media_type"] == "model/gltf-binary"
    assert store.get(modello["data"]["checksum"]) == raw
    graph, origini, trasformazione = _collocazione(writer, mid)
    assert origini == {"scale": "prior", "levelling": "prior",
                       "orientation": "arbitrary", "position": "arbitrary"}
    assert trasformazione["data"].get("scale_sensor") == "lidar"
    assert trasformazione["data"].get("levelling_sensor") == "imu_gravity"
    assert api.is_metric(graph, mid) and not api.is_placed(graph, mid)
    assert trasformazione["data"].get("crs") in (None, "")
    #: la US e la cattura: un'acquisizione laserscanner che ha prodotto il modello
    assert any(e["source"] == "US10" and e["target"] == mid
               and e["edge_type"] == "has_linked_resource" for e in archi)
    [acq] = [nodi[e["source"]] for e in archi if e["target"] == mid
             and e["edge_type"] == "dtc_had_output"
             and nodi[e["source"]]["node_type"] == "dtc_acquisition"]
    assert acq["data"]["dtc_kind"] == "laserscanner"
    #: l'app che l'ha esportata, come la scrive la carta d'identità (27 dic)
    assert acq["data"]["software"] == [{"name": "Scaniverse", "version": "4.1.2"}]
    #: importare due volte è lo stesso atto
    assert _importa(registry, raw, "US10 scan.glb").ok
    assert len([n for n in _vivi(writer)[0].values() if n.get("data", {}).get("resource_type")
                == "3d_model"]) == 1


def test_I_TRE_FORMATI_E_UNO_CHE_NON_SI_PRENDE(node):
    writer, registry, _ = node
    usdz = b"PK\x03\x04" + b"\0" * 26 + b"scan.usdc" + b"\0" * 40
    ply = (b"ply\nformat binary_little_endian 1.0\ncomment Created by 3d Scanner App\n"
           b"element vertex 0\nproperty float x\nend_header\n")
    a = _importa(registry, usdz, "scan.usdz")
    b = _importa(registry, ply, "scan.ply")
    assert a.ok and b.ok, (a.message, b.message)
    nodi, _ = _vivi(writer)
    assert nodi[a.data["model_id"]]["data"]["media_type"] == "model/vnd.usdz+zip"
    assert nodi[b.data["model_id"]]["data"]["media_type"] == "application/ply"
    no = _importa(registry, b"ciao", "note.txt")
    assert not no.ok and no.data["reason"] == "not-a-scan"


def test_SALVO_DATI_MIGLIORI_NEL_FILE(node):
    """Un glb che dice la direzione del nord (bussola) e dove è (GNSS): quelle
    due componenti sono `prior` coi loro sensori, non `arbitrary`."""
    writer, registry, _ = node
    raw = _glb_con({"generator": "Polycam"},
                   {"trueHeading": 182.5, "latitude": 41.89, "longitude": 12.49,
                    "altitude": 21.0})
    esito = _importa(registry, raw, "polycam.glb")
    assert esito.ok, esito.message
    _, origini, trasformazione = _collocazione(writer, esito.data["model_id"])
    assert origini == {"scale": "prior", "levelling": "prior",
                       "orientation": "prior", "position": "prior"}
    assert trasformazione["data"]["orientation_sensor"] == "compass"
    assert trasformazione["data"]["position_sensor"] == "gnss"
    #: i valori letti stanno nella carta (27 dic: s3Dgraphy non li scrive nel
    #: grafo, che tiene ciò che rendono vero — `docs/model-card.md`)
    letti = esito.data["card"]["file_hints"]
    assert letti["heading"] == 182.5 and letti["latitude"] == 41.89
    nodi, _ = _vivi(writer)
    assert "file_hints" not in nodi[esito.data["model_id"]]["data"]
    #: e un ply di un'app LiDAR che lo dice nei commenti
    ply = (b"ply\nformat ascii 1.0\ncomment Created by 3d Scanner App\n"
           b"comment heading 90.0\nelement vertex 0\nproperty float x\nend_header\n")
    b = _importa(registry, ply, "nord.ply")
    _, origini, _ = _collocazione(writer, b.data["model_id"])
    assert origini["orientation"] == "prior" and origini["position"] == "arbitrary"


def test_LA_ROTTA_DELLA_SCANSIONE_E_FIRMATA(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main
    from app.assets import InMemoryAssetStore
    from app.tools import build_registry
    from app.writer import LocalWriter

    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    writer.apply(GraphDelta(nodes=[dict(n) for n in STANZA], author=ORCID))
    registry = build_registry(writer, InMemoryAssetStore())
    monkeypatch.setattr(main, "_scope", lambda request: main.Scope(
        who=ORCID, writer=writer, registry=registry))
    r = TestClient(main.app).post(
        "/v1/model/scansione", data={"subjects": "US10,US11", "name": "Scansione US 10"},
        files={"scan": ("scan.glb", _glb_con(), "model/gltf-binary")})
    assert r.status_code == 200 and r.json()["ok"], r.text
    src = (REPO / "app" / "main.py").read_text()
    assert '@v1.post("/model/scansione"' in src and '@public.post("/model/scansione"' not in src


def test_IL_TELEFONO_E_LA_SCRIVANIA_IMPORTANO_UNA_SCANSIONE():
    js = (WEB / "scrivania.js").read_text()
    assert "scanPanel(" in js
    modelli = (WEB / "modelli.js").read_text()
    assert "/v1/model/scansione" in modelli and "importScan(" in modelli
    assert ".glb,.usdz,.ply" in modelli
    html = (WEB / "index.html").read_text()
    for chiave in ("models.scan.import", "models.scan.note", "models.scan.units"):
        assert html.count(f'"{chiave}"') == 2, chiave


def test_IL_RITIRO_DI_UNA_SCANSIONE_TOGLIE_MODELLO_E_COLLOCAZIONE(node):
    from app.foto import MAY_ANY
    writer, registry, _ = node
    esito = _importa(registry, _glb_con({"generator": "Scaniverse"}), "scan.glb")
    mid = esito.data["model_id"]
    _, _, trasformazione = _collocazione(writer, mid)
    via = invoke(registry.get("retract_model"), {"node_id": mid}, ORCID)
    assert via.ok, via.message
    nodi, _ = _vivi(writer)
    from s3dgraphy.crdt import is_removed
    assert is_removed(nodi[mid]) and is_removed(nodi[trasformazione["id"]])
    #: la cattura resta, e il D7 di ritiro la cita
    [ritiro] = [n for n in nodi.values() if n["node_type"] == "dtc_process"
                and (n.get("data") or {}).get("retracted")]
    assert ritiro["data"]["retracted"]["process"]
    assert not is_removed(nodi[ritiro["data"]["retracted"]["process"]])
    del MAY_ANY


# ── 4 · «Modelli 3D» dice le quattro componenti ─────────────────────────────

def test_LE_QUATTRO_COMPONENTI_NELLA_SCELTA_DELLA_STANZA(node):
    from app.writer import choices_of
    writer, registry, _ = node
    a = _importa(registry, _glb_con({"generator": "Scaniverse"}), "a.glb").data["model_id"]
    modelli = {m["id"]: m for m in choices_of(writer._read())["models"]}
    m = modelli[a]
    assert m["placement"] == "to_place"
    assert m["components"] == {
        "scale": {"origin": "prior", "sensor": "lidar"},
        "levelling": {"origin": "prior", "sensor": "imu_gravity"},
        "orientation": {"origin": "arbitrary", "sensor": ""},
        "position": {"origin": "arbitrary", "sensor": ""}}
    assert m["engine"] == "Scaniverse" and m["source"] == "lidar"


def test_COLLOCATO_VUOL_DIRE_QUATTRO_COMPONENTI_MISURATE(node):
    """La regola di s3Dgraphy (`api.is_placed`): una scala nota non basta."""
    from app.writer import choices_of
    from tests.test_ritirare_un_modello import _modello
    writer, registry, _ = node
    _modello(writer, registry, scale_origin="prior", glb="sha256:" + "a3" * 32)
    _modello(writer, registry, gcp=True, glb="sha256:" + "a4" * 32)
    modelli = {m["sha256"][7:9]: m for m in choices_of(writer._read())["models"]}
    assert modelli["a3"]["placement"] == "to_place"
    assert modelli["a3"]["components"]["scale"]["origin"] == "prior"
    assert modelli["a3"]["components"]["position"]["origin"] is None
    assert modelli["a4"]["placement"] == "placed"
    assert {c["origin"] for c in modelli["a4"]["components"].values()} == {"control"}


def test_LA_SEZIONE_MODELLI_DISEGNA_LE_QUATTRO_RIGHE():
    js = (WEB / "scrivania.js").read_text()
    sezione = js.split("function paintModels")[1].split("\n  function ")[0]
    assert "componentRows(" in sezione
    modelli = (WEB / "modelli.js").read_text()
    assert "export function componentRows" in modelli
    html = (WEB / "index.html").read_text()
    for chiave in ("models.comp.scale", "models.comp.levelling", "models.comp.orientation",
                   "models.comp.position", "models.origin.control", "models.origin.prior",
                   "models.origin.arbitrary", "models.origin.none", "models.sensor.lidar",
                   "models.sensor.imu_gravity", "models.sensor.compass", "models.sensor.gnss"):
        assert html.count(f'"{chiave}"') == 2, chiave


@needs_node
def test_LE_RIGHE_DELLE_COMPONENTI_SONO_PURE():
    detto = sorgenti.esegui("""
const m = await import("./web/modelli.js");
const t = (k) => k;
console.log(JSON.stringify(m.componentRows({
  scale: { origin: "prior", sensor: "lidar" }, levelling: { origin: "prior", sensor: "imu_gravity" },
  orientation: { origin: "arbitrary", sensor: "" }, position: { origin: null, sensor: "" } }, t)));
""")
    assert detto == [
        {"key": "scale", "label": "models.comp.scale", "state": "measured",
         "text": "models.origin.prior · models.sensor.lidar"},
        {"key": "levelling", "label": "models.comp.levelling", "state": "measured",
         "text": "models.origin.prior · models.sensor.imu_gravity"},
        {"key": "orientation", "label": "models.comp.orientation", "state": "arbitrary",
         "text": "models.origin.arbitrary"},
        {"key": "position", "label": "models.comp.position", "state": "none",
         "text": "models.origin.none"}]
