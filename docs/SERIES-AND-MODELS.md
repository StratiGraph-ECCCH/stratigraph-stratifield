# Series, markers and 3D models

StratiField · for whoever photographs units for photogrammetry, places markers
and benchmarks around them, or brings in a scan or a model made elsewhere. The
model is made by the node; StratiField takes the shots, says where they are, and
shows what came back.

Everything here starts from {guilabel}`Photos` — the tab on the phone, the
section at the desk.

## A series of shots

{guilabel}`New series`: *A series of shots for the photogrammetry of one or more
units: it reaches the room as one acquisition, and becomes a 3D model.*

1. Tick the units the series is of, under {guilabel}`Units in the series`.
2. Give it a name ({guilabel}`Name of the series`: *US 102 from the north*), or
   leave the one StratiField proposes.
3. {guilabel}`Open the camera`, and walk around the unit shooting with
   {guilabel}`Shoot`, or with {guilabel}`Phone camera`. Each photo joins the
   series; the counter at the top says how many.

```{list-table}
:widths: 1 1

* - ![New series: units ticked, the name of the series](img/phone-series-new.png)
  - ![The series camera: six shots, the hint, Close series, Markers, Keep it open for later](img/phone-series-shooting.png)
* - A new series of US 102.
  - Shooting: six shots so far.
```

Under the view, a hint on how many shots are enough: *A unit wants at least 20
shots: walk around it.* Then *Keep circling, each shot overlapping the last by
about two thirds*, then *A good number of shots for a unit.* It is an
indication: the reconstruction shows the real coverage.

You can stop and come back: {guilabel}`Keep it open for later`, and
{guilabel}`Resume` from the list. When the unit is covered,
{guilabel}`Close series`. A closed series stays on the phone until every shot
has reached the node (*The series is closed and stays on this device until every
shot reaches the node*), then *Series delivered to the room.*

## Markers and benchmarks

A model that must sit in the right place, at the right scale and the right way
up needs **markers** (ground control points) that are in the photos and whose
coordinates are known. {guilabel}`Markers`, in the camera, opens their panel.

**Where to put them.** The panel opens with a sketch, the first time:

:::{figure} img/phone-series-markers-sketch.png
:width: 320px
:alt: Where to put the markers: a sketch of the units in the middle and markers A B C D around them

{guilabel}`Where to put the markers`.
:::

*At least three markers, not in a line, spread all around the units: one on each
side if you can, at the edges of the area you are shooting, not all in a corner.
Each one should show in several shots, from different directions. Put them on
stable ground, flat and well lit, and leave them until the series is closed.*

**A marker by hand.** {guilabel}`Marker name` and, when you know them, three
coordinates; {guilabel}`Reference system` is an EPSG code, or empty for the local
site grid. {guilabel}`Add marker`. A marker without coordinates is kept as *to be
measured*.

**Benchmarks from a survey.** If the surveyor gave you a file of points,
{guilabel}`Load a survey (CSV)` — a CSV with name, x, y, z. The node reads it and
writes nothing yet. Then {guilabel}`Search a point by name`, and when you find
that benchmark on the excavation, {guilabel}`Found: photograph the marker`: the
photo of its marker becomes a shot of the series, and the point enters the
series with its coordinates (*from the survey «capisaldi.csv»*).

:::{figure} img/phone-series-benchmarks.png
:width: 320px
:alt: Three benchmarks found from the survey, each with its coordinates and remove

Three benchmarks of the survey, found and photographed.
:::

Under the markers, an advice that counts them and looks at where they are:
*{n} markers: at least three are needed*; *The markers with coordinates are
almost in a line: move one aside, away from the line*; *3 markers, not in a
line: good.* Without coordinates it waits: *whether they are well spread will be
seen once they have coordinates.* {guilabel}`Done` closes the panel.

When the series is closed, the survey file becomes a resource of the room, and
its points with coordinates a set of control points linked to it.

## Reconstructing

The closed series appears under {guilabel}`Series for photogrammetry`, with its
shots, units, markers, reference system and survey, and the state of its model.

:::{figure} img/phone-series-in-the-room.png
:width: 300px
:alt: Series for photogrammetry: US 102 from the north ready to be reconstructed, two series of US 104 with their models

The room's series: one ready, two with a model.
:::

{guilabel}`Reconstruct` hands the series to the node's photogrammetry engine.
The row then follows the job:

| the row says | |
|---|---|
| *Ready to be reconstructed.* | closed, delivered, no model yet |
| *Reconstruction under way*, with the percentage when the engine gives it | the engine is working |
| *The model is in the room.* | done: the model appears under {guilabel}`3D models` |
| *The reconstruction stopped: …* | the engine gave up, and the reason follows |
| *The job's state arrives when the node answers.* | the node cannot be reached now |
| *The node has restarted since: the model, once made, appears in the room.* | the node lost track of the job, not of the model |

A real run, on a development node with its photogrammetry engine (NodeODM 3.6.2):
twenty consecutive photographs of one stretch of the foundation of the Great
Temple (Templum Mare) of Ulpia Traiana Sarmizegetusa, SU001, from the raw 2015
campaign of the CNR (Emanuel Demetrescu, Zenodo
[10.5281/zenodo.23912392](https://doi.org/10.5281/zenodo.23912392), CC BY 4.0),
closed as a series and reconstructed from the desk. The row follows the engine's
percentage; eleven minutes later the model is in the room, under
{guilabel}`3D models`, *to be placed* — a reconstruction without markers is in
local coordinates, with scale, levelling, orientation and position still to be
set in EMStudio.

:::{figure} img/desk-series-reconstructing.png
:alt: The series SU001, the temple foundation, 20 shots, SU001: Reconstruction under way

Just after {guilabel}`Reconstruct`.
:::

:::{figure} img/desk-series-reconstructed.png
:alt: The same series: Model in the room, with withdraw; below, 3D models · 1, the textured mesh of the foundation, engine NodeODM 3.6.2, from the series SU001, the temple foundation, for SU001, to be placed

The same series eleven minutes later, and its model.
:::

The engine's record of the reconstruction (who asked, which engine and version,
its options, how many images it used) is in the room beside the model. The
engine may use fewer images than the series has, when it cannot place some of
them: then the row says so after the model, *the engine used 18 of the 20
shots*. On this run it used all twenty, and the row says nothing more.

## A scan or a model made elsewhere, with its identity card

{guilabel}`Import a scan or a 3D model`: *The file the app exports (glb, usdz or
ply). The node reads what the file says, then asks for the rest in its identity
card.* {guilabel}`Choose the file`: the node reads it (*The node is reading the
file…*) and opens {guilabel}`The model's identity card`, a short sheet:

| | |
|---|---|
| {guilabel}`Who made it` | a name and an ORCID iD; if the file names nobody, who signs is proposed (*proposed: who signs*) |
| {guilabel}`When` | the day, proposed from the file's metadata |
| {guilabel}`With what` | {guilabel}`LiDAR of an iPhone or iPad`, {guilabel}`Laser scanner`, {guilabel}`Metashape`, {guilabel}`RealityScan`, {guilabel}`Other` (with the program's name); under it, what the file says of the app and the device |
| {guilabel}`What it represents` | the units of the room |
| {guilabel}`Placement` | for Scale, Levelling, Orientation and Position: *measured* (from which sensor), *arbitrary*, or *I don't know* |

What the file says arrives filled in and marked *from the file*; touching a
field removes the mark. A program the file names stays *from the file* when the
tool chosen is that program: a Metashape export says {guilabel}`Program`
Agisoft Metashape 2.1.3 and {guilabel}`How` photogrammetry *from the file*, not
*said*. Choosing the tool proposes the placement that tool
gives (a phone's LiDAR: scale from the LiDAR, levelling from gravity,
orientation and position arbitrary, unless the file has a compass heading or a
GNSS position), on the components nobody has touched.

**A placement carries all four of its origins, or it is not written.** Each
component is *measured* (with the sensor it came from), *arbitrary*, or — from
control points — *from control points*. *I don't know* on even one of them
means StratiField writes no placement at all: the model stays a document, to
be placed later by hand, and the card says so under the four choices — *With
an «I don't know» the placement is not written: the model stays a document, to
be placed later.* A placement said by halves would be one that EMStudio's
Space refuses and hides (s3Dgraphy's judge, the same on both sides); a model
with no placement simply goes its normal way.

:::{figure} img/phone-model-card-partial.png
:width: 300px
:alt: The identity card of a phone's LiDAR scan: scale, levelling and orientation measured from the file, position I don't know, and under them the warning that the placement is not written

Three components measured, the position not known: the placement is not
written.
:::

:::{figure} img/phone-model-card-read.png
:width: 300px
:alt: The model's identity card of a Metashape export: Who made it, When and With what from the file, the units, the four components

A model exported by Metashape: the author, the day and the program come from
the file.
:::

:::{figure} img/phone-model-card-said.png
:width: 300px
:alt: The same card with US 103 and US 104 ticked, scale measured from a measured distance, levelling and orientation arbitrary, position I don't know

The same card, said: two units, a measured scale, the rest arbitrary or not
known. With the position *I don't know* this card writes the model and its
card, and no placement.
:::

{guilabel}`Import` writes it. StratiField tells the format from the file's
bytes, not from its name; the file is sent once (the node keeps it from the
reading). The reading and the writing are s3Dgraphy's
(`read_model_card`, `build_model_card_delta`): the model, the capture, the
program that processed it, the device, who made it, the placement and the
units, as DTC nodes of the datamodel. The graph also keeps where each field
came from (*from the file* or *said*), the unit of the file's coordinates (on
the model itself, with or without a placement), the raw values the file gave
(the compass heading, the GNSS position) and the date on the capture. If every
component said is *arbitrary*, nothing is measured and no placement is
written: the model is to be placed, as if nothing had been said.

When a placement is written, the answer also says whether EMStudio's Space
will show it, by asking s3Dgraphy's judge: in a room that is not georeferenced
the scale and the levelling must be measured (orientation and position may be
arbitrary, a local frame); in a georeferenced one all four. A placement with
the levelling arbitrary is written, and the answer adds *Not in EMStudio's
Space yet: levelling to be measured.*

Importing the same file again with all four components *arbitrary*, when it
was placed, **withdraws** that placement: s3Dgraphy writes a new placement that
measures nothing — with its four origins, all arbitrary — signed by who imports
and when, and the old one stays in the graph as the model's history (it is
never edited). The model is to be placed again, and {guilabel}`3D models` says
so: *Placement withdrawn on 25 Dec 2026 by Giulia Rossi*, the reason in its
tooltip. *I don't know* withdraws nothing: the placement in force stays, and
the answer says so.

## 3D models: placed, or to be placed

{guilabel}`3D models` shows every model of the room, from a series or from a
scan, with the engine or the app that made it, when, the series it came from and
the units it is for — and its {guilabel}`Identity card`: {guilabel}`Made by`,
{guilabel}`When`, {guilabel}`How`, {guilabel}`Device`, {guilabel}`App`,
{guilabel}`Program`, {guilabel}`Represents`, each line only when it is known,
marked *from the file* or *said* as the graph kept it, and
{guilabel}`The file said` with the unit, the north and the position the file
carried (the unit even when the model has no placement). A model imported
before these marks has its lines without them. A model whose placement was
withdrawn is *To be placed*, with the line of the withdrawal under its four
components.

:::{figure} img/desk-models-identity-cards.png
:alt: Two imported models at the desk, each with its identity card (every line marked from the file or said, and what the file said: the unit, the north) and its four components

Two imported models with their identity cards: a phone's LiDAR scan and a
Metashape model.
:::

:::{figure} img/desk-3d-models.png
:alt: Three models: one placed from control points, one to be placed with only the scale, a LiDAR scan to be placed

Three models of the room, at the desk.
:::

A model sits in the excavation's space through four things, each with where it
came from:

| | |
|---|---|
| Scale, Levelling, Orientation, Position | *from control points* (the markers with coordinates), *from a sensor* (LiDAR, gravity (IMU), compass, GNSS, a measured distance), *to be set*, *origin not stated* |

**Placed** means all four are measured. Otherwise the model is **To be placed**,
and the card says what to do: *Drag it into the 3D space in EMStudio.* In the
picture, the model of the series with three benchmarks is placed; the other
series had only a scale bar; the LiDAR scan has scale and levelling from its
sensors, and orientation and position to be set.

## A file on its way

A room can arrive at a node before the bytes of its files: with a delivery
«the graph only, on a thin line», the photographs and the models follow with
the next full delivery. In that window the room names a file the node does not
have yet, and the node says so — the file is **on its way**, not lost. Where a
thumbnail or a model would be, StratiField shows a waiting sign (a slowly
turning ring, not a broken file) and *On its way from pi-campo*, with, smaller,
*room podere-sette there, travelling since 27 December 2026* (only the first
line when the other node did not name its room). After a few days it says
*travelling for 5 days* in a different tone: the full delivery is not getting
through, and the operator sees it in the node's synchronisation panel. There is
no retry button: the bytes come with the next full delivery, which the node's
policy decides. The next time the page is drawn it asks again; when the bytes
have arrived, the picture is there. A file that is really missing stays what it
was: the box with the file's name, *file missing* in its tooltip.

:::{figure} img/phone-files-on-their-way.png
:width: 300px
:alt: Four photographs and a model: three photographs and the model on their way from pi-campo or pi-isn, one travelling for 5 days, one photograph missing

Files on their way, and one missing.
:::

Under each model: {guilabel}`View full screen` turns it in the browser;
{guilabel}`Download the glb` (or {guilabel}`Download the file` for a format the
page does not draw); {guilabel}`Open in EMStudio (app)` and
{guilabel}`Open in EMStudio (web)`, where it is placed, measured and drawn. How
that is done is EMStudio's manual:
<https://docs.extendedmatrix.org/projects/emstudio-doc/en/1.6/>.

## Withdrawing a model

{guilabel}`withdraw`, on a model, asks first:

:::{figure} img/desk-model-withdraw-ask.png
:alt: Withdraw the model? The series stays, and you can reconstruct it.

*Withdraw the model? The series stays, and you can reconstruct it.*
:::

{guilabel}`Withdraw the model` takes the model out of the room, with its
placement; the series and its shots stay, and the row offers
{guilabel}`Reconstruct` again. A record stays that the model was made and
withdrawn. It is offered to whoever asked for the reconstruction, and to the
room's owner and administrators.
