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

import { thumbHex } from "./photos.js";

/** Il percorso del glb sul nodo, o "" senza digest. Pura. */
export function modelPath(sha256) {
  const hex = thumbHex(sha256);
  return hex ? `/v1/model/${hex}` : "";
}

/** Il nome del file da scaricare: la serie, o il nome del modello. Pura. */
export function glbName(model) {
  const m = model || {};
  const base = String((m.series && m.series.name) || m.name || "modello")
    .replace(/[^\p{L}\p{N}._-]+/gu, "_").replace(/^_+|_+$/g, "") || "modello";
  return `${base}.glb`;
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

const GLB = new Map();            // hex → Promise<string> (un `blob:`, o "")
const GLB_TENUTI = 4;             // un modello pesa megabyte: pochi alla volta

/** Il glb dal nodo come indirizzo `blob:`; "" se il nodo non lo dà. */
export function modelBlob(seam, sha256) {
  const hex = thumbHex(sha256);
  if (!hex || !seam || !seam.request) return Promise.resolve("");
  if (GLB.has(hex)) return GLB.get(hex);
  const chiesta = (async () => {
    try {
      const r = await seam.request(modelPath(hex), {});
      if (!r.ok) return "";
      return URL.createObjectURL(await r.blob());
    } catch { return ""; }
  })();
  GLB.set(hex, chiesta);
  chiesta.then((url) => {
    if (!url) { GLB.delete(hex); return; }
    while (GLB.size > GLB_TENUTI) {
      const [vecchio, promessa] = GLB.entries().next().value;
      GLB.delete(vecchio);
      promessa.then((u) => { if (u) URL.revokeObjectURL(u); });
    }
  });
  return chiesta;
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
  const a = make("a", { className: "model-download", href: url, textContent: t("models.download") });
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
  const url = await modelBlob(seam, model.sha256 || model.url);
  if (!url) {
    box.dataset.state = "none";
    box.replaceChildren(make("span", { textContent: t("models.none") }));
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
