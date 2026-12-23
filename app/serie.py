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
    """Un'acquisizione che è una serie per la fotogrammetria."""
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return (node.get("node_type") == "dtc_acquisition"
            and data.get("technique") == SERIES_TECHNIQUE)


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
        acquisition, edges = _acquisition_delta(
            resources, acq_id=acq_id, name=label, metadata=metadata,
            author=author, at=at)
        nodes = [*resources, acquisition]

        # LA FOTOCAMERA, dal primo scatto: un fatto della serie, non di ogni foto
        first = asset_store.get(refs[0])
        camera = _camera(exif.read(first) or {}) if first else None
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
                      Slot("name", "string", False, "il nome della serie")],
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
        points.append({"id": name,
                       "world": world if all(v is not None for v in world) else [],
                       "observations": []})
    if not points:
        return None
    return {"name": GCPS_NAME, "crs": str(crs).strip() if str(crs or "").strip() else None,
            "points": points}
