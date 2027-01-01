"""CHI HA SCRITTO, NELLA FORMA NUOVA — le operazioni dell'autore (MICRO-SF253b,
fase B; SF253c e SF253d).

E.D., 30 dicembre 2026: l'autore si collega ai nodi, mai alle caselle. Questo
file non decide niente: chiama le funzioni di s3Dgraphy (SF253d) su una copia
del grafo della stanza DOPO il piano, e trasforma in operazioni **solo** ciò
che quelle funzioni hanno scritto (`has_author`, gli autori, `ai_assisted`):
mai la differenza fra due letture (`docs/TOOL-CONTRACT.md`, «Only the operations
it decided»).

* **`sign_new`** — per ogni nodo che il piano CREA: `has_author` solo se chi
  firma è diverso dall'autore ereditato; un modello, sempre. Prima le unità,
  poi le proprietà (che ereditano dall'unità);
* **`add_reviser`** — per ogni nodo che c'era e di cui cambia il contenuto
  (valore, descrizione, nome): chi è già autore, o l'ha creato, resta autore e
  non diventa revisore;
* **un modello è un SUPPORTO, mai un autore** (E.D., 30 dicembre 2026, 10:35,
  SF253c): il suo arco `has_author` verso l'`AuthorAINode` si scrive sempre e
  **senza ruolo**, anche quando cambia un testo che c'era; `authors_of` lo dà
  in `supported_by`, mai fra gli autori o i revisori. La responsabilità è umana:
  l'autore di un testo di un modello è la persona che vale per il nodo;
* **`mark_ai_assisted`** — sul nodo che una casella di un modello ha scritto
  (la sua proprietà; l'unità, con `fields`, se la casella non ha proprietà);
* **`set_author`** — per ciò che una fonte dichiara, non per ciò che fa chi
  firma: StratiField oggi non ne ha (le caselle `responsabile_…` delle schede
  sono archi `has_author` di una ricetta, non una dichiarazione qui);
* **accanto al modello c'è sempre una persona** (E.D., 1 gennaio 2027, 08:15,
  SF253d, che prevale su SF253c): chi ha usato lo strumento è l'autore di ciò
  che crea, anche quando il testo l'ha scritto un modello (`sign_new`, e
  `mark_ai_assisted(used_by=)` sul nodo che il modello ha scritto intero);
* la validazione di una persona: `validated_by` e `validated_at` sul nodo. Chi
  verifica senza cambiare NON diventa autore; chi cambia il testo è revisore,
  o resta autore se lo era (`add_reviser`).

Non si scrive più `authorship.<casella>`; si continua a leggerlo
(`app/autori.py`, `app/authorship.py`).
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .traduzione import _graph, _orcid, find_author


def _holders(after: Dict[str, Any], unit_id: str, fields: Iterable[str]
             ) -> Dict[str, List[str]]:
    """Per ogni nodo che porta una casella: le caselle. La proprietà che la
    casella ha scritto (`data.scheda.of`/`field`), e se non c'è l'unità."""
    from .operazioni import _mark

    by_field: Dict[str, List[str]] = {}
    for node in after.get("nodes") or []:
        mark = _mark(node)
        if mark.get("of") == unit_id and mark.get("field") in set(fields) \
                and "index" not in mark:
            by_field.setdefault(str(mark["field"]), []).append(str(node["id"]))
    out: Dict[str, List[str]] = {}
    for fid in fields:
        for holder in by_field.get(fid) or [unit_id]:
            out.setdefault(holder, []).append(fid)
    return out


def author_ops(section: Dict[str, Any], made, *, author: Optional[str],
               authored_by: Optional[Dict[str, str]], model: Optional[str],
               ts: str) -> List[Dict[str, Any]]:
    """Le operazioni dell'autore di ciò che `made` (un `Plan`) scrive, in coda
    alle sue: `[]` se chi firma non ha un ORCID iD e nessun modello ha scritto."""
    from s3dgraphy import api
    from s3dgraphy.ai_validation import mark_ai_assisted
    from s3dgraphy.data_to_nodes import (CONTENT_FIELDS, add_reviser,
                                        ensure_ai_author, sign_new)

    person = _orcid(author or "")
    ai_fields = [f for f in made.written if (authored_by or {}).get(f) == "ai"]
    if not person and not ai_fields:
        return []

    from .writer import section_after

    after = section_after(section, made.ops)
    graph = _graph(after)
    had_nodes = {str(n.get("id")) for n in section.get("nodes") or []}
    had_edges = {str(e.get("id")) for e in after.get("edges") or []}
    graph_nodes_before = {n.node_id for n in graph.nodes}

    ai_holders = _holders(after, made.unit_id, ai_fields) if ai_fields else {}
    ai_id = ensure_ai_author(graph, model).node_id if ai_fields else None

    created = [str(o["id"]) for o in made.ops
               if o.get("op") == "add_node" and str(o.get("id")) not in had_nodes]
    # le unità prima, le proprietà dopo: una proprietà eredita dalla sua unità
    created.sort(key=lambda i: getattr(graph.find_node_by_id(i), "node_type", "") == "property")
    for node_id in created:
        if graph.find_node_by_id(node_id) is None:
            continue
        if node_id in ai_holders:
            sign_new(graph, node_id, ai_id)         # il modello, come supporto
        # chi ha usato lo strumento è l'autore di ciò che crea, anche quando il
        # testo l'ha scritto un modello (SF253d): arco solo se non è l'ereditato
        if person and getattr(graph.find_node_by_id(node_id), "node_type", "") \
                not in ("author", "author_ai", "dtc_process"):
            sign_new(graph, node_id, person)

    changed: Dict[str, List[str]] = {}
    for i, o in enumerate(made.ops):
        if o.get("op") != "update_field" or i in made.noop:
            continue
        nid, field = str(o.get("node_id")), str(o.get("field") or "")
        if nid in had_nodes and field in CONTENT_FIELDS:
            changed.setdefault(nid, []).append(field)
    for node_id, fields in changed.items():
        if graph.find_node_by_id(node_id) is None:
            continue
        who = ai_id if node_id in ai_holders else person
        if who:
            for field in fields[:1]:
                add_reviser(graph, node_id, who, field=field)

    markers: List[Tuple[str, Dict[str, Any]]] = []
    for holder, fields in ai_holders.items():
        node = graph.find_node_by_id(holder)
        if node is None:
            continue
        unit_level = holder == made.unit_id
        # `used_by`: la persona accanto al modello (SF253d). Su un nodo che il
        # modello ha scritto intero la libreria la firma con la regola di
        # `sign_new`; su alcuni campi di un nodo che c'era l'autore resta il suo
        markers.append((holder, mark_ai_assisted(
            graph, node, by=ai_id, model=model,
            fields=fields if unit_level else None,
            used_by=person or None)))

    ops = _signed_ops(graph, section, graph_nodes_before, had_edges, ts)
    for holder, marker in markers:
        ops.append(api.make_op("update_field", node_id=holder,
                               field="data.ai_assisted", value=marker, ts=ts))
        # un testo nuovo di un modello cancella la verifica di quello di prima
        before = next((n for n in section.get("nodes") or []
                       if str(n.get("id")) == holder), None)
        if before and (before.get("data") or {}).get("validated_by"):
            for key in ("validated_by", "validated_at"):
                ops.append(api.make_op("update_field", node_id=holder,
                                       field=f"data.{key}", value=None, ts=ts))
    return ops


def _signed_ops(graph, section: Dict[str, Any], graph_nodes_before: set,
                had_edges: set, ts: str) -> List[Dict[str, Any]]:
    """Le operazioni di ciò che le funzioni dell'autore hanno scritto sulla
    copia: i nodi autore nuovi e gli archi `has_author` nuovi, con il ruolo.
    Solo archi nuovi: un arco che c'era non si riscrive."""
    from s3dgraphy import api
    from s3dgraphy.language import working_language

    had_nodes = {str(n.get("id")) for n in section.get("nodes") or []}
    ops: List[Dict[str, Any]] = []
    emitted = api.graph_to_emjson(graph)["graph"]
    study = working_language(graph) or "und"
    for n in emitted.get("nodes") or []:
        if n["id"] not in graph_nodes_before and n["id"] not in had_nodes \
                and n.get("node_type") in ("author", "author_ai"):
            ops.append(api.make_op("add_node", id=n["id"], node=_born(n, study), ts=ts))
    for e in emitted.get("edges") or []:
        if e.get("edge_type") == "has_author" and str(e.get("id")) not in had_edges:
            fields = {"id": e["id"], "source": e["source"], "edge_type": "has_author",
                      "target": e["target"]}
            attrs = {k: v for k, v in (e.get("attributes") or {}).items()
                     if k in ("role",)}
            if attrs:
                fields["attributes"] = attrs
            ops.append(api.make_op("add_edge", ts=ts, **fields))
    return ops


def validation_ops(section: Dict[str, Any], holders: Iterable[str], *,
                   orcid: str, ts: str) -> Tuple[List[Dict[str, Any]], str]:
    """`validated_by` e `validated_at` sui nodi che portano ciò che una persona
    ha controllato, e la persona (`AuthorNode`) se la stanza non l'aveva.

    CHI VERIFICA SENZA CAMBIARE NON DIVENTA AUTORE (E.D., 1 gennaio 2027, 08:15,
    SF253d, che prevale su SF253c): è un atto editoriale, e nessun arco
    `has_author` si scrive; un ruolo `revisore` che c'era resta. → `(ops, by)`."""
    from s3dgraphy import api
    from s3dgraphy.nodes.author_node import AuthorNode

    from .contract import stable_id

    person = _orcid(orcid)
    by = find_author(section, person) if person else None
    ops: List[Dict[str, Any]] = []
    if person and by is None:
        by = stable_id("author", person)
        node = AuthorNode(by, name=person, orcid=person)
        emitted = api.graph_to_emjson(_wrap(node))["graph"]["nodes"]
        ops.append(api.make_op("add_node", id=by, node=_born(next(
            n for n in emitted if n["id"] == by), "und"), ts=ts))
    for holder in holders:
        ops.append(api.make_op("update_field", node_id=holder,
                               field="data.validated_by", value=by or "", ts=ts))
        ops.append(api.make_op("update_field", node_id=holder,
                               field="data.validated_at", value=ts, ts=ts))
        # il modo d'accesso lo scrive il relay dal token (come `verifica`)
        ops.append(api.make_op("update_field", node_id=holder,
                               field="data.validated_auth", value=None, ts=ts))
    return ops, by or ""


def _born(node: Dict[str, Any], lang: str) -> Dict[str, Any]:
    """Un nodo con un nome nasce con `data.lang` nell'operazione (s3Dgraphy)."""
    data = dict(node.get("data") or {})
    data["lang"] = data.get("lang") or lang
    return {**node, "data": data}


def _wrap(node):
    from s3dgraphy.graph import Graph

    graph = Graph(graph_id="firma")
    graph.add_node(node)
    return graph
