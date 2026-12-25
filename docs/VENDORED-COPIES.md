# The vendored copies: the four syncs

StratiField · for whoever updates what StratiField carries from other
repositories. StratiField never reads another repository at run time: a field
node must answer with what it was built with, and a page in a trench must be
legible when the node itself is the thing that is down. So four things are
**copied in and committed**, each by its own script, and each script prints what
it copied so that the diff can be reviewed.

None of the copies is edited by hand: the next sync overwrites it. A change is
made at the source, then synced.

| script | copies | from | into | run it when |
|---|---|---|---|---|
| `./sync-schede.sh [path]` | the **compiled sheets** (definitions), their vocabularies, and the sheets of the community packages this node declares | `stratigraph-templates/dist/schede/` | `schede/`, `vocabolari/` | stratigraph-templates rebuilt its sheets — for instance after a new s3Dgraphy datamodel (`./em.sh after-bump` there) |
| `./sync-brand.sh [path]` | the **look**: theme, skins, fonts, the two logos the page uses; and `confirm.js`, the shared confirmation dialogue | `stratigraph-brand/`; `confirm.js` from `stratigraph-server/app/node_admin/` | `web/brand/`, `web/confirm.js` | the brand changed |
| `./sync-basi.sh [path]` | the **catalogue of base maps** that the map and EMStudio share | `s3Dgraphy/src/s3dgraphy/JSON_config/em_basemap_sources.json` | `app/basi.json` | a base map was added, or its `offline` flag changed |
| `./sync-phrasebook.sh [path]` | the compiled **phrasebook**: `tools.json` (the field tools and the terms of their closed lists) and `phrases.json` | `stratigraph-templates/dist/phrasebook/` | `phrasebook/` | the phrasebook was rebuilt (`stratigraph-templates phrasebook-build`) |

Without an argument each script uses the sibling checkout (`../stratigraph-templates`,
`../stratigraph-brand`, `../s3Dgraphy`); with one, the path given.
`./em.sh sync-schede` runs the first.

## The sheets

`sync-schede.sh` copies every compiled version of every sheet, with
`schede/index.json`. A compiled version never changes: what is copied is what a
unit will say it was compiled with. Look in the diff for a version that
**changed** rather than appeared.

- A sheet that `dist/` does not have is not touched, and is listed as
  *only here* (today `iaa-dana-locus-2026`, until its licence lets it move to
  stratigraph-templates).
- It resolves the vocabularies the sheets name into `vocabolari/`, with their
  licences and a `NOTICE`.
- It prints, for the latest version of each sheet, the datamodel it was built on,
  and the fingerprint of the s3Dgraphy this app runs on: whoever syncs sees at
  once whether they agree (see [The datamodel chain](DATAMODEL-CHAIN.md)).
- `STRATIGRAPH_SCHEDE_DIR` still points the service at another directory, for
  development only, and the log says so.

### The sheets of a community package

A community package (an EM Profile, `ExtendedMatrix/em-profiles`) can carry a
sheet and the vocabularies its boxes offer. A node serves those it **declares**
in `pacchetti.json` (id and version; the file ships with none), taken at sync
like every other sheet — never at run time:

```bash
STRATIGRAPH_PACKAGES_PATH=../em-profiles/examples ./em.sh sync-schede
```

`scripts/sync_pacchetti.py` verifies each compiled sheet against its digest
before anything is written, copies it byte for byte into `schede/<id>/`, and
resolves its vocabularies of tier A and B into `vocabolari/<prefix>/<slug>.json`,
with the package's licence and a `NOTICE` beside them. A mixed package gives its
data, never its code. A version no longer declared stays (a unit compiled with
it is read back with it), marked `declared: false` in `schede/index.json`.
`GET /v1/schede` names the package of each such sheet, and the page says
*community package …*.

### The terms near what is written

A box that a vocabulary may classify is text; while it is written or dictated,
the standard terms near it are offered, and a tap writes the term with its
concept. One rule decides *near* (words in common, the same stem, a declared
synonym, `skos:altLabel`); its parameters are `app/vicini_regola.json`, served
inside every vocabulary (`near_rule`) so the phone applies it from its cache
without a network. The code is twice, `app/vicini.py` and `web/vicini.js`, and
`tests/test_i_suggerimenti_mentre_scrivi.py` compares the two on every term and
synonym of the vendored vocabularies.

## The brand

The look is the StratiGraph guidebook's, and it arrives as a copy rather than a
link to the node: a theme fetched over the network would leave the page unstyled
exactly where it matters most. Only the two logos the page names are copied —
every vendored byte is served to a phone over a trench's wifi.

## The interface strings

Not a sync script, but the same idea: `scripts/ui_strings.py` reads the partners'
spreadsheet of interface translations and rewrites, in `web/index.html`, the
block between `>>> ui_strings.py` and `<<< ui_strings.py` inside `STRINGS`. It
takes only the keys the page has, only where the spreadsheet's English is the
page's English, and only if the placeholders and the domain terms survive.
`python scripts/ui_strings.py --check` exits 1 when the page is behind the
spreadsheet.
