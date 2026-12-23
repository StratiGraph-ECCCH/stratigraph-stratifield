"""Il modello si guarda (MICRO la serie vista dall'iPad, 23 dic 2026, punto 2).

La prova con l'iPad: nella galleria il modello era un riquadro grigio con l'id,
senza anteprima e senza modo di guardarlo. Adesso:

* il nodo dà il glb di un modello della stanza, con una lettura FIRMATA come
  le miniature (`GET /v1/model/{digest}`): solo a chi vede la stanza, solo per
  un digest che la stanza nomina come MODELLO 3D (l'originale di una foto non
  esce da qui), dalla dispensa del nodo o, se non lo ha, dalla stanza;
* un visore glTF leggero, `<model-viewer>` (Apache-2.0), è VENDORIZZATO in
  `web/vendor/model-viewer/`: sul nodo da campo funziona senza internet, e il
  service worker lo mette nella conchiglia come ogni altro file di `web/`;
* anteprima nella sezione «Modelli 3D», vista a tutto schermo, link per
  scaricare il glb.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.contract import GraphDelta, invoke   # noqa: E402
from tests.glb_di_prova import cube_glb   # noqa: E402
from tests.sorgenti import HA_NODE, esegui   # noqa: E402
from tests.test_field_signature import LOCALES   # noqa: E402
from tests.test_le_miniature_dal_nodo import _jpeg   # noqa: E402

ORCID = "0000-0002-1825-0097"
ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
VENDOR = WEB / "vendor" / "model-viewer"


@pytest.fixture
def nodo(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from s3dgraphy.photogrammetry.delta import ProducedModel, build_photogrammetry_delta

    import app.main as M
    from app.assets import InMemoryAssetStore
    from app.miniature import SEEN
    from app.tools import build_registry
    from app.writer import LocalWriter

    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Scavo")
    store = InMemoryAssetStore()
    registry = build_registry(writer, store)
    monkeypatch.setattr(M, "WRITER", writer)
    monkeypatch.setattr(M, "STORE", store)
    monkeypatch.setattr(M, "REGISTRY", registry)
    monkeypatch.setattr(M, "_author", lambda request: ORCID)
    SEEN.forget()
    writer.apply(GraphDelta(nodes=[{"id": "US1", "node_type": "US", "name": "US1",
                                    "data": {}}], author=ORCID))
    foto = invoke(registry.route("attach_photo_to_su"),
                  {"photo": _jpeg(), "us": "US1", "node": "US1"}, ORCID, registry=registry)
    assert foto.ok, foto.message
    glb = cube_glb()
    ref = store.put(glb, "model/gltf-binary")["ref"]
    fatto = build_photogrammetry_delta(
        input_resources=["US1"],
        subject="US1", author=ORCID, at="2026-12-23T17:21:00Z",
        tool={"name": "NodeODM", "version": "3.5.4"},
        output_model=ProducedModel(checksum=ref, name="x · NodeODM model",
                                   media_type="model/gltf-binary"))
    assert fatto.ok, fatto.message
    writer.apply(GraphDelta(nodes=fatto.delta.nodes, edges=fatto.delta.edges,
                            process=fatto.delta.process, author=ORCID))
    return TestClient(M.app), M, writer, store, ref, glb, foto.data["sha256"]


# ── 1 · il nodo dà il glb, firmato ──────────────────────────────────────────

def test_IL_GLB_DI_UN_MODELLO_DELLA_STANZA_SI_LEGGE(nodo):
    client, M, writer, store, ref, glb, _ = nodo
    hexd = ref.split(":", 1)[1]
    r = client.get(f"/v1/model/{hexd}")
    assert r.status_code == 200, r.text
    assert r.content == glb
    assert r.headers["content-type"] == "model/gltf-binary"
    assert "private" in r.headers["cache-control"]
    # il digest è il contenuto: la seconda volta basta l'ETag
    again = client.get(f"/v1/model/{ref}", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304


def test_L_ORIGINALE_DI_UNA_FOTO_NON_ESCE_DA_QUI(nodo):
    client, M, writer, store, ref, glb, foto = nodo
    r = client.get(f"/v1/model/{foto.split(':', 1)[1]}")
    assert r.status_code == 404
    assert "modello" in r.json()["detail"]


def test_UN_DIGEST_CHE_LA_STANZA_NON_NOMINA_NON_SI_LEGGE(nodo):
    client = nodo[0]
    assert client.get(f"/v1/model/{'ab' * 32}").status_code == 404
    assert client.get("/v1/model/non-un-digest").status_code == 400


def test_SE_IL_NODO_NON_HA_I_BYTE_LI_CHIEDE_ALLA_STANZA(nodo, monkeypatch):
    """Il glb lo scrive il server nel suo store: il nodo da campo può non
    averlo. Allora lo legge dalla stanza (`GET /v1/rooms/{id}/asset/{ref}`)
    con la firma di chi guarda."""
    client, M, writer, store, ref, glb, _ = nodo
    store._blobs.pop(ref)
    asked = []
    monkeypatch.setattr(type(writer), "asset_bytes",
                        lambda self, r: asked.append(r) or glb, raising=False)
    r = client.get(f"/v1/model/{ref}")
    assert r.status_code == 200 and r.content == glb
    assert asked == [ref]


def test_SENZA_BYTE_DA_NESSUNA_PARTE_LO_DICE(nodo):
    client, M, writer, store, ref, glb, _ = nodo
    store._blobs.pop(ref)
    r = client.get(f"/v1/model/{ref}")
    assert r.status_code == 404
    assert "byte" in r.json()["detail"]


def test_la_stanza_da_il_glb_con_la_firma_di_chi_guarda():
    """`RoomWriter.asset_bytes`: un GET della risorsa nella stanza, i byte
    così come sono, `None` per un rifiuto o una rete che non risponde."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from app.writer import RoomWriter

    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            seen["path"], seen["auth"] = self.path, self.headers.get("Authorization")
            if self.path.endswith("ab" * 32):
                self.send_response(200)
                self.send_header("Content-Type", "model/gltf-binary")
                self.end_headers()
                self.wfile.write(b"glTF-bytes")
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = RoomWriter.__new__(RoomWriter)
        w.base_url = f"http://127.0.0.1:{srv.server_port}"
        w._token = "t"
        w.timeout = 5
        w.room_id = "scavo cs03"
        assert w.asset_bytes("sha256:" + "ab" * 32) == b"glTF-bytes"
        assert seen["path"] == "/v1/rooms/scavo%20cs03/asset/sha256:" + "ab" * 32
        assert seen["auth"] == "Bearer t"
        assert w.asset_bytes("sha256:" + "cd" * 32) is None
    finally:
        srv.shutdown()


# ── 2 · il visore è nel repo ────────────────────────────────────────────────

def test_IL_VISORE_E_VENDORIZZATO_con_la_sua_licenza():
    bundle = VENDOR / "model-viewer.min.js"
    assert bundle.is_file()
    licenza = (VENDOR / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in licenza and "Version 2.0" in licenza
    leggimi = (VENDOR / "README.md").read_text(encoding="utf-8")
    assert "@google/model-viewer" in leggimi and "4.4.0" in leggimi
    assert "Apache-2.0" in leggimi
    # ciò che il pacchetto porta dentro, con le sue licenze
    assert "three.js" in leggimi and "MIT" in leggimi
    assert "lit" in leggimi and "BSD-3-Clause" in leggimi
    for nome in ("LICENSE.three", "LICENSE.lit", "LICENSE.gainmap-js"):
        assert (VENDOR / nome).is_file(), nome
    # l'impronta scritta è quella del file che c'è
    digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
    assert digest in leggimi


def test_IL_VISORE_E_NELLA_CONCHIGLIA_DEL_SERVICE_WORKER():
    from app.main import _shell_files
    assert "./vendor/model-viewer/model-viewer.min.js" in _shell_files(WEB)


def test_IL_VISORE_SI_CARICA_DAL_NODO_e_non_da_internet():
    src = (WEB / "modelli.js").read_text(encoding="utf-8")
    assert 'import("./vendor/model-viewer/model-viewer.min.js")' in src
    for cdn in ("unpkg", "jsdelivr", "googleapis", "gstatic", "cdn."):
        assert cdn not in src, cdn


# ── 3 · la pagina ───────────────────────────────────────────────────────────

@pytest.mark.skipif(not HA_NODE, reason="node non c'è")
def test_IL_PERCORSO_E_IL_NOME_DEL_FILE():
    got = esegui("""
const m = await import("./web/modelli.js");
console.log(JSON.stringify({
  path: m.modelPath("sha256:" + "ab".repeat(32)), nopath: m.modelPath("x"),
  nome: m.glbName({ name: "96f1 · NodeODM model", series: { name: "Serie US 42" } }),
  solo: m.glbName({ name: "a/b c" }), vuoto: m.glbName({}) }));
""")
    assert got == {"path": "/v1/model/" + "ab" * 32, "nopath": "",
                   "nome": "Serie_US_42.glb", "solo": "a_b_c.glb", "vuoto": "modello.glb"}


def test_LA_SEZIONE_MODELLI_HA_ANTEPRIMA_TUTTO_SCHERMO_E_SCARICA():
    src = (WEB / "scrivania.js").read_text(encoding="utf-8")
    body = src[src.index("function paintModels("):]
    body = body[:body.index("\n  }\n") + 4]
    assert "mountModel(" in body
    mod = (WEB / "modelli.js").read_text(encoding="utf-8")
    assert 'createElement("model-viewer")' in mod
    assert '"models.full"' in mod and '"models.download"' in mod and '"models.close"' in mod
    assert ".download = glbName(" in mod


def test_le_parole_del_visore():
    it, en = LOCALES["it"], LOCALES["en"]
    assert it["models.full"] == "Guarda a tutto schermo"
    assert it["models.download"] == "Scarica il glb"
    assert it["models.close"] == "Chiudi"
    for key in ("models.full", "models.download", "models.close", "models.loading",
                "models.none"):
        assert en.get(key) and it.get(key), key
