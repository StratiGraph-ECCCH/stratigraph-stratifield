# StratiField

StratiField is the field assistant of the StratiGraph ecosystem: it records
stratigraphic units, photographs and observations from a trench, by voice or by
hand, and writes them into a room of a node — signed with the ORCID of whoever
spoke. It keeps working when the node is out of reach, and it runs on the node
that travels with the team.

This manual has two parts, like the server's: one for whoever works with it on
the excavation, one for whoever builds it or installs it.

## Working in the field

You prepare the node that goes to the excavation and look after it; you record
in the trench with a phone; you finish the work at a desk. How a room looks from
inside — signing in, sharing, roles — is the same on a field node as on any
other, and is told once, in
[Working in a room](https://github.com/StratiGraph-ECCCH/stratigraph-server/blob/main/docs/ROOM-GUIDE.md)
in the server's manual.

```{toctree}
:maxdepth: 2
:caption: Working in the field

FIELD-NODE
VOICE
TRENCH-DAY
AT-THE-DESK
SERIES-AND-MODELS
LANGUAGES
```

**Not written yet:** the diary from the trench to the desk with pictures (its
steps are in [The voice in two times](VOICE.md#the-diary), without screenshots);
the room's conversation and the list of who is present, beyond a paragraph each;
what changes for a person whose role in the room is *reader*.

## Building and running StratiField

You change StratiField's code, add a tool to it, or install it on a node.

```{toctree}
:maxdepth: 2
:caption: Building and running StratiField

TOOL-CONTRACT
RUNNING
HEARING-AND-INTERPRETING
POSTURE-AND-TRANSPORTS
VENDORED-COPIES
DATAMODEL-CHAIN
IMAGE
```

How a node is switched on — StratiField is one of its services — is
[Running a node](https://github.com/StratiGraph-ECCCH/stratigraph-server/blob/main/docs/DEPLOYMENT.md)
in the server's manual.

**Not written yet:** a reference of StratiField's own HTTP routes (`/v1/...`);
today they are read in `app/main.py` and, for the voice, in the table of
[The voice in two times](VOICE.md#where-what-was-said-goes).
