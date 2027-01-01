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

### Only the operations it decided

StratiField never writes a whole em.json into the room, nor back into the local
container: it sends operations, and only the ones the person's gesture decided.
Three of its roads load the room's graph into s3Dgraphy, change it there and read
back what changed — the bag migration ([`app/sacchetti.py`](../app/sacchetti.py)),
the translation ([`app/traduzione.py`](../app/traduzione.py)) and the
verification ([`app/verifica.py`](../app/verifica.py)) — and on those roads the
difference between *before* and *after the library read it* is **not** a list of
operations to send. What the reading drops, renames or converts is the reading's,
not the person's (E.D., 29 December 2026):

- a key of `node.data` the datamodel does not declare stays as it is. StratiField
  never calls `remove_undeclared`, and sends no removal of a field it did not
  decide to remove;
- `layout.groups`, and the layout as a whole, are never touched: no operation
  addresses the layout, and the local container is rewritten with its layout as
  it was read;
- a node the library cannot read (with s3Dgraphy dev252, one without
  `node_type`) is not removed because it is missing after the rereading: the bag
  migration removes only the `from_container` properties that `migrate_bags`
  itself took out, and only the edges it took out, by id;
- **a conversion the person did not ask for is not written into the room.** From
  s3Dgraphy dev253 the library converts, when it opens a file, 44 keys of
  `node.data` into nodes and edges. That conversion belongs to whoever owns the
  file — the server, or EMStudio, when they open and save — and StratiField does
  not send it as its own operations, even when its own reading performed it.

A room that `api.validate` calls contradictory (from dev252 a cycle in time makes
`ok` false, with the chain in `records`) opens and is worked on like any other:
StratiField does not use the library's validation as a gate. The tests are
[`tests/test_chiavi_ignote_e_gruppi_di_layout.py`](../tests/test_chiavi_ignote_e_gruppi_di_layout.py).

### Who wrote a node (s3Dgraphy dev254 and dev255, SF253b, SF253c, SF253d)

The author is tied to nodes, never to boxes (E.D., 30 December 2026). The room
may hold either form until the server converts it, so StratiField **reads both**
(`app/autori.py`, a reader that follows `authors_of` to the letter: the role — a
reviser is not the author —, inheritance graph → unit → property, replacement by
the explicit author, revisers added) and **writes only the new one**
(`app/firma.py`, calling s3Dgraphy on a copy of the room after the plan and
sending only the `has_author` edges, the author nodes and `ai_assisted` that
those functions wrote):

- `sign_new` for each node a plan creates — `has_author` only when the person is
  not the inherited author, a model always;
- `add_reviser` for the content (name, description, value) of a node that was
  there: the author, or who created it, stays the author and is never a reviser;
- **a model is a support, never an author** (E.D., 30 December 2026, 10:35,
  SF253c): the `has_author` edge to its `AuthorAINode` is always written and has
  no role, even when it changed a text that was there; `authors_of` gives it in
  `supported_by`, and the interface says «supported by» (the line under the
  box, `web/scheda.js`), never author; the Sheet's tags `insp.ai_todo`/`insp.ai_ok`
  («AI · to confirm») come from the partners' xlsx and stay as they are until it
  changes. Responsibility is human;
- **beside a model there is always a person** (E.D., 1 January 2027, 08:15,
  SF253d, which prevails over SF253c): who used the tool is the author of what
  it creates, even when a model wrote the text (`sign_new`, and
  `mark_ai_assisted(used_by=)` on a node the model wrote whole); on some fields
  of a node that was there, the author of the node stays who it is;
- `ai_assisted` (`by`, `model`, `fields`) on the node a box of a model wrote: the
  box's property, or the unit with `fields`; a new text of a model clears the
  check of the old one;
- `validated_by`/`validated_at` on that node for the check of a person. **Who
  checks without changing does not become the author** (SF253d: an editorial
  act, no `has_author` edge; SF253c's transfer of authorship is not followed).
  The signature is on the node, so on the unit it closes all the boxes the unit
  holds;
- `authorship.<box>` is no longer written. A relation a model proposes is not
  written until a person confirms it, and the edge carries `created_by` of who
  signs the operation (rule 9).

### The 44 keys, read and written (s3Dgraphy dev253)

s3Dgraphy dev253 (MICRO-PYA8, `s3Dgraphy/docs/data-to-nodes.md`) moves 44 keys
out of `node.data` into nodes, edges or declared fields. What StratiField does
about it (E.D., 29 December 2026, evening):

- **it reads `api.load_emjson(doc)`**, which reads a document as it is and
  converts nothing; it never calls `data_to_nodes.migrate`, nor opens a file
  with the roads that convert (`load_emjson_file`, `load_container`,
  `load_container_file`). A room may hold both forms until the server converts
  it when it opens it (`stratigraph-server/app/room_form.py`);
- **where it reads one of the 44 keys, it reads the new form first** and the old
  one only when the new is missing: the program of a DTC step is `software`
  (a list of `{name, version}`), then `tool` (`app/serie.py` `engine_of`); the
  act of one of its own D7 is `act_name`, then the old forms: `software[0].name`
  unless it names a program (StratiField), then `tool` (`app/tools.py` `act_of`);
- **what it writes of those keys, it writes only in the new form**: the D7 of
  every act carries `act_name: <act>` and `software: [{"name": "StratiField",
  "version"}]` (SF253 and SF253c, 30 December 2026; on 29 December the act was
  in `software`, and for a few hours on 30 December the program was named
  `stratigraph-chatbot`, which stays in `source`), never `tool`. `act_of` reads
  `act_name`, then `software`, then `tool`. Acts already written in the old
  forms are counted and proposed, never converted: `data_to_nodes.migrate`
  corrects them when the server or EMStudio converts the room;
- **the bag migration writes only the bags' operations**, never the
  conversion — even if a reading converted, the plan would be the same
  ([`tests/test_i_sacchetti_senza_la_conversione.py`](../tests/test_i_sacchetti_senza_la_conversione.py));
- keys StratiField writes that the table does not place — `scheda_links.<field>`, `written_in.<field>` on a unit, `serie`, `subjects`
  and `gcps` on a photogrammetry series — stay as they are: no form is invented
  here. They are questions for s3Dgraphy.

**The value and its reason.** A property keeps its value in `data.value` and
repeats it in `description`; when the description says why — «1400 — Set by the
office: to be checked.» — that is the reason of the value, and it stays
(MICRO-LOS1). The scheda reads its properties from the description and writes
them back with an `add_node`: now the box shows the value, the reason comes
back apart (`reasons` in the reread) and the page shows it under the box
(`web/scheda.js` `reasonLine`), and writing a new value carries the reason
along («1450 — Set by the office…», `app/operazioni.py` `keep_reason`). Only
the form the library follows counts as a reason: the value first, a dash (—),
the reason. A property that carries `data.value` (written by s3Dgraphy) gets
its new value in both places, each as a field with its own clock
([`tests/test_il_motivo_accanto_al_valore.py`](../tests/test_il_motivo_accanto_al_valore.py)).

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
