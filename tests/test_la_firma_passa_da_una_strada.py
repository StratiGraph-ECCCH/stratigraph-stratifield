"""Ogni lettura firmata passa da una strada sola (MICRO l'iPhone sul banco, 22 dic 2026).

Misurato sul banco Mac↔Pi con l'iPhone: `GET /v1/to-review` rispondeva **401** a
ogni lettura, mentre `/v1/room/units`, `/v1/room/choices`, `/v1/schede…`
rispondevano 200. `shell.js::loadReview` chiamava `fetch` senza
`Authorization`. Non era l'unica: `widgets.loadRoom`, le proposte del numero e
il numero stesso mettevano la firma a mano, con il token del momento e senza il
rinnovo né il secondo tentativo su un 401.

La regola, da adesso: una richiesta a una rotta firmata del nodo (tutto `/v1/`
tranne le rotte pubbliche dichiarate in `app/main.py` con `@public`) passa da
`SG.request` — la funzione della pagina che mette chi, dove, il rinnovo e il
secondo tentativo — o da `widgets.ask`, che la chiama. Nessuna `fetch` sua.

L'unica eccezione dichiarata è il congedo di `room.js` (`keepalive: true`): alla
chiusura della pagina non c'è tempo per rinnovare un token, e la richiesta porta
la firma di `SG.headers()`.
"""

from __future__ import annotations

import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import sorgenti                                        # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def _rotte_pubbliche() -> list[str]:
    """Le rotte `/v1/` pubbliche, lette da `app/main.py` (`@public.get`)."""
    main = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    rotte = re.findall(r'@public\.get\("(/v1/[^"{]*)', main)
    assert "/v1/schede" in rotte and "/v1/auth-config" in rotte, rotte
    return rotte


#: le rotte che NON possono portare una firma, perché sono quelle che la danno
#: (1 gennaio 2027, MICRO le quattro frasi d'accesso): l'ingresso col cognome sul
#: nodo da campo e il suo rinnovo. Sono POST pubblici, e la guardia legge solo i
#: GET: si nominano qui, una per una, e non si allarga la lettura.
ANONIME_PER_NATURA = ("/v1/field-sign-in",)


def _pubblica(path: str, pubbliche: list[str]) -> bool:
    if any(path.rstrip("/") == p or path.startswith(p + "/") for p in ANONIME_PER_NATURA):
        return True
    return any(path.rstrip("/") == p.rstrip("/")
               or path.startswith(p.rstrip("/") + "/") for p in pubbliche)


def _sorgenti_della_pagina():
    for f in sorted(WEB.glob("*.js")):
        if f.name == "sw.js":
            continue
        yield f.name, sorgenti.senza_prosa(f.read_text(encoding="utf-8"))
    pagina = (WEB / "index.html").read_text(encoding="utf-8")
    yield "index.html", pagina


def _fetch_firmate_a_mano():
    """`(file, rotta, testo)` per ogni `fetch(` che nomina una rotta firmata."""
    pubbliche = _rotte_pubbliche()
    trovate = []
    for nome, js in _sorgenti_della_pagina():
        for m in re.finditer(r"\bfetch\(", js):
            testo = js[m.start():m.start() + 260]
            # l'indirizzo è il primo argomento, e sta sulla prima riga: fino
            # alla prima virgola
            rotta = re.search(r"(/v1/[A-Za-z0-9_\-/]*)",
                              testo.splitlines()[0].split(",")[0])
            if not rotta:
                continue
            path = rotta.group(1)
            if _pubblica(path, pubbliche):
                continue
            if "keepalive: true" in testo:
                continue
            trovate.append((nome, path, testo.splitlines()[0]))
    return trovate


def test_NESSUNA_fetch_A_UNA_ROTTA_FIRMATA_fuori_dalla_strada():
    trovate = _fetch_firmate_a_mano()
    assert trovate == [], "\n".join(f"{n}: {p} — {t}" for n, p, t in trovate)


def test_to_review_PASSA_DALLA_STRADA_FIRMATA():
    """Il caso misurato sul banco, nominato."""
    shell = sorgenti.senza_prosa((WEB / "shell.js").read_text(encoding="utf-8"))
    corpo = shell[shell.index("async function loadReview"):]
    corpo = corpo[:corpo.index("\n}\n")]
    assert 'ask("/v1/to-review"' in corpo, corpo
    assert "fetch(" not in corpo


def test_LA_GUARDIA_MORDE():
    """La guardia trova una `fetch` firmata a mano, e lascia passare una pubblica."""
    pubbliche = _rotte_pubbliche()
    assert "/v1/schede" in pubbliche
    finto = 'const a = await fetch(`${SG().node}/v1/to-review`, {});\n'
    m = re.search(r"(/v1/[A-Za-z0-9_\-/]*)", finto.split(",")[0])
    assert m and m.group(1) == "/v1/to-review"
    assert not _pubblica(m.group(1), pubbliche)
    assert _pubblica("/v1/schede/us/numero", pubbliche)
    assert not _pubblica("/v1/scheda/us/unita", pubbliche)


@pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")
def test_ask_USA_SG_request_e_ripiega_con_la_firma():
    """`widgets.ask`, eseguita: con la pagina passa da `SG.request`; senza,
    la `fetch` di ripiego porta la firma."""
    detto = sorgenti.esegui("""
const chiamate = [];
globalThis.window = { SG: { request: async (p, i) => { chiamate.push(["request", p]); return { ok: true }; } } };
const m = await import("./web/widgets.js");
await m.ask("/v1/to-review", {});
globalThis.window = { SG: { node: "http://n", token: "T" } };
globalThis.fetch = async (url, init) => { chiamate.push(["fetch", url, init.headers.Authorization]); return { ok: true }; };
await m.ask("/v1/to-review", { headers: { Accept: "application/json" } });
console.log(JSON.stringify(chiamate));
""")
    assert detto == [["request", "/v1/to-review"],
                     ["fetch", "http://n/v1/to-review", "Bearer T"]]
