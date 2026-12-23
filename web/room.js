/* Dove scrive chi è firmato, e con quale ruolo — visto dalla pagina.
 *
 * ════════════════════════════════════════════════════════════════════════════
 * ## PERCHE' UNA SUPERFICIE E NON SOLO UNA ROTTA
 *
 * Un nodo che ha cambiato stanza e non lo mostra e' la stessa famiglia di
 * difetti di tutta questa settimana: il lavoro finisce in un posto e chi lo
 * detta crede sia finito in un altro. Le due domande che decidono se quello che
 * scrivi conta sono **dove sei** e **chi sei**, e l'intestazione le tiene
 * accanto da sempre — `#room-name` esisteva nel DOM dal 23 settembre e nessuno
 * lo riempiva.
 *
 * ## E PERCHE' NELLA COLONNA E NON SOTTO IL BOTTONE GRANDE
 *
 * La regola del telefono di questo progetto: *UI minimale, niente che inviti a
 * uscire dall'app*. Puntare il nodo a una stanza e' un gesto raro — si fa una
 * volta la mattina — mentre dettare e fotografare si fanno tutto il giorno.
 * Quello che si fa una volta sta dietro; quello che si fa sempre sta davanti.
 *
 * Il NOME della stanza pero' sta davanti, nell'intestazione, perche' quello si
 * legge in continuazione: e' la riga che dice se stai scrivendo dove credi.
 *
 * ## DAL 25 OTTOBRE IL POSTO È DI CHI FIRMA, NON DEL NODO
 *
 * Il nodo ha uno scrivano per persona e stanza (`app/scrivani.py`), e il posto
 * lo tiene QUESTA PAGINA (`SG.where`) e lo manda con ogni richiesta. «Scrivi
 * qui» non sposta più il nodo di nessun altro: prova la porta per chi è
 * firmato, e se si apre il posto si ricorda. La risposta dice anche il RUOLO,
 * che è la stanza a decidere (`GET /v1/room`): la pagina lo mostra e basta.
 */

import { BURSTS, SEATED, makeSeatKeeper, makeWhoPoller, paintWho, seatMode,
         setSeatMode, sinceIso } from "./chi.js";

const $ = (id) => document.getElementById(id);
const SG = () => window.SG || {};

/* ── il posto e la stanza (1 dicembre 2026, `chi.js`) ─────────────────────
 *
 * Due oggetti di modulo e non di pannello: il pannello si ridisegna a ogni
 * battito (8 s), e un interruttore o una lista che rinascessero a ogni battito
 * perderebbero lo stato — la lista aperta si richiuderebbe, il rinnovo
 * ripartirebbe da capo. */
const timers = { set: (f, ms) => setTimeout(f, ms), clear: (h) => clearTimeout(h) };
let seat = null;
let who = null;

/** Il rinnovo della dichiarazione «seduto», costruito una volta. */
function seatKeeper() {
  if (seat) return seat;
  seat = makeSeatKeeper({
    timers,
    send: async (mode) => {
      const r = await SG().request("/v1/room/seat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }) });
      return r.ok ? r.json() : null;
    },
    // MI ALZO. Alla chiusura della pagina non c'è tempo per rinnovare un token:
    // si usa quello che c'è, e `keepalive` lascia partire la richiesta anche
    // mentre la pagina se ne va. Se non arriva, la dichiarazione scade da sé.
    leave: () => {
      const seam = SG();
      try {
        fetch(seam.node + "/v1/room/seat", {
          method: "DELETE", keepalive: true, headers: seam.headers() });
      } catch { /* scade da sé */ }
    },
  });
  // la pagina che se ne va si alza; quella che torna (bfcache) si risiede
  window.addEventListener("pagehide", () => seat.stop("pagehide"));
  window.addEventListener("pageshow", (e) => {
    if (e.persisted && seatMode(localStorage) === SEATED && SG().signed) seat.start();
  });
  return seat;
}

/** La sezione «Chi c'è», costruita una volta e rimessa nel pannello. */
function whoBlock() {
  if (who) return who;
  const box = document.createElement("details");
  box.className = "room-who";
  box.id = "room-who";
  const summary = document.createElement("summary");
  const body = document.createElement("div");
  body.id = "room-who-body";
  box.append(summary, body);
  const poller = makeWhoPoller({
    timers,
    ask: async () => {
      const r = await SG().request(
        "/v1/room/who?since=" + encodeURIComponent(sinceIso()), {});
      const said = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(said.detail || String(r.status));
      return said;
    },
    onAnswer: (answer) => paintWho(document, body, answer, SG().t),
    onError: (e) => {
      body.replaceChildren(Object.assign(document.createElement("p"), {
        className: "hint", textContent: SG().t("who.cannot", { why: e.message }) }));
    },
    // SI SMETTE QUANDO NON SI VEDE: chiuso, staccato, o il popover nascosto
    visible: () => box.isConnected && box.open && box.getClientRects().length > 0,
  });
  box.addEventListener("toggle", () => (box.open ? poller.show() : poller.hide()));
  who = { box, summary, body, poller };
  return who;
}

/** L'interruttore: «Sono seduto a questo computer». */
function seatSwitch(t, stato) {
  const riga = document.createElement("label");
  riga.className = "room-seat";
  const box = document.createElement("input");
  box.type = "checkbox";
  box.id = "room-seat";
  box.checked = seatMode(localStorage) === SEATED;
  const testo = document.createElement("span");
  testo.textContent = t("seat.label");
  const nota = document.createElement("p");
  nota.className = "hint";
  nota.id = "room-seat-says";
  const dice = () => {
    const s = stato && stato.seat;
    nota.textContent = box.checked
      ? (s && s.seated ? t("seat.on") : t("seat.waiting"))
      : t("seat.off");
  };
  dice();
  box.addEventListener("change", () => {
    setSeatMode(localStorage, box.checked ? SEATED : BURSTS);
    if (box.checked) seatKeeper().start();
    else seatKeeper().stop("switch");
    dice();
  });
  riga.append(box, testo);
  return [riga, nota];
}

/* Dove scrive chi è firmato, col ruolo che la stanza gli dà: `/v1/room`, che
 * vuole una firma. `/health` è pubblica e il ruolo è di una persona. */
export async function look() {
  const seam = SG();
  if (!seam.signed) return null;
  try {
    const risposta = await seam.request("/v1/room", {});
    return risposta.ok ? await risposta.json() : null;
  } catch { return null; }
}

/** In quale stanza scrive il nodo, secondo la salute — o "" per il container.
 *  È la stanza DEL NODO (quella della sua configurazione): la propria la dice
 *  `look()`. */
export function roomOf(health) {
  const dove = String((health && health.writes_to) || "");
  return dove.startsWith("room ") ? dove.slice(5).split(" at ")[0] : "";
}

/** LA POSTURA di questo dispositivo, dalla salute del nodo (spec del Foglio
 *  §4 bis): seduto nella stanza = scrivania, no = in campo. */
export function postureOf(health) {
  return health && health.seated === true ? "desk" : "field";
}

/** La riga dell'intestazione: dove finisce quello che dici. La stanza è quella
 *  di chi è firmato quando si sa (`access`), quella del nodo altrimenti. */
export function headline(health, t, access) {
  const stanza = (access && access.room) || roomOf(health);
  if (!stanza) return t("room.local");
  return t("room.in", { room: stanza });
}

/** Le code rimaste indietro sul NODO, dette in una frase. */
export function leftBehind(health, t) {
  const code = (health && health.queues) || [];
  if (!code.length) return "";
  const quante = code.reduce((a, q) => a + q.pending, 0);
  return t(quante === 1 ? "room.left.one" : "room.left.many",
           { n: quante, rooms: code.length });
}

export function paintHeader(health, access) {
  const seam = SG();
  const riga = $("room-name");
  if (riga) riga.textContent = headline(health, seam.t, access);
}

/* ── la colonna ───────────────────────────────────────────────────────────── */

/* L'ELENCO DELLE STANZE SI DISEGNA UNA VOLTA (23 dicembre 2026, prova in
 * Chrome): il pannello si ridisegnava a ogni battito, e con lui l'elenco — i
 * riferimenti alle righe cambiavano fra un istante e l'altro, e su un telefono
 * lento un tocco poteva cadere sulla riga sbagliata, o su nessuna. Adesso il
 * pannello si ridisegna solo quando quello che dice cambia (`panelKey`), e
 * l'elenco è un solo elemento per pagina, riconciliato per chiave (la stanza)
 * da `fillRooms`: una riga che non cambia resta lo stesso nodo. */
let elencoStanze = null;

/** Ciò che il pannello dice, in una chiave: se non cambia, non si ridisegna.
 *  Pura. */
export function panelKey(health, stato, signed, t) {
  const s = stato || {};
  const ultima = s.last_delivery || {};
  return JSON.stringify([headline(health, t, stato), s.pending || 0, s.pending_refused || "",
                         ultima.count || 0, ultima.hhmm || "", leftBehind(health, t),
                         Boolean(signed), s.room || "", s.server || "", s.role || "",
                         (health && health.server_hint) || ""]);
}

/** Chiudi la scelta della stanza (`#room-pop`). */
function closePop() {
  const pop = $("room-pop");
  if (pop) pop.hidden = true;
  $("room-name")?.setAttribute("aria-expanded", "false");
}

export function paintPanel(host, health, stato) {
  const t = SG().t;
  const chiave = panelKey(health, stato, SG().signed, t);
  if (host.dataset.painted === chiave && elencoStanze && host.contains(elencoStanze)) {
    // NIENTE DI NUOVO DA DIRE: solo l'elenco si rilegge, riga per riga
    void fillRooms(elencoStanze, stato, t, elencoStanze.onPick);
    return;
  }
  host.dataset.painted = chiave;
  host.textContent = "";

  const dove = document.createElement("p");
  dove.className = "hint";
  dove.textContent = headline(health, t, stato);
  host.append(dove);

  // LA CODA DI QUESTA PERSONA per questa stanza, sul nodo — e perché non parte
  if (stato && stato.pending) {
    const coda = document.createElement("p");
    coda.className = "hint";
    coda.id = "room-pending";
    coda.textContent = t(stato.pending === 1 ? "room.pending.one" : "room.pending.many",
                         { n: stato.pending })
      + (stato.pending_refused ? " — " + stato.pending_refused : "");
    const manda = document.createElement("button");
    manda.type = "button";
    manda.id = "room-deliver";
    manda.textContent = t("f.deliver_now");
    manda.addEventListener("click", async () => {
      manda.disabled = true;
      manda.textContent = t("f.delivering");
      $("room-says").textContent = await deliver(t);
      manda.disabled = false;
      manda.textContent = t("f.deliver_now");
      await refresh(host, health);
    });
    host.append(coda, manda);
  } else if (stato && stato.last_delivery && stato.last_delivery.count) {
    // LA CODA È PARTITA DA SOLA al ritorno della stanza: si dice, invece di
    // lasciare che un contatore sparito sembri una coda persa
    const partita = document.createElement("p");
    partita.className = "hint";
    partita.id = "room-delivered";
    partita.textContent = t("room.delivered", { n: stato.last_delivery.count,
                                                at: stato.last_delivery.hhmm });
    host.append(partita);
  }
  const rimaste = leftBehind(health, t);
  if (rimaste) {
    const coda = document.createElement("p");
    coda.className = "hint";
    coda.textContent = rimaste;
    host.append(coda);
  }

  // COME STO NELLA STANZA DA QUI, e CHI C'È. Solo per chi firma e scrive in
  // una stanza: nel container locale non c'è nessuno con cui stare.
  if (SG().signed && stato && stato.room) {
    host.append(...seatSwitch(t, stato));
    const w = whoBlock();
    w.summary.textContent = t("who.title");
    host.append(w.box);
  }

  const esito = document.createElement("p");
  esito.className = "hint";
  esito.id = "room-says";

  // LE TUE STANZE, DA TOCCARE (31 ottobre, iPhone vero: «Dove scrivo» chiedeva
  // il nome di una stanza a memoria). L'elenco è quello del server, già
  // filtrato dall'ACL; il ruolo accanto è quello che la stanza ti dà.
  const titolo = document.createElement("p");
  titolo.className = "room-mine-title";
  titolo.textContent = t("room.mine");
  if (!elencoStanze) {
    elencoStanze = document.createElement("div");
    elencoStanze.id = "room-list";
    elencoStanze.className = "room-list";
    const leggo = document.createElement("p");
    leggo.className = "hint";
    leggo.textContent = t("room.reading");
    elencoStanze.append(leggo);
  }
  const elenco = elencoStanze;
  host.append(titolo, elenco);
  // SCELTA LA STANZA, IL PANNELLO SI CHIUDE (23 dicembre 2026, prova in
  // Chrome: restava aperto finché non si premeva Esc o si toccava fuori).
  // L'esito lo dice la riga della stanza nella barra; un rifiuto si dice
  // anche nell'avviso, perché il pannello che lo mostrava non c'è più.
  void fillRooms(elenco, stato, t, async (stanza) => {
    closePop();
    esito.textContent = t("room.pointing");
    const { ok, said } = await pointing({ room: stanza.room, server: stanza.server }, t);
    esito.textContent = said;
    if (!ok && SG().show) SG().show(false, said);
    await refresh(host, health);
  });

  // IL RESTO DIETRO «ALTRO…»: il nome scritto a mano o un link di consegna, e
  // il container del nodo. Gesti rari, che non devono stare davanti.
  const altro = document.createElement("details");
  altro.className = "room-other";
  const apri = document.createElement("summary");
  apri.textContent = t("room.other");
  const campo = document.createElement("input");
  campo.type = "text";
  campo.id = "room-target";
  campo.placeholder = t("room.placeholder");
  campo.enterKeyHint = "go";
  const vai = document.createElement("button");
  vai.type = "button";
  vai.id = "room-go";
  vai.textContent = t("room.point");
  const torna = document.createElement("button");
  torna.type = "button";
  torna.id = "room-back";
  torna.className = "room-back";
  torna.textContent = t("room.back");

  const punta = async () => {
    const detto = campo.value.trim();
    if (!detto) return;
    esito.textContent = t("room.pointing");
    const corpo = detto.includes("://")
      ? { link: detto }
      : { room: detto, server: (health && health.server_hint) || "" };
    esito.textContent = await point(corpo, t);
    await refresh(host, health);
  };
  vai.addEventListener("click", punta);
  campo.addEventListener("keydown", (e) => { if (e.key === "Enter") punta(); });
  torna.addEventListener("click", async () => {
    esito.textContent = await unpoint(t);
    await refresh(host, health);
  });

  const riga = document.createElement("div");
  riga.className = "row";
  riga.append(campo, vai);
  altro.append(apri, riga, torna);
  host.append(esito, altro);
}

/** Il nome di un ruolo per persone; quello del server se non lo si conosce. */
function roleName(role, t) {
  if (!role) return "";
  const detto = t("rolename." + role);
  return detto === "rolename." + role ? role : detto;
}

/** Una frase al posto dell'elenco, se non è già quella. */
function sayInList(host, testo) {
  if (host.saidInList === testo) return;
  host.saidInList = testo;
  host.replaceChildren(Object.assign(document.createElement("p"), {
    className: "hint", textContent: testo }));
}

/** Le righe dell'elenco, nell'ordine in cui si mostrano: quella dove scrivi
 *  per prima. Pura: `[{key, name, role, current}]`. */
export function roomRows(stanze, qui, t) {
  const ordinate = (stanze || []).filter((r) => r.room === qui)
    .concat((stanze || []).filter((r) => r.room !== qui));
  return ordinate.map((r) => ({ key: String(r.room), name: String(r.title || r.room),
                                role: r.room === qui ? t("room.current") : roleName(r.role, t),
                                current: r.room === qui }));
}

/** Chiede al nodo le stanze di chi è firmato e le disegna come voci.
 *
 *  RICONCILIATE PER CHIAVE (23 dicembre 2026): una riga per stanza, trovata
 *  per `data-room`; si cambia solo il testo che è cambiato e si sposta solo
 *  la riga fuori posto. Un tocco colpisce la riga che si vede. `onPick` si
 *  legge al momento del tocco (`host.onPick`), così la riga non lo deve
 *  ricevere di nuovo. */
export async function fillRooms(host, stato, t, onPick) {
  const seam = SG();
  host.onPick = onPick;
  // SENZA FIRMA non si chiede: sarebbe un 401 ogni venti secondi
  if (!seam.signed) { host.saidInList = ""; host.replaceChildren(); return; }
  let letto;
  try {
    const risposta = await seam.request("/v1/rooms", {});
    letto = await risposta.json().catch(() => ({}));
    if (!risposta.ok) {
      sayInList(host, t("room.cannotList", { why: letto.detail || risposta.status }));
      return;
    }
  } catch {
    sayInList(host, t("room.unreachable"));
    return;
  }
  const stanze = letto.rooms || [];
  // UN SERVER IGNOTO NON È UN ELENCO VUOTO (22 dicembre 2026, iPhone sul
  // banco): con `EM_SERVER_URL` vuota e nessun link il nodo risponde
  // `{"server": "", "rooms": []}`, e la pagina diceva «non hai ancora un ruolo
  // in nessuna stanza di questo server» a chi era proprietario di una stanza.
  // Qui si dice che cosa manca — il server — e come si entra: dal link.
  if (!stanze.length && !letto.server) { sayInList(host, t("room.noServer")); return; }
  if (!stanze.length) { sayInList(host, t("room.none")); return; }
  host.saidInList = "";
  const righe = roomRows(stanze, stato && stato.room, t);
  const vuole = new Set(righe.map((r) => r.key));
  const ci = new Map();
  for (const figlio of [...host.children]) {
    const k = figlio.dataset && figlio.dataset.room;
    if (k && vuole.has(k) && !ci.has(k)) ci.set(k, figlio);
    else figlio.remove();
  }
  righe.forEach((r, i) => {
    let b = ci.get(r.key);
    if (!b) {
      b = document.createElement("button");
      b.type = "button";
      b.className = "navitem room-item";
      b.dataset.room = r.key;
      const nome = document.createElement("span");
      nome.className = "room-item-name";
      const ruolo = document.createElement("span");
      ruolo.className = "count";
      b.append(nome, ruolo);
      b.addEventListener("click", () => {
        if (host.onPick) host.onPick({ room: b.dataset.room, server: b.dataset.server || "" });
      });
    }
    b.dataset.server = String(letto.server || "");
    const [nome, ruolo] = b.children;
    if (nome.textContent !== r.name) nome.textContent = r.name;
    if (ruolo.textContent !== r.role) ruolo.textContent = r.role;
    if (r.current) { if (b.getAttribute("aria-current") !== "true") b.setAttribute("aria-current", "true"); }
    else if (b.hasAttribute("aria-current")) b.removeAttribute("aria-current");
    if (host.children[i] !== b) host.insertBefore(b, host.children[i] || null);
  });
}

/** Prova la porta per chi è firmato; se si apre, il posto si ricorda QUI.
 *  Torna la frase da mostrare. */
export async function point(corpo, t) {
  return (await pointing(corpo, t)).said;
}

/** Come `point`, con l'esito: `{ok, said}`. */
export async function pointing(corpo, t) {
  const seam = SG();
  // SEDUTO QUI, ALZATO DI LÀ: la dichiarazione vale per la stanza dove si
  // scrive, e cambiando stanza la vecchia si lascia subito, non allo scadere
  if (seat && seat.on) {
    seat.stop("moving");
    try { await seam.request("/v1/room/seat", { method: "DELETE" }); } catch { /* scade */ }
  }
  try {
    // senza il posto di adesso: si sta chiedendo di un ALTRO posto
    // …cioè `SG.request` con il dove a `null`: chi, rinnovato, senza stanza
    const risposta = await seam.request("/v1/room", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(corpo),
    }, null);
    const detto = await risposta.json();
    if (risposta.ok) {
      seam.setWhere({ server: detto.server, room: detto.room });
      seam.setAccess(detto);
    }
    if (seatMode(localStorage) === SEATED) seatKeeper().start();
    return { ok: risposta.ok, said: risposta.ok ? (detto.message || t("room.pointed"))
                                                : (detto.detail || t("room.refused")) };
  } catch { return { ok: false, said: t("room.unreachable") }; }
}

async function unpoint(t) {
  const seam = SG();
  try {
    const risposta = await seam.request("/v1/room", { method: "DELETE" });
    const detto = await risposta.json();
    if (risposta.ok) {
      seam.setWhere(null);
      seam.setAccess(await look());
    }
    return risposta.ok ? (detto.message || t("room.went.back"))
                       : (detto.detail || t("room.refused"));
  } catch { return t("room.unreachable"); }
}

/** «Consegna ora» — la coda di chi è firmato, sul nodo, col token di adesso. */
async function deliver(t) {
  const seam = SG();
  try {
    const risposta = await seam.request("/v1/room/deliver", { method: "POST" });
    const detto = await risposta.json();
    return detto.message || detto.detail || t("room.refused");
  } catch { return t("room.unreachable"); }
}

async function refresh(host, _health) {
  const seam = SG();
  try {
    const salute = await (await fetch(seam.node + "/health",
                                      { cache: "no-store" })).json();
    const stato = await look();
    seam.setAccess(stato);
    paintHeader(salute, stato);
    paintPanel(host, salute, stato);
  } catch { /* il nodo non c'e': la riga di prima resta, ed e' onesta */ }
}

/** Aggancia il pannello. Ridisegnato a ogni `ping`, come il resto — e a ogni
 *  `ping` si rilegge il RUOLO: un accesso tolto mentre si lavora si vede entro
 *  un battito, invece che al prossimo rifiuto. */
export function mount(host) {
  return async (health) => {
    // CHI L'HA DICHIARATO SIEDE: all'avvio e dopo un accesso, mai per deduzione
    if (SG().signed && seatMode(localStorage) === SEATED) seatKeeper().start();
    const stato = await look();
    SG().setAccess?.(stato);
    paintHeader(health, stato);
    if (host && !host.hidden) paintPanel(host, health, stato);
  };
}
