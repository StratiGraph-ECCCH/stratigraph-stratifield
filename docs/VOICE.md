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
then the outcome (*US 105 created · Active unit: US 105*, *Relationship saved ·
Audio linked to the record*). The **active unit** stays in sight and is the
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

## Where what was said goes

| step | StratiField | the node |
|---|---|---|
| listening | `WS /v1/voce/ascolto` → ARC streaming | — |
| the recording | `POST /v1/voce/registrazione` (mode `command` or `diary`) | the room's bucket, via the pantry |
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

`scripts/misura_frasario.py` measures the rules on the 276 phrases of the
phrasebook v0.1, each compared without itself, and counts by language and by
family.
