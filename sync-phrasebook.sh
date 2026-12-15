#!/usr/bin/env bash
# Vendor the COMPILED phrasebook from `stratigraph-templates/dist/phrasebook/` —
# the one home of what can be asked in the field (E.D., 13 December 2026; T7.3
# meeting of 15 December: «one phrasebook, in stratigraph-templates»). Same road
# as `sync-schede.sh` and as the server's `sync-phrasebook.sh`: StratiField does
# not read another repository at runtime, so the compiled form is COPIED in and
# committed, and a field node answers with the phrases it was built with.
#
#   ./sync-phrasebook.sh                          # from the sibling checkout
#   ./sync-phrasebook.sh ../stratigraph-templates # from an explicit path
#
# What it copies: `tools.json` (the catalogue of the field tools, with the terms
# of their closed vocabularies) and `phrases.json` (the common phrases).
# `app/frasario.py` reads them; nothing else here does.
#
# Never edit `phrasebook/` by hand: the next sync overwrites it. A phrase that
# is missing is proposed in stratigraph-templates, not written here.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DST="$HERE/phrasebook"
SIBLING="$(cd "$HERE/.." && pwd)/stratigraph-templates"

has_dist() { [ -f "$1/dist/phrasebook/tools.json" ]; }

SRC=""
if [ -n "${1:-}" ]; then
  for cand in "$1" "$1/stratigraph-templates"; do
    if has_dist "$cand"; then SRC="$cand"; break; fi
  done
  [ -n "$SRC" ] || { echo "no dist/phrasebook/tools.json under '$1' — run 'stratigraph-templates phrasebook-build' there" >&2; exit 1; }
fi
if [ -z "$SRC" ] && has_dist "$SIBLING"; then SRC="$SIBLING"; fi
[ -n "$SRC" ] || {
  echo "stratigraph-templates/dist/phrasebook not found beside this repo — pass a path." >&2
  exit 1
}

mkdir -p "$DST"
cp "$SRC/dist/phrasebook/tools.json" "$DST/tools.json"
cp "$SRC/dist/phrasebook/phrases.json" "$DST/phrases.json"
COMMIT="$(git -C "$SRC" rev-parse --short HEAD 2>/dev/null || echo unknown)"
DIRTY="$(git -C "$SRC" status --porcelain -- phrasebook dist/phrasebook 2>/dev/null | head -1)"
python3 - "$DST/tools.json" "$COMMIT" "${DIRTY:+dirty}" <<'PY'
import json, sys
told = json.load(open(sys.argv[1], encoding="utf-8"))
print(f"phrasebook {told['phrasebook_version']} · {told['digest']} · "
      f"stratigraph-templates {sys.argv[2]}{' (uncommitted changes)' if sys.argv[3] else ''}")
print(f"  {len(told['tools'])} tools, {told['phrases']['count']} phrases")
PY
echo "→ $DST — review the diff, commit it."
