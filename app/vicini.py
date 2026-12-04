"""I TERMINI VICINI a ciò che una persona scrive o detta — la regola, in Python.

Decisione di E.D. (30 novembre 2026): la DEFINIZIONE si detta o si scrive come
testo, e la scheda SUGGERISCE i termini del suo vocabolario vicini a quelle
parole; un tocco ne sceglie uno, col suo concetto, altrimenti resta il testo.
Il suggerimento non scrive niente.

La vicinanza è semplice e si spiega in una riga: le PAROLE IN COMUNE (pesate:
«strato» sta in metà dei termini e conta poco, «crollo» in uno e conta molto),
la STESSA RADICE di una parola (crollato → crollo), un SINONIMO dichiarato dal
vocabolario (`skos:altLabel`, vendorizzato come `altLabels`). Niente modello.

UNA REGOLA, DUE COPIE DEL CODICE (4 dicembre 2026). I parametri stanno in
`vicini_regola.json`, l'unica definizione: il nodo li legge qui, e la pagina li
riceve dentro ogni vocabolario (`near_rule`) e applica la stessa regola senza
rete (`web/vicini.js`). Né Python né JavaScript sanno generare l'altro, quindi
il codice è due volte, scritto passo per passo nello stesso ordine (anche le
somme in virgola mobile, perché i punteggi tornino uguali al bit), e
`tests/test_i_suggerimenti_mentre_scrivi.py` confronta le due copie su tutti i
termini e i sinonimi dei vocabolari vendorizzati. Chi cambia una copia cambia
l'altra, o quel test diventa rosso.

I vocabolari hanno la forma di `scheda.vocabulary(schema, lingua)`: quella che
la pagina tiene in cache — `{scheme, concepts: [{concept, label, altLabels}]}`.
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Mapping, Optional

RULE_PATH = pathlib.Path(__file__).with_name("vicini_regola.json")

_rule: Optional[Dict[str, Any]] = None


def rule() -> Dict[str, Any]:
    """La regola, da `vicini_regola.json` (letta una volta)."""
    global _rule
    if _rule is None:
        _rule = json.loads(RULE_PATH.read_text(encoding="utf-8"))
    return _rule


def fold_words(text: Any, r: Optional[Mapping[str, Any]] = None) -> List[str]:
    """Le parole che contano di un testo: minuscole, senza accenti, senza le
    parole vuote della regola e senza i numeri."""
    r = r or rule()
    stop = set(r["stopwords"])
    t = unicodedata.normalize("NFKD", str(text or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    words = [w for w in re.split(r"[^\w]+", t) if w]
    return [w for w in words if w not in stop and not w.isdigit()]


def same_word(a: str, b: str, r: Optional[Mapping[str, Any]] = None) -> str:
    """`"="` se uguali, `"prefix"` se condividono l'inizio, `""` altrimenti."""
    r = r or rule()
    if a == b:
        return "="
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    if n >= r["prefix"] or (n >= r["prefix_short"] and min(len(a), len(b)) == n):
        return "prefix"
    return ""


def _round(score: float) -> float:
    # lo stesso arrotondamento in JavaScript (Math.floor(x * 1000 + 0.5) / 1000):
    # `round()` di Python arrotonda le metà al pari, e le due copie divergerebbero
    return math.floor(score * 1000 + 0.5) / 1000


def near(vocabularies: Iterable[Mapping[str, Any]], text: Any,
         r: Optional[Mapping[str, Any]] = None,
         limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """I termini dei vocabolari vicini a `text`, dal più vicino:
    `[{concept, label, scheme, why, score}]`. Vuota se il testo è vuoto o
    nessun termine è vicino. Un concetto senza parola nella lingua del
    vocabolario (`label` nullo) non si suggerisce: la sua parola è un'altra
    lingua."""
    r = r or rule()
    limit = r["limit"] if limit is None else limit
    said = fold_words(text, r)
    if not said:
        return []
    entries = []
    for voc in vocabularies:
        if not voc:
            continue
        for c in voc.get("concepts") or []:
            label = str(c.get("label") or "").strip()
            if not label:
                continue
            synonyms = [str(s) for s in (c.get("altLabels") or []) if str(s).strip()]
            entries.append((str(voc.get("scheme") or ""), str(c.get("concept")),
                            label, synonyms))
    if not entries:
        return []
    # quanto è comune ogni parola fra i termini: una parola che sta ovunque
    # (strato) non avvicina niente da sola
    df: Dict[str, int] = {}
    for _scheme, _concept, label, _syn in entries:
        for w in dict.fromkeys(fold_words(label, r)):
            df[w] = df.get(w, 0) + 1
    total = len(entries)
    rare_at = max(r["rare_min"], total // r["rare_divisor"])
    folded = " ".join(said)
    why_of = r["why"]
    found: Dict[str, Dict[str, Any]] = {}
    for scheme, concept, label, synonyms in entries:
        words = fold_words(label, r)
        if not words:
            continue
        score, why = 0.0, []
        if " ".join(words) == folded:
            score, why = float(r["score_exact"]), [why_of["exact"]]
        else:
            same, prefix = [], []
            for w in words:
                kinds = [same_word(w, x, r) for x in said]
                if "=" in kinds:
                    same.append(w)
                elif "prefix" in kinds:
                    prefix.append(w)
            for w in same:
                score += r["weight_same"] / df.get(w, 1)
            for w in prefix:
                score += r["weight_prefix"] / df.get(w, 1)
            covered = (len(same) + len(prefix)) / len(words)
            if same or prefix:
                score += covered        # un termine detto tutto è più vicino
            if same:
                why.append(why_of["same"].replace("{words}", ", ".join(same)))
            if prefix:
                why.append(why_of["prefix"].replace(
                    "{stems}", ", ".join(w[:r["prefix"]] + "-" for w in prefix)))
            # da sole, le parole che stanno in molti termini non bastano
            rare = [w for w in same + prefix if df.get(w, 1) <= rare_at]
            if not rare and covered < 1.0:
                score = 0.0
        for syn in synonyms:
            sw = " ".join(fold_words(syn, r))
            # a parole intere: «ta» non è dentro «strato»
            if sw and f" {sw} " in f" {folded} ":
                # dentro una frase: più parole del sinonimo dette, più vicino
                # («argilla grigia scura» è grigio scuro prima che grigio)
                score = max(score, float(r["score_synonym_exact"]) if sw == folded
                            else float(r["score_synonym_inside"]) * len(sw.split(" ")))
                why.append(why_of["synonym"].replace("{synonym}", syn))
        if score <= 0:
            continue
        if concept not in found or found[concept]["score"] < _round(score):
            found[concept] = {"concept": concept, "label": label, "scheme": scheme,
                              "why": "; ".join(why), "score": _round(score)}
    ranked = sorted(found.values(), key=lambda x: (-x["score"], x["label"]))
    return ranked[:max(0, int(limit))]
