"""RITIRARE UN MODELLO, E IL MODELLO DA COLLOCARE (MICRO 23 dic 2026).

════════════════════════════════════════════════════════════════════════════
## IL RITIRO (proposta del referto «la serie vista dall'iPad», approvata da
## E.D. il 23 dicembre 2026 così com'è)

Un modello è un prodotto DERIVATO della serie: ritirarlo non è ritirare una
foto. Che cosa esce e che cosa resta:

* **escono** la risorsa del modello e la sua collocazione — le
  `RegistrationTransformNode` a cui punta (`has_registration_transform`) e
  l'eventuale `GCPSetNode` (`has_gcp_set`), se nient'altro di vivo li usa —
  e, nella forma nuova (sotto), il documento che la porta. Con lo schema in
  due atti del server (`stratigraph-server/app/conversation.py::retract_ops`)
  preceduto dai `remove_edge`, come per le foto (`app/foto.py`): prima gli
  archi, poi i campi vuoti, poi `remove_node`;
* **resta il D7 di ricostruzione**, perché la storia di come il modello è
  stato prodotto non si cancella: un D7 nuovo, `retract_model`, lo cita con
  `dtc_had_input` (il datamodel ammette un `DTCNode` come ingresso di un
  evento DTC) e dice chi, quando, quale modello, quali byte;
* **restano la serie e i suoi scatti**: dalla stessa serie si ricostruisce;
* **i byte** li toglie il server (`DELETE /v1/rooms/{id}/asset/{ref}`), il
  glb e i prodotti secondari dichiarati sul D7 (`data.products`: mesh nuda,
  camere…). Il server conta solo `data.checksum` dei nodi
  (`_digests_in`), quindi i prodotti, che stanno sul D7 e non sono nodi, non
  trattengono i propri byte. Nel contenitore locale escono dallo store di
  questo nodo, se nessun'altra risorsa li nomina.

Chi: chi ha chiesto la ricostruzione (il `created_by` del D7, o del modello)
o chi ha il ruolo nella stanza (`foto.MAY_ANY`, deciso dalla rotta).

════════════════════════════════════════════════════════════════════════════
## COLLOCATO O DA COLLOCARE (decisione di E.D., 23 dicembre 2026)

Un modello non scalato né georiferito atterra come DOCUMENTO, non come
modello di rappresentazione: lo si fa diventare RM in EMStudio, trascinandolo
nello spazio 3D. La regola la scrive s3Dgraphy; qui si leggono le due forme:

* **la vecchia**: una risorsa `3d_model` con una registrazione. È
  «collocato» se una sua registrazione ha una scala misurata —
  `scale_origin` `control` o `prior`, o un `GCPSet` (dedotto `control`,
  come `s3dgraphy.photogrammetry.scale_origin_of`); `arbitrary` o non
  dichiarata è «da collocare» («non lo so» non è mai metrico);
* **la nuova**: la risorsa sotto un `DocumentNode` (`has_linked_resource`),
  senza registrazione: «da collocare», e il documento si nomina.
════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

#: le scale che si sono misurate (`RegistrationTransformNode.METRIC_SCALE_ORIGINS`)
METRIC = ("control", "prior")

PLACED = "placed"
TO_PLACE = "to_place"

_KEEP = ("created_by", "created_at", "field_clocks")


def _data(node: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    data = (node or {}).get("data")
    return data if isinstance(data, dict) else {}


def _live(section: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    from s3dgraphy.crdt import is_removed, live_edges
    nodes = {str(n.get("id")): n for n in section.get("nodes") or [] if not is_removed(n)}
    return nodes, list(live_edges(section))


#: le quattro componenti di una collocazione (s3Dgraphy 1.6.0.dev235)
COMPONENTS = ("scale", "levelling", "orientation", "position")


def placement_of(model_id: str, nodes: Dict[str, Dict[str, Any]],
                 edges: List[Dict[str, Any]]) -> Dict[str, Any]:
    """`{placement, document, transforms, components}` di un modello.

    LE QUATTRO COMPONENTI (MICRO GCP sul campo e scansioni LiDAR, 26 dic
    2026): la regola è quella di s3Dgraphy dev235 — «collocato» quando UNA
    collocazione ha scala, orizzontamento, orientamento e posizione misurati
    (`control` o `prior`, `api.is_placed`); le origini, dichiarate o dedotte
    dalla forma, le dice `api.placement_origins_of`. Una scala nota da sola
    non colloca più (una scansione LiDAR è in scala, e da collocare).

    `components` è la collocazione che ne misura di più, `{c: {origin,
    sensor}}`; senza collocazione tutte `None`; con una collocazione
    RITIRATA (s3Dgraphy dev243) quelle dell'atto di ritiro, in vigore. `document` è il documento che
    porta il modello (la forma nuova), o ""."""
    transforms = [str(e.get("target")) for e in edges
                  if e.get("edge_type") == "has_registration_transform"
                  and str(e.get("source")) == model_id and str(e.get("target")) in nodes]
    components: Dict[str, Dict[str, Any]] = {c: {"origin": None, "sensor": ""}
                                             for c in COMPONENTS}
    placed = False
    if transforms:
        placed, components = _read_placements(model_id, transforms, nodes, edges)
    documents = [str(e.get("source")) for e in edges
                 if e.get("edge_type") == "has_linked_resource"
                 and str(e.get("target")) == model_id
                 and (nodes.get(str(e.get("source"))) or {}).get("node_type") == "document"]
    return {"placement": PLACED if placed else TO_PLACE,
            "document": documents[0] if documents else "",
            "transforms": transforms, "components": components}


def _read_placements(model_id: str, transforms: List[str],
                     nodes: Dict[str, Dict[str, Any]], edges: List[Dict[str, Any]]
                     ) -> Tuple[bool, Dict[str, Dict[str, Any]]]:
    """La lettura di s3Dgraphy su un grafo di lavoro col modello, le sue
    collocazioni e ciò a cui puntano (la stessa scelta di `serie.py`)."""
    from s3dgraphy import api

    keep = {model_id, *transforms}
    mine = [e for e in edges if str(e.get("source")) in keep
            and e.get("edge_type") in ("has_registration_transform", "has_gcp_set")]
    keep |= {str(e.get("target")) for e in mine}
    graph, _ = api.load_emjson({
        "header": {"format": "em.json", "version": "1.0"},
        "graph": {"graph_id": "stratifield-scratch",
                  "nodes": [dict(nodes[n]) for n in keep if n in nodes],
                  "edges": [dict(e) for e in mine]}})
    best: Dict[str, Dict[str, Any]] = {}
    best_n = -1
    # UNA COLLOCAZIONE RITIRATA (s3Dgraphy dev243) non dice più nulla: le
    # componenti sono quelle dell'atto in vigore che l'ha ritirata
    withdrawn = api.placement_withdrawn_of(graph, model_id)
    if withdrawn and withdrawn.get("act") in transforms:
        transforms = [str(withdrawn["act"])]
    for tid in transforms:
        origins = api.placement_origins_of(graph, tid)
        data = _data(nodes.get(tid))
        reading = {c: {"origin": origins.get(c),
                       "sensor": str(data.get(f"{c}_sensor") or "")
                       if origins.get(c) == "prior" else ""}
                   for c in COMPONENTS}
        n = sum(1 for v in reading.values() if v["origin"] in METRIC)
        if n > best_n:
            best, best_n = reading, n
    return bool(api.is_placed(graph, model_id)), best


def neighbourhood(model_id: str, nodes: Dict[str, Dict[str, Any]],
                  edges: List[Dict[str, Any]]) -> Tuple[set, List[Dict[str, Any]]]:
    """IL VICINATO DI UN MODELLO: gli id e gli archi che servono a s3Dgraphy
    per leggerne la carta e la collocazione in vigore — i passi che l'hanno
    prodotto e i loro ingressi, dispositivi e autori, le collocazioni coi
    loro GCPSet, chi lo lega (e chi lega il documento o l'RM che lo porta).
    Lo usano la lettura della carta (`card_of`) e l'import, che lo passa a
    `build_model_card_delta` perché possa RITIRARE una collocazione (MICRO
    «la carta ritira e legge la versione», 27 dic 2026)."""
    keep = {model_id}
    mine: List[Dict[str, Any]] = []

    def take(pred) -> set:
        found = [e for e in edges if pred(e)]
        mine.extend(found)
        return {str(e.get("source")) for e in found} | {str(e.get("target")) for e in found}

    steps = take(lambda e: e.get("edge_type") == "dtc_had_output"
                 and str(e.get("target")) == model_id) - {model_id}
    steps |= take(lambda e: e.get("edge_type") == "dtc_had_input"
                  and str(e.get("source")) in steps)
    holders = take(lambda e: e.get("edge_type") == "has_linked_resource"
                   and str(e.get("target")) == model_id) - {model_id}
    holders |= take(lambda e: e.get("edge_type") in ("has_documentation",
                                                     "has_representation_model")
                    and str(e.get("target")) in holders)
    transforms = take(lambda e: e.get("edge_type") == "has_registration_transform"
                      and str(e.get("source")) == model_id)
    transforms |= take(lambda e: e.get("edge_type") == "has_gcp_set"
                       and str(e.get("source")) in transforms)
    around = steps | {model_id}
    others = take(lambda e: e.get("edge_type") in ("dtc_happened_on_device", "has_author")
                  and str(e.get("source")) in around)
    keep |= steps | holders | transforms | others
    keep = {n for n in keep if n in nodes}
    unique = [e for e in {str(e.get("id")): e for e in mine}.values()
              if str(e.get("source")) in nodes and str(e.get("target")) in nodes]
    return keep, unique


def card_of(model_id: str, nodes: Dict[str, Dict[str, Any]],
            edges: List[Dict[str, Any]]) -> Dict[str, Any]:
    """LA CARTA D'IDENTITÀ di un modello (MICRO «l'import chiede la carta
    d'identità», 27 dic 2026), come la legge s3Dgraphy (`api.model_card_of`):
    chi l'ha fatto, quando, il metodo, il dispositivo, l'app e il programma,
    che cosa rappresenta, la collocazione in vigore. Su un grafo di lavoro
    col solo vicinato del modello (`neighbourhood`). Da s3Dgraphy dev243 la
    carta dice anche `unit` (sulla risorsa, con o senza registrazione),
    `placed` e `withdrawn` (`{placement, act, by, at, why}`: la collocazione
    ritirata e l'atto che l'ha ritirata). `{}` se s3Dgraphy non lo legge."""
    from s3dgraphy import api

    keep, unique = neighbourhood(model_id, nodes, edges)
    try:
        graph, _ = api.load_emjson({
            "header": {"format": "em.json", "version": "1.0"},
            "graph": {"graph_id": "stratifield-scratch",
                      "nodes": [dict(nodes[n]) for n in keep],
                      "edges": [dict(e) for e in unique]}})
        card = api.model_card_of(graph, model_id)
    except Exception:                              # noqa: BLE001 — una carta non c'è, il modello sì
        return {}
    return card.as_dict() if card is not None else {}


def carriers(section: Dict[str, Any]) -> set:
    """I documenti che portano un modello (la forma nuova): non sono foto."""
    from .serie import is_model
    nodes, edges = _live(section)
    return {str(e.get("source")) for e in edges
            if e.get("edge_type") == "has_linked_resource"
            and (nodes.get(str(e.get("source"))) or {}).get("node_type") == "document"
            and is_model(nodes.get(str(e.get("target"))) or {})}


def genesis_of(model_id: str, nodes: Dict[str, Dict[str, Any]],
               edges: List[Dict[str, Any]]) -> List[str]:
    """Gli eventi che hanno prodotto il modello (`dtc_had_output` → modello):
    il D7 della ricostruzione o, per una scansione LiDAR (26 dic 2026), la
    cattura (D12). Restano, e il D7 di ritiro li cita."""
    return [str(e.get("source")) for e in edges
            if e.get("edge_type") == "dtc_had_output" and str(e.get("target")) == model_id
            and (nodes.get(str(e.get("source"))) or {}).get("node_type")
            in ("dtc_process", "dtc_acquisition")]


def _fields(node: Dict[str, Any]) -> Tuple[str, ...]:
    """I campi che il primo atto svuota: il nome, la descrizione, e ogni
    `data.*` che dice qualcosa (non chi e quando)."""
    out = ["name", "description"]
    out += [f"data.{k}" for k, v in _data(node).items()
            if k not in _KEEP and v not in (None, "", [], {})]
    return tuple(out)


def plan_retract_model(section: Dict[str, Any], model_id: str) -> Dict[str, Any]:
    """Che cosa esce dalla stanza per ritirare un modello. Non scrive.

    Torna `{model, sha256, gone, process, authors, products, ops, series}`:
    `gone` i nodi che escono (modello, registrazioni, GCPSet, documento),
    `products` i digest dei prodotti secondari del D7, `ops` gli archi e i
    due atti. `model` vuoto: il modello non c'è (o non è un modello)."""
    from s3dgraphy import api

    from .foto import retract_field_ops
    from .serie import is_model, is_series

    nodes, edges = _live(section)
    model = nodes.get(model_id)
    if model is None or not is_model(model):
        return {"model": "", "sha256": "", "gone": [], "ops": [], "process": [],
                "authors": [], "products": [], "series": []}
    where = placement_of(model_id, nodes, edges)
    gone: List[str] = [model_id]

    def used_elsewhere(nid: str) -> bool:
        """Un nodo che un arco vivo lega a qualcosa che RESTA."""
        return any((str(e.get("source")) == nid and str(e.get("target")) not in gone)
                   or (str(e.get("target")) == nid and str(e.get("source")) not in gone)
                   for e in edges if e.get("edge_type") in (
                       "has_registration_transform", "has_gcp_set"))

    for tid in where["transforms"]:
        gone.append(tid)
    for tid in where["transforms"]:
        for e in edges:
            if e.get("edge_type") == "has_gcp_set" and str(e.get("source")) == tid:
                gone.append(str(e.get("target")))
    #: una registrazione o un GCPSet che un altro modello usa restano
    gone = [model_id] + [n for n in gone[1:] if not used_elsewhere(n)]
    #: il documento che porta SOLO questo modello (la forma nuova)
    for e in edges:
        doc = str(e.get("source"))
        if (e.get("edge_type") == "has_linked_resource" and str(e.get("target")) == model_id
                and (nodes.get(doc) or {}).get("node_type") == "document"
                and not any(f.get("edge_type") == "has_linked_resource"
                            and str(f.get("source")) == doc
                            and str(f.get("target")) != model_id for f in edges)):
            gone.append(doc)
    gone = list(dict.fromkeys(gone))
    processes = genesis_of(model_id, nodes, edges)
    products: List[str] = []
    for pid in processes:
        for record in _data(nodes[pid]).get("products") or []:
            ref = str((record or {}).get("checksum") or "") if isinstance(record, dict) else ""
            if ref and ref not in products:
                products.append(ref)
    series = [str(e.get("target")) for e in edges
              if e.get("edge_type") == "dtc_had_input" and str(e.get("source")) in processes
              and is_series(nodes.get(str(e.get("target"))) or {})]
    ops: List[Dict[str, Any]] = []
    for edge in edges:
        if str(edge.get("source")) in gone or str(edge.get("target")) in gone:
            ops.append(api.make_op("remove_edge", id=str(edge.get("id")),
                                   source=edge.get("source"), edge_type=edge.get("edge_type"),
                                   target=edge.get("target")))
    for nid in gone:
        ops += retract_field_ops(nid, _fields(nodes[nid]))
    authors = [str(_data(nodes[p]).get("created_by") or "") for p in processes]
    authors.append(str(_data(model).get("created_by") or ""))
    return {"model": model_id, "sha256": str(_data(model).get("checksum") or ""),
            "name": str(model.get("name") or model_id),
            "gone": gone, "process": processes, "authors": [a for a in authors if a],
            "products": products, "series": series, "ops": ops,
            "placement": where["placement"]}


def timed(section: Dict[str, Any], plan: Dict[str, Any], stamp: str) -> List[Dict[str, Any]]:
    """Le operazioni con i loro orologi: i campi a `stamp`, le rimozioni dopo
    ogni orologio dei nodi tolti (`foto.after_clocks`)."""
    from .foto import after_clocks
    dopo = after_clocks(section, {"resources": plan["gone"]}, stamp)
    return [{**op, "ts": dopo if str(op.get("op", "")).startswith("remove") else stamp}
            for op in plan["ops"]]


def _sentence(bytes_of: Dict[str, Dict[str, Any]], sha256: str) -> str:
    """La frase dei byte, dopo «Modello ritirato: è uscito da questa stanza.»"""
    glb = bytes_of.get(sha256) or {}
    altri = [r for r, v in bytes_of.items() if r != sha256]
    tenuti = [r for r in altri if (bytes_of[r] or {}).get("bytes") == "kept"]
    frase = str(glb.get("sentence") or "")
    if altri:
        frase += (f" I prodotti secondari ({len(altri)}) sono usciti con lui."
                  if not tenuti else
                  f" Dei prodotti secondari ({len(altri)}), {len(tenuti)} restano: "
                  + "; ".join(str(bytes_of[r].get("sentence") or "") for r in tenuti))
    return frase.strip()


def make_retract_model(graph_writer, asset_store) -> Any:
    """Lo strumento `retract_model`: il piano (`plan_retract_model`), chi può,
    gli atti con `graph_writer.send`, il D7 che lo registra, e poi i byte."""
    from .contract import Slot, ToolDescriptor, ToolResult
    from .tools import _note_write, _now, _op_now, _process_node

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from s3dgraphy import api

        from . import serie
        from .foto import MAY_ANY, bytes_from_node, references, withdraw_settled

        model_id = str(slots.get("node_id") or "").strip()
        if not model_id:
            return ToolResult(ok=False, message="Dimmi quale modello ritirare.")
        section = graph_writer.section()
        plan = plan_retract_model(section, model_id)
        if not plan["model"]:
            return ToolResult(ok=False,
                              message="Non trovo questo modello nella stanza: forse "
                                      "è già stato ritirato.",
                              data={"reason": "not-found", "node_id": model_id})
        if not (author and author in plan["authors"]) and not MAY_ANY.get():
            return ToolResult(ok=False,
                              message="Ritira un modello chi ha chiesto la ricostruzione, "
                                      "o chi ha nella stanza il ruolo per farlo (owner, admin).",
                              data={"reason": "not-yours", "node_id": model_id})
        withdraw = getattr(graph_writer, "withdraw_asset", None)
        in_room = callable(withdraw)
        refs = [r for r in [plan["sha256"], *plan["products"]] if r]
        record = _process_node("retract_model", author, f"{model_id}:{plan['sha256']}",
                               f"modello ritirato · {plan['name']}")
        retracted: Dict[str, Any] = {
            "model": model_id, "sha256": plan["sha256"], "removed": plan["gone"],
            "process": plan["process"][0] if plan["process"] else "",
            "products": plan["products"], "series": plan["series"],
            "placement": plan["placement"], "by": author, "at": _now(),
            "bytes": "asked" if in_room else "kept"}
        record["data"]["retracted"] = retracted
        stamp = _op_now()
        ops = timed(section, plan, stamp)
        ops.append(api.make_op("add_node", id=record["id"], node=record, ts=stamp))
        #: IL D7 DI RITIRO CITA QUELLO DI RICOSTRUZIONE, che resta
        for pid in plan["process"]:
            ops.append(api.make_op("add_edge", id=f"{record['id']}__dtc_had_input__{pid}",
                                   source=record["id"], target=pid,
                                   edge_type="dtc_had_input", ts=stamp))
        try:
            outcomes = graph_writer.send(ops, author=author)
            _note_write()
        except Exception as exc:                                 # noqa: BLE001
            return ToolResult(ok=False, message=str(exc),
                              data={"reason": "room", "node_id": model_id})
        refused = [o for o in outcomes if not o.get("applied")
                   and o.get("reason") not in ("queued", "idempotent", "stale")]
        queued = any(o.get("queued") for o in outcomes)
        data: Dict[str, Any] = {"node_id": model_id, "sha256": plan["sha256"],
                                "removed": plan["gone"], "record": record["id"],
                                "series": plan["series"], "queued": queued}
        if refused:
            return ToolResult(ok=False, data={**data, "refused": refused, "reason": "room"},
                              message=f"La stanza non ha preso il ritiro: "
                                      f"{refused[0].get('reason')}.")
        #: la serie torna «da ricostruire»: il lavoro finito non si ridice
        for acq in plan["series"]:
            serie.JOBS.pop(acq, None)
        # ── i byte ──────────────────────────────────────────────────────────
        bytes_of: Dict[str, Dict[str, Any]] = {}
        after = graph_writer.section()
        for ref in refs:
            if in_room:
                if queued:
                    bytes_of[ref] = {"bytes": "kept",
                                     "kept_because": ["la stanza non ha ancora preso il ritiro"],
                                     "sentence": "Il file resta: il ritiro aspetta la rete."}
                    continue
                try:
                    answer = withdraw_settled(
                        withdraw, ref, room=getattr(graph_writer, "room_id", None),
                        still_named=lambda r=ref: bool(references(graph_writer.section(), r)))
                except Exception:                                # noqa: BLE001
                    answer = None
                bytes_of[ref] = bytes_from_node(answer)
                continue
            others = references(after, ref)
            if others:
                bytes_of[ref] = {"bytes": "kept",
                                 "kept_because": [f"nella stanza: {o}" for o in others],
                                 "sentence": "Il file resta: un'altra risorsa lo nomina."}
                continue
            delete = getattr(asset_store, "delete", None)
            if not callable(delete):
                bytes_of[ref] = {"bytes": "kept",
                                 "kept_because": ["lo store di questo nodo non sa togliere byte"],
                                 "sentence": "Il file resta: lo store non sa toglierlo."}
                continue
            try:
                delete(ref)
                bytes_of[ref] = {"bytes": "removed", "sentence": "Il file è uscito dallo store."}
            except Exception as exc:                             # noqa: BLE001
                bytes_of[ref] = {"bytes": "kept", "kept_because": [str(exc)],
                                 "sentence": f"Il file resta: lo store ha detto «{exc}»."}
        glb = bytes_of.get(plan["sha256"]) or {"bytes": "kept"}
        fatto = {**retracted, "bytes": glb.get("bytes", "kept"),
                 "bytes_of": {r: {k: v for k, v in b.items() if k != "sentence"}
                              for r, b in bytes_of.items()}}
        try:
            graph_writer.send([api.make_op("update_field", node_id=record["id"],
                                           field="data.retracted", value=fatto,
                                           ts=_op_now())], author=author)
        except Exception:                                        # noqa: BLE001
            pass
        data.update(bytes=fatto["bytes"], bytes_of=fatto["bytes_of"])
        return ToolResult(ok=True, data=data, message=(
            ("Modello ritirato: è uscito da questa stanza, la serie resta e si può "
             "ricostruire. " if plan["series"] else
             "Modello ritirato: è uscito da questa stanza. ")
            + _sentence(bytes_of, plan["sha256"])).strip())

    return ToolDescriptor(
        name="retract_model", intents=[],
        input_schema=[Slot("node_id", "string", True, "il modello da ritirare")],
        description="Un modello esce dalla stanza con la sua registrazione (due atti); "
                    "il D7 di ricostruzione resta, un D7 di ritiro lo cita; i byte, anche "
                    "dei prodotti secondari, li toglie il server.",
        service="s3dgraphy", handler=handler)
