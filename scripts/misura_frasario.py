#!/usr/bin/env python3
"""Il banco di prova del frasario: che cosa fa OGGI il nodo con le frasi di T7.3.

Passa ogni frase di `frasario/frasi-t73.csv` da `intent.rules_parse` (le regole,
senza modello: sul campo il modello può non esserci) e scrive che cosa ne esce
nelle colonne `oggi_strumento`, `oggi_slot`, `oggi_esito`. Le altre colonne non
si toccano: le frasi sono copie di quelle dei partner.

L'esito si legge contro gli esiti ATTESI, che stanno accanto ai test
(`tests/dati/frasi_t73_attese.csv`, chiave `frase_id` + `lingua` + `testo`):

* `giusta`     — strumento e slot come attesi, scrive subito (comando breve);
* `proposta`   — dettatura spezzata per campo, chiede conferma prima di scrivere;
* `fermata`    — cancellazione o negazione riconosciuta, niente scritto;
* `non capita` — nessuna regola la prende;
* `sbagliata`  — scrive (o propone) qualcosa di diverso dall'atteso.

Uso:

    .venv/bin/python scripts/misura_frasario.py            # aggiorna il CSV e conta
    .venv/bin/python scripts/misura_frasario.py --conta    # conta soltanto
    .venv/bin/python scripts/misura_frasario.py --attese   # riscrive gli attesi da ciò che
                                                           # fa oggi (da RILEGGERE a mano)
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

FRASI = ROOT / "frasario" / "frasi-t73.csv"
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


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--conta", action="store_true", help="non riscrive il CSV")
    ap.add_argument("--attese", action="store_true",
                    help="riscrive gli attesi da ciò che fa oggi")
    args = ap.parse_args(argv)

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
