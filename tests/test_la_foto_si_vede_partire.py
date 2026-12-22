"""La foto scattata nella stanza si vede, parte, e dice come è andata
(MICRO l'iPhone sul banco, 22 dic 2026).

Sul banco Mac↔Pi, dentro la stanza, «Aggiungi foto» lasciava scattare e poi la
foto non compariva da nessuna parte, e nel registro non c'era nessun
`POST /v1/photo`. Dove il percorso si interrompeva, misurato sul sorgente:

1. **lo scatto ridisegnava una striscia sola** — quella sotto la dettatura
   (`#photos`), nascosta quando si è nella sezione Foto della stanza. La foto
   c'era (IndexedDB) e nessuno la mostrava, quindi nessuno la collegava, e una
   foto senza unità non parte (regola del 30 settembre);
2. **la consegna poteva restare appesa**: `base64` usava un `FileReader` senza
   `onerror`, e una lettura che non torna (un `File` che Safari tiene in
   IndexedDB e dopo una ricarica non sa più leggere) lasciava la promessa
   sospesa, senza richiesta e senza parola;
3. **un esito no del nodo non si vedeva**: la fila si fermava in silenzio.

Adesso ogni cambiamento lo sente ogni striscia (`onChange`), i byte si tengono
come `ArrayBuffer`, il base64 o torna o alza, e ogni foto porta l'esito del suo
ultimo invio — in invio, arrivata, non tenuta (con la frase del nodo), non
arrivata — che la striscia mostra.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import sorgenti                                        # noqa: E402

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"
needs_node = pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")

#: un IndexedDB finto, quanto basta a `tx` (vedi test_scartare_una_foto.py)
IDB = """
const dati = new Map();
const richiesta = (valore) => ({ result: valore });
const store = {
  getAll: () => richiesta([...dati.values()]),
  get: (id) => richiesta(dati.get(id)),
  put: (v) => { dati.set(v.id, v); return richiesta(undefined); },
  delete: (id) => { dati.delete(id); return richiesta(undefined); },
};
const db = {
  objectStoreNames: { contains: () => true },
  createObjectStore: () => store,
  transaction: () => {
    const t = { objectStore: () => store, oncomplete: null, onerror: null, error: null };
    setTimeout(() => t.oncomplete && t.oncomplete(), 0);
    return t;
  },
};
globalThis.indexedDB = { open: () => {
  const req = { result: db, onsuccess: null, onerror: null, onupgradeneeded: null, error: null };
  setTimeout(() => req.onsuccess && req.onsuccess(), 0);
  return req;
} };
const t = (k, v) => v ? `${k} ${JSON.stringify(v)}` : k;
const m = await import("./web/photos.js");
"""


@needs_node
def test_LO_SCATTO_LO_SENTONO_TUTTE_LE_STRISCE_e_i_byte_si_tengono():
    detto = sorgenti.esegui(IDB + """
let sentito = 0;
m.onChange(() => { sentito += 1; });
const foto = new File([new Uint8Array([255, 216, 1, 2, 3])], "image.jpg", { type: "image/jpeg" });
const voce = await m.keep(foto);
console.log(JSON.stringify({ sentito, bytes: voce.bytes instanceof ArrayBuffer,
                             blob: voce.blob === undefined, b64: await m.base64(voce),
                             stato: voce.state }));
""")
    assert detto["sentito"] == 1, "lo scatto non l'ha sentito nessuno"
    assert detto["bytes"] and detto["blob"]
    assert detto["b64"] == "/9gBAgM="
    assert detto["stato"] == "attesa"


@needs_node
def test_LA_CONSEGNA_DICE_COME_E_ANDATA():
    """Tre foto, tre esiti: il nodo non risponde, il nodo dice no, il nodo la
    prende. E l'id dell'unità scelta dall'elenco viaggia col numero."""
    detto = sorgenti.esegui(IDB + """
const f = () => new File([new Uint8Array([1, 2])], "image.jpg", { type: "image/jpeg" });
const corpi = [];
const esiti = [];
const seam = { t, post: async (path, corpo) => {
  corpi.push({ path, us: corpo.us, node: corpo.node || "", b64: corpo.photo_base64 });
  const e = esiti.shift();
  if (e instanceof Error) throw e;
  return e;
} };
const a = await m.keep(f());
await m.link(a.id, "Us10");
esiti.push(Object.assign(new Error("network"), { kind: "network" }));
await m.deliver(seam);
const dopo1 = { ...(await m.list())[0] };   // una copia: il finto tiene il riferimento
esiti.push({ ok: false, message: "Non trovo la US Us10. Creala prima, o dimmi un altro numero." });
await m.link(a.id, "Us10");
await m.deliver(seam);
const dopo2 = { ...(await m.list())[0] };
esiti.push({ ok: true, message: "Foto allegata a US_03." });
await m.link(a.id, "US_03", "u-03");
await m.deliver(seam);
console.log(JSON.stringify({
  corpi, dopo1: [dopo1.sent, dopo1.said], dopo2: [dopo2.sent, dopo2.said],
  rimaste: (await m.list()).length, arrivate: m.arrived().map((g) => [g.us, g.said]),
  ask_rifiutata: m.dropAsk(dopo2, t), ask_mai: m.dropAsk({ sent: "" }, t),
  cella: [m.sentShown(dopo1, t), m.sentShown(dopo2, t)],
}));
""")
    assert [c["path"] for c in detto["corpi"]] == ["/v1/photo"] * 3
    assert detto["corpi"][2]["node"] == "u-03" and detto["corpi"][2]["us"] == "US_03"
    assert detto["corpi"][0]["b64"] == "AQI="
    assert detto["dopo1"] == ["non-arrivata", "photos.sent.silent"]
    assert detto["dopo2"][0] == "rifiutata" and "Non trovo la US Us10" in detto["dopo2"][1]
    assert detto["rimaste"] == 0
    assert detto["arrivate"] == [["US_03", "Foto allegata a US_03."]]
    #: …e scarta dice lo stato vero: arrivata e non tenuta, o mai arrivata
    assert detto["ask_rifiutata"].startswith("photos.drop.ask.refused")
    assert "Non trovo la US Us10" in detto["ask_rifiutata"]
    assert detto["ask_mai"] == "photos.drop.ask"
    assert detto["cella"] == ["photos.sent.failed", "photos.sent.refused"]


@needs_node
def test_UNA_LETTURA_CHE_FALLISCE_NON_LASCIA_LA_CONSEGNA_APPESA():
    """Il caso del banco: i byte non si leggono più. La consegna finisce, e
    la foto dice «non arrivata» invece di tacere per sempre."""
    detto = sorgenti.esegui(IDB + """
const rotto = { name: "image.jpg", type: "image/jpeg", size: 3, lastModified: 1,
                arrayBuffer: () => Promise.reject(new Error("NotReadableError")) };
const v = await m.keep(rotto);
await m.link(v.id, "12");
let posted = 0;
const seam = { t, post: async () => { posted += 1; return { ok: true }; } };
const fine = await Promise.race([m.deliver(seam).then(() => "finita"),
                                 new Promise((r) => setTimeout(() => r("appesa"), 1000))]);
const dopo = (await m.list())[0];
console.log(JSON.stringify({ fine, posted, sent: dopo.sent }));
""")
    assert detto == {"fine": "finita", "posted": 0, "sent": "non-arrivata"}


@needs_node
def test_L_ELENCO_DELLE_UNITA_COL_NOME_COME_E_SCRITTO():
    detto = sorgenti.esegui(IDB + """
console.log(JSON.stringify({
  scelte: m.unitChoices([{ id: "US10", name: "US 10 — Area 3000 (Saggio B)" },
                         { id: "u-03", name: "US_03" }, { id: "", name: "x" }]),
  mostrato: [m.unitShown("12", t), m.unitShown("US_03", t)],
}));
""")
    assert detto["scelte"] == [{"id": "US10", "label": "US 10"},
                               {"id": "u-03", "label": "US_03"}]
    assert detto["mostrato"] == ['photos.on {"us":"12"}', "US_03"]


def test_LA_SEZIONE_FOTO_DELLA_STANZA_ASCOLTA():
    """La sezione Foto della stanza si ridisegna quando le foto cambiano, e
    tutte e due le strisce hanno l'elenco delle unità."""
    scrivania = sorgenti.senza_prosa((WEB / "scrivania.js").read_text(encoding="utf-8"))
    assert "onPhotos(() =>" in scrivania
    assert "units: () => room.units" in scrivania
    shell = sorgenti.senza_prosa((WEB / "shell.js").read_text(encoding="utf-8"))
    assert "units: () => room.units" in shell
