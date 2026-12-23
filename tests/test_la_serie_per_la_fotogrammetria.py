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
