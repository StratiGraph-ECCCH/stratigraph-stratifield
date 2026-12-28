# A day in the trench, on the phone

StratiField · for whoever records units, photographs and observations in the
trench, with a phone in one hand. Nothing to install: StratiField is a page that
the node serves, and the phone opens it in its browser.

The pictures on this page come from a test bench: a room called `scavo-b`, a
fictitious person called *Ada Fieldwork*, and the fake speech engine of the
development stack — the page says so in orange, and on a real node that notice is
not there. The interface is in English; the sheets are Italian ICCD sheets, filled
in Italian, as they would be on an Italian dig.

## Before going down

At base, with the network, open StratiField once and go to {guilabel}`Deliver`.
{guilabel}`Take from the room` copies the room's units and sheets onto the phone,
so that you can work without a network, and says how many of each it took.

:::{figure} img/phone-deliver.png
:width: 300px
:alt: The Deliver tab: Last delivery, Deliver now, Take from the room, the stamps

{guilabel}`Deliver`, with {guilabel}`Take from the room` in the middle.
:::

## Entering the room

The quickest way in is the **QR code** of the room. On the node, in *Your rooms*,
each room has its *On the phone* button: frame the code with the phone's camera
and StratiField opens **in that room**. How the room page looks, and who may
enter, is told in
[Working in a room](https://github.com/StratiGraph-ECCCH/stratigraph-server/blob/main/docs/ROOM-GUIDE.md#your-rooms)
in the server's manual.

A link (or a QR code) only names a **place**, the server and the room. It never
carries a password, and it never decides how the page is shown: the phone decides
that. Whoever opens it still signs in with their own identity.

:::{figure} img/phone-arrived-from-link.png
:width: 300px
:alt: StratiField on a phone, opened from a room's link: the list of the room's units

Arriving from the room's link: the list of what the room already holds, with
{guilabel}`+ New US` at the top.
:::

The name of the room is always in the bar at the top, in a rounded button:
*room scavo-b*. Tap it to change room. **Where I write** lists {guilabel}`Your rooms`;
{guilabel}`Another room, or a link…` takes a room name or a link someone sent you;
{guilabel}`Only on this node, no room` writes into the node's own container,
when there is no room to write into.

## Signing, and the name always in sight

Nothing is written without a name. The first screen, before anyone has signed,
is a single button:

:::{figure} img/phone-sign-in.png
:width: 300px
:alt: The first screen: a sentence explaining why, and the Sign in to begin button

Before anyone signs: *Sign in with your identity: what you dictate enters the
graph under your name.*
:::

{guilabel}`✍️ Sign in to begin` takes you to the node's sign-in page (ORCID, or
the field password the node manager gave you) and back. If the phone already
has a valid session with the node, StratiField signs by itself, and says so.

From then on, under the bar, a line says **who is signing**:

> Signing as **Ada Fieldwork** · {guilabel}`not you? change signature`

Read it before you speak. A phone passes from hand to hand in a trench; the
signature does not. If it is not your name, tap
{guilabel}`not you? change signature`: the page signs the other person out and
asks for the new signature. If something is still waiting to be delivered, it
says so first — *{n} still to deliver: deliver before signing out, or they stay on
this phone* — with two buttons, {guilabel}`Deliver now` and
{guilabel}`Sign out anyway: they stay on this device`.

After **30 minutes** without a touch (the node manager can change the number),
the signature ends by itself and the page asks again who is working. Nothing
waiting on the phone is lost: *Sign in, and work goes on where it was.*

The two letters at the top right (*AF*) are you. Tapping them opens **You and
the look**: your name and ORCID iD, the size of the screen ({guilabel}`Phone`,
{guilabel}`Tablet`, {guilabel}`Desk`), light or dark, the language, and
{guilabel}`Sign out of this device`.

## The four tabs

At the bottom of the phone, where the thumb reaches, four tabs:
{guilabel}`Dictate`, {guilabel}`Sheet`, {guilabel}`Photos`, {guilabel}`Deliver`.
At the top right a small pill says how many things are waiting on this phone:
*0 to deliver*. On {guilabel}`Deliver` a red number says the same.

## Recording a unit by voice

{guilabel}`Dictate` is where the day is spent. At the top the room and the
**area** you are working in (*No area*, or one of the room's areas); under them
{guilabel}`Command` | {guilabel}`Diary`; then the **active unit**.

:::{figure} img/phone-dictate.png
:width: 300px
:alt: The Dictate tab: room and area, Command and Diary, no active unit, the big Start listening button

{guilabel}`Dictate`, area B chosen, no active unit yet. The orange box is there
only because this bench uses the fake engine.
:::

A voice never becomes an operation in one go: first you confirm the **text**,
then the **act**. Why, and what happens on the node, is in
[The voice in two times](VOICE.md); here is what you do.

1. Tap {guilabel}`🎙 Start listening` and say the sentence. While it listens the
   page shows a wave, *Listening…*, and the provisional transcript, which can
   still change and does nothing. Tap {guilabel}`■ Stop` when you have finished.
2. The text comes back in an editable box, **I heard:**. Read it. If a number
   was heard wrong, correct it with your finger. Then {guilabel}`✓ Confirm the text`,
   or {guilabel}`Say it again`.
3. A **Review** card reads back what the node would do — *Create US 109 in area
   B.* for the Italian sentence *Crea una nuova unità stratigrafica, numero 109,
   nell'Area B.* — with the phrase of the phrasebook that understood it. Tap
   {guilabel}`✓ Confirm`, or {guilabel}`✎ Edit` to go back to the text.
4. The outcome: *✓ US 109 created*. The new unit becomes the **active unit**.
   The command's audio is not kept: it lived on the node only while it was
   heard and confirmed. What stays is the confirmed text and the act.

```{list-table}
:widths: 1 1 1 1

* - ![Listening, with the provisional transcript and Stop](img/phone-voice-listening.png)
  - ![I heard: the editable text, and Confirm the text](img/phone-voice-heard.png)
  - ![Review: Create US 109 in area B, Confirm and Edit](img/phone-voice-proposal.png)
  - ![US 109 created, Did it work?](img/phone-voice-created.png)
* - Listening.
  - The text, to confirm.
  - The act, to confirm.
  - Written, and signed by you.
```

The active unit is the subject of the next sentence. With US 109 active, *La US
109 copre la US 104* becomes a relationship, read back in full before you confirm
it. (The sentences in these pictures were said in Italian; which languages the
node understands is told in [Languages](LANGUAGES.md#the-commands).)

:::{figure} img/phone-voice-relationship.png
:width: 300px
:alt: Review: US 109 overlies US 104, with Confirm and Edit

A relationship, read back with both units named.
:::

A relationship said with doubt is kept as a note on the unit, not as a
relationship (*Relationship still to be checked: kept as a note, not as a
relationship*). A negated one is not written. An operation that changes or
removes what is already written is marked **Delicate**, and is confirmed with a
touch, never with the voice.

After each act, {guilabel}`Did it work?` with 👍 and 👎 and
{guilabel}`A note (optional)`: the answer goes to the people who keep the
phrasebook. It can be ignored. {guilabel}`Next` clears the card for the next
sentence.

**No microphone, or a noisy trench?** {guilabel}`Write it instead` opens the
same box, empty: type the sentence and go on from step 2.

**The diary** ({guilabel}`Diary`) is for a longer account, recorded now and
transcribed later: {guilabel}`● Record`, {guilabel}`■ Stop and save`,
{guilabel}`⇪ Send and transcribe`. It is told in
[The voice in two times](VOICE.md#the-diary).

## When StratiField does not understand

It says so, and it writes nothing. It never picks the nearest command: acting on
a sentence nobody meant would put a wrong record in a graph that outlives the
excavation.

:::{figure} img/phone-voice-not-understood.png
:width: 300px
:alt: Review: the node said no, and No tool does what this sentence says

A sentence outside the phrasebook, on a node with no language model.
:::

What you may read, and what it means:

| StratiField says | what happened | what to do |
|---|---|---|
| *No tool does what this sentence says. Nothing was proposed.* | no command of the phrasebook matches | say it with the words of a command, or use the sheet |
| *The node said no: …* | the node refused, and the sentence after the colon says why (here: the node has no model to interpret free sentences) | read the reason; often it is for the node manager |
| *This node has no listening engine: write the sentence.* | the node has no speech engine | {guilabel}`Write it instead` |
| *I did not hear anything.* | the recording was empty | {guilabel}`Say it again` |
| *Choose a room first: proposals are born beside a room.* | the phone writes into no room | tap the room button at the top |
| *You can read this room: your role is reader, so nothing is saved from here.* | your role in the room is *reader* | ask the room's owner |

## Filling in the sheet, one field at a time

{guilabel}`Sheet` shows the sheet of a unit — the active one, or the one you go
to with the arrows ‹ › and the box {guilabel}`Go to unit…`. Above
it, which sheet: the menu {guilabel}`Sheet` lists the standards the node serves,
each with how many of its fields are filled in the trench (*ICCD · US 2021 — 26
in the trench of 59*). {guilabel}`Trench fields only` hides the fields that are
filled in later, at the desk or in the lab.

On the phone the sheet is **one field per screen**. The bar at the bottom has
◀ and ▶ to move between fields, where you are (*field 3
of 26*), and {guilabel}`Save`. The button that empties the sheet,
{guilabel}`Clear the sheet`, is at the top, where the thumb does not go by
mistake.

```{list-table}
:widths: 1 1

* - ![US 104 in the ICCD sheet: field 1 of 26, SU 104](img/phone-sheet-field.png)
  - ![Field 3 of 26: Area / building / structure](img/phone-sheet-next-field.png)
* - The first field of the sheet.
  - Two fields further on.
```

Under the field, **Attachments — where they are**: the photographs and files of
the unit, and whether each one is already on the node.

A new unit by hand: in the list of the room, {guilabel}`+ New US`. If the node
serves more than one standard, StratiField asks *Which standard do you record the
new US with?*

## Photographs

{guilabel}`📷 Photo`, on {guilabel}`Dictate`, opens the phone's camera. A photo
taken is **not linked yet**, and that is a normal state: you can take several
and link them afterwards. They wait under the buttons, each with its state.

```{list-table}
:widths: 1 1

* - ![Two photos waiting, not linked, each with other number and discard](img/phone-photos-waiting.png)
  - ![What is this photo of? A list of the room's units, bags, samples and places](img/phone-photo-which-unit.png)
* - Two photos taken, not linked yet.
  - {guilabel}`other number`: what is this photo of?
```

To link a photo:

- when a unit is active, the photo's button already proposes it (*US 109?*).
  Tapping the photo **is** the consent; nothing is linked by itself;
- {guilabel}`other number` asks **What is this photo of?** The list holds the
  room's units, and also what is not a unit: bags, samples, places (and finds,
  documents and landscape units when the room has them). Or
  {guilabel}`or write the number`. Then {guilabel}`Link`.

Each photo then says how its journey went: *sending…*, *✓ reached the node*,
*not kept by the node*, *the signature is missing: sign in, and it leaves*,
*the node does not answer: it leaves when it is back*.

:::{figure} img/phone-photos-linked.png
:width: 300px
:alt: Two photos reached the node, one on US 104 and one on sample C1, each with withdraw

One photo on US 104, one on the sample C1: both reached the node.
:::

### Taking a photo back

There are two different gestures, and the page offers the right one:

- **discard**, while the photo is still only on this phone (it never reached the
  node, or the node did not keep it). Its bytes are only here, so StratiField
  asks first: *Discard this photo? … it does not come back.*
  {guilabel}`Discard the photo`;
- **withdraw**, once it has reached the node. It leaves the room and, if nothing
  else uses it, the store; *a record stays that it was uploaded and withdrawn*.
  If someone had already verified it, the page says who, and that the
  verification goes too. {guilabel}`Withdraw the photo`.

:::{figure} img/phone-photo-withdraw-ask.png
:width: 300px
:alt: Withdraw this photo? with the buttons Withdraw the photo and Cancel

{guilabel}`withdraw`, and the question before it happens.
:::

{guilabel}`withdraw` is offered to whoever sent the photo, and to the room's
owner and administrators.

The {guilabel}`Photos` tab gathers all the room's photos, with chips to filter
them by what they are linked to ({guilabel}`All`, a unit, a sample,
*not linked*). It is also where the photogrammetry series start:
[Series, markers and 3D models](SERIES-AND-MODELS.md).

:::{figure} img/phone-photos-tab.png
:width: 300px
:alt: The Photos tab: Add photos, New series, Import a scan or a 3D model, and the room's photos

{guilabel}`Photos`. The two tiles marked *comando* are the recordings of the
voice commands, linked to the record like a photo.
:::

## When the network comes and goes

StratiField does not need the network to take your work. What you confirm, save
or photograph while the node cannot be reached stays **on the phone**, in a
queue, and leaves when the node answers again.

```{list-table}
:widths: 1 1 1

* - ![A sheet saved without network: Node unreachable, I put it in the queue; 1 to deliver](img/phone-saved-offline.png)
  - ![Deliver: Last delivery, iccd-us-2021 Waiting, Deliver now](img/phone-deliver-waiting.png)
  - ![Deliver after the network came back: Nothing waits on this device, I sent 1 queued thing](img/phone-deliver-delivered.png)
* - Saved without network: *Node unreachable: I put it in the queue.*
  - {guilabel}`Deliver`: what waits, and {guilabel}`Deliver now`.
  - The network is back: *I sent 1 queued thing.*
```

- The pill at the top says *1 to deliver*; the {guilabel}`Deliver` tab carries
  the same number.
- {guilabel}`Deliver` lists what waits, the **Last delivery**, and
  {guilabel}`Deliver now`. Without a network it says *The network is needed. We
  keep them here until it comes back.*
- When the network returns the page tries again by itself;
  {guilabel}`Deliver now` sends at once.
- A note dictated before signing existed, or signed by someone who is not
  signed in now, waits for that person: the page says whose it is.

Every photo and every dictation also carries a **stamp** saying how it was born
(instrument, software, time, who). {guilabel}`Open the stamp shelf`, at the bottom
of {guilabel}`Deliver`, shows the stamps waiting to be bound to the node, and
why. The shelf is told at the desk: [Stamps](AT-THE-DESK.md#stamps).

## The two small things under the buttons

- {guilabel}`📍 Where am I` asks the phone for its position and says it: *Here:*
  and the latitude and longitude.
- {guilabel}`💬 What we said` opens the room's conversation: what the others
  said, and a box to say something. It lives in the room, so without a network
  you can say something — it queues — but you cannot read back.

## On a tablet

On a tablet the same four tabs sit at the top, and the sheet is drawn as the
paper sheet, one side at a time ({guilabel}`Recto`, {guilabel}`Verso`), with the
list of the room's units on the left.

```{list-table}
:widths: 1 1

* - ![Tablet, Dictate: tabs at the top](img/tablet-dictate.png)
  - ![Tablet, Sheet: the paper sheet, recto, and the units on the left](img/tablet-sheet.png)
```

The pill reads *REST · 0 to deliver*: in the field the device talks to the room
through its REST door, one act at a time (see
[Posture and transports](POSTURE-AND-TRANSPORTS.md)).
