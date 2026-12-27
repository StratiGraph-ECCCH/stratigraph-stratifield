"""IL FILE IN VIAGGIO (MICRO «origini sempre e file in viaggio», 27 dicembre
2026; la nota della chat del server, StratiGraph Server 1.6.0.dev181).

Con la consegna «solo il grafo, con poca linea» un nodo riceve la stanza
subito e i byte dei file al giro pieno successivo. In quella finestra la stanza
CITA un file che il nodo non ha ancora, e il server lo dice: resta `404` — il
byte qui non c'è — ma il corpo porta

    {"state": "in_transit", "room": "scavo-2027",
     "home": {"node": "pi-campo", "room": "podere-sette" | null,
              "since": "2026-12-27T03:51:12Z" | ""}}

e, per `HEAD`, le intestazioni `X-EM-State: in_transit`, `X-EM-From-Node`,
`X-EM-From-Room` (assente se la stanza non è detta), `X-EM-Since` (assente se
non c'è). Un file davvero mancante risponde come sempre, senza `state`.

Qui: riconoscerlo (`transit_of`, si legge SOLO `state`, mai la prosa di
`detail`, che può cambiare) e ridirlo alla pagina nella stessa forma
(`response`), così la scheda della foto e il visore del modello mostrano un
segno d'attesa e «In arrivo da …» invece del file mancante. Niente si tiene
in memoria: quando i byte arrivano il server risponde 200, e la pagina rifà
la domanda al prossimo disegno.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

STATE = "in_transit"
#: le intestazioni della forma `HEAD` (del server, e ridette da qui)
H_STATE, H_NODE, H_ROOM, H_SINCE = "X-EM-State", "X-EM-From-Node", "X-EM-From-Room", "X-EM-Since"


def _header(headers: Any, name: str) -> str:
    if headers is None:
        return ""
    try:
        value = headers.get(name)
        if value is None:
            value = headers.get(name.lower())
    except Exception:                              # noqa: BLE001 — intestazioni strane
        return ""
    return str(value or "").strip()


def transit_of(status: int, body: Any = None,
               headers: Optional[Mapping[str, str]] = None) -> Optional[Dict[str, Any]]:
    """Il segno «in viaggio» di una risposta del server, o `None`.

    `{state, room, home: {node, room (None se non detta), since ("" se non
    c'è)}}`. Solo per un `404`, e solo da `state` (o `X-EM-State`): un 404
    senza è il file mancante di sempre. Pura."""
    if int(status or 0) != 404:
        return None
    if isinstance(body, dict) and body.get("state") == STATE:
        home = body.get("home") if isinstance(body.get("home"), dict) else {}
        return {"state": STATE, "room": str(body.get("room") or ""),
                "home": {"node": str(home.get("node") or ""),
                         "room": (str(home["room"]) if home.get("room") else None),
                         "since": str(home.get("since") or "")}}
    if _header(headers, H_STATE) == STATE:
        return {"state": STATE, "room": "",
                "home": {"node": _header(headers, H_NODE),
                         "room": _header(headers, H_ROOM) or None,
                         "since": _header(headers, H_SINCE)}}
    return None


def headers_of(transit: Dict[str, Any]) -> Dict[str, str]:
    """Le intestazioni della forma `HEAD`, per chi ridice il segno. Pura."""
    home = transit.get("home") or {}
    out = {H_STATE: STATE, H_NODE: str(home.get("node") or "")}
    if home.get("room"):
        out[H_ROOM] = str(home["room"])
    if home.get("since"):
        out[H_SINCE] = str(home["since"])
    return out


def response(transit: Dict[str, Any], what: str = "file"):
    """Il 404 «in viaggio» per la pagina: il corpo del server (`state`,
    `room`, `home`) con una `detail` nostra, e le intestazioni di `HEAD`."""
    from fastapi.responses import JSONResponse
    home = transit.get("home") or {}
    detail = (f"Questo {what} è in viaggio, non perduto: i byte sono ancora a "
              f"«{home.get('node') or '?'}» e arrivano col prossimo giro pieno.")
    return JSONResponse(status_code=404,
                        content={"detail": detail, "state": STATE,
                                 "room": transit.get("room") or "", "home": dict(home)},
                        headers=headers_of(transit))
