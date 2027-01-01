"""DI CHI È UN NODO — le due forme; la regola è di s3Dgraphy.

E.D., 30 dicembre 2026 (MICRO-SF253 e SF253b): l'autore si collega ai nodi,
mai alle caselle. Il server, convertendo una stanza, toglie `authorship.<casella>`
e scrive `has_author` sul nodo. StratiField legge **entrambe** le forme, perché
una stanza può essere nell'una o nell'altra, e la conversione avviene quando il
server decide, non quando decide StratiField.

## La regola (s3Dgraphy dev254, `data_to_nodes.authors_of`)

* **ruolo** — un `has_author` con ruolo `revisore` dice chi ha *modificato*, non
  di chi è il nodo: il revisore non è l'autore;
* **eredità** — chi non ha un autore esplicito prende quello di chi lo regge: la
  proprietà dalla sua unità, l'unità dalla sua epoca, e in fondo l'autore
  generale del grafo;
* **sostituzione** — l'autore esplicito di un nodo prende il posto di quello
  ereditato;
* **revisori** — si sommano; non tolgono l'autore e non passano alle proprietà;
* **una persona, un nodo** — lo stesso ORCID è una persona;
* **un modello è un supporto** (E.D., 30 dicembre 2026, 10:35, SF253c) — un
  `AuthorAINode` non è mai autore né revisore: la libreria lo dà in
  `supported_by` (gli archi verso un modello, più `ai_assisted.by`), non si
  eredita, e nelle interfacce si dice «supported by». La responsabilità è
  umana: accanto al modello c'è sempre la persona che ha usato lo strumento
  (SF253d, 1 gennaio 2027); chi verifica senza cambiare non diventa autore.

Fino alla dev253 qui c'era una copia di queste regole; dalla dev254 c'è la
funzione della libreria (fase B, 30 dicembre 2026): `Autori.authors_of` la chiama
su una copia del grafo della stanza, e non ne decide niente. La scrittura sta in
`app/firma.py` (`sign_new`, `add_reviser`).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

REVISER = "revisore"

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
    """Una sezione letta una volta: `authors_of` di s3Dgraphy per ogni nodo."""

    def __init__(self, section: Dict[str, Any]) -> None:
        self.section = section
        self.nodes: Dict[str, Dict[str, Any]] = {
            str(n.get("id")): n for n in section.get("nodes") or []}
        self._graph: Any = None

    @property
    def graph(self):
        """Una copia del grafo, costruita al primo bisogno (è la parte cara)."""
        if self._graph is None:
            from .traduzione import _graph

            self._graph = _graph(self.section)
        return self._graph

    def authors_of(self, node_id: str) -> Dict[str, Any]:
        """`{authors, explicit, inherited, revisers, supported_by, level,
        origin, chain}` come li dà la libreria: gli id dei nodi autore, uno per
        persona; i modelli solo in `supported_by`."""
        from s3dgraphy.data_to_nodes import authors_of

        return authors_of(self.graph, str(node_id))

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
        """Per una pagina: l'autore giusto e, a parte, i revisori e i modelli
        che hanno aiutato («supported by», mai autori)."""
        try:
            said = self.authors_of(node_id)
        except KeyError:            # un nodo che la libreria non legge non ha autore da dire
            return {"authors": [], "revisers": [], "supported_by": [],
                    "inherited": False, "level": None}
        return {"authors": [self.person(a) for a in said["authors"]],
                "revisers": [self.person(r) for r in said["revisers"]],
                "supported_by": [self.person(m) for m in said.get("supported_by") or []],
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
    if not unvalidated_ai(node):
        return old
    said = (node.get("data") or {}).get("ai_assisted")
    fields = said.get("fields") if isinstance(said, dict) else None
    # un nodo di un modello con `fields` è tante caselle quante ne nomina
    return old + (len(fields) if isinstance(fields, (list, tuple)) and fields else 1)


def written_boxes(node: Dict[str, Any]) -> List[str]:
    """Le caselle che la forma vecchia dice scritte (`authorship.<casella>`)."""
    return sorted(old_form_marks(node))
