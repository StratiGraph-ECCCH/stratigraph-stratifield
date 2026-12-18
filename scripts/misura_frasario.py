#!/usr/bin/env python3
"""Il banco di prova del frasario — due banchi, uno per ciascuna strada.

**Il frasario v0.1 (di difetto, 18 dicembre 2026).** Le 276 frasi di
`phrasebook/phrases.json` (stratigraph-templates, vendorizzato) passano dalle
regole che lo leggono (`app/frasario.py`), ciascuna CONFRONTATA SENZA SE STESSA
nell'indice: una frase che riconosce sé stessa non misura niente. Esiti:

* `regole`              — le regole riempiono la chiamata, e lo strumento è uno
                          di quelli che la frase dichiara (`tool`);
* `regole, strumento sbagliato` — riempiono una chiamata con un altro strumento;
* `centralino, famiglia giusta` — le regole si fermano (parole libere) e il
                          testo va al centralino con la famiglia giusta come
                          scelta chiusa;
* `centralino, famiglia sbagliata` / `centralino, senza famiglia`;
* per le frasi SENZA strumento (F05, F06 che aspettano il datamodel; F09, F12
  che non sono strumenti): `fuori, giusto` se le regole non scrivono niente,
  `regole su una frase senza strumento` altrimenti.

Conta per lingua e per famiglia.

**Il banco T7.3 delle regole della scrivania (`--t73`).** Quello di prima:
`tests/dati/frasi-t73.csv` da `intent.rules_parse`, contro gli attesi di
`tests/dati/frasi_t73_attese.csv`. Le regole di `/v1/say` restano per chi
lavora al tavolo, e il loro banco resta con loro.

Uso:

    .venv/bin/python scripts/misura_frasario.py              # il frasario v0.1
    .venv/bin/python scripts/misura_frasario.py --csv out.csv  # …e riga per riga
    .venv/bin/python scripts/misura_frasario.py --cancello     # exit 1 se ce n'è una sbagliata
    .venv/bin/python scripts/misura_frasario.py --t73        # il banco T7.3
    .venv/bin/python scripts/misura_frasario.py --t73 --conta
    .venv/bin/python scripts/misura_frasario.py --t73 --attese
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FRASI = ROOT / "tests" / "dati" / "frasi-t73.csv"
ATTESE = ROOT / "tests" / "dati" / "frasi_t73_attese.csv"
COLONNE_ATTESE = ["frase_id", "lingua", "testo", "esito", "strumento", "slot"]


def key(row: Dict[str, str]) -> Tuple[str, str, str]:
    return (row["frase_id"], row["lingua"], row["testo"])


def registry():
    from app.tools import build_registry
    return build_registry(None, None)


def parse(testo: str, reg) -> Dict[str, Any]:
    """`{esito, strumento, slot}` — che cosa fanno le regole con una frase,
    prima del confronto con l'atteso (`giusta` qui vuol dire «scrive»)."""
    from app.intent import rules_parse

    found = rules_parse(testo, reg)
    if found is None:
        return {"esito": "non capita", "strumento": "", "slot": ""}
    if found.stopped:
        return {"esito": "fermata", "strumento": "",
                "slot": json.dumps(found.slots, ensure_ascii=False, sort_keys=True)
                if found.slots else ""}
    if found.proposal:
        return {"esito": "proposta",
                "strumento": "+".join(p["tool"] for p in found.proposal),
                "slot": json.dumps([p["slots"] for p in found.proposal],
                                   ensure_ascii=False, sort_keys=True)}
    return {"esito": "giusta", "strumento": found.tool or "",
            "slot": json.dumps(found.slots, ensure_ascii=False, sort_keys=True)}


def read_expected() -> Dict[Tuple[str, str, str], Dict[str, str]]:
    if not ATTESE.is_file():
        return {}
    with ATTESE.open(encoding="utf-8", newline="") as fh:
        return {key(r): r for r in csv.DictReader(fh)}


def verdict(got: Dict[str, Any], expected: Optional[Dict[str, str]]) -> str:
    """L'esito di oggi, letto contro l'atteso."""
    if got["esito"] in ("non capita", "fermata"):
        return got["esito"]
    if expected is None:
        return got["esito"] + " (senza atteso)"
    same = (got["strumento"] == expected["strumento"]
            and _same_slots(got["slot"], expected["slot"]))
    if expected["esito"] == got["esito"] and same:
        return got["esito"]
    return "sbagliata"


def _same_slots(a: str, b: str) -> bool:
    try:
        return json.loads(a or "null") == json.loads(b or "null")
    except ValueError:
        return a == b


def measure_phrasebook(phrase: Dict[str, Any]) -> Dict[str, Any]:
    """Un esito per una frase del frasario v0.1, con la frase fuori
    dall'indice (vedi il docstring)."""
    from app import frasario

    # uno strumento che il nodo non offre (F05, F06: aspettano il datamodel)
    # vale come nessuno strumento: le regole devono tacere
    expected = [t for t in phrase.get("tool") or []
                if t in frasario.available_tools()]
    lang = str(phrase.get("language") or "")
    found = frasario.read(phrase["text"], language=lang, leave_out=phrase)
    tools = [c["tool"] for c in found.calls]
    if not expected:
        verdict = ("regole su una frase senza strumento"
                   if tools and found.path == "rules" else "fuori, giusto")
    elif found.path == "rules" and tools:
        # una nota incerta (describe_unit) è la risposta giusta a un rapporto
        # detto con il dubbio: conta come giusta dove la frase è di F03
        ok = all(t in expected or (t == "describe_unit" and phrase.get("family") == "F03")
                 for t in tools)
        verdict = "regole" if ok else "regole, strumento sbagliato"
    elif not found.family:
        verdict = "centralino, senza famiglia"
    elif found.family == phrase.get("family") or any(
            frasario.family_of(t) == found.family for t in expected):
        verdict = "centralino, famiglia giusta"
    else:
        verdict = "centralino, famiglia sbagliata"
    return {"id": phrase.get("id"), "language": lang,
            "family": phrase.get("family"), "expected": "|".join(expected),
            "got": "|".join(tools), "path": found.path,
            "closest": found.phrase_id, "score": round(found.score, 3),
            "verdict": verdict, "text": phrase["text"]}


#: IL CANCELLO DEL RILASCIO (`./em.sh devrel`, 18 dic 2026): le frasi in cui
#: le regole riempiono una chiamata con uno strumento che la frase NON
#: dichiara. È l'unico esito che scrive la cosa sbagliata senza chiedere: il
#: centralino che sbaglia famiglia propone una scelta chiusa e si ferma.
WRONG = ("regole, strumento sbagliato",)


def main_phrasebook(csv_out: Optional[str], gate: bool = False) -> int:
    from app import frasario

    rows = [measure_phrasebook(p) for p in frasario.phrases() if p.get("text")]
    by_lang: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    by_family: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    total: collections.Counter = collections.Counter()
    for r in rows:
        by_lang[r["language"]][r["verdict"]] += 1
        by_family[r["family"]][r["verdict"]] += 1
        total[r["verdict"]] += 1
    told = frasario.version()
    print(f"frasario {told['version']} · {told['digest'][:19]}… · {len(rows)} frasi")
    print("TOTALE", dict(sorted(total.items())))
    print("\nper lingua")
    for k, c in sorted(by_lang.items()):
        print(f"  {k:6} {sum(c.values()):4}", dict(sorted(c.items())))
    print("\nper famiglia")
    for k, c in sorted(by_family.items()):
        print(f"  {k:6} {sum(c.values()):4}", dict(sorted(c.items())))
    if csv_out:
        with open(csv_out, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    wrong = sum(total[v] for v in WRONG)
    print(f"\nsbagliate: {wrong}  ({' + '.join(WRONG)})")
    return 1 if gate and wrong else 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--t73", action="store_true",
                    help="il banco T7.3 delle regole della scrivania")
    ap.add_argument("--csv", default="", help="il frasario v0.1, riga per riga")
    ap.add_argument("--cancello", action="store_true",
                    help="esce con 1 se una frase è sbagliata (il cancello di ./em.sh devrel)")
    ap.add_argument("--conta", action="store_true", help="non riscrive il CSV")
    ap.add_argument("--attese", action="store_true",
                    help="riscrive gli attesi da ciò che fa oggi")
    args = ap.parse_args(argv)
    if not args.t73:
        return main_phrasebook(args.csv or None, gate=args.cancello)

    reg = registry()
    with FRASI.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fields = list(reader.fieldnames or [])
        rows = list(reader)

    expected = read_expected()
    counts: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    out_expected = []
    for row in rows:
        got = parse(row["testo"], reg)
        esito = verdict(got, expected.get(key(row)))
        row["oggi_strumento"] = got["strumento"]
        row["oggi_slot"] = got["slot"]
        row["oggi_esito"] = esito
        counts["it" if row["lingua"] == "it" else "altre"][esito] += 1
        out_expected.append({"frase_id": row["frase_id"], "lingua": row["lingua"],
                             "testo": row["testo"], "esito": got["esito"],
                             "strumento": got["strumento"], "slot": got["slot"]})

    if not args.conta:
        # i fine riga del file come sono (CRLF, quelli del modulo csv): il
        # diff deve mostrare le colonne cambiate, non il file intero
        with FRASI.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(rows)
    if args.attese:
        ATTESE.parent.mkdir(parents=True, exist_ok=True)
        with ATTESE.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLONNE_ATTESE, lineterminator="\n")
            writer.writeheader()
            writer.writerows(out_expected)

    for lingua, counter in sorted(counts.items()):
        print(lingua, sum(counter.values()), dict(sorted(counter.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
