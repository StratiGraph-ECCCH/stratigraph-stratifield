# At the desk

StratiField · for whoever finishes, checks and completes at a table what was
recorded in the trench: on a laptop beside the excavation, in the site hut, in the
lab. It is the same page as on the phone, wider, and it is set out like a sheet of
paper on a desk.

The page chooses **Desk** by itself on a wide screen. The switch at the top,
{guilabel}`Desk` | {guilabel}`In the field`, changes it; the choice is remembered
on this computer.

:::{figure} img/desk-sheet-paper.png
:alt: The desk: the bar, the sections, the strip of the sheet, the units of the room on the left, the paper sheet with recto and verso, the inspector on the right

The desk on US 101: the ICCD sheet as paper, recto and verso side by side.
:::

## How the screen is set out

- **The bar**, at the top: {guilabel}`Desk` | {guilabel}`In the field`;
  {guilabel}`Dictate`, which opens the voice from any section; the state of the
  connection (*online*, or how many things wait); the language of the interface;
  the room; your initials.
- **The sections**, under the bar, each with its count: {guilabel}`Sheet`,
  {guilabel}`Units (US)`, {guilabel}`Finds`, {guilabel}`Photos`,
  {guilabel}`Excavation`, {guilabel}`Map`, {guilabel}`Stamps`.
- **The strip**, under the sections. In {guilabel}`Sheet` it holds the unit you
  are on and the commands of the sheet; in the other sections, the title and the
  main action.
- **The column** on the left: {guilabel}`In this room`, the units by number, each
  with how many of its boxes are filled (*5/59*). A click opens the unit.
- **The inspector** on the right: {guilabel}`This sheet` (how full it is, in all,
  in the trench, in the lab), {guilabel}`To check` (the empty boxes, the required
  ones, what a model proposed and nobody confirmed yet), and
  {guilabel}`Elsewhere`: the same unit in the other tools.

The section you were in is remembered: the desk opens where you left it.

## The sheet: paper, fields, and the unit's page

The strip of {guilabel}`Sheet` reads from left to right:

| | what it does |
|---|---|
| ‹ **US 104** › and {guilabel}`Go to unit…` | the previous and the next unit, or straight to a number or a definition |
| {guilabel}`Sheet` | which standard the unit is read and written with (ICCD · US 2021, iDAI.field Layer, a bag sheet…) |
| {guilabel}`Sheet language` | the language the sheet is drawn and filled in (see [Languages](LANGUAGES.md)) |
| {guilabel}`View` | {guilabel}`Paper`, {guilabel}`Fields`, {guilabel}`Unit page` |
| {guilabel}`Sides` | {guilabel}`Recto and verso`, {guilabel}`Recto`, {guilabel}`Verso` |

### Paper, and the glyph on the corner

{guilabel}`Paper` draws the sheet as the standard prints it: the ICCD recto and
verso side by side, with its boxes where the paper has them. Each side has, on its
top right corner, a small glyph of four arrows: {guilabel}`Enlarge this side to write`. It brings that side forward, large enough to write in; the same corner,
now {guilabel}`Back to recto and verso`, puts both sides back.

:::{figure} img/desk-sheet-recto-enlarged.png
:alt: The recto of the ICCD sheet enlarged to write, with the verso beside it

The recto, enlarged from its corner.
:::

A click on a box opens it in the inspector, with the right way to fill it: a
list of terms, a unit to choose, a measurement. In the picture below, the box
**Covers** of US 104: {guilabel}`Add a unit`, the room's units as chips, and the
rule — *A unit that does not exist yet is created, marked, and completed when it
gets its own sheet.*

:::{figure} img/desk-sheet-box-widget.png
:alt: The box Covers selected on the paper sheet, and its widget in the inspector on the right

A box of the paper sheet, filled from the inspector.
:::

{guilabel}`Save the sheet` writes what changed, signed with your name.
{guilabel}`Clear the sheet` empties the boxes on the screen; by itself it sends
nothing to the room.

### Fields

{guilabel}`Fields` lists the same boxes as a form, grouped as the standard groups
them, each with its widget: the relationships as unit chips, the vocabularies as
terms, the measurements as rows.

:::{figure} img/desk-sheet-fields.png
:alt: The Fields view: Header and Location on the left, Physical sequence with unit chips on the right

{guilabel}`Fields`: the same sheet as a form.
:::

The widgets you meet most:

- **Units**: {guilabel}`Add a unit`, with the room's units offered as chips.
- **Terms of a vocabulary**: while you write, *Standard terms near «…»* proposes
  the terms of the vocabulary; a tap writes the term with its concept, and
  {guilabel}`Keep my text` keeps what you wrote, as a word. *The graph keeps the
  concept, not the word: the label comes back in every language.* When the node
  does not have the vocabulary, the page says so, and what you write stays a word.
- **Measurements**: {guilabel}`Add a measurement`, then what, value and unit of
  measure.
- **Photos and files**: {guilabel}`From the room's photos`,
  {guilabel}`Add a file or reference`.
- **People**: a name and an ORCID iD (*16 digits, as on orcid.org*). A wrong
  ORCID is refused, and the name is kept.

### The unit's page

{guilabel}`Unit page` reads the unit as a page, only what is written, grouped by
the sheet's sections, and ends with how many boxes are still empty and the way
back: {guilabel}`open the Sheet`.

:::{figure} img/desk-unit-page.png
:alt: The unit page of US 104: location, definition, physical sequence, description, sampling

{guilabel}`Unit page` of US 104.
:::

### Finishing what the trench began

A description dictated in the trench is often short. When the unit's description
was written only in the trench, the inspector opens with
{guilabel}`Dictated in the trench`, the number of words, and
{guilabel}`Refine the description`: *Trench plus desk gives the fullest
descriptions: finish it here while you remember the deposit.* The list of the
units can show exactly these: {guilabel}`To refine at the desk`.

## Moving between units

Three ways, and none of them loses the filters of the list:

- the column {guilabel}`In this room`, a click on a unit;
- ‹ and › in the strip, the previous and the next by number;
- {guilabel}`Go to unit…`, a number (*104*) or words of the definition.

## The list of the units

{guilabel}`Units (US)` is the table of the room: unit, definition, where it was
written (*in the trench*, *at the desk*, *trench + desk*), words of the
description, area, how full, what a model proposed, last edit.

:::{figure} img/desk-units.png
:alt: The list of the units with search, area chips and filters

{guilabel}`Units (US)` with its filters.
:::

Above the table: {guilabel}`Search by number or definition`; one chip per area
(here {guilabel}`All`, B, C); {guilabel}`AI to confirm`;
{guilabel}`Less than half filled in`; {guilabel}`To refine at the desk`. The
count on the right says how many units the filters let through (*8 of 8*).
{guilabel}`New unit` starts a new one.

A unit imported from elsewhere may have **no number**: it opens and is written
from its identifier, and the page offers {guilabel}`Add the number`. Two units
with the same number in the same area are a **conflict**: each opens from its
name, for reading only, until someone resolves it.

## Bags, samples and finds

What depends on the sheets the node serves.

**Bags.** The bag sheet (here *Extended Matrix · TMA-CAMPO 2026*) is chosen in
{guilabel}`Sheet` on a unit, like any other sheet: the container's number, and the
finds counted by class and part. A new number in the container box is a new bag.

:::{figure} img/desk-bag-sheet.png
:alt: The bag sheet of US 104 in the Fields view: container P012, two counts of pottery, observations

US 104 read with the bag sheet: the container P012 and its counts.
:::

Opening a unit with a sheet other than the one it was written with is a
**lens**: the page says so at the top (*Lens: unit 104, written with …, read
with …*), and which statements of the unit no box of this sheet reads. They stay
in the graph.

**Samples** and bags also appear wherever a photo asks *What is this photo of?*.

**Finds.** {guilabel}`Finds` lists the room's finds. {guilabel}`New finds sheet`
is on when the node serves a definition whose unit is a find — here *Extended
Matrix · RA-CAMPO 2026*. The node says so in its list of sheets (what each
definition creates, read from the definition and the datamodel), so a finds sheet
of another standard switches the command on in the same way. While the room has
no finds the section says which sheet the command opens.

:::{figure} img/desk-finds.png
:alt: Finds: no finds in this room yet, New finds sheet on, and the sheet it opens named

{guilabel}`Finds` on a node that serves a finds sheet.
:::

{guilabel}`New finds sheet` opens a new sheet of that definition, filled like any
other: the find's number, {guilabel}`Find` (movable or reused), the
{guilabel}`Unit` it comes from, the bag it was taken out of, the object, the
material from the ICCD vocabulary, measurements, photographs.

:::{figure} img/desk-find-sheet.png
:alt: The finds sheet in the Fields view: find number, find, unit with the room's units to pick, from bag, class or object, material

A new finds sheet.
:::

The find is a node of its own, of the type the sheet decides (SF for a movable
find). The {guilabel}`Unit` box links it to its unit, and the bag box to the bag,
which is the bag of that unit: the same bag the bag sheet writes. Find 1 and US 1
are two nodes: a finds sheet looks for its number among the finds, and a unit
sheet among the units. Saving says so: the node answers for the find with its
type and number (*SF 1: 3 campi aggiornati. Reperto nuovo.*), for a unit with
*US* and its number.

:::{figure} img/desk-finds-one.png
:alt: Finds: one row, find 1, SF, orlo di anfora

The room's finds, one row each; a click opens the find with the finds sheet.
:::

If the node serves no finds sheet, {guilabel}`New finds sheet` stays off, with
*This node cannot record a finds sheet yet: it serves no definition for one.*

## Photos

{guilabel}`Photos` at the desk is the room's photographs, the photogrammetry
series and the 3D models; {guilabel}`Add photos` uploads from this computer.
Series and models have their own page:
[Series, markers and 3D models](SERIES-AND-MODELS.md).

:::{figure} img/desk-photos.png
:alt: The Photos section at the desk: Import a scan or a 3D model, the series, the 3D models

{guilabel}`Photos` at the desk.
:::

## Excavation and Map

{guilabel}`Excavation` is the tree of the places — site, areas, trenches,
sectors — read from the graph, each with how many units it holds. A click opens
its units.

{guilabel}`New area` creates a place. Give it a {guilabel}`Name` as it is written
(spaces are kept), a {guilabel}`Level` and the place it is {guilabel}`Inside`.
The levels are those of the datamodel (site, area, sector, trench, square, room),
with their labels in the interface's language.

:::{figure} img/desk-new-area.png
:alt: New area: name Saggio II, level trench, inside B (Area), Create the place and Cancel

A trench inside area B.
:::

**One graph per site.** The site is the root of the excavation: a room has one,
with no place above it, and areas, trenches and sectors are places inside it,
never separate graphs. In a room with no places yet the form starts from the site;
a second site, or a place that is not the site and is inside nothing, is refused
with the reason. {guilabel}`Create the place` writes it into the room in your
name, and the tree shows it at once.

:::{figure} img/desk-excavation.png
:alt: Excavation: area B with the new trench Saggio II inside it, area C, site Scavo, and the message that Saggio II is in the excavation in B

{guilabel}`Excavation` after {guilabel}`Create the place`.
:::

A new place has no footprint: {guilabel}`Map` lists it among the places without
one until a footprint is drawn. It is offered at once among the places a photo can
be linked to, and a unit sheet that names it in its place box links to it instead
of making another. {guilabel}`New area` is off for a person whose role in the
room does not write: *Your role in this room does not write: you cannot create a
place.*

{guilabel}`Map` draws the places and the cuts that have a footprint in the graph,
over a base map. {guilabel}`Layers`: {guilabel}`Site, areas, trenches`,
{guilabel}`Cuts (negative units)`, {guilabel}`Base map`, {guilabel}`Where I am`.
The footprints are kept on this device, so the map still draws without the node;
a base map marked *online only* does not. Drawing, plans and orthophotos are made
in PyArchInit and EMStudio, not here. In the room of these pictures no place has
a footprint yet, and the map says which ones are missing.

:::{figure} img/desk-map.png
:alt: Map of the room: layers, base map, and No place of this room has a footprint yet

{guilabel}`Map` on a room whose places have no footprint yet.
:::

## Stamps

Every photo and every dictation carries a **stamp** saying how it was born:
instrument, software, when it was taken or recorded, who, under which licence.
It is made on the device, without network, and bound to the node after its
bytes. {guilabel}`Stamps` groups them by state: waiting, bound, already bound,
conflict, refused, without a room. A stamp in conflict shows the device's
version and the node's side by side (*Where they differ*); neither is
overwritten. {guilabel}`Retry` sends the same stamp again;
{guilabel}`Leave as it is` records that you looked and decided.

:::{figure} img/desk-stamps.png
:alt: Stamps: four waiting, two dictations and two photos

{guilabel}`Stamps`: four waiting for their bytes to reach the node.
:::

## Where I write, and who is there

The room button in the bar opens **Where I write**: the room, the last delivery,
{guilabel}`I am sitting at this computer`, {guilabel}`Who is in the room`,
{guilabel}`Your rooms` and {guilabel}`Another room, or a link…`.

:::{figure} img/desk-where-i-write.png
:alt: Where I write: the room, I am sitting at this computer, Who is in the room, Your rooms

**Where I write**, open over the list of the units.
:::

{guilabel}`I am sitting at this computer` is a declaration, and only you make it:
tick it on the computer at the edge of the trench, not on the phone. Ticked, you
are in the room's list of who is present while the page is open. Unticked —
the default — you work **in bursts**: you deliver and leave, and nobody sees you
in the list between one act and the next. {guilabel}`Who is in the room` shows
who is sitting, who wrote in the last minutes, and who left.

## You and the look

Your initials, at the top right, open the sheet with your name and ORCID iD, the
three sizes ({guilabel}`Phone`, {guilabel}`Tablet`, {guilabel}`Desk`), light or
dark (◐), the skin, and {guilabel}`Sign out of this device`. At the desk the
language of the interface is in the bar; on the phone it is here.

:::{figure} img/desk-you-and-the-look.png
:alt: The sheet behind the initials: name, ORCID, Phone Tablet Desk, theme, skin, Sign out of this device

Behind the initials.
:::

## Elsewhere: EMStudio, Heriverse, PyArchInit

The inspector's {guilabel}`Elsewhere` opens what you are looking at in the other
tools of the ecosystem: {guilabel}`Open in EMStudio (app)` (the program on this
computer) and {guilabel}`Open in EMStudio (web)` (in the browser).
{guilabel}`Open in PyArchInit` saves an
exchange file for the sheet or the place (*PyArchInit cannot be opened from
outside yet*). {guilabel}`Open the excavation in Heriverse` is shown but off:
*No address to open Heriverse on a room has been measured yet.*
