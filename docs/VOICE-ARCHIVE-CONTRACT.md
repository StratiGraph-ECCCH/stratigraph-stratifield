# The voice archive, the node's class and «understand this command» — a proposed contract

Proposed by StratiField on 29 December 2026 (T7.3, decisions of E.D. of the
same day, points 1 and 2). **The server adopts it or corrects it**: StratiField
already reads every field below and works the same as before when a field is
missing, so a node of yesterday and a node of tomorrow both work.

Three things, in the shape of the routes the node already exposes
(`GET /v1/node`, `POST /v1/ask`, `POST /v1/phrasebook/feedback`,
`GET /v1/me/files`, `/v1/rooms/{room}/…`):

1. a `voice` block in the node's card (`GET /v1/node`);
2. the consent of each person, read and changed (`/v1/me/voice-consent`);
3. one step «understand this command» (`POST /v1/phrasebook/understand`).

The archive itself — the bucket, the pseudonymisation, the retention period,
the node's switch, the text of the disclaimer, the export — is the node's.
StratiField shows the disclaimer, collects the consent and sends the audio.

## 1 · The card: `GET /v1/node` → `voice`

Public, like the rest of the card: nothing in it is a secret, and a client must
know what it can do before it asks.

```json
{
  "voice": {
    "class": "C",
    "gpu": true,
    "understand": "/v1/phrasebook/understand",
    "archive": {
      "on": true,
      "until": "2028-06-30",
      "retention_days": 540,
      "disclaimer": {
        "version": "2026-12-29",
        "text": {"it": "…", "en": "…"},
        "url": ""
      },
      "consent": "/v1/me/voice-consent",
      "consent_default": true,
      "deposit": "/v1/rooms/{room}/voice-archive"
    }
  }
}
```

| field | meaning | when missing |
|---|---|---|
| `class` | the node's class as the node measured it: `A`, `B`, `C`, or `below_A` | StratiField does not guess |
| `gpu` | whether the speech engine this node uses runs on a GPU | derived from `class` (`C` → GPU, else not) |
| `understand` | the path of «understand this command», when the node has it | StratiField reads the command itself (`app/frasario.py`) |
| `archive` | the voice archive, announced | no archive: a command's audio is a passing copy, as on 28 Dec |
| `archive.on` | the node's switch. `false` = nothing is kept for anybody | as `archive` missing |
| `archive.until`, `retention_days` | the end of the collection phase, and how long one recording is kept | shown if present, never required |
| `archive.disclaimer` | the text shown at the first use of the voice: `text` by language (`it`, `en`, …), or `url` of a page; `version` changes when the text changes, and a new version is shown again | StratiField shows no disclaimer and sends no audio |
| `archive.consent` | where a person reads and changes their consent (§2) | the consent is the default, and cannot be changed from the field |
| `archive.consent_default` | the consent of somebody who never said | `true` (the project phase) |
| `archive.deposit` | where one recording goes, with its metadata (§1 bis). `{room}` is replaced by the room, URL-encoded | StratiField sends no audio |

**The command mode** (`EM_STRATIFIELD_ARC_COMMAND_MODE=auto` on StratiField):
`gpu: true` → `both`, `gpu: false` → `rec`; without `gpu`, `class: C` → `both`,
anything else → `rec`; no `voice` block, or a node that does not answer → `rec`.

### 1 bis · One recording: `POST /v1/rooms/{room}/voice-archive`

Signed by the person who spoke (the bearer of every other call). Multipart:

- `audio`: the file. StratiField sends WAV, PCM16, 16 kHz mono (what the
  speech engine heard);
- `meta`: one JSON string:

```json
{
  "mode": "command",
  "heard": "crea l'unità 2041 nell'area bisaggio 4",
  "text": "crea l'unità 2041 nell'area B, saggio 4",
  "phrase": "F01.create_unit.it.3",
  "path": "rules",
  "outcome": "corrected",
  "proposals": ["p_81f2"],
  "engine": "arc-asr",
  "language": "it",
  "recorded_at": "2026-12-29T10:14:03Z",
  "seconds": 3.84,
  "disclaimer_version": "2026-12-29",
  "interpreter": "node"
}
```

- `heard` — what the engine transcribed; `text` — the text the person
  confirmed (equal to `heard` when nothing was corrected);
- `phrase`, `path` — the phrase recognised and the road (`rules` / `llm`), as in
  `source.phrase` and `source.path` of the proposals;
- `outcome` — `confirmed` (the action confirmed, the text as heard),
  `corrected` (the action confirmed after correcting the text), `cancelled`
  (nothing confirmed: the person started again or left);
- `proposals` — the ids of the proposals born from it, to tie the recording to
  the feedback (`phrasebook_feedback.py`) and to the operations.

Answers: `201 {"id": "…", "expires": "2028-06-30"}`. `403` when the person's
consent is off, `409` when the node's switch is off: StratiField says nothing on
the page and keeps nothing. **The node checks the consent again at every
deposit**: the page's copy of it is a convenience, never the authority.

Who spoke stays out of the archive of quality (no ORCID, no name; at most a
speaker id that cannot be traced back): that is the node's work, on arrival.

## 2 · The consent: `GET` / `PUT /v1/me/voice-consent`

Signed. One per person per node.

```
GET /v1/me/voice-consent
→ 200 {"consent": true, "default": true, "said": false,
       "changed_at": null, "disclaimer_version": ""}

PUT /v1/me/voice-consent   {"consent": false, "disclaimer_version": "2026-12-29"}
→ 200 {"consent": false, "default": true, "said": true,
       "changed_at": "2026-12-29T10:20:00Z", "disclaimer_version": "2026-12-29"}
```

`said: false` means the person never chose, and `consent` is the default.
Taking the consent back stops the next deposits; what to do with the recordings
already kept is the node's policy (and the project's ethics), not the client's.

## 3 · «Understand this command»: `POST /v1/phrasebook/understand`

Signed, like `/v1/ask`. **One step**: closest phrase, closed-list rules, the
model with the family's tools as a closed choice when the rules stop, doubt
kept as a note, negation held. It proposes NOTHING on the graph: it says which
calls to which family tools (F01–F12) the sentence asks for. StratiField then
proposes them through the node's MCP tools as today, and the page does not
change.

In:

```json
{"text": "la 105 copre la 106", "language": "it",
 "room": "scavo-2026", "active": "105", "area": "B"}
```

Out — the shape `app/frasario.py` + `app/voce.py::model_calls` give today
(`voce.understand_here`):

```json
{
  "text": "la 105 copre la 106",
  "language": "it",
  "path": "rules",
  "phrase": "F03.add_relation.it.2",
  "score": 0.71,
  "family": "F03",
  "why": "",
  "calls": [
    {"tool": "add_relation",
     "arguments": {"unit": "105", "relation": "covers", "other": "106"},
     "by_phrase": true, "uncertain": false, "from_active": false}
  ],
  "held": [],
  "dropped": [],
  "answered_by": {},
  "call_ref": ""
}
```

| field | meaning |
|---|---|
| `path` | `rules` — the calls are complete; `llm` — the model chose them |
| `phrase`, `score` | the closest phrase (its key, `""` when none is close enough) and how close |
| `family` | the family the phrase or the relation belongs to |
| `why` | why nothing, or why the model: one sentence, shown on the page |
| `calls[].by_phrase` | the phrase's own tool did the work: the phrase is cited in `source.phrase` |
| `calls[].uncertain` | said with doubt: a note on the unit, never an edge |
| `calls[].from_active` | the subject is the active unit |
| `held` | relations said negated: shown, never proposed |
| `dropped` | tool names the model gave outside the closed list |
| `answered_by`, `call_ref` | the model and the call, when `path` is `llm` (as `/v1/ask`) |

An error is an HTTP status with `detail`, as every other route. When the card
announces the step and the step fails, StratiField reads the command itself and
says so in the log (`EM_STRATIFIELD_INTERPRETER=node` turns that fallback off,
for the tests of the step).

**The proof**: the 38 Italian commands read aloud on 28 December 2026
(`tests/dati/voci_vere_38_it.json`, the texts ARC heard) give at least 36 right
proposals out of 38, on the node as here.

## What StratiField does with it

- `app/carta.py` reads the card once a minute per node; no `voice` → as before.
- The first use of the voice on a node that announces the archive shows the
  node's disclaimer (never a text of StratiField's); «Voice settings» on the
  voice page gives or takes the consent; «Recording kept» shows while the audio
  is going to be kept.
- The audio of a command is kept **in StratiField's memory only**, from the
  first word to the outcome (at most 15 minutes, never on disk), and goes to
  `archive.deposit` with the outcome. No archive announced, archive off, or
  consent off: nothing is held, as on 28 December.
- `EM_STRATIFIELD_INTERPRETER`: `auto` (default: the node when the card
  announces it), `node` (always the node, no fallback), `local` (always
  `app/frasario.py`).
- The diary still reads its sentences here (`voce.propose_diary`): moving it is
  the next step, once «understand» is on the node.

## Thumbs and comments (1 January 2027, T7.3)

The node's contract is `stratigraph-server/docs/AI-FEEDBACK.md`. StratiField
judges two mechanisms, apart, because one errs in two different ways:

| mechanism | where | what it carries (`ref`) |
|---|---|---|
| `voice.transcription` | under «I heard: …» (only when something was heard: a typed text has no transcription) | `text` = heard; `archive` when the recording was kept |
| `voice.understand` | on the proposal, before Confirm | `proposals`, `phrase`, `path`, `call` (`call_ref`, when the path is `llm`), `text`, `archive` |

- **Lit by the card**: `GET /v1/node` → `ai_feedback` (`on`, `mechanisms`,
  `submit`, `comment_max`). No block, `on: false` or the mechanism not listed:
  no thumbs, and the old one-tap phrasebook row stays for the node of yesterday.
  `GET /v1/voce/nodo` says it as `ai_feedback` (or `null`).
- **One tap, never in the way.** A thumb does not replace or block Confirm /
  Edit. The comment opens only when the person asks, is one line, and the page
  says it is kept under a pseudonym, not anonymously, and is free text. The
  comment field is a normal text input: the keyboard's own dictation works
  there; the page has no speech engine of its own.
- **Routes**: `POST /v1/voce/riscontro-ai` → `POST {submit}`; `PATCH
  /v1/voce/riscontro-ai/{fb-…}` → `PATCH /v1/ai-feedback/{id}` (the comment
  added afterwards, or the thumb changed). A `409` from the node forgets the
  card and the page hides the thumbs; `502` means the node did not answer.
- **Without the network** the thumb waits in the phone's `localStorage`
  (`stratifield:voce.riscontri.v1`) and goes, in order, on the `online` event,
  every 20 s, and at the next command. A comment given meanwhile joins the
  queued thumb. A thumb waiting for the recording's id (the audio is filed at
  the outcome) waits for it, so the node can tie the two.
- **Consent.** The thumb itself is a deliberate gesture and needs no switch
  (the node's decision 5). If the person's voice consent is off, the thumb goes
  without `ref.text` and `ref.archive`.
