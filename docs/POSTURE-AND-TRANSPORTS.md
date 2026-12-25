# Posture and transports

StratiField · for whoever works on the write path. Two people can make the same
act — save a sheet, link a photo — one sitting at a desk beside the trench, one
standing in it with a phone. The act is the same **list of CRDT operations**; what
differs is the posture of whoever made it, and the road the list takes to the
room.

## The two postures

| | **desk** | **field** |
|---|---|---|
| who | the computer at the edge of the trench, the site hut, the lab | the phone, the tablet |
| the page | {guilabel}`Desk` | {guilabel}`In the field` (phone or tablet by width) |
| with the room | **seated**: a socket held open between one act and the next; present in the roster, beating `still_here` at the cadence the room declares | **in bursts**: one act, one request, nothing held open; not in the roster between acts |
| how it is chosen | declared, never inferred: {guilabel}`I am sitting at this computer` for a person, `EM_STRATIFIELD_SEAT=seated` for the headless node | the default |

A seat is a lease: a person's declaration lasts `EM_STRATIFIELD_SEAT_LEASE`
seconds if the page stops renewing it, so a page that crashes leaves the roster
by itself. `RoomWriter.posture` reads the same thing the page reads
(`room.js::postureOf` on `/health.seated`): `desk` when the session is held,
`field` otherwise.

The page also **declares** its posture on every write, in the header
`X-SG-Posture` (the switch {guilabel}`Desk` | {guilabel}`In the field`, or the
posture of a note when it was queued). When it does not, the transport decides by
the same rule. The posture is written next to the value: the operations of a
description add `data.written_in.description`, the set of postures it was written
from (`["trench"]`, `["desk"]`, `["desk", "trench"]`). That is what the column
*Written* and the filter {guilabel}`To refine at the desk` read
([`app/unita.py`](../app/unita.py)). It is a declaration of the device, as good as
the switch; it is a place, not a time.

## One list, three roads

The list is made once, by the tools and the sheet's recipe
([`app/operazioni.py`](../app/operazioni.py) `plan()`), and none of the roads
changes it. The room applies it with the same s3Dgraphy operation whichever road
it came by.

| road | when | where in the code |
|---|---|---|
| the room's **socket** | seated: one `op` at a time, its `op_result` read before the next. A field-level refusal (`stale`, `idempotent`) comes back in the outcome and does not stop the list; `denied` raises, because it is about the person | `RoomWriter._send_seated` |
| the room's **REST door**, `POST /v1/rooms/{id}/ops` | in bursts, and whenever the socket does not open: the list goes **into the queue** with its timestamps, into the local container (so the node can answer about what it has just written), and then through the door, in batches of the size the door declares | `RoomWriter._send_as_correspondent`, `_post_ops`, `deliver_by_rest` |
| the **local container** | no room, or the node is pointed at none: the node's own em.json, each operation applied with `s3dgraphy.crdt.apply_op_to_section` | `LocalWriter.send` |

If the door does not answer either, the queue waits for the next return, and is
crossed before anything new. A queue that belongs to a room this node has left
stays, and the page says so (*{n} operations still queued for {rooms} rooms this
node has left*).

On the device there is a second queue, older than the node's: what the page could
not hand to the node at all (no network to the node). It stays in the browser,
under the signature of whoever made it, and leaves when the node answers — the
pill *n to deliver* and the {guilabel}`Deliver` tab are that queue. A note signed
by someone else waits for that person to sign in again.

## The photos' road

The bytes of a photo do not travel in the operations. They go to the store first
— through the node's **larder** (`EM_ASSET_SPOOL`) when it has one, which holds
them until the shared store answers — and the operations name them by their
sha256. A photo's **stamp** (how it was born) is bound to the node after its
bytes; until then it waits on the device's shelf ({guilabel}`Stamps`).
