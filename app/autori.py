"""DI CHI È UN NODO — le due forme, lette alla lettera come `authors_of`.

E.D., 30 dicembre 2026 (MICRO-SF253 e SF253b): l'autore si collega ai nodi,
mai alle caselle. Il server, convertendo una stanza, toglie `authorship.<casella>`
e scrive `has_author` sul nodo. Questo file legge **entrambe** le forme, perché
una stanza può essere nell'una o nell'altra, e la conversione avviene quando il
server decide, non quando decide StratiField.

## La regola (s3Dgraphy `resolvers/builtin_rules.py`, `authors_of`, 60b0f1ea)

* **ruolo** — un `has_author` con `attributes.role == "revisore"` dice chi ha
  *modificato*, non di chi è il nodo: il revisore non è l'autore;
* **eredità** — chi non ha un autore esplicito prende quello di chi lo regge:
  la proprietà dalla sua unità, l'unità dalla sua epoca, e in fondo l'autore
  generale del grafo (i membri `AuthorNode` del gruppo di paradati del nodo
  `graph`);
* **sostituzione** — l'autore esplicito di un nodo prende il posto di quello
  ereditato;
* **revisori** — si sommano; non tolgono l'autore e non passano alle proprietà;
* **una persona, un nodo** — due nodi con lo stesso ORCID sono una persona.

È una copia delle regole, non una dipendenza: `authors_of` non è ancora
pubblicata (la soglia resta `s3dgraphy>=1.6.0.dev253`). Quando uscirà, questo
lettore si sostituisce con `s3dgraphy.data_to_nodes.authors_of`, e il test che
confronta i due (`tests/test_l_autore_dei_nodi.py`) dice se ci sono differenze.

Questo lettore **non scrive**: la forma nuova si scrive nella fase B
(`sign_new`, `add_reviser`, `set_author`).
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

REVISER = "revisore"
AUTHOR_TYPES = ("author", "author_ai")
EPOCH_TYPE = "EpochNode"

_ORCID = re.compile(r"(\d{4})-?(\d{4})-?(\d{4})-?(\d{3}[\dXx])")


def _orcid(value: Any) -> str:
    """L'ORCID iD in forma canonica, o `""` (qualsiasi forma incollata)."""
    found = _ORCID.search(str(value or ""))
    return "-".join(found.groups()).upper() if found else ""


def is_revision(edge: Dict[str, Any]) -> bool:
    """Un `has_author` che dice chi ha *cambiato* il nodo, non di chi è."""
    return (edge.get("edge_type") == "has_author"
            and ((edge.get("attributes") or {}).get("role") == REVISER))


class Autori:
    """Una sezione letta una volta: gli indici, e `authors_of` per ogni nodo."""

    def __init__(self, section: Dict[str, Any]) -> None:
        self.nodes: Dict[str, Dict[str, Any]] = {
            str(n.get("id")): n for n in section.get("nodes") or []}
        self.out: Dict[tuple, List[str]] = {}
        self.inn: Dict[tuple, List[Dict[str, Any]]] = {}
        self._has_author: Dict[str, List[Dict[str, Any]]] = {}
        for edge in section.get("edges") or []:
            if (edge.get("data") or {}).get("removed") or \
                    (edge.get("attributes") or {}).get("removed"):
                continue
            source, kind, target = (str(edge.get("source")), edge.get("edge_type"),
                                    str(edge.get("target")))
            self.out.setdefault((source, kind), []).append(target)
            self.inn.setdefault((target, kind), []).append(edge)
            if kind == "has_author":
                self._has_author.setdefault(source, []).append(edge)
        self._graph_cache: Optional[List[str]] = None

    # ── persone ──────────────────────────────────────────────────────────
    def _person_key(self, author_id: str) -> str:
        node = self.nodes.get(author_id) or {}
        return _orcid((node.get("data") or {}).get("orcid")) or author_id

    def _one_per_person(self, ids: Iterable[str]) -> List[str]:
        first: Dict[str, str] = {}
        for author_id in ids:
            first.setdefault(self._person_key(author_id), author_id)
        return list(first.values())

    def _targets(self, node_id: str, *, revision: bool) -> List[str]:
        found = []
        for edge in self._has_author.get(node_id, ()):
            target = str(edge.get("target"))
            if is_revision(edge) != revision:
                continue
            if (self.nodes.get(target) or {}).get("node_type") in AUTHOR_TYPES:
                found.append(target)
        return self._one_per_person(found)

    def explicit(self, node_id: str) -> List[str]:
        """I `has_author` scritti SUL nodo, senza i revisori."""
        return self._targets(node_id, revision=False)

    def revisers(self, node_id: str) -> List[str]:
        """Chi ha cambiato il contenuto del nodo, a parte."""
        return self._targets(node_id, revision=True)

    def graph_authors(self) -> List[str]:
        """Gli autori generali: i membri `AuthorNode` del gruppo di paradati
        del nodo `graph` (DP-65). `graph.attributes` non si legge."""
        if self._graph_cache is None:
            found: List[str] = []
            for nid, node in self.nodes.items():
                if node.get("node_type") != "graph":
                    continue
                for group in self.out.get((nid, "has_paradata_nodegroup"), ()):
                    for edge in self.inn.get((group, "is_in_paradata_nodegroup"), ()):
                        member = str(edge.get("source"))
                        if (self.nodes.get(member) or {}).get("node_type") in AUTHOR_TYPES:
                            found.append(member)
            self._graph_cache = self._one_per_person(found)
        return self._graph_cache

    # ── l'eredità ────────────────────────────────────────────────────────
    def _masters(self, node_id: str) -> List[str]:
        """Chi regge un nodo: la proprietà, la sua unità."""
        if (self.nodes.get(node_id) or {}).get("node_type") != "property":
            return []
        own = [str(e.get("source")) for e in self.inn.get((node_id, "has_property"), ())]
        own = list(dict.fromkeys(own))
        return own or list(self.out.get((node_id, "is_in_paradata_nodegroup"), ()))

    def _epochs(self, node_id: str) -> List[str]:
        return [t for kind in ("has_first_epoch", "survive_in_epoch")
                for t in self.out.get((node_id, kind), ())
                if (self.nodes.get(t) or {}).get("node_type") == EPOCH_TYPE]

    def _above(self, node_id: str, origin: str, seen: tuple) -> Dict[str, Any]:
        """Che cosa dicono i livelli sopra: `{value, level, origin, chain}`."""
        none = {"value": None, "level": None, "origin": None, "chain": []}
        if node_id in seen:
            return none
        seen = seen + (node_id,)
        here = None if node_id == origin else self.explicit(node_id)
        if here:
            return {"value": here, "level": "node", "origin": node_id, "chain": [node_id]}
        node_type = (self.nodes.get(node_id) or {}).get("node_type")
        if node_type == EPOCH_TYPE:
            epochs: List[str] = []
        else:
            masters = self._masters(node_id)
            if masters:
                for master in masters:
                    said = self._above(master, origin, seen)
                    if said["value"]:
                        # l'autore di un'epoca o del grafo, passato per l'unità,
                        # resta di quel livello (s3Dgraphy: «a master's answer
                        # that is the graph's is the graph's»)
                        level = said["level"] if said["level"] in ("graph", "swimlane") \
                            else "master"
                        return {"value": said["value"], "level": level,
                                "origin": said["origin"],
                                "chain": [node_id] + said["chain"]}
                return self._graph_level(node_id)
            epochs = self._epochs(node_id)
        for epoch in epochs:
            mine = None if epoch == origin else self.explicit(epoch)
            if mine:
                return {"value": mine, "level": "swimlane", "origin": epoch,
                        "chain": [node_id, epoch]}
        return self._graph_level(node_id)

    def _graph_level(self, node_id: str) -> Dict[str, Any]:
        general = self.graph_authors()
        if not general:
            return {"value": None, "level": None, "origin": None, "chain": []}
        root = next((n for n, node in self.nodes.items()
                     if node.get("node_type") == "graph"), None)
        return {"value": general, "level": "graph", "origin": root,
                "chain": [node_id] + ([root] if root else [])}

    # ── la risposta ──────────────────────────────────────────────────────
    def authors_of(self, node_id: str) -> Dict[str, Any]:
        """`{authors, explicit, inherited, revisers, level, origin, chain}`:
        gli id dei nodi autore, uno per persona. Gli `authors` sono gli
        espliciti, che prendono il posto degli ereditati; i `revisers` stanno
        a parte, non si ereditano e non prendono il posto di nessuno."""
        node_id = str(node_id)
        if node_id not in self.nodes:
            raise KeyError(f"nessun nodo {node_id!r} in questa sezione")
        said = self._above(node_id, node_id, ())
        explicit = self.explicit(node_id)
        inherited = list(said["value"] or ())
        return {"authors": explicit or inherited, "explicit": explicit,
                "inherited": inherited, "revisers": self.revisers(node_id),
                "level": said["level"], "origin": said["origin"],
                "chain": said["chain"]}

    # ── per mostrarlo ────────────────────────────────────────────────────
    def person(self, author_id: str) -> Dict[str, Any]:
        node = self.nodes.get(author_id) or {}
        data = node.get("data") or {}
        out: Dict[str, Any] = {"id": author_id,
                               "name": str(node.get("name") or data.get("name") or author_id)}
        if _orcid(data.get("orcid")):
            out["orcid"] = _orcid(data.get("orcid"))
        if node.get("node_type") == "author_ai":
            out["ai"] = True
            if data.get("model"):
                out["model"] = str(data["model"])
        return out

    def who(self, node_id: str) -> Dict[str, Any]:
        """Per una pagina: l'autore giusto e, a parte, i revisori."""
        said = self.authors_of(node_id)
        return {"authors": [self.person(a) for a in said["authors"]],
                "revisers": [self.person(r) for r in said["revisers"]],
                "inherited": not said["explicit"] and bool(said["authors"]),
                "level": said["level"]}


# ── la forma vecchia: `authorship.<casella>` ────────────────────────────────

def old_form_marks(node: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """I marcatori `authorship.<casella>` di un nodo, per casella."""
    data = node.get("data") or {}
    return {k.split(".", 1)[1]: v for k, v in data.items()
            if k.startswith("authorship.") and isinstance(v, dict)}


def unvalidated_ai(node: Dict[str, Any]) -> bool:
    """Il nodo porta testo di un modello che nessuna persona ha controllato,
    nella forma nuova: `ai_assisted` senza `validated_by`."""
    data = node.get("data") or {}
    return bool(data.get("ai_assisted")) and not data.get("validated_by")


def ai_boxes(node: Dict[str, Any]) -> int:
    """Quante cose di un modello aspettano una persona, nelle due forme:
    le caselle `authorship.*` con `by: ai` e senza `validated_by`, più il nodo
    stesso se porta `ai_assisted` senza `validated_by`."""
    old = sum(1 for v in old_form_marks(node).values()
              if v.get("by") == "ai" and not v.get("validated_by"))
    return old + (1 if unvalidated_ai(node) else 0)


def written_boxes(node: Dict[str, Any]) -> List[str]:
    """Le caselle che la forma vecchia dice scritte (`authorship.<casella>`)."""
    return sorted(old_form_marks(node))
