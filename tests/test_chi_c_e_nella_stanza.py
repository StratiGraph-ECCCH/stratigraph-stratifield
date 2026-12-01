"""Chi c'è nella stanza, dal computer a bordo campo (1 dicembre 2026).

════════════════════════════════════════════════════════════════════════════════
## IL FATTO MISURATO

Fino a ieri ogni uso di uno scrivano per persona rimetteva il sorvegliante
(`Scrivani.writer` → `keep_seated`), per tutti: un telefono che aveva dettato
una nota restava nel roster della stanza — e ci tornava da solo a ogni buco di
rete — finché `sweep` non lo chiudeva venti minuti dopo. E nessuno batteva
`still_here`: un seduto vero, muto, diventava `quiet` dopo trenta secondi.

## LA REGOLA

Due modi, e la differenza è di sostanza: **seduto** (dichiarato, rinnovato,
batte alla cadenza della stanza) e **a raffiche** (il difetto: si consegna e si
va, nessuna riga nel roster fra un atto e l'altro). Le prove sono quelle del
prompt, nell'ordine in cui le elenca.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import threading
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

pytest.importorskip("websockets", reason="serve il client websockets")
pytest.importorskip("jwt")
pytest.importorskip("cryptography")

from app import main as main_module                                  # noqa: E402
from app.session import RoomSession                                   # noqa: E402
from app.writer import BURSTS, SEATED, RoomWriter, seat_mode_from_env  # noqa: E402
from tests.sorgenti import HA_NODE, esegui                            # noqa: E402
from tests.test_firme_vere_e_ruoli import (                           # noqa: E402,F401
    ANNA, MARCO, _h, _orcid_of, client, nodo, realm)

US = "crea una nuova scheda, US {n}"


class PresenceRelay:
    """Una stanza in piccolo che TIENE UN ROSTER: chi ha un socket aperto c'è,
    chi lo chiude esce. Dichiara la cadenza del battito alla porta (come
    `stratigraph-server/app/ws.py::_beat_info`), annota ogni `still_here`, e ha
    la porta REST di `/who` e del ruolo — la stessa che il nodo interroga."""

    def __init__(self, roles, *, beat_every=None):
        self.roles = dict(roles)
        self.beat_every = beat_every
        self.connections = 0
        self.roster = {}                  # socket → orcid
        self.left = []                    # orcid, nell'ordine in cui escono
        self.beats = []                   # (orcid, monotonic)
        self.rest_calls = []              # path
        self.port = None
        self._ready = threading.Event()

    def __enter__(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        assert self._ready.wait(10)
        return self

    def __exit__(self, *exc):
        self._loop.call_soon_threadsafe(
            lambda: self._stop.done() or self._stop.set_result(None))
        self._thread.join(timeout=5)
        return False

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def seated(self):
        return sorted(set(self.roster.values()))

    def who_answer(self):
        return {"seated": [{"author": who, "display": "", "display_from": "id",
                            "badges": [], "role": self.roles.get(who),
                            "can_write": True, "state": "in"}
                           for who in self.seated()],
                "wrote_recently": [], "left": [{"author": w} for w in self.left],
                "beat": ({"every_seconds": self.beat_every,
                          "quiet_after_seconds": 3 * self.beat_every}
                         if self.beat_every else {}),
                "counts": {"seated": len(self.seated())}}

    def _run(self):
        import http
        import websockets

        def rest(connection, request):
            if (request.headers.get("Upgrade") or "").lower() == "websocket":
                return None
            token = (request.headers.get("Authorization") or "").removeprefix("Bearer ")
            who = _orcid_of(token)
            path = request.path.split("?")[0]
            self.rest_calls.append(path)
            if who not in self.roles:
                return connection.respond(http.HTTPStatus.FORBIDDEN,
                                          json.dumps({"detail": "not a member"}))
            if path.endswith("/who"):
                return connection.respond(http.HTTPStatus.OK,
                                          json.dumps(self.who_answer()))
            return connection.respond(http.HTTPStatus.OK, json.dumps(
                {"room_id": "scavo", "your_role": self.roles[who]}))

        async def handler(socket):
            target = getattr(getattr(socket, "request", None), "path", "") or ""
            token = target.split("token=", 1)[1].split("&")[0] if "token=" in target else ""
            who = _orcid_of(token)
            role = self.roles.get(who)
            if role is None:
                await socket.close(code=4403, reason="not a member of this room")
                return
            self.connections += 1
            self.roster[socket] = who
            host = {"author": who, "role": role, "can_write": True}
            if self.beat_every:
                host["presence"] = {"every_seconds": self.beat_every,
                                    "quiet_after_seconds": 3 * self.beat_every,
                                    "verb": "still_here"}
            for frame in ({"type": "host_info", "payload": host},
                          {"type": "snapshot", "payload": {"doc": {"graphs": {}}}},
                          {"type": "presence", "payload": {"members": []}}):
                await socket.send(json.dumps({"v": 2, "source": "em-server", **frame}))
            try:
                async for raw in socket:
                    message = json.loads(raw)
                    kind = message.get("type")
                    if kind == "still_here":
                        self.beats.append((who, time.monotonic()))
                    elif kind == "request_snapshot":
                        await socket.send(json.dumps({
                            "v": 2, "type": "snapshot", "source": "em-server",
                            "payload": {"doc": {"graphs": {}}}}))
                    elif kind == "op":
                        await socket.send(json.dumps({
                            "v": 2, "type": "op_result", "source": "em-server",
                            "payload": {"applied": True, "reason": "",
                                        "op": message.get("payload")}}))
            except Exception:                               # noqa: BLE001
                pass
            finally:
                self.roster.pop(socket, None)
                self.left.append(who)

        async def main():
            async with websockets.serve(handler, "127.0.0.1", 0,
                                        process_request=rest) as server:
                self.port = server.sockets[0].getsockname()[1]
                self._stop = asyncio.get_running_loop().create_future()
                self._ready.set()
                await self._stop

        self._loop = asyncio.new_event_loop()
        try:
            self._loop.run_until_complete(main())
        finally:
            self._loop.close()


def _until(cond, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def _seat(client, token, url, mode=SEATED):
    r = client.post("/v1/room/seat", json={"mode": mode}, headers=_h(token, url))
    assert r.status_code == 200, r.text
    return r.json()


# ═══ 1 · seduto: il socket resta aperto e il nodo compare in /who ═════════════

def test_SEDUTO_il_socket_resta_aperto_fra_due_atti_e_si_vede_da_un_altra_connessione(
        client, realm, nodo):
    with PresenceRelay({ANNA: "editor", MARCO: "editor"}) as stanza:
        nodo[1].trusted[stanza.url] = stanza.url
        anna = realm(ANNA)
        assert _seat(client, anna, stanza.url)["mode"] == SEATED
        assert client.post("/v1/say", json={"transcript": US.format(n=1)},
                           headers=_h(anna, stanza.url)).json()["ok"]
        time.sleep(0.3)                                    # fra un atto e l'altro
        assert stanza.seated() == [ANNA]
        assert client.post("/v1/say", json={"transcript": US.format(n=2)},
                           headers=_h(anna, stanza.url)).json()["ok"]
        assert stanza.connections == 1, "due atti, un posto solo"
        # …e Marco, da un'altra connessione, la vede — chiedendo, non sedendosi
        visto = client.get("/v1/room/who", headers=_h(realm(MARCO), stanza.url))
        assert visto.status_code == 200, visto.text
        assert [m["author"] for m in visto.json()["seated"]] == [ANNA]
        assert stanza.seated() == [ANNA], "chiedere chi c'è non mette chi chiede fra i presenti"


def test_A_RAFFICHE_di_difetto_nessuna_riga_fra_un_atto_e_l_altro(client, realm, nodo):
    with PresenceRelay({ANNA: "editor", MARCO: "editor"}) as stanza:
        nodo[1].trusted[stanza.url] = stanza.url
        anna = realm(ANNA)
        # nessuna dichiarazione: il modo è quello sicuro
        assert client.post("/v1/say", json={"transcript": US.format(n=1)},
                           headers=_h(anna, stanza.url)).json()["ok"]
        [suo] = nodo[1].mine(ANNA)
        assert suo.seat_mode == BURSTS
        assert _until(lambda: stanza.seated() == []), "l'atto è finito, il posto si lascia"
        assert not suo.session.seated and not suo.session.keeping
        visto = client.get("/v1/room/who", headers=_h(realm(MARCO), stanza.url)).json()
        assert visto["seated"] == []
        # …e il posto NON si riprende in sottofondo
        prima = stanza.connections
        time.sleep(1.5)
        assert stanza.connections == prima and stanza.seated() == []


def test_A_RAFFICHE_dichiarato_dopo_seduto_si_esce(client, realm, nodo):
    with PresenceRelay({ANNA: "editor"}) as stanza:
        nodo[1].trusted[stanza.url] = stanza.url
        anna = realm(ANNA)
        _seat(client, anna, stanza.url)
        assert _until(lambda: stanza.seated() == [ANNA])
        assert _seat(client, anna, stanza.url, BURSTS)["mode"] == BURSTS
        assert _until(lambda: stanza.seated() == [])


def test_IL_BATTITO_DELLA_PAGINA_non_apre_il_socket_a_raffiche(client, realm, nodo):
    """`GET /v1/room` lo chiama il battito della pagina ogni otto secondi: a
    raffiche il ruolo si chiede alla porta REST, o la riga lampeggerebbe nel
    roster degli altri otto volte al minuto."""
    with PresenceRelay({ANNA: "owner"}) as stanza:
        nodo[1].trusted[stanza.url] = stanza.url
        anna = realm(ANNA)
        for _ in range(3):
            vista = client.get("/v1/room", headers=_h(anna, stanza.url)).json()
            assert vista["role"] == "owner" and vista["seat"]["mode"] == BURSTS
        assert stanza.connections == 0, "nessun ingresso per sapere un ruolo"


# ═══ 2 · il battito, con la cadenza della stanza ═════════════════════════════

def test_DA_SEDUTO_il_battito_esce_con_la_cadenza_che_la_stanza_ha_dichiarato(
        client, realm, nodo):
    with PresenceRelay({ANNA: "editor"}, beat_every=0.3) as stanza:
        nodo[1].trusted[stanza.url] = stanza.url
        _seat(client, realm(ANNA), stanza.url)
        assert _until(lambda: len(stanza.beats) >= 4, timeout=5)
        [suo] = nodo[1].mine(ANNA)
        assert suo.session.beat_every == 0.3, "letta dalla porta, non scritta in casa"
        tempi = [t for _, t in stanza.beats[:4]]
        passi = [b - a for a, b in zip(tempi, tempi[1:])]
        # il sorvegliante guarda una volta al secondo: il passo è la cadenza
        # dichiarata arrotondata al suo giro, mai più fitta di quella
        assert all(p >= 0.29 for p in passi), passi


def test_UNA_STANZA_CHE_NON_DICHIARA_LA_CADENZA_non_riceve_un_battito_inventato(
        client, realm, nodo):
    with PresenceRelay({ANNA: "editor"}, beat_every=None) as stanza:
        nodo[1].trusted[stanza.url] = stanza.url
        _seat(client, realm(ANNA), stanza.url)
        assert _until(lambda: stanza.seated() == [ANNA])
        time.sleep(1.5)
        assert stanza.beats == []


def test_il_battito_di_una_sessione_segue_la_cadenza_e_tace_se_si_e_appena_parlato():
    session = RoomSession(lambda: "ws://x", timeout=1.0)
    sent = []
    session._socket = object()
    session.send = lambda kind, payload: sent.append(kind)      # noqa: E731
    assert session.beat() is False, "senza cadenza dichiarata, niente"
    session._learn_beat({"every_seconds": 10, "verb": "still_here"})
    session._last_said = 100.0
    assert session.beat(now=105.0) is False, "si è parlato cinque secondi fa"
    assert session.beat(now=110.5) is True and sent == ["still_here"]
    session._learn_beat({"every_seconds": "non un numero"})
    assert session.beat_every == 10, "una cadenza illeggibile non cambia quella buona"


# ═══ 3 · l'uscita ════════════════════════════════════════════════════════════

def test_CHIUSA_L_APPLICAZIONE_la_riga_sparisce_e_non_torna(client, realm, nodo):
    with PresenceRelay({ANNA: "editor"}) as stanza:
        nodo[1].trusted[stanza.url] = stanza.url
        anna = realm(ANNA)
        _seat(client, anna, stanza.url)
        assert _until(lambda: stanza.seated() == [ANNA])
        # `pagehide` → DELETE /v1/room/seat (keepalive)
        r = client.delete("/v1/room/seat", headers=_h(anna, stanza.url))
        assert r.status_code == 200 and r.json()["seated"] is False
        assert _until(lambda: stanza.seated() == [])
        prima = stanza.connections
        time.sleep(1.5)
        assert stanza.connections == prima, "nessun rientro in sottofondo"


def test_UNA_PAGINA_CHE_SPARISCE_SENZA_SALUTARE_esce_allo_scadere(
        client, realm, nodo, monkeypatch):
    """La pagina crollata, il portatile chiuso, la rete fra pagina e nodo che
    cade: nessun DELETE arriva. La dichiarazione scade, e il nodo si alza."""
    monkeypatch.setattr(main_module, "SEAT_LEASE", 0.6)
    with PresenceRelay({ANNA: "editor"}) as stanza:
        nodo[1].trusted[stanza.url] = stanza.url
        risposta = _seat(client, realm(ANNA), stanza.url)
        assert risposta["refresh_every"] == 0.2, "il ritmo del rinnovo lo dice il nodo"
        assert _until(lambda: stanza.seated() == [ANNA])
        assert _until(lambda: stanza.seated() == [], timeout=4)
        prima = stanza.connections
        time.sleep(1.5)
        assert stanza.connections == prima, "scaduta la dichiarazione, nessun fantasma"


def test_UN_NODO_HEADLESS_siede_solo_se_lo_dice_la_sua_configurazione():
    assert seat_mode_from_env({}) == BURSTS
    assert seat_mode_from_env({"EM_STRATIFIELD_SEAT": "boh"}) == BURSTS
    assert seat_mode_from_env({"EM_STRATIFIELD_SEAT": "seated"}) == SEATED
    writer = RoomWriter("http://127.0.0.1:9", "r", "t")
    assert writer.seat_mode == BURSTS, "di difetto, a raffiche"


# ═══ 4 · la pagina: chiedere solo mentre si guarda, e disegnare il vero ═══════

pytestmark_node = pytest.mark.skipif(not HA_NODE, reason="serve node")

_FAKE_TIMERS = """
const pending = new Map(); let next = 1;
const timers = { set: (f, ms) => { const h = next++; pending.set(h, f); return h; },
                 clear: (h) => pending.delete(h) };
const fire = async () => { const fs = [...pending.values()]; pending.clear();
                           for (const f of fs) await f(); };
"""


@pytestmark_node
def test_A_RAFFICHE_la_pagina_chiede_who_all_apertura_e_SMETTE_alla_chiusura():
    detto = esegui(_FAKE_TIMERS + """
const m = await import("./web/chi.js");
let asked = 0, painted = 0;
const p = m.makeWhoPoller({ timers, ask: async () => { asked++; return {beat: {quiet_after_seconds: 30}}; },
                            onAnswer: () => painted++ });
const before = asked;
p.show(); await new Promise(r => setTimeout(r, 0));
const atOpen = asked;
await fire(); await fire();
const whileOpen = asked;
p.hide();
await fire(); await fire();
console.log(JSON.stringify({before, atOpen, whileOpen, after: asked, left: pending.size}));
""")
    assert detto["before"] == 0, "a pannello chiuso non si chiede niente"
    assert detto["atOpen"] == 1, "si chiede subito, all'apertura"
    assert detto["whileOpen"] == 3, "e si rinfresca finché resta aperto"
    assert detto["after"] == 3 and detto["left"] == 0, "chiuso: nessuna chiamata"


@pytestmark_node
def test_il_passo_del_rinnovo_viene_dalla_stanza():
    detto = esegui("""
const m = await import("./web/chi.js");
console.log(JSON.stringify([m.refreshMs({beat: {quiet_after_seconds: 30}}),
                            m.refreshMs({beat: {every_seconds: 4}}),
                            m.refreshMs({})]));
""")
    assert detto == [30000, 12000, 30000]


@pytestmark_node
def test_un_identificatore_non_si_disegna_come_un_nome_e_un_badge_sconosciuto_si_ignora():
    detto = esegui("""
const m = await import("./web/chi.js");
const model = m.whoModel({
  seated: [
    {author: "0000-0002-1111-2222", display: "0000-0002-1111-2222", display_from: "id",
     badges: [{badge: "offline_password", state: "yes"}, {badge: "foto", state: "yes"}],
     role: "editor", can_write: true, state: "in"},
    {author: "0000-0002-3333-4444", display: "Elisa Rossi", display_from: "token",
     badges: [{badge: "offline_password", state: "no"}, {badge: "offline_password", state: "forse"}],
     role: "viewer", state: "quiet", silent_for: "00:03"}],
  left: [{author: "0000-0002-5555-6666", display: "Marco", left_at: "2026-12-01T10:20:00Z", was_quiet: true}],
  wrote_recently: [{author: "0000-0002-3333-4444", last_at: "2026-12-01T10:00:00Z", seated: true}],
});
console.log(JSON.stringify(model));
""")
    primo, seconda = detto["present"]
    assert primo["isId"] is True and primo["text"] == "0000-0002-1111-2222"
    assert [b["badge"] for b in primo["badges"]] == ["offline_password"], (
        "il badge sconosciuto («foto») si ignora in silenzio")
    assert seconda["isId"] is False and seconda["text"] == "Elisa Rossi"
    assert seconda["state"] == "quiet" and seconda["silentFor"] == "00:03"
    assert [b["state"] for b in seconda["badges"]] == ["no"], "uno stato sconosciuto si ignora"
    assert [p["author"] for p in detto["present"]] == ["0000-0002-1111-2222",
                                                       "0000-0002-3333-4444"]
    assert [p["author"] for p in detto["left"]] == ["0000-0002-5555-6666"], (
        "chi è uscito sta in una lista sua, mai fra i presenti")
    assert detto["left"][0]["wasQuiet"] is True


@pytestmark_node
def test_il_disegno_tiene_le_liste_separate_e_l_id_in_monospazio():
    """`paintWho` con un documento finto minimo: l'identificatore esce come
    `<code>` con la sua avvertenza, chi è uscito sta in `#who-left`."""
    detto = esegui("""
const m = await import("./web/chi.js");
class N { constructor(tag) { this.tag = tag; this.children = []; this.dataset = {};
                             this.className = ""; this.textContent = ""; this.title = ""; this.id = ""; }
          append(...c) { this.children.push(...c); } replaceChildren(...c) { this.children = c; } }
const doc = { createElement: (t) => new N(t) };
const host = new N("div");
m.paintWho(doc, host, {
  seated: [{author: "0000-0002-1111-2222", display_from: "id", badges: [{badge: "nuovo", state: "x"}]}],
  left: [{author: "0000-0002-5555-6666", display: "Marco"}],
}, (k) => k);
const lists = Object.fromEntries(host.children.filter(c => c.tag === "ul")
  .map(u => [u.id, u.children.map(li => ({name: li.children[0].tag, text: li.children[0].textContent,
                                          title: li.children[0].title,
                                          badges: li.children.filter(c => c.className === "who-badge").length}))]));
console.log(JSON.stringify(lists));
""")
    assert detto["who-present"] == [{"name": "code", "text": "0000-0002-1111-2222",
                                     "title": "who.isId", "badges": 0}]
    assert [r["text"] for r in detto["who-left"]] == ["Marco"]
    assert all(r["text"] != "Marco" for r in detto["who-present"])


@pytestmark_node
def test_il_posto_si_rinnova_al_ritmo_del_nodo_e_si_lascia_alla_chiusura():
    detto = esegui(_FAKE_TIMERS + """
const m = await import("./web/chi.js");
const sent = []; const left = [];
const k = m.makeSeatKeeper({ timers, send: async (mode) => { sent.push(mode); return {refresh_every: 30}; },
                             leave: (why) => left.push(why) });
k.start(); await new Promise(r => setTimeout(r, 0));
await fire();
k.stop("pagehide");
await fire();
console.log(JSON.stringify({sent, left, pending: pending.size,
                            fresh: m.seatMode({getItem: () => null}),
                            declared: m.seatMode({getItem: () => "seated"})}));
""")
    assert detto["sent"] == ["seated", "seated"]
    assert detto["left"] == ["pagehide"] and detto["pending"] == 0
    assert detto["fresh"] == "bursts", "un dispositivo che non ha dichiarato niente è a raffiche"
    assert detto["declared"] == "seated"
