"""Il timbro sul campo: nasce accanto ai byte, si lega dopo di loro.

════════════════════════════════════════════════════════════════════════════════
## PERCHÉ

Una foto depositata dalla porta `…/objects` del nodo può portarsi dietro il suo
timbro DTC; una foto scattata sullo scavo, fino a oggi, no. È la stessa foto, e
la differenza la faceva la strada che prendeva per entrare. Sul campo il timbro
serve di più, non di meno: è lì che nascono gli originali, ed è lì che chi c'era
è l'unico a sapere com'è nata quell'immagine.

## CHI FA CHE COSA

**Il timbro non lo scrive questo file.** Lo emette `s3dgraphy.stamp.emit_stamp`,
pura: un grafo e un riferimento in ingresso, un dizionario in uscita. Una
seconda copia della regola divergerebbe dalla prima al primo campo nuovo, e il
30 novembre ne abbiamo rimpatriate tre. Qui si fa solo il lavoro del campo:
costruire il grafo **che il telefono ha senza rete**, chiedere il timbro, e
tenerlo nella dispensa accanto ai byte.

**Il grafo dell'emissione** è quello locale (il container del nodo) più la
delta appena scritta. Niente stanza: il timbro nasce nel gesto, e nel gesto non
si aspetta la rete — un timbro emesso al rientro sarebbe un verbale scritto da
chi non c'era. Il grafo locale e non la sola delta, perché una licenza
DICHIARATA nel grafo deve poter comparire; e il timbro non ne inventa una
quando nessuno l'ha detta, perché la regola sta in `emit_stamp`
(`declared.license` e mai `license_effective`) e qui non si aggiunge niente.

Il grafo di emissione non ha un `graph_id` suo: è una sezione di lavoro, e
darle un nome farebbe dire al timbro `registry.graph_id: <qualcosa>` che
nessuno ha mai chiamato così. La stanza, se c'è, va in `registry.room`, che è
un fatto del posto da cui il timbro esce.

## DOVE STA LA LEGATURA, E PERCHÉ NON DENTRO `Spool.deliver`

La dispensa conosce lo store, non il server. Chi conosce il server, la stanza e
il token della persona è lo scrivano (`RoomWriter`), uno per (persona, server,
stanza) e solo verso server che il nodo ha nominato (`EM_ROOM_SERVERS`,
`app/scrivani.py`). Quindi la legatura è un **compagno** della dispensa che lo
scrivano chiama subito dopo `spool.deliver()` (`RoomWriter._cross_the_larder`):
con il suo indirizzo, la sua stanza, il suo token. La regola su dove va il
token non si allarga di un millimetro: un timbro va solo allo scrivano della
stessa persona, stesso server, stessa stanza in cui è nato.

E non è una seconda `Bridge`, di proposito. La fila del ponte e della dispensa
si ferma al primo che non passa, perché lì l'ordine è tutto. I timbri non hanno
ordine fra loro: un `409` su una foto non deve tenere fermi i timbri delle
altre, e un timbro che non si lega non deve fermare niente — **né i byte né le
parole**. Per questo la legatura non entra in `len(spool)`, che è il cancello
«prima i byte, poi le parole».

## SUL DISCO

    <dispensa>/stamps/<hex>.stamp.json   il timbro, pulito (`clean_stamp`)
    <dispensa>/stamps/<hex>.where.json   dove va legato, e com'è andata

Il nome è l'impronta dei byte, come nella dispensa: niente identificatori da
tenere allineati. Il token **non** è sul disco — non lo è mai stato
(`RoomWriter._token`, «in memory only») — e non serve che ci sia: la voce porta
la persona, il server e la stanza, e il token lo mette lo scrivano di quella
persona nel momento in cui lega.

## GLI ESITI

    200 bound:true    legato. Le due righe si tolgono (o restano, se la
                      dispensa tiene le copie locali).
    200 bound:false   era già legato, questo stesso timbro. Uguale.
    404               i byte non sono ancora sul nodo: si riprova al giro dopo.
    409               qualcun altro ha legato un timbro DIVERSO. Non si ritenta
                      e non si sovrascrive: si dice, e il timbro resta qui
                      perché una persona lo guardi.
    403               chi ha scattato non è editor in quella stanza: si dice, e
                      si smette per quella stanza in questo giro.
    400 / 422         il nodo dice che il timbro è storto: ritentare non lo
                      raddrizza. Resta qui, con la frase.
    rete, 5xx, 401    resta in attesa, si riprova al giro dopo.
"""

from __future__ import annotations

import json
import logging
import pathlib
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

log = logging.getLogger("stratigraph.timbro")

#: gli stati di una voce. `waiting` è il solo che si ritenta.
WAITING = "waiting"
BOUND = "bound"
CONFLICT = "conflict"        # 409: un altro timbro è già legato a quei byte
REFUSED = "refused"          # 400/422: il nodo dice che il timbro è storto

#: Lo stato `refused` per un 403 NON esiste, di proposito: un ruolo si può
#: ridare, e un timbro scartato per sempre perché ieri la persona era viewer
#: sarebbe un timbro perso per una cosa che non dipendeva da lui.


class NotInTheGraph(LookupError):
    """Si sta timbrando qualcosa che il grafo non conosce ancora."""


# ── l'emissione ──────────────────────────────────────────────────────────────

def _offline_section(graph_writer: Any) -> Dict[str, Any]:
    """La sezione che questo nodo ha **senza rete**.

    Uno scrivano di stanza la tiene nel suo `fallback` (il container locale);
    uno scrivano locale È il container. Mai `RoomWriter.section()`, che chiede
    alla stanza: nel gesto non si aspetta la rete.
    """
    local = getattr(graph_writer, "fallback", None)
    if local is None and getattr(graph_writer, "base_url", None) is None:
        local = graph_writer
    if local is None:
        return {}
    try:
        return local.section() or {}
    except Exception as exc:          # noqa: BLE001 — si timbra con la delta
        log.info("timbro: il container locale non si legge (%s): uso la delta", exc)
        return {}


def emit_for(section: Dict[str, Any], nodes: Iterable[Dict[str, Any]],
             edges: Iterable[Dict[str, Any]], resource_id: str, *,
             room: Optional[str] = None) -> Dict[str, Any]:
    """Il timbro di `resource_id`, emesso da s3Dgraphy sul grafo di qui.

    `section` è lo stato locale, `nodes`/`edges` quello che si è appena scritto
    (che in una stanza raggiunta non è passato dal container locale). Torna il
    timbro **pulito** (`clean_stamp`) e validato: è quello che esce.

    Alza `NotInTheGraph` se la risorsa non c'è: un timbro vuoto sarebbe un
    verbale di un passo che non esiste.
    """
    from s3dgraphy import api
    from s3dgraphy.crdt import live_edges, live_nodes
    from s3dgraphy.stamp import (NotAnArtifact, clean_stamp, emit_stamp,
                                 validate_stamp)

    by_id: Dict[str, Dict[str, Any]] = {}
    for node in list(live_nodes(section or {})) + list(nodes):
        if node.get("id"):
            by_id[str(node["id"])] = node
    all_edges: Dict[Any, Dict[str, Any]] = {}
    for edge in list(live_edges(section or {})) + list(edges):
        key = edge.get("id") or (edge.get("source"), edge.get("edge_type"),
                                 edge.get("target"))
        all_edges[key] = edge
    # `graph_id` lo pretende l'importatore; lo si toglie subito dopo, perché
    # questa è una sezione di lavoro e non un grafo con un nome (vedi sopra).
    graph, _warnings = api.load_emjson({
        "header": {"format": "em.json", "version": "1.0"},
        "graph": {"graph_id": "stratifield-scratch",
                  "nodes": list(by_id.values()),
                  "edges": list(all_edges.values())}})
    graph.graph_id = None
    if hasattr(graph, "name"):
        graph.name = None
    try:
        stamp = emit_stamp(graph, resource_id, room=room)
    except NotAnArtifact as exc:
        raise NotInTheGraph(
            f"non timbro «{resource_id}»: nel grafo di questo nodo non c'è una "
            f"risorsa viva con questo nome, e un timbro di una cosa che non "
            f"esiste sarebbe una dichiarazione falsa") from exc
    stamp = clean_stamp(stamp)
    validate_stamp(stamp)
    return stamp


def stamp_resource(asset_store: Any, graph_writer: Any,
                   nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                   resource_id: str) -> Optional[Dict[str, Any]]:
    """Il gesto intero: emetti, e tieni nella dispensa. Nessuna rete.

    Torna lo stato della voce (`Timbri.keep`) o `None` se questo nodo non ha
    una dispensa — un nodo di scrivania con lo store sotto il tavolo, dove la
    foto è già salita e il timbro si deposita dalla porta del nodo.
    """
    shelf = getattr(asset_store, "timbri", None)
    if shelf is None:
        return None
    room = getattr(graph_writer, "room_id", None)
    stamp = emit_for(_offline_section(graph_writer), nodes, edges, resource_id,
                     room=room)
    return shelf.keep(stamp,
                      room=room,
                      server=getattr(graph_writer, "base_url", None),
                      who=getattr(graph_writer, "who", None))


# ── la mensola ──────────────────────────────────────────────────────────────

def _hex(ref: str) -> str:
    ref = str(ref or "").strip().lower()
    return ref.split(":", 1)[1] if ":" in ref else ref


class Timbri:
    """I timbri nella dispensa, e la loro legatura al nodo."""

    def __init__(self, root: pathlib.Path, *, keep_local: bool = False) -> None:
        self.dir = pathlib.Path(root) / "stamps"
        self.keep_local = keep_local
        #: perché l'ultima legatura non è andata, per `describe` e per chi chiede
        self.last_refusal: Optional[str] = None

    # ── file ────────────────────────────────────────────────────────────────

    def _stamp_path(self, ref: str) -> pathlib.Path:
        from s3dgraphy.stamp import stamp_filename
        return self.dir / stamp_filename({}, asset=_hex(ref))

    def _where_path(self, ref: str) -> pathlib.Path:
        return self.dir / f"{_hex(ref)}.where.json"

    @staticmethod
    def _write(path: pathlib.Path, value: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1,
                                  sort_keys=True), encoding="utf-8")
        tmp.replace(path)

    def stamp(self, ref: str) -> Optional[Dict[str, Any]]:
        try:
            return json.loads(self._stamp_path(ref).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def where(self, ref: str) -> Optional[Dict[str, Any]]:
        try:
            return json.loads(self._where_path(ref).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def entries(self) -> List[Dict[str, Any]]:
        if not self.dir.is_dir():
            return []
        out = []
        for path in sorted(self.dir.glob("*.where.json")):
            try:
                out.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return out

    def __len__(self) -> int:
        """Quanti timbri aspettano ancora di essere legati."""
        return sum(1 for e in self.entries() if e.get("state") == WAITING)

    def describe(self) -> Dict[str, Any]:
        stati: Dict[str, int] = {}
        for entry in self.entries():
            stati[entry.get("state") or "?"] = stati.get(entry.get("state") or "?", 0) + 1
        return {"waiting": stati.get(WAITING, 0),
                "conflict": stati.get(CONFLICT, 0),
                "refused": stati.get(REFUSED, 0),
                "kept_bound": stati.get(BOUND, 0),
                "why": self.last_refusal}

    # ── tenere ──────────────────────────────────────────────────────────────

    def keep(self, stamp: Dict[str, Any], *, room: Optional[str],
             server: Optional[str], who: Optional[str]) -> Dict[str, Any]:
        """Il timbro accanto ai byte, e dove dovrà essere legato.

        **Il primo resta.** Gli stessi byte timbrati due volte (la stessa foto
        allegata a due unità) danno due timbri diversi per un oggetto solo, e il
        nodo ne legherà uno: è il primo, come sul nodo. Il secondo non lo
        sostituisce in silenzio — lo dice il log, e la voce lo racconta.
        """
        ref = str((stamp.get("self") or {}).get("digest") or "")
        if not ref:
            raise ValueError("un timbro senza `self.digest` non si lega a niente")
        old = self.stamp(ref)
        if old is not None and old != stamp:
            log.warning("timbro: %s ne ha già uno nella dispensa, tengo il primo",
                        ref)
            entry = self.where(ref) or {}
            entry.setdefault("others", []).append(
                (stamp.get("self") or {}).get("resource_id"))
            self._write(self._where_path(ref), entry)
            return entry
        self._write(self._stamp_path(ref), stamp)
        entry = self.where(ref)
        if entry is None:
            entry = {"ref": ref,
                     "resource_id": (stamp.get("self") or {}).get("resource_id"),
                     "room": room or None,
                     "server": (server or "").rstrip("/") or None,
                     "who": who or "",
                     # SENZA STANZA non c'è un nodo a cui legarlo: resta qui
                     # come timbro e basta, ed è vero — nessuno l'ha mandato.
                     "state": WAITING if room and server else "local",
                     "tries": 0, "said": None}
            self._write(self._where_path(ref), entry)
        return entry

    # ── legare ──────────────────────────────────────────────────────────────

    def bind(self, *, server: str, room: str, who: Optional[str],
             post: Callable[[str, Dict[str, Any]], Tuple[int, Dict[str, Any]]],
             not_yet: Iterable[str] = ()) -> Dict[str, Any]:
        """Lega i timbri di QUESTA persona per QUESTA stanza su QUESTO server.

        `post(ref, stamp)` → `(status, corpo)`; status 0 è «la rete non c'è».
        `not_yet` sono i riferimenti i cui byte sono ancora nella dispensa: per
        quelli non si chiede niente, perché il nodo risponderebbe 404 e la
        risposta la sappiamo già.
        """
        server = (server or "").rstrip("/")
        aspettano = set(not_yet)
        esito = {"bound": 0, "already": 0, "later": 0, "conflict": 0,
                 "refused": 0, "stopped": None}
        for entry in self.entries():
            if entry.get("state") != WAITING:
                continue
            if (entry.get("server"), entry.get("room"), entry.get("who") or "") != \
                    (server, room, who or ""):
                continue
            ref = str(entry.get("ref") or "")
            if ref in aspettano:
                esito["later"] += 1
                continue
            stamp = self.stamp(ref)
            if stamp is None:
                entry["state"] = REFUSED
                entry["said"] = "il file del timbro non c'è più nella dispensa"
                self._write(self._where_path(ref), entry)
                esito["refused"] += 1
                continue
            entry["tries"] = int(entry.get("tries") or 0) + 1
            status, corpo = post(ref, stamp)
            detail = str(corpo.get("detail") or "") if isinstance(corpo, dict) else ""
            if status == 200:
                esito["bound" if corpo.get("bound") else "already"] += 1
                self._done(ref, entry)
                continue
            if status == 404:
                entry["said"] = detail or "i byte non sono ancora sul nodo"
                self._write(self._where_path(ref), entry)
                esito["later"] += 1
                continue
            if status == 409:
                entry["state"] = CONFLICT
                entry["said"] = detail or "un altro timbro è già legato a questi byte"
                self._write(self._where_path(ref), entry)
                self.last_refusal = (f"{ref}: un timbro diverso è già legato nel "
                                     f"nodo — questo resta nella dispensa")
                log.warning("timbro: %s", self.last_refusal)
                esito["conflict"] += 1
                continue
            if status == 403:
                entry["said"] = detail or "non sei editor in questa stanza"
                self._write(self._where_path(ref), entry)
                self.last_refusal = (f"la stanza {room} non lascia legare timbri "
                                     f"a chi ha scattato: {entry['said']}")
                log.warning("timbro: %s", self.last_refusal)
                esito["stopped"] = self.last_refusal
                break
            if status in (400, 422):
                entry["state"] = REFUSED
                entry["said"] = detail or f"il nodo ha rifiutato il timbro ({status})"
                self._write(self._where_path(ref), entry)
                self.last_refusal = f"{ref}: {entry['said']}"
                esito["refused"] += 1
                continue
            # rete, 401, 5xx: niente di detto sul timbro, si riprova dopo
            entry["said"] = detail or ("la stanza non risponde" if not status
                                       else f"risposta {status}")
            self._write(self._where_path(ref), entry)
            esito["stopped"] = self.last_refusal = entry["said"]
            break
        return esito

    def _done(self, ref: str, entry: Dict[str, Any]) -> None:
        if self.keep_local:
            entry["state"] = BOUND
            entry["said"] = None
            self._write(self._where_path(ref), entry)
            return
        for path in (self._where_path(ref), self._stamp_path(ref)):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def post_stamp(base_url: str, room: str, token: str, *, timeout: float = 10.0
               ) -> Callable[[str, Dict[str, Any]], Tuple[int, Dict[str, Any]]]:
    """La porta del nodo, `POST /v1/rooms/{room}/objects/{ref}/stamp`.

    Lo status si tiene: `RoomWriter._post` lo butta (un `HTTPError` è un
    `URLError`), e qui lo status È la risposta — 404 e 409 vogliono due cose
    opposte.
    """
    base = base_url.rstrip("/")

    def post(ref: str, stamp: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        url = (f"{base}/v1/rooms/{urllib.parse.quote(room, safe='')}"
               f"/objects/{_hex(ref)}/stamp")
        request = urllib.request.Request(
            url, method="POST", data=json.dumps(stamp).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                raw = answer.read()
                return answer.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as refusal:
            raw = refusal.read()
            try:
                corpo = json.loads(raw) if raw else {}
            except ValueError:
                corpo = {"detail": raw.decode("utf-8", "replace")[:300]}
            return refusal.code, corpo if isinstance(corpo, dict) else {}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return 0, {"detail": f"{type(exc).__name__}: {exc}"}

    return post
