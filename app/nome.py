"""Il nome di una persona lo decide la persona; ORCID lo suggerisce.

E.D., 2 gennaio 2027, dalla chat del server (regola per tutto l'ecosistema,
dopo `stratigraph-server` 91abdb2): il nodo non riscrive più il nome con quello
di ORCID, lo tiene come **proposta** (`name_proposal` di `GET /v1/me/profile`) e
chi gestisce il nodo la accetta o la lascia. StratiField faceva ancora la cosa
vecchia: il `name` del gettone (che il realm riempie con ORCID) passava per il
nome della persona, nella firma sulla pagina, nella coda e nella carta d'identità
di un modello.

Adesso il nome è quello che il nodo tiene (`GET /v1/me/profile`, chiesto con la
firma di chi parla e a nessun altro indirizzo che il server dell'ambiente);
quello del gettone resta soltanto se il nodo tace o non conosce la persona. La
proposta si mostra a parte, per la persona stessa. Accettarla o lasciarla è di
chi gestisce il nodo, nella console del nodo: StratiField non ha una vista per
chi gestisce e non scrive mai quella scelta.
"""

from __future__ import annotations

from typing import Any, Dict

from . import nodo


def _text(value: Any) -> str:
    return str(value or "").strip()


def reduce(profile: Any) -> Dict[str, Any]:
    """Del profilo del nodo, soltanto il nome e la proposta. La porta
    (`door`) e gli omonimi (`same_name`) sono di chi gestisce, non li passiamo."""
    if not isinstance(profile, dict):
        return {"known": False, "name": "", "proposal": None}
    name = _text(profile.get("name"))
    proposal = profile.get("name_proposal")
    shown = None
    if isinstance(proposal, dict) and _text(proposal.get("name")) and proposal.get("waiting", True):
        shown = {"name": _text(proposal.get("name")),
                 "current": _text(proposal.get("current")) or name,
                 "source": _text(proposal.get("source")) or "orcid"}
        if proposal.get("at"):
            shown["at"] = _text(proposal.get("at"))
    return {"known": bool(name), "name": name, "name_from": _text(profile.get("name_from")),
            "managed_by": _text(profile.get("managed_by")), "proposal": shown}


def of_person(server: str, bearer: str) -> Dict[str, Any]:
    """Il nome che il nodo tiene per chi presenta `bearer`, e la proposta di
    ORCID se aspetta. Un nodo che non risponde, o non ha la rotta (un nodo di
    ieri), o non conosce la persona: `known` falso, e chi chiama ricade sul
    gettone."""
    if not server or not bearer:
        return reduce(None)
    try:
        status, payload = nodo.TRANSPORT("GET", f"{server.rstrip('/')}/v1/me/profile",
                                         None, bearer)
    except nodo.NodeError:
        return reduce(None)
    return reduce(payload) if status == 200 else reduce(None)
