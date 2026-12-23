"""La scelta della stanza (MICRO i residui della prova in Chrome, 23 dic 2026,
punti 3 e 4).

3 · Scelta la stanza, il pannello si chiude (restava aperto finché non si
    premeva Esc o si toccava fuori).
4 · L'elenco delle stanze si disegna una volta e si aggiorna riga per riga,
    per chiave: un tocco su un telefono lento colpisce la riga giusta.

Nel browser vero: il modulo `room.js` della pagina, con un `SG` finto che
risponde come il nodo.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_la_cache_e_sempre_fresca import _chrome          # noqa: E402
from test_la_porta_di_servizio_si_chiude import served      # noqa: E402,F401

PREPARA = """async (stanze) => {
  window.__stanze = stanze;
  window.__chieste = 0;
  window.__punta = [];
  window.SG = {
    signed: true, node: location.origin, t: (k, v) => k + (v ? JSON.stringify(v) : ""),
    show: () => {}, setWhere: () => {}, setAccess: () => {},
    request: async (path, init) => {
      if (path === "/v1/rooms") {
        window.__chieste++;
        return { ok: true, json: async () => ({ server: "https://srv.test", rooms: window.__stanze }) };
      }
      if (path === "/v1/room" && init && init.method === "POST") {
        window.__punta.push(JSON.parse(init.body));
        const b = JSON.parse(init.body);
        return { ok: true, json: async () => ({ server: b.server, room: b.room, message: "ok" }) };
      }
      return { ok: false, json: async () => ({}) };
    },
  };
  document.body.innerHTML = '<button id="room-name" aria-expanded="true"></button>'
    + '<div id="room-pop"><div id="nav-room"></div></div><p id="room-says"></p>';
  window.__room = await import("/room.js");
}"""

STANZE = [{"room": "podere", "title": "Podere Sette", "role": "owner"},
          {"room": "saggio", "title": "Saggio B", "role": "editor"}]


def _pagina(p, base):
    browser = _chrome(p)
    page = browser.new_context(service_workers="block").new_page()
    page.goto(base + "health")
    page.evaluate(PREPARA, STANZE)
    return browser, page


def test_L_ELENCO_SI_AGGIORNA_RIGA_PER_RIGA_e_non_rinasce(served):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _pagina(p, served)
        try:
            detto = page.evaluate("""async () => {
              const m = window.__room, t = window.SG.t;
              const host = document.createElement("div");
              document.body.append(host);
              await m.fillRooms(host, { room: "saggio" }, t, () => {});
              const prima = [...host.children];
              const nomi1 = prima.map((b) => b.dataset.room);
              await m.fillRooms(host, { room: "saggio" }, t, () => {});
              const stesse = [...host.children].every((b, i) => b === prima[i]);
              // cambia solo il ruolo di una stanza: la riga resta lo stesso nodo
              window.__stanze = [{ room: "podere", title: "Podere Sette", role: "viewer" },
                                 { room: "saggio", title: "Saggio B", role: "editor" }];
              await m.fillRooms(host, { room: "saggio" }, t, () => {});
              const podere = host.querySelector('[data-room="podere"]');
              const ruolo = podere.children[1].textContent;
              // un'altra stanza diventa quella dove scrivi: si sposta, non rinasce
              await m.fillRooms(host, { room: "podere" }, t, () => {});
              return { nomi1, stesse, ruolo,
                       stessoNodo: host.querySelector('[data-room="podere"]') === podere,
                       ordine: [...host.children].map((b) => b.dataset.room),
                       corrente: host.querySelector('[aria-current="true"]').dataset.room };
            }""")
        finally:
            browser.close()
    assert detto["nomi1"] == ["saggio", "podere"]
    assert detto["stesse"] is True
    assert detto["ruolo"] == "viewer"          # il t() finto non la traduce
    assert detto["stessoNodo"] is True
    assert detto["ordine"] == ["podere", "saggio"] and detto["corrente"] == "podere"


def test_IL_PANNELLO_NON_SI_RIDISEGNA_A_OGNI_BATTITO(served):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _pagina(p, served)
        try:
            detto = page.evaluate("""async () => {
              const m = window.__room;
              const host = document.getElementById("nav-room");
              const salute = { writes_to: "room podere at https://srv.test" };
              const stato = { room: "podere", server: "https://srv.test", role: "owner" };
              m.paintPanel(host, salute, stato);
              await new Promise((r) => setTimeout(r, 50));
              const riga = host.querySelector('[data-room="podere"]');
              const figli = [...host.children];
              for (let i = 0; i < 5; i++) {                 // cinque battiti
                m.paintPanel(host, salute, stato);
                await new Promise((r) => setTimeout(r, 20));
              }
              return { righe: host.querySelectorAll(".room-item").length,
                       stessaRiga: host.querySelector('[data-room="podere"]') === riga,
                       stessiFigli: [...host.children].every((c, i) => c === figli[i]),
                       chieste: window.__chieste };
            }""")
        finally:
            browser.close()
    assert detto["righe"] == 2
    assert detto["stessaRiga"] is True and detto["stessiFigli"] is True
    assert detto["chieste"] >= 2          # l'elenco si rilegge, ma non rinasce


def test_SCELTA_LA_STANZA_IL_PANNELLO_SI_CHIUDE(served):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _pagina(p, served)
        try:
            page.evaluate("""async () => {
              const host = document.getElementById("nav-room");
              window.__room.paintPanel(host, { writes_to: "local container" }, { room: "" });
            }""")
            page.wait_for_selector('#room-pop [data-room="saggio"]')
            assert page.is_visible("#room-pop")
            page.click('#room-pop [data-room="saggio"]')
            page.wait_for_function("() => window.__punta.length === 1")
            detto = page.evaluate("""() => ({ nascosto: document.getElementById("room-pop").hidden,
              aperto: document.getElementById("room-name").getAttribute("aria-expanded"),
              punta: window.__punta[0] })""")
        finally:
            browser.close()
    assert detto["nascosto"] is True and detto["aperto"] == "false"
    assert detto["punta"] == {"room": "saggio", "server": "https://srv.test"}
