/* Le foto sul telefono: dove stanno i byte prima di partire, e come si legano.
 *
 * ════════════════════════════════════════════════════════════════════════════
 * ## QUALE DELLE DUE CODE TIENE LE FOTO
 *
 * Ce ne sono due, e due notti fa averle confuse è costato una notte: quella del
 * browser (`stratifield:queue.v1` in `localStorage`) e quella del servizio
 * (`app/bridge.py`, e da stanotte `app/spool.py`). **Tutte e due**, e non è una
 * risposta comoda: sono due tratte diverse dello stesso viaggio.
 *
 *     telefono ──1──▶ nodo ──2──▶ stanza + store condiviso
 *
 * La tratta 1 cade quando chi scava è fuori dalla portata del nodo; la 2 quando
 * il nodo è in galleria. Un solo magazzino non copre entrambe, e chiamarle «la
 * coda» al singolare è precisamente l'errore del 28.
 *
 * Il piano perché non divergano è che **non condividono codice, condividono una
 * regola**, ed è scritta nelle due lingue in due posti soli:
 *
 *     prima i byte, poi le parole.
 *
 * Di qua: una foto non parte finché non è sul disco del telefono. Di là:
 * `RoomWriter._bytes_before_words`.
 *
 * ── E PERCHÉ NON `localStorage`, che pure c'è già ───────────────────────────
 *
 * Misurato in un browser vero, su questa origine, non supposto:
 *
 *     una foto di 4 MB in base64        →  5,33 MB di stringa (×1,33)
 *     il tetto di localStorage          →  49 MB, poi QuotaExceededError
 *     quindi                            →  NOVE foto, e la decima butta tutto
 *
 * Nove è un pomeriggio di scavo. E il numero misurato è quello di un Chromium
 * di scrivania: **il tetto di un telefono è più basso**, e non lo si misura da
 * qui — dichiarato, non spacciato.
 *
 * IndexedDB, sulla stessa origine e nello stesso momento, dichiara **12,5 GB**
 * e tiene i `Blob` come sono: niente ×1,33, e soprattutto niente
 * `JSON.parse` dell'intera coda per leggere un elemento — che è quello che
 * `readQueue()` fa a ogni disegno.
 *
 * ── COSA RESTA IN `localStorage` ────────────────────────────────────────────
 *
 * La coda delle FRASI, che è quella di prima e non si tocca. Una frase pesa
 * quanto una riga; il posto giusto per una riga è quello dove è sempre stata.
 */

import { openDb } from "./archivi.js";

const DB = "stratifield:photos";
const STORE = "photos";
const VERSION = 1;

/* Gli stati di una foto, e sono tre perché tre sono i fatti diversi.
 *
 * «in attesa» NON è un errore: E.D. dice «faccio delle foto, LE collego» — al
 * plurale e in un secondo momento. Una foto che aspetta di essere collegata è
 * uno stato legittimo del lavoro, e in questo progetto i buchi si mostrano e si
 * nominano invece di essere nascosti. */
export const ATTESA = "attesa";     // scattata, nessuna unità
export const PRONTA = "pronta";     // legata a un'unità, non ancora partita

/* E il terzo stato non esiste, di proposito: una foto che il nodo ha preso
 * SPARISCE da qui. Tenerla come «partita» vorrebbe dire due copie della stessa
 * foto — una sul telefono e una nello store — e la seconda è quella che vale.
 * Lo spazio di un telefono è la risorsa che finisce per prima.
 *
 * L'INVIO, invece, SI VEDE (MICRO l'iPhone sul banco, 22 dicembre 2026). Sul
 * banco una foto spariva senza nessun segno, e un'altra diceva «non è mai
 * partita» mentre il nodo aveva risposto `POST /v1/photo 200`. Quindi accanto
 * allo stato del collegamento c'è quello dell'ultimo invio (`voce.sent`), e la
 * frase del nodo (`voce.said`):
 *
 *     invio         sta partendo adesso
 *     rifiutata     è arrivata al nodo, che non l'ha tenuta (e dice perché)
 *     non-arrivata  il nodo non ha risposto, o la firma mancava
 *
 * e una foto arrivata, che da qui sparisce, resta sullo schermo per questa
 * sessione come «arrivata al nodo» (`arrived()`), senza byte. */
export const INVIO = "invio";
export const RIFIUTATA = "rifiutata";
export const NON_ARRIVATA = "non-arrivata";

let _db = null;

//: il nome di prima del prefisso (fino a dev6): le foto che ci sono ancora si
//: portano nel database nuovo alla prima apertura (`archivi.js`)
const DB_OLD = "sg-photos";

function open() {
  if (_db) return Promise.resolve(_db);
  return openDb({ name: DB, old: DB_OLD, version: VERSION, store: STORE })
    .then((db) => { _db = db; return db; });
}

function tx(mode, work) {
  return open().then((db) => new Promise((resolve, reject) => {
    const t = db.transaction(STORE, mode);
    const out = work(t.objectStore(STORE));
    t.oncomplete = () => resolve(out && out.result !== undefined
      ? out.result : out);
    t.onerror = () => reject(t.error);
  }));
}

/* ── chi guarda la striscia ─────────────────────────────────────────────────
 *
 * Le strisce sono DUE (sotto la dettatura, `#photos`, e nella sezione Foto
 * della stanza), e sul banco lo scatto ridisegnava solo la prima: dentro la
 * stanza, con la prima nascosta, la foto appena scattata non compariva da
 * nessuna parte. Adesso ogni cambiamento lo dice a chi guarda. */
const ascolti = new Set();
export function onChange(fn) {
  ascolti.add(fn);
  return () => ascolti.delete(fn);
}
function avvisa() {
  for (const fn of [...ascolti]) {
    try { void fn(); } catch { /* una striscia staccata non ferma le altre */ }
  }
}

//: LE ARRIVATE di questa sessione, le più recenti prima (al massimo sei)
const arrivate = [];
export const arrived = () => arrivate.slice();

/* ── RITIRARE una foto arrivata al nodo (23 dicembre 2026) ──────────────────
 *
 * E.D.: serve un modo per cancellare una foto mandata per errore, anche quando
 * il nodo l'ha già tenuta. Il nodo fa il lavoro (`POST /v1/photo/retract`,
 * `tools.retract_photo`): la foto esce dalla stanza, la DTC registra il
 * ritiro, i byte li toglie il server se nessuna stanza li nomina più. Qui si chiede
 * con un bottone di conferma, e — per una foto che qualcuno ha già verificato
 * — una seconda volta, con la frase del nodo. */

/** La domanda di «ritira». Pura. `verified` è chi l'ha verificata, se si sa. */
export function retractAsk(foto, t) {
  if (foto && foto.verified) return t("photos.retract.ask.verified", { who: foto.verified });
  return t("photos.retract.ask");
}

/** Chiedi al nodo di ritirare una foto: `{sha256, node_id}`. */
export function retract(seam, foto, confirm = false) {
  const corpo = { ...(foto.sha256 ? { sha256: foto.sha256 } : {}),
                  ...(foto.node_id ? { node_id: foto.node_id } : {}),
                  ...(confirm ? { confirm: true } : {}) };
  return seam.post("/v1/photo/retract", corpo);
}

/** Dopo un ritiro riuscito: l'arrivata esce dalla striscia, e chi tiene le
 *  foto della stanza (la scheda, la sezione Foto) le rilegge. */
function ritirata(foto) {
  const i = arrivate.findIndex((g) => (foto.sha256 && g.sha256 === foto.sha256)
                                   || (foto.node_id && g.resource === foto.node_id));
  if (i >= 0) arrivate.splice(i, 1);
  try { window.dispatchEvent(new CustomEvent("sg:photo-retracted", { detail: foto })); }
  catch { /* fuori dalla pagina (le prove in node) */ }
  avvisa();
}

/** Il pannello di «ritira», dentro `pannello`: la domanda, «Ritira la foto»,
 *  «Annulla»; un sì chiede al nodo, e la sua risposta si mostra. `chiudi`
 *  svuota il pannello, `fatto(esito)` dopo un ritiro riuscito. */
export function askRetract(pannello, seam, foto, { chiudi, fatto = () => {} } = {}) {
  const t = seam.t;
  const make2 = (tag, props = {}) => Object.assign(document.createElement(tag), props);
  const riga = (...bottoni) => { const r = make2("div", { className: "row" }); r.append(...bottoni); return r; };
  const no = () => {
    const b = make2("button", { type: "button", className: "shot-cancel", textContent: t("photos.cancel") });
    b.addEventListener("click", chiudi);
    return b;
  };
  function chiedi(frase, conferma) {
    const si = make2("button", { type: "button", className: "shot-retract-yes",
                                 textContent: t(conferma ? "photos.retract.yes.verified"
                                                         : "photos.retract.yes") });
    si.addEventListener("click", async () => {
      si.disabled = true;
      let esito;
      try { esito = await retract(seam, foto, conferma); }
      catch (err) {
        const detto = (err && err.kind === "unsigned") ? t("photos.sent.unsigned")
          : (err && err.detail) || t("photos.sent.silent");
        pannello.replaceChildren(make2("p", { className: "hint", textContent: detto }), riga(no()));
        return;
      }
      if (esito && esito.ok) {
        chiudi();
        if (seam.show) seam.show(true, esito.message || "");
        ritirata(foto);
        fatto(esito);
        return;
      }
      const dati = (esito && esito.data) || {};
      if (dati.needs_confirm && !conferma) return chiedi(esito.message || retractAsk(foto, t), true);
      pannello.replaceChildren(make2("p", { className: "hint", textContent: (esito && esito.message) || "" }),
                               riga(no()));
      return undefined;
    });
    pannello.replaceChildren(make2("p", { className: "hint", textContent: frase }), riga(si, no()));
    pannello.hidden = false;
  }
  chiedi(retractAsk(foto, t), Boolean(foto && foto.verified));
}

/* ── le miniature delle foto già consegnate (23 dicembre 2026) ──────────────
 *
 * La prova in Chrome del 23 dicembre: per le foto già consegnate la galleria
 * disegnava una casella grigia «JPG», perché l'app non chiedeva mai i byte al
 * nodo. Adesso li chiede, ma piccoli: `GET /v1/photo/{digest}/thumb` è una
 * lettura FIRMATA (un `<img src>` non porta la firma, quindi si legge con
 * `seam.request` e si mostra da un `blob:`), e il nodo risponde solo per un
 * digest che la stanza di chi chiede nomina. Una miniatura per digest, tenuta
 * per tutta la pagina: il digest è il contenuto, e non cambia. */

/** L'hex di un digest (`sha256:<hex>` o `<hex>`), o "" se non lo è. Pura. */
export function thumbHex(sha256) {
  const s = String(sha256 || "").trim().toLowerCase();
  const hex = s.startsWith("sha256:") ? s.slice(7) : s;
  return /^[0-9a-f]{64}$/.test(hex) ? hex : "";
}

/** Il percorso della miniatura sul nodo, o "" senza digest. Pura. */
export function thumbPath(sha256) {
  const hex = thumbHex(sha256);
  return hex ? `/v1/photo/${hex}/thumb` : "";
}

/* ── il file in viaggio (MICRO 27 dicembre 2026; StratiGraph Server dev181) ─
 *
 * Con la consegna «solo il grafo» la stanza cita un file i cui byte arrivano
 * al giro pieno dopo. Il nodo resta onesto — 404, il byte qui non c'è — ma il
 * corpo dice `state: "in_transit"` con da dove arriva (`home.node`, la stanza
 * là `home.room`, da quando `home.since`); per `HEAD`, `X-EM-State`. Si legge
 * SOLO `state`, mai la prosa di `detail`. Un 404 senza `state` è il file
 * mancante di sempre. Niente «riprova» insistente e niente memoria: i byte li
 * porta il giro pieno, e al prossimo disegno si richiede. */

/** Il segno «in viaggio» di una risposta (`status`, corpo JSON, intestazioni
 *  — un `Headers` o un oggetto), o `null`. Pura. */
export function transitOf(status, body, headers) {
  if (Number(status) !== 404) return null;
  if (body && typeof body === "object" && body.state === "in_transit") {
    const home = body.home && typeof body.home === "object" ? body.home : {};
    return { room: String(body.room || ""),
             home: { node: String(home.node || ""), room: home.room ? String(home.room) : null,
                     since: String(home.since || "") } };
  }
  const h = (k) => {
    if (!headers) return "";
    const v = typeof headers.get === "function" ? headers.get(k) : (headers[k] ?? headers[k.toLowerCase()]);
    return String(v || "").trim();
  };
  if (h("X-EM-State") === "in_transit") {
    return { room: "", home: { node: h("X-EM-From-Node"), room: h("X-EM-From-Room") || null,
                               since: h("X-EM-Since") } };
  }
  return null;
}

//: oltre questi giorni «in viaggio» si dice col numero: il giro pieno non passa
export const TRANSIT_LONG_DAYS = 3;

/** Le due righe da mostrare: `{head, sub, days, long}`. `head` «In arrivo da
 *  {node}»; `sub` la stanza là e da quando, "" senza `home.room` — salvo un
 *  viaggio lungo, che si dice comunque («in viaggio da 5 giorni»). Pura. */
export function transitLines(transit, t, now = Date.now(), lang = undefined) {
  const home = (transit && transit.home) || {};
  const head = t("transit.from", { node: home.node || "?" });
  const at = home.since ? Date.parse(home.since) : NaN;
  const days = Number.isFinite(at) ? Math.floor((now - at) / 86400000) : null;
  const long = days !== null && days >= TRANSIT_LONG_DAYS;
  let date = "";
  if (Number.isFinite(at)) {
    try { date = new Date(at).toLocaleDateString(lang, { day: "numeric", month: "long", year: "numeric" }); }
    catch { date = home.since.slice(0, 10); }
  }
  let sub = "";
  if (home.room) {
    sub = long ? t("transit.room.days", { room: home.room, n: days })
      : (date ? t("transit.room", { room: home.room, date }) : t("transit.room.nodate", { room: home.room }));
  } else if (long) {
    sub = t("transit.days", { n: days });
  }
  return { head, sub, days, long };
}

/** Il segno d'attesa al posto della miniatura (o del visore): non un file
 *  rotto, e nessun bottone. */
export function transitBadge(transit, t, { className = "" } = {}) {
  const lines = transitLines(transit, t, Date.now(), (typeof document !== "undefined"
    && document.documentElement.lang) || undefined);
  const box = document.createElement("span");
  box.className = ["in-transit", className].filter(Boolean).join(" ");
  box.dataset.state = "in_transit";
  if (lines.long) box.dataset.long = "true";
  box.setAttribute("role", "status");
  const sign = document.createElement("span");
  sign.className = "transit-sign";
  sign.setAttribute("aria-hidden", "true");
  const head = document.createElement("b");
  head.textContent = lines.head;
  box.append(sign, head);
  if (lines.sub) {
    const sub = document.createElement("small");
    sub.textContent = lines.sub;
    box.append(sub);
  }
  box.title = [lines.head, lines.sub].filter(Boolean).join(" — ");
  return box;
}

/** Una risposta del nodo → `{url, transit, missing}`: i byte come `blob:`, o
 *  il segno «in viaggio», o il file mancante (404 senza `state`). */
export async function answerOf(r) {
  if (r.ok) return { url: URL.createObjectURL(await r.blob()), transit: null, missing: false };
  let body = null;
  if (r.status === 404) {
    try { body = await r.json(); } catch { body = null; }
  }
  const transit = transitOf(r.status, body, r.headers);
  return { url: "", transit, missing: r.status === 404 && !transit };
}

const MINIATURE = new Map();          // hex → Promise<{url, transit, missing}>
const MINIATURE_TENUTE = 200;

/** La miniatura dal nodo come risposta intera: `{url, transit, missing}`.
 *  Solo un `url` si ricorda: il resto (in viaggio, mancante, niente rete) al
 *  prossimo disegno si richiede. */
export function thumbAnswer(seam, sha256) {
  const hex = thumbHex(sha256);
  const nulla = { url: "", transit: null, missing: false };
  if (!hex || !seam || !seam.request) return Promise.resolve(nulla);
  if (MINIATURE.has(hex)) return MINIATURE.get(hex);
  const chiesta = (async () => {
    try { return await answerOf(await seam.request(thumbPath(hex), {})); }
    catch { return nulla; }
  })();
  MINIATURE.set(hex, chiesta);
  chiesta.then(({ url }) => {
    if (!url) { MINIATURE.delete(hex); return; }
    while (MINIATURE.size > MINIATURE_TENUTE) {
      const [vecchia, promessa] = MINIATURE.entries().next().value;
      MINIATURE.delete(vecchia);
      promessa.then((a) => { if (a.url) URL.revokeObjectURL(a.url); });
    }
  });
  return chiesta;
}

/** La miniatura dal nodo, come indirizzo `blob:` da mettere in un `<img>`; ""
 *  se il nodo non la dà (non è nella stanza, nessuna anteprima, niente rete,
 *  in viaggio). Un "" non si ricorda: al prossimo disegno si richiede. */
export function thumbnail(seam, sha256) {
  return thumbAnswer(seam, sha256).then((a) => a.url);
}

/** Metti la miniatura del nodo al posto di `segnaposto` quando arriva; se il
 *  file è IN VIAGGIO, il segno d'attesa con «In arrivo da …»; se manca, il
 *  segnaposto resta (il nome del file, la casella) e lo dice al passaggio. */
export function fillThumb(segnaposto, seam, sha256, { className = "" } = {}) {
  if (!segnaposto || !thumbHex(sha256)) return;
  const t = (k, v) => (seam && seam.t ? seam.t(k, v) : k);
  void thumbAnswer(seam, sha256).then(({ url, transit, missing }) => {
    if (!segnaposto.parentNode) return;
    if (transit) { segnaposto.replaceWith(transitBadge(transit, t, { className })); return; }
    if (missing) { segnaposto.dataset.state = "missing"; segnaposto.title = t("photos.missing"); return; }
    if (!url) return;
    const img = document.createElement("img");
    img.alt = "";
    if (className) img.className = className;
    img.onload = () => segnaposto.replaceWith(img);
    img.src = url;
  });
}

/* ── il digest, calcolato QUI ───────────────────────────────────────────────
 *
 * Il nodo lo verifica prima di scrivere (`app/spool.py::verify`), e senza
 * qualcuno che lo dichiari quel controllo non ha chi lo eserciti. Il caso
 * misurato è stretto ma reale: un base64 troncato a un multiplo di 4 si
 * decodifica pulito in mezza foto, con un riferimento valido che dopo nessuno
 * può più smascherare. Una possibilità su quattro.
 *
 * `crypto.subtle` esiste solo su origini sicure. Su `http://` senza TLS torna
 * stringa vuota, che il nodo tratta come «non dichiarato» — cioè come prima. */
export async function digest(blob) {
  try {
    const buf = blob instanceof ArrayBuffer ? blob : await blob.arrayBuffer();
    const hash = await crypto.subtle.digest("SHA-256", buf);
    return "sha256:" + [...new Uint8Array(hash)]
      .map((b) => b.toString(16).padStart(2, "0")).join("");
  } catch { return ""; }
}

/* ── tenere ─────────────────────────────────────────────────────────────── */

/** I byte di una foto come `Blob`: dai byte tenuti (dal 22 dicembre), o dal
 *  `File` che le foto di prima tenevano. */
export function blobOf(voce) {
  if (voce && voce.bytes) return new Blob([voce.bytes], { type: voce.type || "image/jpeg" });
  return voce ? voce.blob : null;
}

/** Metti una foto al sicuro PRIMA di provare a mandarla.
 *
 *  L'ordine è la regola della notte vista da questa parte: i byte prima delle
 *  parole. Se la scrittura fallisce — spazio finito, finestra privata — la
 *  cosa si dice e non si scatta nel vuoto.
 *
 *  I BYTE, non il `File` della fotocamera (22 dicembre 2026): un `File` tenuto
 *  in IndexedDB è un riferimento che Safari su iOS, dopo una ricarica, può non
 *  saper più leggere — e la lettura che non torna lasciava la consegna appesa
 *  senza una parola. Un `ArrayBuffer` è la foto stessa. */
export async function keep(file, { us = "", serie = "" } = {}) {
  const id = (crypto.randomUUID ? crypto.randomUUID()
    : String(Date.now()) + Math.random().toString(16).slice(2));
  let bytes = null;
  try { bytes = await file.arrayBuffer(); } catch { bytes = null; }
  const voce = {
    id,
    bytes: bytes || undefined,
    blob: bytes ? undefined : file,
    name: file.name || "foto.jpg",
    type: file.type || "image/jpeg",
    size: file.size,
    // L'ISTANTE DEL DISPOSITIVO, non quello del nodo. `lastModified` è quando
    // il file è stato creato dalla fotocamera; l'EXIF lo dirà meglio, e lo
    // legge il nodo (`app/exif.py`) perché è lui che deve poterlo trasportare.
    at: file.lastModified || Date.now(),
    us: String(us || ""),
    node: "",
    state: us ? PRONTA : ATTESA,
    sent: "",
    said: "",
    sha256: await digest(bytes || file),
  };
  if (serie) Object.assign(voce, { serie: String(serie), state: SERIE, seq: seq++ });
  await tx("readwrite", (s) => s.put(voce));
  avvisa();
  return voce;
}

/** Le foto SINGOLE: gli scatti di una serie (`voce.serie`) stanno nello
 *  stesso archivio ma non nella striscia, non si legano a un'unità e partono
 *  con la serie (`serie.js`). */
export function list() {
  return listAll().then((voci) => voci.filter((v) => !v.serie));
}

/** Tutto l'archivio, foto singole e scatti di serie. */
export function listAll() {
  return tx("readonly", (s) => s.getAll());
}

/** Gli scatti di una serie, dal più vecchio. */
export function listSeries(serie) {
  return listAll().then((voci) => voci.filter((v) => v.serie === serie)
    .sort((a, b) => a.at - b.at || a.seq - b.seq));
}

/* ── GLI SCATTI DI UNA SERIE (23 dicembre 2026) ─────────────────────────────
 *
 * Una serie per la fotogrammetria passa dalla STESSA coda delle foto singole:
 * i byte sul disco del telefono prima di tutto, poi al nodo uno alla volta.
 * Cambia solo che cosa porta la voce: l'id della serie al posto dell'unità, e
 * lo stato `SERIE` — uno scatto non si collega a un'unità, è un membro della
 * serie. Resta qui finché la serie non è entrata nella stanza: se il nodo dice
 * che gli manca, lo si rimanda. */
export const SERIE = "serie";
let seq = 0;

/** Tieni uno scatto di una serie. Come `keep`: i byte prima di tutto. */
export function keepShot(file, serie) {
  return keep(file, { serie });
}

/** Segna l'esito dell'invio di uno scatto (`arrivato`, `non-arrivato`). */
export function markShot(id, patch) {
  return segna(id, patch);
}

/** Togli una foto dalla coda. Chiamata da `deliver` quando il nodo l'ha presa,
 *  e — dall'8 ottobre 2026 — da una persona che la scarta.
 *
 *  Misurato prima di aggiungere il gesto: questa funzione esisteva e **nessuna
 *  persona la chiamava**. L'unico chiamante era `deliver`, dopo una consegna
 *  riuscita, cioè la rimozione automatica sul successo. Il che vuol dire che la
 *  coda era un posto dove si metteva e non si toglieva, e il 6 settembre è
 *  costato una serata: il solo modo di togliere una foto era cancellare i dati
 *  del sito, cioè buttare anche tutto il resto. */
export function forget(id) {
  return tx("readwrite", (s) => s.delete(id));
}

/** Cambia qualcosa di una foto tenuta, e dillo a chi guarda. */
async function segna(id, patch) {
  const voce = await tx("readonly", (s) => s.get(id));
  if (!voce) return null;
  Object.assign(voce, patch);
  await tx("readwrite", (s) => s.put(voce));
  avvisa();
  return voce;
}

/** Lega una foto a un'unità. Il gesto che E.D. fa «dopo».
 *
 *  `us` è come l'unità si scrive (il numero, o il NOME come sta nell'elenco:
 *  «US_03»); `node` l'id del suo nodo quando la si è scelta dall'elenco — il
 *  nodo lo preferisce al numero (`tools._photo_unit`). Lo stesso `us` senza
 *  `node` tiene l'id di prima. Un nuovo collegamento è un nuovo tentativo:
 *  l'esito dell'invio di prima si toglie. */
export async function link(id, us, node) {
  const voce = await tx("readonly", (s) => s.get(id));
  if (!voce) return null;
  const nuovo = String(us || "");
  voce.node = node !== undefined ? String(node || "")
    : (nuovo === voce.us ? (voce.node || "") : "");
  voce.us = nuovo;
  voce.state = voce.us ? PRONTA : ATTESA;
  voce.sent = "";
  voce.said = "";
  await tx("readwrite", (s) => s.put(voce));
  avvisa();
  return voce;
}

/* ── mandare ────────────────────────────────────────────────────────────── */

/** I byte in base64, senza `FileReader`: quello di prima non ascoltava
 *  `onerror`, e una lettura fallita lasciava la promessa appesa per sempre —
 *  il gesto «moriva nella pagina», senza una richiesta al nodo. Questa o torna
 *  o alza. */
export async function base64(voce) {
  const buf = voce.bytes || await voce.blob.arrayBuffer();
  const b = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < b.length; i += 0x8000) {
    s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
  }
  return btoa(s);
}

/** Perché una foto non è arrivata, detto da `seam.post`. */
function perche(err, seam) {
  const t = (k) => (seam && seam.t ? seam.t(k) : k);
  if (err && err.kind === "unsigned") return t("photos.sent.unsigned");
  if (err && err.kind === "refused") return err.detail || t("photos.sent.silent");
  return t("photos.sent.silent");
}

let consegnando = null;

/** Manda al nodo le foto che hanno un'unità, in ordine, **fermandoti alla
 *  prima che non passa**.
 *
 *  La stessa regola di `Bridge.deliver` di là, e per lo stesso motivo: saltare
 *  quella che non passa riordinerebbe operazioni che il CRDT ordina per
 *  orologio. Una fila ferma si vede; una fila riordinata no.
 *
 *  Una foto senza unità NON viene mandata: il nodo la rifiuterebbe con «Non
 *  trovo la US» e la risposta giusta a «non so ancora di che unità è» non è
 *  chiederlo a un servizio.
 *
 *  Una consegna alla volta: due tocchi di fila manderebbero la stessa foto
 *  due volte. Ogni passo si SEGNA sulla foto (in invio, arrivata, non tenuta,
 *  non arrivata) e la striscia lo mostra. */
export function deliver(seam) {
  if (consegnando) return consegnando;
  consegnando = consegna(seam).finally(() => { consegnando = null; });
  return consegnando;
}

async function consegna(seam) {
  const tutte = await list();
  const pronte = tutte.filter((v) => v.state === PRONTA)
    .sort((a, b) => a.at - b.at);
  let mandate = 0;
  for (const voce of pronte) {
    await segna(voce.id, { sent: INVIO, said: "" });
    let esito;
    try {
      const corpo = {
        transcript: "questa foto è per la US " + voce.us,
        us: voce.us,
        ...(voce.node ? { node: voce.node } : {}),
        photo_base64: await base64(voce),
        filename: voce.name,
        media_type: voce.type,
        sha256: voce.sha256,
      };
      esito = await seam.post("/v1/photo", corpo);
    } catch (err) {
      // il nodo non c'è, o la firma manca: si riprova dopo, e lo si dice
      await segna(voce.id, { sent: NON_ARRIVATA, said: perche(err, seam) });
      break;
    }
    if (!esito || !esito.ok) {
      // ARRIVATA, e il nodo ha detto no (un'unità che non trova): la sua frase
      await segna(voce.id, { sent: RIFIUTATA,
                             said: (esito && esito.message) || "" });
      break;
    }
    await forget(voce.id);
    const fatto = esito.data || {};
    arrivate.unshift({ id: voce.id, name: voce.name, us: voce.us,
                       said: esito.message || "", at: Date.now(),
                       // per «ritira» (23 dicembre 2026): quali byte, quale risorsa
                       sha256: fatto.sha256 || voce.sha256 || "",
                       resource: fatto.resource_id || "" });
    arrivate.length = Math.min(arrivate.length, 6);
    mandate++;
    avvisa();
  }
  return mandate;
}

/* ── farsi vedere ───────────────────────────────────────────────────────── */

/** La frase sotto la striscia. Pura, perché è la regola detta a voce e una
 *  regola che vale la pena dire vale la pena provarla. */
export function sentence(voci, t) {
  const attesa = voci.filter((v) => v.state === ATTESA).length;
  const pronte = voci.filter((v) => v.state === PRONTA).length;
  const righe = [];
  if (attesa) {
    righe.push(t("photos.waiting" + (attesa === 1 ? ".one" : ".many"),
      { n: attesa }));
  }
  if (pronte) {
    righe.push(t("photos.ready" + (pronte === 1 ? ".one" : ".many"),
      { n: pronte }));
  }
  return righe.join(" ");
}

/** Come si chiama l'unità di una foto: «US 12» per un numero, il nome come è
 *  scritto altrimenti («US_03»). */
export function unitShown(us, t) {
  const detto = String(us || "");
  return /^\d/.test(detto) ? t("photos.on", { us: detto }) : detto;
}

/** Lo stato dell'ultimo invio, in una parola per la cella. Puro. */
export function sentShown(voce, t) {
  if (!voce || !voce.sent) return "";
  return t({ [INVIO]: "photos.sent.sending", [RIFIUTATA]: "photos.sent.refused",
             [NON_ARRIVATA]: "photos.sent.failed" }[voce.sent] || "photos.sent.failed");
}

/** La domanda di SCARTA, secondo lo stato vero della foto. Pura.
 *
 *  Il 22 dicembre il dialogo diceva «non è mai partita» per una foto che il
 *  nodo aveva ricevuto (e non tenuto, perché non trovava l'unità). Adesso la
 *  frase segue l'ultimo invio. Una foto che il nodo HA tenuto non è più qui:
 *  è nella stanza. */
export function dropAsk(voce, t) {
  if (voce && voce.sent === RIFIUTATA) {
    return t("photos.drop.ask.refused", { why: voce.said || "" });
  }
  if (voce && voce.sent === INVIO) return t("photos.drop.ask.sending");
  return t("photos.drop.ask");
}

/** Le unità per l'elenco di «altro numero»: `{id, label}`, il nome come è
 *  scritto (la testa prima di « — »), in ordine. Pura. */
export function unitChoices(units) {
  return (units || []).filter((u) => u && u.id)
    .map((u) => ({ id: String(u.id),
                   label: String(u.name || u.id).split(" — ")[0].trim() }))
    .sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }));
}

/** I gruppi del pannello, nell'ordine del nodo (`app/foto.py::GROUPS`). */
export const GROUPS = ["unit", "find", "bag", "sample", "document", "place", "landscape"];

/** A CHE COSA SI LEGA UNA FOTO (23 dicembre 2026): non solo le unità, ma ciò
 *  che il datamodel lascia legare a una risorsa — reperti, sacchetti e
 *  campioni (s3Dgraphy dev233), documenti, luoghi, unità di paesaggio —
 *  raggruppato per tipo, coi nomi come sono scritti.
 *  `targets` è ciò che il nodo legge dalla stanza (`/v1/room/choices`); senza,
 *  restano le unità di `room/units`. Pura: `[{group, items: [{id, label}]}]`. */
export function targetChoices(units, targets) {
  const gruppi = new Map();
  const metti = (g, id, label) => {
    if (!id) return;
    const chiave = GROUPS.includes(g) ? g : "unit";
    if (!gruppi.has(chiave)) gruppi.set(chiave, []);
    gruppi.get(chiave).push({ id: String(id), label: String(label || id) });
  };
  if (targets && targets.length) {
    for (const x of targets) {
      if (x) metti(x.group, x.id, String(x.name || x.id).split(" — ")[0].trim());
    }
  } else {
    for (const u of unitChoices(units)) metti("unit", u.id, u.label);
  }
  return GROUPS.filter((g) => gruppi.has(g)).map((g) => ({ group: g, items: gruppi.get(g) }));
}

const make = (tag, props = {}) => Object.assign(document.createElement(tag), props);

/** Disegna la striscia. Miniature e niente moduli: chi ha i guanti tocca una
 *  foto, non compila un campo. */
export async function paint(host, seam, { proposeUs = () => "", units = () => [],
                                         targets = () => [], reload = null } = {}) {
  const voci = (await list()).sort((a, b) => b.at - a.at);
  const giunte = arrived();
  host.textContent = "";
  host.hidden = voci.length === 0 && giunte.length === 0;
  if (host.hidden) return voci;

  //: il pannello sotto la striscia: «altro numero» o «scarta», per UNA foto
  const pannello = make("div", { className: "shot-panel" });
  pannello.hidden = true;
  const chiudi = () => { pannello.hidden = true; pannello.replaceChildren(); };

  async function collega(voce, us, node) {
    chiudi();
    await link(voce.id, us, node);
    if (us) await deliver(seam);
  }

  // «ALTRO NUMERO» (22 dicembre 2026): un elenco delle unità della stanza e
  // una casella per un numero scritto, sotto la striscia. Prima era un
  // `window.prompt`, e sul banco con l'iPhone il gesto non è mai arrivato al
  // nodo.
  //
  // …e NON SOLO UNITÀ (23 dicembre 2026): reperti, documenti, luoghi, in
  // gruppi (`optgroup`), quando la stanza ne ha.
  function altro(voce, riletta = false) {
    const gruppi = targetChoices(units(), targets());
    // LA STANZA SI RILEGGE ALL'APERTURA (23 dicembre 2026): sul telefono, a
    // freddo, le scelte della stanza non erano ancora lette e il pannello
    // offriva solo la casella del numero. Si disegna subito con quello che
    // c'è, e di nuovo se la lettura porta altro.
    if (reload && !riletta) {
      const prima = JSON.stringify(gruppi);
      Promise.resolve().then(reload).then(() => {
        if (pannello.hidden || pannello.dataset.voce !== voce.id) return;
        if (JSON.stringify(targetChoices(units(), targets())) !== prima) altro(voce, true);
      }).catch(() => { /* senza rete resta quello che c'era */ });
    }
    const scelte = gruppi.flatMap((g) => g.items);
    const altri = gruppi.some((g) => g.group !== "unit");
    const vuoto = seam.t(altri ? "photos.ask.target" : "photos.ask.list");
    const elenco = make("select", { className: "shot-units" });
    elenco.setAttribute("aria-label", vuoto);
    elenco.append(make("option", { value: "", textContent: vuoto }));
    for (const g of gruppi) {
      const dove = altri ? make("optgroup", { label: seam.t("photos.group." + g.group) }) : elenco;
      if (altri) dove.dataset.group = g.group;
      for (const u of g.items) dove.append(make("option", { value: u.id, textContent: u.label }));
      if (dove !== elenco) elenco.append(dove);
    }
    if (voce.node) elenco.value = voce.node;
    const scritto = make("input", { type: "text", className: "shot-number",
                                    value: voce.node ? "" : (voce.us || proposeUs() || ""),
                                    placeholder: seam.t("photos.ask.number") });
    scritto.setAttribute("inputmode", "text");
    scritto.setAttribute("aria-label", seam.t("photos.ask.number"));
    elenco.addEventListener("change", () => { if (elenco.value) scritto.value = ""; });
    scritto.addEventListener("input", () => { if (scritto.value.trim()) elenco.value = ""; });
    const si = make("button", { type: "button", className: "primary shot-link",
                                textContent: seam.t("photos.link") });
    si.addEventListener("click", () => {
      const u = scelte.find((x) => x.id === elenco.value);
      if (u) return collega(voce, u.label, u.id);
      const testo = scritto.value.trim();
      if (testo) return collega(voce, testo, "");
      return undefined;
    });
    const no = make("button", { type: "button", className: "shot-cancel",
                                textContent: seam.t("photos.cancel") });
    no.addEventListener("click", chiudi);
    const riga = make("div", { className: "row" });
    riga.append(si, no);
    // QUALE FOTO si sta collegando, in piccolo: i byte del dispositivo se ci
    // sono, altrimenti la miniatura del nodo (23 dicembre 2026)
    const vista = make("span", { className: "shot-blind shot-panel-face", textContent: voce.name || "" });
    const tenuta = blobOf(voce);
    if (tenuta) {
      const img = make("img", { className: "shot-thumb shot-panel-face", alt: "" });
      const url = URL.createObjectURL(tenuta);
      img.onload = () => { URL.revokeObjectURL(url); vista.replaceWith(img); };
      img.onerror = () => URL.revokeObjectURL(url);
      img.src = url;
    } else {
      fillThumb(vista, seam, voce.sha256, { className: "shot-thumb shot-panel-face" });
    }
    pannello.replaceChildren(vista,
                             make("p", { className: "hint",
                                         textContent: seam.t(altri ? "photos.ask.what" : "photos.ask") }),
                             elenco, scritto, riga);
    pannello.dataset.voce = voce.id;
    pannello.hidden = false;
  }

  // ── SCARTARE · un bottone di conferma (22 dicembre 2026) ───────────────
  //
  // Fino a oggi si riscriveva il nome del file (`confirmTyped`, decisione del
  // 7 ottobre), e su un iPhone il nome è «image.jpg» per ogni foto: un gesto
  // difficile con i guanti che non distingueva niente. E.D.: un bottone di
  // conferma basta. La frase dice lo stato vero (`dropAsk`).
  function scarta(voce) {
    const si = make("button", { type: "button", className: "shot-drop-yes",
                                textContent: seam.t("photos.drop.yes") });
    si.addEventListener("click", async () => {
      chiudi();
      await forget(voce.id);
      avvisa();
    });
    const no = make("button", { type: "button", className: "shot-cancel",
                                textContent: seam.t("photos.cancel") });
    no.addEventListener("click", chiudi);
    const riga = make("div", { className: "row" });
    riga.append(si, no);
    pannello.replaceChildren(make("p", { className: "hint", textContent: dropAsk(voce, seam.t) }), riga);
    pannello.hidden = false;
  }

  const striscia = make("div", { className: "shots" });
  // LE ARRIVATE, per prime: la foto che il nodo ha preso non è più qui, e
  // senza questa cella sparirebbe in silenzio
  for (const g of giunte) {
    const cella = make("div", { className: "shot-cell" });
    cella.dataset.state = "arrivata";
    cella.title = g.said;
    // LA MINIATURA DAL NODO (23 dicembre 2026): il nome finché non arriva
    const cieca = make("span", { className: "shot-blind", textContent: g.name });
    fillThumb(cieca, seam, g.sha256, { className: "shot-thumb" });
    cella.append(cieca,
                 make("span", { className: "shot-sent", textContent: seam.t("photos.sent.arrived") }),
                 make("span", { className: "shot-sent", textContent: unitShown(g.us, seam.t) }));
    // «RITIRA» (23 dicembre 2026): mandata per errore, esce anche dal nodo
    if (g.sha256 || g.resource) {
      const ritira = make("button", { type: "button", className: "shot-retract",
                                      textContent: seam.t("photos.retract") });
      ritira.title = seam.t("photos.retract.title");
      ritira.addEventListener("click", () => askRetract(pannello, seam,
        { sha256: g.sha256, node_id: g.resource }, { chiudi }));
      cella.append(ritira);
    }
    striscia.append(cella);
  }
  for (const voce of voci) {
    // UN DIV CHE CONTIENE DUE BOTTONI, e non un bottone dentro un bottone:
    // quello non è HTML valido, e il modo in cui ogni browser lo «aggiusta»
    // non è lo stesso — l'annidamento viene sciolto, e il bottone interno
    // finisce fuori dal contenitore su cui è disegnato il bordo di stato.
    const cella = document.createElement("div");
    cella.className = "shot-cell";
    cella.dataset.state = voce.state;
    if (voce.sent) cella.dataset.sent = voce.sent;
    cella.dataset.id = voce.id;
    if (voce.said) cella.title = voce.said;
    const tocca = make("button", { type: "button", className: "shot-face" });
    const img = document.createElement("img");
    const blob = blobOf(voce);
    img.src = blob ? URL.createObjectURL(blob) : "";
    img.alt = "";
    // Rilasciato appena il browser l'ha disegnata: un `createObjectURL` per
    // foto per ridisegno tiene in vita i blob finché la pagina non si chiude,
    // e su un telefono con dieci foto da tredici megabyte si sente.
    img.onload = () => URL.revokeObjectURL(img.src);
    // UN FORMATO CHE QUESTO BROWSER NON DISEGNA NON È UNA FOTO PERSA. Un
    // iPhone consegna HEIC, e non tutti i motori lo mostrano: la foto c'è, ha
    // il suo digest, parte lo stesso, e qui al suo posto compare il nome. Una
    // miniatura rotta direbbe una cosa falsa su un file che sta benissimo.
    img.onerror = () => {
      URL.revokeObjectURL(img.src);
      img.replaceWith(make("span", { className: "shot-blind", textContent: voce.name }));
    };
    // LA SCHEDA APERTA È UN CONTESTO, non una decisione. Il numero proposto
    // sta SCRITTO SUL BOTTONE: si vede prima di toccare, e toccare è
    // acconsentire. Nessun collegamento avviene da solo — è la differenza fra
    // proporre e decidere al posto di chi scava.
    const proposta = voce.us || proposeUs() || "";
    const etichetta = document.createElement("span");
    etichetta.textContent = voce.us
      ? unitShown(voce.us, seam.t)
      : (proposta ? seam.t("photos.propose", { us: proposta })
                  : seam.t("photos.unlinked"));
    tocca.append(img, etichetta);
    cella.append(tocca);
    const stato = sentShown(voce, seam.t);
    if (stato) cella.append(make("span", { className: "shot-sent", textContent: stato }));
    tocca.addEventListener("click", async () => {
      if (!proposta) return altro(voce);      // niente da proporre: si chiede
      // la stessa unità di prima: un nuovo tentativo, con lo stesso nodo
      await link(voce.id, proposta);
      await deliver(seam);
      return undefined;
    });
    striscia.append(cella);

    // L'altra strada, piccola e dietro: un numero diverso da quello proposto.
    const cambia = make("button", { type: "button", className: "shot-other",
                                    textContent: seam.t("photos.other") });
    cambia.addEventListener("click", () => altro(voce));
    cella.append(cambia);

    const via = make("button", { type: "button", className: "shot-drop",
                                 textContent: seam.t("photos.drop") });
    via.title = seam.t("photos.drop.title", { name: voce.name });
    via.addEventListener("click", () => scarta(voce));
    cella.append(via);
  }
  const detto = make("p", { className: "hint" });
  // …e il PERCHÉ di una foto che non è passata, per intero sotto la striscia:
  // la cella è larga 104 px e la frase del nodo non ci sta
  const ferma = voci.find((v) => v.sent === RIFIUTATA || v.sent === NON_ARRIVATA);
  detto.textContent = [sentence(voci, seam.t),
                       ferma && ferma.said ? `${unitShown(ferma.us, seam.t)}: ${ferma.said}` : ""]
    .filter(Boolean).join(" ");
  host.append(striscia, pannello, detto);
  return voci;
}

/** Aggancia l'otturatore, e disegna. Una via sola verso `keep`.
 *
 *  Il difetto che questo sostituisce: la pagina indovinava l'unità con
 *  `saidBox.textContent.match(/\b(\d{1,5})\b/)` — il primo numero comparso
 *  nell'ultima frase — e mandava subito. Su «la US 12 taglia la 7» avrebbe
 *  legato la foto alla 12 senza chiedere, e offline avrebbe messo 5,33 MB di
 *  base64 in `localStorage`. */
export function mount({ shoot, camera, host, seam, proposeUs, units, targets, reload }) {
  const ridisegna = () => paint(host, seam, { proposeUs, units, targets, reload });
  onChange(ridisegna);
  shoot.addEventListener("click", () => camera.click());
  camera.addEventListener("change", async () => {
    const file = camera.files && camera.files[0];
    camera.value = "";                 // due scatti di fila della stessa foto
    if (!file) return;
    try {
      // SENZA UNITÀ, sempre. Il numero si propone nella striscia, dove si
      // vede prima di toccare. Scattare è un gesto; collegare è un atto, e
      // farli diventare uno solo vuol dire deciderlo al posto della persona.
      await keep(file);                // …e `keep` lo dice a ogni striscia
    } catch (err) {
      seam.show(false, seam.t("photos.nokeep"), String(err && err.name || ""));
    }
  });
  return ridisegna;
}
