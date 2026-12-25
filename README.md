# StratiField — the StratiGraph field assistant

> **An orchestrator, not a re-implementation.** Voice or text comes in, an intent
> comes out, a tool acts, and what changes is a **DTC-attributed write on the
> shared graph**. It does not rebuild speech-to-text: it **asks the node for a
> transcription, and the node hands it to ARC's speech service**. ARC's work
> comes from **ATRIUM** — Atrium Voice Notetaking and the Justredi Transcript
> Editor — and StratiField uses it and integrates with it rather than rewriting
> it. Nor does it rebuild the structured recording sheet (**PyArchInit**,
> **iDAI.field**), nor photos and 3D (**Tropy**, the object store,
> **Heriverse**). What was missing is the **convergence and orchestration
> layer** — and that is this.
>
> Design note: `StratiGraph-grp / WP 07 / stratigraph-chatbot_design-note.md`.

<!-- documentation-map:start -->
## Where the documentation lives

Every tool of the two families keeps its manual beside its code, and publishes it at one of the two addresses below. A manual is changed in the repository of its own tool, never here.

| Tool | Code | Manual | Published at |
| --- | --- | --- | --- |
| **Extended Matrix** | | | |
| Extended Matrix (the language) | [`zalmoxes-laran/ExtendedMatrix`](https://github.com/zalmoxes-laran/ExtendedMatrix) | [`zalmoxes-laran/ExtendedMatrix-doc`](https://github.com/zalmoxes-laran/ExtendedMatrix-doc) | <https://docs.extendedmatrix.org/en/1.5/> |
| EMStudio (editor) | [`ExtendedMatrix/EMStudio`](https://github.com/ExtendedMatrix/EMStudio) | [`ExtendedMatrix/EMStudio-doc`](https://github.com/ExtendedMatrix/EMStudio-doc) | <https://docs.extendedmatrix.org/projects/emstudio-doc/en/1.6/> |
| EM Tools (Blender add-on) | [`zalmoxes-laran/EM-blender-tools`](https://github.com/zalmoxes-laran/EM-blender-tools) | [`zalmoxes-laran/EM-blender-tools-doc`](https://github.com/zalmoxes-laran/EM-blender-tools-doc) | <https://docs.extendedmatrix.org/projects/EM-tools/en/1.5/> |
| s3Dgraphy (library) | [`ExtendedMatrix/s3Dgraphy`](https://github.com/ExtendedMatrix/s3Dgraphy) | same repository, `docs/` | <https://docs.extendedmatrix.org/projects/s3dgraphy/en/v1.5/> |
| 3D Survey Collection | [`zalmoxes-laran/3D-survey-collection`](https://github.com/zalmoxes-laran/3D-survey-collection) | [`zalmoxes-laran/3D-survey-collection-doc`](https://github.com/zalmoxes-laran/3D-survey-collection-doc) | <https://docs.extendedmatrix.org/projects/3DSC/en/1.7.0/> |
| Heriverse (web runtime) | [`StratiGraph-ECCCH/Heriverse`](https://github.com/StratiGraph-ECCCH/Heriverse) | [`StratiGraph-ECCCH/Heriverse-doc`](https://github.com/StratiGraph-ECCCH/Heriverse-doc) | <https://docs.extendedmatrix.org/projects/heriverse/en/1.5/> |
| **StratiGraph** | | | |
| The node, and its catalogue | [`StratiGraph-ECCCH/stratigraph-server`](https://github.com/StratiGraph-ECCCH/stratigraph-server) | same repository, `docs/` | <https://docs.stratigraph-eccch.eu/projects/node/en/latest/> |
| StratiField (field assistant) | [`StratiGraph-ECCCH/stratigraph-stratifield`](https://github.com/StratiGraph-ECCCH/stratigraph-stratifield) | same repository, `docs/` | <https://docs.stratigraph-eccch.eu/projects/field/en/latest/> |
| Recording templates | [`StratiGraph-ECCCH/stratigraph-templates`](https://github.com/StratiGraph-ECCCH/stratigraph-templates) | same repository, `docs/` | <https://docs.stratigraph-eccch.eu/projects/templates/en/v0.1.0/> |
| The welcome page of the manuals | — | [`StratiGraph-ECCCH/stratigraph-docs`](https://github.com/StratiGraph-ECCCH/stratigraph-docs) | <https://docs.stratigraph-eccch.eu> |
| The StratiGraph Academy | — | [`StratiGraph-ECCCH/stratigraph-academy`](https://github.com/StratiGraph-ECCCH/stratigraph-academy) | <https://academy.stratigraph-eccch.eu> |

<!-- documentation-map:end -->

## The manual

StratiField's manual is in [`docs/`](docs/index.md), published at
<https://docs.stratigraph-eccch.eu/projects/field/en/latest/>. It has two parts.

**Working in the field** — [the field node](docs/FIELD-NODE.md),
[the voice in two times](docs/VOICE.md),
[a day in the trench, on the phone](docs/TRENCH-DAY.md),
[at the desk](docs/AT-THE-DESK.md),
[series, markers and 3D models](docs/SERIES-AND-MODELS.md),
[languages](docs/LANGUAGES.md).

**Building and running StratiField** — [the tool contract, and where a write
lands](docs/TOOL-CONTRACT.md), [running it and its configuration](docs/RUNNING.md),
[hearing and interpreting](docs/HEARING-AND-INTERPRETING.md),
[posture and transports](docs/POSTURE-AND-TRANSPORTS.md),
[the vendored copies](docs/VENDORED-COPIES.md),
[the datamodel chain](docs/DATAMODEL-CHAIN.md),
[the image](docs/IMAGE.md).

## In one minute

```bash
python3 -m venv .venv
.venv/bin/pip install -e . -e ../s3Dgraphy
.venv/bin/python -m uvicorn app.main:app --reload --port 8020
curl -s localhost:8020/health | python3 -m json.tool
.venv/bin/python -m pytest -q
```

Open <http://localhost:8020/> on a phone on the same network: that is the field
client. With nothing configured it runs in development mode, open and writing
into `data/scavo.em.json`; every variable that changes that is in
[the configuration](docs/RUNNING.md#configuration) — among them
`EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES`, the minutes without use after which the
signature on a device ends (default **30**; `0` = never).

The variables are `EM_STRATIFIELD_*`; every old `EM_CHATBOT_*` still works as an
alias (30 November 2026).
