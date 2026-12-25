"""Le porte spente (MICRO del 25 dicembre 2026, decisioni di E.D.).

1 · «Nuova scheda reperti» si accende quando il nodo serve una definizione la
    cui unità è un reperto — letta dalla lista delle schede (`records.family`),
    non dal nome. Resta spenta, con la frase, solo se non ne serve nessuna.

2 · «Nuova area» crea un luogo: un `LocationNodeGroup` col livello del
    vocabolario `em-place-level` e il piano che s3Dgraphy gli dà, sotto un
    padre, `is_in_location`. Un grafo per sito. Operazioni firmate della
    stanza; appare nell'albero, nella mappa e fra i luoghi a cui legare.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app.writer import LocalWriter                             # noqa: E402
from sorgenti import esegui                                    # noqa: E402
from tests.test_la_porta_di_servizio_si_chiude import served   # noqa: E402,F401

ORCID = "0000-0002-1825-0097"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as M
    from app.assets import InMemoryAssetStore
    from app.tools import build_registry

    writer = LocalWriter(str(tmp_path / "scavo.em.json"), study="Ilici")
    monkeypatch.setattr(M, "WRITER", writer)
    monkeypatch.setattr(M, "STORE", InMemoryAssetStore())
    monkeypatch.setattr(M, "REGISTRY", build_registry(writer, M.STORE))
    monkeypatch.setattr(M, "_author", lambda request: ORCID)
    return TestClient(M.app), writer


def _live(writer):
    sec = next(iter(writer._read()["graphs"].values()))
    nodes = {n["id"]: n for n in sec["nodes"]}
    return nodes, sec.get("edges") or []


# ── 1 · la scheda dei reperti ───────────────────────────────────────────────

def test_LA_LISTA_DICE_CHE_COSA_CREA_OGNI_DEFINIZIONE(client):
    c, _ = client
    schede = {s["id"]: s for s in c.get("/v1/schede").json()["schede"]}
    assert schede["em-reperto-campo-2026"]["records"] == {"node_types": ["RSF", "SF"],
                                                          "family": "find"}
    assert schede["iccd-us-2021"]["records"]["family"] == "unit"
    # il sacchetto e il campione non sono reperti, anche se ci stanno accanto
    assert schede["em-sacchetto-campo-2026"]["records"]["family"] == ""
    assert schede["em-campione-2026"]["records"]["family"] == ""


def test_LA_FAMIGLIA_VIENE_DAL_DATAMODEL_NON_DAL_NOME():
    from app.scheda import family_of_classes
    assert family_of_classes(["SpecialFindUnit", "ReusedSpecialFind"]) == "find"
    assert family_of_classes(["StratigraphicUnit", "NegativeStratigraphicUnit"]) == "unit"
    assert family_of_classes(["SpecialFindUnit", "StratigraphicUnit"]) == ""
    assert family_of_classes(["SampleNode"]) == ""
    assert family_of_classes(["NonEsiste"]) == ""
    assert family_of_classes([]) == ""


def test_LA_SCRIVANIA_SCEGLIE_LA_DEFINIZIONE_DEI_REPERTI_SENZA_NOMI():
    got = esegui("""
      import { findDefinition } from "./web/scrivania.js";
      const l = [{ id: "iccd-us-2021", records: { family: "unit" } },
                 { id: "un-altro-reperto", records: { family: "find" }, saveable: false },
                 { id: "ra-di-qualcuno", records: { family: "find" } }];
      console.log(JSON.stringify([findDefinition(l)?.id ?? null,
                                  findDefinition(l.slice(0, 2)), findDefinition([]),
                                  findDefinition([{ id: "vecchia-lista" }])]));""")
    assert got == ["ra-di-qualcuno", None, None, None]


def test_IL_REPERTO_1_NON_SCRIVE_SULLA_US_1(client):
    """Misurato accendendo la porta: la scheda reperti col numero 1, in una
    stanza con la US 1, scriveva l'oggetto sulla US 1 (id coniato `US1`) e
    rispondeva ok. Il reperto è un nodo suo, e si lega alla US 1."""
    c, writer = client
    assert c.post("/v1/scheda/iccd-us-2021", json={"us": "1", "values": {"descrizione": "strato"},
                                                   "create": True, "lang": "it"}).json()["ok"]
    r = c.post("/v1/scheda/em-reperto-campo-2026",
               json={"us": "1", "values": {"numero": "1", "natura": "mobile", "unita": ["1"],
                                           "dal_sacchetto": "P012", "oggetto": "orlo"},
                     "create": True, "lang": "it"}).json()
    assert r["ok"], r
    nodes, edges = _live(writer)
    sf = nodes[r["data"]["node_id"]]
    assert sf["id"] != "US1" and sf["node_type"] == "SF"
    assert nodes["US1"]["node_type"] == "US"
    archi = {(e["source"], e["edge_type"], e["target"]) for e in edges}
    assert (sf["id"], "is_part_of", "US1") in archi
    [bag] = [n for n in nodes.values() if n["node_type"] == "finds_bag"]
    assert (sf["id"], "taken_out_of", bag["id"]) in archi
    assert (bag["id"], "collected_from", "US1") in archi
    # e si rilegge ciascuna con la sua scheda, per numero
    us1 = c.get("/v1/scheda/iccd-us-2021/unita?us=1&lang=it")
    sf1 = c.get("/v1/scheda/em-reperto-campo-2026/unita?us=1&lang=it")
    assert us1.json()["node_id"] == "US1", us1.json()
    assert sf1.json()["node_id"] == sf["id"], sf1.json()


# ── 2 · i luoghi ────────────────────────────────────────────────────────────

def test_I_LIVELLI_VENGONO_DAL_VOCABOLARIO_E_IL_PIANO_DA_S3DGRAPHY():
    from app.luoghi import levels
    got = {x["level"]: x["kind"] for x in levels()}
    assert got == {"sito": "toponym", "area": "study", "settore": "study",
                   "saggio": "study", "quadrato": "study", "ambiente": "functional"}
    assert [x["level"] for x in levels()][0] == "sito"
    lv = {x["level"]: x for x in levels()}
    assert lv["saggio"]["labels"] == {"en": "trench", "it": "saggio"}
    assert lv["saggio"]["uri"] == "https://w3id.org/extendedmatrix/vocab/place-level/saggio"


def test_UN_LUOGO_SI_CREA_DENTRO_IL_SITO_FIRMATO_E_COL_NOME_COME_SCRITTO(client):
    c, writer = client
    letto = c.get("/v1/room/places").json()
    assert letto["can_create"] is True and letto["places"] == []
    assert {x["level"] for x in letto["levels"]} >= {"sito", "area", "saggio"}

    sito = c.post("/v1/room/places", json={"name": "Ilici", "level": "sito"}).json()
    assert sito["ok"], sito
    area = c.post("/v1/room/places", json={"name": "Area 3 nord  ", "level": "area",
                                           "parent": sito["data"]["place"]["id"]}).json()
    assert area["ok"], area
    saggio = c.post("/v1/room/places", json={"name": "Saggio II", "level": "saggio",
                                             "parent": area["data"]["place"]["id"]}).json()
    assert saggio["ok"], saggio

    nodes, edges = _live(writer)
    a = nodes[area["data"]["place"]["id"]]
    assert a["node_type"] == "LocationNodeGroup"
    assert a["name"] == "Area 3 nord"                 # spazi dentro sì, in fondo no
    assert a["data"]["kind"] == "study" and a["data"]["level"] == "area"
    s = nodes[sito["data"]["place"]["id"]]
    assert s["data"]["kind"] == "toponym" and s["data"]["level"] == "sito"
    from s3dgraphy import hdto
    assert s["id"] == hdto.site_place_id("Ilici")     # lo stesso nodo del proiettore
    archi = {(e["source"], e["edge_type"], e["target"]) for e in edges}
    assert (a["id"], "is_in_location", s["id"]) in archi
    assert (saggio["data"]["place"]["id"], "is_in_location", a["id"]) in archi
    # firmato, e con il suo verbale
    assert a["data"].get("created_by") == ORCID or a.get("author") == ORCID or \
        any(n.get("name") == "create_place" and n["data"]["created_by"] == ORCID
            for n in nodes.values())
    d7 = [n for n in nodes.values() if n.get("name") == "create_place"]
    assert len(d7) == 3 and all(n["data"]["created_by"] == ORCID for n in d7)

    # l'albero di «Scavo» lo legge subito
    tree = {p["name"]: p for p in c.get("/v1/room/places").json()["places"]}
    assert tree["Saggio II"]["parent"] == tree["Area 3 nord"]["id"]
    assert tree["Area 3 nord"]["parent"] == tree["Ilici"]["id"]


def test_UN_GRAFO_PER_SITO(client):
    c, _ = client
    nessun_padre = c.post("/v1/room/places", json={"name": "Area 1", "level": "area"}).json()
    assert not nessun_padre["ok"] and "dentro un altro luogo" in nessun_padre["message"]
    assert c.post("/v1/room/places", json={"name": "Ilici", "level": "sito"}).json()["ok"]
    secondo = c.post("/v1/room/places", json={"name": "Elche", "level": "sito"}).json()
    assert not secondo["ok"] and "un grafo per sito" in secondo["message"]
    fuori = c.post("/v1/room/places", json={"name": "X", "level": "regione"}).json()
    assert not fuori["ok"] and "livello" in fuori["message"]
    vuoto = c.post("/v1/room/places", json={"name": "   ", "level": "sito"}).json()
    assert not vuoto["ok"]


def test_LO_STESSO_LUOGO_DUE_VOLTE_SI_DICE(client):
    c, _ = client
    sito = c.post("/v1/room/places", json={"name": "Ilici", "level": "sito"}).json()
    pid = sito["data"]["place"]["id"]
    assert c.post("/v1/room/places", json={"name": "Area 1", "level": "area",
                                           "parent": pid}).json()["ok"]
    di_nuovo = c.post("/v1/room/places", json={"name": "Area 1", "level": "area",
                                               "parent": pid}).json()
    assert not di_nuovo["ok"] and "c'è già" in di_nuovo["message"]


def test_IL_LUOGO_CREATO_E_QUELLO_CHE_LA_SCHEDA_US_RITROVA(client):
    """Fra i luoghi a cui legare le unità: una scheda US che nomina l'area
    non ne fa un'altra, si lega a quella creata da «Nuova area»."""
    c, writer = client
    sito = c.post("/v1/room/places", json={"name": "Ilici", "level": "sito"}).json()
    area = c.post("/v1/room/places", json={"name": "3000", "level": "area",
                                           "parent": sito["data"]["place"]["id"]}).json()
    salvata = c.post("/v1/scheda/iccd-us-2021",
                     json={"us": "3014", "values": {"area": "3000", "descrizione": "x"},
                           "create": True, "lang": "it"}).json()
    assert salvata["ok"], salvata
    nodes, edges = _live(writer)
    aree = [n for n in nodes.values() if n["node_type"] == "LocationNodeGroup"
            and n["name"] == "3000"]
    assert [n["id"] for n in aree] == [area["data"]["place"]["id"]]
    assert any(e["edge_type"] == "is_in_location" and e["target"] == aree[0]["id"]
               and nodes[e["source"]]["node_type"] == "US" for e in edges)


def test_E_SULLA_MAPPA_SENZA_GEOMETRIA(client):
    c, writer = client
    c.post("/v1/room/places", json={"name": "Ilici", "level": "sito"})
    from app.mappa import map_of
    places = map_of(writer._read())["places"]
    assert [(p["name"], p["level"], p["has_footprint"]) for p in places] == [
        ("Ilici", "sito", False)]


def test_IL_PADRE_PROPOSTO_E_IL_LIVELLO_PROPOSTO():
    got = esegui("""
      import { defaultLevel, placeParents } from "./web/scrivania.js";
      const L = [{ level: "sito" }, { level: "area" }, { level: "saggio" }];
      const P = [{ id: "a10", name: "Area 10", level: "area", parent: "s" },
                 { id: "s", name: "Ilici", level: "sito", parent: null },
                 { id: "a2", name: "Area 2", level: "area", parent: "s" },
                 { id: "t", name: "Saggio I", level: "saggio", parent: "a2" }];
      console.log(JSON.stringify([defaultLevel([], L), defaultLevel(P, L),
        placeParents(P).map((p) => [p.name, p.depth])]));""")
    assert got == ["sito", "area", [["Ilici", 0], ["Area 2", 1], ["Saggio I", 2],
                                    ["Area 10", 1]]]


# ── nella pagina ────────────────────────────────────────────────────────────

def test_NELLA_PAGINA_LE_DUE_PORTE_SONO_ACCESE(served):     # noqa: F811
    from playwright.sync_api import sync_playwright
    from test_la_cache_e_sempre_fresca import _chrome, _until
    from test_la_porta_di_servizio_si_chiude import fake_jwt

    luoghi = [{"id": "s", "name": "Ilici", "level": "sito", "kind": "toponym",
               "parent": None, "units": 0}]
    from app.luoghi import levels
    mandati = []

    def places(route):
        if route.request.method == "POST":
            body = json.loads(route.request.post_data or "{}")
            mandati.append(body)
            luoghi.append({"id": "n1", "name": body["name"], "level": body["level"],
                           "kind": "study", "parent": body["parent"] or None, "units": 0})
            route.fulfill(status=200, content_type="application/json", body=json.dumps(
                {"ok": True, "message": f"«{body['name']}» è nello scavo.", "tool": "create_place",
                 "data": {"place": luoghi[-1]}}))
            return
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"places": luoghi, "room": None, "levels": levels(), "can_create": True}))

    with sync_playwright() as p:
        browser = _chrome(p)
        context = browser.new_context(service_workers="block",
                                      viewport={"width": 1366, "height": 900})
        page = context.new_page()
        page.route("**/v1/room/units", lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({"units": []})))
        page.route("**/v1/room/places", places)
        page.goto(served + "?token=" + fake_jwt(ORCID) + "#materiali")
        _until(page, "() => Boolean(window.SG && window.SG.signed)")
        btn = '#desk-strip-sec button[data-act="act.new_find"]'
        _until(page, f"() => Boolean(document.querySelector('{btn}'))", timeout=10)
        _until(page, "() => (JSON.parse(localStorage.getItem('stratifield:schede.v1')"
                     " || '{}').schede || []).length > 0", timeout=10)
        page.evaluate("() => window.dispatchEvent(new HashChangeEvent('hashchange'))")
        _until(page, f"() => !document.querySelector('{btn}').disabled", timeout=10)
        page.click(btn)
        _until(page, "() => location.hash.includes('scheda=em-reperto-campo-2026')", timeout=10)

        page.goto(served + "#scavo")
        area = '#desk-strip-sec button[data-act="act.new_area"]'
        _until(page, f"() => Boolean(document.querySelector('{area}'))", timeout=10)
        assert not page.is_disabled(area)
        page.click(area)
        _until(page, "() => Boolean(document.querySelector('#place-form'))", timeout=10)
        assert page.input_value("#place-level") == "area"          # il sito c'è già
        assert page.input_value("#place-parent") == "s"
        page.fill("#place-name", "Saggio II")
        page.select_option("#place-level", "saggio")
        page.click("#place-create")
        _until(page, "() => !document.querySelector('#place-form')", timeout=10)
        _until(page, "() => Boolean(document.querySelector('#excavation [data-place=\"n1\"]'))",
               timeout=10)
        browser.close()
    assert mandati == [{"name": "Saggio II", "level": "saggio", "parent": "s"}]
