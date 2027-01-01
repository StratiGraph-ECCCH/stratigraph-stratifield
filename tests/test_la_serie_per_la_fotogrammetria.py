"""La serie di foto per la fotogrammetria, dalla parte del nodo (MICRO 23 dic 2026).

E.D., 23 dicembre 2026: una serie è **un'acquisizione** nella stanza, non N foto
sciolte. I singoli scatti sono membri (`dtc_had_output`), non si legano uno per
uno all'unità; la serie riguarda una o più US e diventa acquisizione **solo
quando tutti i byte sono arrivati**, in un colpo solo (`bucket_acquisition`).

Punto 1 — il legame acquisizione → US: nel datamodel di s3Dgraphy un arco che
parta da un evento DTC verso la cosa documentata non c'è. Le US stanno quindi
nei metadati dell'acquisizione (`data.subjects`), e la proposta d'arco è nel
referto. Il primo test qui sotto lo misura sul datamodel installato: il giorno
che l'arco compare, diventa rosso e dice di usarlo.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assets import InMemoryAssetStore                      # noqa: E402
from app.contract import GraphDelta, invoke                    # noqa: E402
from app.tools import build_registry                           # noqa: E402
from app.writer import LocalWriter                             # noqa: E402
from tests.test_la_porta_di_servizio_si_chiude import served   # noqa: E402,F401

ORCID = "0000-0002-1825-0097"

STANZA = [
    {"id": "US10", "node_type": "US", "name": "US 10", "data": {}},
    {"id": "US11", "node_type": "US", "name": "US 11", "data": {}},
    {"id": "doc-1", "node_type": "document", "name": "Pianta 3", "data": {}},
]


def _jpeg(tag: bytes) -> bytes:
    return b"\xff\xd8" + tag + b"\xff\xd9"


def _sha(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


@pytest.fixture()
def node(tmp_path):
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    writer.apply(GraphDelta(nodes=[dict(n) for n in STANZA], author=ORCID))
    store = InMemoryAssetStore()
    return writer, build_registry(writer, store), store


def _deposita(registry, raw: bytes, serie: str = "s-1"):
    return invoke(registry.get("series_shot"),
                  {"serie": serie, "photo": raw, "sha256": _sha(raw),
                   "media_type": "image/jpeg"}, ORCID)


def _chiudi(registry, shots, *, serie="s-1", subjects=("US10", "US11"), **extra):
    return invoke(registry.get("close_series"),
                  {"serie": serie, "name": "Serie della US 10 e 11",
                   "subjects": list(subjects), "shots": shots, **extra}, ORCID)


def _vivi(writer):
    section = writer.section()
    return ({n["id"]: n for n in section["nodes"]}, section["edges"])


# ── 1 · il legame acquisizione → US ─────────────────────────────────────────

def test_NEL_DATAMODEL_NESSUN_ARCO_LEGA_UN_EVENTO_DTC_A_UNA_US():
    """Se un arco da `DTCNode` (o `DTCAcquisitionNode`) verso la famiglia
    `StratigraphicNode` compare in s3Dgraphy, questa prova diventa rossa: è il
    momento di usarlo al posto di `data.subjects`."""
    import s3dgraphy
    base = Path(s3dgraphy.__file__).parent / "JSON_config"
    con = json.loads((base / "s3Dgraphy_connections_datamodel.json").read_text())
    dtc = {"DTCNode", "DTCAcquisitionNode", "DTCProcessNode"}
    trovati = []
    for nome, arco in con["edge_types"].items():
        ammessi = arco.get("allowed_connections", arco)
        sorgenti = set(ammessi.get("source") or [])
        bersagli = set(ammessi.get("target") or [])
        if sorgenti & dtc and bersagli & {"StratigraphicNode", "StratigraphicUnit",
                                          "US", "SpecialFindUnit"}:
            trovati.append(nome)
    assert trovati == []
    from app.serie import SUBJECTS_KEY
    assert SUBJECTS_KEY == "subjects"


def test_UNA_SERIE_DIVENTA_UNA_SOLA_ACQUISIZIONE_CON_LE_US_NEI_METADATI(node):
    writer, registry, store = node
    foto = [_jpeg(bytes([i]) * 40) for i in range(3)]
    for raw in foto:
        esito = _deposita(registry, raw)
        assert esito.ok, esito.message
        #: depositare non scrive niente nella stanza
        assert esito.delta.nodes == []
    prima = len(writer.section()["nodes"])
    assert prima == len(STANZA)

    esito = _chiudi(registry, [{"sha256": _sha(r), "filename": f"IMG_{i}.jpg"}
                               for i, r in enumerate(foto)])
    assert esito.ok, esito.message
    nodi, archi = _vivi(writer)
    acquisizioni = [n for n in nodi.values() if n["node_type"] == "dtc_acquisition"]
    assert len(acquisizioni) == 1
    acq = acquisizioni[0]
    assert acq["id"] == esito.data["acquisition_id"]
    assert acq["name"] == "Serie della US 10 e 11"
    assert acq["data"]["subjects"] == ["US10", "US11"]
    assert acq["data"]["technique"] == "photogrammetry"
    assert acq["data"]["dtc_kind"] == "photo"
    assert acq["data"]["member_count"] == 3
    membri = [e["target"] for e in archi if e["source"] == acq["id"]
              and e["edge_type"] == "dtc_had_output"]
    assert len(membri) == 3
    for rid in membri:
        assert nodi[rid]["node_type"] == "resource"
        assert nodi[rid]["data"]["checksum"].startswith("sha256:")
    assert sorted(nodi[r]["name"] for r in membri) == ["IMG_0.jpg", "IMG_1.jpg", "IMG_2.jpg"]
    #: gli scatti NON si legano uno per uno alle unità: la scheda resta leggibile
    assert not [e for e in archi if e["edge_type"] == "has_linked_resource"
                and e["target"] in membri]
    #: il D7 dell'atto c'è, attribuito
    d7 = [n for n in nodi.values() if n["node_type"] == "dtc_process"
          and n["name"] == "close_series"]
    assert len(d7) == 1 and d7[0]["data"]["created_by"] == ORCID


def test_SENZA_TUTTI_I_BYTE_LA_SERIE_NON_ENTRA_E_DICE_QUALI_MANCANO(node):
    writer, registry, _ = node
    arrivata, mancante = _jpeg(b"a" * 30), _jpeg(b"b" * 30)
    assert _deposita(registry, arrivata).ok
    esito = _chiudi(registry, [{"sha256": _sha(arrivata)}, {"sha256": _sha(mancante)}])
    assert not esito.ok
    assert esito.data["reason"] == "bytes-missing"
    assert esito.data["missing"] == [_sha(mancante)]
    assert "1 scatto" in esito.message
    nodi, _ = _vivi(writer)
    assert not [n for n in nodi.values() if n["node_type"] == "dtc_acquisition"]
    #: arrivato anche l'ultimo, la stessa chiusura entra
    assert _deposita(registry, mancante).ok
    assert _chiudi(registry, [{"sha256": _sha(arrivata)}, {"sha256": _sha(mancante)}]).ok


def test_CHIUDERE_DUE_VOLTE_E_LO_STESSO_ATTO(node):
    writer, registry, _ = node
    raw = _jpeg(b"x" * 20)
    _deposita(registry, raw)
    uno = _chiudi(registry, [{"sha256": _sha(raw)}])
    due = _chiudi(registry, [{"sha256": _sha(raw)}])
    assert uno.data["acquisition_id"] == due.data["acquisition_id"]
    nodi, _ = _vivi(writer)
    assert len([n for n in nodi.values() if n["node_type"] == "dtc_acquisition"]) == 1
    assert len([n for n in nodi.values() if n["node_type"] == "resource"]) == 1


def test_LE_US_DEVONO_ESSERE_UNITA_DELLA_STANZA(node):
    _, registry, _ = node
    raw = _jpeg(b"y" * 20)
    _deposita(registry, raw)
    assert _chiudi(registry, [{"sha256": _sha(raw)}], subjects=[]).data["reason"] == "no-subject"
    esito = _chiudi(registry, [{"sha256": _sha(raw)}], subjects=["US99"])
    assert not esito.ok and esito.data["reason"] == "unknown-unit"
    esito = _chiudi(registry, [{"sha256": _sha(raw)}], subjects=["doc-1"])
    assert not esito.ok and esito.data["reason"] == "unknown-unit"


def test_UNO_SCATTO_CON_IL_DIGEST_SBAGLIATO_NON_SI_DEPOSITA(node):
    _, registry, store = node
    raw = _jpeg(b"z" * 20)
    esito = invoke(registry.get("series_shot"),
                   {"serie": "s-1", "photo": raw[:-2], "sha256": _sha(raw)}, ORCID)
    assert not esito.ok and esito.data["reason"] == "digest-mismatch"
    assert store.head(_sha(raw[:-2])) is None


def test_LE_ROTTE_DELLA_SERIE(tmp_path, monkeypatch):
    """`POST /v1/serie/scatto` deposita, `POST /v1/serie` chiude."""
    from fastapi.testclient import TestClient
    import app.main as main

    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    writer.apply(GraphDelta(nodes=[dict(n) for n in STANZA], author=ORCID))
    registry = build_registry(writer, InMemoryAssetStore())
    monkeypatch.setattr(main, "_scope", lambda request: main.Scope(
        who=ORCID, writer=writer, registry=registry))
    client = TestClient(main.app)
    raw = _jpeg(b"r" * 50)
    a = client.post("/v1/serie/scatto", json={
        "serie": "s-9", "photo_base64": base64.b64encode(raw).decode(),
        "sha256": _sha(raw), "media_type": "image/jpeg", "filename": "IMG_1.jpg"})
    assert a.status_code == 200 and a.json()["ok"], a.text
    assert a.json()["data"]["sha256"] == _sha(raw)
    b = client.post("/v1/serie", json={
        "serie": "s-9", "name": "Serie US 10", "subjects": ["US10"],
        "shots": [{"sha256": _sha(raw), "filename": "IMG_1.jpg"}]})
    assert b.status_code == 200 and b.json()["ok"], b.text
    assert b.json()["data"]["count"] == 1


# ── 2 e 3 · sul telefono: «Nuova serie», gli scatti di seguito, la chiusura ──

import os                                                      # noqa: E402

import sorgenti                                                # noqa: E402

WEB = Path(__file__).resolve().parent.parent / "web"
SCHERMATE = os.environ.get("SF_SCHERMATE", "")
UNITA = [{"id": "US10", "number": "10", "name": "US 10", "node_type": "US"},
         {"id": "US11", "number": "11", "name": "US 11", "node_type": "US"}]
needs_node = pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")


@needs_node
def test_L_INDICAZIONE_DI_COPERTURA_E_IL_NOME_PROPOSTO():
    detto = sorgenti.esegui("""
globalThis.indexedDB = {};
const m = await import("./web/serie.js");
const t = (k, v) => v ? `${k} ${JSON.stringify(v)}` : k;
console.log(JSON.stringify({
  zero: m.coverage(0), pochi: m.coverage(19), alcuni: m.coverage(20), bene: m.coverage(40),
  nome: m.proposedName([{ id: "US10", name: "US 10" }, { id: "US11", name: "US 11" }], t),
  vuoto: m.proposedName([], t) }));
""")
    assert detto["zero"]["level"] == detto["pochi"]["level"] == "few"
    assert detto["alcuni"]["level"] == "some" and detto["bene"]["level"] == "good"
    assert detto["nome"] == 'serie.name.default {"units":"US 10, US 11"}'
    assert detto["vuoto"] == ""


def test_LA_PAGINA_HA_LE_PAROLE_DELLA_SERIE():
    pagina = (WEB / "index.html").read_text(encoding="utf-8")
    for chiave in ("serie.new", "serie.close", "serie.count.many", "serie.hint.declared",
                   "serie.resume", "serie.closed.waiting"):
        assert pagina.count(f'"{chiave}"') >= 2, chiave
    #: la serie usa la stessa coda delle foto singole, con l'id della serie
    sorgente = (WEB / "serie.js").read_text(encoding="utf-8")
    assert 'from "./photos.js"' in sorgente and "keepShot(" in sorgente
    assert '"stratifield:serie.v1"' in sorgente


def _jpg(i: int) -> dict:
    raw = bytes([255, 216]) + bytes([i]) * 64 + bytes([255, 217])
    return {"name": f"IMG_{i:04d}.jpg", "mimeType": "image/jpeg", "buffer": raw}


def test_UNA_SERIE_SI_SCATTA_SI_CHIUDE_E_RIPRENDE_DOPO_UN_BUCO(served, tmp_path):
    """Sul telefono (nodo simulato sulla rete): «Nuova serie», due US, tre
    scatti di seguito; il secondo trova la rete giù, la serie chiusa resta sul
    dispositivo; tornata la rete riprende e arriva come una sola acquisizione."""
    from playwright.sync_api import sync_playwright
    from tests.test_la_cache_e_sempre_fresca import _until
    from tests.test_la_porta_di_servizio_si_chiude import _chrome, fake_jwt

    OUT = Path(SCHERMATE) if SCHERMATE else tmp_path
    OUT.mkdir(parents=True, exist_ok=True)
    rete = {"giu": False}
    scatti, chiusure = [], []

    def scatto(route):
        corpo = json.loads(route.request.post_data or "{}")
        if rete["giu"] and len(scatti) >= 1:
            route.abort()
            return
        scatti.append(corpo["sha256"])
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True, "tool": "series_shot", "message": "Scatto arrivato al nodo.",
            "data": {"sha256": corpo["sha256"]}}))

    def chiudi(route):
        corpo = json.loads(route.request.post_data or "{}")
        chiusure.append(corpo)
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True, "tool": "close_series",
            "message": "Serie consegnata: 3 scatti, US 10, US 11.",
            "data": {"acquisition_id": "acq-1", "count": len(corpo["shots"])}}))

    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block",
                                      viewport={"width": 390, "height": 844}, has_touch=True)
        page = context.new_page()
        page.route("**/v1/room/units", lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({"units": UNITA})))
        page.route("**/v1/serie/scatto", scatto)
        page.route("**/v1/serie", chiudi)
        page.goto(served + "?token=" + fake_jwt(ORCID) + "#foto")
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        _until(page, "() => Boolean(document.querySelector('#photos-sec .fld-serie'))", timeout=10)
        page.click("#photos-sec .fld-serie")
        _until(page, "() => document.querySelectorAll('.serie-unit').length === 2", timeout=5)
        page.click(".serie-unit:nth-child(1)")
        page.click(".serie-unit:nth-child(2)")
        nome = page.input_value(".serie-name")
        page.screenshot(path=str(OUT / "1-nuova-serie.png"))
        page.click(".serie-open")
        _until(page, "() => Boolean(document.querySelector('.serie-cam'))", timeout=5)
        page.set_input_files(".serie-cam input[type=file]", [_jpg(1)])
        _until(page, "() => document.querySelector('.serie-count').textContent.includes('1')",
               timeout=5)
        _until(page, "() => Boolean(document.querySelector('.serie-thumb.arrived'))", timeout=5)
        rete["giu"] = True
        page.set_input_files(".serie-cam input[type=file]", [_jpg(2), _jpg(3)])
        _until(page, "() => document.querySelectorAll('.serie-thumb').length === 3", timeout=5)
        conto = page.inner_text(".serie-count")
        indicazione = page.inner_text(".serie-hint")
        page.screenshot(path=str(OUT / "2-scatti-di-seguito.png"))
        page.click(".serie-close")
        _until(page, "() => !document.querySelector('.serie-cam')", timeout=8)
        _until(page, "() => Boolean(document.querySelector('.serie-local .serie-row'))", timeout=5)
        in_attesa = page.inner_text(".serie-local .serie-row")
        page.screenshot(path=str(OUT / "3-chiusa-in-attesa-della-rete.png"))
        assert chiusure == []
        rete["giu"] = False
        page.click(".serie-local .serie-resume")
        _until(page, "() => !document.querySelector('.serie-local .serie-row')", timeout=8)
        page.screenshot(path=str(OUT / "4-serie-consegnata.png"))
        restano = page.evaluate("""async () => (await (await import("./photos.js")).listAll()).length""")
        browser.close()
    assert nome == "Serie US 10, US 11"
    assert conto == "3 scatti"
    assert "È un'indicazione" in indicazione
    assert "chiusa, in viaggio verso il nodo" in in_attesa and "3 scatti" in in_attesa
    assert len(chiusure) == 1
    assert chiusure[0]["subjects"] == ["US10", "US11"]
    assert chiusure[0]["name"] == "Serie US 10, US 11"
    assert [s["filename"] for s in chiusure[0]["shots"]] == ["IMG_0001.jpg", "IMG_0002.jpg",
                                                             "IMG_0003.jpg"]
    assert len(set(scatti)) == 3
    #: entrata nella stanza, gli scatti lasciano il telefono
    assert restano == 0


# ── 4 · i marker: nome e coordinate facoltative, nella forma di `GCPSetIn` ──

def test_I_MARKER_STANNO_NELL_ACQUISIZIONE_COME_UN_GCPSET(node):
    writer, registry, _ = node
    raw = _jpeg(b"m" * 20)
    _deposita(registry, raw)
    esito = _chiudi(registry, [{"sha256": _sha(raw)}], markers=[
        {"name": "M1", "x": "2310045,12", "y": "4651022.5", "z": "112.3"},
        {"name": "M2", "x": 1, "y": 2, "z": 3},
        {"name": "M3"},
        {"name": "  "},
        {"name": "M1", "x": 9, "y": 9, "z": 9}], crs="EPSG:6875")
    assert esito.ok, esito.message
    nodi, _ = _vivi(writer)
    gcps = nodi[esito.data["acquisition_id"]]["data"]["gcps"]
    assert gcps["crs"] == "EPSG:6875"
    assert gcps["name"] == "Marker della serie"
    assert gcps["points"] == [
        {"id": "M1", "world": [2310045.12, 4651022.5, 112.3], "observations": []},
        {"id": "M2", "world": [1.0, 2.0, 3.0], "observations": []},
        {"id": "M3", "world": [], "observations": []}]
    #: la forma è quella di `GCPSetIn` del server (stratigraph-server/app/main.py):
    #: `points[{id, world: [float], observations: [], uncertainty?}]`, `crs`,
    #: `id`, `name` — e nient'altro
    assert set(gcps) <= {"points", "crs", "id", "name"}
    for punto in gcps["points"]:
        assert set(punto) <= {"id", "world", "observations", "uncertainty"}
        assert all(isinstance(v, float) for v in punto["world"])


def test_SENZA_CRS_I_MARKER_SONO_IN_GRIGLIA_LOCALE(node):
    from app.serie import gcps_of
    locale = gcps_of([{"name": "A", "x": 0, "y": 0, "z": 0}], "")
    assert locale["crs"] is None
    assert gcps_of([], "EPSG:32633") is None


@needs_node
def test_LA_RIGA_DEI_MARKER():
    detto = sorgenti.esegui("""
globalThis.indexedDB = {};
const m = await import("./web/serie.js");
const t = (k, v) => v ? `${k} ${JSON.stringify(v)}` : k;
console.log(JSON.stringify({
  due: m.markersLine([{ name: "M1", x: "1", y: "2,5", z: "3" }, { name: "M2" }], "EPSG:6875", t),
  locale: m.markersLine([{ name: "M1", x: 0, y: 0, z: 0 }], "", t),
  nessuno: m.markersLine([], "", t),
  meta: m.hasCoords({ x: "1", y: "", z: "3" }) }));
""")
    assert detto["due"] == 'serie.markers.count {"n":2,"coords":1} · EPSG:6875'
    assert detto["locale"] == 'serie.markers.count {"n":1,"coords":1} · serie.markers.local'
    assert detto["nessuno"] == "" and detto["meta"] is False


def test_I_MARKER_SI_ANNOTANO_NELLA_SERIE_E_PARTONO_CON_LEI(served, tmp_path):
    from playwright.sync_api import sync_playwright
    from tests.test_la_cache_e_sempre_fresca import _until
    from tests.test_la_porta_di_servizio_si_chiude import _chrome, fake_jwt

    OUT = Path(SCHERMATE) if SCHERMATE else tmp_path
    OUT.mkdir(parents=True, exist_ok=True)
    chiusure = []

    def chiudi(route):
        chiusure.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True, "message": "Serie consegnata: 1 scatti, US 10.",
            "data": {"acquisition_id": "acq-2", "count": 1}}))

    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block",
                                      viewport={"width": 390, "height": 844}, has_touch=True)
        page = context.new_page()
        page.route("**/v1/room/units", lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({"units": UNITA})))
        page.route("**/v1/serie/scatto", lambda r: r.fulfill(
            status=200, content_type="application/json",
            body=json.dumps({"ok": True, "data": {}})))
        page.route("**/v1/serie", chiudi)
        page.goto(served + "?token=" + fake_jwt(ORCID) + "#foto")
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        _until(page, "() => Boolean(document.querySelector('#photos-sec .fld-serie'))", timeout=10)
        page.click("#photos-sec .fld-serie")
        _until(page, "() => document.querySelectorAll('.serie-unit').length === 2", timeout=5)
        page.click(".serie-unit:nth-child(1)")
        page.click(".serie-open")
        _until(page, "() => Boolean(document.querySelector('.serie-cam'))", timeout=5)
        page.set_input_files(".serie-cam input[type=file]", [_jpg(7)])
        page.click(".serie-marker")
        page.fill(".serie-m-crs", "EPSG:6875")
        page.fill(".serie-m-name", "M1")
        page.fill(".serie-m-x", "2310045.12")
        page.fill(".serie-m-y", "4651022.5")
        page.fill(".serie-m-z", "112.3")
        page.click(".serie-m-add")
        page.fill(".serie-m-name", "M2")
        page.click(".serie-m-add")
        _until(page, "() => document.querySelectorAll('.serie-markers li').length === 2", timeout=5)
        page.screenshot(path=str(OUT / "5-marker-della-serie.png"))
        page.click(".serie-m-done")
        _until(page, "() => document.querySelector('.serie-mline').textContent !== ''", timeout=5)
        riga = page.inner_text(".serie-mline")
        page.click(".serie-close")
        _until(page, "() => !document.querySelector('.serie-cam')", timeout=8)
        browser.close()
    assert riga == "2 marker, 1 con coordinate · EPSG:6875"
    assert chiusure and chiusure[0]["crs"] == "EPSG:6875"
    assert chiusure[0]["markers"] == [
        {"name": "M1", "x": "2310045.12", "y": "4651022.5", "z": "112.3"},
        {"name": "M2", "x": "", "y": "", "z": ""}]


# ── 5 · «Ricostruisci»: la serie al motore del server ───────────────────────

class _Stanza(LocalWriter):
    """Il container locale che fa la parte di una stanza: ha un `room_id` e
    una `call` verso il server, che qui registra e risponde."""

    room_id = "stanza-1"

    def __init__(self, path, risposta):
        super().__init__(path, study="Saggio B")
        self.chiamate = []
        self.risposta = risposta

    def call(self, path, payload):
        self.chiamate.append((path, payload))
        return self.risposta


def _serie_nella_stanza(tmp_path, risposta, **extra):
    stanza = _Stanza(str(tmp_path / "stanza.em.json"), risposta)
    stanza.apply(GraphDelta(nodes=[dict(n) for n in STANZA], author=ORCID))
    registry = build_registry(stanza, InMemoryAssetStore())
    raw = _jpeg(b"k" * 30)
    _deposita(registry, raw)
    chiusa = _chiudi(registry, [{"sha256": _sha(raw), "filename": "IMG_1.jpg"}], **extra)
    assert chiusa.ok, chiusa.message
    return stanza, registry, chiusa.data["acquisition_id"]


AVVIATO = {"job_id": "job-123456789", "room_id": "stanza-1", "status": "staging",
           "mode": "local", "created_at": 1.0, "image_count": 1}


def test_RICOSTRUISCI_MANDA_L_ACQUISIZIONE_E_TUTTE_LE_US(tmp_path):
    stanza, registry, acq = _serie_nella_stanza(tmp_path, AVVIATO)
    esito = invoke(registry.get("reconstruct_series"), {"acquisition": acq}, ORCID)
    assert esito.ok, esito.message
    assert stanza.chiamate == [("/v1/photogrammetry", {
        "room_id": "stanza-1", "cluster": acq, "mode": "local", "subject": ["US10", "US11"]})]
    #: la lista intera va al server (SF253b): nessuna US resta indietro
    assert esito.data["subjects_left"] == []
    assert esito.data["subjects"] == ["US10", "US11"]
    assert esito.data["job_id"] == "job-123456789"
    assert "in coordinate locali: la serie non ha marker" in esito.message
    from app.serie import JOBS
    assert JOBS[acq]["job_id"] == "job-123456789"


def test_MARKER_CON_COORDINATE_MA_NON_SEGNATI_SULLE_FOTO_RESTA_LOCALE(tmp_path):
    stanza, registry, acq = _serie_nella_stanza(tmp_path, AVVIATO, markers=[
        {"name": f"M{i}", "x": i, "y": i * 2, "z": 1} for i in range(1, 4)],
        crs="EPSG:6875")
    esito = invoke(registry.get("reconstruct_series"), {"acquisition": acq}, ORCID)
    assert esito.ok
    assert stanza.chiamate[0][1]["mode"] == "local"
    assert "gcps" not in stanza.chiamate[0][1]
    assert esito.data["why_local"] == "not-marked"
    assert "si segnano sulle foto alla scrivania" in esito.message


def test_TRE_MARKER_SEGNATI_CON_CRS_DANNO_LA_RICOSTRUZIONE_ASSOLUTA():
    from app.serie import engine_gcps
    punti = [{"id": f"M{i}", "world": [float(i), float(i * 3), 1.0 + i],
              "observations": [{"image": "IMG_1.jpg", "pixel": [10 * i, 20 * i]}]}
             for i in range(1, 4)]
    punti.append({"id": "M9", "world": [], "observations": []})
    gcps, why = engine_gcps({"name": "Marker della serie", "crs": "EPSG:6875",
                             "points": punti})
    assert why == "" and [p["id"] for p in gcps["points"]] == ["M1", "M2", "M3"]
    assert engine_gcps({"crs": None, "points": punti[:3]}) == (None, "no-crs")
    assert engine_gcps(None) == (None, "no-markers")


def test_IL_RIFIUTO_DEL_SERVER_SI_DICE_CON_LE_SUE_PAROLE(tmp_path):
    rifiuto = {"detail": "this node has no photogrammetric engine: set NODEODM_URL",
               "status": 503}
    _, registry, acq = _serie_nella_stanza(tmp_path, rifiuto)
    esito = invoke(registry.get("reconstruct_series"), {"acquisition": acq}, ORCID)
    assert not esito.ok and esito.data["reason"] == "refused"
    assert "no photogrammetric engine" in esito.message


def test_SENZA_STANZA_LA_RICOSTRUZIONE_NON_PARTE_E_LO_DICE(node):
    writer, registry, _ = node
    raw = _jpeg(b"q" * 20)
    _deposita(registry, raw)
    acq = _chiudi(registry, [{"sha256": _sha(raw)}]).data["acquisition_id"]
    esito = invoke(registry.get("reconstruct_series"), {"acquisition": acq}, ORCID)
    assert not esito.ok and esito.data["reason"] == "no-room"


def test_LO_SCRIVANO_RIPORTA_IL_RIFIUTO_HTTP_DEL_NODO():
    """Un 503 del server era «non raggiungo il nodo» (HTTPError è un URLError):
    adesso torna con la sua frase."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from app.writer import RoomWriter

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            corpo = json.dumps({"detail": "no engine here"}).encode()
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = RoomWriter.__new__(RoomWriter)
        w.base_url = f"http://127.0.0.1:{srv.server_port}"
        w._token = "t"
        w.timeout = 5
        assert w.call("/v1/photogrammetry", {}) == {"detail": "no engine here", "status": 503}
    finally:
        srv.shutdown()


def test_IL_LAVORO_SI_LEGGE_COME_LO_MOSTRA_LA_PAGINA():
    from app.serie import job_view
    assert job_view(None) == {"status": "unreachable"}
    assert job_view({"job_id": "j", "status": "running", "progress": 42.5, "image_count": 30,
                     "result": {}}) == {"job_id": "j", "status": "running",
                                        "progress": 42.5, "image_count": 30}
    assert job_view({"job_id": "j", "status": "done", "progress": 100,
                     "result": {"model_id": "model-1"}})["model_id"] == "model-1"
    assert job_view({"detail": "no job j on this node"})["status"] == "unknown"


@needs_node
def test_LA_FRASE_DEL_LAVORO():
    detto = sorgenti.esegui("""
globalThis.indexedDB = {};
const m = await import("./web/serie.js");
const t = (k, v) => v ? `${k} ${JSON.stringify(v)}` : k;
console.log(JSON.stringify({
  coda: m.jobLine({ status: "staging" }, t), corre: m.jobLine({ status: "running", progress: 41.6 }, t),
  fatto: m.jobLine({ status: "done" }, t), fermo: m.jobLine({ status: "failed", error: "boom" }, t),
  tace: m.jobLine({ status: "unreachable" }, t) }));
""")
    assert detto == {"coda": "serie.job.running", "corre": 'serie.job.running.pct {"pct":42}',
                     "fatto": "serie.job.done", "fermo": 'serie.job.failed {"why":"boom"}',
                     "tace": "serie.job.unreachable"}


# ── 6 · alla scrivania la serie è una riga sola ─────────────────────────────

def test_LA_SERIE_E_UNA_RIGA_E_I_SUOI_SCATTI_NON_SONO_FRA_LE_FOTO(node):
    from app.writer import choices_of
    writer, registry, _ = node
    foto = [_jpeg(bytes([40 + i]) * 30) for i in range(4)]
    for raw in foto:
        _deposita(registry, raw)
    acq = _chiudi(registry, [{"sha256": _sha(r)} for r in foto], markers=[
        {"name": "M1", "x": 1, "y": 2, "z": 3}, {"name": "M2"}], crs="EPSG:6875"
    ).data["acquisition_id"]
    scelte = choices_of(writer._read())
    assert scelte["photos"] == []
    [riga] = scelte["series"]
    assert riga["id"] == acq and riga["name"] == "Serie della US 10 e 11"
    assert riga["count"] == 4
    assert riga["subjects"] == [{"id": "US10", "name": "US 10"}, {"id": "US11", "name": "US 11"}]
    assert (riga["markers"], riga["coords"], riga["crs"]) == (2, 1, "EPSG:6875")
    assert riga["model"] is None and riga["by"] == ORCID


def test_IL_MODELLO_DEL_SERVER_COMPARE_NELLA_RIGA(node):
    """La delta che scrive il server (`build_photogrammetry_delta`): un D7 con
    `dtc_had_input` verso l'acquisizione e `dtc_had_output` verso il modello."""
    from s3dgraphy.photogrammetry.delta import ProducedModel, build_photogrammetry_delta
    from app.writer import choices_of
    writer, registry, _ = node
    raw = _jpeg(b"g" * 30)
    _deposita(registry, raw)
    acq = _chiudi(registry, [{"sha256": _sha(raw)}]).data["acquisition_id"]
    fatto = build_photogrammetry_delta(
        input_resources=[], acquisition=acq, subject="US10", author=ORCID,
        output_model=ProducedModel(checksum="sha256:" + "cd" * 32, name="US 10 modello",
                                   media_type="model/gltf-binary"))
    assert fatto.ok, fatto.message
    writer.apply(GraphDelta(nodes=fatto.delta.nodes, edges=fatto.delta.edges,
                            process=fatto.delta.process, author=ORCID))
    [riga] = choices_of(writer._read())["series"]
    assert riga["model"] == {"id": fatto.model_id, "name": "US 10 modello"}


def test_ALLA_SCRIVANIA_LA_SERIE_E_UNA_RIGA_E_SI_RICOSTRUISCE(served, tmp_path):
    """Alla scrivania (nodo simulato sulla rete): la serie è una riga con
    scatti, US, marker e stato; «Ricostruisci» chiama il nodo, la riga segue il
    lavoro e, a lavoro finito, dice il modello che la stanza ha."""
    from playwright.sync_api import sync_playwright
    from tests.test_la_cache_e_sempre_fresca import _until
    from tests.test_la_porta_di_servizio_si_chiude import _chrome, fake_jwt

    OUT = Path(SCHERMATE) if SCHERMATE else tmp_path
    OUT.mkdir(parents=True, exist_ok=True)
    riga = {"id": "acq-1", "name": "Serie US 10, US 11", "count": 24,
            "subjects": [{"id": "US10", "name": "US 10"}, {"id": "US11", "name": "US 11"}],
            "markers": 2, "coords": 1, "crs": "EPSG:6875", "by": ORCID, "at": "",
            "model": None, "job": None}
    stato = {"letture": 0, "modello": False}
    chieste = []

    def scelte(route):
        r = dict(riga)
        if stato["modello"]:
            r["model"] = {"id": "model-1", "name": "Modello US 10"}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"epochs": [], "activities": [], "photos": [], "targets": [], "series": [r]}))

    def ricostruisci(route):
        chieste.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True, "message": "Ricostruzione avviata da 24 scatti, in coordinate locali: "
                                   "la serie non ha marker.",
            "data": {"job_id": "job-1", "status": "staging"}}))

    def lavoro(route):
        stato["letture"] += 1
        fatto = stato["letture"] >= 3
        if fatto:
            stato["modello"] = True
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"job_id": "job-1", "status": "done" if fatto else "running",
             "progress": 100 if fatto else 40}))

    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block",
                                      viewport={"width": 1366, "height": 900})
        context.add_init_script("window.SF_SERIE_POLL_MS = 300;")
        page = context.new_page()
        page.route("**/v1/room/units", lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({"units": UNITA})))
        page.route("**/v1/room/choices", scelte)
        page.route("**/v1/serie/ricostruisci", ricostruisci)
        page.route("**/v1/serie/ricostruzione/*", lavoro)
        page.goto(served + "?token=" + fake_jwt(ORCID) + "#foto")
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        _until(page, "() => Boolean(document.querySelector('#photos-sec .serie-room'))", timeout=10)
        meta = page.inner_text("#photos-sec .serie-room .serie-meta")
        prima = page.inner_text("#photos-sec .serie-room .serie-state")
        page.screenshot(path=str(OUT / "6-scrivania-una-riga.png"))
        page.click("#photos-sec .serie-build")
        _until(page, "() => (document.querySelector('#photos-sec .serie-state') || {})"
                     ".textContent?.includes('40%')", timeout=5)
        page.screenshot(path=str(OUT / "7-ricostruzione-in-corso.png"))
        _until(page, "() => (document.querySelector('#photos-sec .serie-state') || {})"
                     ".textContent?.includes('Modello US 10')", timeout=8)
        page.screenshot(path=str(OUT / "8-modello-nella-stanza.png"))
        browser.close()
    assert meta == "24 scatti · US 10, US 11 · 2 marker, 1 con coordinate · EPSG:6875"
    assert prima == "Pronta da ricostruire."
    assert chieste == [{"acquisition": "acq-1"}]


def test_LA_FOTOCAMERA_VIENE_DAL_PRIMO_SCATTO_CHE_LA_DICE(node):
    """Misurato sul banco: il primo scatto veniva dalla vista dal vivo del
    browser, senza EXIF, e la serie restava senza fotocamera."""
    import io
    from PIL import Image
    writer, registry, _ = node
    senza = _jpeg(b"v" * 30)
    buf = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = "Apple", "iPhone 15 Pro"
    Image.new("RGB", (8, 8), (120, 80, 40)).save(buf, format="JPEG", exif=exif)
    con = buf.getvalue()
    for raw in (senza, con):
        _deposita(registry, raw)
    acq = _chiudi(registry, [{"sha256": _sha(senza)}, {"sha256": _sha(con)}]).data["acquisition_id"]
    nodi, archi = _vivi(writer)
    [dispositivo] = [e["target"] for e in archi if e["source"] == acq
                     and e["edge_type"] == "dtc_happened_on_device"]
    assert nodi[dispositivo]["node_type"] == "dtc_device"
    assert "iPhone 15 Pro" in nodi[dispositivo]["name"]
