#!/usr/bin/env bash
# StratiField — a small entry point, the same ergonomics as
# the `em.sh` of s3Dgraphy, stratigraph-templates and EMStudio. It CALLS what the
# repository has — `./sync-schede.sh`, pytest — and replaces neither.
#
# Start with:  ./em.sh help
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${STRATIFIELD_PY:-$ROOT/.venv/bin/python}"   # another Python: STRATIFIELD_PY (CI, tests)

log()  { printf '\033[1;36m▸ %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m✓ %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

need_venv() {
  [[ -x "$PY" ]] || die "no .venv here. Create it as the README says:
    python3 -m venv .venv && .venv/bin/pip install -e . -e ../s3Dgraphy"
}

help_overview() {
  cat <<'EOF'
StratiField — ./em.sh <command> [args]

  sync-schede [path]   Vendor the compiled schede from stratigraph-templates (./sync-schede.sh),
                       then show what changed. Does not commit.
                         ./em.sh sync-schede
                         ./em.sh sync-schede ../stratigraph-templates
  test [pytest args…]  The test suite (.venv/bin/python -m pytest).
                         ./em.sh test -q
  status               The s3dgraphy this node runs, and each vendored scheda's datamodel against it.
                         ./em.sh status
  devrel [<version>] [--dry-run] [--yes]
                       A dev release: gates (clean tree · main = origin/main · the s3dgraphy
                       pin on PyPI · pytest · frasario) → bump → commit → push main →
                       main:stratifield_v1.6dev → the `immagine` workflow builds, tags, publishes.
                         ./em.sh devrel --dry-run
                         ./em.sh devrel 1.6.0.dev5 --yes
  help [command]       This list, or the long help of one command.
                         ./em.sh help sync-schede

After a datamodel change the order is: s3Dgraphy → stratigraph-templates
(./em.sh after-bump) → here (./em.sh sync-schede). s3Dgraphy's
`./em.sh propagate` runs the three in that order.
EOF
}

help_sync_schede() {
  cat <<'EOF'
./em.sh sync-schede [path]

WHAT IT DOES
  Runs ./sync-schede.sh [path], unchanged: it copies
  stratigraph-templates/dist/schede/ into schede/ (from the sibling checkout, or
  the path you give), resolves the vocabularies the schede name into
  vocabolari/ with templates' own Python, and prints:
    · one line per scheda: versions, latest, datamodel nodes/connections;
    · the schede that live ONLY HERE and are never overwritten (on 2026-10-01:
      iaa-dana-locus-2026, until its licence lets it move to templates);
    · the fingerprint of the latest version of each vendored scheda against the
      s3dgraphy this node runs (= aligned, ≠ moved, · compiled before the
      fingerprint);
    · the COMMUNITY PACKAGES pacchetti.json declares (MICRO-PL13): each one's
      scheda, verified against its digest, into schede/<id>/, and its
      vocabularies of tier A and B into vocabolari/<prefix>/ — only the data,
      never a package's code. Looked for in STRATIGRAPH_PACKAGES_PATH
      (colon-separated folders or zips), then ../em-profiles/profiles.
        STRATIGRAPH_PACKAGES_PATH=../em-profiles/examples ./em.sh sync-schede
  Then `git status --short` of schede/ and vocabolari/.

WHAT IT DOES NOT DO
  It does not build the schede (stratigraph-templates: ./em.sh build), does not
  commit, does not touch a scheda that only lives here.

WHEN
  After stratigraph-templates rebuilt dist/schede (its ./em.sh after-bump).

EXAMPLE
  $ ./em.sh sync-schede
  synced the compiled schede from …/stratigraph-templates (commit 16dafe8, dist/schede NOT committed there)
    iccd-us-2021   2.0.0 …
    only here, not from templates: iaa-dana-locus-2026  (last change 2026-10-26 …)
    s3dgraphy here   1.6.0.dev25  datamodel sha256:aab44dda…
    = iccd-us-2021   2.0.0  datamodel sha256:aab44dda… on connections, node_registry, nodes, qualia
   M schede/iccd-us-2021/2.0.0.json

IF IT FAILS
  "no dist/schede/index.json" → build in templates first, or pass its path.
  A ≠ line → the scheda was built on another datamodel: rebuild in templates
  (./em.sh after-bump there), then sync again. At run time StratiField does not
  block on it: it shows a notice on the scheda.
EOF
}

help_test() {
  cat <<'EOF'
./em.sh test [pytest args…]

  .venv/bin/python -m pytest [args] (testpaths = tests). Writes nothing.
  Example: ./em.sh test -q tests/test_la_scheda_diventa_operazioni.py
  test_the_vendored_copy_is_the_compiled_form_and_not_stale compares schede/
  with the sibling templates' dist/: red after templates rebuilt → ./em.sh sync-schede.
EOF
}

help_status() {
  cat <<'EOF'
./em.sh status

  The s3dgraphy this node runs (version, and where it is imported from: an
  editable ../s3Dgraphy or a PyPI release), its datamodel fingerprint, and, for
  the latest version of each vendored scheda, its datamodel against it —
  compared on the files the scheda was built from, as app/scheda.py
  check_datamodel does at load. Writes nothing.
  Example:
    $ ./em.sh status
    s3dgraphy 1.6.0.dev25  …/s3Dgraphy/src/s3dgraphy (editable)
    = iccd-us-2021  2.0.0  built on connections, node_registry, nodes, qualia
    · iaa-dana-locus-2026  0.1.1  compiled before the fingerprint (only here)
EOF
}

help_devrel() {
  cat <<'EOF'
./em.sh devrel [<version>] [--dry-run] [--yes]

WHAT IT DOES
  A dev release of StratiField, the same gesture as EMStudio's `./em.sh devrel`.
  Without <version> it takes the next dev (1.6.0.dev4 → 1.6.0.dev5); with one,
  that one (PEP 440, greater than the current). It prints the branch, the
  version current → new, the tag v<semver> (1.6.0.dev5 → v1.6.0-dev.5, the
  name the `immagine` workflow gives it), the s3dgraphy pin, the gates.

  THE GATES, in this order, before anything is written; it stops at the first
  that does not pass and says why:
    1. the working tree is clean for the tracked files;
    2. this is main, and main = origin/main (fetched now);
    3. the s3dgraphy pyproject.toml asks for is on PyPI (published · not
       published · could not check — and "could not check" refuses);
    4. pytest is green (.venv/bin/python -m pytest -q -p no:cacheprovider);
    5. the frasario has 0 wrong phrases (scripts/misura_frasario.py --cancello);
    6. the tag does not exist yet, here or on origin.
  Then, still before writing: origin/stratifield_v1.6dev must be an ancestor of
  main, or the push to the branch could only be a force push, which it never is.

  THEN (not with --dry-run): a question (y/N) unless --yes, a countdown (Ctrl-C
  stops it), and:
    · version in pyproject.toml AND __version__ in app/main.py;
    · commit «StratiField <version>» of those two files, nothing else;
    · git push origin main;
    · git push origin main:stratifield_v1.6dev (fast-forward only, never force);
    · waits for the `immagine` run of that commit on the branch (gh run watch);
    · checks the tag v<semver> is on origin (the workflow puts it there);
    · says where the image is: ghcr.io/<owner>/<repo>:<semver>.

  --dry-run   runs the gates, prints what would be written and pushed, writes
              nothing, tags nothing, pushes nothing.
  --yes       no question (the countdown stays).

WHAT IT DOES NOT DO
  It does not publish s3dgraphy (that is s3Dgraphy's release, first), does not
  tag by itself (the workflow tags after the image is published), never force
  pushes, never releases from a branch other than main.

IF IT FAILS
  gate 1 → commit or drop your changes first: a release is what is committed.
  gate 2 → pull or push main first.
  gate 3 → publish the s3dgraphy dev first, then StratiField.
  gate 4/5 → the red tests, the wrong phrases: fix them, never skip them.
  gate 6 → the version is taken: pass the next one.
  after the push, the workflow red → gh run view --log-failed; the version is
  already bumped on main: fix and run ./em.sh devrel with the next version.
EOF
}

do_help() {
  case "${1:-}" in
    "") help_overview ;;
    sync-schede) help_sync_schede ;;
    test|status|devrel) "help_$1" ;;
    *) die "no command '$1'. ./em.sh help lists them." ;;
  esac
}

do_status() {
  need_venv
  "$PY" - "$ROOT/schede" <<'EOF'
import json, pathlib, sys
dst = pathlib.Path(sys.argv[1])
try:
    import s3dgraphy
    from s3dgraphy.datamodel import datamodel_fingerprint
except Exception as exc:
    print(f"s3dgraphy: no fingerprint here ({exc.__class__.__name__}: {exc})"); raise SystemExit(2)
where = s3dgraphy.__file__.rsplit("/__init__.py", 1)[0]
kind = "site-packages" if "site-packages" in where else "editable"
fp = datamodel_fingerprint(); here = fp.get("digests") or {}
print(f"s3dgraphy {s3dgraphy.__version__}  {where} ({kind})")
print(f"datamodel {fp['digest']}")
index = json.loads((dst / "index.json").read_text(encoding="utf-8"))
moved_any = False
for sid, e in sorted(index["schede"].items()):
    latest = e["latest"]
    head = json.loads((dst / e["versions"][latest]["path"]).read_text(encoding="utf-8"))["header"]
    dm = head.get("datamodel") or {}
    files = dm.get("files") or {}
    tag = "  (only here)" if e.get("only_here") else ""
    if files:
        moved = [n for n, x in sorted(files.items()) if (x or {}).get("digest") != here.get(n)]
        moved_any |= bool(moved)
        print(f"  {'≠' if moved else '='} {sid:<26} {latest:<8} s3dgraphy {dm.get('s3dgraphy', '?'):<12} built on "
              + ", ".join(sorted(files)) + (f" — moved: {', '.join(moved)}" if moved else "") + tag)
    else:
        print(f"  · {sid:<26} {latest:<8} {dm.get('digest') or 'compiled before the fingerprint'}{tag}")
raise SystemExit(1 if moved_any else 0)
EOF
}

# ── the dev release ─────────────────────────────────────────────────────────
#
# Modelled on EMStudio's `do_devrel` and `do_release_branch`. One difference,
# and it is StratiField's rule (16 Dec 2026, README "L'immagine"): the commit is
# made on main, and the RELEASE BRANCH is moved to main with a fast-forward;
# the `immagine` workflow on that branch builds, publishes and tags. So this
# command does not tag: it checks the tag arrived.

RELEASE_BRANCH="${STRATIFIELD_RELEASE_BRANCH:-stratifield_v1.6dev}"
warn() { printf '\033[1;33m! %s\033[0m\n' "$*" >&2; }

pyproject_version() { sed -nE 's/^version = "([^"]+)".*/\1/p' "$ROOT/pyproject.toml" | head -1; }
app_version()       { sed -nE 's/^__version__ = "([^"]+)".*/\1/p' "$ROOT/app/main.py" | head -1; }
pinned_s3dgraphy()  { sed -nE 's/.*"s3dgraphy(\[[a-z,]+\])?(==|>=)([0-9][0-9a-z.]*)".*/\3/p' "$ROOT/pyproject.toml" | head -1; }
#: the SAME rule as immagine.yml (`decidi`): 1.6.0.dev5 → 1.6.0-dev.5
semver_of()         { printf '%s' "$1" | sed -E 's/\.?(dev|a|b|rc)\.?([0-9]+)$/-\1.\2/'; }

next_dev_version() {
  local v="$1"
  [[ "$v" =~ ^(.*\.dev)([0-9]+)$ ]] || die "$v is not a dev version: say the one you want, \
./em.sh devrel <version>"
  printf '%s%s' "${BASH_REMATCH[1]}" "$((BASH_REMATCH[2] + 1))"
}

#: 0 if $2 is a PEP 440 version greater than $1
version_after() {
  "$PY" - "$1" "$2" <<'EOF'
import sys
from packaging.version import InvalidVersion, Version
try:
    raise SystemExit(0 if Version(sys.argv[2]) > Version(sys.argv[1]) else 1)
except InvalidVersion:
    raise SystemExit(2)
EOF
}

#: 0 published · 1 not published · 2 could not check (and that refuses)
pypi_has() {
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 \
          "https://pypi.org/pypi/s3dgraphy/$1/json" 2>/dev/null || true)"
  case "$code" in 200) return 0 ;; 404) return 1 ;; *) return 2 ;; esac
}

gate() { printf '\033[1;36m▸ gate %s\033[0m\n' "$*"; }

devrel_gates() {
  local tag="$1" pin="$2" rc

  gate "1/6 the working tree is clean for the tracked files"
  local dirty
  dirty="$(git -C "$ROOT" status --porcelain --untracked-files=no)"
  [[ -z "$dirty" ]] || die "gate 1: the working tree is not clean. A release is what \
is COMMITTED; these tracked files are changed:
$dirty"

  gate "2/6 this is main, and main = origin/main"
  local branch
  branch="$(git -C "$ROOT" branch --show-current)"
  [[ "$branch" == "main" ]] || die "gate 2: this checkout is on '${branch:-a detached HEAD}'. \
StratiField releases from main, moved to $RELEASE_BRANCH by a fast-forward"
  git -C "$ROOT" fetch -q origin main \
    || die "gate 2: cannot fetch origin (no network?): main = origin/main is not verified"
  # the release branch too, for the fast-forward check below (absent = first time)
  git -C "$ROOT" fetch -q origin "+refs/heads/$RELEASE_BRANCH:refs/remotes/origin/$RELEASE_BRANCH" \
    2>/dev/null || true
  local here there
  here="$(git -C "$ROOT" rev-parse HEAD)"; there="$(git -C "$ROOT" rev-parse origin/main)"
  [[ "$here" == "$there" ]] || die "gate 2: main is $(git -C "$ROOT" rev-parse --short HEAD), \
origin/main is $(git -C "$ROOT" rev-parse --short origin/main) \
($(git -C "$ROOT" rev-list --count origin/main..HEAD) ahead, \
$(git -C "$ROOT" rev-list --count HEAD..origin/main) behind): pull or push first"

  gate "3/6 s3dgraphy $pin, the one pyproject.toml asks for, is on PyPI"
  [[ -n "$pin" ]] || die "gate 3: no s3dgraphy pin in pyproject.toml"
  rc=0; pypi_has "$pin" || rc=$?
  case "$rc" in
    0) ;;
    1) die "gate 3: s3dgraphy $pin is NOT on PyPI. Publish the s3dgraphy dev first \
(in s3Dgraphy), then StratiField: the image installs it from PyPI" ;;
    *) die "gate 3: could not reach PyPI to check s3dgraphy $pin. A gate that cannot \
check does not answer yes" ;;
  esac

  gate "4/6 pytest is green"
  need_venv
  (cd "$ROOT" && "$PY" -m pytest -q -p no:cacheprovider) \
    || die "gate 4: pytest is red. Fix the cause; never skip the test"

  gate "5/6 the frasario has 0 wrong phrases"
  (cd "$ROOT" && "$PY" scripts/misura_frasario.py --cancello | tail -1) \
    || die "gate 5: the frasario has wrong phrases (scripts/misura_frasario.py --csv out.csv \
says which)"

  gate "6/6 the tag $tag does not exist yet"
  ! git -C "$ROOT" rev-parse -q --verify "refs/tags/$tag" >/dev/null \
    || die "gate 6: $tag exists here: the version is taken, pass the next one"
  rc=0; git -C "$ROOT" ls-remote --exit-code --tags origin "refs/tags/$tag" >/dev/null || rc=$?
  case "$rc" in
    2) ;;
    0) die "gate 6: $tag exists on origin: the version is taken, pass the next one" ;;
    *) die "gate 6: cannot ask origin for its tags (no network?)" ;;
  esac

  # not a gate of the list, but a refusal before anything is written: the push
  # to the branch is a fast-forward or it is nothing
  if git -C "$ROOT" rev-parse -q --verify "refs/remotes/origin/$RELEASE_BRANCH" >/dev/null; then
    git -C "$ROOT" merge-base --is-ancestor "origin/$RELEASE_BRANCH" HEAD \
      || die "origin/$RELEASE_BRANCH has commits main does not have: the push \
main:$RELEASE_BRANCH would not be a fast-forward, and it is never forced. Look at \
git log HEAD..origin/$RELEASE_BRANCH"
  fi
  ok "all gates passed"
}

countdown() {
  local n="${1:-5}"
  printf 'starting in'
  while (( n > 0 )); do printf ' %s…' "${n}"; sleep 1; n=$((n - 1)); done
  printf ' now\n'
}

do_devrel() {
  local dry=0 yes=0 wanted=""
  for arg in "$@"; do
    case "$arg" in
      --dry-run) dry=1 ;;
      --yes|-y)  yes=1 ;;
      -*)        die "unknown option for devrel: $arg (./em.sh help devrel)" ;;
      *)         [[ -z "$wanted" ]] || die "one version only: '$wanted' and '$arg'"
                 wanted="$arg" ;;
    esac
  done
  need_venv

  local current app next tag semver pin branch
  current="$(pyproject_version)"; app="$(app_version)"
  [[ -n "$current" && "$current" == "$app" ]] || die "pyproject.toml says '$current' and \
app/main.py says '$app': they must agree before a release (a test refuses it too)"
  next="${wanted:-$(next_dev_version "$current")}"
  local rc=0; version_after "$current" "$next" || rc=$?
  case "$rc" in
    0) ;;
    2) die "'$next' is not a PEP 440 version (e.g. 1.6.0.dev5)" ;;
    *) die "'$next' is not after $current" ;;
  esac
  semver="$(semver_of "$next")"; tag="v$semver"
  pin="$(pinned_s3dgraphy)"
  branch="$(git -C "$ROOT" branch --show-current)"
  local repo image
  repo="$(git -C "$ROOT" remote get-url origin | sed -E 's#^(https://github.com/|git@github.com:)##; s#\.git$##')"
  image="ghcr.io/$(printf '%s' "$repo" | tr '[:upper:]' '[:lower:]'):$semver"

  echo "════════════════════════════════════════════"
  echo "  StratiField dev release$([[ $dry -eq 1 ]] && echo '  (dry run)')"
  echo "════════════════════════════════════════════"
  echo "  branch        ${branch:-detached HEAD} → $RELEASE_BRANCH (fast-forward)"
  echo "  version       $current → $next"
  echo "  tag           $tag (put by the immagine workflow)"
  echo "  s3dgraphy pin >=$pin"
  echo "  gates         clean tree · main = origin/main · the pin on PyPI"
  echo "                pytest · frasario 0 wrong · the tag is new"
  echo "  files touched pyproject.toml · app/main.py (__version__)"
  echo "  then          commit «StratiField ${next}» · push main"
  echo "                push main:$RELEASE_BRANCH → immagine builds, publishes, tags"
  echo "  image         $image"
  echo "════════════════════════════════════════════"

  devrel_gates "$tag" "$pin"

  if [[ "$dry" -eq 1 ]]; then
    echo
    echo "would set:"
    echo "  pyproject.toml   version = \"$next\""
    echo "  app/main.py      __version__ = \"$next\""
    echo "would run:"
    echo "  git commit -m \"StratiField $next\" -- pyproject.toml app/main.py"
    echo "  git push origin main"
    echo "  git push origin main:$RELEASE_BRANCH"
    echo "  gh run watch <the immagine run of that commit on $RELEASE_BRANCH>"
    echo "  git ls-remote --tags origin refs/tags/$tag"
    ok "dry run: nothing was written, nothing was tagged, nothing was pushed"
    return 0
  fi

  if [[ "$yes" -eq 0 ]]; then
    [[ -t 0 ]] || die "no terminal to ask: pass --yes to release without the question"
    printf 'Release StratiField %s (%s)? (y/N): ' "$next" "$tag"
    local reply; read -r reply
    [[ "$reply" =~ ^[Yy]$ ]] || { log "cancelled — nothing written"; return 0; }
  fi
  countdown 5

  log "version $current → $next"
  sed -i.bak -E "s/^version = \"$current\"/version = \"$next\"/" "$ROOT/pyproject.toml"
  sed -i.bak -E "s/^__version__ = \"$current\"/__version__ = \"$next\"/" "$ROOT/app/main.py"
  rm -f "$ROOT/pyproject.toml.bak" "$ROOT/app/main.py.bak"
  [[ "$(pyproject_version)" == "$next" && "$(app_version)" == "$next" ]] \
    || die "the bump did not land in both files: look at git diff"

  git -C "$ROOT" commit -q -m "StratiField $next" -- pyproject.toml app/main.py
  local sha; sha="$(git -C "$ROOT" rev-parse HEAD)"
  log "push main"
  git -C "$ROOT" push origin main
  log "push main:$RELEASE_BRANCH (fast-forward only)"
  git -C "$ROOT" push origin "main:$RELEASE_BRANCH" \
    || die "the branch refused the fast-forward: it diverged. Nothing forced; main is pushed"

  command -v gh >/dev/null || die "no gh here: follow the immagine run on GitHub Actions"
  log "waiting for the immagine run of ${sha:0:7} on $RELEASE_BRANCH"
  local run="" tries=0
  while [[ -z "$run" && $tries -lt 30 ]]; do
    run="$(gh run list --workflow immagine.yml --branch "$RELEASE_BRANCH" --commit "$sha" \
            --json databaseId -q '.[0].databaseId' 2>/dev/null || true)"
    [[ -n "$run" ]] || { sleep 4; tries=$((tries + 1)); }
  done
  [[ -n "$run" ]] || die "no immagine run for ${sha:0:7} after two minutes: gh run list --workflow immagine.yml"
  gh run watch "$run" --exit-status \
    || die "the immagine run $run is red: gh run view $run --log-failed"

  git -C "$ROOT" ls-remote --exit-code --tags origin "refs/tags/$tag" >/dev/null \
    || die "the run is green but $tag is not on origin: gh run view $run"
  git -C "$ROOT" fetch -q origin "refs/tags/$tag:refs/tags/$tag" || true
  ok "StratiField $next released: $tag on origin"
  echo "   image   $image"
  echo "   run     https://github.com/$repo/actions/runs/$run"
  echo "   release https://github.com/$repo/releases/tag/$tag"
}

cmd="${1:-help}"; shift || true
case "$cmd" in
  help|-h|--help) do_help "${1:-}" ;;
  sync-schede)
    log "./sync-schede.sh $*"
    (cd "$ROOT" && ./sync-schede.sh "$@")
    echo
    st="$(git -C "$ROOT" status --short -- schede vocabolari)"
    echo "changed here:"; printf '%s\n' "${st:-  (nothing)}"
    ok "sync done — nothing committed. Review: git diff schede vocabolari"
    ;;
  test)   need_venv; cd "$ROOT"; "$PY" -m pytest "$@" ;;
  status) do_status ;;
  devrel) do_devrel "$@" ;;
  *) echo "unknown command '$cmd'" >&2; echo >&2; help_overview >&2; exit 2 ;;
esac
