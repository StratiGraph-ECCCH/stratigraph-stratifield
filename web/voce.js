/* LA VOCE IN DUE TEMPI (NIGHT 18 dicembre 2026) — la pagina da campo delle
 * tavole di Daniel Tejerina, «StratiField at the excavation» (slide 5–8 della
 * riunione T7.3 con ARC del 15 dicembre).
 *
 * Pochi elementi, bottoni grandi, usabile con le mani sporche:
 *
 *   in alto     la stanza e l'AREA (selettore)
 *   sotto       Command | Diary
 *   al centro   un solo bottone grande: Start listening (o Record, nel diario)
 *
 * IL COMANDO (tavole 1/4 e 2/4). Una voce non diventa mai un'operazione in un
 * colpo solo:
 *   1 · in ascolto: l'onda, «Listening…», la trascrizione PROVVISORIA (può
 *       ancora cambiare, non agisce su niente), Stop;
 *   2 · CONFERMA DEL TESTO: il finale in una casella che si corregge a dito,
 *       «Ho sentito: …», e «Conferma il testo»;
 *   3 · la proposta, costruita dallo strumento del nodo («SU 105 covers SU
 *       106»), e CONFERMA DELL'AZIONE: Conferma o Modifica, con un tocco;
 *   4 · l'esito («US 105 creata · Unità attiva: US 105», «Rapporto salvato ·
 *       Audio legato alla registrazione»), e il riscontro di un tocco 👍 / 👎.
 * L'UNITÀ ATTIVA resta in vista e fa da contesto alla frase dopo.
 *
 * IL DIARIO (tavole 3/4 e 4/4): Record → Stop and save (l'audio resta sul
 * telefono, in IndexedDB, finché non è al sicuro) → Send and transcribe (il
 * bucket del nodo, poi l'offline di ARC dall'indirizzo a scadenza) →
 * «Transcript ready · Draft for review», Replay ed Edit → Save revision (una
 * versione nuova, la precedente resta) → Proposals for review, a caselle,
 * Accept selected / Keep diary only.
 *
 * Questo modulo non parla al grafo e non sa il formato di ARC: chiama le rotte
 * `/v1/voce/…` e `/v1/diario/…` del nodo di StratiField, firmate da
 * `SG.request`. Il riconoscitore del browser non c'è: l'ascolto è di ARC. */

import { openDb } from "./archivi.js";

const SG = () => window.SG || {};
const $ = (id) => document.getElementById(id);
const t = (k, v) => (SG().t ? SG().t(k, v) : k);

const AREA_KEY = "stratifield:voce.area.v1";
const MODE_KEY = "stratifield:voce.mode.v1";
const ACTIVE_KEY = "stratifield:voce.active.v1";
//: il disclaimer del nodo già mostrato, per nodo e per versione del testo
const NOTICE_KEY = "stratifield:voce.notice.v1";
//: i pollici che aspettano il nodo (localStorage, come la coda del campo)
const FB_QUEUE_KEY = "stratifield:voce.riscontri.v1";
const FB_RETRY_MS = 20000;
const DB_NAME = "stratifield:voce";
const DB_STORE = "diari";

function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") node.textContent = v;
    else if (k === "class") node.className = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  for (const kid of kids) if (kid !== null && kid !== undefined && kid !== false) node.append(kid);
  return node;
}

function read(key, fallback = "") {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
}
function keep(key, value) {
  try { if (value) localStorage.setItem(key, value); else localStorage.removeItem(key); } catch { /* */ }
}
const keep_ = keep;

/** mm:ss — il tempo di una registrazione, come nella tavola 3/4. Pura. */
export function clock(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/** La lingua in cui si parla: quella della pagina se il frasario la ha
 *  (en, it), altrimenti quella dei comandi del nodo. Pura. */
export function spokenLanguage(locale, commandLanguage) {
  const base = String(locale || "").split("-")[0];
  return ["en", "it"].includes(base) ? base : (commandLanguage || "it");
}

/** «US 105» dagli argomenti di una chiamata. Pura. */
export function unitLabel(args) {
  if (!args) return "";
  if (args.number !== undefined) return `${args.kind || "US"} ${args.number}`;
  return args.unit ? `US ${args.unit}` : "";
}

/** Le parole cambiate fra due versioni, per la tavola 4/4 («SU 170 → SU 107»):
 *  a parità di parole, posizione per posizione; altrimenti niente (il testo
 *  nuovo si legge da sé). Pura. */
export function changedWords(before, after) {
  const a = String(before || "").split(/\s+/).filter(Boolean);
  const b = String(after || "").split(/\s+/).filter(Boolean);
  if (a.length !== b.length) return [];
  const out = [];
  for (let i = 0; i < a.length; i += 1) if (a[i] !== b[i]) out.push([a[i], b[i]]);
  return out;
}

/** Il primo istante di una frase nel testo, dai tempi delle parole. Pura. */
export function sentenceStart(sentence, segments) {
  const words = String(sentence || "").toLowerCase().match(/[\p{L}\p{N}']+/gu) || [];
  const said = (segments || []).map((s) => String(s.text || "").toLowerCase()
    .replace(/[^\p{L}\p{N}']/gu, ""));
  for (const w of words) {
    const at = said.indexOf(w);
    if (at >= 0) return Number(segments[at].start) || 0;
  }
  return null;
}

// ── IndexedDB: l'audio del diario resta sul telefono finché non è al sicuro ──

function db() {
  if (!window.indexedDB) return Promise.reject(new Error("no IndexedDB"));
  // col prefisso dal 23 dicembre 2026; l'audio sotto il nome di prima si porta
  // nel nuovo alla prima apertura (`archivi.js`)
  return openDb({ name: DB_NAME, old: "sg-voce", version: 1, store: DB_STORE });
}
async function dbPut(item) {
  const d = await db();
  return new Promise((resolve, reject) => {
    const tx = d.transaction(DB_STORE, "readwrite");
    tx.objectStore(DB_STORE).put(item);
    tx.oncomplete = () => resolve(item);
    tx.onerror = () => reject(tx.error);
  });
}
async function dbAll() {
  try {
    const d = await db();
    return await new Promise((resolve) => {
      const out = d.transaction(DB_STORE).objectStore(DB_STORE).getAll();
      out.onsuccess = () => resolve(out.result || []);
      out.onerror = () => resolve([]);
    });
  } catch { return []; }
}
async function dbDelete(id) {
  try {
    const d = await db();
    d.transaction(DB_STORE, "readwrite").objectStore(DB_STORE).delete(id);
  } catch { /* resta: meglio un doppione che un diario perso */ }
}

// ── il modulo ────────────────────────────────────────────────────────────────

export function mount({ host } = {}) {
  const root = host || $("voce");
  if (!root) return null;

  const s = {
    mode: read(MODE_KEY, "command") === "diary" ? "diary" : "command",
    area: read(AREA_KEY, ""),
    active: read(ACTIVE_KEY, ""),
    places: [],
    health: null,
    phase: "idle",
    partial: "",
    text: "",
    final: null,
    source: {},
    told: null,
    outcome: null,
    error: "",
    mockText: "",
    feedback: null,
    // LA CARTA DELLA VOCE (29 dicembre 2026): classe, interprete, archivio del
    // nodo e il consenso di chi parla (`GET /v1/voce/nodo`)
    vc: null,
    keepRef: "",
    heard: "",
    // I POLLICI (T7.3): ref dell'audio del comando in corso, archivio che lo
    // ha accolto, e il giudizio dato per meccanismo
    cmdRef: "",
    filing: new Set(),
    archived: {},
    fbs: {},
    back: "idle",
    // il diario
    d: { phase: "idle", started: 0, seconds: 0, blob: null, url: "", local: null,
         ref: "", version: 0, engine: "", text: "", segments: [], previous: "",
         proposals: [], chosen: new Set(), done: null, list: [], mock: "",
         error: "" },
  };
  let recorder = null;
  // il microfono di un COMANDO: solo il flusso PCM che va al nodo, niente
  // registratore — l'audio di un comando non si conserva (E.D., 28 dicembre)
  let commandMic = null;
  let pcm = null;
  let socket = null;
  let chunks = [];
  let ticker = null;
  let audio = null;

  const voice = () => (s.health && s.health.voice) || {};
  const stream = () => voice().stream || {};
  const offline = () => voice().offline || {};
  const language = () => spokenLanguage(SG().locale, s.health && s.health.command_language);
  const room = () => ((SG().where && SG().where()) || {}).room || "";

  async function json(path, body, method = "POST") {
    const init = { method, headers: { "Content-Type": "application/json" } };
    if (body !== undefined) init.body = JSON.stringify(body);
    const res = await SG().request(path, method === "GET" ? {} : init);
    let told = {};
    try { told = await res.json(); } catch { /* */ }
    if (!res.ok) {
      const why = (told && (told.detail || told.message)) || `HTTP ${res.status}`;
      throw new Error(typeof why === "string" ? why : JSON.stringify(why));
    }
    return told;
  }

  async function warm() {
    try {
      const res = await fetch(`${SG().node || "."}/health`);
      s.health = await res.json();
    } catch { s.health = s.health || null; }
    await readCard();
    try {
      const res = await SG().request("/v1/room/places", {});
      if (res.ok) s.places = ((await res.json()).places || []);
    } catch { /* senza rete: l'area si scrive */ }
    paint();
  }

  // ── l'archivio degli audio del nodo (29 dicembre 2026) ──────────────────
  // Il disclaimer è il TESTO DEL NODO, mai uno di StratiField; il consenso sta
  // sul nodo, per persona; l'audio di un comando ci va con il suo esito, e
  // solo se la carta annuncia l'archivio. Senza archivio: copie volanti.

  async function readCard() {
    if (!room()) { s.vc = null; return; }
    try { s.vc = await json(`/v1/voce/nodo?language=${encodeURIComponent(language())}`,
                            undefined, "GET"); }
    catch { s.vc = null; }
  }

  const archive = () => (s.vc && s.vc.archive) || null;
  const noticeKey = () => `${NOTICE_KEY}:${((SG().where && SG().where()) || {}).server || ""}`;
  /** Si trattiene solo con l'archivio annunciato e il consenso letto e dato. */
  const keeps = () => Boolean(archive() && s.vc.consent && s.vc.consent.consent);
  const noticeSeen = () => {
    const a = archive();
    return !a || read(noticeKey(), "") === (a.disclaimer.version || "seen");
  };

  async function setConsent(given) {
    try {
      s.vc.consent = await json("/v1/voce/consenso", { consent: given }, "PUT");
    } catch (e) { s.error = String(e.message || e); }
    paint();
  }

  function showNotice(back) {
    s.back = back || "idle";
    s.phase = "notice";
    paint();
  }

  async function noticeDone(keep) {
    const a = archive();
    keep_(noticeKey(), (a && a.disclaimer.version) || "seen");
    if (!keep && s.vc.consent && s.vc.consent.consent) await setConsent(false);
    s.phase = s.back;
    if (s.back === "listen") { s.phase = "idle"; void startListening(); return; }
    paint();
  }

  function noticeView() {
    const a = archive() || { disclaimer: {} };
    const d = a.disclaimer || {};
    const box = el("div", { class: "voce-card voce-disclaimer", id: "voce-disclaimer",
                            role: "dialog", "aria-labelledby": "voce-disclaimer-title" },
      el("h3", { id: "voce-disclaimer-title", text: t("v.disclaimer_title") }));
    if (d.text) box.append(el("div", { class: "voce-disclaimer-text", text: d.text }));
    if (d.url) box.append(el("p", {}, el("a", { href: d.url, target: "_blank", rel: "noopener",
                                                 text: t("v.disclaimer_link") })));
    const changeable = s.vc && s.vc.consent && s.vc.consent.changeable;
    box.append(el("button", { type: "button", class: "primary voce-big", id: "voce-notice-ok",
                              text: s.back === "listen" ? t("v.disclaimer_ok") : t("v.disclaimer_back"),
                              onclick: () => void noticeDone(true) }));
    if (changeable && s.vc.consent.consent) {
      box.append(el("button", { type: "button", class: "linkish", id: "voce-notice-no",
                                text: t("v.disclaimer_no"), onclick: () => void noticeDone(false) }));
    }
    return box;
  }

  function settingsLine() {
    if (!archive() || s.mode !== "command") return null;
    const c = (s.vc && s.vc.consent) || {};
    const box = el("details", { class: "voce-settings", id: "voce-settings" },
      el("summary", { text: t("v.settings") }));
    if (c.unknown) box.append(el("p", { class: "hint", text: t("v.consent_unknown") }));
    else if (!c.changeable) box.append(el("p", { class: "hint", text: t("v.consent_fixed") }));
    else {
      box.append(el("label", {},
        el("input", { type: "checkbox", id: "voce-consent", checked: Boolean(c.consent),
                      onchange: (e) => void setConsent(e.target.checked) }),
        el("span", { text: t("v.consent") })));
    }
    box.append(el("button", { type: "button", class: "linkish", id: "voce-notice",
                              text: t("v.notice"), onclick: () => showNotice(s.phase) }));
    return box;
  }

  function keptSign() {
    return s.keepRef ? el("p", { class: "voce-kept", id: "voce-kept", text: t("v.kept") }) : null;
  }

  /** L'esito di un comando all'archivio del nodo, una volta sola. Un errore
   *  non tocca il comando: l'audio, se non va, sparisce. */
  function fileCommand(outcome, proposals = []) {
    const ref = s.keepRef;
    if (!ref) return;
    s.keepRef = "";
    s.filing.add(ref);
    const told = s.told || {};
    json("/v1/voce/archivio", { ref, outcome, heard: s.heard, text: s.text,
                                phrase: told.phrase || "", path: told.path || "",
                                interpreter: told.interpreter || "",
                                proposals: proposals.map((p) => p.id) })
      .then((r) => { if (r && r.kept && r.id) s.archived[ref] = r.id; })
      .catch(() => { /* il comando resta com'era */ })
      .finally(() => { s.filing.delete(ref); settleFeedback(ref); });
  }

  // ── l'intestazione: stanza, area, Command | Diary ─────────────────────────

  function header() {
    const names = s.places.map((p) => String(p.name || p.label || p.id || "")).filter(Boolean);
    const pick = el("select", { id: "voce-area", class: "voce-area",
                                "aria-label": t("v.area") });
    pick.append(el("option", { value: "", text: t("v.area_any") }));
    for (const name of names) {
      const letter = (name.match(/\b(?:area|settore|sector)\s+(\S+)/i) || [])[1] || name;
      pick.append(el("option", { value: letter, text: name, selected: s.area === letter }));
    }
    if (s.area && !names.some((n) => n.endsWith(` ${s.area}`) || n === s.area)) {
      pick.append(el("option", { value: s.area, text: `${t("v.area")} ${s.area}`, selected: true }));
    }
    pick.append(el("option", { value: "\u0000other", text: "…" }));
    pick.addEventListener("change", () => {
      let v = pick.value;
      if (v === "\u0000other") v = (window.prompt(t("v.area")) || "").trim();
      s.area = v;
      keep(AREA_KEY, v);
      paint();
    });
    const tab = (mode, label) => el("button", {
      type: "button", class: "voce-tab", "data-vmode": mode,
      "aria-pressed": String(s.mode === mode), text: label,
      onclick: () => { s.mode = mode; keep(MODE_KEY, mode); paint();
                       if (mode === "diary") void listDiaries(); },
    });
    return el("div", { class: "voce-head" },
      el("div", { class: "voce-where" },
        el("span", { class: "voce-room", text: room() || "—" }), pick),
      el("div", { class: "voce-switch", role: "group" },
        tab("command", t("v.command")), tab("diary", t("v.diary"))));
  }

  function activeLine() {
    return el("div", { class: "voce-active", id: "voce-active" },
      s.active ? t("v.active", { unit: s.active }) : t("v.no_active"),
      s.active ? el("button", { type: "button", class: "linkish", text: "×",
                                "aria-label": t("v.no_active"),
                                onclick: () => { s.active = ""; keep(ACTIVE_KEY, ""); paint(); } })
        : null);
  }

  /** QUALE MOTORE È FINTO, in arancione (E.D., 28 dicembre 2026): ogni motore
   *  ha il suo interruttore, e sul Mac l'assetto atteso è lo streaming vero e
   *  l'offline finto. Niente riga quando sono veri entrambi. */
  function fakeLine() {
    const st = stream(); const off = offline();
    const fakeStream = st.available && st.mock;
    const fakeOffline = off.available && off.mock;
    if (!fakeStream && !fakeOffline) return null;
    const text = fakeStream && fakeOffline ? t("v.fakes_both")
      : t("v.fakes", { which: t(fakeStream ? "v.fake_stream" : "v.fake_offline") });
    return el("p", { class: "voce-fake", id: "voce-fake",
                     "data-stream": fakeStream ? "fake" : "real",
                     "data-offline": fakeOffline ? "fake" : "real", text });
  }

  function mockBox(value, onInput, key = "v.mock") {
    return el("div", { class: "voce-mock" },
      el("p", { class: "hint", text: t(key) }),
      el("label", {}, el("span", { text: t("v.mock_text") }),
        el("input", { type: "text", id: "voce-mock-text", value,
                      oninput: (e) => onInput(e.target.value) })));
  }

  // ── IL COMANDO ────────────────────────────────────────────────────────────

  async function startListening() {
    if (!room()) { s.error = t("v.no_room"); paint(); return; }
    fileCommand("cancelled");
    await readCard();            // the node's card, believed a minute by the node
    void drainFeedback();
    // AL PRIMO USO, IL DISCLAIMER DEL NODO (se la carta annuncia l'archivio)
    if (!noticeSeen()) { showNotice("listen"); return; }
    s.heard = "";
    s.error = ""; s.partial = ""; s.final = null; s.told = null; s.outcome = null;
    s.feedback = null; s.source = {};
    s.fbs = {}; s.cmdRef = "";
    s.phase = "listening";
    paint();
    const base = String(SG().node || location.href.replace(/[^/]*$/, ""))
      .replace(/^http/, "ws").replace(/\/+$/, "");
    try { await (SG().freshToken ? SG().freshToken() : null); } catch { /* */ }
    // IL MICROFONO PRIMA DEL FILO: il primo messaggio dice a che frequenza
    // il telefono registra. La pagina manda quello che il microfono dà (PCM16
    // alla sua frequenza); il formato del motore lo sa il nodo.
    let mic = null;
    try { mic = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { mic = null; /* il finto rende comunque la sua frase */ }
    if (s.phase !== "listening") { if (mic) mic.getTracks().forEach((tr) => tr.stop()); return; }
    if (mic) {
      try { pcm = await pcmCapture(mic); } catch { pcm = null; }
    }
    const waiting = [];
    const sendAudio = (buf) => {
      if (socket && socket.readyState === 1) { try { socket.send(buf); } catch { /* */ } }
      else waiting.push(buf);
    };
    socket = new WebSocket(`${base}/v1/voce/ascolto`);
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      const where = (SG().where && SG().where()) || {};
      socket.send(JSON.stringify({ token: SG().token || "", language: language(),
                                   mock_text: s.mockText || "", room: where.room || "",
                                   server: where.server || "",
                                   keep: keeps(),
                                   audio: pcm ? { encoding: "pcm16", rate: pcm.rate, channels: 1 }
                                              : undefined }));
      while (waiting.length) socket.send(waiting.shift());
      if (s.phase === "stopping") socket.send(JSON.stringify({ stop: true }));
    };
    socket.onmessage = (e) => {
      let m = {};
      try { m = JSON.parse(e.data); } catch { return; }
      if (m.type === "keeping") { s.keepRef = m.ref || ""; s.cmdRef = s.keepRef; paint(); }
      else if (m.type === "partial") { s.partial = m.text || ""; paintLive(); }
      else if (m.type === "final") {
        s.final = m;
        s.partial = m.text || "";
        paintLive();
        if (s.phase === "stopping") toText();
      } else if (m.type === "error") {
        s.error = m.message || ""; stopMic(); s.phase = "idle"; paint();
      }
    };
    socket.onclose = () => { if (s.phase === "stopping") toText(); };
    if (pcm) pcm.onaudio = sendAudio;
    // L'AUDIO DI UN COMANDO NON SI CONSERVA (E.D., 28 dicembre 2026): vive in
    // memoria il tempo di sentirlo e di confermarlo. Niente registratore,
    // niente file, niente bucket: restano il testo confermato e la proposta.
    commandMic = mic;
  }

  /** PCM16 dal microfono, alla frequenza del contesto audio del telefono, a
   *  pezzi di ~100 ms. Un AudioWorklet da un Blob: niente file in più. */
  async function pcmCapture(mic) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    const ctx = new Ctx();
    const code = `class P extends AudioWorkletProcessor {
      constructor() { super(); this.b = []; this.n = 0; }
      process(inputs) {
        const ch = inputs[0] && inputs[0][0];
        if (ch) { this.b.push(new Float32Array(ch)); this.n += ch.length; }
        if (this.n >= sampleRate / 10) {
          const out = new Int16Array(this.n); let o = 0;
          for (const f of this.b) for (let i = 0; i < f.length; i++) {
            const v = Math.max(-1, Math.min(1, f[i])); out[o++] = v < 0 ? v * 32768 : v * 32767;
          }
          this.port.postMessage(out.buffer, [out.buffer]); this.b = []; this.n = 0;
        }
        return true;
      }
    }
    registerProcessor("sg-pcm", P);`;
    const url = URL.createObjectURL(new Blob([code], { type: "application/javascript" }));
    try { await ctx.audioWorklet.addModule(url); } finally { URL.revokeObjectURL(url); }
    const source = ctx.createMediaStreamSource(mic);
    const node = new AudioWorkletNode(ctx, "sg-pcm");
    const capture = { rate: ctx.sampleRate, onaudio: null,
                      stop: () => { try { source.disconnect(); node.disconnect(); ctx.close(); } catch { /* */ } } };
    node.port.onmessage = (e) => { if (capture.onaudio) capture.onaudio(e.data); };
    source.connect(node);
    return capture;
  }

  function stopMic() {
    if (pcm) { pcm.stop(); pcm = null; }
    if (commandMic) { commandMic.getTracks().forEach((track) => track.stop()); commandMic = null; }
  }

  function stopListening() {
    stopMic();
    s.phase = "stopping";
    paint();
    try { if (socket && socket.readyState === 1) socket.send(JSON.stringify({ stop: true })); } catch { /* */ }
    if (s.final) toText();
    // un motore vero su CPU risponde in 3–10 s (misure del 28 dicembre): il
    // testo arriva col finale; questo è solo il paracadute
    else setTimeout(() => { if (s.phase === "stopping") toText(); }, 45000);
  }

  function toText() {
    if (s.phase !== "stopping") return;
    s.text = (s.final && s.final.text) || s.partial || "";
    s.heard = s.text;
    s.source = { transcript_version: "final",
                 engine: (s.final && s.final.engine) || stream().engine || "" };
    s.phase = "text";
    try { if (socket) socket.close(); } catch { /* */ }
    socket = null;
    paint();
  }

  async function confirmText() {
    const box = $("voce-text");
    s.text = (box ? box.value : s.text).trim();
    if (!s.text) return;
    s.phase = "proposing"; s.error = "";
    paint();
    try {
      s.told = await json("/v1/voce/proponi", { text: s.text, language: language(),
                                               active: (s.active.match(/\d+/) || [""])[0],
                                               area: s.area, source: s.source });
      s.phase = "proposal";
    } catch (e) {
      s.error = String(e.message || e); s.phase = "text";
    }
    paint();
  }

  async function confirmAction() {
    const props = (s.told && s.told.proposals) || [];
    s.phase = "confirming"; paint();
    const done = [];
    try {
      for (const p of props) {
        await json(`/v1/voce/proposte/${encodeURIComponent(p.id)}`,
                   { action: "confirm", gesture: "touch" });
        done.push(p);
        if (p.tool === "create_unit") {
          s.active = unitLabel(p.arguments);
          keep(ACTIVE_KEY, s.active);
        }
      }
      s.outcome = { ok: true, done };
    } catch (e) {
      s.outcome = { ok: false, done, error: String(e.message || e) };
    }
    // L'ESITO: confermato com'era sentito, confermato dopo una correzione, o
    // niente confermato
    fileCommand(!done.length ? "cancelled"
      : (s.text.trim() !== String(s.heard || "").trim() ? "corrected" : "confirmed"), done);
    s.phase = "done";
    s.feedback = { phrase: s.told.phrase || "", path: s.told.path || "", text: s.text,
                   sent: false };
    paint();
  }

  async function editAction() {
    // MODIFICA: la proposta non resta ad aspettare — si scarta, e il testo
    // torna nella casella
    for (const p of (s.told && s.told.proposals) || []) {
      try { await json(`/v1/voce/proposte/${encodeURIComponent(p.id)}`, { action: "discard" }); }
      catch { /* scade da sola in sette giorni */ }
    }
    s.feedback = { phrase: (s.told && s.told.phrase) || "", path: (s.told && s.told.path) || "",
                   text: s.text, sent: false };
    s.told = null;
    s.phase = "text";
    paint();
  }

  async function sendFeedback(worked) {
    if (!s.feedback || s.feedback.sent) return;
    const note = ($("voce-note") || {}).value || "";
    try {
      await json("/v1/voce/riscontro", { phrase_id: s.feedback.phrase, path: s.feedback.path,
                                        worked, note, text: s.feedback.text });
      s.feedback.sent = true;
    } catch (e) { s.feedback.error = String(e.message || e); }
    paint();
  }

  function feedbackRow() {
    if (!s.feedback) return null;
    if (s.feedback.sent) return el("p", { class: "hint voce-thanks", text: t("v.thanks") });
    return el("div", { class: "voce-feedback" },
      el("span", { text: t("v.worked") }),
      el("button", { type: "button", class: "voce-thumb", "data-thumb": "up", text: "👍",
                     onclick: () => sendFeedback(true) }),
      el("button", { type: "button", class: "voce-thumb", "data-thumb": "down", text: "👎",
                     onclick: () => sendFeedback(false) }),
      el("input", { type: "text", id: "voce-note", placeholder: t("v.note") }));
  }

  // ── I POLLICI (T7.3, docs/AI-FEEDBACK.md del server) ─────────────────────
  // Due giudizi distinti: sulle parole sentite (`voice.transcription`) e
  // sull'azione capita (`voice.understand`). Un tocco, senza fermare il
  // flusso: non sostituiscono né bloccano la conferma. Compaiono solo se la
  // carta del nodo elenca il meccanismo. Senza rete il riscontro aspetta in
  // coda (localStorage) e parte quando il nodo risponde.

  const fbCard = () => (s.vc && s.vc.ai_feedback) || null;
  const fbOn = (mech) => Boolean(fbCard() && (fbCard().mechanisms || []).includes(mech));

  function qLoad() {
    try { const q = JSON.parse(read(FB_QUEUE_KEY, "[]")); return Array.isArray(q) ? q : []; }
    catch { return []; }
  }
  function qSave(q) { keep(FB_QUEUE_KEY, q.length ? JSON.stringify(q) : ""); }

  let draining = false;
  let retry = null;
  const sentIds = {};

  function armRetry() {
    const more = qLoad().length > 0;
    if (more && !retry) retry = setInterval(() => void drainFeedback(), FB_RETRY_MS);
    if (!more && retry) { clearInterval(retry); retry = null; }
  }

  /** Lo manda, una alla volta, in ordine. 502/rete: si ferma e riprova. 409:
   *  il nodo non raccoglie più (i pollici spariscono). Altro 4xx: non
   *  partirà mai, si lascia cadere. */
  async function drainFeedback() {
    if (draining) return;
    draining = true;
    try {
      for (;;) {
        const q = qLoad();
        const at = q.findIndex((it) => !(it.after && s.filing.has(it.after))
                                      && (!it.room || it.room === room()));
        if (at < 0) break;
        const it = q[at];
        const rev = it.rev || 0;
        let status = 0; let told = {};
        try {
          const post = it.op !== "patch";
          const init = { method: post ? "POST" : "PATCH",
                         headers: { "Content-Type": "application/json" },
                         body: JSON.stringify(post
                           ? { mechanism: it.mechanism, verdict: it.verdict, comment: it.comment || "",
                               ref: it.ref || {}, language: it.language || "", engine: it.engine || "" }
                           : { verdict: it.verdict, comment: it.comment }) };
          const res = await SG().request(post ? "/v1/voce/riscontro-ai"
                                              : `/v1/voce/riscontro-ai/${encodeURIComponent(it.id)}`, init);
          status = res.status;
          try { told = await res.json(); } catch { /* */ }
        } catch { status = 0; }
        if (status === 0 || status >= 500) break;               // riprova più tardi
        const now = qLoad();
        const here = now.findIndex((x) => x.key === it.key && x.op === it.op);
        if (here < 0) continue;
        if (status === 409) {
          now.splice(0, now.length, ...now.filter((x) => x.mechanism !== it.mechanism));
          qSave(now);
          if (s.vc) s.vc.ai_feedback = null;
          paint();
          continue;
        }
        if (status >= 400) { now.splice(here, 1); qSave(now); continue; }
        if (it.op !== "patch") {
          sentIds[it.key] = (told && told.id) || "";
          if ((now[here].rev || 0) !== rev && sentIds[it.key]) {
            now[here] = { key: it.key, op: "patch", id: sentIds[it.key], mechanism: it.mechanism,
                          verdict: now[here].verdict, comment: now[here].comment || "" };
          } else now.splice(here, 1);
        } else now.splice(here, 1);
        qSave(now);
      }
    } finally { draining = false; armRetry(); }
  }

  function queueFeedback(mech, patch) {
    const f = s.fbs[mech] || (s.fbs[mech] = { key: `fb${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
                                             verdict: "", comment: "", open: false });
    Object.assign(f, patch);
    const q = qLoad();
    const at = q.findIndex((x) => x.key === f.key);
    if (at >= 0) {
      q[at] = { ...q[at], verdict: f.verdict, comment: f.comment, rev: (q[at].rev || 0) + 1 };
    } else if (sentIds[f.key]) {
      q.push({ key: f.key, op: "patch", id: sentIds[f.key], mechanism: mech,
               verdict: f.verdict, comment: f.comment });
    } else {
      const told = s.told || {};
      const ref = { text: mech === "voice.transcription" ? s.heard : s.text };
      if (mech === "voice.understand") {
        if (told.proposals && told.proposals.length) ref.proposals = told.proposals.map((p) => p.id);
        if (told.phrase) ref.phrase = told.phrase;
        if (told.path) ref.path = told.path;
        if (told.path === "llm" && told.call_ref) ref.call = told.call_ref;
      }
      const cmd = s.cmdRef;
      if (cmd && s.archived[cmd]) ref.archive = s.archived[cmd];
      q.push({ key: f.key, op: "post", mechanism: mech, verdict: f.verdict, comment: f.comment,
               ref, language: language(), engine: (s.source && s.source.engine) || "",
               room: room(), rev: 0,
               ...(cmd && !s.archived[cmd] && (cmd === s.keepRef || s.filing.has(cmd)) ? { after: cmd } : {}) });
    }
    qSave(q);
    armRetry();
    paint();
    void drainFeedback();
  }

  /** L'audio è stato archiviato (o no): i pollici che lo aspettavano ora
   *  portano il suo id, e partono. */
  function settleFeedback(ref) {
    const q = qLoad();
    for (const it of q) {
      if (it.after !== ref) continue;
      delete it.after;
      if (s.archived[ref] && it.ref) it.ref.archive = s.archived[ref];
    }
    qSave(q);
    void drainFeedback();
  }

  /** Un giudizio: 👍 / 👎 in un tocco, e un commento solo se la persona lo
   *  vuole. */
  function thumbs(mech) {
    if (!fbOn(mech)) return null;
    // le parole sentite si giudicano solo se ci sono: un testo scritto a mano no
    if (mech === "voice.transcription" && !s.heard) return null;
    const f = s.fbs[mech] || { verdict: "", comment: "", open: false };
    const max = (fbCard() && fbCard().comment_max) || 2000;
    const box = el("div", { class: "voce-feedback voce-ai", "data-mech": mech,
                            "data-verdict": f.verdict || "" },
      el("span", { text: t(mech === "voice.transcription" ? "v.fb_heard" : "v.fb_understood") }),
      ...["up", "down"].map((v) => el("button", {
        type: "button", class: "voce-thumb", "data-thumb": v, "aria-pressed": String(f.verdict === v),
        "aria-label": t(v === "up" ? "v.fb_up" : "v.fb_down"), text: v === "up" ? "👍" : "👎",
        onclick: () => queueFeedback(mech, { verdict: v, open: f.open || false }) })));
    if (f.verdict) {
      if (!f.open) {
        box.append(el("button", { type: "button", class: "linkish voce-comment-open",
                                  text: f.comment ? t("v.fb_comment_edit") : t("v.fb_comment"),
                                  onclick: () => { s.fbs[mech].open = true; paint(); } }));
      } else {
        const field = el("input", { type: "text", class: "voce-comment", maxlength: String(max),
                                    placeholder: t("v.fb_comment_ph"), lang: language(),
                                    enterkeyhint: "send", value: f.comment || "" });
        const send = () => queueFeedback(mech, { comment: field.value.trim(), open: false });
        field.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); send(); } });
        box.append(field, el("button", { type: "button", class: "voce-comment-send",
                                         text: t("v.fb_comment_send"), onclick: send }),
                   el("p", { class: "hint voce-fb-privacy", text: t("v.fb_privacy") }));
      }
      const waiting = qLoad().some((x) => x.key === f.key);
      box.append(el("p", { class: "hint voce-thanks",
                           text: t(waiting ? "v.fb_waiting" : "v.fb_thanks") }));
    }
    return box;
  }

  /** Dove il nodo raccoglie i pollici, i due giudizi; dove no, il riscontro di
   *  un tocco al frasario di prima. */
  function commandFeedback(which) {
    const mine = which.filter((m) => fbOn(m)).map((m) => thumbs(m));
    if (mine.length) return el("div", { class: "voce-ai-all" }, ...mine);
    return which.includes("voice.understand") ? feedbackRow() : null;
  }

  function paintLive() {
    const live = $("voce-live");
    if (live) live.textContent = s.partial || "…";
  }

  function commandView() {
    const out = [];
    const st = stream();
    if (s.phase === "idle") {
      if (st.mock) out.push(mockBox(s.mockText, (v) => { s.mockText = v; }));
      out.push(el("button", { type: "button", class: "primary voce-big", id: "voce-start",
                              disabled: !st.available, text: t("v.start"),
                              onclick: () => void startListening() }));
      if (!st.available) out.push(el("p", { class: "hint", text: t("v.no_stream") }));
      out.push(el("button", { type: "button", class: "linkish", id: "voce-write",
                              text: t("v.write"),
                              onclick: () => { fileCommand("cancelled"); s.text = ""; s.heard = "";
                                               s.source = {}; s.phase = "text"; paint(); } }));
    } else if (s.phase === "listening" || s.phase === "stopping") {
      out.push(el("div", { class: "voce-listening" },
        el("span", { class: "voce-wave", "aria-hidden": "true" },
          ...Array.from({ length: 7 }, () => el("i"))),
        el("span", { text: s.phase === "stopping" ? t("v.transcribing") : t("v.listening") })));
      out.push(el("div", { class: "voce-live", id: "voce-live", text: s.partial || "…" }));
      out.push(el("p", { class: "hint voce-provisional", text: t("v.provisional") }));
      out.push(keptSign());
      out.push(el("button", { type: "button", class: "voce-big voce-stop", id: "voce-stop",
                              disabled: s.phase === "stopping", text: t("v.stop"),
                              onclick: () => stopListening() }));
    } else if (s.phase === "text" || s.phase === "proposing") {
      out.push(el("label", { class: "voce-heard", for: "voce-text", text: t("v.heard") }));
      const box = el("textarea", { id: "voce-text", class: "voce-text", rows: "3",
                                   lang: language() });
      box.value = s.text;
      out.push(box);
      out.push(el("p", { class: "hint", text: t("v.heard_hint") }));
      out.push(el("button", { type: "button", class: "primary voce-big", id: "voce-confirm-text",
                              disabled: s.phase === "proposing",
                              text: s.phase === "proposing" ? t("v.proposing") : t("v.confirm_text"),
                              onclick: () => void confirmText() }));
      out.push(keptSign());
      out.push(commandFeedback(["voice.transcription"]) || feedbackRow());
      out.push(el("button", { type: "button", class: "linkish", id: "voce-again", text: t("v.again"),
                              onclick: () => { fileCommand("cancelled"); s.phase = "idle"; paint(); } }));
    } else if (s.phase === "proposal" || s.phase === "confirming") {
      out.push(proposalView());
      out.push(keptSign());
    } else if (s.phase === "done") {
      out.push(outcomeView());
    } else if (s.phase === "notice") {
      out.push(noticeView());
    }
    return out;
  }

  function proposalView() {
    const told = s.told || {};
    const props = told.proposals || [];
    const card = el("div", { class: "voce-card", id: "voce-proposal" },
      el("h3", { text: t("v.review") }));
    for (const p of props) {
      card.append(el("div", { class: "voce-readback", "data-tool": p.tool, text: p.readback }));
      if (p.risk === "delicate") card.append(el("p", { class: "hint voce-delicate", text: t("v.delicate") }));
      if (p.uncertain) card.append(el("p", { class: "hint voce-uncertain", text: t("v.uncertain") }));
    }
    for (const a of told.answers || []) {
      card.append(el("div", { class: "voce-readback voce-answer", text: a.readback }));
    }
    for (const h of told.held || []) {
      card.append(el("p", { class: "hint", text: t("v.not_written",
        { what: `${h.unit} ${h.relation} ${h.other}`.trim() }) }));
    }
    for (const r of told.refused || []) {
      card.append(el("p", { class: "hint voce-refused", text: t("v.refused", { why: r.message }) }));
    }
    const via = told.path === "llm"
      ? t("v.via_llm", { model: (told.answered_by && told.answered_by.id) || "?" })
      : t("v.via_rules", { phrase: told.phrase || "—" });
    card.append(el("p", { class: "hint voce-via", text: via }));
    if (props.length) {
      card.append(el("button", { type: "button", class: "primary voce-big voce-yes",
                                 id: "voce-confirm", disabled: s.phase === "confirming",
                                 text: t("v.confirm"), onclick: () => void confirmAction() }));
    } else if (!(told.answers || []).length) {
      card.append(el("p", { class: "hint", text: t("v.nothing") }));
    }
    card.append(el("button", { type: "button", class: "voce-big voce-edit", id: "voce-edit",
                               text: t("v.edit"), onclick: () => void editAction() }));
    card.append(thumbs("voice.understand"));
    return card;
  }

  function outcomeView() {
    const o = s.outcome || {};
    const box = el("div", { class: `voce-card voce-outcome ${o.ok ? "ok" : "ko"}`, id: "voce-outcome" });
    for (const p of o.done || []) {
      const title = p.tool === "create_unit" ? t("v.created", { unit: unitLabel(p.arguments) })
        : (p.tool === "add_relation" ? t("v.rel_saved") : t("v.saved"));
      box.append(el("div", { class: "voce-done" }, el("b", { text: "✓ " + title })));
      if (p.tool !== "create_unit") box.append(el("div", { class: "voce-readback", text: p.readback }));
    }
    if (o.error) box.append(el("p", { class: "hint voce-refused", text: t("v.refused", { why: o.error }) }));
    box.append(commandFeedback(["voice.transcription", "voice.understand"]));
    box.append(el("button", { type: "button", class: "primary voce-big", id: "voce-next",
                              text: t("v.next"),
                              onclick: () => { s.phase = "idle"; s.feedback = null; paint(); } }));
    return box;
  }

  // ── IL DIARIO ─────────────────────────────────────────────────────────────

  async function listDiaries() {
    if (!room()) return;
    try {
      const told = await json("/v1/diario", undefined, "GET");
      s.d.list = told.diaries || [];
    } catch { s.d.list = []; }
    s.d.local = (await dbAll()).filter((x) => x.room === room());
    paint();
  }

  async function record() {
    if (!room()) { s.d.error = t("v.no_room"); paint(); return; }
    s.d = { ...s.d, phase: "recording", started: Date.now(), seconds: 0, error: "",
            done: null, proposals: [], text: "", ref: "" };
    chunks = [];
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
      recorder = new MediaRecorder(mic);
      recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
      recorder.onstop = () => mic.getTracks().forEach((track) => track.stop());
      recorder.start(1000);
    } catch { recorder = null; }
    ticker = setInterval(() => {
      s.d.seconds = (Date.now() - s.d.started) / 1000;
      const c = $("voce-clock");
      if (c) c.textContent = clock(s.d.seconds);
    }, 500);
    paint();
  }

  async function stopAndSave() {
    clearInterval(ticker);
    s.d.seconds = (Date.now() - s.d.started) / 1000;
    const stopped = new Promise((resolve) => {
      if (!recorder || recorder.state === "inactive") { resolve(); return; }
      recorder.addEventListener("stop", () => resolve(), { once: true });
      recorder.stop();
    });
    await stopped;
    const type = (chunks[0] && chunks[0].type) || "audio/webm";
    // senza microfono (un banco, un desktop): un secondo di silenzio vero,
    // perché il nodo deposita SOLO ciò che suona (`tools.is_recording`)
    const blob = chunks.length ? new Blob(chunks, { type }) : silentWav(1);
    const item = { id: `d${Date.now()}`, room: room(), area: s.area, at: new Date(s.d.started).toISOString(),
                   seconds: s.d.seconds, blob };
    try { await dbPut(item); } catch { /* resta in memoria: si dice */ }
    s.d.blob = blob;
    s.d.url = URL.createObjectURL(blob);
    s.d.item = item;
    s.d.phase = "saved";
    paint();
  }

  // ── the wait for the offline engine ────────────────────────────────────
  // The first diary on a new node makes ARC download ~3.5 GB of models before
  // it transcribes, and ARC says nothing meanwhile (the job is only
  // IN_PROGRESS). So the page counts the seconds from the start, and after
  // FIRST_MODEL_AFTER it says why it may take minutes, instead of looking stuck.
  const FIRST_MODEL_AFTER = 10;   // seconds; a usual diary is done in ~25 s
  let waiter = null;

  function waitLine() {
    const secs = Math.floor((Date.now() - (s.d.since || Date.now())) / 1000);
    const line = $("voce-wait");
    if (!line) return;
    line.querySelector(".voce-wait-clock").textContent = t("d.waited", { s: secs });
    line.querySelector(".voce-first-model").hidden = secs < FIRST_MODEL_AFTER;
  }

  function startWaiting() {
    s.d.since = Date.now();
    clearInterval(waiter);
    waiter = setInterval(waitLine, 1000);
  }

  function stopWaiting() {
    clearInterval(waiter);
    waiter = null;
    s.d.since = 0;
  }

  function waitBox() {
    const box = el("div", { class: "hint voce-wait", id: "voce-wait", role: "status",
                            "aria-live": "polite" },
      el("span", { class: "voce-wait-clock", text: t("d.waited", { s: 0 }) }),
      el("p", { class: "voce-first-model", hidden: true, text: t("d.first_model") }));
    setTimeout(waitLine, 0);
    return box;
  }

  async function sendAndTranscribe() {
    const item = s.d.item;
    if (!item) return;
    s.d.phase = "sending"; s.d.error = ""; paint();
    try {
      const form = new FormData();
      form.append("audio", item.blob, item.blob.type.includes("wav") ? "diary.wav" : "diary.webm");
      form.append("mode", "diary");
      form.append("recorded_at", item.at);
      form.append("duration_seconds", String(item.seconds));
      const res = await SG().request("/v1/voce/registrazione", { method: "POST", body: form });
      const told = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(told.detail || `HTTP ${res.status}`);
      s.d.ref = told.ref;
      s.d.phase = "transcribing"; startWaiting(); paint();
      const tr = await json(`/v1/diario/${encodeURIComponent(s.d.ref)}/trascrivi`,
                            { language: language(), mock_text: s.d.mock || "" })
        .finally(stopWaiting);
      s.d.text = tr.text || ""; s.d.segments = tr.segments || [];
      s.d.version = tr.version || 1; s.d.engine = tr.engine || "";
      s.d.previous = s.d.text;
      s.d.phase = "draft";
      // AL SICURO SUL NODO: ora, e non prima, il telefono può lasciarlo andare
      await dbDelete(item.id);
    } catch (e) {
      s.d.error = String(e.message || e);
      s.d.phase = s.d.ref ? "saved" : "saved";
    }
    paint();
  }

  function replay(from) {
    if (!s.d.url) return;
    if (!audio) audio = new Audio();
    if (audio.src !== s.d.url) audio.src = s.d.url;
    try { audio.currentTime = from || 0; } catch { /* */ }
    void audio.play().catch(() => {});
  }

  async function saveRevision() {
    const box = $("voce-diary-text");
    const text = (box ? box.value : s.d.text).trim();
    if (!text || text === s.d.text) { s.d.phase = "draft"; paint(); return; }
    try {
      const told = await json(`/v1/diario/${encodeURIComponent(s.d.ref)}/revisione`,
                              { text, previous: s.d.version, engine: s.d.engine,
                                language: language(), segments: s.d.segments });
      s.d.previous = s.d.text;
      s.d.text = text;
      s.d.version = told.version;
      s.d.revised = told.message;
      s.d.phase = "revised";
    } catch (e) { s.d.error = String(e.message || e); }
    paint();
  }

  async function makeProposals() {
    s.d.phase = "proposing"; s.d.error = ""; paint();
    try {
      const told = await json(`/v1/diario/${encodeURIComponent(s.d.ref)}/proposte`,
                              { text: s.d.text, version: s.d.version, engine: s.d.engine,
                                language: language(), area: s.area, segments: s.d.segments });
      s.d.proposals = told.proposals || [];
      s.d.held = told.held || [];
      s.d.refused = told.refused || [];
      s.d.chosen = new Set();
      s.d.phase = "proposals";
    } catch (e) { s.d.error = String(e.message || e); s.d.phase = "revised"; }
    paint();
  }

  async function decide(action) {
    const ids = action === "accept" ? [...s.d.chosen]
      : s.d.proposals.map((p) => p.id);
    try {
      await json("/v1/diario/proposte", { ids, action });
      s.d.done = { action, accepted: s.d.proposals.filter((p) => action === "accept" && s.d.chosen.has(p.id)) };
      s.d.phase = "done";
      s.feedback = { phrase: "", path: "rules", text: s.d.text.slice(0, 400), sent: false };
    } catch (e) { s.d.error = String(e.message || e); }
    paint();
  }

  async function openDiary(rec) {
    const last = (rec.transcripts || []).slice().sort((a, b) => (b.version || 0) - (a.version || 0))[0];
    s.d = { ...s.d, ref: rec.ref, phase: "draft", text: "", segments: [], version: 0,
            engine: "", url: "", blob: null, error: "", proposals: [], done: null };
    if (last && last.checksum) {
      try {
        const told = await json(`/v1/diario/${encodeURIComponent(rec.ref)}/trascrizione?checksum=${encodeURIComponent(last.checksum)}`, undefined, "GET");
        s.d.text = told.text || ""; s.d.segments = told.segments || [];
        s.d.version = told.version || last.version || 1; s.d.engine = told.engine || last.engine || "";
        s.d.previous = s.d.text;
      } catch (e) { s.d.error = String(e.message || e); }
    } else {
      s.d.phase = "untranscribed";
    }
    paint();
  }

  function draftText() {
    // le frasi si toccano: «Replay» del passaggio, dai tempi delle parole
    const wrap = el("div", { class: "voce-draft-text", id: "voce-draft", lang: language() });
    const parts = s.d.text.match(/[^.!?;]+[.!?;]?/g) || [s.d.text];
    for (const sentence of parts) {
      const at = sentenceStart(sentence, s.d.segments);
      wrap.append(el("span", { class: "voce-sentence", title: at === null ? "" : clock(at),
                               onclick: () => replay(at || 0) }, sentence));
    }
    return wrap;
  }

  function diaryView() {
    const d = s.d;
    const out = [];
    const off = offline();
    if (d.error) out.push(el("p", { class: "hint voce-refused", text: d.error }));
    if (d.phase === "idle") {
      out.push(el("button", { type: "button", class: "primary voce-big voce-rec", id: "voce-record",
                              text: t("d.record"), onclick: () => void record() }));
      out.push(diaryList());
    } else if (d.phase === "recording") {
      out.push(el("div", { class: "voce-card voce-recording" },
        el("div", { class: "voce-listening" },
          el("span", { class: "voce-wave", "aria-hidden": "true" },
            ...Array.from({ length: 11 }, () => el("i"))),
          el("span", { text: t("d.recording") })),
        el("div", { class: "voce-clock", id: "voce-clock", text: clock(d.seconds) })));
      out.push(el("button", { type: "button", class: "voce-big voce-stop", id: "voce-stop-save",
                              text: t("d.stop_save"), onclick: () => void stopAndSave() }));
    } else if (["saved", "sending", "transcribing"].includes(d.phase)) {
      const card = el("div", { class: "voce-card", id: "voce-saved" },
        el("b", { text: "✓ " + t("d.saved_phone") }),
        el("div", { class: "voce-playline" },
          el("button", { type: "button", class: "voce-play", text: "▶",
                         onclick: () => replay(0) }),
          el("span", { text: clock(d.seconds) })),
        el("p", { class: "hint", text: t("d.held_phone") }));
      out.push(card);
      if (off.mock) out.push(mockBox(d.mock, (v) => { d.mock = v; }, "d.mock"));
      if (!off.available) out.push(el("p", { class: "hint", text: t("d.no_offline") }));
      out.push(el("button", { type: "button", class: "primary voce-big", id: "voce-send",
                              disabled: d.phase !== "saved",
                              text: d.phase === "sending" ? t("d.sending")
                                : d.phase === "transcribing" ? t("d.transcribing") : t("d.send"),
                              onclick: () => void sendAndTranscribe() }));
      if (d.phase === "transcribing") out.push(waitBox());
    } else if (d.phase === "draft" || d.phase === "revised") {
      const card = el("div", { class: "voce-card", id: "voce-transcript" },
        el("div", { class: "voce-ready", text: t("d.ready") }),
        el("div", { class: "voce-draftmark", text: d.phase === "revised"
          ? `v${d.version}` : t("d.draft") }));
      if (d.phase === "revised") {
        for (const [a, b] of changedWords(d.previous, d.text)) {
          card.append(el("div", { class: "voce-change" }, el("del", { text: a }), " → ",
                         el("ins", { text: b })));
        }
        if (d.revised) card.append(el("p", { class: "hint", text: t("d.rev_saved", { v: d.version }) }));
      }
      card.append(draftText());
      card.append(el("div", { class: "row" },
        el("button", { type: "button", class: "voce-half", id: "voce-replay", text: t("d.replay"),
                       disabled: !d.url, onclick: () => replay(0) }),
        el("button", { type: "button", class: "voce-half", id: "voce-diary-edit", text: t("d.edit"),
                       onclick: () => { d.phase = "editing"; paint(); } })));
      out.push(card);
      out.push(el("button", { type: "button", class: "primary voce-big", id: "voce-make",
                              text: t("d.make_proposals"), onclick: () => void makeProposals() }));
    } else if (d.phase === "editing") {
      const box = el("textarea", { id: "voce-diary-text", class: "voce-text voce-diary-text",
                                   rows: "8", lang: language() });
      box.value = d.text;
      out.push(el("div", { class: "voce-card" }, el("h3", { text: t("d.edit_title") }), box));
      out.push(el("button", { type: "button", class: "primary voce-big voce-yes", id: "voce-save-rev",
                              text: t("d.save_rev"), onclick: () => void saveRevision() }));
    } else if (d.phase === "proposing" || d.phase === "proposals") {
      const card = el("div", { class: "voce-card", id: "voce-diary-proposals" },
        el("h3", { text: t("d.proposals") }));
      if (d.proposals.some((p) => p.uncertain)) {
        card.append(el("div", { class: "voce-info", text: "ⓘ " + t("v.uncertain") }));
      }
      for (const p of d.proposals) {
        const box = el("input", { type: "checkbox", "data-pid": p.id,
                                  checked: d.chosen.has(p.id) });
        box.addEventListener("change", () => {
          if (box.checked) d.chosen.add(p.id); else d.chosen.delete(p.id);
        });
        card.append(el("label", { class: "voce-pick" }, box,
          el("span", {}, ...pickLine(p))));
      }
      for (const r of d.refused || []) {
        card.append(el("p", { class: "hint voce-refused", text: t("v.refused", { why: r.message }) }));
      }
      for (const h of d.held || []) {
        card.append(el("p", { class: "hint", text: t("v.not_written",
          { what: `${h.unit} ${h.relation} ${h.other}`.trim() }) }));
      }
      if (!d.proposals.length && d.phase === "proposals") {
        card.append(el("p", { class: "hint", text: t("d.nothing") }));
      }
      out.push(card);
      out.push(el("button", { type: "button", class: "primary voce-big voce-yes", id: "voce-accept",
                              disabled: !d.proposals.length, text: t("d.accept"),
                              onclick: () => void decide("accept") }));
      out.push(el("button", { type: "button", class: "voce-big voce-edit", id: "voce-keep",
                              text: t("d.keep"), onclick: () => void decide("keep") }));
    } else if (d.phase === "done") {
      const card = el("div", { class: "voce-card voce-outcome ok", id: "voce-diary-done" },
        el("b", { text: t("d.updated") }));
      for (const p of (d.done && d.done.accepted) || []) {
        card.append(el("div", { class: "voce-done" }, "✓ ", ...pickLine(p)));
      }
      card.append(el("p", { class: "voce-linked", text: "🎙 " + t("d.kept") }));
      card.append(feedbackRow());
      out.push(card);
      out.push(el("button", { type: "button", class: "primary voce-big", text: t("v.next"),
                              onclick: () => { s.d.phase = "idle"; s.feedback = null; void listDiaries(); } }));
    } else if (d.phase === "untranscribed") {
      out.push(el("p", { class: "hint", text: t("d.no_offline") }));
      out.push(el("button", { type: "button", class: "primary voce-big", id: "voce-send",
                              text: t("d.send"), onclick: async () => {
                                d.phase = "transcribing"; startWaiting(); paint();
                                try {
                                  const tr = await json(`/v1/diario/${encodeURIComponent(d.ref)}/trascrivi`,
                                                        { language: language(), mock_text: d.mock || "" })
                                    .finally(stopWaiting);
                                  Object.assign(d, { text: tr.text, segments: tr.segments || [],
                                                     version: tr.version, engine: tr.engine,
                                                     previous: tr.text, phase: "draft" });
                                } catch (e) { d.error = String(e.message || e); d.phase = "untranscribed"; }
                                paint();
                              } }));
    }
    return out;
  }

  /** Una riga della tavola 4/4: «US 108: rapporto ancora da verificare», o la
   *  rilettura del nodo così com'è (che nomina già l'unità). */
  function pickLine(p) {
    const unit = `US ${(p.arguments || {}).unit || ""}`.trim();
    if (p.uncertain) return [el("b", { text: `${unit}: ` }), t("d.uncertain_tag")];
    return [String(p.readback || "").startsWith(unit) ? p.readback
      : `${unit}: ${p.readback || ""}`];
  }

  function diaryList() {
    const box = el("div", { class: "voce-list", id: "voce-diaries" },
      el("h3", { text: t("d.list") }));
    for (const item of s.d.local || []) {
      box.append(el("div", { class: "voce-row" },
        el("span", { text: `${item.at.slice(0, 16).replace("T", " ")} · ${clock(item.seconds)} · 📱` }),
        el("button", { type: "button", class: "linkish", text: t("d.send"),
                       onclick: () => { s.d.item = item; s.d.blob = item.blob;
                                        s.d.url = URL.createObjectURL(item.blob);
                                        s.d.seconds = item.seconds; s.d.phase = "saved"; paint(); } })));
    }
    for (const rec of s.d.list || []) {
      box.append(el("div", { class: "voce-row" },
        el("span", { text: `${String(rec.at || "").slice(0, 16).replace("T", " ")} · `
          + `${clock(rec.duration_seconds)} · ${t("d.versions", { n: (rec.transcripts || []).length })}` }),
        el("button", { type: "button", class: "linkish", text: t("d.open"),
                       onclick: () => void openDiary(rec) })));
    }
    if (!(s.d.list || []).length && !(s.d.local || []).length) {
      box.append(el("p", { class: "hint", text: t("d.none") }));
    }
    return box;
  }

  // ── la pittura ────────────────────────────────────────────────────────────

  function paint() {
    if (!root.isConnected) return;
    // un ridisegno (un pollice, un commento) non si mangia il testo che si sta correggendo
    const typing = $("voce-text");
    if (typing && s.phase === "text") s.text = typing.value;
    const body = s.mode === "diary" ? diaryView() : commandView();
    const parts = [header(), fakeLine(), settingsLine(), activeLine()].filter(Boolean);
    if (s.error && s.mode === "command") parts.push(el("p", { class: "hint voce-refused", text: s.error }));
    root.replaceChildren(...parts, el("div", { class: "voce-body" }, ...body));
    document.body.dataset.voce = "on";
  }

  window.addEventListener("online", () => void drainFeedback());
  armRetry();
  void warm();
  return { paint, warm, state: s, drainFeedback };
}

/** Un WAV di silenzio di `seconds` secondi, 8 kHz mono — solo per i banchi senza
 *  microfono: il nodo deposita ciò che SUONA, e un WAV vuoto suona. */
function silentWav(seconds) {
  const rate = 8000;
  const n = Math.round(rate * seconds);
  const buf = new ArrayBuffer(44 + n * 2);
  const v = new DataView(buf);
  const w = (o, str) => { for (let i = 0; i < str.length; i += 1) v.setUint8(o + i, str.charCodeAt(i)); };
  w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true);
  v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
  return new Blob([buf], { type: "audio/wav" });
}
