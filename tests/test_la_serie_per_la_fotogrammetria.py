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
