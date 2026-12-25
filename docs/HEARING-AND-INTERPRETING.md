# Hearing and interpreting

StratiField · for whoever works on the voice: which engine transcribes, which
rules or model interpret, and how the page says what is there. What the person in
the trench sees is [The voice in two times](VOICE.md).

## Hearing: the engine, and the node says which

**ARC gives the engines, two of them, and they stay two**: streaming, for a short
command (partials, then a final), and offline, for a diary (read later from an
address the node hands out, never from bytes passed along). Their interfaces are
in [`app/speech.py`](../app/speech.py); **the only file that knows ARC's message
format is [`app/arc.py`](../app/arc.py)**, so when ARC publishes its documentation
one file changes. Until then StratiField talks to the fake of the server's dev
stack (`stratigraph-server/dev-stack/arc-asr-mock/`, provisional by
declaration), and the page says so in orange: a fake renders the sentence it is
given, it does not listen. The four variables are in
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
