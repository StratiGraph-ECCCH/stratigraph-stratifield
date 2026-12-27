"""LA COLLOCAZIONE PORTA SEMPRE LE SUE ORIGINI (decisione di E.D., 27 dicembre
2026, 10:26; MICRO «origini sempre e file in viaggio»).

Quando StratiField scrive la collocazione di un modello — un
`RegistrationTransformNode` — scrive da dove viene ognuna delle quattro
componenti: scala, messa in piano, orientamento, posizione. L'origine è
`control` (punti di controllo), `prior` (misurata, CON il sensore: `lidar`,
`imu_gravity`, `compass`, `gnss`, `measured_distance`) o `arbitrary`
(dichiarata tale). Se anche una sola non si sa, la collocazione NON si
scrive: il modello resta un documento, e si colloca dopo, a mano.

Il perché: lo Spazio di EMStudio, con il giudice di s3Dgraphy
(`s3dgraphy.photogrammetry.admission.space_admission`, dalla 1.6.0.dev247),
mostra solo ciò che sta dove dice di stare. Una collocazione senza origini il
giudice la rifiuta e il modello risulta «da completare», invisibile; un
modello senza nessuna collocazione segue invece la sua strada («non detta»).
Scrivere a metà vuol dire nascondere il modello a chi lo cerca.

Qui ci sono due cose sole, e nessuna copia del giudice:

* `missing` — quali componenti di una collocazione detta non hanno
  un'origine completa (la carta, prima di scriverla);
* `without_origins` — la guardia sulla delta: ogni registrazione che sta per
  entrare nella stanza ha le quattro origini, o la delta non si scrive.

Il giudice vero (`api.space_admission`) lo si chiede DOPO, per dire alla
persona se EMStudio mostrerà il modello: è un'altra domanda (quanto basta per
lo Spazio, che dipende dalla stanza georeferenziata o no), non questa.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Tuple

#: le quattro componenti, nell'ordine di s3Dgraphy
COMPONENTS: Tuple[str, ...] = ("scale", "levelling", "orientation", "position")
#: le origini che contano come dette
ORIGINS: Tuple[str, ...] = ("control", "prior", "arbitrary")
#: il tipo di nodo di una registrazione (`RegistrationTransformNode.to_dict`)
NODE_TYPE = "registration_transform"


def _complete(origin: Any, sensor: Any) -> bool:
    if origin not in ORIGINS:
        return False
    # una misura dice con che cosa: «prior» senza sensore non è un'origine
    return origin != "prior" or bool(str(sensor or "").strip())


def missing(placement: Dict[str, Any]) -> List[str]:
    """Le componenti di una collocazione `{componente: {origin, sensor}}` senza
    un'origine completa, nell'ordine di `COMPONENTS`. `[]`: tutte e quattro
    dette. Pura."""
    out: List[str] = []
    for c in COMPONENTS:
        said = (placement or {}).get(c)
        said = said if isinstance(said, dict) else {}
        if not _complete(said.get("origin"), said.get("sensor")):
            out.append(c)
    return out


def without_origins(nodes: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Le registrazioni fra `nodes` (nodi di una delta, forma em.json) a cui
    manca l'origine di almeno una componente: `[{id, missing}]`. `[]`: si può
    scrivere. Pura."""
    out: List[Dict[str, Any]] = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        if (node.get("node_type") or node.get("type")) != NODE_TYPE:
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        gaps = [c for c in COMPONENTS
                if not _complete(data.get(f"{c}_origin"), data.get(f"{c}_sensor"))]
        if gaps:
            out.append({"id": str(node.get("id") or ""), "missing": gaps})
    return out


#: i nomi delle componenti nelle frasi del nodo (la pagina ha i suoi, in
#: `STRINGS`: «Messa in piano» è il nome di E.D., 27 dic 2026, 08:22)
NAMES_IT = {"scale": "scala", "levelling": "messa in piano",
            "orientation": "orientamento", "position": "posizione"}


def named(components: Iterable[str]) -> str:
    """«scala, messa in piano e posizione». Pura."""
    words = [NAMES_IT.get(c, c) for c in components]
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " e " + words[-1]
