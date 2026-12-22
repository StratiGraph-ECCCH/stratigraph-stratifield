"""«Dove scrivo» è un elenco di stanze da toccare, e «+ Nuova US» sta in «Le US»
(31 ottobre, dall'iPhone vero)."""
import json
import pathlib
from unittest import mock

WEB = pathlib.Path(__file__).resolve().parents[1] / "web"


def test_the_room_panel_lists_rooms_and_hides_the_free_text():
    room = (WEB / "room.js").read_text()
    assert 'seam.request("/v1/rooms"' in room
    assert 'createElement("details")' in room
    assert room.index("fillRooms(elenco") < room.index('campo.id = "room-target"')


def test_new_unit_starts_from_the_units_list():
    indice = (WEB / "indice.js").read_text()
    assert 'b.id = "index-new"' in indice
    assert 't("index.newWhich")' in indice
    css = (WEB / "scheda.css").read_text()
    assert '#surface[data-sg-mode="phone"] #nav-schede' in css
    html = (WEB / "index.html").read_text()
    assert '"index.new": "+ Nuova US"' in html


def test_the_node_lists_the_callers_rooms_and_drops_the_archived(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as m

    class Answer:
        status = 200
        def __init__(self, body): self.body = body
        def read(self): return json.dumps(self.body).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False

    listed = [{"room_id": "b-scavo", "title": "Scavo B", "your_role": "editor"},
              {"room_id": "a-old", "title": "Vecchio", "your_role": "owner",
               "archived_at": "2026-01-01"},
              {"room_id": "a-scavo", "title": "Area A", "your_role": "owner"}]
    seen = {}

    def fake_open(req, timeout=0):
        seen["url"] = req.full_url
        seen["auth"] = req.headers.get("Authorization")
        return Answer(listed)

    monkeypatch.setattr(m, "_author", lambda request: "0000-0000-0000-0001")
    monkeypatch.setattr(m, "_node_server", lambda: "https://srv.test/em")
    where = mock.Mock(dial="http://inside:8000")
    monkeypatch.setattr(m.SCRIVANI, "where", lambda server, room: where)
    with mock.patch("urllib.request.urlopen", fake_open):
        r = TestClient(m.app).get("/v1/rooms", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [x["room"] for x in body["rooms"]] == ["a-scavo", "b-scavo"]
    assert body["rooms"][0]["role"] == "owner"
    assert seen["url"] == "http://inside:8000/v1/rooms"
    assert seen["auth"] == "Bearer tok"


# ── 22 dicembre 2026, iPhone sul banco: un server ignoto non è un elenco vuoto ──

import pytest                                                     # noqa: E402
import sys                                                        # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import sorgenti                                                   # noqa: E402


@pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")
@pytest.mark.parametrize("server, chiave", [("", "room.noServer"),
                                            ("https://srv.test/em", "room.none")])
def test_LE_TUE_STANZE_DICONO_SE_IL_SERVER_E_IGNOTO(server, chiave):
    """`{"server": "", "rooms": []}`: StratiField non sa a quale server
    chiedere, e lo dice con la strada per entrare (il link). La frase
    dell'invito resta per un server noto che risponde con un elenco vuoto."""
    detto = sorgenti.esegui("""
globalThis.window = { SG: { signed: true,
  request: async () => ({ ok: true, json: async () => (%s) }) } };
globalThis.document = { createElement: (tag) => ({ tag }) };
const m = await import("./web/room.js");
let messo = null;
const host = { replaceChildren: (...figli) => { messo = figli; } };
await m.fillRooms(host, {}, (k) => k, () => {});
console.log(JSON.stringify(messo.map((f) => f.textContent)));
""" % json.dumps({"server": server, "rooms": []}))
    assert detto == [chiave]
    html = (WEB / "index.html").read_text()
    assert '"room.noServer": "StratiField aspetta di sapere a quale server' in html
    assert "?server=…&room=…" in html
