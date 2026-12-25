/* LA SCRIVANIA COME NEL MOCKUP (NIGHT 14 novembre 2026, «StratiField alla
 * scrivania» v7.2).
 *
 * Fino a stanotte la colonna di sinistra mescolava quattro cose diverse — la
 * navigazione (Detta, Unità, Mappa), le DEFINIZIONI di scheda come se fossero
 * luoghi (DAI, DEMO·UE, IAA, ICCD), «Dove scrivo / Le tue stanze» e i comandi
 * di vista. Alla scrivania ognuna va al suo posto:
 *
 *   barra        marchio · Scrivania / In campo · Detta · stato e salvataggio
 *                · lingua · chi firma · la stanza (un clic: la scelta)
 *   sezioni      Scheda · Unità (US) · Materiali · Foto · Scavo · Mappa
 *   striscia     nella Scheda: l'unità ‹ › e «Scheda», lingua, vista,
 *                facciate; nelle altre il titolo e l'azione principale
 *   colonna      «In questa stanza», e nient'altro
 *   ispettore    nella Scheda quello del Foglio; nelle altre «Altrove»
 *
 * IN CAMPO (telefono e tablet) NON CAMBIA: la colonna resta quella di prima,
 * con le sue voci. Qui si decide solo che cosa si vede alla scrivania, e i
 * nodi si SPOSTANO (come `placeControls`), non si copiano: un selettore in due
 * posti sono due stati.
 *
 * Questo modulo non parla al grafo: legge quello che il nodo ha già detto
 * (`room.units`, `/v1/room/choices`, `/v1/room/places`) e chiama la
 * conchiglia (`shell`) per aprire una scheda o una sezione. */

import { isFind, loadRoom, noNumberTag, opensById, room, unitLabel } from "./widgets.js";
import { standardName } from "./indice.js";
import { askRetract, fillThumb, listSeries, onChange as onPhotos, paint as paintPhotos } from "./photos.js";
import * as serie from "./serie.js";
import { emStudioWays, openIn } from "./mappa.js";
import { askRetractModel, cardRows, componentRows, mountModel, scanPanel, withdrawnLine } from "./modelli.js";
import { paintShelf, shelfModel } from "./mensola.js";

const SG = () => window.SG || {};
const $ = (id) => document.getElementById(id);
const t = (k, v) => (SG().t ? SG().t(k, v) : k);

function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") node.textContent = v;
    else if (k === "class") node.className = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  for (const kid of kids) if (kid !== null && kid !== undefined) node.append(kid);
  return node;
}

/* ── i glifi delle sezioni: quelli del mockup (una prima passata di icone in
 *    linea sulla griglia 24, nello spirito del WP1) ───────────────────────── */
const IC = {
  sheet: '<path d="M4 4.5h7v15H4zM13 4.5h7v15h-7z"/><path d="M6 8h3M6 11h3M15 8h3M15 11h3M15 14h2"/>',
  units: '<path d="M3 7c3-1.6 6 1.2 9 0s6-1.4 9 0M3 12c3-1.4 6 1.4 9 0s6-1.2 9 .2M3 17c3-1.2 6 1.6 9 .2s6-1 9 0"/>',
  finds: '<path d="M5 16.5 9.5 5l6 2.2 3.5 7.3-5 4.5z"/><path d="M9.5 5 12 12l7 2.5M12 12l2 6.8"/>',
  photos: '<path d="M3.5 7.5h4l1.5-2h6l1.5 2h4v11h-17z"/><circle cx="12" cy="13" r="3.4"/>',
  excavation: '<path d="M3 8.5h18v10H3z"/><path d="M9 8.5v10M15 8.5v10M3 13.5h18"/><path d="M6 5.5l1.5 3M18 5.5l-1.5 3"/>',
  map: '<path d="M12 21s6-5.7 6-10.5a6 6 0 1 0-12 0C6 15.3 12 21 12 21z"/><circle cx="12" cy="10.5" r="2.2"/>',
  voice: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  em: '<circle cx="6" cy="6" r="2.6"/><circle cx="18" cy="6" r="2.6"/><circle cx="12" cy="18" r="2.6"/><path d="M7.4 8.3 10.6 15.7M16.6 8.3 13.4 15.7"/>',
  hv: '<path d="M12 2.8 20 7v10l-8 4.2L4 17V7z M4 7l8 4.2L20 7M12 11.2v10"/>',
  // il timbro: un sigillo tondo con la sua riga
  stamps: '<circle cx="12" cy="9" r="4.6"/><path d="M9.6 13.2 8.5 18h7l-1.1-4.8M5 20.5h14"/>',
  pin: '<path d="M12 21s6-5.7 6-10.5a6 6 0 1 0-12 0C6 15.3 12 21 12 21z"/><circle cx="12" cy="10.5" r="2.2"/>',
};
function glyph(name, size = 18) {
  const span = document.createElement("span");
  span.className = "dk-glyph";
  span.innerHTML = `<svg viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${IC[name] || ""}</svg>`;
  return span;
}

/** LE SEZIONI, in ordine: chiave · stringa · pannello della conchiglia. */
export const SECTIONS = [
  ["sheet", "nav.sheet", "scheda"],
  ["units", "nav.units", "index"],
  ["finds", "nav.finds", "finds"],
  ["photos", "nav.photos", "photos-sec"],
  ["excavation", "nav.excavation", "excavation"],
  ["map", "nav.map", "map"],
  // LA MENSOLA DEI TIMBRI (1 dicembre 2026, `mensola.js`)
  ["stamps", "nav.stamps", "stamps"],
];

/** Quale sezione corrisponde al pannello che la conchiglia ha davanti. */
export function sectionOf(panel) {
  const hit = SECTIONS.find(([, , p]) => p === panel);
  return hit ? hit[0] : null;
}

/* ── DOVE SI APRE LA SCRIVANIA (MICRO, 14 novembre) ────────────────────────────
 *
 * Misurato da Cowork il 12 novembre: la conchiglia partiva con il pannello della
 * voce in ogni modo, e alla scrivania l'app si apriva su «Detta» con la striscia
 * e l'ispettore nascosti. Nel mockup v7.2 la scrivania si apre sulla Scheda.
 *
 * La sezione scelta si ricorda SUL DISPOSITIVO, accanto alla lingua
 * (`stratifield:locale.v1`): chi ricarica torna dove era. «voice» è «Detta». */
export const SECTION_KEY = "stratifield:section.v1";
const OPENABLE = ["voice", "sheet", "units", "finds", "photos", "excavation", "map",
                  "stamps"];

/** La sezione con cui la scrivania si apre. Pura.
 *  - `saved`: la sezione che chi usa il dispositivo ha scelto l'ultima volta
 *    (null al primo avvio, e quando si passa da «In campo» a «Scrivania»);
 *  - `hasDef`: una scheda è aperta;
 *  - `hasRecent`: la stanza ha un'unità toccata per ultima.
 *  La Scheda vale con la regola della sezione Scheda (`showSection("sheet")`):
 *  la scheda aperta, o l'unità toccata per ultima. Senza nessuna delle due,
 *  Unità — la Scheda aprirebbe una scheda vuota che nessuno ha chiesto. */
export function openingSection({ saved = null, hasDef = false, hasRecent = false } = {}) {
  if (OPENABLE.includes(saved) && saved !== "sheet") return saved;
  return hasDef || hasRecent ? "sheet" : "units";
}

/** La sezione da ricordare per il pannello che la conchiglia ha davanti. */
export function sectionToKeep(panel) {
  return panel === "voice" || panel === "work" ? "voice" : sectionOf(panel);
}

/* Ciò che la stanza ha, letto una volta per giro e tenuto qui: i conteggi
 * delle sezioni lo leggono. */
const known = { choices: null, places: null, stamps: null, levels: null, canPlace: null };

async function readJSON(path) {
  const seam = SG();
  if (!seam.request) return null;
  try {
    const answer = await seam.request(path, {});
    return answer.ok ? await answer.json() : null;
  } catch { return null; }
}

/** L'ORDINE NATURALE DEL NUMERO (revisione C.2): «US 9» prima di «US 10»,
 *  3009 prima di 3014; le unità senza numero dopo, per nome. Pura. */
export function byNumber(units) {
  const key = (u) => String(u.number || "");
  return (units || []).slice().sort((a, b) => {
    if (key(a) && !key(b)) return -1;
    if (!key(a) && key(b)) return 1;
    const ka = key(a) || String(a.name || a.id || "");
    const kb = key(b) || String(b.name || b.id || "");
    return ka.localeCompare(kb, undefined, { numeric: true, sensitivity: "base" });
  });
}

/** L'ELENCO BREVE IN CAMPO (MICRO il campo rifinito): da una parte le unità con
 *  un numero, in ordine naturale; dall'altra quelle senza, per nome. Alla
 *  scrivania (`split` falso) tutte insieme, per numero, come prima. Pura. */
export function shortList(units, split = true) {
  const all = byNumber(units);
  if (!split) return { listed: all, apart: [] };
  return { listed: all.filter((u) => u.number), apart: all.filter((u) => !u.number) };
}

/** Il perché di un bottone spento, in una riga grigia sotto (revisione C.4):
 *  il suggerimento al passaggio non c'è su un tablet, e chi non lo cerca non
 *  lo trova. */
export function whyLine(text) {
  const p = document.createElement("p");
  p.className = "why";
  p.textContent = text;
  return p;
}

/** I REPERTI della stanza: le unità di tipo reperto (SF, VSF, RSF — i tipi
 *  `…SpecialFind…` del datamodel, che il nodo riporta in `node_type`). Una
 *  SCHEDA MATERIALI (ICCD RA, TMA) questo nodo non la serve: lo stato vuoto lo
 *  dice, e non se ne inventa una. */
export function findsOf(units) {
  return (units || []).filter(isFind);
}

/** LA DEFINIZIONE DEI REPERTI che il nodo serve, o null (MICRO «le tre porte
 *  spente», 25 dicembre 2026): la prima della lista la cui unità è un reperto
 *  (`records.family === "find"`, che il nodo legge dalla ricetta e dal
 *  datamodel). Nessun nome fisso: una scheda reperti nuova, o di un'altra
 *  norma, accende «Nuova scheda reperti» perché il nodo la dichiara. Pura. */
export function findDefinition(listing) {
  return (listing || []).find((x) => x && x.records && x.records.family === "find"
                                     && x.saveable !== false) || null;
}

/** IL LIVELLO PROPOSTO per un luogo nuovo: il sito se la stanza non ne ha
 *  uno (un grafo per sito: si comincia da lì), altrimenti l'area, o il primo
 *  livello dopo il sito. Pura. */
export function defaultLevel(places, levels) {
  const keys = (levels || []).map((x) => x.level);
  const hasSite = (places || []).some((p) => p.level === "sito");
  if (!hasSite && keys.includes("sito")) return "sito";
  if (keys.includes("area")) return "area";
  return keys.find((k) => k !== "sito") || keys[0] || "";
}

/** I LUOGHI CHE POSSONO FARE DA PADRE, in ordine d'albero (il padre prima dei
 *  figli, fratelli per nome) e con la loro profondità. Pura. */
export function placeParents(places) {
  const all = places || [];
  const ids = new Set(all.map((p) => p.id));
  const kids = new Map();
  for (const p of all) {
    const key = p.parent && ids.has(p.parent) ? p.parent : "";
    if (!kids.has(key)) kids.set(key, []);
    kids.get(key).push(p);
  }
  const out = [];
  const seen = new Set();
  const walk = (key, depth) => {
    for (const p of (kids.get(key) || []).slice()
      .sort((a, b) => String(a.name).localeCompare(String(b.name), undefined, { numeric: true }))) {
      if (seen.has(p.id)) continue;
      seen.add(p.id);
      out.push({ id: p.id, name: p.name, level: p.level, depth });
      walk(p.id, depth + 1);
    }
  };
  walk("", 0);
  return out;
}

/** Le foto della stanza (da `/v1/room/choices`), con l'unità a cui sono
 *  legate se lo sono. */
function roomPhotos() {
  return ((known.choices && known.choices.photos) || []);
}

export function mount(shell) {
  const isDesk = () => shell.state.mode === "desktop";

  /* ── la barra: Scrivania / In campo, Detta ─────────────────────────────── */
  function paintBar() {
    const seg = $("posture-seg");
    if (seg) {
      seg.replaceChildren();
      seg.setAttribute("aria-label", t("mode.label"));
      seg.hidden = shell.state.mode === "phone";
      for (const [place, key] of [["desk", "mode.desk"], ["field", "mode.field"]]) {
        const b = el("button", { type: "button", text: t(key),
                                 "aria-pressed": String((place === "desk") === isDesk()) });
        b.dataset.place = place;
        b.addEventListener("click", () => shell.choosePlace(place));
        seg.append(b);
      }
    }
    const voice = $("bar-voice");
    if (voice) {
      voice.replaceChildren(glyph("voice", 16), el("span", { text: t("tab.dictate") }));
      voice.hidden = !isDesk();
      voice.setAttribute("aria-current", String(shell.state.panel === "voice"));
    }
  }

  /* ── le sezioni ────────────────────────────────────────────────────────── */
  function counts() {
    const units = room.units || [];
    return {
      sheet: "",
      // le unità SENZA i reperti, che hanno la loro sezione (MICRO 18 dicembre)
      units: room.read ? String(units.filter((u) => !isFind(u)).length) : "",
      finds: room.read ? String(findsOf(units).length) : "",
      photos: known.choices ? String(roomPhotos().length) : "",
      excavation: known.places ? String(known.places.length) : "",
      map: "",
      // i timbri che chiedono una persona (conflitti non visti, rifiutati);
      // se nessuno, quanti in tutto
      stamps: known.stamps && known.stamps.available
        ? String(shelfModel(known.stamps).needs || shelfModel(known.stamps).total || "") : "",
    };
  }

  function paintTabs() {
    const bar = $("desk-tabs");
    if (!bar) return;
    bar.hidden = !isDesk();
    if (bar.hidden) return;
    const n = counts();
    const here = shell.state.panel === "voice" ? null : sectionOf(shell.state.panel);
    bar.replaceChildren(...SECTIONS.map(([key, label]) => {
      const b = el("button", { type: "button", "data-sec": key,
                               "aria-current": String(here === key) },
        glyph(key), el("span", { text: t(label) }),
        el("span", { class: "cnt", text: n[key] }));
      b.addEventListener("click", () => shell.showSection(key));
      return b;
    }));
  }

  /* ── la striscia, fuori dalla Scheda ───────────────────────────────────── */
  function paintStrip() {
    const strip = $("desk-strip");
    if (!strip) return;
    strip.hidden = !isDesk() || shell.state.panel === "voice";
    if (strip.hidden) return;
    const sec = sectionOf(shell.state.panel);
    const onSheet = sec === "sheet";
    strip.dataset.sec = sec || "";
    $("desk-strip-sheet").hidden = !onSheet;
    const box = $("desk-strip-sec");
    box.hidden = onSheet;
    if (onSheet) return;
    const where = SG().where ? SG().where() : null;
    const ctx = (where && where.room) || t("room.local");
    // «NUOVA SCHEDA REPERTI» (25 dicembre 2026, decisione di E.D.): accesa
    // quando il nodo serve una definizione di reperto (`findDefinition`); apre
    // una scheda nuova di quella definizione, come «Nuova US» la sua
    const findDef = findDefinition(shell.listing());
    const action = {
      units: ["act.new_unit", () => shell.newUnit()],
      photos: ["act.add_photos", () => { const c = $("camera"); if (c) c.click(); }],
      finds: findDef ? ["act.new_find", () => shell.newFind(findDef.id)] : null,
      excavation: ["act.new_area", () => askPlace()],
    }[sec];
    box.replaceChildren(
      el("div", { class: "unitname" },
        el("h1", { text: t(SECTIONS.find(([k]) => k === sec)?.[1] || "") }),
        el("span", { class: "ctx", text: ctx })),
      el("span", { class: "grow" }));
    // «Nuova area» spenta, con la frase, per chi nella stanza non scrive (o se
    // il nodo non sa i livelli); il nodo lo dice in `GET /v1/room/places`
    const placeWhy = sec !== "excavation" ? ""
      : known.canPlace === false ? t("exc.cannot_write")
      : (known.levels && !known.levels.length) ? t("exc.cannot") : "";
    if (action && placeWhy) {
      const b = el("button", { type: "button", class: "primary", "data-act": action[0],
                               text: t(action[0]), disabled: true, title: placeWhy });
      box.append(el("span", { class: "withwhy" }, b, whyLine(placeWhy)));
    } else if (action) {
      box.append(el("button", { type: "button", class: "primary", "data-act": action[0],
                                text: t(action[0]), onclick: action[1] }));
    } else if (sec === "finds") {
      // L'AZIONE CHE NON C'È SI DICE, non si finge: un nodo che non serve
      // nessuna definizione di reperto non sa compilarne una.
      const why = t("finds.cannot");
      const b = el("button", { type: "button", class: "primary", "data-act": "act.new_find",
                               text: t("act.new_find"), disabled: true, title: why });
      box.append(el("span", { class: "withwhy" }, b, whyLine(why)));
    }
  }

  /* ── la colonna: «In questa stanza» ────────────────────────────────────── */
  /* PER NUMERO (15 novembre, revisione C.2): l'ordine «toccate più di
   * recente» non si vedeva — 25, 13, 500, 501, 42, 24 — e una colonna senza
   * un criterio leggibile non si scorre, si cerca. Adesso è l'ordine naturale
   * del numero (3009 prima di 3014, US 9 prima di US 10), detto
   * nell'intestazione, e TUTTE le unità della stanza (la colonna scorre);
   * l'unità aperta resta evidenziata. Sul tablet in campo è la stessa colonna,
   * l'elenco breve del mockup a sinistra della scheda. */
  function paintInRoom() {
    const box = $("nav-inroom-box");
    if (!box) return;
    box.hidden = shell.state.mode === "phone";
    if (box.hidden) return;
    const head = $("nav-inroom-title");
    if (head) head.replaceChildren(t("nav.inroom"), " ",
      el("span", { class: "sub", text: `· ${t("nav.by_number")}` }));
    const host = $("nav-inroom");
    // UN'UNITÀ IN UNA FAMIGLIA (MICRO 18 dicembre): alla scrivania i reperti
    // stanno in Materiali e qui no; in campo in fondo, sotto la loro riga
    const all = room.units || [];
    const units = all.filter((u) => !isFind(u));
    const finds = isDesk() ? [] : byNumber(findsOf(all));
    const listing = shell.listing();
    host.replaceChildren();
    if (!units.length && !finds.length) {
      host.append(el("p", { class: "hint", text: room.read ? t("index.empty") : "…" }));
      return;
    }
    // IN CAMPO L'ELENCO È BREVE (MICRO il campo rifinito, 15 novembre): le
    // unità con un numero, per numero; quelle senza (`1.1.US1`, `1.US2`…
    // importate) non si mescolano alle altre: stanno IN FONDO, sotto una riga
    // grigia che le conta, col loro nome e il segno «senza numero» — si aprono
    // e si scrivono dal loro id (MICRO senza numero si scrive). Alla scrivania
    // tutte in una colonna, le senza numero in fondo (`byNumber`).
    const { listed, apart } = shortList(units, !isDesk());
    let target = host;
    const row = (u) => {
      const declared = u.scheda && u.scheda.template;
      const item = listing.find((x) => x.id === declared)
        || listing.find((x) => shell.state.def && x.id === shell.state.def.id)
        || listing[0];
      const total = item ? Number(item.fields) || 0 : 0;
      // un'unità aperta DAL SUO ID è quella col suo id, non quella col numero
      // che qualcuno sta scrivendo nella testata (15 novembre)
      const current = shell.state.panel === "scheda"
        && (shell.state.byId ? shell.state.nodeId === u.id
                             : Boolean(u.number && !opensById(u) && u.number === shell.state.us));
      const b = el("button", { type: "button", class: "navitem", "data-unit": u.id,
                               "aria-current": String(Boolean(current)) },
        el("span", { text: unitLabel(u, shell.prefix(u)) }, u.number ? null : noNumberTag(t)),
        // in campo l'elenco breve dice solo l'unità, come nel mockup
        isDesk() ? el("span", { class: "count", text: total ? `${u.fields || 0}/${total}` : String(u.fields || 0) }) : null);
      b.addEventListener("click", () => shell.openUnit(u));
      target.append(b);
    };
    for (const u of listed) row(u);
    if (apart.length) {
      const more = el("div", { class: "inroom-apart" },
        el("p", { class: "inroom-apart-head", text: t("nav.unnumbered", { n: apart.length }) }));
      host.append(more);
      target = more;
      for (const u of apart) row(u);
    }
    if (finds.length) {
      const more = el("div", { class: "inroom-apart inroom-finds" },
        el("p", { class: "inroom-apart-head", text: `${t("nav.finds")} · ${finds.length}` }));
      host.append(more);
      target = more;
      for (const u of finds) row(u);
    }
  }

  /* ── l'ispettore, fuori dalla Scheda: «Altrove» ────────────────────────── */
  function elsewhere() {
    const where = SG().where ? SG().where() : null;
    const sec = el("section", { class: "fo-apri dk-elsewhere" },
      el("p", { class: "fo-eyebrow", text: t("insp.elsewhere") }));
    const roomName = where && where.room;
    // EMSTUDIO IN DUE STRADE (23 dicembre 2026): «(app)» e «(web)», quella in
    // evidenza prima — sul telefono e sul tablet la web (`mappa.js::emStudioWays`)
    const rows = [
      ...emStudioWays().map((w) => ["emstudio", w.key, "em", w.way, w.preferred]),
      ["heriverse", "act.open_hv", "hv", ""],
      ["pyarchinit", "act.open_pyarchinit", "pin", ""],
    ];
    let said = "";
    for (const [tool, key, ic, way, preferred] of rows) {
      const b = el("button", { type: "button", class: "dk-open" + (preferred ? " em-preferred" : ""),
                               "data-open": tool },
        glyph(ic, 16), el("span", { text: t(key) }));
      if (way) b.dataset.way = way;
      // GLI STESSI DELLA MAPPA, STESSA LOGICA (`mappa.js::openIn`): EMStudio
      // vuole una stanza; Heriverse non ha ancora un indirizzo misurato;
      // PyArchInit apre un LUOGO o un'unità, quindi dalla Scheda o dalla mappa.
      if (tool === "emstudio" && roomName) {
        b.addEventListener("click", () => openIn("emstudio", null, null, way));
      } else {
        b.disabled = true;
        b.title = t(tool === "emstudio" ? "map.open_noroom"
                    : tool === "heriverse" ? "map.heriverse_none" : "insp.open_pick");
      }
      sec.append(b);
      // IL PERCHÉ SI LEGGE SENZA PASSARCI SOPRA (revisione C.4), una volta
      // sola per le due strade di EMStudio
      if (b.disabled && b.title !== said) sec.append(whyLine(b.title));
      if (b.disabled) said = b.title;
    }
    return sec;
  }

  function paintInspector() {
    const insp = $("desk-insp");
    if (!insp) return;
    insp.hidden = !isDesk() || shell.state.panel === "voice";
    if (insp.hidden) return;
    if (sectionOf(shell.state.panel) === "sheet") return;   // lo dipinge il Foglio
    insp.replaceChildren(elsewhere());
  }

  /* ── i tre pannelli nuovi ──────────────────────────────────────────────── */
  async function paintFinds() {
    const host = $("finds");
    const findDef = findDefinition(shell.listing());
    // la stanza si legge se non è ancora stata letta: aperta per prima,
    // Materiali diceva «nessun reperto» con i reperti nella stanza
    if (!room.read) await loadRoom();
    const finds = byNumber(findsOf(room.units));
    const wrap = el("div", { class: "sheetwrap" });
    if (!finds.length) {
      wrap.append(el("div", { class: "dk-empty" },
        glyph("finds", 28),
        el("h2", { text: t("finds.none") }),
        // la frase dice il vero sul nodo: se serve una scheda dei reperti, quale
        el("p", { text: findDef
          ? t("finds.none_served", { std: standardName(findDef, SG().locale) })
          : t("finds.none_note") })));
    } else {
      const rows = finds.map((u) => el("tr", { "data-unit": u.id, onclick: () => shell.openUnit(u) },
        el("td", { class: "id", text: unitLabel(u, shell.prefix(u)) },
           u.number ? null : noNumberTag(t)),
        el("td", { text: u.node_type }),
        el("td", { text: u.definition || u.description || "" }),
        el("td", { text: (u.area || []).join(", ") })));
      wrap.append(el("div", { class: "scroller" }, el("table", { class: "tbl" },
        el("thead", {}, el("tr", {},
          el("th", { text: t("col.unit") }), el("th", { text: t("col.class") }),
          el("th", { text: t("col.definition") }), el("th", { text: t("col.area") }))),
        el("tbody", {}, ...rows))));
    }
    host.replaceChildren(wrap);
    paintTabs();
  }

  //: il filtro delle foto (Tutte · US n · non legate), che resta fra un giro e l'altro
  let photoFilter = "all";
  // LO SCATTO DENTRO LA STANZA SI VEDE (22 dicembre 2026, iPhone sul banco):
  // «Aggiungi foto» apre la stessa fotocamera della dettatura, e la foto si
  // ridisegnava solo nella striscia della dettatura, nascosta. Ogni cambiamento
  // delle foto (scatto, invio, arrivo, scarto) ridisegna anche questa sezione.
  onPhotos(() => {
    const sec = $("photos-sec");
    if (sec && !sec.hidden) return paintPhotoSection();
    return undefined;
  });
  async function paintPhotoSection() {
    const host = $("photos-sec");
    known.choices = (await readJSON("/v1/room/choices")) || known.choices;
    const wrap = el("div", { class: "sheetwrap" });
    // IN CAMPO la sezione è la voce «Foto»: scattare in cima, a un tocco (alla
    // scrivania lo stesso gesto è l'azione della striscia)
    if (!isDesk()) {
      wrap.append(el("button", { type: "button", class: "primary fld-shoot", "data-act": "act.add_photos",
                                 text: t("act.add_photos"),
                                 onclick: () => { const c = $("camera"); if (c) c.click(); } }));
    }
    // LA SERIE PER LA FOTOGRAMMETRIA (23 dicembre 2026, `serie.js`): in campo
    // «Nuova serie» accanto allo scatto singolo; le serie di questo dispositivo
    // che non sono ancora entrate nella stanza, con «Riprendi»
    wrap.append(paintSeriesBlock());
    // I MODELLI 3D IN UNA SEZIONE LORO (23 dicembre 2026): non fra le foto
    const models = (known.choices && known.choices.models) || [];
    if (models.length) wrap.append(paintModels(models));
    // 1 · QUELLE DI QUESTO DISPOSITIVO, che aspettano: ciò che fa `photos.js`
    const waiting = el("div", { class: "waiting dk-waiting" });
    wrap.append(waiting);
    try {
      await paintPhotos(waiting, SG(), { proposeUs: () => shell.state.us || "",
                                         units: () => room.units || [],
                                         targets: () => [((room.choices || {}).targets || []),
                                                         ((known.choices || {}).targets || [])]
                                           .reduce((a, b) => (b.length > a.length ? b : a)),
                                         reload: () => loadRoom() });
    }
    catch { /* nessun archivio sul dispositivo */ }
    // 2 · QUELLE DELLA STANZA, legate a un'unità o no
    const photos = roomPhotos();
    const unitName = (id) => {
      const u = (room.units || []).find((x) => x.id === id);
      if (u) return unitLabel(u, shell.prefix(u));
      // un documento, un luogo, un reperto: il nome come è scritto (23 dic)
      const p = photos.find((x) => x.unit === id && x.unit_name);
      return p ? p.unit_name : "";
    };
    const linkedTo = [...new Set(photos.map((p) => p.unit).filter(Boolean))];
    const bar = el("div", { class: "filters" });
    const chip = (value, text) => {
      const b = el("button", { type: "button", class: "indice-chip", "data-pf": value,
                               "aria-pressed": String(photoFilter === value), text });
      b.addEventListener("click", () => { photoFilter = value; void paintPhotoSection(); });
      bar.append(b);
    };
    chip("all", t("photos.all"));
    // un nodo che l'elenco non tiene (un documento importato come US): la coda
    // dell'id, non un uuid intero che riempie la riga
    for (const id of linkedTo) chip(id, unitName(id) || `…${id.slice(-6)}`);
    chip("none", t("photos.unlinked"));
    wrap.append(bar);
    const shown = photos.filter((p) => photoFilter === "all"
      || (photoFilter === "none" ? !p.unit : p.unit === photoFilter));
    if (!photos.length) {
      wrap.append(el("div", { class: "dk-empty" }, glyph("photos", 28),
        el("h2", { text: t("photos.none") }), el("p", { text: t("photos.none_note") })));
    } else {
      // «RITIRA» (23 dicembre 2026) a chi può: chi l'ha mandata, o chi ha il
      // ruolo nella stanza (`can_retract`, dal nodo); il pannello sotto la griglia
      const pannello = el("div", { class: "shot-panel" });
      pannello.hidden = true;
      const chiudi = () => { pannello.hidden = true; pannello.replaceChildren(); };
      wrap.append(el("div", { class: "pgrid" }, ...shown.map((p) => {
        const cap = el("div", { class: "cap" }, el("span", { text: p.name }),
          el("span", { text: p.unit ? (unitName(p.unit) || `…${p.unit.slice(-6)}`) : "—" }));
        if (p.can_retract) {
          const b = el("button", { type: "button", class: "shot-retract", "data-photo": p.id,
                                   text: t("photos.retract"), title: t("photos.retract.title") });
          b.addEventListener("click", () => askRetract(pannello, SG(),
            { sha256: p.sha256, node_id: p.id, verified: p.verified },
            { chiudi }));
          cap.append(b);
        }
        // LA MINIATURA DAL NODO (23 dicembre 2026): la casella col formato
        // finché non arriva, e se il nodo non ne ha una
        const formato = el("span", { text: (p.name.split(".").pop() || "").toUpperCase() });
        fillThumb(formato, SG(), p.sha256 || p.url);
        return el("div", { class: "ph" + (p.unit ? "" : " nolink"), title: p.url },
          el("div", { class: "img" }, formato),
          cap);
      })), pannello);
    }
    host.replaceChildren(wrap);
    paintTabs();
  }

  /* ── i modelli 3D (MICRO la serie vista dall'iPad, 23 dicembre 2026) ────
   *
   * Il modello stava fra le «Foto» (Foto · 2), un riquadro grigio col bottone
   * «ritira». È un prodotto DERIVATO della serie: qui ha la sua sezione e la
   * sua etichetta — motore, data, da quale serie e per quali US (il nodo la
   * legge dal grafo, `app/serie.py::models_of`).
   *
   * RITIRA (MICRO 23 dicembre 2026, proposta approvata da E.D.) a chi il nodo
   * dice (`can_retract`): escono il modello e la sua registrazione, la serie
   * resta. COLLOCATO O DA COLLOCARE (decisione di E.D., 23 dic): un modello
   * senza scala misurata è un documento da trascinare nello spazio 3D in
   * EMStudio; la scheda lo dice, con «Apri in EMStudio» (`app/modello.py`). */
  function paintModels(models) {
    const sec = el("section", { class: "models-sec", "data-models": String(models.length) },
      el("h3", { class: "serie-title-room models-title", text: `${t("models.title")} · ${models.length}` }));
    const lang = document.documentElement.lang || undefined;
    const when = (at) => {
      const d = at ? new Date(at) : null;
      return d && !Number.isNaN(d.getTime())
        ? d.toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" }) : "";
    };
    sec.append(el("div", { class: "pgrid mgrid" }, ...models.map((m) => {
      const box = el("div", { class: "img model-box", "data-model": m.id },
        el("span", { text: "GLB" }));
      const kind = m.source === "lidar" ? t("models.scan.lidar") : t("models.kind");
      const units = (m.units || []).map((u) => u.name).filter(Boolean).join(", ");
      const lines = [
        [t(m.source === "lidar" ? "models.app" : "models.engine"), [m.engine, when(m.at)].filter(Boolean).join(" · ")],
        [t("models.series"), m.series ? m.series.name : ""],
        [t("models.units"), units],
      ].filter(([, v]) => v);
      // IL MODELLO SI GUARDA (punto 2): l'anteprima nella casella, e sotto
      // «Guarda a tutto schermo» e «Scarica il glb» (`modelli.js`)
      const actions = el("div", { class: "model-actions" });
      void mountModel(box, actions, SG(), m, t);
      // LA CARTA D'IDENTITÀ (27 dicembre 2026): chi l'ha fatto, quando, come,
      // con che cosa, che cosa rappresenta — letta da s3Dgraphy sul nodo
      const nomiUS = Object.fromEntries((m.units || []).map((u) => [u.id, u.name]));
      const voci = cardRows(m.card, t, (id) => {
        if (nomiUS[id]) return nomiUS[id];
        const u = (room.units || []).find((x) => x.id === id);
        return u ? unitLabel(u, shell.prefix(u)) : id;
      });
      const carta = voci.length ? el("div", { class: "model-card-box" },
        el("div", { class: "model-card-h", text: t("models.card.heading") }),
        el("dl", { class: "model-card" }, ...voci.flatMap((r) => [
          el("dt", { "data-card": r.key, text: r.label }),
          // DA DOVE VIENE (s3Dgraphy dev242, `field_sources` nel grafo): «dal
          // file» o «detto», accanto al valore; la riga «dal file» lo è già
          el("dd", { "data-card": r.key, "data-src": r.src || "" }, r.text,
             r.src && r.key !== "raw"
               ? el("span", { class: "card-src", "data-src": r.src, text: t(`models.card.src.${r.src}`) })
               : null)]))) : null;
      const daCollocare = m.placement === "to_place";
      const ritirata = withdrawnLine(m.card, t, when);
      // LE QUATTRO COMPONENTI (26 dicembre 2026): da dove vengono scala,
      // orizzontamento, orientamento e posizione (`modelli.js::componentRows`)
      const componenti = el("ul", { class: "model-comps" }, ...componentRows(m.components, t).map((r) =>
        el("li", { class: "model-comp", "data-comp": r.key, "data-state": r.state },
          el("i", { text: r.label }), el("span", { text: r.text }))));
      const dove = el("div", { class: "model-place", "data-placement": m.placement || "" },
        el("span", { class: "model-place-tag", text: t(daCollocare ? "models.to_place" : "models.placed") }),
        componenti,
        // LA COLLOCAZIONE RITIRATA (s3Dgraphy dev243): chi, quando e
        // perché, come la storia del modello la tiene (`modelli.js::withdrawnLine`)
        ritirata ? el("span", { class: "model-withdrawn", "data-withdrawn": m.card.withdrawn.placement,
                                title: m.card.withdrawn.why || "", text: ritirata }) : null,
        daCollocare ? el("span", { class: "hint", text: t("models.to_place.how") }) : null);
      // «APRI IN EMSTUDIO», app e web, quella in evidenza prima: lì si colloca
      const nodo = { id: m.document || m.id, name: m.name };
      const studio = el("div", { class: "model-open" }, ...emStudioWays().map((w) => el("button", {
        type: "button", class: "dk-open model-em" + (w.preferred ? " em-preferred" : ""),
        "data-way": w.way, text: t(w.key),
        onclick: () => openIn("emstudio", nodo, null, w.way) })));
      const pannello = el("div", { class: "shot-panel model-panel" });
      pannello.hidden = true;
      const chiudi = () => { pannello.hidden = true; pannello.replaceChildren(); };
      const ritira = m.can_retract
        ? el("button", { type: "button", class: "shot-retract model-retract", "data-model": m.id,
                         text: t("models.retract"), title: t("models.retract.title"),
                         onclick: () => askRetractModel(pannello, SG(), m,
                           { chiudi, fatto: () => { void paintPhotoSection(); } }) })
        : null;
      return el("div", { class: "ph model", "data-model": m.id, title: m.name },
        box,
        el("div", { class: "mcap" },
          el("b", { text: kind }),
          ...lines.map(([k, v]) => el("span", { class: "mline" },
            el("i", { text: `${k} ` }), el("span", { text: v }))),
          carta, dove, actions, studio, ritira, pannello));
    })));
    return sec;
  }

  /* ── le serie per la fotogrammetria ──────────────────────────────────── */
  serie.onChange(() => {
    const sec = $("photos-sec");
    if (sec && !sec.hidden && !document.querySelector(".serie-cam")) return paintPhotoSection();
    return undefined;
  });
  // UNA SERIE INTERROTTA RIPRENDE: al rientro della rete, e poco dopo l'avvio
  // (quando la firma c'è)
  window.addEventListener("online", () => { void serie.resume(SG()); });
  setTimeout(() => { if (SG().signed) void serie.resume(SG()); }, 4000);

  function openCamera(id) {
    void serie.camera(SG(), id, { onClosed: () => { void paintPhotoSection(); } });
  }

  function paintSeriesBlock() {
    const block = el("div", { class: "serie-block" });
    const panel = el("div", { class: "serie-panel" });
    if (!isDesk()) {
      // A FREDDO la stanza può non essere ancora letta: si rilegge, come fa
      // «altro numero», e il pannello offre le sue unità
      block.append(el("button", { type: "button", class: "fld-serie", text: t("serie.new"),
        onclick: async () => {
          if (!room.read) await loadRoom();
          serie.newPanel(panel, SG(), {
            units: byNumber((room.units || []).filter((u) => !isFind(u))),
            label: (u) => unitLabel(u, shell.prefix(u)),
            onOpen: (s) => { panel.replaceChildren(); openCamera(s.id); },
            onCancel: () => panel.replaceChildren() });
        } }));
    }
    // UNA SCANSIONE LIDAR (26 dicembre 2026): il file che l'app esporta entra
    // come modello della stanza, dal telefono e dalla scrivania
    if (!SG().readOnly) {
      block.append(el("button", { type: "button", class: "fld-scan", text: t("models.scan.import"),
        onclick: async () => {
          if (!room.read) await loadRoom();
          scanPanel(panel, SG(), {
            units: byNumber((room.units || []).filter((u) => !isFind(u))),
            label: (u) => unitLabel(u, shell.prefix(u)),
            done: () => { void paintPhotoSection(); } });
        } }));
    }
    block.append(panel);
    // LE SERIE DELLA STANZA, una riga ciascuna (punto 6): qui sul telefono e
    // alla scrivania, con «Ricostruisci» e lo stato del lavoro
    const stanza = el("div", { class: "serie-roomlist" });
    serie.paintRoomSeries(stanza, SG(), (known.choices && known.choices.series) || [], {
      readOnly: Boolean(SG().readOnly),
      reload: async () => { known.choices = (await readJSON("/v1/room/choices")) || known.choices;
                            void paintPhotoSection(); } });
    const mie = serie.pending();
    if (mie.length) {
      block.append(el("div", { class: "serie-rows serie-local" }, ...mie.map((s) => {
        const row = el("div", { class: "serie-row", "data-serie": s.id });
        const stato = s.closed ? t("serie.state.delivering") : t("serie.state.open");
        row.append(el("div", { class: "serie-main" },
          el("b", { text: s.name || t("serie.unnamed") }),
          el("span", { class: "serie-meta", text: [s.subjects.map((u) => u.name).join(", "), stato,
                                                   serie.markersLine(s.markers, s.crs, t)]
            .filter(Boolean).join(" · ") }),
          s.said ? el("span", { class: "serie-said hint", text: s.said }) : null));
        const conta = el("span", { class: "serie-n" });
        void listSeries(s.id).then((v) => {
          conta.textContent = t(v.length === 1 ? "serie.count.one" : "serie.count.many", { n: v.length });
        });
        row.append(conta);
        row.append(el("button", { type: "button", class: "serie-resume",
          text: s.closed ? t("serie.retry") : t("serie.resume"),
          onclick: () => (s.closed ? void serie.close(SG(), s.id).then(() => paintPhotoSection())
                                   : openCamera(s.id)) }));
        return row;
      })));
    }
    block.append(stanza);
    return block;
  }

  /* «NUOVA AREA» (25 dicembre 2026): il modulo sta in cima alla sezione Scavo
   * finché si compila. I livelli e il loro piano li dice il nodo (dal datamodel
   * di s3Dgraphy, `app/luoghi.py`); il padre si sceglie fra i luoghi della
   * stanza. Un grafo per sito: il sito è la radice, ogni altro luogo sta dentro
   * un luogo. */
  let placeForm = false;
  function askPlace() {
    placeForm = true;
    if (shell.state.panel !== "excavation") void shell.showSection("excavation");
    else void paintExcavation();
  }

  function placeAsk(places, levels) {
    const lang = SG().locale || "en";
    const name = el("input", { id: "place-name", type: "text", autocomplete: "off",
                               spellcheck: "false" });
    const level = el("select", { id: "place-level" });
    const parent = el("select", { id: "place-parent" });
    const said = el("p", { class: "hint", id: "place-said", "aria-live": "polite" });
    const hasSite = places.some((p) => p.level === "sito");
    for (const lv of levels) {
      const o = el("option", { value: lv.level,
                               text: (lv.labels && (lv.labels[lang] || lv.labels.en)) || lv.level });
      level.append(o);
    }
    level.value = defaultLevel(places, levels);
    const LV = { sito: "lvl.site", area: "lvl.area", saggio: "lvl.trench",
                 settore: "lvl.sector", quadrato: "lvl.square" };
    const fillParents = () => {
      const root = level.value === "sito";
      parent.replaceChildren();
      parent.disabled = root;
      if (root) {
        parent.append(el("option", { value: "", text: t("exc.parent_root") }));
        return;
      }
      for (const p of placeParents(places)) {
        parent.append(el("option", { value: p.id,
                                     text: `${"· ".repeat(p.depth)}${p.name} (${t(LV[p.level] || "lvl.place")})` }));
      }
    };
    fillParents();
    level.addEventListener("change", fillParents);
    const create = el("button", { type: "submit", class: "primary", id: "place-create",
                                  text: t("exc.create") });
    const cancel = el("button", { type: "button", class: "ghost", id: "place-cancel",
                                  text: t("exc.cancel"),
                                  onclick: () => { placeForm = false; void paintExcavation(); } });
    const form = el("form", { class: "place-form", id: "place-form" },
      el("h3", { text: t("act.new_area") }),
      el("label", { for: "place-name", text: t("exc.name") }), name,
      el("label", { for: "place-level", text: t("exc.level") }), level,
      el("label", { for: "place-parent", text: t("exc.parent") }), parent,
      el("p", { class: "hint", text: hasSite ? t("exc.one_site") : t("exc.site_first") }),
      el("div", { class: "place-actions" }, create, cancel), said);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!name.value.trim()) { said.textContent = t("exc.name_needed"); name.focus(); return; }
      create.disabled = true;
      let answer;
      try {
        answer = await SG().post("/v1/room/places",
                                 { name: name.value, level: level.value, parent: parent.value || "" });
      } catch (err) {
        answer = { ok: false, message: (err && err.message) || t("index.unreachable") };
      }
      create.disabled = false;
      if (answer && answer.ok) {
        placeForm = false;
        SG().show(true, answer.message || "");
        await paintExcavation();
        paintStrip();
      } else {
        said.textContent = (answer && answer.message) || t("index.unreachable");
      }
    });
    queueMicrotask(() => name.focus());
    return form;
  }

  async function paintExcavation() {
    const host = $("excavation");
    const read = await readJSON("/v1/room/places");
    known.places = read ? read.places || [] : known.places;
    if (read) { known.levels = read.levels || []; known.canPlace = read.can_create !== false; }
    const places = known.places || [];
    const levels = known.levels || [];
    const wrap = el("div", { class: "sheetwrap" });
    if (placeForm && levels.length && known.canPlace !== false) wrap.append(placeAsk(places, levels));
    if (!places.length) {
      wrap.append(el("div", { class: "dk-empty" }, glyph("excavation", 28),
        el("h2", { text: t("exc.none") }),
        el("p", { text: t(levels.length ? "exc.none_note" : "exc.cannot") })));
      host.replaceChildren(wrap);
      paintTabs();
      paintStrip();
      return;
    }
    const kids = new Map();
    for (const p of places) {
      const key = p.parent || "";
      if (!kids.has(key)) kids.set(key, []);
      kids.get(key).push(p);
    }
    const LV = { sito: "lvl.site", area: "lvl.area", saggio: "lvl.trench",
                 settore: "lvl.sector", quadrato: "lvl.square" };
    const branch = (parent, depth) => {
      const list = (kids.get(parent) || []).slice()
        .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
      if (!list.length) return null;
      const ul = el("ul", { class: depth ? "" : "tree" });
      for (const p of list) {
        const row = el("button", { type: "button", class: "node", "data-place": p.id },
          el("span", { class: "lv", text: t(LV[p.level] || "lvl.place") }),
          el("span", { class: "nm", text: p.name }),
          el("span", { class: "cnt", text: p.units ? t("exc.units", { n: p.units }) : "" }));
        // UN LUOGO APRE L'ELENCO FILTRATO su di lui, come un saggio della mappa
        row.addEventListener("click", () => shell.unitsIn(p));
        ul.append(el("li", {}, row, branch(p.id, depth + 1)));
      }
      return ul;
    };
    // i luoghi funzionali (ambienti) non hanno un genitore: in fondo, a parte
    wrap.append(el("p", { class: "hint", text: t(levels.length ? "exc.tree_note" : "exc.read_only") }),
                branch("", 0));
    host.replaceChildren(wrap);
    paintTabs();
    paintStrip();
  }

  /* ── la mensola dei timbri ─────────────────────────────────────────────
   * Legge `GET /v1/stamps` (firmata, sola lettura); i gesti passano dalle
   * rotte della dispensa. Alla scrivania con le due versioni affiancate; sul
   * telefono e sul tablet la forma compatta, nella grafica del campo. */
  async function act(path, done) {
    const seam = SG();
    let said = "";
    try {
      const r = await seam.request(path, { method: "POST" });
      const body = await r.json().catch(() => ({}));
      said = r.ok ? (body.message || t(done)) : (body.detail || String(r.status));
    } catch (e) { said = t("stamps.cannot", { why: e.message || "" }); }
    await paintStamps(said);
  }

  const shelfActions = {
    retry: (ref) => act(`/v1/stamps/${String(ref).replace(/^sha256:/, "")}/retry`, "stamps.done.retry"),
    leave: (ref) => act(`/v1/stamps/${String(ref).replace(/^sha256:/, "")}/leave`, "stamps.done.leave"),
    deliver: () => act("/v1/room/deliver", "f.delivering"),
  };

  async function paintStamps(said = "") {
    const host = $("stamps");
    if (!host || host.hidden) return;
    let answer = null;
    let why = "";
    try {
      const r = await SG().request("/v1/stamps", {});
      answer = await r.json().catch(() => null);
      if (!r.ok) { why = (answer && answer.detail) || String(r.status); answer = null; }
    } catch (e) { why = e.message || ""; }
    if (!answer) {
      host.replaceChildren(el("div", { class: "stamps" },
        el("p", { class: "hint", text: t("stamps.cannot", { why }) })));
      return;
    }
    known.stamps = answer;
    paintShelf(document, host, answer, t, shelfActions,
               { compact: !isDesk(), said });
    paintTabs();
  }

  async function paintPanel(panel) {
    if (panel === "stamps") return paintStamps();
    if (panel === "finds") return paintFinds();
    if (panel === "photos-sec") return paintPhotoSection();
    if (panel === "excavation") return paintExcavation();
    return null;
  }

  /** Tutto ciò che dipende dalla sezione davanti e dal modo. */
  function paint() {
    paintBar();
    paintTabs();
    paintStrip();
    paintInRoom();
    paintInspector();
  }

  // i conteggi di Foto e Scavo, una volta all'avvio (e a ogni Foto/Scavo aperti)
  async function warm() {
    const [c, p, s] = await Promise.all([readJSON("/v1/room/choices"),
                                         readJSON("/v1/room/places"),
                                         readJSON("/v1/stamps")]);
    if (c) known.choices = c;
    if (p) { known.places = p.places || []; known.levels = p.levels || []; known.canPlace = p.can_create !== false; }
    if (s) known.stamps = s;
    paintTabs();
  }

  return { paint, paintPanel, paintTabs, paintInRoom, warm, known, paintStamps };
}
