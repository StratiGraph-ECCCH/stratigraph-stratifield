# Languages: the interface's, the sheet's, the commands'

StratiField · for everyone. Three languages are at work on the same screen, and
they are three different things. Mixing them up is the commonest surprise of the
first day.

| | what it is | who chooses it | where |
|---|---|---|---|
| **the interface** | the buttons, the messages, the tabs | whoever holds the device | the language menu |
| **the sheet** | the labels of the boxes, and the language of what you write in them | the standard, then you | {guilabel}`Sheet language` |
| **the commands** | the languages the node understands when you speak | the node's phrasebook | not on the screen |

## The interface

The menu of languages is in the bar at the desk and on a tablet; on the phone,
behind your initials, in **You and the look**. Each language is written in
itself (*Italiano*, *Deutsch*, *עברית*), so that someone who cannot read the
current one can still find their own.

:::{figure} img/phone-you-and-the-look.png
:width: 300px
:alt: On the phone, the sheet behind the initials: name, ORCID, sizes, theme, skin, the language menu, Sign out of this device

On the phone the language menu is behind your initials.
:::

The language belongs to the **device**, not to the person: a borrowed tablet
changes author when someone else signs, not language.

English and Italian are complete. Romanian, Greek, Spanish, Polish, Hebrew and
German carry the strings the project's partners have translated so far; a
string not yet translated is shown in English rather than invented. Hebrew turns
the interface right to left; a sheet keeps the direction of its own language.

## The sheet

A sheet is drawn in a language its **standard declares**: the ICCD sheet in
Italian and English, the Spanish sheet in Spanish and Italian, and so on. A
language the standard does not have is not invented. When you open a sheet,
StratiField uses, in this order: the language you already chose for that sheet;
the interface's, if the standard has it; the first one the standard declares.

So the same unit can look like this: the interface in German, the sheet in
Italian, because the ICCD sheet has no German.

:::{figure} img/tablet-interface-de-sheet-it.png
:width: 420px
:alt: A tablet with the interface in German (Diktieren, Blatt, Fotos, Übergeben) and the ICCD sheet in Italian

The interface in German, the ICCD sheet in Italian.
:::

At the desk, {guilabel}`Sheet language` in the strip switches between the
languages the standard declares (*it*, *en*); on a tablet it is under
{guilabel}`More`. The phone uses the rule above.

:::{figure} img/desk-sheet-language-it.png
:alt: The desk in English with the ICCD sheet switched to Italian, and Standard terms near riempimento

The desk in English, the sheet switched to Italian.
:::

The language of the sheet is also the language of **what you write**: it is
recorded with the values you save, so that a description in Italian is known to
be in Italian. The terms of a vocabulary are different: the graph keeps the
concept, and its label comes back in every language the vocabulary has.

## The commands

What the node understands when you speak is the node's business, not the
interface's. The voice is read against the node's **phrasebook**, whose phrases
are written in several languages (the phrasebook v0.1 that StratiField carries
today has 139 phrases in English, 73 in Italian, 32 in Spanish, and a few in
Romanian, Hebrew, Greek and Polish). How well a language is understood depends on
how many of its phrases the phrasebook has, not on the language of the buttons.
The node of the pictures in this manual was spoken to in Italian — *Crea una
nuova unità stratigrafica, numero 109, nell'Area B.* — with the interface in
English.

The typed commands of the older road (the box under the buttons) follow the
node's declared command language, which the page states: *This node understands
commands in Italian.* Where the page shows examples of commands, they are the
node's own phrases, and are never translated: a translated example of a phrase
the node would not understand would be the one lie the page must not tell.
