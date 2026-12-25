# Series, markers and 3D models

StratiField · for whoever photographs units for photogrammetry, places markers
and benchmarks around them, or brings in a LiDAR scan made with a phone. The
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

## A LiDAR scan from a phone

{guilabel}`Import a LiDAR scan`: *The file the scanning app exports (glb, usdz or
ply). It comes in to scale and level; north and position are set in EMStudio,
unless the file states them.* Tick the units it is of
({guilabel}`Which units is it of?`), then {guilabel}`Choose the file`.

:::{figure} img/phone-lidar-import.png
:width: 300px
:alt: Import a LiDAR scan: the note, the units, Choose the file and Cancel

Importing a scan of US 105.
:::

StratiField tells the format from the file's bytes, not from its name. The scan
arrives with the scale from the LiDAR sensor and the levelling from gravity; if
the app wrote a compass heading or a latitude and longitude into the file, they
are taken too.

## 3D models: placed, or to be placed

{guilabel}`3D models` shows every model of the room, from a series or from a
scan, with the engine or the app that made it, when, the series it came from and
the units it is for.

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
