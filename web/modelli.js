/* IL MODELLO SI GUARDA (MICRO la serie vista dall'iPad, 23 dicembre 2026).
 *
 * Nella galleria il modello era un riquadro grigio con l'id. Adesso ha
 * un'anteprima, una vista a tutto schermo e un link per scaricare il glb.
 *
 * IL GLB si legge come le miniature (`photos.js::thumbnail`): una lettura
 * FIRMATA del nodo (`GET /v1/model/{digest}`, `seam.request`), mostrata da un
 * `blob:` — un `src` non porterebbe la firma. Uno per digest, tenuto per la
 * pagina: il digest è il contenuto.
 *
 * IL VISORE è `<model-viewer>` (Apache-2.0), VENDORIZZATO in
 * `web/vendor/model-viewer/` con le sue licenze: sul nodo da campo funziona
 * senza internet. Si carica solo quando c'è un modello da mostrare, perché è
 * un megabyte che una stanza senza modelli non deve pagare.
 */

import { answerOf, thumbHex, transitBadge } from "./photos.js";

/** Il percorso del glb sul nodo, o "" senza digest. Pura. */
export function modelPath(sha256) {
  const hex = thumbHex(sha256);
  return hex ? `/v1/model/${hex}` : "";
}

//: l'estensione per tipo: una scansione LiDAR può essere usdz o ply (26 dic)
const EXT = { "model/gltf-binary": "glb", "model/vnd.usdz+zip": "usdz", "application/ply": "ply" };

/** Il modello si guarda qui solo se è un glb. Pura. */
export function viewable(model) {
  const mt = String((model && model.media_type) || "model/gltf-binary");
  return mt === "model/gltf-binary";
}

/** Il nome del file da scaricare: la serie, o il nome del modello. Pura. */
export function glbName(model) {
  const m = model || {};
  const base = String((m.series && m.series.name) || m.name || "modello")
    .replace(/[^\p{L}\p{N}._-]+/gu, "_").replace(/^_+|_+$/g, "") || "modello";
  return `${base}.${EXT[m.media_type] || "glb"}`;
}

/* ── LE QUATTRO COMPONENTI (MICRO GCP sul campo e scansioni LiDAR, 26 dic) ──
 *
 * Collocato o da collocare non basta più: una scansione LiDAR è in scala e in
 * bolla ma non sa dov'è il nord. La sezione dice, per scala, messa in piano,
 * orientamento e posizione, da dove viene ciascuna (il nodo la legge con
 * s3Dgraphy, `api.placement_origins_of`): dai punti di controllo, da un
 * sensore (quale), da fissare, o non detta. */

export const COMPONENTS = ["scale", "levelling", "orientation", "position"];

/** Le quattro righe: `{key, label, state, text}`, `state` measured · arbitrary
 *  · none. Pura. */
export function componentRows(components, t) {
  const c = components || {};
  return COMPONENTS.map((key) => {
    const { origin = null, sensor = "" } = c[key] || {};
    const state = origin === "control" || origin === "prior" ? "measured"
      : origin === "arbitrary" ? "arbitrary" : "none";
    const text = origin ? [t(`models.origin.${origin}`), sensor ? t(`models.sensor.${sensor}`) : ""]
      .filter(Boolean).join(" · ") : t("models.origin.none");
    return { key, label: t(`models.comp.${key}`), state, text };
  });
}

/* ── UN MODELLO NELLA STANZA, CON LA SUA CARTA D'IDENTITÀ ─────────────────
 *
 * (MICRO GCP sul campo e scansioni LiDAR, 26 dic; la carta d'identità, MICRO
 * 27 dicembre 2026.) Due passi. Il file che l'app esporta (glb, usdz, ply) va
 * al nodo (`POST /v1/model/carta`): il nodo tiene i byte e dice che cosa il
 * file sa, con s3Dgraphy (`api.read_model_card`). La scheda breve chiede il
 * resto — chi l'ha fatto (proposto chi firma), quando (proposto dai
 * metadati), con che strumento, che cosa rappresenta, e per ognuna delle
 * quattro componenti se è misurata (da che cosa), arbitraria o «non so» —
 * e i campi letti dal file arrivano compilati e lo dicono. Poi «Importa»
 * (`POST /v1/model/scansione`, coi byte già sul nodo): la scrittura è di
 * s3Dgraphy (`api.build_model_card_delta`, `app/scansione.py`). */

export const SCAN_ACCEPT = ".glb,.usdz,.ply,model/gltf-binary,model/vnd.usdz+zip,application/ply";

//: lo strumento, in cinque voci (`app/scansione.py::TOOLS`) e il metodo che dice
export const TOOLS = ["phone_lidar", "laser_scanner", "metashape", "realityscan", "other"];
export const TOOL_METHOD = { phone_lidar: "lidar", laser_scanner: "lidar", metashape: "photogrammetry",
                             realityscan: "photogrammetry", other: "other" };
//: i sensori che si offrono per componente, il più comune prima
//: (`RegistrationTransformNode.PRIOR_SENSORS` di s3Dgraphy)
export const SENSORS = { scale: ["lidar", "measured_distance", "gnss"], levelling: ["imu_gravity"],
                         orientation: ["compass", "gnss"], position: ["gnss"] };

/** Le voci di una componente: `{value, text}` — misurata da ogni sensore,
 *  arbitraria, non so. Il sensore già detto, se fuori lista, c'è. Pura. */
export function placementOptions(component, t, said = null) {
  const sensors = [...(SENSORS[component] || [])];
  if (said && said.origin === "prior" && said.sensor && !sensors.includes(said.sensor)) sensors.push(said.sensor);
  return [
    ...sensors.map((s) => ({ value: `prior:${s}`, text: t("models.card.measured", { sensor: t(`models.sensor.${s}`) }) })),
    { value: "arbitrary", text: t("models.card.arbitrary") },
    { value: "unknown", text: t("models.card.unknown") },
  ];
}

/** `{origin, sensor}` → la voce della scelta. Pura. */
export function placementValue(said) {
  if (!said || !said.origin) return "unknown";
  if (said.origin === "prior") return said.sensor ? `prior:${said.sensor}` : "unknown";
  return said.origin === "arbitrary" ? "arbitrary" : "unknown";
}

/** LE ORIGINI, TUTTE E QUATTRO (E.D., 27 dic 2026): con anche una sola «non
 *  so» la collocazione non si scrive e il modello resta un documento. La
 *  chiave dell'avviso da mostrare sotto le quattro scelte, o "" (tutte dette,
 *  o nessuna: niente da avvisare). Pura. */
export function placementHint(placement) {
  const p = placement || {};
  const unknown = COMPONENTS.filter((c) => !p[c] || p[c] === "unknown").length;
  return unknown && unknown < COMPONENTS.length ? "models.card.partial" : "";
}

/** I valori di partenza della scheda da ciò che il nodo ha letto: per ogni
 *  campo il valore e da dove viene (`file` · `proposed` · ""). Pura. */
export function cardStart(read) {
  const r = read || {};
  const card = r.card || {};
  const src = card.sources || {};
  const proposed = r.proposed || {};
  const who = card.made_by || proposed.made_by || {};
  const tool = proposed.tool || "";
  const method = TOOL_METHOD[tool] || card.method || "";
  const base = (card.placement && Object.keys(card.placement).length) ? card.placement
    : ((r.placement_by_method || {})[method] || {});
  const placement = {}, placementSrc = {};
  for (const c of COMPONENTS) {
    placement[c] = placementValue(base[c]);
    placementSrc[c] = src[`placement.${c}`] === "file" ? "file" : "";
  }
  return {
    name: who.name || "", orcid: who.orcid || "",
    whoSrc: card.made_by ? "file" : (proposed.made_by ? "proposed" : ""),
    date: String(card.date || "").slice(0, 10), dateSrc: card.date ? "file" : "",
    tool, toolSrc: tool ? "file" : "", software: "",
    placement, placementSrc,
  };
}

/** La carta detta da mandare al nodo (`card` di `POST /v1/model/scansione`). Pura. */
export function collectCard(state) {
  const s = state || {};
  const out = { placement: { ...(s.placement || {}) } };
  out.made_by = { name: String(s.name || "").trim(), orcid: String(s.orcid || "").trim() };
  out.date = String(s.date || "").trim();
  if (s.tool) out.tool = s.tool;
  if (s.tool === "other" && String(s.software || "").trim()) out.software_name = String(s.software).trim();
  return out;
}

/** Che cosa il file dice di app e dispositivo, in una riga. Pura. */
export function fileSaid(card) {
  const c = card || {};
  const rec = (r) => (r ? [r.name, r.version].filter(Boolean).join(" ") : "");
  const dev = c.device ? [c.device.make, c.device.model].filter(Boolean).join(" ") : "";
  return [rec(c.app), dev].filter(Boolean).join(" · ");
}

/** Che cosa il file diceva e il grafo ha tenuto, in una riga: l'unità, il
 *  nord, la posizione. L'unità (`card.unit`) da s3Dgraphy dev243 sta sulla
 *  risorsa del modello e si vede anche senza registrazione; nord e GNSS
 *  (`card.file_hints`) nei `raw_values` della registrazione. Pura. */
export function rawSaid(card, t) {
  const c = card || {};
  const h = c.file_hints || {};
  const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const out = [];
  if (c.unit) out.push(t("models.card.raw.unit", { unit: c.unit }));
  if (num(h.heading) !== null) out.push(t("models.card.raw.heading", { deg: Math.round(h.heading * 10) / 10 }));
  if (num(h.latitude) !== null && num(h.longitude) !== null) {
    out.push([h.latitude.toFixed(6), h.longitude.toFixed(6)].join(", ")
             + (num(h.altitude) !== null ? ` · ${Math.round(h.altitude * 10) / 10} m` : ""));
  }
  return out.join(" · ");
}

/** Le righe della carta d'identità di un modello in «Modelli 3D»:
 *  `{key, label, text, src}`, solo quelle dette. `src` è da dove viene il
 *  campo, come il grafo l'ha tenuto (s3Dgraphy dev242, `field_sources`):
 *  `file` · `declared`, o "" (un grafo di prima, che non lo dice).
 *  `nameOf(id)` il nome di una US. Pura. */
export function cardRows(card, t, nameOf = (id) => id) {
  const c = card || {};
  const sources = c.sources || {};
  const srcOf = (key) => (["file", "declared"].includes(sources[key]) ? sources[key] : "");
  const rec = (r) => (r ? [r.name, r.version].filter(Boolean).join(" ") : "");
  const dev = c.device ? [c.device.make, c.device.model, c.device.serial].filter(Boolean).join(" ") : "";
  const who = c.made_by ? [c.made_by.name, c.made_by.orcid ? `(${c.made_by.orcid})` : ""].filter(Boolean).join(" ") : "";
  return [
    ["made_by", who],
    ["date", String(c.date || "").slice(0, 10)],
    ["method", c.method ? t(`models.method.${c.method}`) : ""],
    ["device", dev],
    ["app", rec(c.app)],
    ["software", rec(c.software)],
    ["represents", (c.represents || []).map((id) => nameOf(id) || id).join(", ")],
    ["raw", rawSaid(c, t)],
  ].filter(([, v]) => v).map(([key, text]) => ({
    key, label: t(`models.card.${key}`), text, src: key === "raw" ? "file" : srcOf(key) }));
}

/** LA COLLOCAZIONE RITIRATA (s3Dgraphy dev243, `card.withdrawn`
 *  `{placement, act, by, by_name, at, why}`): la riga della storia in
 *  «Modelli 3D», o "" se nessuna collocazione è stata ritirata. `when(at)`
 *  dice l'istante nella lingua della pagina. Pura. */
export function withdrawnLine(card, t, when = (at) => String(at || "").slice(0, 10)) {
  const w = (card || {}).withdrawn;
  if (!w || !w.placement) return "";
  const who = w.by_name || w.by || "";
  const at = w.at ? when(w.at) : "";
  if (who && at) return t("models.withdrawn.by", { who, when: at });
  if (at) return t("models.withdrawn.at", { when: at });
  return t("models.withdrawn");
}

/** Il primo passo: il file al nodo, che lo legge. `{ok, card, sha256, …}`. */
export async function readCard(seam, file) {
  const form = new FormData();
  form.append("scan", file, file.name || "modello");
  let r;
  try { r = await seam.request("/v1/model/carta", { method: "POST", body: form }); }
  catch { return { ok: false, message: seam.t("photos.sent.silent") }; }
  if (r.status === 401) return { ok: false, message: seam.t("photos.sent.unsigned") };
  const said = await r.json().catch(() => ({}));
  if (!r.ok) return { ok: false, message: said.detail || `HTTP ${r.status}` };
  return said;
}

/** Il secondo passo: la carta al nodo, coi byte che ha già (`sha256`) o col
 *  file. La risposta del nodo, o `{ok: false, message}`. */
export async function importScan(seam, file, subjects = [], name = "", card = null, sha256 = "") {
  const form = new FormData();
  if (sha256) {
    form.append("sha256", sha256);
    form.append("filename", (file && file.name) || "modello");
  } else {
    form.append("scan", file, file.name || "scansione");
  }
  form.append("subjects", (subjects || []).join(","));
  if (name) form.append("name", name);
  if (card) form.append("card", JSON.stringify(card));
  let r;
  try { r = await seam.request("/v1/model/scansione", { method: "POST", body: form }); }
  catch { return { ok: false, message: seam.t("photos.sent.silent") }; }
  if (r.status === 401) return { ok: false, message: seam.t("photos.sent.unsigned") };
  const said = await r.json().catch(() => ({}));
  if (!r.ok) return { ok: false, message: said.detail || `HTTP ${r.status}` };
  return said;
}

/** Il pannello «Importa un modello 3D»: il file, poi la sua carta d'identità. */
export function scanPanel(host, seam, { units = [], label = (u) => u.name || u.id,
                                        done = () => {}, cancel = () => {} } = {}) {
  const t = seam.t;
  const file = make("input", { type: "file", accept: SCAN_ACCEPT, hidden: "" });
  const detto = make("p", { className: "hint scan-said", role: "status" });
  const scegli = make("button", { type: "button", className: "primary scan-pick",
                                  textContent: t("models.scan.file") });
  scegli.addEventListener("click", () => file.click());
  const annulla = make("button", { type: "button", className: "scan-cancel", textContent: t("photos.cancel") });
  annulla.addEventListener("click", () => { host.replaceChildren(); cancel(); });
  file.addEventListener("change", async () => {
    const f = (file.files || [])[0];
    file.value = "";
    if (!f) return;
    scegli.disabled = true;
    detto.textContent = t("models.card.reading");
    const letto = await readCard(seam, f);
    scegli.disabled = false;
    if (!letto || !letto.ok) { detto.textContent = (letto && letto.message) || ""; return; }
    cardForm(host, seam, f, letto, { units, label, done, cancel });
  });
  host.replaceChildren(make("div", { className: "scan-panel" },
    make("h3", { textContent: t("models.scan.import") }),
    make("p", { className: "hint", textContent: t("models.scan.note") }),
    make("div", { className: "row" }, scegli, annulla), file, detto));
}

function tag(src, t) {
  return make("span", { className: "card-src", "data-src": src || "",
                        textContent: src ? t(`models.card.src.${src}`) : "" });
}

function field(key, t, src, ...kids) {
  const etichetta = make("span", { className: "card-k", textContent: t(`models.card.ask.${key}`) });
  const segno = tag(src, t);
  return { box: make("div", { className: "card-f", "data-field": key },
                     make("div", { className: "card-h" }, etichetta, segno), ...kids),
           segno };
}

/** LA SCHEDA: i campi del file compilati e segnati «dal file», chi firma
 *  «proposto», il resto da dire. Toccare un campo toglie il segno. */
export function cardForm(host, seam, file, read, { units = [], label = (u) => u.name || u.id,
                                                   done = () => {}, cancel = () => {} } = {}) {
  const t = seam.t;
  const state = cardStart(read);
  const scelte = new Set();
  const cancella = (f) => { f.segno.textContent = ""; f.segno.dataset.src = ""; };

  const nome = make("input", { type: "text", className: "card-name", autocomplete: "name",
                               "aria-label": t("models.card.ask.made_by") });
  nome.value = state.name;
  const orcid = make("input", { type: "text", className: "card-orcid", inputmode: "numeric",
                                placeholder: "0000-0000-0000-0000", "aria-label": "ORCID iD" });
  orcid.value = state.orcid;
  const chi = field("made_by", t, state.whoSrc, nome, orcid);
  for (const i of [nome, orcid]) i.addEventListener("input", () => {
    state.name = nome.value; state.orcid = orcid.value; cancella(chi);
  });

  const data = make("input", { type: "date", className: "card-date", "aria-label": t("models.card.ask.date") });
  data.value = state.date;
  const quando = field("date", t, state.dateSrc, data);
  data.addEventListener("input", () => { state.date = data.value; cancella(quando); });

  const strumento = make("select", { className: "card-tool", "aria-label": t("models.card.ask.tool") },
    make("option", { value: "", textContent: t("models.card.choose") }),
    ...TOOLS.map((k) => make("option", { value: k, textContent: t(`models.tool.${k}`) })));
  strumento.value = state.tool;
  const programma = make("input", { type: "text", className: "card-software",
                                    placeholder: t("models.card.software.name") });
  programma.hidden = state.tool !== "other";
  const dalFile = fileSaid((read || {}).card);
  const conCosa = field("tool", t, state.toolSrc, strumento, programma,
    dalFile ? make("small", { className: "hint card-filesaid", textContent: t("models.card.filesaid", { what: dalFile }) }) : null);
  programma.addEventListener("input", () => { state.software = programma.value; });

  const lista = make("div", { className: "serie-units scan-units" }, ...units.map((u) => {
    const box = make("input", { type: "checkbox", value: u.id });
    box.addEventListener("change", () => { if (box.checked) scelte.add(u.id); else scelte.delete(u.id); });
    return make("label", { className: "serie-unit" }, box, make("span", { textContent: label(u) }));
  }));
  const cosa = field("represents", t, "", units.length ? lista
    : make("small", { className: "hint", textContent: t("models.card.nounits") }));

  const toccate = new Set();
  const selects = {};
  const righe = COMPONENTS.map((c) => {
    const said = (((read || {}).card || {}).placement || {})[c] || null;
    const sel = make("select", { className: "card-comp", "data-comp": c, "aria-label": t(`models.comp.${c}`) },
      ...placementOptions(c, t, said).map((o) => make("option", { value: o.value, textContent: o.text })));
    sel.value = state.placement[c];
    selects[c] = sel;
    const segno = tag(state.placementSrc[c], t);
    sel.addEventListener("change", () => {
      state.placement[c] = sel.value; toccate.add(c); segno.textContent = ""; segno.dataset.src = "";
      avvisa();
    });
    return make("div", { className: "card-comp-row", "data-comp": c },
      make("i", { textContent: t(`models.comp.${c}`) }), sel, segno);
  });
  const avviso = make("small", { className: "hint card-partial" });
  function avvisa() {
    const k = placementHint(state.placement);
    avviso.textContent = k ? t(k) : "";
    avviso.hidden = !k;
  }
  avvisa();
  const dove = field("placement", t, "", ...righe, avviso);

  strumento.addEventListener("change", () => {
    state.tool = strumento.value;
    programma.hidden = state.tool !== "other";
    cancella(conCosa);
    // LO STRUMENTO PROPONE LA COLLOCAZIONE (s3Dgraphy `placement_from`, coi
    // dati del file): solo sulle componenti che la persona non ha toccato
    const proposta = ((read || {}).placement_by_method || {})[TOOL_METHOD[state.tool]] || {};
    for (const c of COMPONENTS) {
      if (toccate.has(c) || state.placementSrc[c] === "file") continue;
      state.placement[c] = placementValue(proposta[c]);
      const sel = selects[c];
      if (![...sel.options].some((o) => o.value === state.placement[c])) {
        for (const o of placementOptions(c, t, proposta[c])) {
          if (![...sel.options].some((x) => x.value === o.value)) {
            sel.insertBefore(make("option", { value: o.value, textContent: o.text }), sel.lastElementChild.previousElementSibling);
          }
        }
      }
      sel.value = state.placement[c];
    }
    avvisa();
  });

  const esito = make("p", { className: "hint scan-said", role: "status" });
  const importa = make("button", { type: "button", className: "primary card-import",
                                   textContent: t("models.card.import") });
  const annulla = make("button", { type: "button", className: "scan-cancel", textContent: t("photos.cancel") });
  annulla.addEventListener("click", () => { host.replaceChildren(); cancel(); });
  importa.addEventListener("click", async () => {
    importa.disabled = true;
    esito.textContent = t("models.scan.sending");
    const r = await importScan(seam, file, [...scelte], "", collectCard(state), (read || {}).sha256 || "");
    importa.disabled = false;
    if (r && r.ok) {
      host.replaceChildren();
      if (seam.show) seam.show(true, r.message || "");
      done(r);
      return;
    }
    esito.textContent = (r && r.message) || "";
  });

  host.replaceChildren(make("div", { className: "scan-panel card-panel" },
    make("h3", { textContent: t("models.card.title") }),
    make("p", { className: "hint card-file", textContent: [file.name, ((read || {}).format || "").toUpperCase()].filter(Boolean).join(" · ") }),
    chi.box, quando.box, conCosa.box, cosa.box, dove.box,
    make("div", { className: "row" }, importa, annulla), esito));
}

let visore = null;
/** Il visore, caricato una volta sola dal nodo. */
export function loadViewer() {
  if (!visore) {
    visore = import("./vendor/model-viewer/model-viewer.min.js")
      .catch((err) => { visore = null; throw err; });
  }
  return visore;
}

const GLB = new Map();            // hex → Promise<{url, transit, missing}>
const GLB_TENUTI = 4;             // un modello pesa megabyte: pochi alla volta

/** Il glb dal nodo come risposta intera (`photos.js::answerOf`): `{url}`, o
 *  `{transit}` quando è IN VIAGGIO (27 dic 2026), o `{missing}`. Solo un
 *  `url` si ricorda. */
export function modelAnswer(seam, sha256) {
  const hex = thumbHex(sha256);
  const nulla = { url: "", transit: null, missing: false };
  if (!hex || !seam || !seam.request) return Promise.resolve(nulla);
  if (GLB.has(hex)) return GLB.get(hex);
  const chiesta = (async () => {
    try { return await answerOf(await seam.request(modelPath(hex), {})); }
    catch { return nulla; }
  })();
  GLB.set(hex, chiesta);
  chiesta.then(({ url }) => {
    if (!url) { GLB.delete(hex); return; }
    while (GLB.size > GLB_TENUTI) {
      const [vecchio, promessa] = GLB.entries().next().value;
      GLB.delete(vecchio);
      promessa.then((a) => { if (a.url) URL.revokeObjectURL(a.url); });
    }
  });
  return chiesta;
}

/** Il glb dal nodo come indirizzo `blob:`; "" se il nodo non lo dà. */
export function modelBlob(seam, sha256) {
  return modelAnswer(seam, sha256).then((a) => a.url);
}

function make(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "className") node.className = v;
    else if (k === "textContent") node.textContent = v;
    else node.setAttribute(k, v);
  }
  node.append(...kids.filter(Boolean));
  return node;
}

function viewer(url, model, { full = false } = {}) {
  const v = document.createElement("model-viewer");
  v.setAttribute("src", url);
  v.setAttribute("alt", model.name || "");
  v.setAttribute("camera-controls", "");
  v.setAttribute("touch-action", "pan-y");
  v.setAttribute("shadow-intensity", "1");
  v.setAttribute("interaction-prompt", "none");
  if (!full) v.setAttribute("auto-rotate", "");
  v.className = full ? "model-viewer model-viewer-full" : "model-viewer";
  return v;
}

function downloadLink(url, model, t) {
  const a = make("a", { className: "model-download", href: url,
                        textContent: t(viewable(model) ? "models.download" : "models.download.file") });
  a.download = glbName(model);
  return a;
}

/** LA VISTA A TUTTO SCHERMO: il visore grande, «Scarica il glb», «Chiudi».
 *  Esc chiude, e il fuoco torna a chi l'ha aperta. */
export function fullView(url, model, t, back) {
  const chiudi = make("button", { type: "button", className: "model-close", textContent: t("models.close") });
  const testa = make("div", { className: "model-full-bar" },
    make("b", { textContent: [t("models.kind"), (model.series && model.series.name) || model.name]
      .filter(Boolean).join(" · "), title: model.name || "" }),
    downloadLink(url, model, t), chiudi);
  const vista = make("div", { className: "model-full", role: "dialog", "aria-modal": "true",
                              "aria-label": t("models.kind") },
    testa, viewer(url, model, { full: true }));
  const via = () => {
    vista.remove();
    document.removeEventListener("keydown", esc);
    if (back && back.focus) back.focus();
  };
  const esc = (e) => { if (e.key === "Escape") via(); };
  chiudi.addEventListener("click", via);
  document.addEventListener("keydown", esc);
  document.body.append(vista);
  chiudi.focus();
  return vista;
}

/** L'ANTEPRIMA dentro `box` (la casella «GLB» della sezione Modelli 3D) e,
 *  sotto, «Guarda a tutto schermo» e «Scarica il glb» in `actions`. Se il nodo
 *  non dà i byte, la casella lo dice e i comandi non compaiono. */
export async function mountModel(box, actions, seam, model, t) {
  if (!box) return;
  box.dataset.state = "loading";
  box.replaceChildren(make("span", { textContent: t("models.loading") }));
  const { url, transit } = await modelAnswer(seam, model.sha256 || model.url);
  if (transit) {
    // IN VIAGGIO: un segno d'attesa, non «nessun modello»; nessun «riprova»
    box.dataset.state = "in_transit";
    box.replaceChildren(transitBadge(transit, t));
    return;
  }
  if (!url) {
    box.dataset.state = "none";
    box.replaceChildren(make("span", { textContent: t("models.none") }));
    return;
  }
  // UN USDZ O UN PLY (una scansione LiDAR, 26 dic): qui non si guarda, si scarica
  if (!viewable(model)) {
    box.dataset.state = "noview";
    box.replaceChildren(make("span", { textContent: (EXT[model.media_type] || "").toUpperCase() }),
                        make("small", { textContent: t("models.noview") }));
    if (actions) actions.replaceChildren(downloadLink(url, model, t));
    return;
  }
  try { await loadViewer(); }
  catch {
    box.dataset.state = "none";
    box.replaceChildren(make("span", { textContent: t("models.none") }));
    return;
  }
  box.dataset.state = "ready";
  box.replaceChildren(viewer(url, model));
  if (actions) {
    const grande = make("button", { type: "button", className: "model-full-open",
                                    textContent: t("models.full") });
    grande.addEventListener("click", () => fullView(url, model, t, grande));
    actions.replaceChildren(grande, downloadLink(url, model, t));
  }
}

/* ── RITIRARE UN MODELLO (MICRO 23 dicembre 2026, proposta approvata da E.D.) ──
 *
 * Escono dalla stanza il modello e la sua registrazione; il D7 di
 * ricostruzione resta, la serie e i suoi scatti restano, e dalla serie si
 * ricostruisce. Il nodo decide chi può (`POST /v1/model/retract`): chi ha
 * chiesto la ricostruzione, o chi ha il ruolo. La pagina offre «ritira» a
 * chi il nodo dice (`can_retract`), nella scheda del modello e nella riga
 * della serie. */

/** Chiedi al nodo di ritirare un modello: `{id}`. */
export function retractModel(seam, model) {
  return seam.post("/v1/model/retract", { node_id: model.id });
}

/** Il pannello di «ritira» dentro `pannello`: «Ritira il modello? La serie
 *  resta, e puoi ricostruirlo», «Ritira il modello», «Annulla». Un sì chiede
 *  al nodo; `fatto(esito)` dopo un ritiro riuscito. */
export function askRetractModel(pannello, seam, model, { chiudi, fatto = () => {} } = {}) {
  const t = seam.t;
  const no = make("button", { type: "button", className: "shot-cancel", textContent: t("photos.cancel") });
  no.addEventListener("click", () => chiudi && chiudi());
  const si = make("button", { type: "button", className: "shot-retract-yes model-retract-yes",
                              textContent: t("models.retract.yes") });
  si.addEventListener("click", async () => {
    si.disabled = true;
    let esito;
    try { esito = await retractModel(seam, model); }
    catch (err) {
      const detto = (err && err.kind === "unsigned") ? t("photos.sent.unsigned")
        : (err && err.detail) || t("photos.sent.silent");
      pannello.replaceChildren(make("p", { className: "hint", textContent: detto }),
                               make("div", { className: "row" }, no));
      return;
    }
    if (esito && esito.ok) {
      if (chiudi) chiudi();
      if (seam.show) seam.show(true, esito.message || "");
      try { window.dispatchEvent(new CustomEvent("sg:model-retracted", { detail: model })); }
      catch { /* fuori dalla pagina */ }
      fatto(esito);
      return;
    }
    pannello.replaceChildren(make("p", { className: "hint", textContent: (esito && esito.message) || "" }),
                             make("div", { className: "row" }, no));
  });
  pannello.replaceChildren(make("p", { className: "hint", textContent: t("models.retract.ask") }),
                           make("div", { className: "row" }, si, no));
  pannello.hidden = false;
}
