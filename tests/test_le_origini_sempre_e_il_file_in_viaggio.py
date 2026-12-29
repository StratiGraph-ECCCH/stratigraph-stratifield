"""LE ORIGINI SEMPRE E IL FILE IN VIAGGIO (MICRO 27 dicembre 2026, lanciato da
E.D. il 27; s3Dgraphy 1.6.0.dev247, StratiGraph Server 1.6.0.dev181).

A · La collocazione porta sempre le sue origini. Quando StratiField scrive un
    `RegistrationTransformNode` scrive l'origine di tutte e quattro le
    componenti (scala, messa in piano, orientamento, posizione: `control`,
    `prior` col sensore, `arbitrary`). Se non le sa, non la scrive: il modello
    resta un documento. L'unica via di scrittura dell'app è `import_scan`
    (la fotogrammetria la scrive il server, i GCP sul campo scrivono un
    GCPSet): qui la si prova da ogni lato — nuova, a metà, come ritiro, con
    una «prior» senza sensore, e la guardia sulla delta.

B · Il file in viaggio. Su un 404 con `state: "in_transit"` (o
    `X-EM-State: in_transit`) il nodo lo ridice alla pagina, e la pagina
    mostra un segno d'attesa con «In arrivo da {home.node}» invece del file
    mancante. Il 404 di sempre resta il file mancante. Risposte del server
    finte.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import sorgenti                                                  # noqa: E402
from app.contract import GraphDelta                              # noqa: E402
from tests.test_l_import_chiede_la_carta_d_identita import (     # noqa: E402
    FATTO_DA, _importa, _scaniverse)
from tests.test_la_serie_per_la_fotogrammetria import _vivi, node  # noqa: E402,F401
from tests.test_la_porta_di_servizio_si_chiude import served  # noqa: E402,F401

REPO = pathlib.Path(__file__).resolve().parent.parent
WEB = REPO / "web"
needs_node = pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")
TUTTE = ("scale", "levelling", "orientation", "position")
LIDAR = {"made_by": FATTO_DA, "tool": "phone_lidar",
         "placement": {"scale": "prior:lidar", "levelling": "prior:imu_gravity",
                       "orientation": "prior:compass", "position": "prior:gnss"}}
SCHERMATE = os.environ.get("SF_SCHERMATE", "")

IN_VIAGGIO = {
    "detail": "sha256:… is on its way, not lost: whatever the prose says, it is not read",
    "state": "in_transit", "room": "scavo-2027",
    "home": {"node": "pi-campo", "room": "podere-sette", "since": "2026-12-27T03:51:12Z"}}


def _regs(writer, model_id):
    nodi, archi = _vivi(writer)
    ids = {e["target"] for e in archi if e["source"] == model_id
           and e["edge_type"] == "has_registration_transform"}
    return {i: nodi[i] for i in ids if i in nodi}


# ── A · 1 · la regola, pura ─────────────────────────────────────────────────

def test_LE_COMPONENTI_SENZA_ORIGINE_COMPLETA():
    from app.collocazione import missing, without_origins
    tutte = {c: {"origin": "arbitrary"} for c in TUTTE}
    assert missing(tutte) == []
    assert missing({**tutte, "scale": {"origin": "prior", "sensor": "lidar"}}) == []
    assert missing({**tutte, "position": {"origin": "control"}}) == []
    # «non so», una «prior» senza sensore, un'origine che non esiste
    assert missing({**tutte, "levelling": {}}) == ["levelling"]
    assert missing({**tutte, "scale": {"origin": "prior"}}) == ["scale"]
    assert missing({**tutte, "orientation": {"origin": "measured"}}) == ["orientation"]
    assert missing({}) == list(TUTTE)
    nodo = {"id": "r1", "node_type": "registration_transform",
            "data": {"scale_origin": "prior", "scale_sensor": "lidar",
                     "levelling_origin": "arbitrary", "orientation_origin": "arbitrary"}}
    assert without_origins([nodo]) == [{"id": "r1", "missing": ["position"]}]
    nodo["data"]["position_origin"] = "arbitrary"
    assert without_origins([nodo, {"id": "US1", "node_type": "US"}]) == []


# ── A · 2 · ogni via di scrittura ───────────────────────────────────────────

def test_QUATTRO_ORIGINI_DETTE_LA_COLLOCAZIONE_SI_SCRIVE(node):
    writer, registry, _ = node
    esito = _importa(registry, _scaniverse(), LIDAR)
    assert esito.ok, esito.message
    [reg] = _regs(writer, esito.data["model_id"]).values()
    for c in TUTTE:
        assert reg["data"][f"{c}_origin"] == "prior"
        assert reg["data"][f"{c}_sensor"]
    assert esito.data["placement_unwritten"] == []
    # il giudice di s3Dgraphy: quattro misurate, collocato
    assert esito.data["admission"]["verdict"] == "admitted"
    assert esito.data["admission"]["placement"] == "placed"


def test_UNA_COLLOCAZIONE_DETTA_A_META_NON_SI_SCRIVE(node):
    """Tre misurate e la posizione «non so»: prima si scriveva una
    registrazione con tre origini, che lo Spazio di EMStudio rifiuta e
    nasconde. Ora niente collocazione: il modello resta un documento."""
    writer, registry, _ = node
    carta = {**LIDAR, "placement": {**LIDAR["placement"], "position": "unknown"}}
    esito = _importa(registry, _scaniverse(), carta)
    assert esito.ok, esito.message
    mid = esito.data["model_id"]
    assert esito.data["transform_id"] is None
    assert _regs(writer, mid) == {}
    assert esito.data["placement_unwritten"] == ["position"]
    assert esito.data["placement_said"]["scale"] == {"origin": "prior", "sensor": "lidar"}
    assert "non è scritta" in esito.message and "posizione" in esito.message
    assert "resta un documento" in esito.message
    # il modello c'è, con la sua carta
    nodi, _ = _vivi(writer)
    assert nodi[mid]["data"]["resource_type"] == "3d_model"


def test_UNA_MISURA_SENZA_SENSORE_NON_E_UN_ORIGINE(node):
    writer, registry, _ = node
    carta = {**LIDAR, "placement": {**LIDAR["placement"], "scale": {"origin": "prior"}}}
    esito = _importa(registry, _scaniverse(), carta)
    assert esito.ok, esito.message
    assert esito.data["transform_id"] is None
    assert esito.data["placement_unwritten"] == ["scale"]
    assert _regs(writer, esito.data["model_id"]) == {}


@pytest.mark.parametrize("dopo", ["unknown", "mezza"])
def test_UN_NON_SO_NON_RITIRA_LA_COLLOCAZIONE_IN_VIGORE(node, dopo):
    """Il ritiro è una registrazione nuova: anche lei con le sue quattro
    origini. Con un «non so» (tutte, o una sola fra le arbitrarie) non si
    ritira niente — la collocazione misurata resta in vigore, e lo si dice.
    Ritirare vuol dire dirle tutte e quattro arbitrarie."""
    writer, registry, _ = node
    raw = _scaniverse()
    prima = _importa(registry, raw, LIDAR)
    assert prima.ok and prima.data["transform_id"]
    time.sleep(1.1)
    detta = ({c: "unknown" for c in TUTTE} if dopo == "unknown"
             else {"scale": "arbitrary", "levelling": "arbitrary",
                   "orientation": "arbitrary", "position": "unknown"})
    poi = _importa(registry, raw, {"made_by": FATTO_DA, "tool": "phone_lidar",
                                   "placement": detta})
    assert poi.ok, poi.message
    assert poi.data["withdrawn_id"] is None and poi.data["transform_id"] is None
    assert poi.data["in_force_kept"] is True
    assert "resta in vigore" in poi.message
    assert set(_regs(writer, poi.data["model_id"])) == {prima.data["transform_id"]}


def test_QUATTRO_ARBITRARIE_RITIRANO_CON_LE_LORO_ORIGINI(node):
    writer, registry, _ = node
    raw = _scaniverse()
    prima = _importa(registry, raw, LIDAR)
    time.sleep(1.1)
    poi = _importa(registry, raw, {"made_by": FATTO_DA, "tool": "phone_lidar",
                                   "placement": {c: "arbitrary" for c in TUTTE}})
    assert poi.ok, poi.message
    assert poi.data["withdrawn_id"] == prima.data["transform_id"]
    atto = _regs(writer, poi.data["model_id"])[poi.data["transform_id"]]
    assert all(atto["data"][f"{c}_origin"] == "arbitrary" for c in TUTTE)


def test_LA_GUARDIA_RIFIUTA_UNA_REGISTRAZIONE_SENZA_ORIGINI(node, monkeypatch):
    """Se mai una delta arrivasse con una registrazione senza origini (una
    libreria che cambia, una strada nuova), non entra nella stanza: la
    guardia la rifiuta e non scrive niente."""
    from s3dgraphy import api
    writer, registry, _ = node
    vera = api.build_model_card_delta

    def senza_posizione(card, **kw):
        run = vera(card, **kw)
        for n in run.delta.nodes:
            if n.get("node_type") == "registration_transform":
                n["data"].pop("position_origin", None)
                n["data"].pop("position_sensor", None)
        return run

    monkeypatch.setattr(api, "build_model_card_delta", senza_posizione)
    prima = {n for n in _vivi(writer)[0]}
    esito = _importa(registry, _scaniverse(), LIDAR)
    assert not esito.ok
    assert esito.data["reason"] == "placement-without-origins"
    assert esito.data["transforms"][0]["missing"] == ["position"]
    assert "posizione" in esito.message and "Non ho scritto niente" in esito.message
    assert {n for n in _vivi(writer)[0]} == prima


def test_IL_GIUDICE_DICE_SE_LO_SPAZIO_LO_MOSTRERA(node):
    """Quattro origini dette, ma la messa in piano arbitraria: la
    collocazione si scrive (la regola di StratiField è soddisfatta), e il
    giudice di s3Dgraphy dice che lo Spazio di EMStudio non la mostra ancora
    (in un sistema locale scala e messa in piano vanno misurate)."""
    writer, registry, _ = node
    carta = {**LIDAR, "placement": {"scale": "prior:lidar", "levelling": "arbitrary",
                                    "orientation": "arbitrary", "position": "arbitrary"}}
    esito = _importa(registry, _scaniverse(), carta)
    assert esito.ok, esito.message
    assert esito.data["transform_id"]
    giudice = esito.data["admission"]
    assert giudice["verdict"] == "refused" and giudice["system"] == "local"
    assert [m["component"] for m in giudice["missing"]] == ["levelling"]
    assert "Nello Spazio di EMStudio non entra ancora: messa in piano da misurare" in esito.message


def test_NESSUN_ALTRA_VIA_SCRIVE_UNA_COLLOCAZIONE():
    """L'app scrive registrazioni solo da `import_scan`. Il giorno che ne
    nasce un'altra, questa prova la segnala: deve passare dalla guardia."""
    trovate = {}
    for f in (REPO / "app").glob("*.py"):
        testo = f.read_text("utf-8")
        for via in ("build_model_card_delta(", "build_photogrammetry_delta(",
                    "RegistrationTransformNode(", "promote_model_to_rm(",
                    '"registration_transform"'):
            codice = [r for r in testo.splitlines()
                      if via in r and not r.lstrip().startswith(("#", "(`", "`"))
                      and "``" not in r and not r.strip().startswith(("*", "-"))]
            if codice:
                trovate.setdefault(f.name, set()).add(via)
    assert trovate == {"scansione.py": {"build_model_card_delta("},
                       "collocazione.py": {'"registration_transform"'}} or \
        trovate == {"scansione.py": {"build_model_card_delta("}}, trovate
    src = (REPO / "app" / "scansione.py").read_text("utf-8")
    assert "without_origins(run.delta.nodes)" in src
    pin = (REPO / "pyproject.toml").read_text()
    # la soglia porta ALMENO la dev247 (le funzioni chiamate qui); dal 29 dic
    # 2026 è la dev253, e una stringa esatta qui sarebbe rossa a ogni rialzo
    import re
    floor = re.search(r'"s3dgraphy>=1\.6\.0\.dev(\d+)"', pin)
    assert floor and int(floor.group(1)) >= 247, floor


def test_MESSA_IN_PIANO_NELLE_PAROLE_ITALIANE():
    html = (WEB / "index.html").read_text("utf-8")
    assert '"models.comp.levelling": "Messa in piano"' in html
    for f in list((REPO / "app").glob("*.py")) + list(WEB.glob("*.js")) + [WEB / "index.html"]:
        assert "rizzontamento" not in f.read_text("utf-8"), f.name
    assert html.count('"models.card.partial":') == 2


@needs_node
def test_L_AVVISO_DELLA_CARTA_DETTA_A_META():
    detto = sorgenti.esegui("""
const m = await import("./web/modelli.js");
const tutte = (v) => ({ scale: v, levelling: v, orientation: v, position: v });
console.log(JSON.stringify([
  m.placementHint(tutte("arbitrary")),
  m.placementHint(tutte("unknown")),
  m.placementHint({ ...tutte("prior:lidar"), position: "unknown" }),
  m.placementHint({ scale: "prior:lidar" }),
  m.placementHint(null)]));
""")
    assert detto == ["", "", "models.card.partial", "models.card.partial", ""]


# ── B · 1 · il nodo riconosce il file in viaggio ────────────────────────────

def test_IL_SEGNO_SI_LEGGE_SOLO_DA_STATE():
    from app.in_viaggio import headers_of, transit_of
    segno = transit_of(404, IN_VIAGGIO)
    assert segno == {"state": "in_transit", "room": "scavo-2027",
                     "home": {"node": "pi-campo", "room": "podere-sette",
                              "since": "2026-12-27T03:51:12Z"}}
    # la stanza là può non essere detta, il «da quando» può mancare
    senza = transit_of(404, {**IN_VIAGGIO, "home": {"node": "pi-campo", "room": None, "since": ""}})
    assert senza["home"] == {"node": "pi-campo", "room": None, "since": ""}
    # il 404 di sempre, un altro stato, un 200: niente segno
    assert transit_of(404, {"detail": "no asset sha256:…"}) is None
    assert transit_of(404, {"detail": "is on its way, not lost"}) is None   # la prosa non si legge
    assert transit_of(200, IN_VIAGGIO) is None
    assert transit_of(404, None) is None
    # HEAD: le intestazioni
    h = {"X-EM-State": "in_transit", "X-EM-From-Node": "pi-campo", "X-EM-Since": "2026-12-27T03:51:12Z"}
    assert transit_of(404, None, h)["home"] == {"node": "pi-campo", "room": None,
                                                 "since": "2026-12-27T03:51:12Z"}
    assert headers_of(segno) == {"X-EM-State": "in_transit", "X-EM-From-Node": "pi-campo",
                                 "X-EM-From-Room": "podere-sette",
                                 "X-EM-Since": "2026-12-27T03:51:12Z"}
    assert "X-EM-From-Room" not in headers_of(senza) and "X-EM-Since" not in headers_of(senza)


def _server_finto(risposte):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            status, body = risposte[self.path.rsplit("/", 1)[-1]]
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            if body is not None:
                self.wfile.write(json.dumps(body).encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_LA_STANZA_DICE_IN_VIAGGIO_E_LO_SCRIVANO_LO_PORTA():
    from app.writer import RoomWriter
    viaggio, perso, qui = "sha256:" + "ab" * 32, "sha256:" + "cd" * 32, "sha256:" + "ef" * 32
    srv = _server_finto({viaggio: (404, IN_VIAGGIO),
                         perso: (404, {"detail": f"no asset {perso}"}),
                         qui: (200, {"ok": True})})
    try:
        w = RoomWriter.__new__(RoomWriter)
        w.base_url, w._token, w.timeout, w.room_id = f"http://127.0.0.1:{srv.server_port}", "t", 5, "scavo-2027"
        corpo, segno = w.asset_answer(viaggio)
        assert corpo is None and segno["home"]["node"] == "pi-campo"
        assert w.asset_answer(perso) == (None, None)
        assert w.asset_answer(qui)[0] == b'{"ok": true}'
        assert w.asset_bytes(viaggio) is None
    finally:
        srv.shutdown()


@pytest.fixture
def miniatura(tmp_path, monkeypatch):
    from tests.test_le_miniature_dal_nodo import nodo as _nodo
    return _nodo.__wrapped__(tmp_path, monkeypatch)


def test_LA_MINIATURA_IN_VIAGGIO_E_UN_404_CHE_LO_DICE(miniatura, monkeypatch):
    import app.miniature as miniature_mod
    client, M, writer, store, ref, foto = miniatura
    store._blobs.pop(ref)
    # una cache nuova: la stessa foto (stessi byte) può essere già passata
    # di qui in un altro test
    monkeypatch.setattr(miniature_mod, "THUMBNAILS", miniature_mod.Thumbnails())
    from app.writer import LocalWriter
    segno = {"state": "in_transit", "room": "scavo-2027", "home": IN_VIAGGIO["home"]}
    monkeypatch.setattr(LocalWriter, "asset_answer", lambda self, r: (None, segno), raising=False)
    r = client.get(f"/v1/photo/{ref.split(':', 1)[1]}/thumb")
    assert r.status_code == 404
    corpo = r.json()
    assert corpo["state"] == "in_transit" and corpo["home"]["node"] == "pi-campo"
    assert corpo["home"]["room"] == "podere-sette" and corpo["room"] == "scavo-2027"
    assert r.headers["X-EM-State"] == "in_transit" and r.headers["X-EM-From-Node"] == "pi-campo"
    # il 404 di sempre: senza state
    monkeypatch.setattr(LocalWriter, "asset_answer", lambda self, r: (None, None), raising=False)
    r = client.get(f"/v1/photo/{ref.split(':', 1)[1]}/thumb")
    assert r.status_code == 404 and "state" not in r.json() and "X-EM-State" not in r.headers
    # i byte arrivati: la miniatura dalla stanza, e il segno non si ricordava
    monkeypatch.setattr(LocalWriter, "asset_answer", lambda self, r: (foto, None), raising=False)
    r = client.get(f"/v1/photo/{ref.split(':', 1)[1]}/thumb")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


@pytest.fixture
def visore(tmp_path, monkeypatch):
    from tests.test_il_modello_si_guarda import nodo as _nodo
    return _nodo.__wrapped__(tmp_path, monkeypatch)


def test_IL_MODELLO_IN_VIAGGIO_E_UN_404_CHE_LO_DICE(visore, monkeypatch):
    client, M, writer, store, ref, glb, _ = visore
    store._blobs.pop(ref)
    from app.writer import LocalWriter
    segno = {"state": "in_transit", "room": "scavo-2027",
             "home": {"node": "pi-campo", "room": None, "since": ""}}
    monkeypatch.setattr(LocalWriter, "asset_answer", lambda self, r: (None, segno), raising=False)
    r = client.get(f"/v1/model/{ref}")
    assert r.status_code == 404 and r.json()["state"] == "in_transit"
    assert r.json()["home"]["room"] is None and "X-EM-From-Room" not in r.headers


# ── B · 2 · la pagina lo mostra ─────────────────────────────────────────────

@needs_node
def test_LE_RIGHE_DEL_FILE_IN_VIAGGIO():
    out = sorgenti.esegui("""
const m = await import("./web/photos.js");
const t = (k, p) => p ? k + JSON.stringify(p) : k;
const corpo = %s;
const ora = Date.parse("2026-12-27T12:00:00Z");
const tardi = Date.parse("2027-01-01T12:00:00Z");
const senza = { ...corpo, home: { node: "pi-campo", room: null, since: "2026-12-27T03:51:12Z" } };
const h = new Headers({ "X-EM-State": "in_transit", "X-EM-From-Node": "pi-campo" });
const r1 = await m.answerOf(new Response(JSON.stringify(corpo), { status: 404 }));
const r2 = await m.answerOf(new Response(JSON.stringify({ detail: "no asset" }), { status: 404 }));
const r3 = await m.answerOf(new Response(null, { status: 404, headers: { "X-EM-State": "in_transit",
                                                                        "X-EM-From-Node": "pi-campo" } }));
console.log(JSON.stringify({
  segno: m.transitOf(404, corpo),
  prosa: m.transitOf(404, { detail: "is on its way, not lost" }),
  ok: m.transitOf(200, corpo),
  head: m.transitOf(404, null, h),
  oggi: m.transitLines(m.transitOf(404, corpo), t, ora, "it"),
  oggiSenzaStanza: m.transitLines(m.transitOf(404, senza), t, ora, "it"),
  tardi: m.transitLines(m.transitOf(404, corpo), t, tardi, "it"),
  tardiSenzaStanza: m.transitLines(m.transitOf(404, senza), t, tardi, "it"),
  senzaData: m.transitLines(m.transitOf(404, null, h), t, ora, "it"),
  risposte: [r1.transit && r1.transit.home.node, r1.missing, r2.transit, r2.missing,
             r3.transit && r3.transit.home.node],
}));
""" % json.dumps(IN_VIAGGIO))
    assert out["segno"] == {"room": "scavo-2027", "home": IN_VIAGGIO["home"]}
    assert out["prosa"] is None and out["ok"] is None
    assert out["head"] == {"room": "", "home": {"node": "pi-campo", "room": None, "since": ""}}
    assert out["oggi"] == {"head": 'transit.from{"node":"pi-campo"}',
                           "sub": 'transit.room{"room":"podere-sette","date":"27 dicembre 2026"}',
                           "days": 0, "long": False}
    assert out["oggiSenzaStanza"]["sub"] == ""
    assert out["tardi"]["long"] is True and out["tardi"]["days"] == 5
    assert out["tardi"]["sub"] == 'transit.room.days{"room":"podere-sette","n":5}'
    assert out["tardiSenzaStanza"]["sub"] == 'transit.days{"n":5}'
    assert out["senzaData"] == {"head": 'transit.from{"node":"pi-campo"}', "sub": "",
                                "days": None, "long": False}
    assert out["risposte"] == ["pi-campo", False, None, True, "pi-campo"]


def test_LE_PAROLE_DEL_VIAGGIO_NELLE_DUE_LINGUE():
    html = (WEB / "index.html").read_text("utf-8")
    for chiave in ("transit.from", "transit.room", "transit.room.nodate", "transit.room.days",
                   "transit.days", "photos.missing"):
        assert html.count(f'"{chiave}":') == 2, chiave
    assert '"transit.from": "In arrivo da {node}"' in html
    assert '"transit.from": "On its way from {node}"' in html
    assert '"transit.room": "la stanza {room} là, in viaggio dal {date}"' in html
    js = (WEB / "photos.js").read_text("utf-8")
    # niente «riprova», e la prosa del server non si legge
    viaggio = js.split("il file in viaggio (MICRO 27 dicembre 2026")[1].split("const MINIATURE_TENUTE")[0]
    assert "retry" not in viaggio.lower() and "button" not in viaggio
    assert ".detail" not in js.split("export function transitOf")[1].split("export const TRANSIT_LONG_DAYS")[0]
    css = (WEB / "shell.css").read_text("utf-8")
    assert ".in-transit" in css and "prefers-reduced-motion" in css


ATTESE = {
    "it": {"locale": "it-IT", "from": "In arrivo da {}", "room": "la stanza podere-sette là, in viaggio dal ",
           "days": "la stanza podere-sette là, in viaggio da 5 giorni", "missing": "file mancante",
           "partial": "Con un «non so» la collocazione non si scrive", "levelling": "Messa in piano"},
    "en": {"locale": "en-GB", "from": "On its way from {}", "room": "room podere-sette there, travelling since ",
           "days": "room podere-sette there, travelling for 5 days", "missing": "file missing",
           "partial": "With an «I don't know» the placement is not written", "levelling": "Levelling"},
}


@pytest.mark.parametrize("lingua", ["it", "en"])
def test_LA_SCHEDA_DELLA_FOTO_IN_VIAGGIO_NELLA_PAGINA(served, tmp_path, lingua):
    """Nella pagina vera, in italiano e in inglese: quattro miniature dal nodo (finto sulla
    rete) — in viaggio da oggi, in viaggio senza la stanza là, in viaggio da
    cinque giorni, mancante — e il visore di un modello in viaggio. Le
    schermate vanno nel referto (`SF_SCHERMATE`)."""
    from playwright.sync_api import sync_playwright

    from tests.test_la_cache_e_sempre_fresca import _until
    from tests.test_la_porta_di_servizio_si_chiude import _chrome, fake_jwt

    OUT = pathlib.Path(SCHERMATE) if SCHERMATE else tmp_path
    oggi = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3 * 3600))
    vecchio = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 5 * 86400 - 3600))
    corpi = {
        "a" * 64: {**IN_VIAGGIO, "home": {**IN_VIAGGIO["home"], "since": oggi}},
        "b" * 64: {**IN_VIAGGIO, "home": {"node": "pi-isn", "room": None, "since": oggi}},
        "c" * 64: {**IN_VIAGGIO, "home": {**IN_VIAGGIO["home"], "since": vecchio}},
        "d" * 64: {"detail": "no asset sha256:" + "d" * 64},
    }
    chieste = []

    def miniatura(route):
        hexd = route.request.url.split("/v1/photo/")[1].split("/")[0]
        chieste.append(hexd)
        route.fulfill(status=404, content_type="application/json", body=json.dumps(corpi[hexd]))

    def modello(route):
        route.fulfill(status=404, content_type="application/json",
                      body=json.dumps({**IN_VIAGGIO, "home": {**IN_VIAGGIO["home"], "since": oggi}}))

    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block", locale=ATTESE[lingua]["locale"],
                                      viewport={"width": 390, "height": 640}, has_touch=True)
        page = context.new_page()
        page.route("**/v1/photo/*/thumb**", miniatura)
        page.route("**/v1/model/" + "e" * 64, modello)
        page.goto(served + "?token=" + fake_jwt("0000-0002-1825-0097"))
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        page.evaluate("""async () => {
          const m = await import("./photos.js");
          const v = await import("./modelli.js");
          const host = document.createElement("section");
          host.id = "prova-viaggio";
          host.style.cssText = "position:fixed;inset:0;z-index:99999;background:var(--sg-surface,#fff);padding:12px;overflow:auto";
          const titolo = document.createElement("h3");
          titolo.textContent = window.SG.t("nav.photos") + " · 4";
          const griglia = document.createElement("div");
          griglia.className = "shots";
          griglia.style.flexWrap = "wrap";
          host.append(titolo, griglia);
          for (const [h, nome] of [["a", "IMG_0412.jpg"], ["b", "IMG_0413.jpg"],
                                   ["c", "IMG_0398.jpg"], ["d", "IMG_0399.jpg"]]) {
            const cella = document.createElement("div");
            cella.className = "shot-cell";
            cella.dataset.state = "arrivata";
            cella.style.width = "170px";
            const cieca = document.createElement("span");
            cieca.className = "shot-blind";
            cieca.textContent = nome;
            cella.append(cieca);
            griglia.append(cella);
            m.fillThumb(cieca, window.SG, "sha256:" + h.repeat(64), { className: "shot-thumb" });
          }
          const box = document.createElement("div");
          box.className = "model-box";
          box.style.cssText = "margin-top:16px;width:350px;height:180px;display:flex";
          const t2 = document.createElement("h3");
          t2.textContent = window.SG.t("models.title") + " · 1";
          host.append(t2, box);
          document.body.append(host);
          await v.mountModel(box, null, window.SG, { sha256: "sha256:" + "e".repeat(64),
                                                     name: "US 103" }, window.SG.t);
        }""")
        _until(page, "() => document.querySelectorAll('#prova-viaggio .in-transit').length === 4"
                     " && Boolean(document.querySelector('#prova-viaggio [data-state=missing]'))",
               timeout=8)
        testi = page.evaluate("""() => [...document.querySelectorAll('#prova-viaggio .in-transit')]
          .map((e) => [e.querySelector('b').textContent,
                       (e.querySelector('small') || {}).textContent || '', e.dataset.long || ''])""")
        mancante = page.evaluate("() => document.querySelector('#prova-viaggio [data-state=missing]').title")
        bottoni = page.evaluate("() => document.querySelectorAll('#prova-viaggio button').length")
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"in-viaggio-foto-e-modello-{lingua}.png"), full_page=False)
        browser.close()
    a = ATTESE[lingua]
    assert testi[0][0] == a["from"].format("pi-campo")
    assert testi[0][1].startswith(a["room"])
    assert testi[1] == [a["from"].format("pi-isn"), "", ""]
    assert testi[2] == [a["from"].format("pi-campo"), a["days"], "true"]
    assert testi[3][0] == a["from"].format("pi-campo")         # il visore del modello
    assert mancante == a["missing"]
    assert bottoni == 0                                          # nessun «riprova»


@pytest.mark.parametrize("lingua", ["it", "en"])
def test_LA_CARTA_DETTA_A_META_AVVISA_NELLA_PAGINA(served, tmp_path, lingua):
    """La carta d'identità con la posizione «non so»: sotto le quattro
    scelte l'avviso che la collocazione non si scrive."""
    from playwright.sync_api import sync_playwright

    from tests.test_la_cache_e_sempre_fresca import _until
    from tests.test_la_porta_di_servizio_si_chiude import _chrome, fake_jwt

    OUT = pathlib.Path(SCHERMATE) if SCHERMATE else tmp_path
    letto = {"sha256": "sha256:" + "f" * 64, "format": "glb",
             "card": {"method": "lidar", "app": {"name": "Scaniverse", "version": "4.1.2"},
                      "placement": {"scale": {"origin": "prior", "sensor": "lidar"},
                                    "levelling": {"origin": "prior", "sensor": "imu_gravity"},
                                    "orientation": {"origin": "prior", "sensor": "compass"}},
                      "sources": {"app": "file", "placement.scale": "file",
                                  "placement.levelling": "file", "placement.orientation": "file"}},
             "proposed": {"tool": "phone_lidar", "made_by": {"name": "Giulia Rossi"}},
             "placement_by_method": {}, "tools": []}
    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block", locale=ATTESE[lingua]["locale"],
                                      viewport={"width": 390, "height": 1100}, has_touch=True)
        page = context.new_page()
        page.goto(served + "?token=" + fake_jwt("0000-0002-1825-0097"))
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        page.evaluate("""async (letto) => {
          const v = await import("./modelli.js");
          const host = document.createElement("section");
          host.id = "prova-carta";
          host.style.cssText = "position:fixed;inset:0;z-index:99999;background:var(--sg-surface,#fff);padding:12px;overflow:auto";
          document.body.append(host);
          const f = new File([new Uint8Array([1, 2, 3])], "scan.glb");
          v.cardForm(host, window.SG, f, letto, { units: [{ id: "US103", name: "US 103" }] });
        }""", letto)
        _until(page, "() => Boolean(document.querySelector('#prova-carta .card-partial'))")
        avviso = page.inner_text("#prova-carta .card-partial")
        etichetta = page.inner_text("#prova-carta .card-comp-row[data-comp=levelling] i")
        page.locator("#prova-carta .card-f[data-field=placement]").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"carta-detta-a-meta-{lingua}.png"), full_page=False)
        page.select_option("#prova-carta .card-comp[data-comp=position]", "arbitrary")
        sparito = page.evaluate("() => document.querySelector('#prova-carta .card-partial').hidden")
        browser.close()
    assert avviso.startswith(ATTESE[lingua]["partial"])
    assert etichetta == ATTESE[lingua]["levelling"]
    assert sparito is True
