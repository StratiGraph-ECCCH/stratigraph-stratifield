# The image, and the step no workflow can do

StratiField · for whoever publishes StratiField's container image, the one the
nodes run.

## Where the image comes from

The image is published on GHCR by `.github/workflows/immagine.yml`, **from the
development branch `stratifield_v1.6dev`, never from `main`** (16 December 2026,
the same rule as s3Dgraphy, which releases from `s3dgraphy_v1.6dev`). A push to
`main` builds nothing. A push to the branch asks whether the version in
`pyproject.toml` already has its image; if not, it builds it, publishes it and
puts the tag `v<semver>` on the branch's commit.

The workflow builds `linux/amd64` and `linux/arm64` (PSNC's node is amd64, a
field node is a Raspberry Pi, arm64), writes the **digest** in the job's
summary — the only name that really identifies an image, because a tag can move —
and ends with an **anonymous pull**.

The s3Dgraphy to install has no default: the `Dockerfile` refuses to build
without `S3DGRAPHY_VERSION`, and so does the workflow. It is set once in the
repository's *Settings → Secrets and variables → Actions → Variables*, or passed
by hand when the workflow is launched by hand (`workflow_dispatch`).

## The release, in one command

```bash
./em.sh devrel --dry-run      # the gates, and what it would do, writing nothing
./em.sh devrel                # the next dev (1.6.0.dev11 → 1.6.0.dev12)
./em.sh devrel 1.6.0.dev13    # a precise version
```

It prints the branch, the current and the new version, the tag `v<semver>`, the
s3Dgraphy pin; then the **gates**, in this order, stopping at the first that does
not pass and saying why:

1. the working tree is clean for the tracked files;
2. `main` equals `origin/main`;
3. the s3Dgraphy that `pyproject.toml` requires is on PyPI;
4. `pytest` is green;
5. the phrasebook measure has 0 wrong (`scripts/misura_frasario.py --cancello`);
6. the tag does not exist yet.

Then it asks for confirmation (or `--yes`), counts down, and does by hand what
used to be three steps:

```bash
# 1. on main: raise `version` in pyproject.toml AND `__version__` in app/main.py, commit, push
git push origin main
# 2. bring the branch to main, fast-forward only (no force push: if refused, the branch diverged)
git push origin main:stratifield_v1.6dev
# 3. the `immagine` workflow builds, publishes on GHCR and puts the tag v<semver>
```

It waits for the workflow (`gh run watch`), checks that the tag reached origin,
and says where the image is. `./em.sh help devrel` tells the rest. A `v*` tag
pushed by hand still builds (and must match the version in `pyproject.toml`).

## Making the package public — by hand, once

**On the first push GHCR creates the package PRIVATE.** The workflow is green,
the push really succeeded, and whoever must mirror the image cannot pull
anything.

It cannot be automated. Measured on 22 September 2026 with the `gh` token, the
REST API has no route to change the visibility of a container package:

```text
GET   /orgs/{org}/packages/container/{name}   → 404 «Package not found.»
                                                 (the route's own documentation_url:
                                                  the route EXISTS)
PATCH /orgs/{org}/packages/container/{name}   → 404 «Not Found»
                                                 (a generic documentation_url:
                                                  the verb is not routed)
```

— the same answer an invented route gives. So it is a step for a person:

1. the package page — from the repository, right column, **Packages**, or
   `https://github.com/orgs/<org>/packages`;
2. **Package settings** (top right of the package page);
3. at the bottom, **Danger Zone** → **Change package visibility** → **Public**,
   and type the package name to confirm;
4. still in Package settings, **Manage Actions access**: the repository that
   publishes must be listed with *Write* (the first push adds it by itself; worth
   a look).

Then, from your own computer and without logging in:

```bash
./scripts/verifica-tirata-anonima.sh ghcr.io/<org>/<image>:v1.2.3
```

which is the same script the workflow runs as its last step.

*(The four clicks are GitHub's interface as documented; they were not checked
with the eyes, because no package existed yet to look at. The rest of this
section is measured.)*
