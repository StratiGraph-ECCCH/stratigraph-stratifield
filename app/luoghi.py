"""«NUOVA AREA»: UN LUOGO SI CREA DALLA SCRIVANIA (MICRO «le tre porte spente»,
25 dicembre 2026).

Fino a oggi la sezione «Scavo» leggeva l'albero dal grafo e basta. Adesso un
luogo si crea: un `LocationNodeGroup` col suo livello, sotto un luogo padre,
con le operazioni CRDT della stanza firmate da chi lavora.

## CHE COSA DICE IL DATAMODEL, E DA DOVE LO SI LEGGE

* **I livelli** sono i concetti del vocabolario `em-place-level` (datamodel
  dei nodi 1.6.47, MICRO-J §B3: «the levels a recording sheet writes have a
  citable identity in the module em-place-level»), vendorizzato in
  `vocabolari/em-place-level.json` da `sync-schede.sh`: sito, area, saggio,
  settore, quadrato, ambiente — con le etichette in en e it.
* **Il piano** (`kind`) di ciascun livello lo dice s3Dgraphy: per `sito`
  `hdto.make_site_place` (toponym), per gli altri la mappatura pyArchInit che
  l'importer usa (`place_level` → `location_kind`: area, settore, saggio,
  quadrato study; ambiente functional). Un livello di cui s3Dgraphy non dice
  il piano non si offre.
* **L'arco** è `is_in_location`, dal luogo figlio al padre (P89 falls within:
  «a LocationNodeGroup can itself be is_in_location of another»).
* **I dati del nodo** sono quelli che la scheda US scrive per un luogo
  (`data.kind`, `data.level`): così una scheda che nomina quell'area la
  ritrova per nome invece di farne un'altra.

## LA REGOLA DI E.D.: UN GRAFO PER SITO

I saggi sono luoghi dentro il grafo del sito, mai grafi separati. Quindi: un
sito si crea solo se la stanza non ne ha già uno, e senza padre; ogni altro
luogo vuole un padre che sia un luogo della stanza. L'id del sito è quello di
`hdto.site_place_id` (lo stesso del proiettore e di `declare_hdto`: un nodo
solo); gli altri `stable_id(tipo, padre, livello, nome)`, così lo stesso luogo
chiesto due volte è la stessa operazione.

Il nome come è scritto: gli spazi dentro restano, quelli in fondo si tolgono
(regola del 4 dicembre).
"""

from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

VOCABULARY = pathlib.Path(__file__).resolve().parent.parent / "vocabolari" / "em-place-level.json"
SITE = "sito"
PLACE_TYPE = "LocationNodeGroup"
EDGE = "is_in_location"


class LuogoError(ValueError):
    """Un luogo che non si può creare, con la frase per chi lo chiede."""


def _kinds() -> Dict[str, str]:
    """`{livello: piano}` da s3Dgraphy."""
    out: Dict[str, str] = {}
    try:
        from s3dgraphy.mappings import mapping_registry
        mapping = mapping_registry.load_mapping("pyarchinit_us_mapping", "pyarchinit") or {}
        for cfg in (mapping.get("column_mappings") or {}).values():
            if cfg.get("node_type") == PLACE_TYPE and cfg.get("place_level"):
                out[str(cfg["place_level"])] = str(cfg.get("location_kind") or "study")
    except Exception:                                            # noqa: BLE001
        pass
    try:
        from s3dgraphy import hdto
        site = hdto.make_site_place("_")
        out[str(site.attributes.get("level") or SITE)] = str(site.attributes.get("kind"))
    except Exception:                                            # noqa: BLE001
        pass
    return out


def levels() -> List[Dict[str, Any]]:
    """I livelli che si possono creare, nell'ordine dal più largo: `{level,
    kind, labels: {en, it}, uri}`."""
    try:
        vocab = json.loads(VOCABULARY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    kinds = _kinds()
    base = str(vocab.get("uri") or "")
    found: Dict[str, Dict[str, Any]] = {}
    for c in vocab.get("concepts") or []:
        uri = str(c.get("concept") or "")
        key = uri[len(base):] if base and uri.startswith(base) else uri.rsplit("/", 1)[-1]
        if key in kinds:
            found[key] = {"level": key, "kind": kinds[key], "uri": uri,
                          "labels": dict(c.get("labels") or {})}
    order = ["sito", "area", "settore", "saggio", "quadrato", "ambiente"]
    return sorted(found.values(),
                  key=lambda x: (order.index(x["level"]) if x["level"] in order else 99,
                                 x["level"]))


def _live(section: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {str(n.get("id")): n for n in section.get("nodes") or []
            if n.get("node_type") == PLACE_TYPE
            and not ((n.get("data") or {}).get("removed"))}


def _data(node: Dict[str, Any]) -> Dict[str, Any]:
    return node.get("data") if isinstance(node.get("data"), dict) else {}


def _parent_of(section: Dict[str, Any], places: Dict[str, Dict[str, Any]], pid: str) -> str:
    for e in section.get("edges") or []:
        if (e.get("edge_type") == EDGE and str(e.get("source")) == pid
                and str(e.get("target")) in places
                and not (e.get("attributes") or {}).get("removed")
                and not (e.get("data") or {}).get("removed")):
            return str(e.get("target"))
    return ""


@dataclass
class Piano:
    node: Dict[str, Any]
    ops: List[Dict[str, Any]] = field(default_factory=list)
    parent: Optional[Dict[str, Any]] = None


def plan_place(section: Dict[str, Any], name: str, level: str, parent: str = "", *,
               ts: str) -> Piano:
    """Le operazioni che creano il luogo, o `LuogoError` con la frase."""
    from s3dgraphy import api
    from s3dgraphy.crdt import _section_language

    from .contract import stable_id
    from .tools import edge_id_for

    name = str(name or "").rstrip()
    if not name.strip():
        raise LuogoError("Al luogo serve un nome.")
    name = name.strip()
    known = {x["level"]: x for x in levels()}
    if level not in known:
        raise LuogoError(f"«{level}» non è un livello di luogo che il datamodel dichiari "
                         f"({', '.join(known) or 'nessuno'}).")
    places = _live(section)
    parent = str(parent or "").strip()
    if level == SITE:
        if parent:
            raise LuogoError("Il sito non sta dentro un altro luogo della stanza: "
                             "è la radice dello scavo.")
        already = [p for p in places.values() if _data(p).get("level") == SITE]
        if already:
            raise LuogoError(
                f"Questa stanza ha già un sito («{already[0].get('name')}»): un grafo per "
                f"sito, i saggi e le aree stanno dentro di lui.")
        from s3dgraphy import hdto
        node_id = hdto.site_place_id(name)
        father = None
    else:
        if not parent:
            raise LuogoError("Un luogo che non è il sito sta dentro un altro luogo: "
                             "scegli dove.")
        father = places.get(parent)
        if father is None:
            raise LuogoError("Il luogo scelto come padre non è (più) nella stanza.")
        for pid, p in places.items():
            if (str(p.get("name") or "").strip() == name and _data(p).get("level") == level
                    and _parent_of(section, places, pid) == parent):
                raise LuogoError(f"In «{father.get('name')}» c'è già un luogo «{name}» "
                                 f"di questo livello.")
        node_id = stable_id(PLACE_TYPE, parent, level, name)
    lang = _section_language(section or {}) or "und"
    node = {"id": node_id, "node_type": PLACE_TYPE, "name": name,
            "data": {"kind": known[level]["kind"], "level": level, "lang": lang}}
    ops = [api.make_op("add_node", id=node_id, node=node, ts=ts)]
    if father is not None:
        ops.append(api.make_op("add_edge", id=edge_id_for(node_id, EDGE, parent),
                               source=node_id, edge_type=EDGE, target=parent, ts=ts))
    return Piano(node=node, ops=ops, parent=father)
