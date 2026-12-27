"""UN MODELLO NELLA STANZA, CON LA SUA CARTA D'IDENTITÀ (MICRO «l'import
chiede la carta d'identità», 27 dicembre 2026, lanciato da E.D. il 25; su
s3Dgraphy 1.6.0.dev241; allineato a dev242 lo stesso giorno, a dev243 il 25:
«la carta ritira e legge la versione»).

Prima (MICRO GCP sul campo e scansioni LiDAR, 26 dicembre) questo modulo
leggeva da sé glb, ply e usdz, e scriveva la risorsa, la cattura e la
collocazione a mano. Quel codice si è ritirato: leggere un file per farne una
carta e scrivere la carta nel grafo sono compiti di s3Dgraphy
(`s3dgraphy.model_card`, `docs/model-card.md` lì).

## DUE PASSI

1. **Leggere** (`POST /v1/model/carta`, `read_card`): il file arriva al nodo,
   i byte vanno nello store (per digest: un secondo invio dello stesso file
   non pesa niente, e il secondo passo non lo rimanda), e
   `api.read_model_card` dice che cosa il FILE sa — chi, quando, l'app e la
   sua versione, il dispositivo, l'unità, la bussola e il GNSS. Quello che non
   sa è «da chiedere». Qui si aggiunge solo ciò che s3Dgraphy non può sapere:
   chi firma (proposto come autore, se il file non ne dice uno) e lo
   strumento proposto nella lista corta della scheda. Non scrive nel grafo.
2. **Importare** (`POST /v1/model/scansione`, `import_scan`): la carta che la
   persona ha visto e corretto torna al nodo. Si rilegge il file (la carta del
   file è quella del nodo, non quella che dice la pagina), vi si applica ciò
   che la persona ha detto, e `api.build_model_card_delta` scrive: la risorsa
   del modello, la cattura, il processo, il dispositivo, l'autore, la
   collocazione (da dev242: solo se almeno una componente è misurata,
   `prior`; tutte arbitrarie = nessuna registrazione) e le US. Da dev242 il
   grafo tiene anche da dove viene ogni campo (`field_sources`: `file` o
   `declared`, sulla risorsa e sulla registrazione), i valori grezzi letti dal
   file (`raw_values` sulla registrazione: nord, GNSS) e la data sul passo
   DTC; da dev243 l'unità sta sulla risorsa del modello (`data.unit`), con o
   senza registrazione. Qui basta segnare `declared` ciò che la persona
   cambia — non ciò che il file ha letto e cambia solo posto (il programma e
   la versione di un export di Metashape, letti come app). L'atto
   dell'importazione è un D7 `import_scan` di chi firma, come prima.
3. **Ritirare** (dev243): un file già collocato reimportato con una carta
   che non misura nulla RITIRA la collocazione in vigore — l'import passa a
   s3Dgraphy anche il vicinato del modello (`_authors_graph`), e
   `build_model_card_delta` scrive l'atto di ritiro (una registrazione nuova
   che non misura nulla, con chi e quando); la vecchia resta come storia.
4. **Le origini, sempre** (E.D., 27 dic 2026; s3Dgraphy dev247,
   `app/collocazione.py`): una collocazione si scrive solo con l'origine di
   tutte e quattro le componenti (`control`, `prior` col sensore,
   `arbitrary`). Detta a metà — anche una sola «non so» — non si scrive,
   né nuova né come ritiro: il modello resta un documento, quella in vigore
   resta. Ritirare vuol dire dirle tutte e quattro arbitrarie. Una guardia
   sulla delta rifiuta ogni registrazione senza origini, e dopo la scrittura
   il giudice di s3Dgraphy (`api.space_admission`) dice se EMStudio la
   mostrerà nello Spazio.

## LO STRUMENTO, IN CINQUE VOCI

La scheda sul telefono non chiede «metodo» e «software»: chiede con che cosa
si è fatto, in una lista corta (`TOOLS`). Ogni voce diventa campi della carta:

* `phone_lidar` — il LiDAR di un iPhone o di un iPad: metodo `lidar`,
  dispositivo Apple (se il file non ne dice uno più preciso);
* `laser_scanner` — uno scanner laser: metodo `lidar`, nessun dispositivo
  inventato;
* `metashape`, `realityscan` — fotogrammetria fatta con quel programma: metodo
  `photogrammetry`, il programma come `software`;
* `other` — altro: metodo `other`, col nome del programma se lo si scrive.

Le quattro componenti della collocazione (scala, messa in piano, orientamento,
posizione) si scelgono una per una: misurata (da quale sensore, `prior`),
arbitraria (`arbitrary`), o «non so» (la componente non si dice, e allora la
collocazione intera non si scrive). `control` non si offre: una carta non ha punti di controllo.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .contract import Slot, ToolDescriptor, ToolResult

#: lo strumento della scheda → i campi della carta che dice
TOOLS: Dict[str, Dict[str, Any]] = {
    "phone_lidar": {"method": "lidar", "device": {"make": "Apple"}},
    "laser_scanner": {"method": "lidar"},
    "metashape": {"method": "photogrammetry", "software": {"name": "Agisoft Metashape"}},
    "realityscan": {"method": "photogrammetry", "software": {"name": "RealityScan"}},
    "other": {"method": "other"},
}
TOOL_ORDER = ("phone_lidar", "laser_scanner", "metashape", "realityscan", "other")
#: una componente «non so»: nella carta non c'è
UNKNOWN = "unknown"


def _hex(ref: str) -> str:
    ref = str(ref or "").strip().lower()
    return ref.split(":", 1)[1] if ":" in ref else ref


def _name(record: Any) -> str:
    return str((record or {}).get("name") or "") if isinstance(record, dict) else ""


def tool_of(card: Dict[str, Any]) -> str:
    """Lo strumento che la carta letta dal file fa pensare, o "" (da chiedere)."""
    said = " ".join([_name(card.get("app")), _name(card.get("software")),
                     str((card.get("device") or {}).get("model") or "")]).lower()
    if "metashape" in said or "photoscan" in said:
        return "metashape"
    if "realityscan" in said or "realitycapture" in said:
        return "realityscan"
    if card.get("method") == "lidar":
        return "phone_lidar"
    return ""


def read_card(raw: bytes, filename: str = "", media_type: str = "", *,
              signer: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Che cosa il file dice, per la scheda: la carta di s3Dgraphy, lo
    strumento proposto, l'autore proposto (chi firma) e, per ogni metodo, la
    collocazione che s3Dgraphy ne dedurrebbe coi dati del file (la pagina la
    propone quando la persona cambia strumento)."""
    from s3dgraphy import api
    from s3dgraphy.model_card import FROM_FILE, METHODS, placement_from

    card = api.read_model_card(raw, filename, media_type)
    out = card.as_dict()
    tool = tool_of(out)
    proposed: Dict[str, Any] = {"tool": tool, "tool_source": FROM_FILE if tool else ""}
    who = {k: v for k, v in (signer or {}).items() if v}
    if not card.made_by and who:
        proposed["made_by"] = who
    return {"card": out, "to_ask": card.to_ask(), "proposed": proposed,
            "placement_by_method": {m: placement_from(m, card.file_hints)[0] for m in METHODS},
            "tools": list(TOOL_ORDER)}


def _said_placement(said: Any) -> Dict[str, Dict[str, Any]]:
    """`{componente: "prior:lidar" | "arbitrary" | "unknown" | {origin, sensor}}`
    → la collocazione della carta, senza le componenti «non so»."""
    from s3dgraphy.model_card import COMPONENTS
    out: Dict[str, Dict[str, Any]] = {}
    for c in COMPONENTS:
        v = (said or {}).get(c)
        if isinstance(v, str):
            origin, _, sensor = v.partition(":")
            v = {"origin": origin, "sensor": sensor}
        if not isinstance(v, dict) or not v.get("origin") or v.get("origin") == UNKNOWN:
            continue
        rec = {"origin": str(v["origin"])}
        if v.get("sensor"):
            rec["sensor"] = str(v["sensor"])
        out[c] = rec
    return out


def merge_card(card: Any, said: Dict[str, Any]) -> Any:
    """La carta del file con ciò che la persona ha detto. Ogni campo che la
    persona cambia è `declared`; quello che lascia com'era resta `file`.

    `said`: `made_by {name, orcid}`, `date`, `tool` (una voce di `TOOLS`),
    `software_name` (per `other`), `placement` (vedi `_said_placement`).
    Le US le mette chi chiama, dopo averle controllate."""
    from s3dgraphy.model_card import COMPONENTS, DECLARED, FROM_FILE

    said = said or {}
    before = card.as_dict()

    def mark(field: str, value: Any, old: Any) -> None:
        if value != old:
            card.sources[field] = DECLARED

    if "made_by" in said:
        who = {k: str(v).strip() for k, v in (said.get("made_by") or {}).items()
               if k in ("name", "orcid") and str(v or "").strip()}
        card.made_by = who or None
        mark("made_by", card.made_by, before["made_by"])
    if "date" in said:
        date = str(said.get("date") or "").strip() or None
        # la pagina mostra il giorno: se è lo stesso del file, vale il file intero
        if not (date and before["date"] and str(before["date"]).startswith(date)):
            card.date = date
        mark("date", card.date, before["date"])
    tool = str(said.get("tool") or "").strip()
    if tool in TOOLS:
        spec = TOOLS[tool]
        card.method = spec["method"]
        #: i campi che vengono dai metadati del file anche se cambiano posto
        #: (MICRO «la carta ritira e legge la versione», 27 dic 2026)
        from_file: set = set()
        if spec.get("software"):
            card.software = dict(spec["software"])
            # IL PROGRAMMA CHE IL FILE NOMINA come generatore (s3Dgraphy lo
            # legge come app di cattura): per la fotogrammetria è il programma
            # di elaborazione, con la sua versione. Il nome e la versione li
            # ha letti il file: restano «dal file», non «detto»
            app = card.app or {}
            if tool in _name(app).lower().replace(" ", ""):
                card.software, card.app = dict(app), None
                card.sources.pop("app", None)
                if before["sources"].get("app") == FROM_FILE:
                    from_file.add("software")
        elif tool == "other" and str(said.get("software_name") or "").strip():
            card.software = {"name": str(said["software_name"]).strip()}
        # lo strumento che il file stesso nomina (`tool_of`), confermato: il
        # metodo che ne segue viene dai metadati, come il programma
        if tool_of(before) == tool and before["sources"].get("app") == FROM_FILE:
            from_file.add("method")
        if spec.get("device") and not card.device:
            card.device = dict(spec["device"])
        for field in ("method", "software", "device"):
            if field in from_file:
                card.sources[field] = FROM_FILE
            else:
                mark(field, getattr(card, field), before[field])
    if "placement" in said:
        card.placement = _said_placement(said.get("placement"))
        for c in COMPONENTS:
            mark(f"placement.{c}", card.placement.get(c), before["placement"].get(c))
    return card


# ── lo strumento ────────────────────────────────────────────────────────────

def make_import_scan(graph_writer, asset_store) -> ToolDescriptor:
    """`import_scan`: il file nello store, la carta d'identità nel grafo, in
    una sola delta scritta da s3Dgraphy."""
    from .tools import _now, _process_node

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from s3dgraphy import api
        from s3dgraphy.model_card import MEDIA_TYPES, kind_of

        from .collocazione import missing as missing_origins
        from .collocazione import named, without_origins
        from .serie import _subjects

        raw = slots.get("scan")
        filename = str(slots.get("filename") or "").strip() or "modello"
        digest = str(slots.get("sha256") or "").strip()
        if (not isinstance(raw, (bytes, bytearray)) or not raw) and digest:
            # il secondo passo: i byte li ha già il nodo, dalla lettura
            raw = asset_store.get(digest if ":" in digest else f"sha256:{digest}")
        if not isinstance(raw, (bytes, bytearray)) or not raw:
            return ToolResult(ok=False, message="Non ho ricevuto nessun file.",
                              data={"reason": "no-file"})
        raw = bytes(raw)
        media_said = str(slots.get("media_type") or "")
        kind = kind_of(raw, filename, media_said)
        if not kind:
            return ToolResult(
                ok=False,
                message=(f"«{filename}» non è un modello che so leggere: "
                         f"porta un glb, un usdz o un ply."),
                data={"reason": "not-a-scan", "filename": filename})
        subjects: List[str] = []
        names: List[str] = []
        if slots.get("subjects"):
            subjects, names, why = _subjects(graph_writer, slots.get("subjects"))
            if why:
                return ToolResult(ok=False,
                                  message=f"«{names[0]}» non è un'unità di questa stanza.",
                                  data={"reason": why, "subject": names[0]})
        card = api.read_model_card(raw, filename, media_said)
        said = slots.get("card") if isinstance(slots.get("card"), dict) else {}
        card = merge_card(card, said)
        card.represents = subjects
        if subjects:
            from s3dgraphy.model_card import DECLARED
            card.sources["represents"] = DECLARED
        # LE ORIGINI, TUTTE E QUATTRO (E.D., 27 dic 2026, `app/collocazione.py`):
        # una collocazione detta a metà non si scrive — né una nuova, né un
        # ritiro. Il modello resta un documento; quella in vigore, se c'è, resta
        said_placement = {c: dict(v) for c, v in card.placement.items()}
        gaps = missing_origins(card.placement)
        if any((v or {}).get("origin") == "control" for v in card.placement.values()):
            gaps = []                 # una carta non ha punti di controllo: lo dice s3Dgraphy
        if gaps:
            card.placement = {}
        media_type = MEDIA_TYPES[kind]
        stored = asset_store.put(raw, media_type)
        ref = stored["ref"]
        hexd = _hex(ref)
        at = _now()
        stem = filename.rsplit(".", 1)[0] if "." in filename else filename
        label = str(slots.get("name") or "").strip() or stem
        model_id = f"model.{hexd[:12]}"
        around = _authors_graph(graph_writer, subjects, model_id)
        in_force = None
        if gaps:
            # senza il vicinato del modello s3Dgraphy non ritira niente: la
            # collocazione in vigore non si tocca con un «non so»
            in_force = _in_force(around, model_id)
            around = _authors_graph(graph_writer, subjects)
        run = api.build_model_card_delta(
            card, checksum=ref, url=stored.get("url") or ref, media_type=media_type,
            filename=filename, name=label, residency="reference",
            author=author, at=at, graph=around)
        if not run.ok:
            return ToolResult(ok=False, message=run.message,
                              data={"reason": "card", "card": card.as_dict()})
        # LA GUARDIA SULLA DELTA: nessuna registrazione senza le sue origini
        # entra nella stanza, da qualunque strada sia arrivata
        bad = without_origins(run.delta.nodes)
        if bad:
            return ToolResult(
                ok=False,
                message=(f"Non scrivo una collocazione senza le sue origini: di "
                         f"{named(bad[0]['missing'])} non si sa da dove viene. "
                         f"Non ho scritto niente."),
                data={"reason": "placement-without-origins", "transforms": bad,
                      "card": card.as_dict()})
        what = {"lidar": "scansione LiDAR", "photogrammetry": "modello fotogrammetrico",
                "existing": "modello", "other": "modello"}.get(card.method or "", "modello")
        tool = _name(card.software) or _name(card.app)
        delta = run.delta
        delta.process = _process_node(
            "import_scan", author, f"scan:{hexd}",
            f"{what} «{label}» ({kind}{', ' + tool if tool else ''})"
            + (f" per {', '.join(names)}" if names else ""))
        delta.author = author
        graph_writer.apply(delta)
        placement = card.placement
        misurate = [c for c, v in placement.items() if v.get("origin") == "prior"]
        if gaps and said_placement:
            # DETTA A METÀ: niente collocazione, il modello resta un documento
            how = (f", la collocazione non è scritta: di {named(gaps)} non si sa "
                   f"da dove viene. Il modello resta un documento, da collocare "
                   f"in EMStudio"
                   + (", e la collocazione di prima resta in vigore." if in_force
                      else "."))
        elif gaps and in_force:
            how = (", nessuna origine detta: la collocazione di prima resta in "
                   "vigore.")
        elif run.withdrawn_id:
            # IL RITIRO (s3Dgraphy dev243): il file era collocato, la carta
            # ora non misura nulla; la collocazione di prima resta come storia
            how = (", niente di misurato: la collocazione di prima è ritirata "
                   "(resta nella storia del modello), da collocare in EMStudio.")
        elif not placement:
            how = ", la collocazione da dire in EMStudio."
        elif not misurate:
            # NIENTE DI MISURATO (s3Dgraphy dev242, ritocco 5): tutte le
            # componenti dette sono arbitrarie, e la carta non scrive la
            # registrazione — come lo sbarco fotogrammetrico senza priori
            how = ", niente di misurato: nessuna collocazione scritta, da collocare in EMStudio."
        elif len(misurate) == 4:
            how = ", collocato."
        else:
            how = (", " + ("in scala" if "scale" in misurate else "senza scala misurata")
                   + (", con il nord" if "orientation" in misurate else "")
                   + (" e la posizione del GNSS" if "position" in misurate else "")
                   + ", da collocare in EMStudio.")
        # IL GIUDICE DI s3Dgraphy (dev247), dopo: EMStudio lo mostrerà nello
        # Spazio? Dipende dalla stanza (georeferenziata o no), non da qui
        admission = _admission(graph_writer, run.model_id) if run.transform_id else None
        if admission and admission.get("verdict") == "refused" and not run.withdrawn_id:
            how += (f" Nello Spazio di EMStudio non entra ancora: "
                    f"{named(m['component'] for m in admission.get('missing') or [])} "
                    f"da misurare.")
        return ToolResult(
            ok=True,
            message=f"{what[0].upper()}{what[1:]} nella stanza con la sua carta d'identità{how}",
            delta=delta,
            data={"model_id": run.model_id, "sha256": ref, "format": kind,
                  "card": card.as_dict(), "acquisition_id": run.acquisition_id,
                  "process_id": run.process_id, "transform_id": run.transform_id,
                  "withdrawn_id": run.withdrawn_id,
                  "subjects": subjects, "warnings": run.warnings,
                  # detta a metà: le componenti senza origine, e niente scritto
                  "placement_unwritten": gaps if said_placement else [],
                  "placement_said": said_placement,
                  "in_force_kept": bool(gaps and in_force),
                  "admission": admission,
                  # le origini SCRITTE: senza registrazione (niente di misurato)
                  # nessuna; con un ritiro quelle dell'atto (arbitrarie o nessuna)
                  "origins": {c: (placement.get(c) or {}).get("origin") if run.transform_id else None
                              for c in ("scale", "levelling", "orientation", "position")}})

    return ToolDescriptor(
        name="import_scan", intents=[],
        input_schema=[Slot("scan", "bytes", False, "il file del modello"),
                      Slot("sha256", "string", False, "i byte già letti dal nodo"),
                      Slot("filename", "string", False, "il nome del file"),
                      Slot("media_type", "string", False, "il tipo MIME"),
                      Slot("subjects", "object", False, "le US che rappresenta"),
                      Slot("card", "object", False, "la carta d'identità detta"),
                      Slot("name", "string", False, "il nome del modello")],
        description="Un modello fatto altrove (scansione LiDAR, fotogrammetria; glb, "
                    "usdz, ply) entra nella stanza con la sua carta d'identità: chi, "
                    "quando, con che cosa, che cosa rappresenta, da che cosa viene "
                    "ognuna delle quattro componenti della collocazione.",
        service="s3dgraphy", handler=handler)


def _authors_graph(graph_writer, subjects: List[str], model_id: str = "") -> Any:
    """Un grafo di lavoro con gli autori della stanza, le US dette e il
    VICINATO DEL MODELLO, se è già nella stanza: chi ha fatto il modello, se
    c'è già col suo ORCID iD, è lo stesso nodo; le US s3Dgraphy le controlla;
    e un file reimportato senza nulla di misurato RITIRA la collocazione in
    vigore (s3Dgraphy dev243, `build_model_card_delta(graph=…)`: senza il
    modello e le sue registrazioni nel grafo non potrebbe)."""
    from s3dgraphy import api
    try:
        section = graph_writer.section()
    except Exception:                              # noqa: BLE001 — niente grafo, niente riuso
        return None
    from s3dgraphy.crdt import is_removed, live_edges

    from .modello import neighbourhood
    live = {str(n.get("id")): n for n in section.get("nodes") or [] if not is_removed(n)}
    keep = {nid for nid, n in live.items()
            if n.get("node_type") == "author" or nid in subjects}
    edges: List[Dict[str, Any]] = []
    if model_id and model_id in live:
        around, edges = neighbourhood(model_id, live, list(live_edges(section)))
        keep |= around
    graph, _ = api.load_emjson({
        "header": {"format": "em.json", "version": "1.0"},
        "graph": {"graph_id": "stratifield-scratch",
                  "nodes": [dict(live[n]) for n in keep],
                  "edges": [dict(e) for e in edges]}})
    return graph


def _in_force(graph: Any, model_id: str) -> Optional[str]:
    """L'id della collocazione in vigore del modello nel grafo di lavoro, o
    `None` (modello nuovo, o mai collocato)."""
    if graph is None or graph.find_node_by_id(model_id) is None:
        return None
    from s3dgraphy.geometry.registration import registration_in_force
    found = registration_in_force(graph, model_id)
    return getattr(found, "node_id", None) if found is not None else None


def _admission(graph_writer, model_id: str) -> Optional[Dict[str, Any]]:
    """Il verdetto del giudice di s3Dgraphy (`api.space_admission`) sulla
    collocazione in vigore, letto sulla stanza appena scritta: `{verdict,
    placement, system, missing}`, o `None` se la stanza non si legge."""
    from s3dgraphy import api
    try:
        graph, _ = api.load_emjson({"header": {"format": "em.json", "version": "1.0"},
                                    "graph": graph_writer.section()})
        said = api.space_admission(graph, model_id)
    except Exception:                              # noqa: BLE001 — una lettura in più
        return None
    return {k: said.get(k) for k in ("verdict", "placement", "system", "missing", "message")}
