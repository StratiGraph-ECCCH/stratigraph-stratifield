"""`GET /v1/room/chat` → 409 nel container locale (MICRO l'iPhone sul banco, 22 dic 2026).

Dai registri del banco: subito dopo la foto nel container locale, un
`GET /v1/room/chat` → 409. Perché: l'unica chiamata è `chat.js::reread`, che
parte quando si apre «Cosa ci siamo detti» (il collegamento sotto la striscia
delle foto). Il 409 è la risposta onesta del nodo — nel container locale non
c'è una stanza in cui si parla — e la pagina la traduceva nella frase giusta.
Era dalla parte di StratiField chiederlo: la pagina sapeva già di non essere
in una stanza (`SG.where()` vuoto, `SG.access.room` vuoto). Adesso lo dice
senza chiedere; quando la risposta di `/v1/room` non c'è ancora, chiede.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import sorgenti                                        # noqa: E402

HARNESS = """
const el = () => ({ textContent: "", hidden: true, value: "",
                    replaceChildren() {}, addEventListener() {}, setAttribute() {} });
const nodi = { chat: el(), "chat-lines": el(), "chat-note": el(), "chat-say": el(),
               "chat-send": el(), "chat-open": el() };
globalThis.document = { getElementById: (id) => nodi[id] };
const chiesto = [];
globalThis.window = { SG: { signed: true, where: () => (%s), access: %s,
  request: async (p) => { chiesto.push(p); return { ok: false, status: 409 }; } } };
const m = await import("./web/chat.js");
const reread = m.mount({ t: (k) => k, toast: () => {} });
await reread();
console.log(JSON.stringify({ chiesto, nota: nodi["chat-note"].textContent }));
"""


@pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")
@pytest.mark.parametrize("where, access, chiede", [
    ('{ server: "", room: "" }', '{ room: "", member: true }', False),  # container locale, saputo
    ('{ server: "", room: "" }', "null", True),                          # non ancora saputo
    ('{ server: "https://s", room: "scavo" }', '{ room: "scavo" }', True),  # in una stanza
])
def test_NEL_CONTAINER_LOCALE_SI_DICE_SENZA_CHIEDERE(where, access, chiede):
    detto = sorgenti.esegui(HARNESS % (where, access))
    assert (detto["chiesto"] == ["/v1/room/chat"]) is chiede, detto
    if not chiede:
        assert detto["nota"] == "chat.nolocal"
