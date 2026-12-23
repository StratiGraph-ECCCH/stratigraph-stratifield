"""LE MINIATURE DELLE FOTO GIÀ CONSEGNATE (MICRO i residui della prova in
Chrome, 23 dic 2026, punto 2).

La prova in Chrome del 23 dicembre: la galleria della stanza disegnava una
casella grigia «JPG» per ogni foto già consegnata. L'app non chiedeva mai i
byte al nodo; l'anteprima esisteva solo finché il file era sul dispositivo. È
anche il motivo per cui l'iPhone mostrava «image.jpg» senza immagine.

## CHE COSA SI DÀ

Una **miniatura**, non l'originale: il lato lungo a `SIZE` pixel, JPEG, con
l'orientamento dell'EXIF applicato e senza i metadati (la posizione GPS di uno
scatto non viaggia in una miniatura). Si fa una volta per digest e lato, e si
tiene in una cache in memoria con un tetto in byte (`CACHE_BYTES`): i byte
sono indirizzati per contenuto, quindi una miniatura non invecchia mai.

## A CHI

La rotta è firmata (`/v1`, `AuthDependency`) e risponde **solo per un digest
che la stanza di chi chiede nomina** in un nodo vivo (una risorsa, un
documento con quell'url o checksum: `foto.references`). La stanza la legge lo
scrivano di quella persona, con la sua firma: chi non è membro riceve il
rifiuto della stanza, e chi è membro non ottiene i byte di un'altra stanza
indovinandone il digest. La lettura della stanza si tiene per pochi secondi
(`SEEN_FOR`) per persona e stanza, così una galleria di venti foto non chiede
venti volte il documento.
"""

from __future__ import annotations

import io
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Dict, Optional, Set, Tuple

#: Il lato lungo della miniatura, in pixel: la cella del telefono è 104 px e la
#: griglia della scrivania 160; 320 regge uno schermo a densità 2.
SIZE = 320
#: Il lato più grande che si accetta di chiedere.
MAX_SIZE = 640
#: Quanti byte di miniature si tengono in memoria.
CACHE_BYTES = 32 * 1024 * 1024
#: Per quanti secondi vale una lettura di che cosa la stanza nomina.
SEEN_FOR = 15.0
#: Il browser la tiene un giorno: è privata (di chi l'ha chiesta) e immutabile
#: (il digest è il contenuto).
CACHE_CONTROL = "private, max-age=86400, immutable"


def hex_of(ref: str) -> str:
    """Il solo hex di un digest (`sha256:<hex>` o `<hex>`), o '' se non lo è."""
    ref = str(ref or "").strip().lower()
    hexd = ref.split(":", 1)[1] if ref.startswith("sha256:") else ref
    return hexd if len(hexd) == 64 and all(c in "0123456789abcdef" for c in hexd) else ""


def make_thumbnail(raw: bytes, size: int = SIZE) -> Optional[bytes]:
    """La miniatura JPEG di un'immagine, o None se non è un'immagine che si
    sa leggere (HEIC senza decoder, un file rotto)."""
    try:
        from PIL import Image, ImageOps
    except ImportError:                    # pragma: no cover — è una dipendenza
        return None
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((size, size))
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=78, optimize=True)
            return out.getvalue()
    except Exception:                      # noqa: BLE001 — non è un'immagine
        return None


class Thumbnails:
    """Le miniature fatte, per (digest, lato), con un tetto in byte."""

    def __init__(self, limit: int = CACHE_BYTES) -> None:
        self.limit = limit
        self._items: "OrderedDict[Tuple[str, int], bytes]" = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, hexd: str, size: int,
            read: Callable[[str], Optional[bytes]]) -> Optional[bytes]:
        key = (hexd, size)
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
        raw = read(f"sha256:{hexd}")
        if raw is None:
            return None
        thumb = make_thumbnail(raw, size)
        if thumb is None:
            return None
        with self._lock:
            if key not in self._items:
                self._items[key] = thumb
                self._bytes += len(thumb)
                while self._bytes > self.limit and len(self._items) > 1:
                    _, old = self._items.popitem(last=False)
                    self._bytes -= len(old)
        return thumb


def named_in(section: Dict[str, Any]) -> Set[str]:
    """Gli hex dei digest che i nodi vivi della sezione nominano (`url`,
    `checksum`): le foto e i documenti che chi vede la stanza vede."""
    from .foto import _gone

    out: Set[str] = set()
    for node in section.get("nodes") or []:
        if _gone(node):
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        for key in ("url", "checksum"):
            hexd = hex_of(str(data.get(key) or ""))
            if hexd:
                out.add(hexd)
    return out


class Seen:
    """Che cosa la stanza di una persona nomina, letto da poco."""

    def __init__(self, ttl: float = SEEN_FOR) -> None:
        self.ttl = ttl
        self._items: Dict[Tuple[Any, ...], Tuple[float, Set[str]]] = {}
        self._lock = threading.Lock()

    def names(self, key: Tuple[Any, ...], hexd: str,
              read: Callable[[], Dict[str, Any]]) -> bool:
        """Se la stanza nomina `hexd`. Rilegge se la lettura è vecchia, o se
        non lo nomina (una foto appena consegnata non deve aspettare)."""
        now = time.monotonic()
        with self._lock:
            hit = self._items.get(key)
        if hit and now - hit[0] < self.ttl and hexd in hit[1]:
            return True
        names = named_in(read())
        with self._lock:
            self._items[key] = (now, names)
            if len(self._items) > 256:
                for old in sorted(self._items, key=lambda k: self._items[k][0])[:128]:
                    self._items.pop(old, None)
        return hexd in names

    def forget(self) -> None:
        with self._lock:
            self._items.clear()


THUMBNAILS = Thumbnails()
SEEN = Seen()
