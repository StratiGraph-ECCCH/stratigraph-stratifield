"""A CHE COSA SI LEGA UNA FOTO (MICRO la foto si collega e si ritira, 23 dic 2026).

E.D., 22 dicembre 2026: la foto si deve poter collegare **anche ad altro oltre
alle unità stratigrafiche**. Fino a qui il pannello di «altro numero» offriva
solo le unità (`room/units`), e lo strumento (`tools.attach_photo_to_su`)
legava la risorsa a qualunque id gli arrivasse, senza chiedere se quel nodo
potesse riceverla.

## CHI DECIDE: IL DATAMODEL DI s3Dgraphy, NON QUESTO FILE

L'arco è `has_linked_resource` (connections datamodel, CIDOC P67 refers to,
CRMdig L19 stores). Le classi che possono esserne la SORGENTE stanno in
`allowed_connections.source`, e la gerarchia delle classi in
`node_registry.generated.json` (`parent`): un tipo può ricevere una foto se
una delle sue classi antenate è fra le sorgenti, e `node_type_restrictions`
non gliela toglie (`denied_edges`). Letto una volta, dal datamodel che questo
nodo usa: il giorno che s3Dgraphy allarga o stringe l'arco, il pannello segue.

Misurato su dev231 (connections 1.6.x, data model 1.6.83): ricevono una foto
le unità stratigrafiche (tutta la famiglia `StratigraphicNode`: US, USV, USD,
e i reperti SF/RSF/VSF), i documenti (`DocumentNode`), i luoghi
(`LocationNodeGroup`: sito, area, saggio), le unità di paesaggio (UT, UT0,
distretto), e i modelli e le regioni d'annotazione. **Non** la riceve il
campione (`SampleNode`): ha `has_documentation` verso un documento, non una
risorsa. Il sacchetto non è un nodo (`s3dgraphy.sampling`: è una proprietà
`finds_count` dell'unità). Le due mancanze sono nel referto come proposta per
E.D.: qui non si aggiunge nessun arco.

## CHE COSA SI OFFRE NEL CAMPO

Il datamodel dice che cosa è *permesso*; il pannello offre ciò che *serve* a
chi scava, raggruppato per tipo: unità, reperti, documenti, luoghi, unità di
paesaggio. Le parti interne del paradato (proprietà, estrattori,
combinatori), i modelli 3D e le regioni d'annotazione sono permessi e non si
offrono dal telefono: si legano dove si costruiscono (EMStudio). Ogni gruppo
passa comunque dal datamodel: un tipo che l'arco non ammette più sparisce dal
pannello anche se il gruppo resta qui.
"""

from __future__ import annotations

import json
import pathlib
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

#: L'arco con cui una risorsa fotografica si lega al nodo che documenta.
PHOTO_EDGE = "has_linked_resource"

#: I gruppi del pannello, nell'ordine in cui si mostrano.
GROUPS = ("unit", "find", "document", "place", "landscape")


def _config_dir() -> pathlib.Path:
    import s3dgraphy
    return pathlib.Path(s3dgraphy.__file__).parent / "JSON_config"


@lru_cache(maxsize=1)
def _model() -> Dict[str, Any]:
    """La gerarchia delle classi, le sorgenti dell'arco, le restrizioni."""
    base = _config_dir()
    registry = json.loads((base / "node_registry.generated.json")
                          .read_text(encoding="utf-8"))["node_types"]
    connections = json.loads((base / "s3Dgraphy_connections_datamodel.json")
                             .read_text(encoding="utf-8"))
    edge = (connections.get("edge_types") or {}).get(PHOTO_EDGE) or {}
    sources = set((edge.get("allowed_connections") or {}).get("source") or [])
    by_type: Dict[str, str] = {}
    for cls, info in registry.items():
        kind = (info or {}).get("node_type")
        if kind:
            by_type.setdefault(str(kind), cls)
        by_type.setdefault(cls, cls)
    return {"registry": registry, "sources": sources, "by_type": by_type,
            "restrictions": connections.get("node_type_restrictions") or {}}


def classes_of(node_type: str) -> List[str]:
    """La classe di un `node_type` e le sue antenate, dalla più vicina."""
    model = _model()
    cls = model["by_type"].get(str(node_type or ""))
    out: List[str] = []
    while cls and cls in model["registry"] and cls not in out:
        out.append(cls)
        cls = (model["registry"][cls] or {}).get("parent")
    return out


def edge_for(node: Optional[Dict[str, Any]]) -> Optional[str]:
    """L'arco con cui una foto si lega a questo nodo, o None se il datamodel
    non lo prevede per il suo tipo."""
    if not node:
        return None
    kind = str(node.get("node_type") or "")
    ancestors = classes_of(kind)
    if not ancestors or not (set(ancestors) & _model()["sources"]):
        return None
    rule = _model()["restrictions"].get(kind) or {}
    if PHOTO_EDGE in (rule.get("denied_edges") or []):
        return None
    #: un `allowed_edges` con `scope` stringe solo quella famiglia di archi
    #: (USNt: solo le relazioni stratigrafiche); senza `scope` stringe tutto
    if rule.get("allowed_edges") and not rule.get("scope") \
            and PHOTO_EDGE not in rule["allowed_edges"]:
        return None
    return PHOTO_EDGE


def _named(node: Dict[str, Any]) -> str:
    """Il nome come è scritto (la testa prima di « — »)."""
    return str(node.get("name") or node.get("id") or "").split(" — ")[0].strip()


def group_of(node: Dict[str, Any]) -> Optional[str]:
    """In quale gruppo del pannello sta un nodo, o None se non si offre."""
    from .conversazione import is_message
    from .unita import is_unit

    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    if is_message(node) or data.get("removed") or edge_for(node) is None:
        return None
    ancestors = classes_of(str(node.get("node_type") or ""))
    if is_unit(node):
        return "find" if any("SpecialFind" in c for c in ancestors[:1]) else "unit"
    if "DocumentNode" in ancestors:
        return "document"
    if "LocationNodeGroup" in ancestors:
        return "place"
    if "LandscapeUnitNode" in ancestors:
        return "landscape"
    return None


def photo_targets(section: Dict[str, Any]) -> List[Dict[str, Any]]:
    """I nodi della stanza a cui si può legare una foto, per gruppo e per nome:
    `[{id, name, group, node_type}]`."""
    out = []
    for node in section.get("nodes") or []:
        group = group_of(node)
        if group is None:
            continue
        out.append({"id": str(node.get("id")), "name": _named(node),
                    "group": group, "node_type": str(node.get("node_type") or "")})
    order = {g: i for i, g in enumerate(GROUPS)}
    out.sort(key=lambda t: (order[t["group"]], _natural(t["name"])))
    return out


def _natural(text: str) -> Tuple[Any, ...]:
    import re
    return tuple(int(p) if p.isdigit() else p.casefold()
                 for p in re.split(r"(\d+)", text))
