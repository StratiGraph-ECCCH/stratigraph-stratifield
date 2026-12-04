/* I TERMINI VICINI a ciò che una persona scrive — la regola, in JavaScript.
 *
 * La stessa regola di `app/vicini.py`, passo per passo nello stesso ordine
 * (anche le somme, perché i punteggi tornino uguali al bit). I PARAMETRI non
 * stanno qui: arrivano dentro ogni vocabolario (`near_rule`, da
 * `app/vicini_regola.json`), che il telefono tiene in cache — così i
 * suggerimenti funzionano anche senza rete. Il codice è due volte perché né
 * Python né JavaScript sanno generare l'altro, e
 * `tests/test_i_suggerimenti_mentre_scrivi.py` confronta le due copie su tutti
 * i termini e i sinonimi dei vocabolari vendorizzati: chi cambia una copia
 * cambia l'altra.
 *
 * Puro: niente `document`, perché i test lo importano con node.
 */

/** Le parole che contano di un testo: minuscole, senza accenti, senza le
 *  parole vuote della regola e senza i numeri. */
export function foldWords(text, rule) {
  const stop = new Set(rule.stopwords);
  const t = String(text ?? "").toLowerCase().normalize("NFKD").replace(/\p{Mn}/gu, "");
  return t.split(/[^\p{L}\p{N}_]+/u)
    .filter((w) => w && !stop.has(w) && !/^\p{Nd}+$/u.test(w));
}

/** "=" se uguali, "prefix" se condividono l'inizio, "" altrimenti. */
export function sameWord(a, b, rule) {
  if (a === b) return "=";
  const x = Array.from(a);
  const y = Array.from(b);
  let n = 0;
  while (n < x.length && n < y.length && x[n] === y[n]) n += 1;
  if (n >= rule.prefix || (n >= rule.prefix_short && Math.min(x.length, y.length) === n)) {
    return "prefix";
  }
  return "";
}

const round = (score) => Math.floor(score * 1000 + 0.5) / 1000;

// l'ordine di Python sulle stringhe: per punto di codice
const byCodePoint = (a, b) => {
  const x = Array.from(a);
  const y = Array.from(b);
  for (let i = 0; i < Math.min(x.length, y.length); i += 1) {
    const d = x[i].codePointAt(0) - y[i].codePointAt(0);
    if (d) return d;
  }
  return x.length - y.length;
};

/** I termini dei vocabolari vicini a `text`, dal più vicino:
 *  `[{concept, label, scheme, why, score}]`. */
export function nearTerms(vocabularies, text, rule, limit) {
  if (!rule) return [];
  const max = limit === undefined || limit === null ? rule.limit : limit;
  const said = foldWords(text, rule);
  if (!said.length) return [];
  const entries = [];
  for (const voc of vocabularies || []) {
    if (!voc) continue;
    for (const c of voc.concepts || []) {
      const label = String(c.label || "").trim();
      if (!label) continue;
      const synonyms = (c.altLabels || []).map(String).filter((s) => s.trim());
      entries.push([String(voc.scheme || ""), String(c.concept), label, synonyms]);
    }
  }
  if (!entries.length) return [];
  const df = new Map();
  for (const [, , label] of entries) {
    for (const w of new Set(foldWords(label, rule))) df.set(w, (df.get(w) || 0) + 1);
  }
  const total = entries.length;
  const rareAt = Math.max(rule.rare_min, Math.floor(total / rule.rare_divisor));
  const folded = said.join(" ");
  const whyOf = rule.why;
  const found = new Map();
  for (const [scheme, concept, label, synonyms] of entries) {
    const words = foldWords(label, rule);
    if (!words.length) continue;
    let score = 0;
    let why = [];
    if (words.join(" ") === folded) {
      score = rule.score_exact;
      why = [whyOf.exact];
    } else {
      const same = [];
      const prefix = [];
      for (const w of words) {
        const kinds = said.map((x) => sameWord(w, x, rule));
        if (kinds.includes("=")) same.push(w);
        else if (kinds.includes("prefix")) prefix.push(w);
      }
      for (const w of same) score += rule.weight_same / (df.get(w) || 1);
      for (const w of prefix) score += rule.weight_prefix / (df.get(w) || 1);
      const covered = (same.length + prefix.length) / words.length;
      if (same.length || prefix.length) score += covered;
      if (same.length) why.push(whyOf.same.replace("{words}", () => same.join(", ")));
      if (prefix.length) {
        why.push(whyOf.prefix.replace("{stems}", () => prefix
          .map((w) => Array.from(w).slice(0, rule.prefix).join("") + "-").join(", ")));
      }
      const rare = [...same, ...prefix].filter((w) => (df.get(w) || 1) <= rareAt);
      if (!rare.length && covered < 1.0) score = 0;
    }
    for (const syn of synonyms) {
      const sw = foldWords(syn, rule).join(" ");
      if (sw && ` ${folded} `.includes(` ${sw} `)) {
        score = Math.max(score, sw === folded ? rule.score_synonym_exact
          : rule.score_synonym_inside * sw.split(" ").length);
        why.push(whyOf.synonym.replace("{synonym}", () => syn));
      }
    }
    if (score <= 0) continue;
    const r = round(score);
    if (!found.has(concept) || found.get(concept).score < r) {
      found.set(concept, { concept, label, scheme, why: why.join("; "), score: r });
    }
  }
  const ranked = [...found.values()].sort((a, b) => (b.score - a.score)
    || byCodePoint(a.label, b.label));
  return ranked.slice(0, Math.max(0, Math.trunc(max)));
}
