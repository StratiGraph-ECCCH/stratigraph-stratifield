/* La mensola dei timbri (1 dicembre 2026, decisione di E.D.).
 *
 * ════════════════════════════════════════════════════════════════════════════
 * ## CHE COSA È
 *
 * Ogni foto e ogni dettatura nasce col suo timbro DTC, emesso sul campo senza
 * rete e tenuto nella dispensa accanto ai byte (`app/timbro.py`). Fino a
 * stamattina uno in conflitto o rifiutato si vedeva solo aprendo la cartella
 * sul disco. Qui si VEDE: per stato, e aprendolo si legge che cosa dice — con
 * che cosa, quando, chi, sotto quale licenza — in parole; il JSON intero sta
 * dietro un tocco.
 *
 * ## I GESTI, E QUELLO CHE NON FANNO
 *
 *   in attesa   perché aspetta, e «Consegna ora» (`POST /v1/room/deliver`,
 *               la rotta di sempre: lega i timbri per primi)
 *   conflitto   il timbro di qui accanto a quello che il nodo ha già, con le
 *               differenze evidenziate; «Riprova» e «Lascia com'è»
 *   rifiutato   la frase del nodo così com'è
 *
 * **Nessun gesto sovrascrive.** Un timbro è una dichiarazione datata: «Riprova»
 * rimanda lo STESSO timbro, e il nodo che ha il suo dice di nuovo di no.
 *
 * ## PERCHÉ UN MODULO PURO
 *
 * Come `chi.js`: niente `document` al primo livello. Il modello (`shelfModel`,
 * `factsOf`, `waitReasons`) si interroga da `node` nei test; il disegno sta in
 * `paintShelf`, che riceve il documento da chi lo chiama.
 */

/** Gli stati, nell'ordine in cui si guardano: prima ciò che chiede un gesto. */
export const STATES = ["conflict", "refused", "waiting", "bound", "already", "local"];

/** La forma della risposta di `GET /v1/stamps`, raggruppata per stato. */
export function shelfModel(answer) {
  const rows = (answer && Array.isArray(answer.rows)) ? answer.rows : [];
  const groups = STATES.map((state) => ({ state, rows: [] }));
  const other = { state: "other", rows: [] };
  for (const row of rows) {
    const g = groups.find((x) => x.state === row.state) || other;
    g.rows.push(row);
  }
  if (other.rows.length) groups.push(other);
  return {
    available: Boolean(answer && answer.available),
    groups: groups.filter((g) => g.rows.length),
    total: rows.length,
    // quanti chiedono a una persona di guardare: il numero sulla sezione
    needs: rows.filter((r) => r.state === "conflict" && !r.left_as_is).length
      + rows.filter((r) => r.state === "refused").length,
  };
}

/** Di quale unità è la risorsa, dal suo id («US12.photo.…» → «US 12»);
 *  «stanza.…» è della stanza. */
export function unitOf(resourceId) {
  const id = String(resourceId || "");
  const m = id.match(/^US([^.]+)\./);
  if (m) return { us: m[1], room: false };
  return { us: "", room: id.startsWith("stanza.") };
}

/** Che genere di cosa: foto o dettatura, dall'id della risorsa. */
export function kindOf(resourceId) {
  const id = String(resourceId || "");
  if (id.includes(".dictation.")) return "dictation";
  if (id.includes(".photo.")) return "photo";
  return "other";
}

/** La data da mostrare nell'elenco: lo scatto o la registrazione se il timbro
 *  li dice, altrimenti quando è stato scritto. */
export function whenOf(says) {
  const s = says || {};
  return s.taken_at || s.recorded_at || s.at || "";
}

/** I percorsi del timbro da cui viene ogni fatto: servono a evidenziare un
 *  fatto quando, in un conflitto, il nodo dice altro. */
const FACT_PATHS = {
  how: ["how."],
  instrument: ["how.acquisition.device"],
  software: ["how.software"],
  taken_at: ["how.acquisition.taken_at"],
  recorded_at: ["how.acquisition.recorded_at"],
  who: ["by.operator"],
  at: ["by.at"],
  license: ["declared.license"],
};

/** I fatti di un timbro, nell'ordine in cui si leggono, con la chiave della
 *  frase e il valore. Ciò che il timbro NON dice resta una riga: «non lo
 *  dice» è un'informazione, non un buco da nascondere. */
export function factsOf(says, differences) {
  const s = says || {};
  const diff = (differences || []).map((d) => d.path);
  const differs = (key) => (FACT_PATHS[key] || []).some(
    (p) => diff.some((d) => d === p || d.startsWith(p.endsWith(".") ? p : p + ".")));
  const out = [];
  if (!s.has_how) {
    out.push({ key: "how", label: "stamps.f.how", value: "", missing: "stamps.f.how.none",
               differs: differs("how") });
  } else {
    out.push({ key: "instrument", label: "stamps.f.instrument", value: s.instrument || "",
               missing: "stamps.f.unsaid", differs: differs("instrument") });
    if (s.software && s.software.length) {
      out.push({ key: "software", label: "stamps.f.software", value: s.software.join(", "),
                 differs: differs("software") });
    }
    if (s.taken_at || !s.recorded_at) {
      out.push({ key: "taken_at", label: "stamps.f.taken_at", value: s.taken_at || "",
                 missing: "stamps.f.unsaid", differs: differs("taken_at") });
    }
    if (s.recorded_at) {
      out.push({ key: "recorded_at", label: "stamps.f.recorded_at", value: s.recorded_at,
                 differs: differs("recorded_at") });
    }
  }
  out.push({ key: "who", label: "stamps.f.who", value: s.who || "", isId: true,
             missing: "stamps.f.unsaid", differs: differs("who") });
  out.push({ key: "at", label: "stamps.f.at", value: s.at || "",
             missing: "stamps.f.unsaid", differs: differs("at") });
  out.push({ key: "license", label: "stamps.f.license", value: s.license || "",
             missing: "stamps.f.license.none", differs: differs("license") });
  return out;
}

/** Perché un timbro aspetta, come chiavi di frase. */
export function waitReasons(row) {
  const why = (row && Array.isArray(row.waits_because)) ? row.waits_because : [];
  return why.map((code) => "stamps.why." + code);
}

/** Un identificatore ORCID si dice tale; un URL ORCID si accorcia all'ORCID. */
export function shortId(value) {
  const v = String(value || "");
  const m = v.match(/orcid\.org\/(\d{4}-\d{4}-\d{4}-\d{3}[\dX])$/);
  return m ? m[1] : v;
}

/* ── il disegno ─────────────────────────────────────────────────────────── */

function el(doc, tag, cls, text) {
  const n = doc.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}

function factList(doc, facts, t) {
  const dl = el(doc, "dl", "stamp-facts");
  for (const f of facts) {
    const dt = el(doc, "dt", "", t(f.label));
    let dd;
    if (f.value) {
      dd = el(doc, "dd", "");
      const v = el(doc, f.isId ? "code" : "span", f.isId ? "stamp-id" : "", f.isId ? shortId(f.value) : f.value);
      dd.append(v);
    } else {
      dd = el(doc, "dd", "stamp-unsaid", t(f.missing || "stamps.f.unsaid"));
    }
    if (f.differs) { dt.classList.add("stamp-differs"); dd.classList.add("stamp-differs"); }
    dl.append(dt, dd);
  }
  return dl;
}

function jsonBox(doc, t, label, value) {
  const box = el(doc, "details", "stamp-json");
  box.append(el(doc, "summary", "", t(label)));
  box.append(el(doc, "pre", "", JSON.stringify(value, null, 2)));
  return box;
}

function button(doc, text, act, onClick, primary) {
  const b = el(doc, "button", primary ? "primary" : "", text);
  b.type = "button";
  b.dataset.stampAct = act;
  b.addEventListener("click", onClick);
  return b;
}

function rowSummary(doc, row, t) {
  const sum = el(doc, "summary", "stamp-sum");
  const state = el(doc, "span", "stamp-state", t("stamps.state." + row.state));
  state.dataset.state = row.state;
  const u = unitOf(row.resource_id);
  const what = t("stamps.kind." + kindOf(row.resource_id));
  const where = u.us ? t("stamps.unit", { us: u.us }) : (u.room ? t("stamps.room") : "");
  const when = whenOf(row.says);
  sum.append(state,
    el(doc, "span", "stamp-what", where ? `${what} · ${where}` : what),
    el(doc, "span", "stamp-when", when ? when.replace("T", " ").slice(0, 16) : ""));
  if (row.who) {
    const who = el(doc, "code", "stamp-who", shortId(row.who));
    who.title = t("stamps.isId");
    sum.append(who);
  }
  return sum;
}

/** Il corpo di un timbro aperto: i fatti, e ciò che lo stato chiede. */
function rowBody(doc, row, t, actions) {
  const body = el(doc, "div", "stamp-body");
  body.append(el(doc, "p", "stamp-rid", row.resource_id || row.ref || ""));
  if (row.state === "conflict") {
    const pair = el(doc, "div", "stamp-pair");
    const mine = el(doc, "div", "stamp-side");
    mine.dataset.side = "mine";
    mine.append(el(doc, "h4", "", t("stamps.mine")),
                factList(doc, factsOf(row.says, row.differences), t));
    const theirs = el(doc, "div", "stamp-side");
    theirs.dataset.side = "theirs";
    theirs.append(el(doc, "h4", "", t("stamps.theirs")));
    if (row.theirs) theirs.append(factList(doc, factsOf(row.theirs_says, row.differences), t));
    else theirs.append(el(doc, "p", "hint", t("stamps.theirs.unknown")));
    pair.append(mine, theirs);
    body.append(pair);
    if (row.differences && row.differences.length) {
      const ul = el(doc, "ul", "stamp-diff");
      for (const d of row.differences) {
        const li = el(doc, "li", "");
        li.append(el(doc, "code", "", d.path), " ",
                  el(doc, "mark", "", JSON.stringify(d.mine ?? null)), " ≠ ",
                  el(doc, "mark", "", JSON.stringify(d.theirs ?? null)));
        ul.append(li);
      }
      body.append(el(doc, "p", "stamp-diff-title", t("stamps.differences")), ul);
    }
    body.append(el(doc, "p", "stamp-said", row.said || ""));
    body.append(el(doc, "p", "hint", t("stamps.nooverwrite")));
    if (row.left_as_is) {
      const at = String(row.left_as_is.at || "").replace("T", " ").slice(0, 16);
      body.append(el(doc, "p", "stamp-left", row.left_as_is.by
        ? t("stamps.left", { who: shortId(row.left_as_is.by), at })
        : t("stamps.left.anon", { at })));
    }
    const bar = el(doc, "div", "stamp-actions");
    bar.append(button(doc, t("stamps.retry"), "retry", () => actions.retry(row.ref), true),
               button(doc, t("stamps.leave"), "leave", () => actions.leave(row.ref), false));
    body.append(bar);
    if (row.stamp) body.append(jsonBox(doc, t, "stamps.json.mine", row.stamp));
    if (row.theirs) body.append(jsonBox(doc, t, "stamps.json.theirs", row.theirs));
    return body;
  }
  body.append(factList(doc, factsOf(row.says), t));
  if (row.state === "waiting") {
    const ul = el(doc, "ul", "stamp-why");
    for (const key of waitReasons(row)) ul.append(el(doc, "li", "", t(key)));
    body.append(el(doc, "p", "stamp-why-title", t("stamps.why")), ul);
    const bar = el(doc, "div", "stamp-actions");
    bar.append(button(doc, t("f.deliver_now"), "deliver", () => actions.deliver(), true));
    body.append(bar);
  } else if (row.state === "refused") {
    // LA FRASE DEL NODO COSÌ COM'È: non riassunta, non tradotta
    const q = el(doc, "blockquote", "stamp-said", row.said || "");
    q.lang = "";
    body.append(el(doc, "p", "stamp-why-title", t("stamps.refused.said")), q);
  } else if (row.state === "local") {
    body.append(el(doc, "p", "hint", t("stamps.local.note")));
  }
  const stamp = row.stamp;
  if (stamp) body.append(jsonBox(doc, t, "stamps.json", stamp));
  return body;
}

/** Disegna la mensola in `host`. `actions`: `{ retry, leave, deliver }`.
 *  `compact`: la forma del telefono (stessa grafica del campo: righe piene,
 *  bersagli grandi, nessuna colonna doppia). */
export function paintShelf(doc, host, answer, t, actions, { compact = false, said = "" } = {}) {
  const model = shelfModel(answer);
  host.replaceChildren();
  const wrap = el(doc, "div", compact ? "sheetwrap stamps compact" : "stamps");
  if (said) wrap.append(el(doc, "div", "okmsg", said));
  if (!model.available) {
    wrap.append(el(doc, "p", "hint", t("stamps.nolarder")));
    host.append(wrap);
    return model;
  }
  wrap.append(el(doc, "p", "hint stamps-intro", t("stamps.intro")));
  if (!model.total) {
    wrap.append(el(doc, "p", "dk-empty", t("stamps.empty")));
    host.append(wrap);
    return model;
  }
  for (const g of model.groups) {
    const section = el(doc, "section", "stamp-group");
    section.dataset.state = g.state;
    section.append(el(doc, "h3", "stamp-group-title",
                      t("stamps.group." + g.state, { n: g.rows.length })));
    const list = el(doc, "div", "stamp-list");
    for (const row of g.rows) {
      const item = el(doc, "details", "stamp-row");
      item.dataset.state = row.state;
      item.dataset.ref = row.ref || "";
      // UN CONFLITTO NON VISTO SI APRE DA SÉ: è la riga che chiede una persona
      if (row.state === "conflict" && !row.left_as_is && !compact) item.open = true;
      item.append(rowSummary(doc, row, t), rowBody(doc, row, t, actions));
      list.append(item);
    }
    section.append(list);
    wrap.append(section);
  }
  host.append(wrap);
  return model;
}

/** La riga breve per la Consegna in campo: quanti, e quanti chiedono di
 *  essere guardati. `null` se non c'è niente da dire. */
export function deliverLine(answer, t) {
  const m = shelfModel(answer);
  if (!m.available || !m.total) return null;
  const waiting = (answer.rows || []).filter((r) => r.state === "waiting").length;
  return m.needs
    ? t("stamps.line.needs", { n: m.needs, w: waiting })
    : t("stamps.line", { w: waiting, n: m.total });
}
