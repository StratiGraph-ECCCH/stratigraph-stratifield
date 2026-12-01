"""Lo scatto, la dettatura e la mensola dei timbri (1 dicembre 2026, pomeriggio).

Tre decisioni di E.D., una prova per ciascuna:

1. il «come» è nata una foto si prende dall'EXIF — strumento e istante, in un
   processo di acquisizione d'origine legato alla risorsa; niente posizione;
   senza EXIF niente processo e niente `how`;
2. la dettatura la deposita StratiField — una risorsa, i byte in dispensa, il
   timbro offline, la legatura dopo i byte;
3. la mensola dei timbri si legge da una rotta firmata, e nessuno dei suoi
   gesti sovrascrive un timbro.

Il nodo qui non c'è: la sua porta è quella finta di `test_il_timbro_sul_campo`
(gli status del nodo vero), e le sue regole sono le stesse.
"""

from __future__ import annotations

import datetime
import json
import struct

import pytest

pytest.importorskip("s3dgraphy.stamp", reason="serve s3Dgraphy con il timbro")
jwt = pytest.importorskip("jwt")
pytest.importorskip("cryptography")

from fastapi.testclient import TestClient                      # noqa: E402

from app import main as main_module                            # noqa: E402
from app import timbro                                         # noqa: E402
from app.assets import content_id                              # noqa: E402
from app.auth import OidcSettings, authenticator               # noqa: E402
from app.contract import GraphDelta, ToolRegistry, invoke      # noqa: E402
from app.scrivani import Scrivani                              # noqa: E402
from app.spool import Spool                                    # noqa: E402
from app.tools import (build_registry, is_recording,           # noqa: E402
                       make_attach_photo, make_deposit_dictation)
from app.writer import LocalWriter                             # noqa: E402

from test_il_timbro_sul_campo import (ORCID, PortaDelNodo,     # noqa: E402
                                      StoreSpento, _con_porta, _in_stanza)

ISSUER = "https://keycloak.example/realms/stratigraph"
AUDIENCE = "stratigraph-chatbot"
KID = "k1"


# ═══ una foto con l'EXIF dentro ═════════════════════════════════════════════

def _ifd(entries, start):
    """Un IFD TIFF big-endian che comincia a `start`, coi suoi dati dietro."""
    head = 2 + 12 * len(entries) + 4
    out, data = struct.pack(">H", len(entries)), b""
    for tag, kind, value in entries:
        if kind == 2:
            raw, count = value.encode() + b"\x00", len(value) + 1
        elif kind == 4:
            raw, count = struct.pack(">I", value), 1
        elif kind == 5:
            raw = b"".join(struct.pack(">II", a, b) for a, b in value)
            count = len(value)
        else:
            raw, count = bytes(value), len(value)
        if len(raw) <= 4:
            field = raw.ljust(4, b"\x00")
        else:
            field = struct.pack(">I", start + head + len(data))
            data += raw + (b"\x00" if len(raw) % 2 else b"")
        out += struct.pack(">HHI", tag, kind, count) + field
    return out + struct.pack(">I", 0) + data


def jpeg_con_exif(*, make=None, model=None, software=None, quando=None,
                  offset=None, gps=False, corpo=b"\x00" * 512):
    ifd0 = []
    if make:
        ifd0.append((271, 2, make))
    if model:
        ifd0.append((272, 2, model))
    if software:
        ifd0.append((305, 2, software))
    exif = []
    if quando:
        exif.append((36867, 2, quando))
    if offset:
        exif.append((36881, 2, offset))
    gpsifd = []
    if gps:
        gpsifd = [(1, 2, "N"), (2, 5, [(41, 1), (53, 1), (2, 1)]),
                  (3, 2, "E"), (4, 5, [(12, 1), (29, 1), (1, 1)])]
    pointers = ([(34665, 4, 0)] if exif else []) + ([(34853, 4, 0)] if gpsifd else [])
    size0 = len(_ifd(ifd0 + pointers, 8))
    exif_at = 8 + size0
    exif_b = _ifd(exif, exif_at) if exif else b""
    gps_at = exif_at + len(exif_b)
    real = ([(34665, 4, exif_at)] if exif else []) + \
           ([(34853, 4, gps_at)] if gpsifd else [])
    tiff = (b"MM\x00\x2a\x00\x00\x00\x08" + _ifd(ifd0 + real, 8) + exif_b
            + (_ifd(gpsifd, gps_at) if gpsifd else b""))
    app1 = b"Exif\x00\x00" + tiff
    return (b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1
            + corpo + b"\xff\xd9")


SCATTO = jpeg_con_exif(make="Apple", model="iPhone 15 Pro", software="18.1",
                       quando="2026:12:01 09:14:03", offset="+01:00", gps=True)
WHATSAPP = jpeg_con_exif(software="WhatsApp", corpo=b"\x01" * 512)
NUDA = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + bytes(1024) + b"\xff\xd9"


def test_la_sonda_e_una_foto_vera():
    from app import exif
    letti = exif.read(SCATTO)
    assert letti["Make"] == "Apple" and letti["Model"] == "iPhone 15 Pro"
    assert letti["DateTimeOriginal"] == "2026:12:01 09:14:03"
    assert letti["OffsetTimeOriginal"] == "+01:00"
    assert exif.position(letti) is not None, "la sonda porta una posizione"


def _scatta(reg, foto, us="12"):
    esito = invoke(reg.get("attach_photo_to_su"),
                   {"us": us, "photo": foto, "filename": "f.jpg"}, ORCID,
                   registry=reg)
    assert esito.ok, esito.message
    return esito


# ═══ 1 · lo scatto, dall'EXIF ═══════════════════════════════════════════════

def test_una_foto_con_exif_ha_il_suo_scatto_con_strumento_e_istante(tmp_path):
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    esito = _scatta(reg, SCATTO)
    rid = esito.data["resource_id"]

    scatti = [n for n in esito.delta.nodes if n["node_type"] == "dtc_acquisition"]
    assert len(scatti) == 1
    scatto = scatti[0]
    assert scatto["data"]["dtc_kind"] == "photo"
    # l'istante di scatto, con l'offset, DISTINTO dal created_at editoriale
    assert scatto["data"]["acquisition"] == {"taken_at": "2026-12-01T09:14:03+01:00"}
    assert scatto["data"]["created_at"] != "2026-12-01T09:14:03+01:00"
    assert scatto["data"]["software"] == [{"name": "18.1"}]
    assert scatto["data"]["created_by"] == ORCID          # chi: la persona firmata
    # lo strumento è un NODO, con l'id che deriva s3Dgraphy
    from s3dgraphy.dtc.devices import device_identity
    atteso = device_identity(make="Apple", model="iPhone 15 Pro")["id"]
    apparecchio = next(n for n in esito.delta.nodes if n["node_type"] == "dtc_device")
    assert apparecchio["id"] == atteso
    archi = {(e["source"], e["edge_type"], e["target"]) for e in esito.delta.edges}
    assert (scatto["id"], "dtc_had_output", rid) in archi
    assert (scatto["id"], "dtc_happened_on_device", atteso) in archi

    # il timbro, emesso offline, ora HA un `how`
    stamp = dispensa.timbri.stamp(content_id(SCATTO))
    how = stamp["how"]
    assert how["process_id"] == scatto["id"]
    assert how["dtc_kind"] == "photo"
    assert how["acquisition"]["taken_at"] == "2026-12-01T09:14:03+01:00"
    assert how["acquisition"]["device"]["make"] == "Apple"
    assert how["acquisition"]["device"]["model"] == "iPhone 15 Pro"
    assert how["software"] == [{"name": "18.1"}]
    assert stamp["by"]["operator"]["id"].endswith(ORCID)


def test_la_posizione_resta_fuori_dal_processo_e_dal_timbro(tmp_path):
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    esito = _scatta(reg, SCATTO)
    risorsa = next(n for n in esito.delta.nodes if n["node_type"] == "resource")
    # portata, sì: dov'era
    assert "GPSLatitude" in risorsa["data"]["source_fields"]["exif"]
    scatto = next(n for n in esito.delta.nodes if n["node_type"] == "dtc_acquisition")
    detto = json.dumps(scatto).lower()
    assert "gps" not in detto and "location" not in detto and "lat" not in detto
    stamp = dispensa.timbri.stamp(content_id(SCATTO))
    assert "location" not in stamp["how"]["acquisition"]
    assert "gps" not in json.dumps(stamp).lower()


def test_lo_scatto_entra_nella_stanza_con_le_stesse_operazioni(tmp_path):
    """La stessa delta, cioè le stesse operazioni firmate: nel container locale
    (lo scrivano di stanza è senza rete) ci sono lo scatto e l'apparecchio."""
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    _scatta(reg, SCATTO)
    tipi = {n.get("node_type") for n in writer.fallback.section()["nodes"]}
    assert {"resource", "dtc_acquisition", "dtc_device", "dtc_process"} <= tipi
    # e la coda del ponte le porta tutte (nessuna via a parte)
    in_coda = [op for op in writer.bridge.pending() if op.get("op") == "add_node"]
    assert {op["node"]["node_type"] for op in in_coda} >= {"dtc_acquisition",
                                                           "dtc_device"}


def test_una_foto_senza_exif_non_ha_scatto_ne_how(tmp_path):
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    esito = _scatta(reg, NUDA)
    assert not [n for n in esito.delta.nodes
                if n["node_type"] in ("dtc_acquisition", "dtc_device")]
    stamp = dispensa.timbri.stamp(content_id(NUDA))
    assert "how" not in stamp, "di questo artefatto non so come è nato"


def test_il_solo_software_non_e_uno_scatto(tmp_path):
    """Una foto arrivata per messaggio: l'EXIF dice l'app che l'ha
    riesportata, non la macchina. Nessuno strumento inventato."""
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    esito = _scatta(reg, WHATSAPP)
    assert not [n for n in esito.delta.nodes if n["node_type"] == "dtc_acquisition"]
    assert "how" not in dispensa.timbri.stamp(content_id(WHATSAPP))


def test_un_istante_senza_offset_resta_senza_fuso():
    from app.tools import exif_instant
    assert exif_instant({"DateTimeOriginal": "2021:05:17 18:05:52"}) == \
        "2021-05-17T18:05:52"
    assert exif_instant({"DateTimeOriginal": "0000:00:00 00:00:00"}) is None
    assert exif_instant({"DateTimeOriginal": "2021:05:17 18:05:52",
                         "OffsetTimeOriginal": "+03:00"}) == "2021-05-17T18:05:52+03:00"


def test_il_timbro_con_lo_scatto_torna_un_acquisizione(tmp_path):
    """Il giro completo: riassorbito, il timbro rinasce come acquisizione
    d'origine, con il suo apparecchio (`absorb.py`)."""
    from s3dgraphy.stamp.absorb import stamp_to_graph
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    _scatta(reg, SCATTO)
    frammento = stamp_to_graph(dispensa.timbri.stamp(content_id(SCATTO)))
    tipi = {n.node_type for n in frammento.nodes}
    assert "dtc_acquisition" in tipi and "dtc_device" in tipi


# ═══ 2 · la dettatura, depositata ═══════════════════════════════════════════

AUDIO = b"\x1aE\xdf\xa3\x9fB\x86\x81\x01" + bytes(range(256)) * 4


def _detta(writer, dispensa, **slots):
    tool = make_deposit_dictation(writer, dispensa)
    esito = invoke(tool, {"audio": AUDIO, "filename": "dictation.webm", **slots},
                   ORCID)
    assert esito.ok, esito.message
    return esito


def test_la_dettatura_diventa_una_risorsa_con_i_byte_in_dispensa(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    esito = _detta(writer, dispensa, us="12",
                   recorded_at="2026-12-01T09:20:00+01:00")
    ref = content_id(AUDIO)
    rid = esito.data["resource_id"]
    assert rid.startswith("US12.dictation.")
    assert ordine == []                           # nessuna rete nel gesto
    assert dispensa.waiting() == [ref]            # i byte sono qui
    nodi = {n["id"]: n for n in writer.fallback.section()["nodes"]}
    assert nodi[rid]["node_type"] == "resource"
    assert nodi[rid]["data"]["media_type"] == "audio/webm"
    assert nodi[rid]["data"]["checksum"] == ref
    archi = {(e["source"], e["edge_type"], e["target"])
             for e in writer.fallback.section()["edges"]}
    assert ("US12", "has_linked_resource", rid) in archi
    # il timbro offline: how = la registrazione, con l'ora e chi ha parlato
    stamp = dispensa.timbri.stamp(ref)
    assert stamp["how"]["technique"] == "dettatura"
    assert stamp["how"]["acquisition"]["recorded_at"] == "2026-12-01T09:20:00+01:00"
    assert stamp["by"]["operator"]["id"].endswith(ORCID)
    assert "declared" not in stamp                # nessuna licenza non dichiarata
    assert dispensa.timbri.where(ref)["state"] == timbro.WAITING


def test_la_dettatura_si_lega_dopo_i_byte(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _detta(writer, dispensa, us="12")
    ref = content_id(AUDIO)
    porta = PortaDelNodo(store, ordine)
    _con_porta(porta, writer._cross_the_larder)   # store giù: niente
    assert ordine == []
    store.giu = False
    _con_porta(porta, writer._cross_the_larder)
    assert ordine == [("byte", ref), ("timbro", ref)]
    assert json.loads(porta.legati[ref])["self"]["digest"] == ref


def test_senza_unita_la_dettatura_sta_nella_stanza(tmp_path):
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    esito = _detta(writer, dispensa, us="99")         # la US 99 non c'è
    rid = esito.data["resource_id"]
    assert rid.startswith("stanza.dictation.")
    assert "nella stanza" in esito.message and "99" in esito.message
    archi = [e for e in writer.fallback.section()["edges"]
             if e["edge_type"] == "has_linked_resource" and e["target"] == rid]
    assert archi == []


def test_la_ricevuta_del_modello_viaggia_con_la_risorsa(tmp_path):
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    esito = _detta(writer, dispensa, us="12", model_call="call:abc123")
    nodo = next(n for n in esito.delta.nodes if n["node_type"] == "resource")
    assert nodo["data"]["transformation"] == {"model_call": "call:abc123"}


def test_un_testo_trascritto_non_e_una_registrazione():
    assert is_recording(b"la US 12 copre la US 13", None, None) is False
    assert is_recording(b"la US 12", "text/plain", "x.txt") is False
    assert is_recording(AUDIO, None, "dictation.webm") is True
    assert is_recording(AUDIO, "application/octet-stream", None) is True
    assert is_recording(b"qualunque", "audio/ogg", None) is True


# ═══ la rotta: firmata, con il nodo vero (dispensa, container) ═════════════

@pytest.fixture()
def realm():
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class _Keys:
        def key_for(self, kid):
            return key.public_key()

    prima = (authenticator.settings, authenticator._jwks)
    authenticator.settings = OidcSettings(
        issuer=ISSUER, audience=AUDIENCE,
        jwks_uri=f"{ISSUER}/protocol/openid-connect/certs")
    authenticator._jwks = _Keys()

    def firma(orcid):
        adesso = datetime.datetime.now(datetime.timezone.utc)
        return jwt.encode({"sub": orcid, "iss": ISSUER, "aud": AUDIENCE,
                           "orcid": orcid, "iat": adesso, "jti": "1",
                           "exp": adesso + datetime.timedelta(minutes=15)},
                          key, algorithm="RS256", headers={"kid": KID})
    try:
        yield firma
    finally:
        authenticator.settings, authenticator._jwks = prima


@pytest.fixture()
def nodo(tmp_path, monkeypatch):
    local = LocalWriter(str(tmp_path / "scavo.em.json"), study="Scavo")
    local.apply(GraphDelta(nodes=[{"id": "US12", "node_type": "US",
                                   "name": "US 12"}], edges=[], process=None,
                           author=ORCID))
    dispensa = Spool(tmp_path / "dispensa", remote=StoreSpento([]))
    monkeypatch.setattr(main_module, "LOCAL", local)
    monkeypatch.setattr(main_module, "WRITER", local)
    monkeypatch.setattr(main_module, "LARDER", dispensa)
    monkeypatch.setattr(main_module, "STORE", dispensa)
    monkeypatch.setattr(main_module, "REGISTRY", build_registry(local, dispensa))
    monkeypatch.setattr(main_module, "SCRIVANI", Scrivani(
        local=local, spool=dispensa, trusted={},
        build_registry=lambda w: build_registry(w, dispensa)))
    return local, dispensa


@pytest.fixture()
def client(nodo, realm):
    with TestClient(main_module.app) as c:
        yield c


def test_la_rotta_dell_ascolto_deposita_quello_che_suona(client, realm, nodo):
    """Il passthrough non trascrive l'audio (501, com'era), ma la
    registrazione resta sul nodo e la frase lo dice."""
    local, dispensa = nodo
    risposta = client.post(
        "/v1/listen", headers={"Authorization": "Bearer " + realm(ORCID)},
        files={"audio": ("dictation.webm", AUDIO, "audio/webm")},
        data={"us": "12", "recorded_at": "2026-12-01T09:20:00Z"})
    assert risposta.status_code == 501
    assert "kept on this node" in risposta.json()["detail"]
    assert dispensa.waiting() == [content_id(AUDIO)]
    assert dispensa.timbri.stamp(content_id(AUDIO))["how"]["technique"] == "dettatura"


def test_la_rotta_dell_ascolto_non_deposita_un_testo(client, realm, nodo):
    local, dispensa = nodo
    risposta = client.post(
        "/v1/listen", headers={"Authorization": "Bearer " + realm(ORCID)},
        files={"audio": ("said.txt", "che progetto è questo".encode(), "text/plain")},
        data={"only": "text"})
    assert risposta.status_code == 200
    assert risposta.json()["said"] == "che progetto è questo"
    assert "dictation" not in risposta.json()["data"]
    assert dispensa.waiting() == []


# ═══ 3 · la mensola dei timbri ═══════════════════════════════════════════════

def _mensola_con_tutto(local, dispensa, tmp_path):
    """Quattro timbri in quattro stati, legati da una porta finta: uno in
    attesa (i byte non sono saliti), uno legato, uno in conflitto, uno
    rifiutato."""
    reg = ToolRegistry()
    reg.register(make_attach_photo(local, dispensa))
    foto = {k: jpeg_con_exif(make="Canon", model="EOS 6D",
                             quando=f"2026:12:01 10:0{i}:00",
                             corpo=bytes([i]) * 300)
            for i, k in enumerate(["attesa", "legato", "conflitto", "rifiutato"])}
    for f in foto.values():
        _scatta(reg, f)
    refs = {k: content_id(f) for k, f in foto.items()}
    # la dispensa dello scrivano locale tiene i timbri come `local`: qui li
    # mettiamo «in stanza» com'erano nati da uno scrivano di stanza
    for ref in refs.values():
        voce = dispensa.timbri.where(ref)
        voce.update(room="scavo", server="http://nodo", state=timbro.WAITING,
                    who=ORCID)
        dispensa.timbri._write(dispensa.timbri._where_path(ref), voce)
    loro = json.loads(json.dumps(dispensa.timbri.stamp(refs["conflitto"])))
    loro["how"]["acquisition"]["taken_at"] = "2026-11-30T18:00:00"
    loro["by"]["operator"]["id"] = "https://orcid.org/0000-0003-1111-1112"
    risposte = {refs["legato"]: (200, {"bound": True}),
                refs["conflitto"]: (409, {"detail": "already has a stamp"}),
                refs["rifiutato"]: (422, {"detail": "this stamp speaks for another object"})}
    dispensa.timbri.bind(
        server="http://nodo", room="scavo", who=ORCID,
        post=lambda ref, stamp: risposte[ref], not_yet=[refs["attesa"]],
        theirs=lambda ref: loro)
    return refs, loro


def test_la_mensola_si_legge_solo_con_la_firma(client, realm, nodo):
    assert client.get("/v1/stamps").status_code == 401


def test_la_mensola_elenca_per_stato(client, realm, nodo, tmp_path):
    local, dispensa = nodo
    refs, _ = _mensola_con_tutto(local, dispensa, tmp_path)
    detto = client.get("/v1/stamps",
                       headers={"Authorization": "Bearer " + realm(ORCID)}).json()
    assert detto["available"] is True
    per_ref = {r["ref"]: r for r in detto["rows"]}
    assert per_ref[refs["attesa"]]["state"] == "waiting"
    assert per_ref[refs["legato"]]["state"] == "bound"
    assert per_ref[refs["conflitto"]]["state"] == "conflict"
    assert per_ref[refs["rifiutato"]]["state"] == "refused"
    assert detto["counts"] == {"waiting": 1, "bound": 1, "conflict": 1, "refused": 1}
    # ogni riga dice risorsa, US, data, chi — in fatti, non in JSON
    for row in detto["rows"]:
        assert row["resource_id"].startswith("US12.photo.")
        assert row["who"] == ORCID
        assert row["says"]["instrument"] == "Canon EOS 6D"
        assert row["says"]["taken_at"].startswith("2026-12-01T10:0")
    # perché aspetta: i byte non sono ancora saliti
    assert "bytes" in per_ref[refs["attesa"]]["waits_because"]
    # il rifiutato porta la frase del nodo così com'è
    assert per_ref[refs["rifiutato"]]["said"] == "this stamp speaks for another object"


def test_un_conflitto_mostra_le_due_versioni_e_le_differenze(client, realm, nodo, tmp_path):
    local, dispensa = nodo
    refs, loro = _mensola_con_tutto(local, dispensa, tmp_path)
    detto = client.get("/v1/stamps",
                       headers={"Authorization": "Bearer " + realm(ORCID)}).json()
    riga = next(r for r in detto["rows"] if r["ref"] == refs["conflitto"])
    assert riga["stamp"] == dispensa.timbri.stamp(refs["conflitto"])
    assert riga["theirs"] == loro
    percorsi = {d["path"] for d in riga["differences"]}
    assert percorsi == {"how.acquisition.taken_at", "by.operator.id"}
    assert riga["theirs_says"]["taken_at"] == "2026-11-30T18:00:00"


def test_nessun_gesto_della_mensola_sovrascrive(client, realm, nodo, tmp_path):
    local, dispensa = nodo
    refs, loro = _mensola_con_tutto(local, dispensa, tmp_path)
    ref = refs["conflitto"]
    file_timbro = dispensa.timbri._stamp_path(ref)
    prima = file_timbro.read_bytes()
    h = {"Authorization": "Bearer " + realm(ORCID)}
    hexa = ref.split(":")[1]

    # «lascia com'è»: resta conflitto, si ricorda chi l'ha visto
    lascia = client.post(f"/v1/stamps/{hexa}/leave", headers=h)
    assert lascia.status_code == 200, lascia.text
    voce = dispensa.timbri.where(ref)
    assert voce["state"] == "conflict" and voce["left_as_is"]["by"] == ORCID
    assert file_timbro.read_bytes() == prima

    # «riprova»: lo STESSO timbro torna in attesa; il nodo dice di nuovo 409
    riprova = client.post(f"/v1/stamps/{hexa}/retry", headers=h)
    assert riprova.status_code == 200, riprova.text
    assert dispensa.timbri.where(ref)["state"] == "waiting"
    mandati = []

    def porta(r, stamp):
        if r == ref:
            mandati.append(stamp)
        return 409, {"detail": "already has a stamp"}
    dispensa.timbri.bind(server="http://nodo", room="scavo", who=ORCID,
                         post=porta, theirs=lambda r: loro,
                         not_yet=[refs["attesa"]])
    assert mandati == [json.loads(prima)], "si rimanda quello di qui, uguale"
    assert dispensa.timbri.where(ref)["state"] == "conflict"
    assert file_timbro.read_bytes() == prima
    # e niente nella mensola ha toccato quello del nodo
    assert dispensa.timbri.where(ref)["theirs"] == loro

    # i gesti di un conflitto non valgono per altri stati
    assert client.post(f"/v1/stamps/{refs['rifiutato'].split(':')[1]}/retry",
                       headers=h).status_code == 409
    assert client.post("/v1/stamps/" + "0" * 64 + "/leave",
                       headers=h).status_code == 404


def test_la_mensola_dice_chi_non_e_firmato_qui(nodo, tmp_path):
    local, dispensa = nodo
    refs, _ = _mensola_con_tutto(local, dispensa, tmp_path)
    righe = dispensa.timbri.shelf(bytes_waiting=[], signed_here=lambda e: False)
    attesa = next(r for r in righe if r["ref"] == refs["attesa"])
    assert "not_signed_here" in attesa["waits_because"]


# ═══ la pagina: il modello della mensola, interrogato da node ════════════════

from tests.sorgenti import HA_NODE, esegui                            # noqa: E402

_node = pytest.mark.skipif(not HA_NODE, reason="serve node")


@_node
def test_la_mensola_mette_prima_cio_che_chiede_una_persona():
    detto = esegui("""
const m = await import("./web/mensola.js");
const rows = [{state: "bound", ref: "a"}, {state: "waiting", ref: "b"},
              {state: "conflict", ref: "c"}, {state: "refused", ref: "d"},
              {state: "conflict", ref: "e", left_as_is: {by: "x"}}];
const model = m.shelfModel({available: true, rows});
console.log(JSON.stringify({order: model.groups.map(g => g.state), needs: model.needs,
                            total: model.total}));
""")
    assert detto["order"] == ["conflict", "refused", "waiting", "bound"]
    assert detto["needs"] == 2, "un conflitto già lasciato com'è non chiede più"
    assert detto["total"] == 5


@_node
def test_i_fatti_si_dicono_anche_quando_mancano_e_le_differenze_si_segnano():
    detto = esegui("""
const m = await import("./web/mensola.js");
const nudo = m.factsOf({has_how: false, who: "https://orcid.org/0000-0002-1825-0097"});
const scatto = m.factsOf({has_how: true, instrument: "Canon EOS 6D",
                          taken_at: "2026-12-01T10:00:00", who: "x", at: "y"},
                         [{path: "how.acquisition.taken_at"}, {path: "by.operator.id"}]);
console.log(JSON.stringify({
  nudo: nudo.map(f => [f.key, f.value, f.missing || ""]),
  differs: scatto.filter(f => f.differs).map(f => f.key),
  licenza: scatto.find(f => f.key === "license"),
  short: m.shortId("https://orcid.org/0000-0002-1825-0097"),
  unit: [m.unitOf("US12.photo.abc"), m.unitOf("stanza.dictation.abc")],
  kind: [m.kindOf("US12.photo.abc"), m.kindOf("stanza.dictation.abc")],
}));
""")
    assert detto["nudo"][0] == ["how", "", "stamps.f.how.none"], "«non so com'è nata»"
    assert detto["differs"] == ["taken_at", "who"]
    assert detto["licenza"]["value"] == "" and \
        detto["licenza"]["missing"] == "stamps.f.license.none"
    assert detto["short"] == "0000-0002-1825-0097"
    assert detto["unit"] == [{"us": "12", "room": False}, {"us": "", "room": True}]
    assert detto["kind"] == ["photo", "dictation"]


@_node
def test_la_riga_della_consegna():
    detto = esegui("""
const m = await import("./web/mensola.js");
const t = (k, v) => k + JSON.stringify(v || {});
console.log(JSON.stringify([
  m.deliverLine({available: true, rows: []}, t),
  m.deliverLine({available: true, rows: [{state: "waiting"}, {state: "bound"}]}, t),
  m.deliverLine({available: true, rows: [{state: "waiting"}, {state: "conflict"}]}, t),
]));
""")
    assert detto[0] is None
    assert detto[1] == 'stamps.line{"w":1,"n":2}'
    assert detto[2] == 'stamps.line.needs{"n":1,"w":1}'
