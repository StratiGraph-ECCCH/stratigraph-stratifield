"""Il ritiro di una foto: i byte li toglie il server (MICRO 23 dic 2026).

Una fotografia è indirizzata dal suo contenuto: la stessa foto mandata in due
stanze dello stesso nodo è un solo oggetto, e StratiField vede una stanza sola.
Contare le stanze lo può fare solo il nodo (stratigraph-server c83e67b,
`DELETE /v1/rooms/{id}/asset/{ref}`): perciò, dopo i due atti e il D7
`retract_photo`, il ritiro chiede a lui, con la firma di chi ritira, e il D7
registra la risposta — `bytes: removed`, o `bytes: kept` con le stanze.

Il server qui è finto e risponde come quello vero: 200 `withdrawn: true`, 200
`withdrawn: false`, 409 con le stanze nella frase.
"""

from __future__ import annotations

import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assets import DirectoryAssetStore, InMemoryAssetStore  # noqa: E402
from app.contract import GraphDelta, invoke                     # noqa: E402
from app.tools import build_registry                            # noqa: E402
from app.writer import LocalWriter, RoomWriter                  # noqa: E402

ORCID = "0000-0002-1825-0097"
TOKEN = "il-token-di-chi-ritira"
FOTO = b"\xff\xd8una foto mandata per errore\xff\xd9"

#: il 409 com'è scritto nel server (`withdraw_asset`, app/main.py)
DETTO_409 = ("these bytes are still named and stay where they are. "
             "Rooms: podere-sette-2026, saggio-b. A photograph is named by its "
             "content, so withdrawing it here would take it from every record "
             "that points at it: detach it there first — that is a change to a "
             "graph, reversible, and it does not touch the bytes.")


class ServerFinto:
    """Il `DELETE /v1/rooms/{id}/asset/{ref}` del nodo, e nient'altro."""

    def __init__(self, status: int, body: dict):
        self.status, self.body = status, body
        self.chiamate: list = []

    def __enter__(self):
        finto = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_DELETE(self):                               # noqa: N802
                finto.chiamate.append({"path": self.path,
                                       "auth": self.headers.get("Authorization")})
                raw = json.dumps(finto.body).encode()
                self.send_response(finto.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):                      # noqa: A003
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


class StanzaSulBanco(LocalWriter):
    """Una stanza con il suo grafo su disco e la PORTA DEI BYTE di una vera
    `RoomWriter` verso il server finto: il grafo non è la cosa misurata qui."""

    def __init__(self, path: str, porta: RoomWriter):
        super().__init__(path, study="Podere Sette")
        self.porta = porta
        self.nominata_al_momento_della_domanda: list = []

    def withdraw_asset(self, ref: str):
        from app.foto import references
        #: quando il server viene chiesto, la stanza deve aver già staccato
        self.nominata_al_momento_della_domanda = references(self.section(), ref)
        return self.porta.withdraw_asset(ref)


def _stanza(tmp_path, server):
    porta = RoomWriter(server.url, "scavo", TOKEN, timeout=2.0)
    stanza = StanzaSulBanco(str(tmp_path / "stanza.em.json"), porta)
    store = InMemoryAssetStore()
    registry = build_registry(stanza, store)
    stanza.apply(GraphDelta(nodes=[{"id": "US10", "node_type": "US", "name": "US 10",
                                    "data": {}}], author=ORCID))
    mandata = invoke(registry.route("attach_photo_to_su"),
                     {"photo": FOTO, "us": "US10", "node": "US10"}, ORCID,
                     registry=registry)
    assert mandata.ok, mandata.message
    return stanza, store, registry, mandata.data["sha256"]


def _ritira(registry, ref):
    return invoke(registry.get("retract_photo"), {"sha256": ref}, ORCID,
                  registry=registry)


def _d7(stanza, record_id):
    from s3dgraphy.crdt import is_removed
    return next(n for n in stanza.section()["nodes"]
                if n["id"] == record_id and not is_removed(n))


# ── 1 · 200: il server li ha messi nel cestino ──────────────────────────────

def test_200_IL_SERVER_LI_TOGLIE_e_il_D7_dice_removed(tmp_path):
    risposta = {"ref": "", "withdrawn": True, "still_cited_by": [],
                "purge_after": "2027-01-22T10:00:00+00:00", "uploaded_by": [ORCID]}
    with ServerFinto(200, risposta) as server:
        stanza, store, registry, ref = _stanza(tmp_path, server)
        esito = _ritira(registry, ref)
    assert esito.ok, esito.message
    #: UNA domanda, alla rotta della stanza, con la firma di chi ritira
    assert server.chiamate == [{"path": f"/v1/rooms/scavo/asset/{ref}",
                                "auth": f"Bearer {TOKEN}"}]
    #: …e la stanza aveva già staccato: il server conta, il client non anticipa
    assert stanza.nominata_al_momento_della_domanda == []
    assert esito.data["bytes"] == "removed"
    assert esito.message == ("Foto ritirata: è uscita da questa stanza. Il file è nel "
                             "cestino del nodo, e si riprende fino al 2027-01-22.")
    #: questo nodo non tocca i byte da sé: li ha tolti il server
    assert store.get(ref) is not None
    fatto = _d7(stanza, esito.data["record"])["data"]["retracted"]
    assert fatto["bytes"] == "removed" and fatto["sha256"] == ref
    assert fatto["purge_after"].startswith("2027-01-22")
    assert fatto["by"] == ORCID and fatto["resources"] == esito.data["resources"]


# ── 2 · 200 withdrawn: false — un'altra notizia, non un errore ──────────────

def test_200_WITHDRAWN_FALSE_i_byte_non_c_erano_piu(tmp_path):
    with ServerFinto(200, {"withdrawn": False, "uploaded_by": []}) as server:
        stanza, store, registry, ref = _stanza(tmp_path, server)
        esito = _ritira(registry, ref)
    assert esito.ok, esito.message
    assert len(server.chiamate) == 1
    assert esito.data["bytes"] == "removed" and esito.data["already"] is True
    assert esito.message == ("Foto ritirata: è uscita da questa stanza. Il file non "
                             "era più sul nodo.")
    fatto = _d7(stanza, esito.data["record"])["data"]["retracted"]
    assert fatto["bytes"] == "removed" and fatto["already"] is True


# ── 3 · 409: altre stanze lo usano — si dice in forma affermativa ───────────

def test_409_LE_ALTRE_STANZE_tengono_il_file_e_lo_schermo_lo_dice(tmp_path):
    with ServerFinto(409, {"detail": DETTO_409}) as server:
        stanza, store, registry, ref = _stanza(tmp_path, server)
        esito = _ritira(registry, ref)
    #: il ritiro dalla stanza È riuscito: un 409 sui byte non lo disfa
    assert esito.ok, esito.message
    assert esito.message == ("Foto ritirata: è uscita da questa stanza. Il file resta "
                             "perché lo usano anche «podere-sette-2026», «saggio-b».")
    assert esito.data["bytes"] == "kept"
    assert esito.data["rooms"] == ["podere-sette-2026", "saggio-b"]
    fatto = _d7(stanza, esito.data["record"])["data"]["retracted"]
    assert fatto["bytes"] == "kept"
    assert fatto["rooms"] == ["podere-sette-2026", "saggio-b"]
    assert fatto["corpus"] is False
    #: la risorsa è comunque uscita dalla stanza
    from app.writer import choices_of
    assert choices_of(stanza._read())["photos"] == []


def test_409_COL_CORPUS_RESIDENTE():
    from app.foto import bytes_from_node
    detto = bytes_from_node({"status": 409, "detail": (
        "these bytes are still named and stay where they are. Rooms: —. And the "
        "resident corpus documents them. A photograph is named by its content…")})
    assert detto["bytes"] == "kept" and detto["rooms"] == [] and detto["corpus"]
    assert detto["sentence"] == "Il file resta perché lo usano anche il corpus residente."


def test_IL_NODO_CHE_NON_RISPONDE_tiene_i_byte_e_lo_dice(tmp_path):
    with ServerFinto(200, {}) as server:
        stanza, store, registry, ref = _stanza(tmp_path, server)
    #: il server è spento: la porta non risponde
    esito = _ritira(registry, ref)
    assert esito.ok, esito.message
    assert esito.data["bytes"] == "kept"
    assert "il nodo non ha risposto" in esito.message
    assert _d7(stanza, esito.data["record"])["data"]["retracted"]["bytes"] == "kept"


# ── 4 · il conteggio locale non c'è più; il contenitore locale resta com'è ──

def test_IL_CONTEGGIO_LOCALE_NON_C_E_PIU():
    import app.foto as foto
    import app.main as main
    assert not hasattr(foto, "ELSEWHERE")
    assert not hasattr(main, "_bytes_elsewhere")


def test_NEL_CONTENITORE_LOCALE_i_byte_escono_dallo_store_del_nodo(tmp_path):
    locale = LocalWriter(str(tmp_path / "locale.em.json"), study="Nodo")
    store = InMemoryAssetStore()
    registry = build_registry(locale, store)
    locale.apply(GraphDelta(nodes=[{"id": "US10", "node_type": "US", "name": "US 10",
                                    "data": {}}], author=ORCID))
    ref = invoke(registry.route("attach_photo_to_su"),
                 {"photo": FOTO, "us": "US10", "node": "US10"}, ORCID,
                 registry=registry).data["sha256"]
    esito = _ritira(registry, ref)
    assert esito.ok and esito.data["bytes"] == "removed"
    assert esito.data["store"] == {"ref": ref, "removed": True}
    assert store.get(ref) is None


def test_DELETE_HA_LA_FORMA_DEL_SERVER(tmp_path):
    """`{ref, removed}`, come nel modulo del server: mai un `bool`."""
    for store in (InMemoryAssetStore(), DirectoryAssetStore(tmp_path / "d")):
        ref = store.put(b"abc", "image/jpeg")["ref"]
        assert store.delete(ref) == {"ref": ref, "removed": True}
        assert store.delete(ref) == {"ref": ref, "removed": False}


@pytest.mark.parametrize("status,body", [(403, {"detail": "this photograph was sent "
                                                           "by somebody else"})])
def test_UN_RIFIUTO_DEL_SERVER_si_legge_con_la_sua_frase(tmp_path, status, body):
    with ServerFinto(status, body) as server:
        stanza, store, registry, ref = _stanza(tmp_path, server)
        esito = _ritira(registry, ref)
    assert esito.ok and esito.data["bytes"] == "kept"
    assert "sent by somebody else" in esito.message
