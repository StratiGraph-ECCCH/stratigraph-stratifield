# StratiField — the StratiGraph field assistant

> **An orchestrator, not a re-implementation.** Voice or text comes in, an intent
> comes out, a tool acts, and what changes is a **DTC-attributed write on the
> shared graph**. It does not rebuild speech-to-text: it **asks the node for a
> transcription, and the node hands it to ARC's speech service** (the role
> `transcription` in the node's AI suite, reached through the switchboard). ARC's
> work comes from **ATRIUM** — Atrium Voice Notetaking and the Justredi
> Transcript Editor — and StratiField uses it and integrates with it rather than
> rewriting it. Nor does it rebuild the structured recording sheet
> (**PyArchInit**, **iDAI.field**), nor photos and 3D (**Tropy**, the object
> store, **Heriverse**). What was missing is the **convergence and orchestration
> layer** — and that is this.
>
> Design note: `StratiGraph-grp / WP 07 / stratigraph-chatbot_design-note.md`.
> **One name** (30 November 2026): the variables are `EM_STRATIFIELD_*` and the
> image works in `/srv/stratifield`. The old spellings still work — every
> `EM_CHATBOT_*` is read as an alias, after the new name, and a node that starts
> with only old names says so in one line of the log; `/srv/stratigraph-chatbot`
> is a link to the new path. Four names keep the nickname on purpose, because
> they are other people's data or API, not labels: the id namespace
> `https://w3id.org/stratigraph/chatbot/tool`, the OIDC audience `em-chatbot`,
> the `chatbot` key of the server's `/v1/handoff`, and the `chatbot_data`
> volume.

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

## The centre of gravity: the tool contract

Read [`app/contract.py`](app/contract.py) first. Everything else here —
the speech engine, the intent parser, the web app, even the tools — is
replaceable. The contract is not: it is the shape that lets a partner add a
capability by **writing a descriptor and a thin adapter**, instead of
re-architecting anything.

```python
ToolDescriptor(
    name="create_su",
    intents=["crea una nuova scheda", "nuova US"],   # what the router may map
    input_schema=[Slot("us", required=True)],        # what it needs
    output="graph-delta",                            # what it changes
    handler=…,                                       # the service behind it
)
```

`ToolRegistry` registers, lists and routes. `invoke` runs, and returns two
things that are not the same and are both required: a **graph delta**
(`crmdig:D7`, author = the ORCID of the token) and a **spoken message**, because
the person hearing it has their hands in the soil.

**Four refusals, and each is a decision:** an unknown intent is a clean *I cannot
do that* (never a nearest match — acting on a sentence nobody meant puts a wrong
record in a graph that outlives the excavation); a declared tool with no adapter
says so; a missing slot is **asked for, never invented**; and a writing tool
without an author is **refused**.

## The five MVP tools

Grown from Elisa Dalla Longa's field card — a thick forex card of colour-coded
voice commands, an accessibility artefact that doubles as the command spec.

| said in the field | tool | what changes |
|---|---|---|
| "crea una nuova scheda, US 12" | `create_su` | a StratigraphicUnit in the graph |
| "in che progetto sto lavorando" | `which_project` | nothing — it answers |
| "questa foto è per la US 12" | `attach_photo_to_su` | bytes in the store, a resource on the unit |
| "ti passo delle foto" | `ingest_photos` | several at once |
| "quante unità abbiamo registrato" | `query_kg` | nothing — it answers from the graph |

## The three rules it inherits

1. **the domain lives in s3Dgraphy** — what a stratigraphic unit *is* is the
   library's answer, and the tools ask it rather than restating it;
2. **the author is the token's** — ORCID through the Keycloak realm the stack
   already runs. Never a field the client filled in: a record without a
   verifiable hand behind it is one nobody can defend three years later;
3. **offline-first** — the Field Computing Node is the host. Nothing calls out
   to a cloud; the shared room adds reach, it is not a precondition.

## Where a write lands

Two implementations of one seam, chosen by what the excavation has:

* **room** (`EM_SERVER_URL` + `EM_STRATIFIELD_ROOM`) — the StratiGraph Server room on the
  node. EMStudio joins the same room and sees the unit appear. *Convergence on
  the graph, not coupling*: the assistant is another client, exactly like
  EMStudio and EMtools;
* **local container** — no room, or the room is unreachable. The delta goes into
  the node's own em.json and syncs later. Not a degraded mode: the field case is
  the base case.

`/health` says which one is answering, because *"is what I just said reaching the
others?"* is the first question anybody asks.

## Running it

```bash
python3 -m venv .venv
.venv/bin/pip install -e . -e ../s3Dgraphy
.venv/bin/uvicorn app.main:app --reload --port 8020
curl -s localhost:8020/health | python3 -m json.tool
```

Open <http://localhost:8020/> on a phone on the same network: that is the field
client. A PWA rather than a native app (ARC's ATRIUM tools are web apps, the ecosystem is
web-first, one codebase reaches both platforms with camera, microphone and GPS)
— the heavy AI stays on the node and the device stays thin.

Tests:

```bash
.venv/bin/python -m pytest -q      # 46 passed
```

### The schede of a community package

A community package (EM Profile, `ExtendedMatrix/em-profiles`) can carry a
scheda and the vocabularies its boxes offer. A node serves those it DECLARES in
`pacchetti.json` (id + version; the file ships with none), taken at sync like
every other scheda — never at runtime, and never the 3D pose (D-10):

```bash
STRATIGRAPH_PACKAGES_PATH=../em-profiles/examples ./em.sh sync-schede
```

`scripts/sync_pacchetti.py` verifies each compiled scheda against its digest
before anything is written, copies it byte for byte into `schede/<id>/`, and
resolves its vocabularies of tier A and B into `vocabolari/<prefix>/<slug>.json`
(`GET /v1/vocabolario/<prefix>:<slug>`), with the package's licence and a
`NOTICE` beside them. A mixed package gives its data, never its code. A version
no longer declared stays (a unit compiled with it is read back with it), marked
`declared: false` in `schede/index.json`. `GET /v1/schede` names the package of
each such scheda, and the phone says «community package … / pacchetto di
comunità …».

### The terms near what is written, with or without the network

A box a vocabulary may classify (the ICCD DEFINIZIONE) is text; while it is
written or dictated, the standard terms near it are offered, and a tap writes the
term with its concept. One rule decides «near» (words in common, the same stem,
a declared synonym, `skos:altLabel`): its parameters are `app/vicini_regola.json`,
served inside every vocabulary (`near_rule`) so the phone applies it from its
cache when there is no network. The code is twice, `app/vicini.py` and
`web/vicini.js`, and `tests/test_i_suggerimenti_mentre_scrivi.py` compares the
two on every term and synonym of the vendored vocabularies.

## Configuration

Every `EM_STRATIFIELD_X` below is also read under its old name, `EM_CHATBOT_X`,
as an alias: the new name wins when both are set, and a process that finds
only old names logs one WARNING line at startup listing them.

| variable | what it does |
|---|---|
| `OIDC_ISSUER` (or `TOKEN_ENDPOINT`), `OIDC_AUDIENCE` | Keycloak/ORCID. Half-configured → the process refuses to start |
| `EM_SERVER_URL`, `EM_STRATIFIELD_ROOM`, `EM_STRATIFIELD_TOKEN` | the node's OWN room, and the token it writes with when nobody is signed (headless). A room without a token is a startup refusal |
| `EM_STRATIFIELD_SEAT` | `seated` keeps the headless node's socket open in its room (it appears in the roster and beats `still_here` at the cadence the room declares). Anything else, or unset, is **bursts**: open for an act, closed when the request ends. People choose for themselves in the page («I am sitting at this computer»), never by inference |
| `EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES` | minutes without use after which the signature on this field node ends and the page asks again who is using it (default **30**; `0` = never). Counted on the device from the last touch or key; at expiry the page signs out of the realm too, so the silent sign-in at the next opening does not walk back in as the same person. When a valid Keycloak session exists at opening, the page signs by itself (`prompt=none`) and says so: «Signing as <name> · not you? change signature» (E.D., 22 December 2026) |
| `EM_STRATIFIELD_SEAT_LEASE` | seconds a person's «seated» declaration lasts if the page stops renewing it (default 90; the page renews at a third of it). A page that closes says goodbye at once; one that crashes leaves the roster when the lease runs out |
| `EM_ROOM_SERVERS` | the room servers this node may present a PERSON's token to — comma-separated, each `address` or `public=reachable` (in a container the public name is not reachable from inside). Since 25 October every write goes to the room with the token of whoever made it (`app/scrivani.py`: one writer per person and room); a server not listed here never sees a signature. `EM_SERVER_URL` is trusted by construction |
| `EM_STRATIFIELD_CONTAINER`, `EM_STRATIFIELD_STUDY` | the node's own container, for the offline case |
| `EM_ASSET_S3_ENDPOINT` / `_ACCESS_KEY` / `_SECRET_KEY` / `_BUCKET` (and `_SECURE`) | the photos, in any S3-compatible object store (RustFS in the dev-stack), reached with `boto3` (`pip install stratifield[s3]`; the image has it). **The same variables StratiGraph Server reads**. `_SECURE` unset → the endpoint's scheme decides (`http://` → plain). Half of them set is a refusal, never a fallback; so is an old pre-RustFS name set without its `EM_ASSET_S3_*` replacement — the refusal names the variable to rename |
| `EM_STRATIFIELD_INTENT_MODEL`, `EM_STRATIFIELD_INTENT_ENDPOINT` | an intent model ON THIS NODE — `<provider>:<model>` (or a bare model name) and an OpenAI-compatible base URL, which is what Ollama, llama.cpp, llamafile and vLLM all expose. **No default endpoint, deliberately:** a default would be somebody's cloud. One without the other refuses to start; an endpoint that is not loopback/LAN is allowed but SAID, loudly, in the log and in `/health`. Unset → the rules answer, exactly as before |
| `EM_STRATIFIELD_INTENT_MODEL=node:` (or `node:<role>`), `EM_STRATIFIELD_INTENT_FALLBACK` | **the node instead of the endpoint** (30 November 2026): StratiField asks the node's switchboard (`POST /v1/ask` on `EM_SERVER_URL` or the person's room server, with the person's token) for a ROLE — `sheet_and_commands` to route a sentence, `translation` for «Traduci» — and the node picks the model, sovereign first. The answer carries `answered_by` (model, where it runs, sovereign) and `call_ref`, the node's receipt, which reaches the D7 of the act as `data.model_call` and the answer as `data.transformation.model_call`. A 409 from the node is the warning that the role is covered only by a third party's service: the phone shows the node's sentence and repeats with `accept_external: true` only on a yes. When the node does not answer, `EM_STRATIFIELD_INTENT_FALLBACK` (`openai:<model>`) at `EM_STRATIFIELD_INTENT_ENDPOINT` answers instead. It should be LOCAL; a non-local fallback is a caveat, not a refusal (30 November 2026): the node starts, the log and `/health` say it plainly, and every answer from there carries the external-model mark (`answered_by.runs_at: external`, `sovereign: false`). No service key ever lives here |
| `EM_STRATIFIELD_INTENT_TIMEOUT` | seconds one intent call may take (default 8). Short on purpose: this sits between a person speaking and a card appearing |
| `EM_STRATIFIELD_WHISPER_MODEL` | a LOCAL transcription engine, the **development fallback** — today a faster-whisper model on disk (`pip install stratifield[stt]`). The node's transcription is ARC's speech service, asked for by role (`transcription`), not this. Set → `/v1/listen` transcribes here and the field page sends audio. Unset → the page transcribes in the browser, or the text arrives already transcribed (ARC's tools), and goes to `/say`. Half-configured (a path with no model) refuses, it does not fall back |

## Hearing: the transcription engine, and the node says which

**The voice in two times** (18 December 2026, after the T7.3 meeting with ARC of
15 December, drawn by Daniel Tejerina in the plates «StratiField at the
excavation»). A voice never becomes an operation in one go: first **the text is
confirmed** — the final transcript is an editable box, a number heard wrong is
corrected with a finger — then **the act is confirmed**, on the sentence the
node's MCP tool reads back. The page, the routes and the reasons are in
[docs/VOICE.md](docs/VOICE.md).

**ARC gives the engines, two of them, and they stay two**: streaming (a short
command: partials, then a final) and offline (a diary: read later from an
address the node hands out, never from bytes passed along). Their interfaces are
in `app/speech.py`; **the only file that knows ARC's message format is
`app/arc.py`**, so when ARC publishes its documentation one file changes. Until
then StratiField talks to the fake of the server's dev stack
(`stratigraph-server/dev-stack/arc-asr-mock/`, provisional by declaration), and
the page says so in orange: a fake renders the sentence it is given, it does not
listen.

| variable | what it names |
|---|---|
| `EM_STRATIFIELD_ARC_STREAM_URL` | the streaming engine, `ws://…/stream` |
| `EM_STRATIFIELD_ARC_OFFLINE_URL` | the offline engine, `http://…/transcribe` |
| `EM_STRATIFIELD_ARC_ENGINE` | the engine's id on the node's list of models (it goes into `source.engine`) |
| `EM_STRATIFIELD_ARC_MOCK` | `1` when the engine is the dev stack's fake |

`/health` says which engines answer and whether they are fake (`voice`), and
which phrasebook the rules read.

**The browser's own recogniser is gone.** On Chrome it shipped the audio to a
server nobody in the project chose, and the voice of the field is ARC's.

**A local engine stays in the code as a development fallback, never by
default**: `EM_STRATIFIELD_WHISPER_MODEL` names a model on disk and
`POST /v1/listen` transcribes with it, for the desk's older road. It exists so
that the flow can be tested on a laptop; it is not the node's engine.

**The node may carry the models; the device stays thin.** An FCN is a mini-PC
switched on at the dig: it is the right place for a frugal model. A borrowed
tablet is not.

## Interpreting: the rules first, a model second

The same gesture as hearing, one layer up. `understand()` asks the RULES first —
the field vocabulary is closed and designed on purpose, and asking a model to
interpret a sentence that matches it exactly would be slower, less predictable
and occasionally wrong — and only then, for what they missed, the model. Which
still chooses **only among the tools the registry declares**: a model that
answered `dig_trench` is refused, so a hallucination costs a shrug and not a
wrong record.

| what | where it runs | what it needs |
|---|---|---|
| the rules | in the process, always | nothing |
| the model | on this node, behind an OpenAI-compatible endpoint | the two variables above |

`/health` says **which engine and which model**, not whether there is one: that
string is provenance, and a datum without the name of the engine that produced it
is a datum nobody can argue about later. When there is none it names the
variables that would configure it.

### The rule this is one case of

> **If the node has an AI you have functions; if it does not, you do not — and
> the surface says so.** A function that depends on a model is never faked, never
> silently disabled, and never offered as a button that does nothing: the node
> declares the capability, the surface shows what is there and names what is
> missing.

`app/speech.py` already worked this way for transcription — *it exists when it is
configured, it is never chosen in silence, and a half-configuration refuses with
a sentence* — and `/health` already declared it. This slice only opened the road
to the one client that would use it.

## L'immagine, e il passo che nessun workflow può fare

L'immagine si pubblica su GHCR con `.github/workflows/immagine.yml`, **dal
ramo di sviluppo `stratifield_v1.6dev`, mai da main** (16 dic 2026, la stessa
regola di s3Dgraphy, che rilascia da `s3dgraphy_v1.6dev`). Una spinta su main
non costruisce niente. Una spinta sul ramo chiede se la versione di
`pyproject.toml` ha già la sua immagine; se no la costruisce, la pubblica e
mette il tag `v<semver>` sul commit del ramo.

Il gesto di rilascio è un comando (18 dic 2026, sul modello di EMStudio):

```
./em.sh devrel --dry-run      # i cancelli e cosa farebbe, senza scrivere niente
./em.sh devrel                # la dev successiva (1.6.0.dev4 → 1.6.0.dev5)
./em.sh devrel 1.6.0.dev7     # una versione precisa
```

Stampa ramo, versione attuale → nuova, il tag `v<semver>`, il pin di
s3dgraphy; poi i **cancelli**, in quest'ordine, e si ferma al primo che non
passa dicendo perché: working tree pulito per i file tracciati; main =
origin/main; la s3dgraphy richiesta da `pyproject.toml` è su PyPI; `pytest`
verde; frasario con 0 sbagliate (`scripts/misura_frasario.py --cancello`); il
tag non esiste già. Poi chiede conferma (o `--yes`), conta alla rovescia, e fa
a mano ciò che prima si faceva in tre passi — che restano qui come spiegazione
di che cosa fa:

```
# 1. su main: alza `version` in pyproject.toml E `__version__` in app/main.py, committa, spingi
git push origin main
# 2. porta il ramo a main, solo fast-forward (niente force push: se rifiuta, il ramo ha divergito)
git push origin main:stratifield_v1.6dev
# 3. il workflow `immagine` costruisce, pubblica su GHCR e mette il tag v<semver>
```

Il comando aspetta il workflow (`gh run watch`), controlla che il tag sia
arrivato su origin e dice dove sta l'immagine. `./em.sh help devrel` per tutto.

Un tag `v*` spinto a mano costruisce ancora (e deve coincidere con la versione
di `pyproject.toml`); il lancio a mano (`workflow_dispatch`) resta.

Il workflow costruisce `linux/amd64` e `linux/arm64` (PSNC è amd64, il nodo di
campo è un Raspberry arm64), scrive il **digest** nel sommario del job — che è
l'unico nome che identifica davvero un'immagine, perché un tag si può muovere —
e finisce con una tirata **anonima**.

La versione di s3Dgraphy da installare NON ha un default: il `Dockerfile`
rifiuta di costruire senza, e il workflow fa lo stesso. Va messa una volta in
**Settings → Secrets and variables → Actions → Variables**, con nome
`S3DGRAPHY_VERSION`; oppure si passa a mano lanciando il workflow.

### Rendere PUBBLICO il pacchetto — a mano, una volta sola

**Al primo push GHCR crea il pacchetto PRIVATO.** Il workflow diventa verde, il
push è riuscito davvero, e chi deve specchiare l'immagine non può tirare
niente.

Non si può automatizzare, e non è un'opinione: misurato il 22 settembre 2026
con il token di `gh`, l'API REST non ha nessuna rotta per cambiare la
visibilità di un container package —

```
GET   /orgs/{org}/packages/container/{nome}     → 404 «Package not found.»
                                                   (documentation_url della rotta:
                                                    la rotta ESISTE)
PATCH /orgs/{org}/packages/container/{nome}     → 404 «Not Found»
                                                   (documentation_url generico:
                                                    il verbo non è instradato)
```

cioè la stessa risposta che dà una rotta inventata. Quindi è un passo di E.D.,
e questi sono i clic:

1. la pagina del pacchetto — dal repo, colonna destra, **Packages**, oppure
   `https://github.com/orgs/<org>/packages`
2. **Package settings** (in alto a destra della pagina del pacchetto)
3. in fondo, **Danger Zone** → **Change package visibility** → **Public** →
   si riscrive il nome del pacchetto per confermare
4. e, sempre in Package settings, **Manage Actions access**: il repository che
   pubblica dev'essere elencato con permesso *Write* (il primo push lo aggiunge
   da solo; vale la pena guardarlo)

Poi, dalla propria macchina e senza aver fatto login:

```
./scripts/verifica-tirata-anonima.sh ghcr.io/<org>/<immagine>:v1.2.3
```

che è lo stesso script che il workflow esegue come ultimo passo.

*(I quattro clic sono l'interfaccia di GitHub come è documentata: non li ho
verificati con gli occhi, perché non esiste ancora nessun pacchetto da guardare.
Il resto di questa sezione è misurato.)*

## What is deliberately not here

The partners' live integrations — ARC's ATRIUM voice sheets (the adapter that
reads their shape is `app/adapters/atrium.py`; the live call is agreed with ARC),
PyArchInit REST, ARC Document Analysis, FBK Shape Recognition — those are later
slices, and the contract is ready for them. The real models — ARC's speech
service for transcription, the LLMs for the other roles — are registered in the
node's AI suite and reached by role, not bundled here. The US sheet-window in EMStudio — a different repository. Discovery.

`app/auth.py` and `app/assets.py` are **deliberate copies** of StratiGraph Server's, with
the service name changed; at the third service they become a shared package.
Stated here rather than discovered later.
