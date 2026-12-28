# Hearing and interpreting

StratiField · for whoever works on the voice: which engine transcribes, which
rules or model interpret, and how the page says what is there. What the person in
the trench sees is [The voice in two times](VOICE.md).

## Hearing: the engine, and the node says which

**ARC gives the engines, two of them, and they stay two**: streaming, for a short
command, and offline, for a diary. Their interfaces are in
[`app/speech.py`](../app/speech.py); **the only file that knows ARC's message
format is [`app/arc.py`](../app/arc.py)**. ARC published both on 23 December
2026 (`StratiGraph-ECCCH/stratigraph-asr`) and `arc.py` speaks the real
contract since 28 December: one WebSocket address, `ws://HOST:8020/ws?token=…`,
whose first message picks `stream` (16 kHz mono PCM16 in 100 ms pieces, partials,
a final after `stop`) or `rec` (the whole audio in one message, one answer).
The engine does not resample: the page sends PCM16 at the phone's own rate and
says which, and the node converts it to 16 kHz mono
([`app/pcm.py`](../app/pcm.py)). The engine's token is a secret of the node and
never reaches the phone. The language is always sent: left to the engine it is
Greek, and an Italian sentence came back as «Υπότιτλοι AUTHORWAVE».

**A command is heard in `rec` by default**, because of what was measured on the
field Mac (CPU, int8, Whisper `large-v3-turbo`, four sentences of the phrasebook
of 6–12 s): `rec` on the whole audio at Stop answers in 3.4–3.6 s whatever the
length; `stream` gives its final 5.7–9.9 s after Stop, and its first confirmed
words only 8.7 s after the start, when a short command is already over; the two
at once share the CPU and `rec` drops to 8.5–21.7 s. On a GPU the stream's final
comes 0.4 s after Stop (ARC's own measure), and `EM_STRATIFIELD_ARC_COMMAND_MODE`
= `stream` or `both` gives the caption back. The confirmation in two times does
not change: whatever the mode, the text is read back, corrected, confirmed.

**The target for a command is the text within 3 s of Stop** (E.D., 28 December
2026); today it is 3.5–3.7 s on the Mac. A command's audio is heard and
forgotten: it is never written anywhere ([Two lives for the audio](VOICE.md#two-lives-for-the-audio)).

**Numbers can come back in pieces.** «numero 2041» was heard «numero 20, 41» in
every run, and confirmed as it was it creates US 20: the box where the person
corrects with a finger is not a formality. The node never mends a number by
itself. With the synthetic voice used so far the split looks like the voice's
own reading (in pairs, «15, 03» for 1503); see [Numbers said in pieces](VOICE.md#numbers-said-in-pieces).

The offline engine wants the audio **uploaded** (`POST /upload_audio`, then
`POST /transcribe/{id}`, then `GET /asr_results/{id}` until `TRANSCRIBED`), not
read from an address: the node reads the bytes from its own expiring address
and uploads them, behind the same `transcribe_url`, and deletes ARC's copy once
the job is over (`DELETE /asr_results/{id}`). A «read from an address» option
is being asked of ARC (E.D., 28 December 2026).

The dev stack's fake (`stratigraph-server/dev-stack/arc-asr-mock/`) stays, for
the tests and for a laptop without ARC. Each engine has its switch,
`EM_STRATIFIELD_ARC_STREAM_MOCK` and `EM_STRATIFIELD_ARC_OFFLINE_MOCK`;
`EM_STRATIFIELD_ARC_MOCK=1` is the shortcut for both. A fake engine speaks the
provisional shape, and the page says in orange which of the two is fake: a fake
renders the sentence it is given, it does not listen. The variables are in
[Configuration](RUNNING.md#voice-and-models).

`/health` says which engines answer and whether they are fake (`voice`), and
which phrasebook the rules read.

**The browser's own recogniser is gone.** On Chrome it shipped the audio to a
server nobody in the project chose; the voice of the field is ARC's.

**A local engine stays in the code as a development fallback, never by
default.** `EM_STRATIFIELD_WHISPER_MODEL` names a model on disk and
`POST /v1/listen` transcribes with it. It exists so that the flow can be tested on
a laptop; it is not the node's engine.

**The node may carry the models; the device stays thin.** A field node is a small
computer switched on at the dig: the right place for a frugal model. A borrowed
tablet is not.

## Interpreting: the rules first, a model second

The same gesture as hearing, one layer up. The **rules** are asked first
([`app/frasario.py`](../app/frasario.py)): they find the closest phrase of the
phrasebook, which names the tool, and fill the arguments where they are words of
a closed list — the kinds of unit, the stratigraphic relations, the quantities.
Where the arguments are free words (a description, a dating, a correction) the
rules stop, and the text goes to the node's switchboard (`POST /v1/ask`) with
that family's tools as a closed choice. A model that answered a tool the registry
does not declare is refused: a hallucination costs a shrug, not a wrong record.

| what | where it runs | what it needs |
|---|---|---|
| the rules | in the process, always | the vendored phrasebook |
| the model | on the node, asked by role through its switchboard, or behind an OpenAI-compatible endpoint on this node | `EM_STRATIFIELD_INTENT_MODEL` and its companions |

Both roads end in the same proposal, with `source.path` saying which (`rules` or
`llm`) and `source.phrase` the phrase that did the work. When the node answers,
its answer carries `answered_by` (the model, where it runs, whether it is
sovereign) and `call_ref`, the node's receipt, which reaches the act's D7 as
`data.model_call`. A 409 from the node means the role is covered only by a third
party's service: the page shows the node's sentence and repeats the call with
`accept_external: true` only on a yes.

`scripts/misura_frasario.py` measures the rules on the phrases of the phrasebook,
each compared without itself, and counts by language and by family; with
`--cancello` it is one of the gates of a release.

## The rule this is one case of

> **If the node has an AI you have functions; if it does not, you do not — and
> the surface says so.** A function that depends on a model is never faked, never
> silently disabled, and never offered as a button that does nothing: the node
> declares the capability, the surface shows what is there and names what is
> missing.

`/health` lists each capability (`speech`, `intent`, `translation`) with its
state and, when it is absent, the variables that would configure it. The page
reads the same answer: *This node has no listening engine: write the sentence.*
