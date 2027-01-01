"""LA SERIE DI FOTO PER LA FOTOGRAMMETRIA (MICRO 23 dicembre 2026).

E.D., 23 dicembre 2026, mattina: «sarebbe utile una funzione per scattare una
serie di foto per la fotogrammetria di una o più US». Non è una foto alla volta
legata a un'unità: è **un'acquisizione**, una serie di scatti che nasce per
diventare un modello 3D.

## DOVE VIVE NEL GRAFO

Niente di nuovo nel modello: tutto c'è già in s3Dgraphy (`dtc/ingest.py`).

* **la serie** è un `DTCAcquisitionNode` (crmdig:D12), costruito da
  `api.bucket_acquisition` — la regola della libreria, non una copia: l'id,
  `member_count`, `dtc_kind`, il timbro. `dtc_kind` è `photo` (asse
  `acquisition`, famiglia `capture`); `data.technique` è `photogrammetry`, cioè
  il processo che la serie aspetta;
* **gli scatti** sono `ResourceNode`, membri della serie con `dtc_had_output`.
  **Non** si legano uno per uno all'unità (decisione di E.D.): sessanta archi
  `has_linked_resource` renderebbero illeggibile la scheda della US;
* **le US** stanno in `data.subjects` (`SUBJECTS_KEY`). Un arco da un evento
  DTC verso la cosa documentata NON c'è nel datamodel (connections 1.6.80:
  da `DTCNode` partono solo `dtc_had_input`, `dtc_had_output`,
  `dtc_happened_on_device`, `has_author`). Non lo si inventa: la proposta è nel
  referto del 23 dicembre, e `tests/test_la_serie_per_la_fotogrammetria.py`
  diventa rosso il giorno che l'arco compare;
* **la fotocamera** è il `dtc_device` dell'EXIF del primo scatto, sulla serie
  (`dtc_happened_on_device`) e non su ogni foto;
* **l'atto** è il D7 `close_series` di chi ha chiuso la serie.

Il modello che la ricostruzione produrrà lo scrive il server
(`s3dgraphy.photogrammetry.build_photogrammetry_delta`): un D7 con
`dtc_had_input` verso QUESTA acquisizione, la risorsa del modello, e
`has_linked_resource` dalla US che gli si passa come `subject`.

## IN DUE TEMPI, PER LA RETE CHE CADE

1. ogni scatto **si deposita** (`series_shot`): byte verificati col digest
   dichiarato, nello stesso store delle foto singole — la dispensa del nodo
   quando c'è (`app/spool.py`), che li porta su quando torna la rete. Niente
   nel grafo;
2. alla chiusura (`close_series`) il nodo controlla che **tutti** i byte siano
   arrivati. Se ne manca anche uno, non scrive niente e dice quali: il telefono
   li rimanda e richiude. Se ci sono tutti, risorse, acquisizione, fotocamera e
   D7 entrano **in una sola delta**. Chiudere due volte è lo stesso atto: gli
   id derivano dalla serie e dai digest.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .contract import GraphDelta, Slot, ToolDescriptor, ToolResult, stable_id
from .spool import verify as spool_verify

#: Dove stanno le US di una serie, finché il datamodel non ha un arco.
SUBJECTS_KEY = "subjects"
#: Il processo che la serie aspetta (asse `process` dei `dtc_kinds`).
SERIES_TECHNIQUE = "photogrammetry"
#: Che cosa è la serie sull'asse `acquisition` (famiglia `capture`).
SERIES_KIND = "photo"
#: Lo strumento che scrive la serie, nel D7 e nei dati.
SOURCE = "stratigraph-chatbot"


def _hex(ref: str) -> str:
    ref = str(ref or "").strip().lower()
    return ref.split(":", 1)[1] if ":" in ref else ref


def _ref(ref: str) -> str:
    hexd = _hex(ref)
    return f"sha256:{hexd}" if hexd else ""


def acquisition_id(serie: str) -> str:
    """L'id dell'acquisizione di una serie: deriva dall'id della serie che il
    telefono ha dato all'apertura, così una chiusura ripetuta è lo stesso atto."""
    return stable_id("acquisition", f"serie:{serie}")


def resource_id(serie: str, digest: str) -> str:
    """L'id di uno scatto della serie: la serie e i suoi byte."""
    return f"serie.{stable_id('serie', serie)[:8]}.photo.{_hex(digest)[:12]}"


def is_series(node: Dict[str, Any]) -> bool:
    """Un'acquisizione che è una serie per la fotogrammetria.

    Una serie ha le sue US (`subjects`, la serie non si apre senza): la cattura
    che la carta d'identità di un modello importato scrive (27 dicembre 2026,
    `s3dgraphy.model_card`) ha anch'essa `technique` `photogrammetry`, ma non
    è una serie di questo nodo — le sue US sono archi, non `subjects`."""
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return (node.get("node_type") == "dtc_acquisition"
            and data.get("technique") == SERIES_TECHNIQUE
            and SUBJECTS_KEY in data)


def _named(node: Dict[str, Any]) -> str:
    return str(node.get("name") or node.get("id") or "").split(" — ")[0].strip()


def _subjects(graph_writer, said: Any) -> Tuple[List[str], List[str], str]:
    """Le US della serie: `(ids, nomi, "")`, o `([], [], perché no)`."""
    from .unita import is_unit

    ids = [str(s).strip() for s in (said or []) if str(s or "").strip()]
    if not ids:
        return [], [], "no-subject"
    names: List[str] = []
    for sid in ids:
        found = graph_writer.node(sid) if graph_writer.has_node(sid) else None
        if found is None or not is_unit(found):
            return [], [sid], "unknown-unit"
        names.append(_named(found))
    return list(dict.fromkeys(ids)), names, ""


def _acquisition_delta(resources: List[Dict[str, Any]], *, acq_id: str, name: str,
                       metadata: Dict[str, Any], author: Optional[str],
                       at: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """L'acquisizione e i suoi archi, COME LI FA s3Dgraphy: `bucket_acquisition`
    su un grafo di lavoro con le sole risorse, e se ne legge ciò che è comparso
    (la stessa scelta di `tools.py` e `timbro.py`)."""
    from s3dgraphy import api

    graph, _ = api.load_emjson({
        "header": {"format": "em.json", "version": "1.0"},
        "graph": {"graph_id": "stratifield-scratch", "nodes": resources, "edges": []}})
    out = api.bucket_acquisition(graph, [r["id"] for r in resources],
                                 acquisition_id=acq_id, name=name,
                                 dtc_kind=SERIES_KIND, metadata=metadata,
                                 author=author, at=at)
    if not out.get("acquisition_id"):
        raise ValueError("; ".join(out.get("warnings") or ["acquisizione non creata"]))
    doc = api.graph_to_emjson(graph)
    section = doc.get("graph") or next(iter((doc.get("graphs") or {}).values()), {})
    node = next(n for n in section.get("nodes") or [] if n.get("id") == acq_id)
    edges = [e for e in section.get("edges") or [] if e.get("source") == acq_id]
    return node, edges


def make_series_shot(graph_writer, asset_store) -> ToolDescriptor:
    """Uno scatto della serie: i byte nello store, niente nel grafo."""

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        photo = slots.get("photo")
        serie = str(slots.get("serie") or "").strip()
        if not isinstance(photo, (bytes, bytearray)) or not photo:
            return ToolResult(ok=False, message="Non ho ricevuto nessuna foto.",
                              data={"reason": "no-photo"})
        try:
            spool_verify(bytes(photo), str(slots.get("sha256") or ""))
        except ValueError as storto:
            return ToolResult(ok=False, message=str(storto),
                              data={"serie": serie, "reason": "digest-mismatch"})
        stored = asset_store.put(bytes(photo),
                                 str(slots.get("media_type") or "image/jpeg"))
        return ToolResult(ok=True, message="Scatto arrivato al nodo.",
                          data={"serie": serie, "sha256": stored["ref"],
                                "created": stored.get("created")})

    return ToolDescriptor(
        name="series_shot", intents=[],
        input_schema=[Slot("serie", "string", True, "l'id della serie"),
                      Slot("photo", "bytes", True, "i byte dello scatto"),
                      Slot("sha256", "string", False, "il digest atteso"),
                      Slot("media_type", "string", False, "il tipo MIME")],
        description="Uno scatto di una serie arriva al nodo: i byte nello "
                    "store, niente nel grafo finché la serie non si chiude.",
        service="s3dgraphy", writes=False, handler=handler)


def make_close_series(graph_writer, asset_store) -> ToolDescriptor:
    """La serie chiusa diventa UNA acquisizione nella stanza, se tutti i byte
    sono arrivati."""
    from .tools import _camera, _now, _process_node, exif

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        serie = str(slots.get("serie") or "").strip()
        name = str(slots.get("name") or "").strip()
        shots = [s for s in (slots.get("shots") or []) if isinstance(s, dict)
                 and _hex(s.get("sha256") or "")]
        if not serie or not shots:
            return ToolResult(ok=False, message="La serie non ha scatti.",
                              data={"serie": serie, "reason": "no-shots"})
        subjects, names, why = _subjects(graph_writer, slots.get("subjects"))
        if why == "no-subject":
            return ToolResult(ok=False,
                              message="Dimmi di quali US è la serie.",
                              data={"serie": serie, "reason": why})
        if why:
            return ToolResult(ok=False,
                              message=f"«{names[0]}» non è un'unità di questa stanza.",
                              data={"serie": serie, "reason": why, "subject": names[0]})

        # TUTTI I BYTE, o niente nel grafo
        refs = list(dict.fromkeys(_ref(s["sha256"]) for s in shots))
        missing = [r for r in refs if asset_store.head(r) is None]
        if missing:
            quanti = len(missing)
            return ToolResult(
                ok=False,
                message=(f"Al nodo manca{'no' if quanti > 1 else ''} ancora "
                         f"{quanti} scatt{'i' if quanti > 1 else 'o'} della serie: "
                         f"la serie entra nella stanza quando arrivano tutti."),
                data={"serie": serie, "reason": "bytes-missing", "missing": missing})

        acq_id = acquisition_id(serie)
        label = name or f"Serie per la fotogrammetria · {', '.join(names)}"
        at = _now()
        resources: List[Dict[str, Any]] = []
        by_ref = {_ref(s["sha256"]): s for s in shots}
        for index, ref in enumerate(refs):
            shot = by_ref[ref]
            head = asset_store.head(ref) or {}
            resources.append({
                "id": resource_id(serie, ref), "node_type": "resource",
                "name": str(shot.get("filename") or f"scatto {index + 1:03d}.jpg"),
                "data": {"url": head.get("url") or ref, "checksum": ref,
                         "residency": "reference",
                         "media_type": str(shot.get("media_type")
                                           or head.get("media_type") or "image/jpeg"),
                         "created_by": author, "created_at": at}})
        metadata: Dict[str, Any] = {
            "technique": SERIES_TECHNIQUE, SUBJECTS_KEY: subjects,
            "serie": serie, "source": SOURCE, "lang": "it",
            "created_by": author}
        metadata.update(_extra_metadata(slots))
        # LA FOTO DEL MARKER (MICRO GCP sul campo, 26 dic): è uno scatto della
        # serie, e il punto nomina la sua risorsa invece del digest
        for point in (metadata.get(GCPS_KEY) or {}).get("points") or []:
            if point.get("photo"):
                ref = _ref(point["photo"])
                point["photo"] = resource_id(serie, ref) if ref in by_ref else ""
                if not point["photo"]:
                    point.pop("photo")
        # IL RILIEVO: il file è una risorsa della stanza, e i punti con
        # coordinate un GCPSet legato a lui (`api.gcp_set_from_survey`)
        survey_nodes, survey_edges, why_not = _survey_delta(
            slots.get("survey"), metadata.get(GCPS_KEY), serie=serie,
            asset_store=asset_store, author=author, at=at)
        if why_not:
            return ToolResult(ok=False, message=why_not,
                              data={"serie": serie, "reason": "survey"})
        acquisition, edges = _acquisition_delta(
            resources, acq_id=acq_id, name=label, metadata=metadata,
            author=author, at=at)
        nodes = [*resources, acquisition, *survey_nodes]
        edges.extend(survey_edges)

        # LA FOTOCAMERA, dal primo scatto che la dice (uno dalla vista dal vivo
        # del browser non ha EXIF): un fatto della serie, non di ogni foto
        camera = None
        for ref in refs:
            raw = asset_store.get(ref)
            camera = _camera(exif.read(raw) or {}) if raw else None
            if camera:
                break
        if camera:
            nodes.append(camera)
            edges.append({"id": f"{acq_id}__dtc_happened_on_device__{camera['id']}",
                          "source": acq_id, "target": camera["id"],
                          "edge_type": "dtc_happened_on_device"})

        process = _process_node(
            "close_series", author, acq_id,
            f"serie «{label}»: {len(resources)} scatti per {', '.join(names)}")
        delta = GraphDelta(nodes=nodes, edges=edges, process=process, author=author)
        graph_writer.apply(delta)
        return ToolResult(
            ok=True,
            message=(f"Serie consegnata: {len(resources)} scatti, "
                     f"{', '.join(names)}."),
            delta=delta,
            data={"serie": serie, "acquisition_id": acq_id,
                  "count": len(resources), "subjects": subjects})

    return ToolDescriptor(
        name="close_series", intents=[],
        input_schema=[Slot("serie", "string", True, "l'id della serie"),
                      Slot("shots", "object", True, "gli scatti, per digest"),
                      Slot("subjects", "object", False, "le US della serie"),
                      Slot("name", "string", False, "il nome della serie"),
                      Slot("survey", "object", False,
                           "il rilievo dei capisaldi: {filename, text}")],
        description="Una serie di scatti per la fotogrammetria diventa una "
                    "sola acquisizione (D12) nella stanza, con le sue US.",
        service="s3dgraphy", handler=handler)


def _extra_metadata(slots: Dict[str, Any]) -> Dict[str, Any]:
    """Quello che la serie porta oltre agli scatti e alle US: i marker."""
    gcps = gcps_of(slots.get("markers") or [], slots.get("crs"))
    return {GCPS_KEY: gcps} if gcps else {}


# ── I MARKER (punto 4) ──────────────────────────────────────────────────────
#
# Sul telefono un marker è un NOME e, se si sanno, tre COORDINATE in un CRS
# dichiarato — o in una griglia locale di cantiere (CRS assente). I punti sulle
# foto (`observations`, immagine e pixel) si segnano alla scrivania: dal
# telefono partono vuoti.
#
# La forma è quella che il server sa leggere, `GCPSetIn`
# (stratigraph-server/app/main.py): `{id, name, crs, points: [{id, world:
# [x, y, z], observations: [...]}]}`. Un marker senza coordinate ha `world: []`
# — `GCPSetIn` lo legge, e chi chiede la ricostruzione lo lascia fuori
# (`engine_gcps`): un punto senza coordinate non controlla niente
# (`s3dgraphy.api.gcp_set` lo rifiuta).

#: Dove stanno i marker di una serie.
GCPS_KEY = "gcps"
GCPS_NAME = "Marker della serie"


def _number(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value or "").strip().replace(" ", "").replace(",", ".")
    try:
        return float(text) if text else None
    except ValueError:
        return None


def gcps_of(markers: Any, crs: Any) -> Optional[Dict[str, Any]]:
    """I marker di una serie come un insieme di punti di controllo, o None."""
    points: List[Dict[str, Any]] = []
    seen = set()
    for marker in markers or []:
        if not isinstance(marker, dict):
            continue
        name = str(marker.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        world = [_number(marker.get(k)) for k in ("x", "y", "z")]
        point: Dict[str, Any] = {"id": name,
                                 "world": world if all(v is not None for v in world) else [],
                                 "observations": []}
        # DA DOVE VIENE (MICRO GCP sul campo): `survey`, un caposaldo del
        # rilievo trovato sullo scavo; e la foto del marker, se c'è
        if str(marker.get("from") or "") == "survey":
            point["from"] = "survey"
        if str(marker.get("photo") or "").strip():
            point["photo"] = str(marker["photo"]).strip()
        points.append(point)
    if not points:
        return None
    return {"name": GCPS_NAME, "crs": str(crs).strip() if str(crs or "").strip() else None,
            "points": points}


# ── I CAPISALDI DA UN RILIEVO (MICRO GCP sul campo, 26 dic 2026) ────────────
#
# Sullo scavo ci sono già dei punti misurati: i capisaldi della stazione
# totale, in un CSV. Il telefono carica il file, il nodo lo legge con la
# regola di s3Dgraphy (`api.gcp_set_from_survey`: intestazione seguita, `;`
# con la virgola decimale, nomi doppi detti), chi scava cerca i punti per nome
# e segna quelli che trova, con la foto del marker. Alla chiusura il file
# diventa una risorsa della stanza e i punti con coordinate un `GCPSetNode`
# legato a lui (`has_linked_resource`, set → file): così la stanza sa da dove
# vengono le coordinate. Il set della serie che il server legge resta in
# `data.gcps` dell'acquisizione, con `survey` e `gcp_set` che li nominano:
# nel datamodel un arco dall'acquisizione al set non c'è.

#: Il nome del set nato da un rilievo.
SURVEY_SET_NAME = "Capisaldi della serie"


def read_survey(text: str) -> Dict[str, Any]:
    """I punti di un rilievo, letti da s3Dgraphy: `{points, skipped,
    delimiter, columns}`. Solleva `ValueError` se non ce n'è nessuno."""
    from s3dgraphy import api
    try:
        out = api.gcp_set_from_survey(str(text or ""), "gcp.survey.preview")
    except Exception as exc:                       # noqa: BLE001 — GeoreferencingError
        raise ValueError(str(exc)) from None
    return {"points": [{"id": p["id"], "world": p["world"]}
                       for p in out["gcp_set"].points],
            "skipped": out.get("skipped") or [], "delimiter": out.get("delimiter"),
            "columns": out.get("columns")}


def survey_resource_id(serie: str, ref: str) -> str:
    return f"serie.{stable_id('serie', serie)[:8]}.survey.{_hex(ref)[:12]}"


def _survey_delta(survey: Any, gcps: Optional[Dict[str, Any]], *, serie: str,
                  asset_store, author: Optional[str], at: str
                  ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Il file del rilievo e il set dei punti trovati: `(nodi, archi, "")`, o
    `([], [], perché no)`. Niente rilievo, niente da fare."""
    if not isinstance(survey, dict) or not str(survey.get("text") or "").strip():
        return [], [], ""
    from s3dgraphy import api
    text = str(survey["text"])
    raw = text.encode("utf-8")
    stored = asset_store.put(raw, "text/csv")
    ref = stored["ref"]
    filename = str(survey.get("filename") or "rilievo.csv").strip() or "rilievo.csv"
    res_id = survey_resource_id(serie, ref)
    resource = {"id": res_id, "node_type": "resource", "name": filename,
                "description": "rilievo dei capisaldi",
                "data": {"url": stored.get("url") or ref, "checksum": ref,
                         "residency": "reference", "media_type": "text/csv",
                         "created_by": author, "created_at": at}}
    nodes: List[Dict[str, Any]] = [resource]
    edges: List[Dict[str, Any]] = []
    gcps = gcps if isinstance(gcps, dict) else None
    measured = [{"id": p["id"], "world": p["world"]}
                for p in (gcps or {}).get("points") or [] if len(p.get("world") or []) == 3]
    if gcps is not None:
        gcps["survey"] = res_id
    if not measured:
        return nodes, edges, ""
    set_id = stable_id("gcpset", f"serie:{serie}")
    try:
        born = api.gcp_set_from_survey(text, set_id, crs=(gcps or {}).get("crs"),
                                       survey=res_id, name=SURVEY_SET_NAME)
        found = api.gcp_set(set_id, measured, crs=(gcps or {}).get("crs"),
                            name=SURVEY_SET_NAME)
    except Exception as exc:                       # noqa: BLE001
        return [], [], f"Il rilievo non si legge: {exc}"
    payload = found.to_dict()
    payload["node_type"] = payload.pop("type")
    payload["data"] = {**payload.get("data", {}), "created_by": author, "created_at": at}
    nodes.append(payload)
    for e in born["edges"]:
        edges.append({"id": f"{e['source']}__{e['edge_type']}__{e['target']}", **e})
    gcps["gcp_set"] = set_id
    return nodes, edges, ""


def make_read_survey(graph_writer, asset_store) -> ToolDescriptor:
    """Leggere un rilievo: i punti, per cercarli sullo scavo. Non scrive."""

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        name = str(slots.get("filename") or "rilievo").strip()
        try:
            out = read_survey(str(slots.get("text") or ""))
        except ValueError as exc:
            return ToolResult(ok=False,
                              message=f"In «{name}» non trovo punti con nome e tre "
                                      f"coordinate: {exc}",
                              data={"reason": "no-points", "filename": name})
        n = len(out["points"])
        return ToolResult(ok=True,
                          message=f"Rilievo «{name}»: {n} punt{'i' if n != 1 else 'o'}.",
                          data={"filename": name, **out})

    return ToolDescriptor(
        name="read_survey", intents=[],
        input_schema=[Slot("text", "string", True, "il testo del file del rilievo"),
                      Slot("filename", "string", False, "il nome del file")],
        description="Legge i punti di un rilievo (CSV, stazione totale) con la "
                    "regola di s3Dgraphy, per cercarli sullo scavo. Non scrive.",
        service="s3dgraphy", writes=False, handler=handler)


# ── «RICOSTRUISCI» (punto 5) ────────────────────────────────────────────────
#
# Dal telefono e dalla scrivania, la stessa richiesta al server
# (`POST /v1/photogrammetry`, stratigraph-server/app/main.py):
#
# * `cluster` = l'acquisizione della serie: il server legge i membri
#   (`dtc_had_output`) e preleva i byte dal suo store (`stage_cluster`);
# * `subject` = le US della serie, tutte: una stringa se è una sola, la lista
#   se sono più (il server accetta `str | list[str]`, `subjects_of`) e il modello
#   si lega a ciascuna;
# * `mode` = `absolute` solo se i marker bastano davvero a registrare: un CRS e
#   almeno tre punti con coordinate E segnati sulle foto (`gcp_set(...)
#   .solvable`, la regola di s3Dgraphy). Altrimenti `local`, e lo si dice.
#   Mandare `absolute` con punti non segnati vorrebbe dire una corsa di ore che
#   il server rifiuta alla fine (`build_photogrammetry_delta`), quando ha già
#   consumato il motore.
#
# Il lavoro si segue interrogando il server (`GET /v1/photogrammetry/{id}`).
# Quale lavoro appartiene a quale serie lo ricorda QUESTO nodo (`JOBS`), in
# memoria come fa il server: il telefono e la scrivania parlano allo stesso
# nodo, e un riavvio lo dimentica — il modello, quando arriva, sta nel grafo.

#: acquisizione → l'ultimo lavoro chiesto da qui: `{job_id, room, mode, at}`
JOBS: Dict[str, Dict[str, Any]] = {}


def engine_gcps(gcps: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], str]:
    """I punti di controllo da mandare al motore, o `(None, perché)`.

    Solo i punti con coordinate e segnati su almeno una foto; il CRS deve
    esserci; il set deve essere risolvibile (s3Dgraphy, `GCPSetNode.solvable`)."""
    if not gcps or not gcps.get("points"):
        return None, "no-markers"
    usable = [p for p in gcps["points"] if len(p.get("world") or []) == 3]
    if not usable:
        return None, "no-coordinates"
    if not gcps.get("crs"):
        return None, "no-crs"
    observed = [p for p in usable if p.get("observations")]
    if not observed:
        return None, "not-marked"
    from s3dgraphy import api
    try:
        solved = api.gcp_set("gcp.check", observed, crs=gcps["crs"]).solvable
    except Exception:                              # noqa: BLE001 — un punto storto
        return None, "not-solvable"
    if not solved:
        return None, "not-solvable"
    # AL SERVER LA FORMA CHE LEGGE (`GCPSetIn`, `GCPPoint`): quello che la
    # serie sa in più (il rilievo, la foto del marker) resta nella stanza
    head = {k: gcps[k] for k in ("id", "name", "crs") if gcps.get(k) is not None}
    return {**head, "points": [{k: p[k] for k in ENGINE_POINT if k in p}
                               for p in observed]}, ""


#: i campi di un punto che il server legge (`stratigraph-server` `GCPPoint`)
ENGINE_POINT = ("id", "world", "observations", "uncertainty")


_WHY_LOCAL = {
    "no-markers": "in coordinate locali: la serie non ha marker",
    "no-coordinates": "in coordinate locali: i marker non hanno ancora coordinate",
    "no-crs": "in coordinate locali: i marker hanno coordinate in una griglia "
              "locale, senza un sistema di riferimento",
    "not-marked": "in coordinate locali: i marker si segnano sulle foto alla "
                  "scrivania, e poi la ricostruzione si georeferenzia",
    "not-solvable": "in coordinate locali: servono almeno tre marker con "
                    "coordinate segnati sulle foto",
}


def make_reconstruct_series(graph_writer, asset_store) -> ToolDescriptor:
    """«Ricostruisci»: la serie al motore del server."""

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        acq_id = str(slots.get("acquisition") or "").strip()
        node = graph_writer.node(acq_id) if acq_id and graph_writer.has_node(acq_id) else None
        if node is None or not is_series(node):
            return ToolResult(ok=False, message="Questa serie non è nella stanza.",
                              data={"acquisition": acq_id, "reason": "unknown-series"})
        room = getattr(graph_writer, "room_id", None)
        caller = getattr(graph_writer, "call", None)
        if not room or caller is None:
            return ToolResult(
                ok=False,
                message="La ricostruzione la fa il nodo della stanza: collegati a "
                        "una stanza e riprova. La serie resta qui.",
                data={"acquisition": acq_id, "reason": "no-room"})
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        subjects = [str(s) for s in data.get(SUBJECTS_KEY) or [] if s]
        gcps, why = engine_gcps(data.get(GCPS_KEY))
        payload: Dict[str, Any] = {"room_id": room, "cluster": acq_id,
                                   "mode": "absolute" if gcps else "local"}
        if subjects:
            # la lista intera (30 dicembre 2026, SF253b): il server accetta
            # `subject: str | list[str]` (`PhotogrammetryRequest`, main.py:4305)
            # e lega il modello a tutte le US. Una sola US resta una stringa,
            # com'è sempre stata, per un nodo di ieri.
            payload["subject"] = subjects if len(subjects) > 1 else subjects[0]
        if gcps:
            payload["gcps"] = gcps
        answer = caller("/v1/photogrammetry", payload)
        if answer is None:
            return ToolResult(
                ok=False,
                message="Il nodo non risponde. La serie è al sicuro nella "
                        "stanza: riprova quando torna la rete.",
                data={"acquisition": acq_id, "reason": "unreachable"})
        if answer.get("detail") or not answer.get("job_id"):
            detail = str(answer.get("detail") or "nessun lavoro avviato")
            return ToolResult(ok=False, message=f"Il nodo ha detto: {detail}",
                              data={"acquisition": acq_id, "reason": "refused",
                                    "status": answer.get("status"), "detail": detail})
        job = {"job_id": str(answer["job_id"]), "room": room, "mode": payload["mode"],
               "subject": subjects[0] if subjects else "", "subjects": subjects,
               "at": answer.get("created_at"),
               "image_count": int(answer.get("image_count") or 0),
               "status": answer.get("status") or "queued"}
        JOBS[acq_id] = job
        where = ("georeferenziata" if payload["mode"] == "absolute"
                 else _WHY_LOCAL.get(why, "in coordinate locali"))
        return ToolResult(
            ok=True,
            message=(f"Ricostruzione avviata da "
                     f"{job['image_count'] or data.get('member_count') or '?'} "
                     f"scatti, {where}."),
            data={"acquisition": acq_id, **job, "subjects_left": [],
                  "why_local": why})

    return ToolDescriptor(
        name="reconstruct_series", intents=[],
        input_schema=[Slot("acquisition", "string", True,
                           "l'acquisizione della serie")],
        description="La serie va al motore fotogrammetrico del nodo; il "
                    "modello arriva nella stanza, legato alla US.",
        service="rest", handler=handler)


def job_view(answer: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Il lavoro come lo mostrano il telefono e la scrivania."""
    if answer is None:
        return {"status": "unreachable"}
    if answer.get("detail") and not answer.get("job_id"):
        return {"status": "unknown", "detail": str(answer["detail"])}
    keep = ("job_id", "status", "progress", "image_count", "error", "detail",
            "finished_at", "mode")
    out = {k: answer.get(k) for k in keep if answer.get(k) not in (None, "")}
    result = answer.get("result") if isinstance(answer.get("result"), dict) else {}
    if result.get("model_id"):
        out["model_id"] = result["model_id"]
    return out


# ── LA SERIE ALLA SCRIVANIA, UNA RIGA SOLA (punto 6) ────────────────────────
#
# La stanza la dice così: il nome, quanti scatti (gli archi `dtc_had_output`
# vivi, non la cache `member_count`), le US, i marker, e lo stato della
# ricostruzione — il modello se c'è (un D7 con `dtc_had_input` verso questa
# acquisizione e `dtc_had_output` verso una risorsa), altrimenti l'ultimo
# lavoro chiesto da questo nodo (`JOBS`). Gli scatti NON compaiono fra le foto
# della stanza: sono la serie (`members_of_series`).

def members_of_series(section: Dict[str, Any]) -> set:
    """Gli id delle risorse che sono scatti di una serie, vivi."""
    from s3dgraphy.crdt import live_edges

    series = {str(n.get("id")) for n in section.get("nodes") or [] if is_series(n)}
    return {str(e.get("target")) for e in live_edges(section)
            if e.get("edge_type") == "dtc_had_output" and str(e.get("source")) in series}


def series_of(section: Dict[str, Any],
              jobs: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Le serie della stanza, una riga ciascuna."""
    from s3dgraphy.crdt import is_removed, live_edges

    jobs = JOBS if jobs is None else jobs
    nodes = {str(n.get("id")): n for n in section.get("nodes") or []
             if not is_removed(n)}
    edges = list(live_edges(section))
    out: List[Dict[str, Any]] = []
    for nid, node in nodes.items():
        if not is_series(node):
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        members = [str(e.get("target")) for e in edges
                   if str(e.get("source")) == nid and e.get("edge_type") == "dtc_had_output"
                   and str(e.get("target")) in nodes]
        subjects = [{"id": str(s), "name": _named(nodes[str(s)]) if str(s) in nodes else str(s)}
                    for s in data.get(SUBJECTS_KEY) or []]
        points = ((data.get(GCPS_KEY) or {}).get("points") or [])
        processes = [str(e.get("source")) for e in edges
                     if str(e.get("target")) == nid and e.get("edge_type") == "dtc_had_input"]
        model = None
        for proc in processes:
            for e in edges:
                target = nodes.get(str(e.get("target")))
                if (str(e.get("source")) == proc and e.get("edge_type") == "dtc_had_output"
                        and target is not None and target.get("node_type") == "resource"):
                    model = {"id": str(target["id"]), "name": _named(target)}
                    # quante foto il motore ha usato DAVVERO: l'atto le conta
                    # (`image_count` di `build_photogrammetry_delta`, che il
                    # server riempie con le immagini usate, non le consegnate)
                    pdata = (nodes.get(proc) or {}).get("data")
                    used = pdata.get("image_count") if isinstance(pdata, dict) else None
                    if isinstance(used, int) and not isinstance(used, bool) and used > 0:
                        model["used"] = used
        out.append({
            "id": nid, "name": _named(node), "count": len(members),
            "subjects": subjects,
            "markers": len(points),
            "coords": len([p for p in points if len(p.get("world") or []) == 3]),
            "crs": (data.get(GCPS_KEY) or {}).get("crs") or "",
            "survey": _named(nodes[str((data.get(GCPS_KEY) or {}).get("survey"))])
            if str((data.get(GCPS_KEY) or {}).get("survey") or "") in nodes else "",
            "by": str(data.get("created_by") or ""),
            "at": str(data.get("created_at") or ""),
            "model": model,
            "job": dict(jobs[nid]) if nid in jobs else None})
    out.sort(key=lambda r: r["at"], reverse=True)
    return out


# ── I MODELLI 3D, A PARTE DALLE FOTO (MICRO la serie vista dall'iPad, 23 dic) ──
#
# La prova con l'iPad: il modello stava fra le «Foto» (Foto · 2), un riquadro
# grigio col bottone «ritira». Un modello è un prodotto DERIVATO della serie,
# non una foto: la stanza lo dice a parte, con l'etichetta che lo fa
# riconoscere — il motore (la `tool` del D7 che l'ha prodotto, l'unico posto in
# cui il grafo nomina un motore), la data, la serie da cui viene (il
# `dtc_had_input` del D7) e le US (le US della serie, più quella a cui il
# server lo lega con `has_linked_resource`).

#: Il `resource_type` che `build_photogrammetry_delta` scrive sulla risorsa.
MODEL_TYPE = "3d_model"


def is_model(node: Dict[str, Any]) -> bool:
    """Una risorsa che è un modello 3D."""
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return node.get("node_type") == "resource" and data.get("resource_type") == MODEL_TYPE


def _engine(tool: Any) -> str:
    """«NodeODM 3.5.4» dalla scheda dello strumento, o ""."""
    if not isinstance(tool, dict):
        return ""
    return " ".join(str(tool[k]).strip() for k in ("name", "version")
                    if str(tool.get(k) or "").strip())


def engine_of(data: Dict[str, Any]) -> str:
    """Il programma di un passo della DTC: la forma nuova, poi la vecchia.

    s3Dgraphy dev253 (MICRO-PYA8, `docs/data-to-nodes.md`): il programma di
    un'acquisizione o di un processo è il campo dichiarato `software`, una
    lista di `{name, version…}`, e non più `tool`. Una stanza che il server o
    EMStudio non hanno ancora convertito porta la forma vecchia: si legge
    quella solo se la nuova manca. È la stessa scelta di
    `data_to_nodes.software_name`, che però dà il nome senza la versione."""
    listed = data.get("software")
    for entry in listed if isinstance(listed, list) else [listed] if listed else []:
        said = _engine(entry) if isinstance(entry, dict) else str(entry or "").strip()
        if said:
            return said
    return _engine(data.get("tool"))


def models_of(section: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """I modelli 3D vivi della sezione, per id, ciascuno con la sua etichetta."""
    from s3dgraphy.crdt import is_removed, live_edges

    nodes = {str(n.get("id")): n for n in section.get("nodes") or []
             if not is_removed(n)}
    edges = list(live_edges(section))
    out: Dict[str, Dict[str, Any]] = {}
    for nid, node in nodes.items():
        if not is_model(node):
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        if data.get("removed"):
            continue
        engine, serie, units, source = "", None, [], "photogrammetry"
        for e in edges:
            if e.get("edge_type") != "dtc_had_output" or str(e.get("target")) != nid:
                continue
            proc = nodes.get(str(e.get("source")))
            if proc is None:
                continue
            pdata = proc.get("data") if isinstance(proc.get("data"), dict) else {}
            # UNA SCANSIONE LIDAR (26 dic 2026, `app/scansione.py`): l'ha
            # prodotta una cattura, e il «motore» è l'app che l'ha esportata
            # (la forma di prima, `scan.<hex>`, con `technique` e `app`), o una
            # cattura scritta dalla carta d'identità (27 dic: `dtc_kind`
            # `laserscanner`, l'app come `tool`)
            if proc.get("node_type") == "dtc_acquisition":
                if (pdata.get("technique") == "lidar"
                        or pdata.get("dtc_kind") == "laserscanner"):
                    source = "lidar"
                engine = engine or str(pdata.get("app") or "") or engine_of(pdata)
                units.extend(str(s) for s in pdata.get(SUBJECTS_KEY) or [])
                continue
            engine = engine or engine_of(pdata)
            for f in edges:
                acq = nodes.get(str(f.get("target")))
                if (str(f.get("source")) == str(proc.get("id"))
                        and f.get("edge_type") == "dtc_had_input"
                        and acq is not None and is_series(acq)):
                    serie = {"id": str(acq["id"]), "name": _named(acq)}
                    adata = acq.get("data") if isinstance(acq.get("data"), dict) else {}
                    units.extend(str(s) for s in adata.get(SUBJECTS_KEY) or [])
        carriers = []
        for e in edges:
            if e.get("edge_type") != "has_linked_resource" or str(e.get("target")) != nid:
                continue
            src = str(e.get("source"))
            if (nodes.get(src) or {}).get("node_type") == "document":
                carriers.append(src)          # la forma «documento»: le US sono sue
            else:
                units.append(src)
        units.extend(str(e.get("source")) for e in edges
                     if e.get("edge_type") in ("has_documentation", "has_linked_resource")
                     and str(e.get("target")) in carriers)
        seen: set = set()
        unita = []
        for uid in units:
            if uid in seen:
                continue
            seen.add(uid)
            unita.append({"id": uid, "name": _named(nodes[uid]) if uid in nodes else uid})
        #: COLLOCATO O DA COLLOCARE (23 dicembre 2026, `app/modello.py`)
        from .modello import card_of, placement_of
        dove = placement_of(nid, nodes, edges)
        #: LA CARTA D'IDENTITÀ (27 dicembre 2026): chi, quando, con che cosa,
        #: per quali US — letta da s3Dgraphy (`api.model_card_of`)
        carta = card_of(nid, nodes, edges)
        #: LA COLLOCAZIONE RITIRATA (s3Dgraphy dev243): chi l'ha ritirata,
        #: col nome che la stanza gli dà se c'è un autore con quell'ORCID iD
        ritiro = carta.get("withdrawn") if isinstance(carta.get("withdrawn"), dict) else None
        if ritiro and ritiro.get("by"):
            from s3dgraphy.editorial import normalize_orcid
            chi = normalize_orcid(str(ritiro["by"]))
            for a in nodes.values():
                if (a.get("node_type") == "author" and chi
                        and normalize_orcid(str((a.get("data") or {}).get("orcid") or "")) == chi):
                    ritiro["by_name"] = _named(a)
                    break
        if carta.get("method") == "lidar":
            source = "lidar"
        out[nid] = {"id": nid, "name": _named(node),
                    "placement": dove["placement"], "document": dove["document"],
                    "components": dove["components"], "source": source,
                    "url": str(data.get("url") or ""),
                    "sha256": str(data.get("checksum") or ""),
                    "media_type": str(data.get("media_type") or ""),
                    "at": str(data.get("created_at") or ""),
                    "by": str(data.get("created_by") or ""),
                    "engine": engine, "series": serie, "units": unita,
                    "card": carta}
    return out
