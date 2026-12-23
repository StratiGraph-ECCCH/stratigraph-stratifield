"""Le miniature delle foto già consegnate (MICRO i residui della prova in
Chrome, 23 dic 2026, punto 2).

La prova in Chrome: la galleria disegnava una casella grigia «JPG» per ogni
foto già consegnata, perché l'app non chiedeva mai i byte al nodo. Adesso il
nodo dà una miniatura firmata, per digest, a chi vede la stanza che la nomina.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.contract import GraphDelta, invoke   # noqa: E402
from app.writer import LocalWriter, RoomRefused  # noqa: E402

ORCID = "0000-0002-1825-0097"
WEB = Path(__file__).resolve().parent.parent / "web"


def _jpeg(w=1600, h=1200) -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (w, h), (180, 120, 60)).save(out, format="JPEG", quality=95)
    return out.getvalue()


@pytest.fixture
def nodo(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as M
    from app.assets import InMemoryAssetStore
    from app.miniature import SEEN
    from app.tools import build_registry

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
    foto = _jpeg()
    esito = invoke(registry.route("attach_photo_to_su"),
                   {"photo": foto, "us": "US1", "node": "US1"}, ORCID, registry=registry)
    assert esito.ok, esito.message
    return TestClient(M.app), M, writer, store, esito.data["sha256"], foto


def test_LA_MINIATURA_DI_UNA_FOTO_DELLA_STANZA_E_PICCOLA_e_si_tiene(nodo):
    from PIL import Image
    client, M, writer, store, ref, foto = nodo
    hexd = ref.split(":", 1)[1]
    r = client.get(f"/v1/photo/{hexd}/thumb")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "image/jpeg"
    assert len(r.content) < len(foto)
    with Image.open(io.BytesIO(r.content)) as img:
        assert max(img.size) == 320
    assert "max-age" in r.headers["cache-control"] and "private" in r.headers["cache-control"]
    #: il digest è il contenuto: la seconda volta basta l'ETag
    again = client.get(f"/v1/photo/{ref}/thumb", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304
    #: il lato si può chiedere, entro un tetto
    big = client.get(f"/v1/photo/{hexd}/thumb?size=5000")
    with Image.open(io.BytesIO(big.content)) as img:
        assert max(img.size) == 640


def test_UN_DIGEST_CHE_LA_STANZA_NON_NOMINA_NON_SI_VEDE(nodo):
    client, M, writer, store, ref, foto = nodo
    #: i byte sono nello store, ma nessun nodo della stanza li nomina
    altro = store.put(_jpeg(300, 200), "image/jpeg")["ref"]
    r = client.get(f"/v1/photo/{altro.split(':', 1)[1]}/thumb")
    assert r.status_code == 404
    assert client.get("/v1/photo/non-un-digest/thumb").status_code == 400


def test_UNA_FOTO_RITIRATA_NON_HA_PIU_MINIATURA(nodo):
    client, M, writer, store, ref, foto = nodo
    from app.miniature import SEEN
    esito = invoke(M.REGISTRY.get("retract_photo"), {"sha256": ref}, ORCID, registry=M.REGISTRY)
    assert esito.ok, esito.message
    SEEN.forget()
    assert client.get(f"/v1/photo/{ref.split(':', 1)[1]}/thumb").status_code == 404


def test_CHI_NON_VEDE_LA_STANZA_NON_VEDE_LA_MINIATURA(nodo, monkeypatch):
    client, M, writer, store, ref, foto = nodo

    class Chiusa:
        def section(self):
            raise RoomRefused("non sei membro di questa stanza")

    monkeypatch.setattr(M, "_scope", lambda request: M.Scope(
        who="0000-0001-5109-3700", writer=Chiusa(), registry=M.REGISTRY,
        server="https://altrove", room="podere"))
    r = client.get(f"/v1/photo/{ref.split(':', 1)[1]}/thumb")
    assert r.status_code == 403
    assert "membro" in r.json()["detail"]


def test_LA_ROTTA_E_FIRMATA():
    from app import main
    rotte = [r for r in main.v1.routes if str(getattr(r, "path", "")).endswith("/thumb")]
    assert rotte, "la miniatura sta sotto /v1, con AuthDependency"
    public = Path(main.__file__).read_text()
    assert '@public.get("/v1/photo' not in public


def test_UN_FILE_CHE_NON_E_UN_IMMAGINE_NON_HA_MINIATURA():
    from app.miniature import Thumbnails, make_thumbnail
    assert make_thumbnail(b"non sono una foto") is None
    cache = Thumbnails(limit=10)
    assert cache.get("0" * 64, 320, lambda ref: None) is None


def test_LE_TRE_VISTE_CHIEDONO_LA_MINIATURA_AL_NODO():
    """La striscia del telefono (le arrivate), la sezione Foto alla scrivania e
    il pannello di «altro numero» la mettono al posto della casella."""
    foto = (WEB / "photos.js").read_text()
    scrivania = (WEB / "scrivania.js").read_text()
    assert "/v1/photo/${hex}/thumb" in foto
    assert "fillThumb(cieca, seam, g.sha256" in foto            # le arrivate
    assert "fillThumb(vista, seam, voce.sha256" in foto         # «altro numero»
    assert "fillThumb(formato, SG(), p.sha256" in scrivania     # la scrivania
