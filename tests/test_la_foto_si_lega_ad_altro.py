"""La foto si lega anche ad altro oltre alle unità (MICRO 23 dic 2026, punto 1).

E.D., 22 dicembre 2026: la foto si deve poter collegare anche a ciò che non è
un'unità stratigrafica. CHI può riceverla lo dice il datamodel di s3Dgraphy —
le sorgenti di `has_linked_resource` e la gerarchia delle classi — e non una
lista scritta qui (`app/foto.py`). Misurato su dev231: reperti, documenti,
luoghi, unità di paesaggio sì; il campione no (nessun arco: proposta nel
referto, non un arco aggiunto qui).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sorgenti                                                # noqa: E402
from app.assets import InMemoryAssetStore                      # noqa: E402
from app.contract import GraphDelta, invoke                    # noqa: E402
from app.tools import build_registry                           # noqa: E402
from app.writer import LocalWriter, choices_of                 # noqa: E402

ORCID = "0000-0002-1825-0097"

STANZA = [
    {"id": "US10", "node_type": "US", "name": "US 10", "data": {}},
    {"id": "sf-1", "node_type": "SF", "name": "SF01 — vaso", "data": {}},
    {"id": "doc-1", "node_type": "document", "name": "Pianta 3", "data": {}},
    {"id": "loc-b", "node_type": "LocationNodeGroup", "name": "Saggio B",
     "data": {"level": "saggio"}},
    {"id": "ut-4", "node_type": "UT", "name": "UT 4", "data": {}},
    {"id": "smp-1", "node_type": "sample", "name": "C1", "data": {}},
    {"id": "prop-1", "node_type": "property", "name": "colore", "data": {}},
    {"id": "ep-1", "node_type": "EpochNode", "name": "Età del Ferro", "data": {}},
    {"id": "via", "node_type": "document", "name": "Tolto",
     "data": {"removed": True}},
]


@pytest.fixture()
def node(tmp_path):
    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Saggio B")
    writer.apply(GraphDelta(nodes=[dict(n) for n in STANZA], author=ORCID))
    return writer, build_registry(writer, InMemoryAssetStore())


def test_I_BERSAGLI_LI_DICE_IL_DATAMODEL(node):
    from app.foto import edge_for
    writer, _ = node
    gruppi = {t["id"]: t["group"] for t in choices_of(writer._read())["targets"]}
    assert gruppi == {"US10": "unit", "sf-1": "find", "doc-1": "document",
                      "loc-b": "place", "ut-4": "landscape"}
    #: il nome come è scritto (la testa prima di « — »)
    nomi = {t["id"]: t["name"] for t in choices_of(writer._read())["targets"]}
    assert nomi["sf-1"] == "SF01"
    #: il campione: il datamodel non gli lega una risorsa
    assert edge_for({"node_type": "sample"}) is None
    assert edge_for({"node_type": "document"}) == "has_linked_resource"


def test_LE_SORGENTI_SONO_QUELLE_DI_s3Dgraphy():
    """Se il datamodel non ammette più un tipo, il pannello lo perde."""
    import s3dgraphy
    from app.foto import _model
    base = Path(s3dgraphy.__file__).parent / "JSON_config"
    con = json.loads((base / "s3Dgraphy_connections_datamodel.json").read_text())
    assert _model()["sources"] == set(
        con["edge_types"]["has_linked_resource"]["allowed_connections"]["source"])


@pytest.mark.parametrize("dove, nome", [("doc-1", "Pianta 3"), ("loc-b", "Saggio B"),
                                        ("sf-1", "SF01"), ("ut-4", "UT 4")])
def test_LA_FOTO_SI_LEGA_A_UN_DOCUMENTO_A_UN_LUOGO_A_UN_REPERTO(node, dove, nome):
    writer, registry = node
    esito = invoke(registry.route("attach_photo_to_su"),
                   {"photo": b"\xff\xd8jpeg", "us": nome, "node": dove},
                   ORCID, registry=registry)
    assert esito.ok is True, esito.message
    assert esito.message == f"Foto allegata a {nome}."
    archi = [e for e in writer.section()["edges"]
             if e["target"] == esito.data["resource_id"]]
    assert [(e["source"], e["edge_type"]) for e in archi] == [(dove, "has_linked_resource")]
    #: …e la sezione Foto sa dire a che cosa è legata
    foto = choices_of(writer._read())["photos"]
    assert foto[0]["unit"] == dove and foto[0]["unit_name"] == nome


def test_UN_NODO_CHE_NON_RICEVE_UNA_FOTO_SI_DICE(node):
    writer, registry = node
    prima = len(writer.section()["nodes"])
    esito = invoke(registry.route("attach_photo_to_su"),
                   {"photo": b"\xff\xd8jpeg", "us": "C1", "node": "smp-1"},
                   ORCID, registry=registry)
    assert esito.ok is False
    assert "non riceve una foto" in esito.message
    assert len(writer.section()["nodes"]) == prima


needs_node = pytest.mark.skipif(not sorgenti.HA_NODE, reason="niente node")


@needs_node
def test_IL_PANNELLO_RAGGRUPPA_PER_TIPO():
    detto = sorgenti.esegui("""
globalThis.indexedDB = {};
const m = await import("./web/photos.js");
const conAltro = m.targetChoices([{ id: "US10", name: "US 10" }], [
  { id: "loc-b", name: "Saggio B", group: "place" },
  { id: "US10", name: "US 10", group: "unit" },
  { id: "doc-1", name: "Pianta 3", group: "document" },
  { id: "sf-1", name: "SF01 — vaso", group: "find" }]);
const soloUnita = m.targetChoices([{ id: "u-03", name: "US_03 — strato" }], []);
console.log(JSON.stringify({ conAltro, soloUnita }));
""")
    assert [g["group"] for g in detto["conAltro"]] == ["unit", "find", "document", "place"]
    assert detto["conAltro"][1]["items"] == [{"id": "sf-1", "label": "SF01"}]
    assert detto["soloUnita"] == [{"group": "unit",
                                   "items": [{"id": "u-03", "label": "US_03"}]}]


def test_LA_PAGINA_HA_LE_PAROLE_DEI_GRUPPI():
    pagina = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text()
    for chiave in ("photos.group.unit", "photos.group.find", "photos.group.document",
                   "photos.group.place", "photos.group.landscape", "photos.ask.what",
                   "photos.ask.target"):
        assert pagina.count(f'"{chiave}"') >= 2, chiave
    sorgente = (Path(__file__).resolve().parent.parent / "web" / "photos.js").read_text()
    assert "optgroup" in sorgente
