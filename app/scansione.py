"""UNA SCANSIONE LIDAR NELLA STANZA (MICRO GCP sul campo e scansioni LiDAR,
26 dicembre 2026, lanciato da E.D. il 24).

Un telefono o un tablet col LiDAR fa la scansione con un'app sua (Scaniverse,
Polycam, 3d Scanner App…) e la esporta: glb, usdz o ply. Qui il file diventa un
MODELLO DELLA STANZA, con le origini giuste per ognuna delle quattro componenti
della collocazione (s3Dgraphy 1.6.0.dev235, `RegistrationTransformNode`):

* **scala** `prior`, sensore `lidar`: il LiDAR misura le distanze, il modello è
  in metri;
* **orizzontamento** `prior`, sensore `imu_gravity`: le app LiDAR (ARKit,
  ARCore) allineano l'asse verticale alla gravità che misura l'IMU del
  telefono. Il prompt dice «sensore LiDAR»: il dispositivo è quello, ma il
  sensore che dà la verticale è l'accelerometro, e il vocabolario
  `em-placement` ha la voce sua. Se si preferisce `lidar` anche qui, è una
  riga (`LEVELLING_SENSOR`);
* **orientamento** e **posizione** `arbitrary`: il nord e il punto di partenza
  sono quelli del telefono all'avvio della scansione.

**Salvo dati migliori nel file**: un glb che negli `extras` dice la direzione
del nord (`trueHeading`, `heading`…) ha l'orientamento `prior` dalla bussola; uno
che dice latitudine e longitudine ha la posizione `prior` dal GNSS. Lo stesso
nei commenti dell'intestazione di un ply. I valori letti restano sulla risorsa
(`data.file_hints`), a dire da dove viene la scelta. Nessuna componente diventa
`control`: un'app non ha punti di controllo.

## NEL GRAFO

* la risorsa del modello (`resource_type` `3d_model`, `dtc_kind` `mesh`), coi
  byte nello store del nodo — la stessa forma di quella che scrive
  `build_photogrammetry_delta`, così la sezione «Modelli 3D», il visore e il
  ritiro la leggono senza un caso a parte;
* la sua collocazione (`has_registration_transform`) con le quattro origini e
  i sensori, senza CRS: in scala non vuol dire georiferito;
* la cattura: un'acquisizione `laserscanner` (crmdig:D12, `bucket_acquisition`
  di s3Dgraphy) che ha prodotto il modello (`dtc_had_output`), con l'app che
  l'ha esportata e le US in `data.subjects`, come la serie;
* le US: `has_linked_resource` US → modello, come il server per la
  ricostruzione;
* l'atto: il D7 `import_scan` di chi l'ha portata.

Importare due volte lo stesso file è lo stesso atto: gli id vengono dal digest.
"""

from __future__ import annotations

import json
import re
import struct
import zipfile
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from .contract import GraphDelta, Slot, ToolDescriptor, ToolResult, stable_id

#: i tre formati, per estensione e per firma
MEDIA_TYPES = {"glb": "model/gltf-binary", "usdz": "model/vnd.usdz+zip",
               "ply": "application/ply"}
#: che cosa è la cattura sull'asse `acquisition` dei `dtc_kinds`
SCAN_KIND = "laserscanner"
SCAN_TECHNIQUE = "lidar"
#: le origini di partenza: scala e verticale misurate, nord e posizione no
LEVELLING_SENSOR = "imu_gravity"
DEFAULT_ORIGINS = {"scale": "prior", "levelling": "prior",
                   "orientation": "arbitrary", "position": "arbitrary"}
DEFAULT_SENSORS = {"scale": "lidar", "levelling": LEVELLING_SENSOR}


def _hex(ref: str) -> str:
    ref = str(ref or "").strip().lower()
    return ref.split(":", 1)[1] if ":" in ref else ref


def kind_of(raw: bytes, filename: str = "", media_type: str = "") -> str:
    """`glb`, `usdz`, `ply` o "" — dalla firma dei byte, non dal nome."""
    head = bytes(raw[:8])
    if head[:4] == b"glTF":
        return "glb"
    if head[:4] in (b"ply\n", b"ply\r"):
        return "ply"
    if head[:4] == b"PK\x03\x04":
        # un usdz è uno zip: si accetta se il nome o il tipo lo dicono
        said = f"{filename} {media_type}".lower()
        return "usdz" if "usdz" in said else ""
    return ""


# ── i dati migliori nel file ────────────────────────────────────────────────

_HEADING = ("trueheading", "heading", "compassheading", "north", "yaw_north")
_LAT = ("latitude", "lat")
_LON = ("longitude", "lon", "lng")
_ALT = ("altitude", "alt", "elevation")


def _number(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def _flatten(obj: Any, out: Dict[str, Any], depth: int = 0) -> None:
    """Le chiavi di `extras` (anche annidate: `geolocation: {latitude…}`),
    in minuscolo, la prima che si incontra vince."""
    if depth > 3 or not isinstance(obj, dict):
        return
    for k, v in obj.items():
        if isinstance(v, dict):
            _flatten(v, out, depth + 1)
        else:
            out.setdefault(str(k).lower(), v)


def _hints(found: Dict[str, Any]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for name, keys in (("heading", _HEADING), ("latitude", _LAT),
                       ("longitude", _LON), ("altitude", _ALT)):
        for k in keys:
            v = _number(found.get(k))
            if v is not None:
                out[name] = v
                break
    if "heading" in out and not 0 <= out["heading"] <= 360:
        out.pop("heading")
    if not (-90 <= out.get("latitude", 0) <= 90 and -180 <= out.get("longitude", 0) <= 180):
        out.pop("latitude", None)
        out.pop("longitude", None)
    return out


def read_glb(raw: bytes) -> Tuple[str, Dict[str, float]]:
    """`(app, hints)` dal capitolo JSON di un glb."""
    try:
        n, kind = struct.unpack("<I4s", raw[12:20])
        doc = json.loads(raw[20:20 + n].decode("utf-8").rstrip(" \x00"))
    except Exception:                              # noqa: BLE001 — un glb storto
        return "", {}
    if kind != b"JSON" or not isinstance(doc, dict):
        return "", {}
    asset = doc.get("asset") if isinstance(doc.get("asset"), dict) else {}
    found: Dict[str, Any] = {}
    _flatten(asset.get("extras"), found)
    _flatten(doc.get("extras"), found)
    for group in ("scenes", "nodes"):
        for item in (doc.get(group) or [])[:4]:
            if isinstance(item, dict):
                _flatten(item.get("extras"), found)
    return str(asset.get("generator") or "").strip(), _hints(found)


_PLY_APP = re.compile(r"^comment\s+(?:created|generated|exported)\s+(?:by|with)\s+(.+)$", re.I)
_PLY_KV = re.compile(r"^(?:comment|obj_info)\s+([A-Za-z_]+)\s*[:=]?\s*(-?\d+(?:[.,]\d+)?)\s*$", re.I)


def read_ply(raw: bytes) -> Tuple[str, Dict[str, float]]:
    """`(app, hints)` dai commenti dell'intestazione di un ply."""
    head = bytes(raw[:8192]).split(b"end_header", 1)[0].decode("latin-1")
    app, found = "", {}
    for line in head.splitlines():
        line = line.strip()
        m = _PLY_APP.match(line)
        if m and not app:
            app = m.group(1).strip()
            continue
        m = _PLY_KV.match(line)
        if m:
            found.setdefault(m.group(1).lower(), m.group(2))
    return app, _hints(found)


def read_usdz(raw: bytes) -> Tuple[str, Dict[str, float]]:
    """Un usdz è uno zip: si controlla che lo sia. L'app non si legge (il
    livello è binario, `usdc`)."""
    try:
        with zipfile.ZipFile(BytesIO(raw)) as z:
            z.namelist()
    except Exception:                              # noqa: BLE001
        return "", {}
    return "", {}


def placement_from(hints: Dict[str, float]) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Le origini e i sensori: quelle di partenza, migliorate da ciò che il
    file dice."""
    origins = dict(DEFAULT_ORIGINS)
    sensors = dict(DEFAULT_SENSORS)
    if "heading" in hints:
        origins["orientation"], sensors["orientation"] = "prior", "compass"
    if "latitude" in hints and "longitude" in hints:
        origins["position"], sensors["position"] = "prior", "gnss"
    return origins, sensors


# ── lo strumento ────────────────────────────────────────────────────────────

def make_import_scan(graph_writer, asset_store) -> ToolDescriptor:
    """`import_scan`: il file nello store, il modello e la sua collocazione
    nella stanza in una sola delta."""
    from .tools import _now, _process_node

    def handler(slots: Dict[str, Any], author: Optional[str]) -> ToolResult:
        from s3dgraphy import api

        from .serie import SUBJECTS_KEY, _subjects

        raw = slots.get("scan")
        filename = str(slots.get("filename") or "").strip() or "scansione"
        if not isinstance(raw, (bytes, bytearray)) or not raw:
            return ToolResult(ok=False, message="Non ho ricevuto nessun file.",
                              data={"reason": "no-file"})
        raw = bytes(raw)
        kind = kind_of(raw, filename, str(slots.get("media_type") or ""))
        if not kind:
            return ToolResult(
                ok=False,
                message=(f"«{filename}» non è una scansione che so leggere: "
                         f"porta un glb, un usdz o un ply esportato dall'app."),
                data={"reason": "not-a-scan", "filename": filename})
        said_units = slots.get("subjects") or []
        subjects: List[str] = []
        names: List[str] = []
        if said_units:
            subjects, names, why = _subjects(graph_writer, said_units)
            if why:
                return ToolResult(ok=False,
                                  message=f"«{names[0]}» non è un'unità di questa stanza.",
                                  data={"reason": why, "subject": names[0]})
        app, hints = {"glb": read_glb, "ply": read_ply, "usdz": read_usdz}[kind](raw)
        origins, sensors = placement_from(hints)
        media_type = MEDIA_TYPES[kind]
        stored = asset_store.put(raw, media_type)
        ref = stored["ref"]
        hexd = _hex(ref)
        at = _now()
        stem = filename.rsplit(".", 1)[0] if "." in filename else filename
        label = str(slots.get("name") or "").strip() or stem
        model_id = f"scan.{hexd[:12]}"
        model = {
            "id": model_id, "node_type": "resource", "name": label,
            "description": f"scansione LiDAR · {filename}",
            "data": {"url": stored.get("url") or ref, "checksum": ref,
                     "residency": "reference", "media_type": media_type,
                     "resource_type": "3d_model", "dtc_kind": "mesh",
                     "filename": filename,
                     "created_by": author, "created_at": at}}
        if hints:
            model["data"]["file_hints"] = hints
        transform = api.registration_transform(
            f"registration.scan.{hexd[:12]}", name="Registration (LiDAR scan)",
            scale_origin=origins["scale"], levelling_origin=origins["levelling"],
            orientation_origin=origins["orientation"],
            position_origin=origins["position"], sensors=sensors)
        placed = transform.to_dict()
        placed["node_type"] = placed.pop("type")
        placed["description"] = ("in scala dal LiDAR, verticale dalla gravità; "
                                 "nord e posizione quelli del telefono"
                                 if origins["orientation"] == "arbitrary"
                                 else "in scala dal LiDAR, verticale dalla gravità")
        placed["data"] = {**placed.get("data", {}), "created_by": author, "created_at": at}
        edges: List[Dict[str, Any]] = [{
            "id": f"{model_id}__has_registration_transform__{placed['id']}",
            "source": model_id, "target": placed["id"],
            "edge_type": "has_registration_transform"}]
        # LA CATTURA, come la fa s3Dgraphy (`bucket_acquisition`)
        acq_id = stable_id("acquisition", f"scan:{hexd}")
        graph, _ = api.load_emjson({
            "header": {"format": "em.json", "version": "1.0"},
            "graph": {"graph_id": "stratifield-scratch", "nodes": [dict(model)], "edges": []}})
        out = api.bucket_acquisition(
            graph, [model_id], acquisition_id=acq_id,
            name=f"Scansione LiDAR · {', '.join(names) or label}",
            dtc_kind=SCAN_KIND,
            metadata={"technique": SCAN_TECHNIQUE, SUBJECTS_KEY: subjects,
                      "app": app, "format": kind, "source": "stratigraph-chatbot",
                      "lang": "it", "created_by": author},
            author=author, at=at)
        if not out.get("acquisition_id"):
            return ToolResult(ok=False, message="; ".join(out.get("warnings") or
                                                          ["acquisizione non creata"]),
                              data={"reason": "acquisition"})
        doc = api.graph_to_emjson(graph)
        section = doc.get("graph") or next(iter((doc.get("graphs") or {}).values()), {})
        acquisition = next(n for n in section.get("nodes") or [] if n.get("id") == acq_id)
        edges += [{"id": f"{acq_id}__dtc_had_output__{model_id}", "source": acq_id,
                   "target": model_id, "edge_type": "dtc_had_output"}]
        for uid in subjects:
            edges.append({"id": f"{uid}__has_linked_resource__{model_id}",
                          "source": uid, "target": model_id,
                          "edge_type": "has_linked_resource"})
        process = _process_node(
            "import_scan", author, f"scan:{hexd}",
            f"scansione LiDAR «{label}» ({kind}{', ' + app if app else ''})"
            + (f" per {', '.join(names)}" if names else ""))
        delta = GraphDelta(nodes=[model, placed, acquisition], edges=edges,
                           process=process, author=author)
        graph_writer.apply(delta)
        misurate = [c for c, o in origins.items() if o == "prior"]
        return ToolResult(
            ok=True,
            message=("Scansione nella stanza: in scala"
                     + (", con il nord" if "orientation" in misurate else "")
                     + (" e la posizione del GNSS" if "position" in misurate else "")
                     + (", da collocare in EMStudio." if len(misurate) < 4 else ".")),
            delta=delta,
            data={"model_id": model_id, "sha256": ref, "format": kind, "app": app,
                  "origins": origins, "sensors": sensors, "hints": hints,
                  "acquisition_id": acq_id, "subjects": subjects})

    return ToolDescriptor(
        name="import_scan", intents=[],
        input_schema=[Slot("scan", "bytes", True, "il file della scansione"),
                      Slot("filename", "string", False, "il nome del file"),
                      Slot("media_type", "string", False, "il tipo MIME"),
                      Slot("subjects", "object", False, "le US della scansione"),
                      Slot("name", "string", False, "il nome del modello")],
        description="Una scansione LiDAR (glb, usdz, ply) diventa un modello della "
                    "stanza: in scala e in bolla (prior), nord e posizione "
                    "arbitrari salvo dati migliori nel file.",
        service="s3dgraphy", handler=handler)
