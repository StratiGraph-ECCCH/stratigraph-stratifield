/* Chi c'è nella stanza — e se ci sono anch'io, da questo computer.
 *
 * ════════════════════════════════════════════════════════════════════════════
 * ## DUE MODI, E LA DIFFERENZA È DI SOSTANZA (1 dicembre 2026)
 *
 * **Seduto** — il computer a bordo campo: acceso, con corrente e rete, e
 * davanti una persona che lavora nel grafo. Il nodo tiene il socket aperto, la
 * riga compare nel roster degli altri e batte `still_here`. Lo si DICHIARA con
 * l'interruttore, mai lo si deduce dalla rete che regge o dallo schermo
 * grande: un dispositivo che si crede seduto quando non lo è è il telefono in
 * tasca nel roster, cioè il difetto che il modo a raffiche esiste per evitare.
 *
 * **A raffiche** — il telefono, e il difetto: si consegna e si va. Chi vuole
 * sapere chi c'è lo CHIEDE (`/v1/room/who`) quando apre il pannello, lo
 * rinfresca finché resta aperto, smette quando si chiude. Una lista che si
 * aggiorna mentre nessuno la guarda è rete spesa per niente.
 *
 * ## PERCHÉ UN MODULO PURO
 *
 * Niente `document` al primo livello: le decisioni (come si legge una riga,
 * quando si chiede, quando si smette) si interrogano da `node` nei test, con
 * orologi e richieste finti. Il disegno sta in `paintWho`, che riceve il
 * documento da chi lo chiama.
 */

/** Dove la pagina ricorda la dichiarazione. Per dispositivo, non per persona:
 *  è QUESTO computer che sta a bordo campo. */
export const SEAT_KEY = "stratifield:seat";
export const SEATED = "seated";
export const BURSTS = "bursts";

/** La finestra di «chi ha scritto di recente», scelta da chi guarda (il
 *  server non ne inventa una): l'ultima ora. */
export const WROTE_WINDOW_MINUTES = 60;

/** Il modo dichiarato su questo dispositivo. Di difetto, a raffiche. */
export function seatMode(storage) {
  try {
    return storage && storage.getItem(SEAT_KEY) === SEATED ? SEATED : BURSTS;
  } catch { return BURSTS; }
}

export function setSeatMode(storage, mode) {
  try {
    if (mode === SEATED) storage.setItem(SEAT_KEY, SEATED);
    else storage.removeItem(SEAT_KEY);
  } catch { /* niente memoria: si resta a raffiche, che è il modo sicuro */ }
}

/* ── come si legge una riga ─────────────────────────────────────────────── */

/** I badge che questa pagina sa disegnare. Uno sconosciuto si IGNORA in
 *  silenzio: il server ne aggiungerà (la foto), e una pagina che si rompe al
 *  primo badge nuovo obbliga tutti ad aggiornarsi insieme. */
export const KNOWN_BADGES = {
  offline_password: { yes: "who.badge.offline.yes", no: "who.badge.offline.no" },
};

/** Una persona del roster ridotta a ciò che si disegna. `isId` dice che il
 *  testo È UN IDENTIFICATORE e va mostrato come tale, mai come un nome. */
export function personOf(m) {
  const author = String((m && m.author) || "");
  const display = String((m && m.display) || "");
  let from = m && m.display_from;
  if (!from) {
    // `left` non porta `display_from`: senza, un nome è tale solo se c'è e
    // non è l'identificatore stesso
    from = display && display !== author ? "token" : "id";
  }
  const isId = from === "id" || !display;
  const badges = [];
  for (const b of (m && Array.isArray(m.badges) ? m.badges : [])) {
    const kind = b && (b.badge || b.key);
    const known = KNOWN_BADGES[kind];
    if (!known) continue;                    // sconosciuto: in silenzio
    const label = known[b.state];
    if (!label) continue;                    // stato sconosciuto: idem
    badges.push({ badge: kind, state: b.state, label });
  }
  return {
    text: isId ? (author || display) : display,
    isId,
    from,
    author,
    role: (m && m.role) || "",
    canWrite: Boolean(m && m.can_write),
    state: (m && m.state) === "quiet" ? "quiet" : "in",
    silentFor: (m && m.silent_for) || "",
    badges,
  };
}

/** Le liste come le dà il server, e NON fuse: presenti, usciti, scriventi. */
export function whoModel(answer) {
  const a = answer || {};
  const present = (a.seated || []).map(personOf);
  const left = (a.left || []).map((m) => ({ ...personOf(m),
                                            leftAt: m.left_at || "",
                                            wasQuiet: Boolean(m.was_quiet) }));
  const wrote = (a.wrote_recently || []).map((m) => ({ ...personOf(m),
                                                       lastAt: m.last_at || "",
                                                       seated: Boolean(m.seated) }));
  return { present, left, wrote };
}

/** Ogni quanto rinfrescare il pannello aperto, IN MILLISECONDI, da ciò che la
 *  stanza dichiara: la soglia del silenzio (`quiet_after_seconds`) è il passo
 *  con cui uno stato può cambiare. Senza dichiarazione, mezzo minuto. */
export function refreshMs(answer) {
  const beat = (answer && answer.beat) || {};
  const s = Number(beat.quiet_after_seconds) || 3 * (Number(beat.every_seconds) || 0) || 30;
  return Math.max(5, s) * 1000;
}

/* ── chiedere solo mentre qualcuno guarda ───────────────────────────────── */

/** Il sondaggio di `/who`. `ask()` torna la risposta del nodo (o lancia);
 *  `timers` è `{ set, clear }` — `setTimeout`/`clearTimeout` in pagina,
 *  finti nei test; `visible()` dice se il pannello si vede ancora. */
export function makeWhoPoller({ ask, onAnswer, onError, timers, visible }) {
  let open = false;
  let timer = null;
  let asking = false;
  const stop = () => {
    if (timer !== null) timers.clear(timer);
    timer = null;
  };
  const tick = async () => {
    timer = null;
    if (!open) return;
    if (visible && !visible()) { open = false; return; }   // non si vede più
    if (asking) return;
    asking = true;
    let next = 30000;
    try {
      const answer = await ask();
      next = refreshMs(answer);
      if (open) onAnswer && onAnswer(answer);
    } catch (e) {
      if (open) onError && onError(e);
    } finally {
      asking = false;
    }
    if (open) timer = timers.set(tick, next);
  };
  return {
    get open() { return open; },
    /** Il pannello si apre: si chiede SUBITO, poi a ogni passo. */
    show() {
      if (open) return;
      open = true;
      void tick();
    },
    /** Il pannello si chiude: nessuna chiamata dopo questa. */
    hide() {
      open = false;
      stop();
    },
  };
}

/* ── il posto, se dichiarato ────────────────────────────────────────────── */

/** Tiene la dichiarazione «seduto» viva sul nodo finché la pagina è aperta.
 *  `send(mode)` fa `POST /v1/room/seat` e torna la risposta; il ritmo del
 *  rinnovo lo dice il nodo (`refresh_every`), non questa pagina. */
export function makeSeatKeeper({ send, leave, timers }) {
  let on = false;
  let timer = null;
  let last = null;
  const stop = () => {
    if (timer !== null) timers.clear(timer);
    timer = null;
  };
  const renew = async () => {
    timer = null;
    if (!on) return;
    let every = 30;
    try {
      last = await send(SEATED);
      every = Number(last && last.refresh_every) || every;
    } catch { /* il nodo non risponde: si riprova, la dichiarazione scade da sé */ }
    if (on) timer = timers.set(renew, every * 1000);
  };
  return {
    get on() { return on; },
    get last() { return last; },
    start() {
      if (on) return;
      on = true;
      void renew();
    },
    /** Mi alzo: interruttore spento, o pagina che si chiude. */
    stop(reason) {
      const was = on;
      on = false;
      stop();
      if (was && leave) leave(reason);
    },
  };
}

/* ── il disegno ─────────────────────────────────────────────────────────── */

function el(doc, tag, cls, text) {
  const n = doc.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

function roleName(role, t) {
  if (!role) return "";
  const said = t("rolename." + role);
  return said === "rolename." + role ? role : said;
}

function personRow(doc, p, t, extra) {
  const li = el(doc, "li", "who-row");
  li.dataset.state = p.state;
  const name = el(doc, p.isId ? "code" : "span",
                  p.isId ? "who-name who-id" : "who-name", p.text);
  // UN IDENTIFICATORE SI DICE TALE: non è il nome di una persona
  if (p.isId) name.title = t("who.isId");
  li.append(name);
  if (p.role) li.append(el(doc, "span", "who-role", roleName(p.role, t)));
  for (const b of p.badges) {
    const badge = el(doc, "span", "who-badge", t(b.label));
    badge.dataset.badge = b.badge;
    badge.dataset.state = b.state;
    li.append(badge);
  }
  if (extra) li.append(el(doc, "span", "who-when", extra));
  return li;
}

/** Disegna le tre liste in `host`, separate. `doc` è il documento. */
export function paintWho(doc, host, answer, t) {
  const { present, left, wrote } = whoModel(answer);
  host.replaceChildren();
  const section = (title, items, row, id) => {
    const h = el(doc, "p", "who-title", title);
    const ul = el(doc, "ul", "who-list");
    ul.id = id;
    for (const p of items) ul.append(row(p));
    host.append(h, ul);
  };
  section(t("who.present", { n: present.length }), present,
          (p) => personRow(doc, p, t, p.state === "quiet"
            ? t("who.quiet", { for: p.silentFor }) : ""), "who-present");
  if (!present.length) host.append(el(doc, "p", "hint", t("who.nobody")));
  if (wrote.length) {
    section(t("who.wrote", { minutes: WROTE_WINDOW_MINUTES }), wrote,
            (p) => personRow(doc, p, t, (p.lastAt || "").slice(11, 16)), "who-wrote");
  }
  if (left.length) {
    // CHI È USCITO STA IN UNA LISTA SUA, mai fra i presenti
    section(t("who.left"), left,
            (p) => personRow(doc, p, t, (p.leftAt || "").slice(11, 16)
              + (p.wasQuiet ? " · " + t("who.leftQuiet") : "")), "who-left");
  }
}

/** L'istante ISO da cui chiedere chi ha scritto. */
export function sinceIso(now = Date.now()) {
  return new Date(now - WROTE_WINDOW_MINUTES * 60000).toISOString();
}
