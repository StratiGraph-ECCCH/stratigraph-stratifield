"""«Apri in EMStudio» anche dove l'app desktop non c'è (MICRO la serie vista
dall'iPad, 23 dic 2026, punto 1).

La prova con l'iPad: «Apri la stanza in EMStudio» mandava sempre a
`stratigraph://open?…`, che esiste solo dove è installato EMStudio desktop, e
Safari rispondeva «l'indirizzo non è valido». Il nodo serve EMStudio web su
`/em/studio/`, e `EMStudio/frontend/src/handoff.ts::handoffFromLocation` legge
già `?server=&room=&node=` sulla pagina. Adesso le strade sono due, «(app)» e
«(web)», e su iPhone, iPad e Android quella in evidenza è la web.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.sorgenti import HA_NODE, esegui   # noqa: E402
from tests.test_field_signature import LOCALES   # noqa: E402

WEB = Path(__file__).resolve().parent.parent / "web"

pytestmark = pytest.mark.skipif(not HA_NODE, reason="node non c'è")


def _links(server, room, node="", origin="https://nodo.example"):
    return esegui(
        "const m = await import('./web/mappa.js');"
        f"console.log(JSON.stringify(m.emStudioLinks({json.dumps(server)}, {json.dumps(room)},"
        f" {json.dumps(node)}, {json.dumps(origin)})));")


def test_LE_DUE_STRADE_portano_alla_stessa_stanza():
    links = _links("https://nodo.example", "scavo-cs03", "US42")
    assert links["app"] == ("stratigraph://open?server=https%3A%2F%2Fnodo.example"
                            "&room=scavo-cs03&node=US42")
    # la web: EMStudio del NODO, con i parametri che `handoffFromLocation` legge
    assert links["web"] == ("https://nodo.example/em/studio/?server=https%3A%2F%2Fnodo.example"
                            "&room=scavo-cs03&node=US42")


def test_la_strada_web_e_sul_nodo_che_serve_la_pagina_e_non_porta_firme():
    links = _links("https://em.example.org", "r", "", "https://campo.local:8443")
    assert links["web"].startswith("https://campo.local:8443/em/studio/?")
    assert "node=" not in links["web"]
    for secret in ("token", "ticket", "code", "access_token", "refresh_token"):
        assert f"{secret}=" not in links["web"] and f"{secret}=" not in links["app"]


def test_senza_stanza_nessuna_strada():
    assert _links("", "r") is None and _links("https://x", "") is None


@pytest.mark.parametrize("ua, platform, touch, web", [
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X)", "iPhone", 5, True),
    ("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)", "iPad", 5, True),
    # iPadOS si presenta come un Mac: lo tradisce il tocco
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605", "MacIntel", 5, True),
    ("Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/131 Mobile", "Linux armv8l", 5, True),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/131", "MacIntel", 0, False),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131", "Win32", 0, False),
])
def test_sul_telefono_e_sul_tablet_la_strada_in_evidenza_e_la_web(ua, platform, touch, web):
    got = esegui(
        "const m = await import('./web/mappa.js');"
        f"console.log(JSON.stringify(m.prefersWeb({{userAgent: {json.dumps(ua)},"
        f" platform: {json.dumps(platform)}, maxTouchPoints: {touch}}})));")
    assert got is web


def test_i_tre_posti_offrono_le_due_strade():
    """La mappa, l'ispettore della scheda e «Altrove» alla scrivania: ognuno
    ha «(app)» e «(web)», con la stessa funzione."""
    mappa = (WEB / "mappa.js").read_text(encoding="utf-8")
    scrivania = (WEB / "scrivania.js").read_text(encoding="utf-8")
    assert '"act.open_em_app"' in mappa and '"act.open_em_web"' in mappa
    assert "stratigraph://open?" in mappa
    assert "/em/studio/?" in mappa
    # la mappa, l'ispettore della scheda (`openSection`) e «Altrove»
    assert mappa.count("...emStudioWays()") == 2
    assert "...emStudioWays()" in scrivania
    # ognuno passa la strada scelta a `openIn`
    assert mappa.count("onOpen(tool, target, m, way)") == 1
    assert "openIn(tool, { id: unit.id, name: unit.name }, last, way)" in mappa
    assert 'openIn("emstudio", null, null, way)' in scrivania


def test_le_parole_sono_affermative_e_in_italiano():
    assert LOCALES["it"]["act.open_em_app"] == "Apri in EMStudio (app)"
    assert LOCALES["it"]["act.open_em_web"] == "Apri in EMStudio (web)"
    assert LOCALES["en"]["act.open_em_app"] == "Open in EMStudio (app)"
    assert LOCALES["en"]["act.open_em_web"] == "Open in EMStudio (web)"
