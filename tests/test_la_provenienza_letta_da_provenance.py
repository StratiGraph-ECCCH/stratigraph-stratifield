"""La provenienza letta da `provenance` (MICRO 15 dicembre 2026).

Il nodo (stratigraph-server `b1c53d1`, MICRO MCP3b) scrive la provenienza di
un'operazione detta a voce sotto `provenance`, non più sotto `source`: dentro
un'operazione `source` è di un arco, il nodo da cui parte. Due parole per due
cose:

1. StratiField LEGGE `provenance` (`voce.provenance_of`), con un ripiego su un
   `source` che sia un DIZIONARIO (le righe del banco del 18); un `source`
   stringa è l'origine di un arco, sempre, e non è mai provenienza;
2. StratiField MANDA ancora `source`: è l'argomento degli strumenti MCP, e il
   comando, il diario e `app/tools.py` non cambiano nel mandare.
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app import tools, voce                                     # noqa: E402
from test_la_voce_in_due_tempi import (DIGEST, SEGMENTS,       # noqa: E402,F401
                                       _mcp_calls, node)

SAID = {"object": DIGEST, "start": 0.0, "end": 2.3, "transcript_version": "v2",
        "engine": "arc-asr-mock", "path": "rules", "phrase": "A21:en"}


# ── 1 · leggere ─────────────────────────────────────────────────────────────

def test_the_provenance_is_read_from_provenance():
    op = {"op": "add_node", "id": "US105", "via": "mcp", "provenance": SAID}
    assert voce.provenance_of(op) == SAID
    assert voce.PROVENANCE == "provenance"


def test_an_edge_keeps_its_origin_and_carries_the_provenance_beside_it():
    edge = {"op": "add_edge", "id": "US105__is_in_location__B", "source": "US105",
            "target": "B", "edge_type": "is_in_location", "provenance": SAID}
    assert voce.provenance_of(edge) == SAID
    assert edge["source"] == "US105"                 # letta, l'origine resta lì


def test_a_dict_in_source_is_an_old_row_and_still_reads_as_provenance():
    old = {"op": "add_node", "id": "US105", "via": "mcp", "source": SAID}
    assert voce.provenance_of(old) == SAID


def test_provenance_wins_over_a_dict_in_source():
    both = {"op": "add_node", "source": {"object": "sha256:" + "00" * 32},
            "provenance": SAID}
    assert voce.provenance_of(both) == SAID


def test_a_string_source_is_the_origin_of_an_edge_never_a_provenance():
    edge = {"op": "add_edge", "source": "US105", "target": "US106",
            "edge_type": "overlies"}
    assert voce.provenance_of(edge) == {}
    assert voce.provenance_of({"op": "add_node", "id": "US1"}) == {}
    assert voce.provenance_of({}) == {} and voce.provenance_of(None) == {}


def test_reading_does_not_hand_back_the_operations_own_dict():
    op = {"op": "add_node", "provenance": dict(SAID)}
    voce.provenance_of(op)["start"] = 99
    assert op["provenance"]["start"] == 0.0


# ── 2 · mandare: l'argomento resta `source` ─────────────────────────────────

def test_the_command_still_sends_source_and_never_provenance(node):
    voce.propose("Create SU 105", language="en", area="B",
                 source={"object": DIGEST, "start": 0.0, "end": 2.3,
                         "transcript_version": "final", "engine": "arc-asr-mock"})
    voce.propose("SU 105 covers SU 106", language="en",
                 source={"object": DIGEST, "start": 2.8, "end": 5.9,
                         "transcript_version": "final", "engine": "arc-asr-mock"})
    calls = _mcp_calls(node)
    assert [c["name"] for c in calls] == ["create_unit", "add_relation"]
    for c in calls:
        assert c["arguments"]["source"]["object"] == DIGEST
        assert voce.PROVENANCE not in c["arguments"]


def test_the_diary_still_sends_source_and_never_provenance(node):
    voce.propose_diary("In Sector C, we excavated SU 107. The relationship with "
                       "SU 108 still needs checking.", language="en",
                       recording=DIGEST, version="v2", engine="arc-asr-mock",
                       segments=SEGMENTS)
    calls = _mcp_calls(node)
    assert calls
    for c in calls:
        assert c["arguments"]["source"]["transcript_version"] == "v2"
        assert voce.PROVENANCE not in c["arguments"]


def test_tools_py_does_not_write_the_word_provenance_into_what_it_sends():
    # `app/tools.py` manda al nodo le sue operazioni: non conosce la parola, e
    # non deve conoscerla (la scrive il nodo, al timbro).
    text = pathlib.Path(tools.__file__).read_text(encoding="utf-8")
    assert '"provenance"' not in text and "'provenance'" not in text
