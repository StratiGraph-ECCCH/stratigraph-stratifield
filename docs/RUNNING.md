# Running StratiField, and configuring it

StratiField · for whoever runs StratiField on a laptop to work on it, or installs
it on a node. On a node StratiField is one of the services the node switches on,
and how a node is switched on is
[Running a node](https://github.com/StratiGraph-ECCCH/stratigraph-server/blob/main/docs/DEPLOYMENT.md)
in the server's manual. This page is the service on its own.

## On a laptop

With the s3Dgraphy checkout beside this one:

```bash
python3 -m venv .venv
.venv/bin/pip install -e . -e ../s3Dgraphy
.venv/bin/python -m uvicorn app.main:app --reload --port 8020
curl -s localhost:8020/health | python3 -m json.tool
```

Open <http://localhost:8020/> on a phone on the same network: that is the field
client. It is a web page, not a native app: ARC's ATRIUM tools are web apps too,
the ecosystem is web-first, and one codebase reaches both platforms with camera,
microphone and GPS. The heavy AI stays on the node; the device stays thin.

With nothing configured StratiField starts in **development mode**: no identity
provider, every `/v1` route open, writes into `data/scavo.em.json`. `/health`
says so (`"auth": "dev-no-auth"`), and the log says it in a WARNING line. A node
reachable by anybody is never configured like that.

The tests:

```bash
.venv/bin/python -m pytest -q
```

`./em.sh` gathers the commands of this repository (`./em.sh help`): `test`,
`status`, `sync-schede`, `devrel`.

### Where s3Dgraphy comes from

StratiField pins no exact s3Dgraphy of its own. There are three sources, and each
answers a different question:

- **the floor**, in `pyproject.toml` (`s3dgraphy>=1.6.0.dev259`; dev255 was the first
  release to carry SF253c and SF253d — `supported_by`, `mark_ai_assisted(used_by=)`;
  dev254 and dev253 before):
  the oldest release this code is supported on. The suite runs on the release
  installed in `.venv`, with no `PYTHONPATH`. The vendored schede are
  compiled against its datamodel, and three guards of the suite compare them with
  the library that runs. The code still reads what dev247 and dev253 wrote (the 44 keys of
  MICRO-PYA8 in the new form with a fall back to the old, the author in both
  forms), but it writes the author with functions that only dev255 has; on an older library
  those three guards are red, and say so. A laptop install with `-e ../s3Dgraphy`
  takes the checkout beside this one instead, whatever its version;
- **the image's version**, which the `Dockerfile` refuses to guess
  (`S3DGRAPHY_VERSION` has no default): the dev stack passes the anchor
  `x-s3dgraphy-version` of `dev-stack/docker-compose.dev.yml` in
  `stratigraph-server`, and the server raises it with its `bump-s3dgraphy.sh`.
  The image records it in the label `org.stratigraph.s3dgraphy.version`;
- **the release gate**: `./em.sh devrel` checks that the floor named in
  `pyproject.toml` is published on PyPI before a dev release is cut.

`GET /health` says which s3Dgraphy a running node actually imported;
`./em.sh status` says it too, and from where (an editable checkout or a PyPI
release).

`/health` is the first thing to read on a running StratiField: which version,
which s3Dgraphy, whether tokens are enforced, where writes land (`writes_to`),
which photo store, which speech engines and whether they are fake, which
phrasebook, which intent model, and for each capability that is absent the
variables that would configure it.

## One name, and the old names

Since 30 November 2026 the variables are `EM_STRATIFIELD_*`. Every
`EM_STRATIFIELD_X` that existed before is also read under its old name,
`EM_CHATBOT_X`, as an alias: the new name wins when both are set, and a process
that finds only old names says so in one WARNING line at startup
(`app/nomi.py`). Four names keep the old nickname on purpose, because they are
other people's data or API: the id namespace
`https://w3id.org/stratigraph/chatbot/tool`, the OIDC audience `em-chatbot`, the
`chatbot` key of the server's `/v1/handoff`, and the `chatbot_data` volume.

## Configuration

Every variable below is read in `app/`, at the file named; measured on
StratiField 1.6.0.dev11. A half-configured group **refuses to start** with a
sentence naming what is missing: it never falls back to something less safe.

### Identity

| variable | what it does | read in |
|---|---|---|
| `OIDC_ISSUER` (or `TOKEN_ENDPOINT`), `OIDC_AUDIENCE` (or `CLIENT_ID_em`) | the Keycloak realm and the audience tokens must carry. Both set: tokens are enforced. Neither: development mode. One without the other: refusal | `auth.py` |
| `OIDC_JWKS_URI` | where the realm's keys are; default `<issuer>/protocol/openid-connect/certs` | `auth.py` |
| `OIDC_REQUIRED_SCOPE` | a scope every token must carry | `auth.py` |
| `EM_STRATIFIELD_ALLOW_ANON` | declares the anonymous development mode out loud; ignored, with a WARNING, when OIDC is configured | `auth.py` |
| `EM_STRATIFIELD_CLIENT_ID`, `EM_STRATIFIELD_REDIRECT_URI`, `EM_STRATIFIELD_SCOPE` | the public client the page signs in with (default `em-console`), its redirect URI, its scope (default `openid profile email`); served to the page by `GET /v1/auth-config` | `main.py` |
| `EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES` | minutes without a touch after which the signature on the device ends and the page asks again who is working (default **30**; `0` = never). The page then signs out of the realm too | `main.py` |
| `EM_ROOM_AUDIENCE`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | the token exchange (RFC 8693) by which the node turns the caller's token into one good for a room on another server. All three, or no exchange | `handoff.py` |

**The door of a field node: surname (or iD) and password** (E.D., 1 January 2027, MICRO *le quattro frasi*). When the node's card (`GET /v1/node` of `EM_SERVER_URL`) says it lets people in by name (`sign_in.regime: field`, `by_name`), the entrance page shows a form above the realm button. The page never talks to the node itself: it asks this app, which passes three routes through to `EM_SERVER_URL` and to no other address — `GET /v1/entrance` (the card reduced to `kind`, `parent`, `managed_by`, `name`, `field_sign_in`, `min_length`), `POST /v1/field-sign-in` and `POST /v1/field-sign-in/refresh`. Status and body of the node come back as they were, the password is neither kept nor logged. The sentence is the node's (`it` or `en`, picked by the reader's language; every other language reads the English one), chosen by `reason`: `not_listed` · `wrong_password` · `first_time` · `must_choose` (the page then asks for the person's own password in the same form), plus `too_many` (the button counts the seconds) and `same_name`. A node that sends no `reason` is read by its `detail`, as before. A session opened this way renews through the node (`shift.via = "node"` on the device) and signing out does not go through the realm. **Follow-up (1 January 2027):** where the card says people come in by name, the realm button «Sign in to begin» is not shown (one road, not two); a node of yesterday keeps it. If the card carries `sign_in.choose_password_url` (http or https only; agreed with the server), the *first time* sentence gets a button «Choose your password» that opens that page in a new tab; without the field, no button. The `gate.field.*` labels exist in the six partner languages as drafts in the partners' xlsx (status `draft`, to be confirmed by them). `tests/test_le_quattro_frasi_d_accesso.py`.

**The name is the person's; ORCID only suggests it** (E.D., 2 January 2027, after `stratigraph-server` 91abdb2). The node no longer rewrites a person's name with ORCID's: it keeps it as a proposal (`name_proposal` in `GET /v1/me/profile`) and whoever manages the node accepts or leaves it. StratiField used to let the token's `name` (which the realm fills from ORCID) stand for the person's name on the page, in the queue and in a model's identity card. Now the name is the one the node keeps, asked with the speaker's own token at `EM_SERVER_URL` only (`GET /v1/me/name`, read-only, `app/nome.py`); the token's name is used only when the node is silent or does not know the person. The *you* sheet shows ORCID's suggestion apart from the name (`me.name.suggest`, it/en, the other six languages as drafts in the partners' xlsx). `door` and `same_name` belong to whoever manages the node and are not passed on; accepting or leaving is done in the node's console — StratiField has no view for managers and never calls `name-proposal`. `tests/test_il_nome_lo_decide_la_persona.py`.

### Where it writes

| variable | what it does | read in |
|---|---|---|
| `EM_SERVER_URL`, `EM_STRATIFIELD_ROOM`, `EM_STRATIFIELD_TOKEN` | the node's own room, and the token it writes with when nobody is signed (headless). A room without a token is a startup refusal | `writer.py` |
| `EM_STRATIFIELD_HANDOFF` | a room's handoff link, instead of the split variables; it wins over them, being the more recent intention | `writer.py` |
| `EM_ROOM_SERVERS` | the room servers this node may present a **person's** token to, comma-separated, each `address` or `public=reachable` (inside a container the public name is not reachable). A server not listed never sees a signature. `EM_SERVER_URL` is trusted by construction | `scrivani.py` |
| `EM_NODE_IDLE` | seconds of a person's silence after which their writer to the room is closed (default 1200) | `scrivani.py` |
| `EM_STRATIFIELD_SEAT` | `seated` keeps the headless node's socket open in its room (it appears in the roster and beats `still_here`); anything else, or unset, is **bursts**. People choose for themselves in the page, never by inference | `writer.py` |
| `EM_STRATIFIELD_SEAT_LEASE` | seconds a person's «seated» declaration lasts if the page stops renewing it (default 90; the page renews at a third of it) | `main.py` |
| `EM_STRATIFIELD_CONTAINER`, `EM_STRATIFIELD_STUDY` | the node's own em.json for the offline case, and the study's name in it (default `Scavo`). Without a container: `EM_STRATIFIELD_CONTAINER_DEFAULT` (the image sets `/srv/chatbot-data/scavo.em.json`), then `data/scavo.em.json` | `nomi.py`, `writer.py` |

### Photos and files

| variable | what it does | read in |
|---|---|---|
| `EM_ASSET_S3_ENDPOINT`, `_ACCESS_KEY`, `_SECRET_KEY`, `_BUCKET`, `_SECURE` | the photos in any S3-compatible store (RustFS in the dev stack), with `boto3` (`pip install stratifield[s3]`; the image has it). The same variables the server reads. `_SECURE` unset: the endpoint's scheme decides. Half of them set is a refusal | `assets.py` |
| `EM_ASSET_DIR` | a directory as the store, when there is no S3. Honest for one instance, wrong for replicas | `assets.py` |
| `EM_ASSET_SPOOL` | the **larder**: a directory where photos wait on this node before reaching the shared store. It needs S3 or `EM_ASSET_DIR` to deliver to, or it refuses | `spool.py` |
| `EM_ASSET_SPOOL_KEEPS` | `1` keeps a copy in the larder after delivery | `spool.py` |
| `EM_PROJECT_ROOT`, `STRATIFIELD_FILE_ROOTS` | where a unit's local files are looked for: the standard tree of an EM project, and more folders separated by the system's path separator | `allegati.py` |
| `EM_TILE_CACHE` | where base-map tiles are kept; default `$XDG_CACHE_HOME/stratifield/tiles` (or `~/.cache/…`) | `mappa.py` |

### Voice and models

| variable | what it does | read in |
|---|---|---|
| `EM_STRATIFIELD_ARC_STREAM_URL` | ARC's streaming engine, `ws://HOST:8020/ws` (the short command). The dev stack's fake: `ws://…/stream` | `arc.py` |
| `EM_STRATIFIELD_ARC_TOKEN` | the streaming engine's token (its `SERVER_TOKEN`). A secret of the node: it rides in the address to the engine and never reaches the phone, the log or `/health` | `arc.py` |
| `EM_STRATIFIELD_ARC_COMMAND_MODE` | how a command is heard: `rec` (default: the whole audio at Stop, one answer), `stream` (partials while speaking, the engine's final after Stop) or `both` (the stream's partials as caption, then `rec` for the text). By the node's class: `rec` on a CPU, `both` on a GPU ([the table below](#the-command-mode-by-the-nodes-class)). `auto` reads the class from the StratiGraph node's card (`GET /v1/node` → `voice.gpu`, else `voice.class`: C → `both`, anything else or nothing said → `rec`); ARC itself does not say whether its engine runs on a CPU or a GPU | `arc.py` |
| `EM_STRATIFIELD_INTERPRETER` | who reads a confirmed command: `auto` (default: the StratiGraph node's «understand this command» when its card announces it, `app/frasario.py` otherwise or when the node's step fails), `node` (the node only, no fallback: for the tests of the step), `local` (`app/frasario.py` only). See [VOICE-ARCHIVE-CONTRACT.md](VOICE-ARCHIVE-CONTRACT.md) | `carta.py`, `voce.py` |
| `EM_STRATIFIELD_ARC_OFFLINE_URL` | ARC's offline engine, `http://HOST:5011` (the diary). The fake: `http://…/transcribe` | `arc.py` |
| `EM_STRATIFIELD_ARC_OFFLINE_TIMEOUT` | seconds the node waits for one diary's offline job (default 900). Not less than a few minutes: the first job on a new engine downloads ~3.5 GB of models before it transcribes, and the page says so while it waits | `arc.py` |
| `EM_STRATIFIELD_ARC_ENGINE` | the engine's id on the node's list of models; it goes into `source.engine` | `arc.py` |
| `EM_STRATIFIELD_ARC_STREAM_MOCK` | `1` when the streaming engine is the dev stack's fake; `0` keeps it real even under the shortcut below. The page says in orange which engine is fake | `arc.py` |
| `EM_STRATIFIELD_ARC_OFFLINE_MOCK` | the same, for the offline engine. On a Mac the expected setup is real streaming and `EM_STRATIFIELD_ARC_OFFLINE_MOCK=1` | `arc.py` |
| `EM_STRATIFIELD_ARC_MOCK` | the shortcut: `1` turns both fakes on, unless an engine's own switch says otherwise (the tests and the dev stack of today use it) | `arc.py` |
| `EM_STRATIFIELD_WHISPER_MODEL` | a **local** transcription model on disk (`pip install stratifield[stt]`), the development fallback behind `POST /v1/listen`. Never the node's engine | `speech.py` |
| `EM_STRATIFIELD_INTENT_MODEL`, `EM_STRATIFIELD_INTENT_ENDPOINT` | a model **on this node** behind an OpenAI-compatible endpoint (Ollama, llama.cpp, llamafile, vLLM). No default endpoint, deliberately. `node:` or `node:<role>` asks the node's switchboard instead (`POST /v1/ask`) | `intent.py` |
| `EM_STRATIFIELD_INTENT_FALLBACK` | `openai:<model>` at the endpoint above, when the node's switchboard does not answer. A non-local fallback is said in the log and in `/health`, and every answer carries the external mark | `intent.py` |
| `EM_STRATIFIELD_INTENT_TIMEOUT` | seconds one intent call may take (default 8) | `intent.py` |

#### The command mode by the node's class

Measured on real voices on 28 December 2026, ARC's streaming engine, the same
recordings on both machines ([the voice](VOICE.md#the-command-mode-by-the-nodes-class)):

| class | set | mode measured | text after Stop |
|---|---|---|---|
| class A (CPU, MacBook): `rec` | `EM_STRATIFIELD_ARC_COMMAND_MODE=rec` (the default) | `rec` | median 3.49 s |
| class C (GPU, RTX 3070): `both` | `EM_STRATIFIELD_ARC_COMMAND_MODE=both` | `rec` | median 0.73 s |
| class C (GPU, RTX 3070): `both` | | `stream` | final 0.56 s; first words confirmed ~4.9 s after the start |

On a GPU, `both` gives the live caption from the stream and the text to
confirm from `rec`, in under a second. On a CPU the two would share the
processor and both slow down: keep `rec`. The node does not pick the mode by
itself, because ARC's engines do not say whether they run on a CPU or a GPU.

#### ARC's streaming engine beside the dev stack, on a Mac

ARC's streaming engine runs in its own compose project, from
`stratigraph-asr/streaming-asr` (ARC's repository: its compose is not ours to
edit), and publishes port 8020 on the host. The dev stack's StratiField
reaches it at **`host.docker.internal`**: under colima that name already
resolves inside every container (to the VM's gateway, `192.168.5.2`), so it
needs no `extra_hosts`, no shared network, and it survives a restart of either
stack. Checked from inside `em-dev-stratifield` on 28 December 2026
(`/health` → `ok`, a `rec` of A19 in 3.5 s). The alternatives work too and are
worse: the VM's address can change with colima's network, and
`docker network connect em-dev_default streaming_asr-litserve-latest` is lost
the next time ARC's container is recreated.

So the dev stack's StratiField needs, in its environment:

```bash
EM_STRATIFIELD_ARC_STREAM_URL=ws://host.docker.internal:8020/ws
EM_STRATIFIELD_ARC_TOKEN=<SERVER_TOKEN from stratigraph-asr/streaming-asr/.env>
EM_STRATIFIELD_ARC_ENGINE=arc-streaming-asr
# EM_STRATIFIELD_ARC_COMMAND_MODE=rec   (the default; a CPU engine)
# the diary keeps the dev stack's fake: the real offline worker wants a GPU
EM_STRATIFIELD_ARC_OFFLINE_URL=<the fake's address, as today>
EM_STRATIFIELD_ARC_OFFLINE_MOCK=1
```

and no `EM_STRATIFIELD_ARC_MOCK` (or `EM_STRATIFIELD_ARC_STREAM_MOCK=0` beside
it). On a laptop outside Docker the address is
`ws://127.0.0.1:8020/ws`. The language is always sent (the page's, else `it`):
left to the engine, its default is Greek. ARC's offline engine is built on
CUDA and does not run on the Mac; the diary keeps the fake
(`EM_STRATIFIELD_ARC_OFFLINE_MOCK=1`) until a node with a GPU runs it.

### Sheets

| variable | what it does | read in |
|---|---|---|
| `STRATIGRAPH_SCHEDA_RIFERIMENTO` | the sheet the voice fills when a unit declares none (default `iccd-us-2021`) | `tools.py` |
| `STRATIGRAPH_SCHEDE_DIR` | a directory of definitions read **before** the vendored `schede/`, for development only; the log says so | `scheda.py` |

### Not read at run time

| variable | where |
|---|---|
| `S3DGRAPHY_VERSION` (and `S3DGRAPHY_EXTRAS`) | build argument of the `Dockerfile`: the s3Dgraphy to install. No default: the build refuses without it |
| `STRATIGRAPH_PACKAGES_PATH` | `sync-schede.sh`: where to find the community packages `pacchetti.json` declares (see [The vendored copies](VENDORED-COPIES.md)) |
| `SG_UI_STRINGS_XLSX` | `scripts/ui_strings.py`: the partners' file of interface strings |
