# The tool contract, and where a write lands

StratiField · for whoever changes StratiField's code or adds a capability to it.

StratiField is an orchestrator, not a re-implementation. Voice or text comes in,
an intent comes out, a tool acts, and what changes is a write on the shared
graph, attributed to a person. It does not rebuild speech-to-text (it asks the
node, which hands the audio to ARC's speech service), nor the recording sheet
(PyArchInit, iDAI.field), nor photos and 3D. What it adds is the layer where they
converge.

## The centre of gravity: the contract

Read [`app/contract.py`](../app/contract.py) first. Everything else — the speech
engine, the intent parser, the web page, the tools themselves — can be replaced.
The contract cannot: it is the shape that lets a partner add a capability by
**writing a descriptor and a thin adapter**, instead of re-architecting anything.

```python
ToolDescriptor(
    name="create_su",
    intents=["crea una nuova scheda", "nuova US"],   # what the router may map
    input_schema=[Slot("us", required=True)],        # what it needs
    output="graph-delta",                            # what it changes
    handler=...,                                     # the service behind it
)
```

The shape itself is s3Dgraphy's (`s3dgraphy.contract.core`): `app/contract.py`
gives it StratiField's names — `ToolDescriptor` **is** `Descriptor`,
`ToolRegistry` **is** `Registry`, aliases and not subclasses — so a tool written
here and one written for another client of the library are the same thing.

`ToolRegistry` registers, lists and routes; `build_registry` in
[`app/tools.py`](../app/tools.py) builds the one the service uses. `invoke` runs
a tool and returns two things, both required and not the same: a **graph delta**
(a `crmdig:D7`, whose author is the ORCID of the token) and a **spoken message**,
because the person hearing it has their hands in the soil.

**Four refusals, and each is a decision:**

1. an unknown intent is a clean *I cannot do that*, never a nearest match;
2. a declared tool with no adapter says so;
3. a missing slot is **asked for, never invented**;
4. a writing tool without an author is **refused**.

## The tools the registry declares

`GET /v1/tools` lists them, with the phrases that reach them and whether they
write. On StratiField 1.6.0.dev11 the registry declares 21:

| writes | tools |
|---|---|
| yes | `create_su`, `update_su`, `relate_su`, `number_unit`, `attach_photo_to_su`, `ingest_photos`, `retract_photo`, `close_series`, `reconstruct_series`, `build_model`, `import_scan`, `retract_model`, `migrate_bags`, `translate_text`, `validate_field`, `verify_node` |
| no | `which_project`, `query_kg`, `series_shot`, `read_survey`, `open_in_emstudio` |

They grew from five, and the five came from Elisa Dalla Longa's field card — a
thick forex card of colour-coded voice commands, an accessibility artefact that
doubles as the command spec: `create_su`, `which_project`,
`attach_photo_to_su`, `ingest_photos`, `query_kg`.

The voice reaches the same tools by another road: the phrasebook names the tool,
and the node's MCP tool builds the proposal (see [The voice in two times](VOICE.md)).
A filled sheet reaches them too: `POST /v1/scheda/{scheda_id}` hands the values
to `update_su`, which hands them to the generator in
[`app/operazioni.py`](../app/operazioni.py). One road to the writer, and
`tests/test_one_write_path.py` keeps it the only one.

## The three rules it inherits

1. **The domain lives in s3Dgraphy.** What a stratigraphic unit *is* is the
   library's answer; the tools ask it rather than restating it.
2. **The author is the token's.** ORCID, through the Keycloak realm the stack
   already runs; never a field the client filled in.
3. **Offline first.** The Field Computing Node is the host. Nothing calls out to
   a cloud; the shared room adds reach, it is not a precondition.

## Where a write lands

Two implementations of one seam, in [`app/writer.py`](../app/writer.py), chosen by
what the excavation has:

- **the room** (`RoomWriter`) — a StratiGraph Server room on the node. The delta
  becomes CRDT operations; EMStudio joins the same room and sees the unit
  appear. StratiField is another client of the room, exactly like EMStudio and
  EMtools: convergence on the graph, not coupling;
- **the local container** (`LocalWriter`) — no room, or the room cannot be
  reached. The delta goes into the node's own em.json and is delivered later.
  This is not a degraded mode: the field case is the base case.

Both answer the same three questions a tool asks — does this unit exist, what
study is this, what does the graph say — so a tool never learns which one it is
talking to.

Since 25 October 2026 every write goes to the room **with the token of whoever
made it**: [`app/scrivani.py`](../app/scrivani.py) keeps one writer per person
and room, and closes it after `EM_NODE_IDLE` seconds of silence (20 minutes by
default). The node's own token (`EM_STRATIFIELD_TOKEN`) writes only when nobody
is signed. How the same list of operations travels — the socket, the room's REST
door, the local container — is told in
[Posture and transports](POSTURE-AND-TRANSPORTS.md).

`GET /health` says which one is answering (`writes_to`), because *is what I just
said reaching the others?* is the first question anybody asks.

## What is deliberately not here

The partners' live integrations — ARC's ATRIUM voice sheets (the adapter that
reads their shape is [`app/adapters/atrium.py`](../app/adapters/atrium.py); the
live call is agreed with ARC), PyArchInit REST, ARC Document Analysis, FBK Shape
Recognition — are later slices, and the contract is ready for them. The models —
ARC's speech service for transcription, the language models for the other roles —
are registered in the node's AI suite and reached by role, not bundled here.

[`app/auth.py`](../app/auth.py) and [`app/assets.py`](../app/assets.py) are
**deliberate copies** of StratiGraph Server's, with the service name changed; at
the third service they become a shared package.
