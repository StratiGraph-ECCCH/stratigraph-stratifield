"""La porta di ingresso del nodo da campo: cognome (o iD) e password.

E.D., 1 gennaio 2027, MICRO le quattro frasi d'accesso (dallo studio «chi sono
e dove lavoro»): la schermata d'ingresso di StratiField mostra le stesse
quattro frasi di EMStudio, scelte dal codice `reason` che il nodo manda
(`stratigraph-server` 85a96a3: `not_listed`, `wrong_password`, `first_time`,
`must_choose`, più `too_many` e `same_name`).

Il browser non parla con il nodo: parla con StratiField, che gira la domanda al
server che il nodo ha nell'ambiente (`EM_SERVER_URL`, mai un indirizzo scritto
dalla pagina: non è una porta per far chiedere a StratiField un indirizzo
qualunque). Qui passano soltanto tre cose:

* la carta del nodo, ridotta a ciò che serve alla porta (`GET /v1/node`):
  il tipo, di chi è figlio, chi lo gestisce, se si entra col nome;
* `POST /v1/field-sign-in` e il suo rinnovo, **senza toccarli**: stato e corpo
  del nodo tornano com'erano. La password non si registra, non si conserva e
  non si scrive nel log.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Tuple

from . import carta, nodo

log = logging.getLogger("stratifield.ingresso")

#: i tipi che il nodo dichiara sulla carta
KINDS = ("field", "institutional", "personal")


def _page(url: Any) -> str:
    """The address of the node's page that lets a person choose a password
    (`sign_in.choose_password_url`, agreed with the server, 1 Jan 2027). Only an
    http(s) address passes: the button opens it, so anything else is no button."""
    text = str(url or "").strip()
    return text if text.lower().startswith(("https://", "http://")) else ""


def entrance(server: str) -> Dict[str, Any]:
    """Ciò che la porta deve sapere del nodo. Una carta che manca, o che non
    dice niente di tutto questo, è un nodo di ieri: `field_sign_in` falso e la
    porta resta com'era."""
    found = carta.card(server) if server else {}
    sign = found.get("sign_in") if isinstance(found.get("sign_in"), dict) else {}
    kind = str(found.get("kind") or "").strip()
    return {
        "kind": kind if kind in KINDS else "",
        "parent": str(found.get("parent") or "").strip(),
        "managed_by": str(found.get("managed_by") or "").strip(),
        "name": str(found.get("name") or "").strip(),
        "field_sign_in": bool(sign.get("by_name")) and sign.get("regime") == "field",
        "min_length": sign.get("min_length") if isinstance(sign.get("min_length"), int) else None,
        "choose_password_url": _page(sign.get("choose_password_url")),
    }


def forward(server: str, path: str, body: Dict[str, Any]) -> Tuple[int, Any]:
    """`(stato, corpo)` del nodo, tali e quali. Un nodo che non risponde è
    `nodo.NodeError`: chi chiama lo dice con parole sue."""
    return nodo.TRANSPORT("POST", f"{server.rstrip('/')}{path}", body, "")
