/* LA SERIE DI FOTO PER LA FOTOGRAMMETRIA, sul telefono (23 dicembre 2026).
 *
 * E.D.: «sarebbe utile una funzione per scattare una serie di foto per la
 * fotogrammetria di una o più US». Una serie è UN'ACQUISIZIONE nella stanza,
 * non N foto sciolte (`app/serie.py`):
 *
 *   1. «Nuova serie»: si scelgono una o più US dall'elenco della stanza e si dà
 *      un nome;
 *   2. la fotocamera resta aperta e si scatta di seguito; un contatore, una
 *      striscia di miniature, un'indicazione di copertura — dichiarata come
 *      indicazione: la copertura vera si vede dopo la ricostruzione;
 *   3. «Chiudi serie».
 *
 * LA RETE CHE CADE. Ogni scatto passa dalla stessa coda delle foto singole
 * (`photos.js`, IndexedDB): i byte sul telefono prima di tutto, poi al nodo uno
 * alla volta (`POST /v1/serie/scatto`), fermandosi al primo che non passa. La
 * serie diventa acquisizione nella stanza solo quando il nodo ha tutti i byte
 * (`POST /v1/serie`), in un colpo solo; se gliene manca qualcuno lo dice e la
 * serie li rimanda. Lo stato della serie sta qui (`localStorage`, poche righe):
 * una serie interrotta — la pagina ricaricata, il telefono spento — riprende da
 * dove era.
 */

import { askRetractModel } from "./modelli.js";
import { base64, blobOf, forget, keepShot, listSeries, markShot,
         onChange as onPhotos } from "./photos.js";

const KEY = "stratifield:serie.v1";

/* ── lo stato, sul dispositivo ─────────────────────────────────────────── */

export function readAll() {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || "{}");
    return raw && typeof raw === "object" && raw.series ? raw : { series: {} };
  } catch { return { series: {} }; }
}

function writeAll(all) {
  try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { /* pieno */ }
  avvisa();
}

/** Le serie di questo dispositivo che non sono ancora entrate nella stanza. */
export function pending() {
  return Object.values(readAll().series).filter((s) => !s.acquisition)
    .sort((a, b) => a.at - b.at);
}

export function get(id) {
  return readAll().series[id] || null;
}

function save(serie) {
  const all = readAll();
  all.series[serie.id] = serie;
  writeAll(all);
  return serie;
}

function drop(id) {
  const all = readAll();
  delete all.series[id];
  writeAll(all);
}

const ascolti = new Set();
export function onChange(fn) { ascolti.add(fn); return () => ascolti.delete(fn); }
function avvisa() {
  for (const fn of [...ascolti]) { try { void fn(); } catch { /* staccato */ } }
}
onPhotos(() => avvisa());

/** Apri una serie: `subjects` sono le US scelte `[{id, name}]`. */
export function open({ name = "", subjects = [] } = {}) {
  const id = (crypto.randomUUID ? crypto.randomUUID()
    : String(Date.now()) + Math.random().toString(16).slice(2));
  return save({ id, name: String(name || "").trim(),
                subjects: subjects.map((s) => ({ id: String(s.id), name: String(s.name || s.id) })),
                markers: [], crs: "", at: Date.now(), closed: false,
                arrived: [], acquisition: "", said: "" });
}

/** Il nome proposto per una serie: le US che riguarda. Pura. */
export function proposedName(subjects, t) {
  const names = (subjects || []).map((s) => s.name || s.id).filter(Boolean);
  return names.length ? t("serie.name.default", { units: names.join(", ") }) : "";
}

/* ── i marker (punto 4) ──────────────────────────────────────────────────
 *
 * Sul telefono un marker è un NOME e, se si sanno, tre coordinate nel CRS
 * della serie — o in una griglia locale (CRS vuoto). I punti sulle foto si
 * segnano alla scrivania. Il nodo li salva nell'acquisizione nella forma che
 * `GCPSetIn` del server legge (`app/serie.py`, `gcps_of`). */

export function addMarker(id, { name = "", x = "", y = "", z = "" } = {}) {
  const serie = get(id);
  const nome = String(name || "").trim();
  if (!serie || !nome) return serie;
  const altri = serie.markers.filter((m) => m.name !== nome);
  return save({ ...serie, markers: [...altri, { name: nome, x: String(x || "").trim(),
                                                 y: String(y || "").trim(),
                                                 z: String(z || "").trim() }] });
}

export function removeMarker(id, name) {
  const serie = get(id);
  if (!serie) return serie;
  return save({ ...serie, markers: serie.markers.filter((m) => m.name !== name) });
}

export function setCrs(id, crs) {
  const serie = get(id);
  return serie ? save({ ...serie, crs: String(crs || "").trim() }) : serie;
}

/** Un marker ha coordinate quando ha tutte e tre le cifre. Pura. */
export function hasCoords(m) {
  const n = (v) => String(v ?? "").trim() !== "" && !Number.isNaN(Number(String(v).replace(",", ".")));
  return Boolean(m) && n(m.x) && n(m.y) && n(m.z);
}

/** «2 marker, 1 con coordinate · EPSG:6875». Pura. */
export function markersLine(markers, crs, t) {
  const tutti = (markers || []).length;
  if (!tutti) return "";
  const con = (markers || []).filter(hasCoords).length;
  return t("serie.markers.count", { n: tutti, coords: con }) + " · "
    + (String(crs || "").trim() || t("serie.markers.local"));
}

/** Il pannello dei marker, dentro la fotocamera. */
export function markersPanel(host, seam, id, { done = () => {} } = {}) {
  const t = (k, v) => seam.t(k, v);
  const serie = get(id);
  if (!serie) return;
  const campo = (cls, label, attrs = {}) => el("input", { type: "text", class: cls,
    "aria-label": label, placeholder: label, ...attrs });
  const nome = campo("serie-m-name", t("serie.marker.name"));
  const x = campo("serie-m-x", "x", { inputmode: "decimal" });
  const y = campo("serie-m-y", "y", { inputmode: "decimal" });
  const z = campo("serie-m-z", "z", { inputmode: "decimal" });
  const crs = campo("serie-m-crs", t("serie.marker.crs.placeholder"), { value: serie.crs || "" });
  crs.addEventListener("change", () => setCrs(id, crs.value));
  const ridisegna = () => markersPanel(host, seam, id, { done });
  const elenco = el("ul", { class: "serie-markers" }, ...serie.markers.map((m) =>
    el("li", {},
      el("b", { text: m.name }),
      el("span", { text: hasCoords(m) ? `${m.x}, ${m.y}, ${m.z}` : t("serie.marker.tomeasure") }),
      el("button", { type: "button", class: "serie-m-remove", text: t("serie.marker.remove"),
                     onclick: () => { removeMarker(id, m.name); ridisegna(); } }))));
  const aggiungi = el("button", { type: "button", class: "serie-m-add", text: t("serie.marker.add"),
    onclick: () => {
      if (!nome.value.trim()) { nome.focus(); return; }
      setCrs(id, crs.value);
      addMarker(id, { name: nome.value, x: x.value, y: y.value, z: z.value });
      ridisegna();
    } });
  host.replaceChildren(el("div", { class: "serie-mpanel" },
    el("b", { text: t("serie.markers") }),
    el("p", { class: "hint", text: t("serie.marker.note") }),
    elenco,
    el("label", { class: "serie-m-row" }, el("span", { text: t("serie.marker.crs") }), crs),
    el("div", { class: "serie-m-row serie-m-new" }, nome, x, y, z),
    el("div", { class: "row" }, aggiungi,
       el("button", { type: "button", class: "serie-m-done", text: t("serie.marker.done"),
                      onclick: () => { setCrs(id, crs.value); host.replaceChildren(); done(); } }))));
}

/* ── l'indicazione di copertura ──────────────────────────────────────────
 *
 * UN'INDICAZIONE, e lo dice: quanti scatti ci sono e che cosa conviene fare.
 * Se coprono davvero lo dice la ricostruzione, non il conteggio. I numeri sono
 * quelli di una US piccola (decine di foto, design note §3): sotto 20 la
 * ricostruzione spesso non si chiude; da 40 in su si è larghi. */
export const POCHI = 20;
export const BENE = 40;

/** `{level, key, n}`: pura. */
export function coverage(n) {
  if (n < POCHI) return { level: "few", key: "serie.hint.few", n, min: POCHI };
  if (n < BENE) return { level: "some", key: "serie.hint.some", n, min: BENE };
  return { level: "good", key: "serie.hint.good", n };
}

/* ── mandare ─────────────────────────────────────────────────────────────── */

function perche(err, t) {
  if (err && err.kind === "unsigned") return t("photos.sent.unsigned");
  if (err && err.kind === "refused") return err.detail || t("photos.sent.silent");
  return t("photos.sent.silent");
}

const inCorso = new Map();

/** Porta al nodo gli scatti della serie che non ci sono ancora, in ordine,
 *  fermandosi al primo che non passa. Torna quanti ne mancano ancora. */
export function deliverShots(seam, id) {
  if (inCorso.has(id)) return inCorso.get(id);
  const p = manda(seam, id).finally(() => inCorso.delete(id));
  inCorso.set(id, p);
  return p;
}

async function manda(seam, id) {
  const t = (k, v) => (seam && seam.t ? seam.t(k, v) : k);
  // SI RILEGGE A OGNI PASSO: uno scatto fatto mentre parte il precedente entra
  // nello stesso giro, invece di aspettare lo scatto dopo
  for (;;) {
    const serie = get(id);
    if (!serie) return 0;
    const shots = await listSeries(id);
    const resto = shots.filter((v) => !(serie.arrived.includes(v.sha256) && v.sent === "arrivato"));
    if (!resto.length) return 0;
    const voce = resto[0];
    let esito;
    try {
      esito = await seam.post("/v1/serie/scatto", {
        serie: id, photo_base64: await base64(voce), sha256: voce.sha256,
        media_type: voce.type, filename: voce.name });
    } catch (err) {
      await markShot(voce.id, { sent: "non-arrivato", said: perche(err, t) });
      save({ ...get(id), said: perche(err, t) });
      return resto.length;
    }
    if (!esito || !esito.ok) {
      await markShot(voce.id, { sent: "rifiutato", said: (esito && esito.message) || "" });
      save({ ...get(id), said: (esito && esito.message) || "" });
      return resto.length;
    }
    await markShot(voce.id, { sent: "arrivato", said: "" });
    const ora = get(id);
    if (ora) {
      save({ ...ora, arrived: ora.arrived.includes(voce.sha256) ? ora.arrived
        : [...ora.arrived, voce.sha256], said: "" });
    }
  }
}

/** Chiudi la serie: segnala chiusa, porta i byte che mancano e, se ci sono
 *  tutti, consegnala al nodo come una sola acquisizione. Si può richiamare
 *  quante volte si vuole: è così che una serie interrotta riprende. */
export async function close(seam, id) {
  const t = (k, v) => (seam && seam.t ? seam.t(k, v) : k);
  let serie = get(id);
  if (!serie) return { ok: false };
  if (!serie.closed) serie = save({ ...serie, closed: true });
  const shots = await listSeries(id);
  if (!shots.length) {
    drop(id);
    return { ok: true, empty: true };
  }
  const left = await deliverShots(seam, id);
  if (left) return { ok: false, left, said: (get(id) || {}).said || "" };
  serie = get(id);
  let esito;
  try {
    esito = await seam.post("/v1/serie", {
      serie: id, name: serie.name,
      subjects: serie.subjects.map((s) => s.id),
      shots: shots.map((v) => ({ sha256: v.sha256, filename: v.name, media_type: v.type })),
      markers: serie.markers, crs: serie.crs || null });
  } catch (err) {
    save({ ...get(id), said: perche(err, t) });
    return { ok: false, said: perche(err, t) };
  }
  if (!esito || !esito.ok) {
    const data = (esito && esito.data) || {};
    // IL NODO NON HA TUTTI I BYTE (uno store perso, una dispensa pulita): quelli
    // tornano da mandare, e la prossima chiusura li rimanda
    if (data.reason === "bytes-missing") {
      const missing = new Set(data.missing || []);
      for (const v of shots) if (missing.has(v.sha256)) await markShot(v.id, { sent: "" });
      save({ ...get(id), arrived: get(id).arrived.filter((d) => !missing.has(d)) });
    }
    save({ ...get(id), said: (esito && esito.message) || "" });
    return { ok: false, said: (esito && esito.message) || "", reason: data.reason };
  }
  // ENTRATA: gli scatti lasciano il telefono, la serie resta come ricordo breve
  for (const v of shots) await forget(v.id);
  save({ ...get(id), acquisition: esito.data.acquisition_id, count: esito.data.count,
         said: esito.message || "" });
  return { ok: true, acquisition: esito.data.acquisition_id, said: esito.message };
}

/** Riprendi le serie chiuse che non sono entrate (al rientro della rete, alla
 *  riapertura della pagina). Una alla volta. */
export async function resume(seam) {
  for (const s of pending()) {
    if (s.closed) await close(seam, s.id);
    else await deliverShots(seam, s.id);
  }
}

/** Le serie di questo dispositivo già entrate nella stanza si dimenticano. */
export function forgetDone() {
  const all = readAll();
  for (const [id, s] of Object.entries(all.series)) if (s.acquisition) delete all.series[id];
  writeAll(all);
}

/* ── farsi vedere ────────────────────────────────────────────────────────── */

function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "text") node.textContent = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  for (const kid of kids) if (kid) node.append(kid);
  return node;
}

/** Il pannello «Nuova serie»: il nome e le US della stanza da spuntare. */
export function newPanel(host, seam, { units = [], label = (u) => u.name || u.id,
                                       onOpen = () => {}, onCancel = () => {} } = {}) {
  const t = (k, v) => seam.t(k, v);
  const scelte = new Map();
  const nome = el("input", { type: "text", class: "serie-name", "aria-label": t("serie.name"),
                             placeholder: t("serie.name.placeholder") });
  let toccato = false;
  nome.addEventListener("input", () => { toccato = true; });
  const apri = el("button", { type: "button", class: "primary serie-open", text: t("serie.open"),
                              disabled: true });
  const ripeti = () => {
    apri.disabled = scelte.size === 0;
    if (!toccato) nome.value = proposedName([...scelte.values()], t);
  };
  const lista = el("div", { class: "serie-units" }, ...units.map((u) => {
    const box = el("input", { type: "checkbox", value: u.id });
    box.addEventListener("change", () => {
      if (box.checked) scelte.set(u.id, { id: u.id, name: label(u) });
      else scelte.delete(u.id);
      ripeti();
    });
    return el("label", { class: "serie-unit" }, box, el("span", { text: label(u) }));
  }));
  apri.addEventListener("click", () => {
    const serie = open({ name: nome.value || proposedName([...scelte.values()], t),
                         subjects: [...scelte.values()] });
    onOpen(serie);
  });
  host.replaceChildren(el("div", { class: "serie-new" },
    el("h3", { text: t("serie.new") }),
    el("p", { class: "hint", text: t("serie.new.note") }),
    el("p", { class: "serie-h", text: t("serie.units") }),
    units.length ? lista : el("p", { class: "hint", text: t("serie.units.none") }),
    el("p", { class: "serie-h", text: t("serie.name") }), nome,
    el("div", { class: "row" }, apri,
       el("button", { type: "button", class: "serie-cancel", text: t("photos.cancel"),
                      onclick: () => onCancel() }))));
}

/* ── la fotocamera che resta aperta ─────────────────────────────────────── */

let overlay = null;

/** Apri la fotocamera di una serie, a tutto schermo. La vista dal vivo
 *  (`getUserMedia`) quando il browser la dà; sempre accanto, la fotocamera del
 *  telefono (`capture`), che scrive l'EXIF completo — focale compresa — e su
 *  iOS si riapre a ogni scatto. */
export async function camera(seam, id, { onClosed = () => {} } = {}) {
  const t = (k, v) => seam.t(k, v);
  if (overlay) overlay.remove();
  const serie = get(id);
  if (!serie) return null;
  const video = el("video", { class: "serie-video", autoplay: true, playsinline: true, muted: true });
  const conto = el("b", { class: "serie-count" });
  const hint = el("p", { class: "serie-hint", role: "status" });
  const said = el("p", { class: "serie-said hint", role: "status" });
  const strip = el("div", { class: "serie-strip" });
  const file = el("input", { type: "file", accept: "image/*", capture: "environment",
                             multiple: true, hidden: true });
  const scatta = el("button", { type: "button", class: "serie-shutter",
                                "aria-label": t("serie.shoot"), title: t("serie.shoot") });
  const telefono = el("button", { type: "button", class: "serie-phonecam",
                                  text: t("serie.phonecam") });
  const chiudi = el("button", { type: "button", class: "primary serie-close", text: t("serie.close") });
  const pausa = el("button", { type: "button", class: "serie-pause", text: t("serie.pause") });
  const marker = el("button", { type: "button", class: "serie-marker", text: t("serie.markers") });
  const mline = el("span", { class: "serie-mline" });
  const extra = el("div", { class: "serie-extra" });
  overlay = el("div", { class: "serie-cam", role: "dialog", "aria-label": t("serie.new") },
    el("div", { class: "serie-top" },
      el("div", {}, el("b", { class: "serie-title", text: serie.name }),
         el("span", { class: "serie-units-line",
                      text: serie.subjects.map((s) => s.name).join(", ") })),
      conto),
    el("div", { class: "serie-view" }, video),
    hint, said, strip, extra,
    el("div", { class: "serie-actions" }, telefono, scatta, chiudi),
    el("div", { class: "row serie-more" }, marker, mline, pausa),
    file);
  document.body.append(overlay);

  let stream = null;
  const urls = [];
  const ferma = () => {
    if (stream) for (const tr of stream.getTracks()) tr.stop();
    stream = null;
    for (const u of urls) URL.revokeObjectURL(u);
    urls.length = 0;
  };

  async function ridisegna() {
    const shots = await listSeries(id);
    const ora = get(id) || serie;
    conto.textContent = t(shots.length === 1 ? "serie.count.one" : "serie.count.many",
                          { n: shots.length });
    const c = coverage(shots.length);
    hint.textContent = t(c.key, { n: c.n, min: c.min || "" }) + " " + t("serie.hint.declared");
    hint.dataset.level = c.level;
    said.textContent = ora.said || "";
    mline.textContent = markersLine(ora.markers, ora.crs, t);
    for (const u of urls) URL.revokeObjectURL(u);
    urls.length = 0;
    strip.replaceChildren(...shots.slice(-8).reverse().map((v) => {
      const blob = blobOf(v);
      const url = blob ? URL.createObjectURL(blob) : "";
      if (url) urls.push(url);
      return el("span", { class: "serie-thumb" + (v.sent === "arrivato" ? " arrived" : ""),
                          title: v.name },
        url ? el("img", { src: url, alt: v.name }) : null);
    }));
  }

  async function tieni(blob, name) {
    const f = blob instanceof File ? blob : new File([blob], name, { type: blob.type || "image/jpeg" });
    try {
      await keepShot(f, id);
    } catch (err) {
      seam.show(false, t("photos.nokeep"), String(err && err.name || ""));
      return;
    }
    await ridisegna();
    void deliverShots(seam, id).then(ridisegna);
  }

  scatta.addEventListener("click", async () => {
    if (!stream || !video.videoWidth) { file.click(); return; }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const blob = await new Promise((r) => canvas.toBlob(r, "image/jpeg", 0.92));
    if (!blob) return;
    const n = (await listSeries(id)).length + 1;
    scatta.classList.add("flash");
    setTimeout(() => scatta.classList.remove("flash"), 120);
    await tieni(blob, `scatto-${String(n).padStart(3, "0")}.jpg`);
  });
  telefono.addEventListener("click", () => file.click());
  marker.addEventListener("click", () => markersPanel(extra, seam, id, { done: ridisegna }));
  file.addEventListener("change", async () => {
    const files = [...(file.files || [])];
    file.value = "";
    for (const f of files) await tieni(f, f.name || "scatto.jpg");
  });
  pausa.addEventListener("click", () => {
    ferma(); overlay.remove(); overlay = null; onClosed({ paused: true });
  });
  chiudi.addEventListener("click", async () => {
    chiudi.disabled = true;
    ferma();
    said.textContent = t("serie.closing");
    const esito = await close(seam, id);
    overlay.remove(); overlay = null;
    if (esito.ok && !esito.empty) seam.show(true, esito.said || t("serie.closed"));
    else if (!esito.ok) seam.show(false, t("serie.closed.waiting"), esito.said || "");
    onClosed(esito);
  });

  // OGNI CAMBIAMENTO della serie o dei suoi scatti (arrivato, non arrivato)
  // ridisegna la fotocamera, raccolto in un fotogramma
  let attesa = 0;
  const stacca = onChange(() => {
    if (!overlay || attesa) return;
    attesa = requestAnimationFrame(() => { attesa = 0; void ridisegna(); });
  });
  const togli = overlay.remove.bind(overlay);
  overlay.remove = () => { stacca(); togli(); };
  overlay.extra = extra;
  overlay.repaint = ridisegna;
  await ridisegna();
  try {
    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" },
                 width: { ideal: 4096 }, height: { ideal: 3072 } }, audio: false });
      video.srcObject = stream;
    }
  } catch { stream = null; }
  if (!stream) {
    video.replaceWith(el("p", { class: "hint serie-nolive", text: t("serie.nolive") }));
  }
  return overlay;
}

/* ── «Ricostruisci» (punto 5) ───────────────────────────────────────────────
 *
 * Dal telefono e dalla scrivania la stessa richiesta al nodo
 * (`POST /v1/serie/ricostruisci`), che chiama il motore del server con
 * l'acquisizione, la prima US e il modo che i marker permettono. Il lavoro si
 * segue chiedendo al nodo (`GET /v1/serie/ricostruzione/{id}`); a lavoro
 * finito il modello è nella stanza, e la riga della serie lo dice. */

export async function reconstruct(seam, acquisition) {
  try {
    return await seam.post("/v1/serie/ricostruisci", { acquisition });
  } catch (err) {
    return { ok: false, message: perche(err, (k, v) => seam.t(k, v)) };
  }
}

export async function jobOf(seam, jobId) {
  if (!seam.request || !jobId) return { status: "unreachable" };
  try {
    const answer = await seam.request(`/v1/serie/ricostruzione/${encodeURIComponent(jobId)}`, {});
    return answer.ok ? await answer.json() : { status: "unreachable" };
  } catch { return { status: "unreachable" }; }
}

export const RUNNING = ["queued", "staging", "running", "landing"];

/** La frase di un lavoro. Pura. */
export function jobLine(job, t) {
  const st = (job && job.status) || "";
  if (RUNNING.includes(st)) {
    const pct = Math.round(Number(job.progress || 0));
    return pct > 0 ? t("serie.job.running.pct", { pct }) : t("serie.job.running");
  }
  if (st === "done") return t("serie.job.done");
  if (st === "failed") return t("serie.job.failed", { why: job.error || job.detail || "" });
  if (st === "unreachable") return t("serie.job.unreachable");
  if (st === "unknown") return t("serie.job.unknown");
  return "";
}

/* ── le serie della stanza, una riga ciascuna (punto 6) ─────────────────────
 *
 * Alla scrivania e sul telefono: il nome, quanti scatti, le US, i marker, e lo
 * stato della ricostruzione — il modello se è nella stanza, altrimenti il
 * lavoro in corso (chiesto al nodo ogni pochi secondi finché la riga si vede),
 * altrimenti «Ricostruisci». Le righe vengono da `GET /v1/room/choices`
 * (`series`), che il nodo legge dal grafo (`app/serie.py`, `series_of`). */

/** La riga dei dati di una serie: «24 scatti · US 10, US 11 · 2 marker…». Pura. */
export function rowMeta(r, t) {
  const parts = [t(r.count === 1 ? "serie.count.one" : "serie.count.many", { n: r.count })];
  const us = (r.subjects || []).map((s) => s.name || s.id).join(", ");
  if (us) parts.push(us);
  if (r.markers) {
    parts.push(t("serie.markers.count", { n: r.markers, coords: r.coords || 0 }) + " · "
               + (r.crs || t("serie.markers.local")));
  }
  return parts.join(" · ");
}

/** Lo stato di una serie della stanza. Pura. */
export function rowState(r, job, t) {
  if (r.model) return t("serie.model", { name: r.model.name || r.model.id });
  if (job) return jobLine(job, t);
  return t("serie.tobuild");
}

//: ogni quanto si chiede al nodo come va il lavoro (una prova lo accorcia)
const pollMs = () => Number(globalThis.SF_SERIE_POLL_MS) || 5000;

export function paintRoomSeries(host, seam, rows, { reload = () => {}, readOnly = false } = {}) {
  const t = (k, v) => seam.t(k, v);
  if (!rows || !rows.length) { host.replaceChildren(); return; }
  const lavori = new Map(rows.filter((r) => r.job).map((r) => [r.id, r.job]));
  const righe = rows.map((r) => {
    const stato = el("span", { class: "serie-state", role: "status" });
    const bottone = el("button", { type: "button", class: "serie-build", text: t("serie.build") });
    const disegna = () => {
      const job = lavori.get(r.id);
      stato.textContent = rowState(r, job, t);
      stato.dataset.state = r.model ? "model" : (job ? job.status : "none");
      bottone.hidden = readOnly || Boolean(r.model) || Boolean(job && RUNNING.includes(job.status));
    };
    bottone.addEventListener("click", async () => {
      bottone.disabled = true;
      const esito = await reconstruct(seam, r.id);
      bottone.disabled = false;
      if (esito && esito.ok) {
        lavori.set(r.id, { job_id: esito.data.job_id, status: esito.data.status || "queued" });
        seam.show(true, esito.message || t("serie.job.running"));
        segui();
      } else {
        seam.show(false, (esito && esito.message) || t("serie.job.unreachable"));
      }
      disegna();
    });
    disegna();
    // «RITIRA» IL MODELLO DALLA RIGA (MICRO 23 dicembre 2026): accanto a
    // «Modello nella stanza», a chi il nodo dice; dopo, la riga rilegge la
    // stanza e torna a offrire «Ricostruisci». La serie resta.
    const pannello = el("div", { class: "shot-panel model-panel" });
    pannello.hidden = true;
    const ritira = (!readOnly && r.model && r.model.can_retract)
      ? el("button", { type: "button", class: "shot-retract model-retract", "data-model": r.model.id,
                       text: t("models.retract"), title: t("models.retract.title"),
                       onclick: () => askRetractModel(pannello, seam, r.model, {
                         chiudi: () => { pannello.hidden = true; pannello.replaceChildren(); },
                         fatto: () => { void reload(); } }) })
      : null;
    const row = el("div", { class: "serie-row serie-room", "data-serie": r.id },
      el("div", { class: "serie-main" },
        el("b", { text: r.name || t("serie.unnamed") }),
        el("span", { class: "serie-meta", text: rowMeta(r, t) }),
        stato, pannello),
      ritira, bottone);
    row.disegna = disegna;
    return row;
  });
  host.replaceChildren(el("h3", { class: "serie-title-room", text: t("serie.room") }),
                       el("div", { class: "serie-rows" }, ...righe));

  let timer = null;
  function segui() {
    if (timer) return;
    timer = setTimeout(async () => {
      timer = null;
      if (!host.isConnected) return;
      let finito = false;
      for (const [id, job] of lavori) {
        if (!RUNNING.includes(job.status)) continue;
        const ora = await jobOf(seam, job.job_id);
        lavori.set(id, { ...job, ...ora, job_id: job.job_id });
        if (ora.status === "done") finito = true;
      }
      for (const row of righe) row.disegna();
      if (finito) { void reload(); return; }
      if ([...lavori.values()].some((j) => RUNNING.includes(j.status))) segui();
    }, pollMs());
  }
  if ([...lavori.values()].some((j) => RUNNING.includes(j.status))) segui();
}
