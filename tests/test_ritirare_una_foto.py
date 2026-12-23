"""Ritirare una foto mandata per errore (MICRO 23 dic 2026, punto 2).

E.D., 22 dicembre 2026: serve un modo per cancellare una foto mandata per
errore, anche quando il nodo l'ha già tenuta. Lo schema è quello del server
per la conversazione (`stratigraph-server/app/conversation.py::retract_ops`):
prima si svuotano i campi, poi `remove_node` — il solo `remove_node` lascia il
contenuto nello snapshot. La DTC registra il ritiro; i byte escono dallo store
solo se nessun altro riferimento li nomina.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assets import DirectoryAssetStore, InMemoryAssetStore  # noqa: E402
from app.contract import GraphDelta, invoke                     # noqa: E402
from app.foto import MAY_ANY                                    # noqa: E402
from app.tools import build_registry                            # noqa: E402
from app.writer import LocalWriter, choices_of                  # noqa: E402

ORCID = "0000-0002-1825-0097"
ALTRO = "0000-0001-5109-3700"

#: un JPEG con l'EXIF dello strumento: lo scatto nasce, e deve uscire anche lui
JPEG = bytes.fromhex("ffd8ffe1") + b"\x00\x10Exif\x00\x00" + b"\x00" * 8 + b"\xff\xd9"


@pytest.fixture()
def node(tmp_path):
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    store = InMemoryAssetStore()
    registry = build_registry(writer, store)
    writer.apply(GraphDelta(nodes=[
        {"id": "US10", "node_type": "US", "name": "US 10", "data": {}},
        {"id": "doc-1", "node_type": "document", "name": "Pianta 3", "data": {}}],
        author=ORCID))
    return writer, store, registry


def _manda(registry, foto=b"\xff\xd8una foto\xff\xd9", dove="US10", chi=ORCID):
    esito = invoke(registry.route("attach_photo_to_su"),
                   {"photo": foto, "us": dove, "node": dove}, chi, registry=registry)
    assert esito.ok, esito.message
    return esito


def _ritira(registry, chi=ORCID, **slots):
    return invoke(registry.get("retract_photo"), slots, chi, registry=registry)


def _vivi(writer):
    from s3dgraphy.crdt import is_removed

    from app.foto import edge_gone
    sezione = writer.section()
    return ({n["id"]: n for n in sezione["nodes"] if not is_removed(n)},
            [e for e in sezione["edges"] if not edge_gone(e)])


def test_LA_FOTO_ESCE_DALLA_STANZA_IN_DUE_ATTI_e_dallo_store(node):
    writer, store, registry = node
    mandata = _manda(registry)
    rid, ref = mandata.data["resource_id"], mandata.data["sha256"]
    assert store.get(ref) is not None
    esito = _ritira(registry, sha256=ref)
    assert esito.ok, esito.message
    assert esito.message == "Foto ritirata: è uscita dalla stanza e dallo store."
    vivi, archi = _vivi(writer)
    assert rid not in vivi
    assert not [e for e in archi if rid in (e.get("source"), e.get("target"))]
    #: il PRIMO atto: il contenuto non resta nello snapshot sotto il tombstone
    morto = next(n for n in writer.section()["nodes"] if n["id"] == rid)
    assert not morto.get("name") and not (morto.get("data") or {}).get("url")
    assert not (morto.get("data") or {}).get("checksum")
    #: i byte: nessun altro li nominava
    assert store.get(ref) is None
    #: …e la foto non è più fra quelle della stanza (sezione Foto, scheda)
    assert choices_of(writer._read())["photos"] == []


def test_LA_DTC_REGISTRA_IL_RITIRO(node):
    writer, store, registry = node
    mandata = _manda(registry)
    esito = _ritira(registry, node_id=mandata.data["resource_id"])
    vivi, _ = _vivi(writer)
    d7 = vivi[esito.data["record"]]
    assert d7["node_type"] == "dtc_process" and d7["name"] == "retract_photo"
    fatto = d7["data"]["retracted"]
    assert fatto["by"] == ORCID and fatto["at"]
    assert fatto["sha256"] == mandata.data["sha256"]
    assert fatto["resources"] == [mandata.data["resource_id"]]
    assert fatto["on"] == ["US10"] and fatto["bytes"] == "removed"
    #: il D7 del collegamento resta: è la traccia che la foto è stata caricata
    assert any(n.get("name") == "attach_photo_to_su" for n in vivi.values())


def test_I_BYTE_RESTANO_SE_UN_ALTRA_RISORSA_LI_NOMINA(node):
    writer, store, registry = node
    una = _manda(registry, dove="US10")
    _manda(registry, dove="doc-1")              # gli stessi byte, su un documento
    esito = _ritira(registry, node_id=una.data["resource_id"])
    assert esito.ok
    assert esito.data["bytes"] == "kept"
    assert "nella stanza" in esito.message
    assert store.get(una.data["sha256"]) is not None
    vivi, _ = _vivi(writer)
    assert una.data["resource_id"] not in vivi
    assert len(choices_of(writer._read())["photos"]) == 1


def test_LO_SCATTO_ESCE_CON_LA_FOTO_e_l_apparecchio_resta(node, monkeypatch):
    from app import tools
    writer, store, registry = node
    monkeypatch.setattr(tools.exif, "read", lambda raw: {
        "Make": "Apple", "Model": "iPhone 15 Pro", "DateTimeOriginal": "2026:12:22 10:00:00"})
    mandata = _manda(registry)
    vivi, _ = _vivi(writer)
    scatti = [i for i, n in vivi.items() if n["node_type"] == "dtc_acquisition"]
    apparecchi = [i for i, n in vivi.items() if n["node_type"] == "dtc_device"]
    assert scatti and apparecchi
    _ritira(registry, sha256=mandata.data["sha256"])
    vivi, archi = _vivi(writer)
    assert not [i for i in scatti if i in vivi]
    assert all(i in vivi for i in apparecchi)
    assert not [e for e in archi if e.get("source") in scatti]


def test_RITIRA_CHI_L_HA_MANDATA_o_chi_ha_il_ruolo(node):
    writer, store, registry = node
    mandata = _manda(registry, chi=ORCID)
    no = _ritira(registry, chi=ALTRO, sha256=mandata.data["sha256"])
    assert no.ok is False and no.data["reason"] == "not-yours"
    assert mandata.data["resource_id"] in _vivi(writer)[0]
    segno = MAY_ANY.set(True)
    try:
        si = _ritira(registry, chi=ALTRO, sha256=mandata.data["sha256"])
    finally:
        MAY_ANY.reset(segno)
    assert si.ok, si.message


def test_UNA_FOTO_VERIFICATA_CHIEDE_UNA_CONFERMA_IN_PIU(node):
    writer, store, registry = node
    mandata = _manda(registry)
    rid = mandata.data["resource_id"]
    writer.update(rid, {"data.validated_by": ALTRO}, author=ALTRO)
    prima = _ritira(registry, sha256=mandata.data["sha256"])
    assert prima.ok is False
    assert prima.data["reason"] == "verified" and prima.data["needs_confirm"]
    assert "già stata verificata" in prima.message and ALTRO in prima.message
    assert rid in _vivi(writer)[0]
    poi = _ritira(registry, sha256=mandata.data["sha256"], confirm=True)
    assert poi.ok, poi.message
    assert rid not in _vivi(writer)[0]


def test_UNA_FOTO_CHE_NON_C_E_SI_DICE(node):
    _, _, registry = node
    esito = _ritira(registry, sha256="sha256:" + "0" * 64)
    assert esito.ok is False and esito.data["reason"] == "not-found"


def test_GLI_STORE_SANNO_TOGLIERE_I_BYTE(tmp_path):
    from app.spool import Spool
    for store in (InMemoryAssetStore(), DirectoryAssetStore(tmp_path / "d")):
        ref = store.put(b"abc", "image/jpeg")["ref"]
        assert store.delete(ref) is True and store.get(ref) is None
        assert store.delete(ref) is False
    #: la dispensa: i byte in fila escono dalla fila, e non fermano la consegna
    lassu = InMemoryAssetStore()
    spool = Spool(tmp_path / "spool", remote=lassu)
    ref = spool.put(b"in fila", "image/jpeg")["ref"]
    assert ref in spool.waiting()
    detto = spool.delete(ref)
    assert detto["queued"] is True and ref not in spool.waiting()
    assert spool.get(ref) is None
    #: …e quelli già saliti escono anche da lassù
    ref2 = spool.put(b"salita", "image/jpeg")["ref"]
    spool.deliver()
    assert lassu.get(ref2) is not None
    assert spool.delete(ref2)["remote"] is True and lassu.get(ref2) is None


def test_LA_ROTTA_E_FIRMATA_e_dice_chi_puo_ritirare(tmp_path, monkeypatch):
    from app import main
    assert any(str(getattr(r, "path", "")).endswith("/photo/retract") for r in main.v1.routes)
    public = Path(main.__file__).read_text()
    assert '@public.post("/photo/retract"' not in public
    assert '@v1.post("/photo/retract"' in public


def test_LA_COPIA_NEL_CONTENITORE_LOCALE_E_LA_STESSA_FOTO(tmp_path, monkeypatch):
    """Misurato sul banco del 23 dicembre: in campo (scritture a raffiche) il
    nodo tiene nel suo contenitore una COPIA della risorsa, con lo stesso id.
    Non è un altro riferimento — i byte escono — ed esce anche lei: tornando
    al contenitore la foto non ricompare."""
    from app import main
    locale = LocalWriter(str(tmp_path / "locale.em.json"), study="Nodo")
    monkeypatch.setattr(main, "LOCAL", locale)
    stanza = LocalWriter(str(tmp_path / "stanza.em.json"), study="Stanza")
    store = InMemoryAssetStore()
    reg_stanza = build_registry(stanza, store)
    reg_locale = build_registry(locale, store)
    unita = {"id": "US10", "node_type": "US", "name": "US 10", "data": {}}
    for w in (stanza, locale):
        w.apply(GraphDelta(nodes=[dict(unita)], author=ORCID))
    mandata = _manda(reg_stanza)
    _manda(reg_locale)                       # la copia del ripiego, stesso id
    scope = main.Scope(who=ORCID, writer=stanza, registry=reg_stanza)
    esito, _ = main.retract_for(scope, main.RetractIn(sha256=mandata.data["sha256"]))
    assert esito.ok, esito.message
    assert esito.data["bytes"] == "removed", esito.message
    assert store.get(mandata.data["sha256"]) is None
    assert mandata.data["resource_id"] not in _vivi(locale)[0]
    assert choices_of(locale._read())["photos"] == []


def test_UN_ALTRO_RIFERIMENTO_NEL_CONTENITORE_LOCALE_TIENE_I_BYTE(tmp_path, monkeypatch):
    from app import main
    locale = LocalWriter(str(tmp_path / "locale.em.json"), study="Nodo")
    monkeypatch.setattr(main, "LOCAL", locale)
    stanza = LocalWriter(str(tmp_path / "stanza.em.json"), study="Stanza")
    store = InMemoryAssetStore()
    reg_stanza = build_registry(stanza, store)
    reg_locale = build_registry(locale, store)
    stanza.apply(GraphDelta(nodes=[{"id": "US10", "node_type": "US", "name": "US 10",
                                    "data": {}}], author=ORCID))
    locale.apply(GraphDelta(nodes=[{"id": "doc-9", "node_type": "document", "name": "Pianta 9",
                                    "data": {}}], author=ORCID))
    mandata = _manda(reg_stanza)
    _manda(reg_locale, dove="doc-9")         # gli stessi byte, su un altro nodo
    scope = main.Scope(who=ORCID, writer=stanza, registry=reg_stanza)
    esito, _ = main.retract_for(scope, main.RetractIn(sha256=mandata.data["sha256"]))
    assert esito.ok and esito.data["bytes"] == "kept"
    assert "contenitore locale" in esito.message
    assert store.get(mandata.data["sha256"]) is not None


# ── MICRO i residui della prova in Chrome (23 dic 2026), punto 1 ────────────
#
# La prova in Chrome ha visto `US1 —has_linked_resource→ US1.photo.3e…` ancora
# nel grafo dopo il ritiro. Il registro di Podere Sette (dev-stack, seq 8)
# dice che il `remove_edge` è partito per PRIMO ed è stato applicato: l'arco
# porta il suo tombstone (`attributes.removed`), come ogni rimozione CRDT. Qui
# si fissa l'ordine, e che dopo il ritiro nessun arco VIVO nomina la risorsa,
# nella stanza e nel contenitore locale; e che le letture di questo nodo non
# prendono un arco tolto per un collegamento.

def test_IL_RITIRO_TOGLIE_PRIMA_GLI_ARCHI_poi_i_campi_poi_il_nodo(node):
    from app.foto import plan_retract
    writer, store, registry = node
    mandata = _manda(registry)
    rid = mandata.data["resource_id"]
    piano = plan_retract(writer.section(), node_id=rid)
    verbi = [op["op"] for op in piano["ops"]]
    archi = [i for i, v in enumerate(verbi) if v == "remove_edge"]
    campi = [i for i, v in enumerate(verbi) if v == "update_field"]
    nodi = [i for i, v in enumerate(verbi) if v == "remove_node"]
    assert archi and campi and nodi
    assert max(archi) < min(campi) and max(campi) < min(nodi)
    tolti = {(op["source"], op["target"]) for op in piano["ops"] if op["op"] == "remove_edge"}
    assert ("US10", rid) in tolti


def test_DOPO_IL_RITIRO_NESSUN_ARCO_VIVO_NOMINA_LA_RISORSA(tmp_path, monkeypatch):
    from s3dgraphy.crdt import live_edges

    from app import main
    locale = LocalWriter(str(tmp_path / "locale.em.json"), study="Nodo")
    monkeypatch.setattr(main, "LOCAL", locale)
    stanza = LocalWriter(str(tmp_path / "stanza.em.json"), study="Stanza")
    store = InMemoryAssetStore()
    reg_stanza, reg_locale = build_registry(stanza, store), build_registry(locale, store)
    for w in (stanza, locale):
        w.apply(GraphDelta(nodes=[{"id": "US1", "node_type": "US", "name": "US1",
                                   "data": {}}], author=ORCID))
    mandata = _manda(reg_stanza, dove="US1")
    _manda(reg_locale, dove="US1")
    rid = mandata.data["resource_id"]
    scope = main.Scope(who=ORCID, writer=stanza, registry=reg_stanza)
    esito, _ = main.retract_for(scope, main.RetractIn(sha256=mandata.data["sha256"]))
    assert esito.ok, esito.message
    for w in (stanza, locale):
        vivi = live_edges(w.section())
        assert not [e for e in vivi if rid in (e.get("source"), e.get("target"))], w.path
        #: l'arco tolto c'è ancora, col suo tombstone: è la forma della rimozione
        tolto = [e for e in w.section()["edges"] if e.get("target") == rid]
        assert tolto and all((e.get("attributes") or {}).get("removed") for e in tolto)


def test_UN_ARCO_TOLTO_NON_DICE_DOVE_STA_LA_FOTO(node):
    """Una foto spostata da US10 al documento: l'arco vecchio resta col suo
    tombstone e la sezione Foto non deve leggerlo per «dove sta»."""
    from app.writer import _op_now
    writer, store, registry = node
    mandata = _manda(registry, dove="US10")
    rid = mandata.data["resource_id"]
    writer.send([{"op": "remove_edge", "source": "US10", "edge_type": "has_linked_resource",
                  "target": rid, "ts": _op_now()},
                 {"op": "add_edge", "source": "doc-1", "edge_type": "has_linked_resource",
                  "target": rid, "ts": _op_now()}], author=ORCID)
    foto = choices_of(writer._read())["photos"]
    assert [(f["id"], f["unit"], f["unit_name"]) for f in foto] == [(rid, "doc-1", "Pianta 3")]
