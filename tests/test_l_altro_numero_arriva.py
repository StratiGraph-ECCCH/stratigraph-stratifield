"""«Altro numero» arriva al nodo e sposta la foto (MICRO l'iPhone sul banco, 22 dic 2026).

Sul banco: la prima foto, legata in via provvisoria a «US Us10», non si è
lasciata spostare né su un numero scritto né su «US1», che E.D. vedeva
nell'elenco. Due rotture, una per parte:

* **nel nodo** l'id dell'unità era `f"US{number}"`: «Us10» → `USUs10`,
  «US1» → `USUS1`, un'unità importata («US_03») mai. La foto tornava «Non trovo
  la US» per un'unità che c'era. Adesso il nodo la trova come la trova la
  scheda (`operazioni._find_unit`), o per l'id che l'elenco gli manda;
* **nella pagina** (`web/photos.js`) il gesto passa da un elenco delle unità
  della stanza, e la consegna dice come è andata (le prove sono in
  `test_la_foto_si_vede_partire.py`).

I nomi delle unità restano come sono scritti (regola del 18 dicembre).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assets import InMemoryAssetStore                      # noqa: E402
from app.contract import GraphDelta, invoke                    # noqa: E402
from app.tools import build_registry                           # noqa: E402
from app.writer import LocalWriter                             # noqa: E402

ORCID = "0000-0002-1825-0097"


@pytest.fixture()
def node(tmp_path):
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    store = InMemoryAssetStore()
    registry = build_registry(writer, store)
    # una US coniata qui (US10) e una importata, col nome come è scritto
    invoke(registry.route("create_su"), {"us": "10"}, ORCID, registry=registry)
    writer.apply(GraphDelta(nodes=[{"id": "u-03", "node_type": "US",
                                    "name": "US_03", "data": {}}], author=ORCID))
    return writer, registry


def _photo(registry, **slots):
    return invoke(registry.route("attach_photo_to_su"),
                  {"photo": b"\xff\xd8jpeg", **slots}, ORCID, registry=registry)


def _edge_from(writer, resource_id):
    section = writer._section(writer._read())
    return next(e["source"] for e in section["edges"] if e["target"] == resource_id)


@pytest.mark.parametrize("detto", ["10", "Us10", "US10", "us 10"])
def test_IL_NUMERO_COME_LO_SI_SCRIVE_trova_la_US_coniata(node, detto):
    writer, registry = node
    result = _photo(registry, us=detto)
    assert result.ok is True, result.message
    assert _edge_from(writer, result.data["resource_id"]) == "US10"


@pytest.mark.parametrize("detto", ["3", "03", "US3", "US_03"])
def test_UN_UNITA_IMPORTATA_si_trova_dal_numero(node, detto):
    writer, registry = node
    result = _photo(registry, us=detto)
    assert result.ok is True, result.message
    assert _edge_from(writer, result.data["resource_id"]) == "u-03"
    #: …e il nome resta com'è scritto
    assert result.message == "Foto allegata a US_03."


def test_L_ID_SCELTO_DALL_ELENCO_vale_piu_del_numero(node):
    writer, registry = node
    result = _photo(registry, us="US_03", node="u-03")
    assert result.ok is True
    assert result.data["unit"] == "u-03"


def test_UN_NUMERO_CHE_NON_C_E_si_dice_e_non_si_crea(node):
    writer, registry = node
    result = _photo(registry, us="Us99")
    assert result.ok is False
    assert "Non trovo la US Us99" in result.message
    assert result.data["reason"] == "unknown-unit"


def test_LA_ROTTA_PORTA_L_ID_DEL_NODO():
    """`POST /v1/photo` accetta `node` e lo passa allo strumento."""
    from app.main import PhotoBody
    assert "node" in PhotoBody.model_fields
