"""I modelli 3D in una sezione loro (MICRO la serie vista dall'iPad, 23 dic
2026, punto 3).

La prova con l'iPad: il modello della serie stava fra le «Foto» (Foto · 2), un
riquadro grigio col bottone «ritira». Un modello non è una foto: è un prodotto
derivato della serie. Adesso la stanza lo dice a parte (`choices["models"]`),
etichettato — motore, data, da quale serie, per quali US — e la pagina lo
mostra nella sezione «Modelli 3D». Il ritiro di un modello è venuto dopo, con
la sua strada (`test_ritirare_un_modello.py`).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.contract import GraphDelta   # noqa: E402
from tests.test_field_signature import LOCALES   # noqa: E402
from tests.test_la_serie_per_la_fotogrammetria import (   # noqa: E402,F401
    ORCID, _chiudi, _deposita, _jpeg, _sha, node)

WEB = Path(__file__).resolve().parent.parent / "web"
GLB = "sha256:" + "cd" * 32


def _modello(writer, registry, *, tool=None):
    from s3dgraphy.photogrammetry.delta import ProducedModel, build_photogrammetry_delta
    raw = _jpeg(b"m" * 30)
    _deposita(registry, raw)
    acq = _chiudi(registry, [{"sha256": _sha(raw)}]).data["acquisition_id"]
    fatto = build_photogrammetry_delta(
        input_resources=[], acquisition=acq, subject="US10", author=ORCID,
        at="2026-12-23T17:21:00Z",
        tool=tool if tool is not None else {"name": "NodeODM", "version": "3.5.4"},
        output_model=ProducedModel(checksum=GLB, name="NodeODM model",
                                   media_type="model/gltf-binary"))
    assert fatto.ok, fatto.message
    writer.apply(GraphDelta(nodes=fatto.delta.nodes, edges=fatto.delta.edges,
                            process=fatto.delta.process, author=ORCID))
    return acq, fatto.model_id


def test_IL_MODELLO_NON_E_FRA_LE_FOTO_ma_fra_i_modelli(node):
    from app.writer import choices_of
    writer, registry, _ = node
    acq, model_id = _modello(writer, registry)
    scelte = choices_of(writer._read())
    assert scelte["photos"] == []
    [modello] = scelte["models"]
    assert modello["id"] == model_id
    assert modello["name"] == "NodeODM model"
    assert modello["sha256"] == GLB and modello["url"] == GLB
    assert modello["media_type"] == "model/gltf-binary"
    # etichettato come modello: motore, data, serie, US
    assert modello["engine"] == "NodeODM 3.5.4"
    assert modello["at"] == "2026-12-23T17:21:00Z"
    assert modello["series"] == {"id": acq, "name": "Serie della US 10 e 11"}
    assert modello["units"] == [{"id": "US10", "name": "US 10"}, {"id": "US11", "name": "US 11"}]
    assert modello["by"] == ORCID


def test_un_modello_senza_motore_dichiarato_lo_dice_vuoto(node):
    from app.writer import choices_of
    writer, registry, _ = node
    _modello(writer, registry, tool={})
    [modello] = choices_of(writer._read())["models"]
    assert modello["engine"] == ""


def test_una_stanza_senza_modelli_ha_la_lista_vuota(node):
    from app.writer import choices_of
    writer, _, _ = node
    assert choices_of(writer._read())["models"] == []


def test_LA_PAGINA_HA_LA_SEZIONE_MODELLI_3D_senza_ritira():
    src = (WEB / "scrivania.js").read_text(encoding="utf-8")
    assert "function paintModels(" in src
    body = src[src.index("function paintModels("):]
    body = body[:body.index("\n  }\n") + 4]
    assert 't("models.title")' in body
    # il ritiro di una FOTO non c'è: il modello ha il suo (MICRO «ritirare un
    # modello», 23 dic 2026, `test_ritirare_un_modello.py`)
    assert "askRetract(" not in body
    # i modelli vengono dalla loro lista, non dalle foto
    assert "known.choices.models" in src


def test_le_parole_della_sezione():
    it, en = LOCALES["it"], LOCALES["en"]
    assert it["models.title"] == "Modelli 3D"
    assert en["models.title"] == "3D models"
    for key in ("models.engine", "models.series", "models.units", "models.kind"):
        assert it.get(key) and en.get(key), key
