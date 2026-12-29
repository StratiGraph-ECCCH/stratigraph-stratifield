# The voice in two times

*18 December 2026. After the T7.3 meeting of 15 December 2026 between
StratiField and ARC (the Athena Research Center), and the four plates drawn by
Daniel Tejerina, «StratiField at the excavation».*

**A voice never becomes an operation in one go.** Two confirmations, and they
are two different things:

1. **The text is confirmed.** What the engine heard is shown in an editable box,
   *I heard: …*. The person reads it, corrects with a finger a number heard
   wrong, and confirms **the text**. Nothing is proposed before that.
2. **The act is confirmed.** From the confirmed text a proposal is born, and the
   node's own tool builds the sentence to read back: *Create US 105 in area B*,
   *US 105 overlies US 106*. Two large buttons, **Confirm** and **Edit**. Only
   the confirmation writes, and the author is whoever confirmed. A delicate
   operation (one that changes or removes what is written) is confirmed with a
   touch, never with the voice.

## The page

On the phone, in the field, the *Dictate* tab: the room and the **area** at the
top, **Command | Diary** under them, one large button in the middle. While it
listens: a wave, *Listening…*, the **provisional** transcript (it can still
change, and it does nothing) and **Stop**. Then the text, then the proposal,
then the outcome (*US 105 created · Active unit: US 105*, *Relationship
saved*). The **active unit** stays in sight and is the
subject of the next sentence: *covers SU 106* is said about it.

After every command confirmed or discarded, 👍 / 👎 and an optional note go to
the phrasebook task force (`POST /v1/phrasebook/feedback` on the node). It costs
a second and it can be ignored.

## The diary

**Record** → **Stop and save**: the audio stays on the phone (in the browser's
IndexedDB) until it is safe on the node → **Send and transcribe**: the audio
goes to the room's bucket, the node hands out an address that expires, and
the node hands those bytes to ARC's offline engine (which wants them uploaded,
not read from an address: an open question, see
[Hearing and interpreting](HEARING-AND-INTERPRETING.md)) → *Transcript ready · Draft for
review*, with **Replay** (a sentence touched replays from its place in the
recording) and **Edit** → **Save revision**: a new version, and the one before
stays → **Proposals for review**, with boxes: **Accept selected** or **Keep diary
only**.

A relationship said with doubt stays doubtful: it becomes a note on the unit,
never an edge. A negated one is not written. Every proposal carries its
sources: the recording, the seconds of its sentence, the version of the
transcript and the engine that made it.

Two words for one thing, on purpose. StratiField **sends** it as the tools'
argument `source`; the node **writes** it on every operation as `provenance`
(stratigraph-server `b1c53d1`), because inside an operation `source` belongs to
an edge: where it starts. Whatever reads it back goes through
`app/voce.py::provenance_of`, which also reads a `source` that is a dictionary
(rows written before 15 December 2026). A `source` that is a string is always
the origin of an edge.

The diary itself as a node of the graph (a `DocumentNode` that a field journal
can be told apart by) waits for a term in stratigraph-templates; until then the
diary is its recording and its transcript versions in the room's bucket, listed
by the node (`GET /v1/rooms/{room}/recordings`).

## Two lives for the audio

*E.D., 28 December 2026.*

- **A command's audio is a passing copy, and it is not kept.** It lives in the
  node's memory for as long as it takes to hear it and to confirm it, then it
  is gone: no file, no bucket, no record. What stays is the confirmed text and
  the proposal, as before. The page has no recorder for a command: the
  microphone feeds the PCM stream to the node and nothing else, and
  `POST /v1/voce/registrazione` refuses `mode=command` (so does the
  `deposit_dictation` tool). This replaces decision 5 of 15 December («the
  command's audio is kept»).
- **The diary lives in the node's bucket.** ARC's offline engine transcribes it
  from there. Today ARC wants the bytes uploaded, so the node reads them from
  its own expiring address and uploads them; once the job is over
  (`TRANSCRIBED` or `FAILED`) the node deletes ARC's copy,
  `DELETE /asr_results/{id}`. On ARC's disk the audio is a passing copy. A
  «read from an address» option has been asked of ARC (draft issue); when it
  comes, the bytes stop passing through StratiField at all.

### The collection phase: the node's voice archive (29 December 2026)

*E.D., 29 December 2026.* For the project's collection phase (about 18 months,
to mid-2028) a command's audio is kept too, with the transcript, the phrase
recognised and the outcome (confirmed, corrected, cancelled). **The node
keeps it** — its bucket, pseudonymised, for a set period, with a switch of its
own — and announces it in its card. StratiField adapts
([VOICE-ARCHIVE-CONTRACT.md](VOICE-ARCHIVE-CONTRACT.md)):

- **archive announced** (`GET /v1/node` → `voice.archive.on`, with a
  disclaimer and a deposit route): at the first use of the voice the page shows
  the node's disclaimer — the node's text, never one of StratiField's; «Voice
  settings» on the voice page gives or takes the consent (on by default, kept
  on the node, per person); «Recording kept» shows while a command is heard to
  be kept. The audio the engine heard (WAV, 16 kHz mono) is held **in
  StratiField's memory**, never on disk, and after the confirmation, the
  correction or the cancellation it goes to the node with the heard text, the
  confirmed text, the phrase, the road and the outcome. Not filed within
  15 minutes, it is dropped;
- **archive not announced, switched off, or consent taken back**: the two lives
  above, unchanged. `POST /v1/voce/registrazione` still refuses `mode=command`:
  a command never enters the room's pantry or graph, only the node's archive.

## Hearing a command: the target is three seconds

A command is heard in `rec`: the text starts when the person stops speaking,
and the whole audio is transcribed at once. **The declared target is the text
to confirm within 3 s of Stop.** Two to three seconds after Stop feel like
listening; five to seven feel strange (E.D.).

Today, measured on a MacBook with Apple Silicon (M4 Max), ARC's streaming
engine in Docker, CPU only (int8, Whisper `large-v3-turbo`): **3.5–3.7 s** from
Stop to the text on the page (3.74 s on the field bench, 28 December), of which
3.3–3.6 s are the engine's answer whatever the length of the command. A second
round the same evening gave 4.0–4.9 s. The target is not met yet; the question
of a faster road on Apple Silicon is with ARC (draft issue). `stream` and
`both` stay for a node with a GPU, where the stream's final comes 0.4 s after
Stop.

## What each class of node hears

- **Class A — a field machine with no GPU and no external network** (today the
  Mac): **it transcribes commands by itself.** ARC's streaming engine in `rec`
  on the CPU does it already, offline, in the times above. No audio leaves the
  machine, and none is kept.
- **Classes B and C, and the institutional node — machines with a GPU**: the
  diary's real offline transcription. ARC's offline worker is built for NVIDIA
  (`nvidia/cuda` image); on a class A machine the diary waits, or runs against
  the dev stack's fake.

### The command mode by the node's class

*29 December 2026, measures on real voices, ARC's streaming engine, the same
scripts and recordings on both machines.*

| class | `EM_STRATIFIELD_ARC_COMMAND_MODE` | text after Stop |
|---|---|---|
| class A (CPU, MacBook): `rec` | `rec` | median 3.49 s |
| class C (GPU, RTX 3070): `both` | `rec` | median 0.73 s (0.52–1.38) |
| class C (GPU, RTX 3070): `both` | `stream` | final 0.56 s (0.44–1.36); first words confirmed ~4.9 s after the start |

- **On a CPU (class A) a command stays in `rec`**, the default. `stream` and
  `both` share the CPU with `rec` and make it slower (8.5–21.7 s, 28 December).
- **On a GPU (class C) set `both`**: the stream gives the caption while
  speaking (about 5 s behind the voice), and `rec` gives the text to confirm in
  under a second after Stop. The GPU text was identical to the CPU's in 94 of
  115 comparable recordings; the WER by language did not change.

The node does **not** choose the mode by itself: ARC does not say anywhere
whether its engine runs on a CPU or a GPU (the streaming engine's `/health`
answers only `ok`, and the offline backend has no `/health`), and the node does
not guess it from timings. Whoever installs the node sets it, by its class —
or sets `auto`, and StratiField reads the class from the StratiGraph node's
card (`GET /v1/node` → `voice.gpu`, else `voice.class`), at every command:
a GPU → `both`, anything else, or a card that does not say → `rec`
([VOICE-ARCHIVE-CONTRACT.md](VOICE-ARCHIVE-CONTRACT.md)).

### The first diary on a new node

The first offline job on a new engine downloads about **3.5 GB of models**
before it transcribes; ARC says nothing while it does (the job is only
`IN_PROGRESS`). The node waits up to 15 minutes for a diary's job
(`EM_STRATIFIELD_ARC_OFFLINE_TIMEOUT`, default 900 s), and the page counts the
seconds and, after ten, says why: «The first diary on this node prepares the
model (about 3.5 GB, downloaded once): it can take a few minutes. The page is
not stuck.» A usual diary, once the model is there, takes about as long as its
audio (24 s for 27 s, 28 December).

On the Mac, the expected setup is therefore **real streaming, fake offline**:
`EM_STRATIFIELD_ARC_STREAM_MOCK` unset (or `0`) with the real engine's address,
`EM_STRATIFIELD_ARC_OFFLINE_MOCK=1` with the fake's. The page says in orange
which of the two is the fake ([Configuration](RUNNING.md#voice-and-models)).

## Numbers said in pieces

«numero 2041» came back «numero 20, 41» in every run with Apple's synthetic
voice Alice, and «numero 1503» came back «numero 15, 03». The zero suggests the
synthetic voice reads the digits after «numero» in pairs, like a telephone
number; the same voice saying «Crea US 2041», or «numero duemilaquarantuno»,
comes back whole. To be tried again with a human voice, then brought to ARC if
it holds (draft issue). **The node never puts a number back together by
itself**: a unit's number is never changed nor invented. Reading the proposal
back, and correcting with a finger in the box, remain the defence.

## Where what was said goes

| step | StratiField | the node |
|---|---|---|
| listening | `WS /v1/voce/ascolto` → ARC streaming | — |
| the diary's recording | `POST /v1/voce/registrazione` (mode `diary`; `command` is refused) | the room's bucket, via the pantry |
| the proposal | `POST /v1/voce/proponi` | `tools/call` on `POST /v1/mcp` (the person's token) |
| the confirmation | `POST /v1/voce/proposte/{id}` | `POST /v1/rooms/{room}/proposals/{id}`, `gesture: touch` |
| feedback | `POST /v1/voce/riscontro` | `POST /v1/phrasebook/feedback` |
| the diaries | `GET /v1/diario` | `GET /v1/rooms/{room}/recordings` |
| transcribing | `POST /v1/diario/{ref}/trascrivi` | `POST …/recordings/{ref}/address` → ARC offline |
| a revision | `POST /v1/diario/{ref}/revisione` | a new transcript version in the room |
| the proposals of a diary | `POST /v1/diario/{ref}/proposte` | one `tools/call` per sentence |
| accept / keep | `POST /v1/diario/proposte` | `POST /v1/rooms/{room}/proposals`, `ids` |

## The phrasebook, and the switchboard

What can be said in the field lives in one place: `stratigraph-templates/phrasebook/`.
StratiField vendors its compiled form into `phrasebook/` with `sync-phrasebook.sh`,
as it does the sheets. The rules (`app/frasario.py`) find the closest phrase of
the phrasebook, which names the tool, and fill the arguments where they are words
of a closed list: the kinds of unit, the stratigraphic relations, the
quantities. Where they are free words (a description, a dating, a correction)
the rules stop, and the text goes to the node's switchboard (`POST /v1/ask`) with
that family's tools as a closed choice. Both roads end in the same proposal,
with `source.path` saying which (`rules` or `llm`) and `source.phrase` the
phrase that did the work.

**The step moves to the node** (E.D., 29 December 2026): «understand this
command» — the closest phrase, the rules, the switchboard — becomes one route
of the StratiGraph node (`POST /v1/phrasebook/understand`), built by the AI
part of the server. StratiField keeps the interface (listening, «I heard: …»,
the readback, the confirmation) and calls it when the node's card announces it
(`voice.understand`); otherwise it reads the command here, as before.
`EM_STRATIFIELD_INTERPRETER=node|local` forces one road for the tests. Both
roads answer in the same shape (`voce.understand_here`), so the page does not
change; the 38 Italian commands read aloud on 28 December
(`tests/dati/voci_vere_38_it.json`) are the proof: 36 right out of 38 on either
road. The diary still reads its sentences here.

`scripts/misura_frasario.py` measures the rules on the 276 phrases of the
phrasebook v0.1, each compared without itself, and counts by language and by
family.
