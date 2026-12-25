# The datamodel chain: StratiField's step

StratiField · for whoever moves a change of the datamodel through the tools.

What a stratigraphic unit is, which nodes and connections exist, what a quality
is called: all of it is declared once, in s3Dgraphy's datamodel. Between a change
there and the moment every tool reads it there is a chain of steps that someone
runs, because no tool reads another repository at run time. The whole chain —
every tool, every script, every check — is told in one place, in s3Dgraphy's
manual, and is not copied here:

**[Datamodel propagation](https://github.com/ExtendedMatrix/s3Dgraphy/blob/s3dgraphy_v1.6dev/docs/DATAMODEL_PROPAGATION.md)**
(s3Dgraphy, branch `s3dgraphy_v1.6dev`, `docs/DATAMODEL_PROPAGATION.md`).

## StratiField's place in it

StratiField holds the datamodel in two ways, and so moves in two ways:

1. **It imports s3Dgraphy.** `pyproject.toml` pins it
   (`s3dgraphy>=1.6.0.dev235` on 1.6.0.dev11), and the image installs the version
   `S3DGRAPHY_VERSION` names. The contract of the tools, the CRDT operations of
   the local container, the qualia names in the sheet's language: all of it moves
   when the pin moves.
2. **It vendors the compiled sheets**, which stratigraph-templates built against a
   snapshot of the datamodel. They move when `./sync-schede.sh` runs and the diff
   is committed (see [The vendored copies](VENDORED-COPIES.md)).

So after a new datamodel, StratiField's step comes **last**: s3Dgraphy is
released, stratigraph-templates rebuilds its sheets (`./em.sh after-bump`
there), then here:

```bash
./em.sh sync-schede
.venv/bin/pip install "s3dgraphy==<the new version>"   # and raise the pin in pyproject.toml
.venv/bin/python -m pytest -q
```

## What StratiField checks by itself

Every compiled sheet carries, in `header.datamodel`, the versions and the
fingerprint of the datamodel it was built on. At load, StratiField compares them
with the s3Dgraphy it runs on (`app/scheda.py`, `check_datamodel`). It **does not
block**: a sheet's recipe is five operations that the room applies with its own
s3Dgraphy. It makes the difference visible:

| the check says | the log | the sheet |
|---|---|---|
| aligned | nothing | nothing |
| differs | a warning, once per sheet version | *Built on another datamodel than this node's:* and which parts differ |
| no fingerprint (compiled before it existed) | info | *Compiled before the datamodel fingerprint: it cannot be checked in full.* |
| unchecked (this s3Dgraphy cannot compute it) | — | *This node cannot compute the datamodel fingerprint: the sheet is not checked.* |

`sync-schede.sh` prints both fingerprints when it runs, and
`tests/test_la_scheda_diventa_operazioni.py::test_the_vendored_copy_is_the_compiled_form_and_not_stale`
goes red when the vendored copy is behind the sibling `dist/`.
