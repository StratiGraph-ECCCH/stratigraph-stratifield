"""Il timbro sul campo (1 dicembre 2026).

Una foto scattata sullo scavo diventa una risorsa del grafo locale, e in quel
momento — senza rete — s3Dgraphy emette il suo timbro DTC, che resta nella
dispensa accanto ai byte. Si lega al nodo (`POST …/objects/{ref}/stamp`) DOPO
che i byte sono saliti, con lo scrivano della persona che ha scattato.

Il nodo qui non c'è: la sua porta è una funzione che risponde gli status che il
nodo vero risponde (`stratigraph-server/app/objects.py`, `post_object_stamp`),
e registra quando è stata chiamata.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("s3dgraphy.stamp", reason="serve s3Dgraphy con il timbro")

from app import timbro                                          # noqa: E402
from app.assets import InMemoryAssetStore, content_id          # noqa: E402
from app.bridge import bridge_for                              # noqa: E402
from app.contract import GraphDelta, ToolRegistry, invoke      # noqa: E402
from app.spool import Spool                                    # noqa: E402
from app.tools import make_attach_photo                        # noqa: E402
from app.writer import LocalWriter, RoomWriter                 # noqa: E402

ORCID = "0000-0002-1825-0097"
CHIUSO = "http://127.0.0.1:9"          # nessuno ascolta: la rete non c'è

FOTO_A = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + bytes(2048) + b"\xff\xd9"
FOTO_B = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + bytes(4096) + b"\xff\xd9"


class StoreSpento(InMemoryAssetStore):
    """Lo store condiviso, che si accende e si spegne. `ordine` è condiviso
    con la porta del nodo finta, per misurare chi è venuto prima."""

    def __init__(self, ordine):
        super().__init__()
        self.giu = True
        self.ordine = ordine

    def put(self, data, media_type):
        if self.giu:
            raise ConnectionError("lo store S3 non risponde")
        self.ordine.append(("byte", content_id(data)))
        return super().put(data, media_type)

    def head(self, ref):
        if self.giu:
            raise ConnectionError("lo store S3 non risponde")
        return super().head(ref)

    def get(self, ref):
        if self.giu:
            raise ConnectionError("lo store S3 non risponde")
        return super().get(ref)


class PortaDelNodo:
    """`POST /v1/rooms/{room}/objects/{ref}/stamp`, con le sue regole."""

    def __init__(self, store, ordine, *, risposte=None):
        self.store = store
        self.ordine = ordine
        self.legati = {}
        self.chiamate = []
        #: status forzati, uno per chiamata, prima delle regole vere
        self.risposte = list(risposte or [])

    def __call__(self, base_url, room, token, *, timeout=10.0):
        def post(ref, stamp):
            self.chiamate.append((base_url, room, token, ref))
            self.ordine.append(("timbro", ref))
            if self.risposte:
                status = self.risposte.pop(0)
                return status, {"detail": f"forzato {status}"}
            if self.store.giu or InMemoryAssetStore.head(self.store, ref) is None:
                return 404, {"detail": "a stamp speaks for an object, so the "
                                       "object comes first"}
            if stamp["self"]["digest"] != ref:
                return 422, {"detail": "wrong object"}
            corpo = json.dumps(stamp, sort_keys=True)
            gia = self.legati.get(ref)
            if gia is not None and gia != corpo:
                return 409, {"detail": f"{ref} already has a stamp"}
            self.legati[ref] = corpo
            return 200, {"bound": gia is None}
        return post


def _unita(local, numero="12"):
    local.apply(GraphDelta(nodes=[{"id": f"US{numero}", "node_type": "US",
                                   "name": f"US {numero}"}],
                           edges=[], process=None, author=ORCID))


def _in_stanza(tmp_path, ordine):
    """Uno scrivano di stanza su un server che non risponde: il campo vero."""
    store = StoreSpento(ordine)
    dispensa = Spool(tmp_path / "dispensa", remote=store)
    local = LocalWriter(str(tmp_path / "scavo.em.json"), study="Scavo")
    writer = RoomWriter(CHIUSO, "stanza", "tok-anna", timeout=1.0,
                        fallback=local, bridge=bridge_for(local.path),
                        spool=dispensa)
    writer.who = "anna"
    _unita(local)
    reg = ToolRegistry()
    reg.register(make_attach_photo(writer, dispensa))
    return writer, dispensa, store, reg


def _scatta(reg, foto, us="12"):
    esito = invoke(reg.get("attach_photo_to_su"),
                   {"us": us, "photo": foto, "filename": f"{len(foto)}.jpg"},
                   ORCID, registry=reg)
    assert esito.ok, esito.message
    return esito


# ═══ 1 · il timbro nasce offline, nella dispensa, accanto ai byte ═══════════

def test_una_foto_ha_il_suo_timbro_nella_dispensa_senza_rete(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)

    esito = _scatta(reg, FOTO_A)

    ref = content_id(FOTO_A)
    assert ordine == []                       # nessuna rete: né byte né timbri
    assert dispensa.waiting() == [ref]        # i byte sono qui
    timbro_qui = dispensa.timbri.stamp(ref)   # e il timbro accanto
    assert timbro_qui is not None
    assert (dispensa.root / "stamps" / f"{ref.split(':')[1]}.stamp.json").is_file()
    voce = dispensa.timbri.where(ref)
    assert voce["state"] == timbro.WAITING
    assert (voce["room"], voce["server"], voce["who"]) == ("stanza", CHIUSO, "anna")
    assert "tok" not in json.dumps(voce)      # il token non va sul disco
    assert esito.data["stamp"] == {"ok": True, "state": "waiting", "ref": ref}
    # il timbro che esce è pulito e valido
    assert not any(k.startswith("_") for k in timbro_qui)
    assert timbro_qui["by"]["operator"]["id"].endswith(ORCID)
    assert timbro_qui["registry"]["room"] == "stanza"


def test_il_timbro_dice_il_digest_di_quella_foto(tmp_path):
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    esito = _scatta(reg, FOTO_A)
    ref = content_id(FOTO_A)
    stamp = dispensa.timbri.stamp(ref)
    assert stamp["self"]["digest"] == ref
    assert stamp["self"]["digest"] != content_id(FOTO_B)
    assert stamp["self"]["resource_id"] == esito.data["resource_id"]


def test_due_foto_dello_stesso_scavo_hanno_due_timbri(tmp_path):
    """Il difetto del nodo fino alla dev113 (il timbro di un fratello dello
    stesso lotto), misurato dal lato di chi li manda."""
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _scatta(reg, FOTO_A)
    _scatta(reg, FOTO_B)
    a, b = content_id(FOTO_A), content_id(FOTO_B)
    sa, sb = dispensa.timbri.stamp(a), dispensa.timbri.stamp(b)
    assert sa != sb
    assert (sa["self"]["digest"], sb["self"]["digest"]) == (a, b)
    assert sa["self"]["resource_id"] != sb["self"]["resource_id"]

    # e salendo, ognuno va al SUO oggetto
    porta = PortaDelNodo(store, ordine)
    store.giu = False
    timbro.post_stamp, vero = porta, timbro.post_stamp
    try:
        writer._cross_the_larder()
    finally:
        timbro.post_stamp = vero
    assert sorted(r for *_, r in porta.chiamate) == sorted([a, b])
    assert json.loads(porta.legati[a])["self"]["digest"] == a
    assert json.loads(porta.legati[b])["self"]["digest"] == b


def test_una_licenza_che_nessuno_ha_dichiarato_non_compare(tmp_path):
    writer, dispensa, store, reg = _in_stanza(tmp_path, [])
    _scatta(reg, FOTO_A)
    stamp = dispensa.timbri.stamp(content_id(FOTO_A))
    assert "declared" not in stamp
    assert "licen" not in json.dumps(stamp).lower()
    # e nessun nome di grafo inventato per la sezione di lavoro
    assert "graph_id" not in stamp.get("registry", {})


def test_timbrare_cio_che_il_grafo_non_conosce_si_dice(tmp_path):
    with pytest.raises(timbro.NotInTheGraph, match="non timbro"):
        timbro.emit_for({}, [], [], "US12.photo.inesistente")


def test_senza_stanza_il_timbro_resta_nella_dispensa_e_non_si_manda(tmp_path):
    ordine = []
    store = StoreSpento(ordine)
    dispensa = Spool(tmp_path / "dispensa", remote=store)
    local = LocalWriter(str(tmp_path / "scavo.em.json"), study="Scavo")
    _unita(local)
    reg = ToolRegistry()
    reg.register(make_attach_photo(local, dispensa))
    _scatta(reg, FOTO_A)
    voce = dispensa.timbri.where(content_id(FOTO_A))
    assert voce["state"] == "local" and voce["room"] is None
    assert len(dispensa.timbri) == 0          # niente da legare: non aspetta


# ═══ 2 · la legatura viene dopo i byte, e un 404 la rimanda ═════════════════

def _con_porta(porta, fn):
    timbro.post_stamp, vero = porta, timbro.post_stamp
    try:
        return fn()
    finally:
        timbro.post_stamp = vero


def test_la_legatura_parte_solo_dopo_che_i_byte_sono_saliti(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _scatta(reg, FOTO_A)
    ref = content_id(FOTO_A)
    porta = PortaDelNodo(store, ordine)

    # lo store è giù: i byte restano, e il timbro non si chiede nemmeno
    _con_porta(porta, writer._cross_the_larder)
    assert porta.chiamate == []
    assert dispensa.waiting() == [ref]

    # lo store torna: prima i byte, poi il timbro
    store.giu = False
    _con_porta(porta, writer._cross_the_larder)
    assert ordine == [("byte", ref), ("timbro", ref)]
    assert porta.chiamate[0][:3] == (CHIUSO, "stanza", "tok-anna")
    assert ref in porta.legati
    # legato: le due righe se ne vanno, come i byte raccolti
    assert dispensa.timbri.stamp(ref) is None
    assert dispensa.timbri.entries() == []


def test_un_404_rimanda_al_giro_dopo_invece_di_perderlo(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _scatta(reg, FOTO_A)
    ref = content_id(FOTO_A)
    store.giu = False
    dispensa.deliver()                        # i byte sono saliti…
    porta = PortaDelNodo(store, ordine, risposte=[404])   # …ma il nodo non li ha

    esito = _con_porta(porta, writer.bind_stamps)
    assert esito["later"] == 1 and esito["bound"] == 0
    voce = dispensa.timbri.where(ref)
    assert voce["state"] == timbro.WAITING and voce["tries"] == 1
    assert dispensa.timbri.stamp(ref) is not None

    esito = _con_porta(porta, writer.bind_stamps)  # il giro dopo
    assert esito["bound"] == 1
    assert dispensa.timbri.entries() == []


def test_un_timbro_non_legato_non_ferma_i_byte_ne_le_parole(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _scatta(reg, FOTO_A)
    store.giu = False
    porta = PortaDelNodo(store, ordine, risposte=[503])
    _con_porta(porta, writer._cross_the_larder)
    assert len(dispensa) == 0                 # i byte sono saliti
    assert not writer._byte_in_attesa()       # il ponte si può attraversare
    assert len(dispensa.timbri) == 1          # il timbro aspetta, da solo


def test_200_bound_false_e_gia_fatto(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _scatta(reg, FOTO_A)
    ref = content_id(FOTO_A)
    store.giu = False
    dispensa.deliver()
    porta = PortaDelNodo(store, ordine)
    porta.legati[ref] = json.dumps(dispensa.timbri.stamp(ref), sort_keys=True)
    esito = _con_porta(porta, writer.bind_stamps)
    assert esito["already"] == 1
    assert dispensa.timbri.entries() == []


# ═══ 3 · un 409 non si ritenta, si dice, e non tocca il timbro locale ═══════

def test_un_409_non_si_ritenta_lo_dice_e_non_tocca_il_timbro(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _scatta(reg, FOTO_A)
    ref = content_id(FOTO_A)
    prima = (dispensa.root / "stamps" / f"{ref.split(':')[1]}.stamp.json").read_bytes()
    store.giu = False
    dispensa.deliver()
    porta = PortaDelNodo(store, ordine)
    porta.legati[ref] = json.dumps({"self": {"digest": ref}, "altro": 1})

    esito = _con_porta(porta, writer.bind_stamps)
    assert esito["conflict"] == 1
    voce = dispensa.timbri.where(ref)
    assert voce["state"] == timbro.CONFLICT
    assert "already has a stamp" in voce["said"]
    assert "un timbro diverso" in dispensa.timbri.last_refusal
    assert dispensa.describe()["stamps"]["conflict"] == 1
    dopo = (dispensa.root / "stamps" / f"{ref.split(':')[1]}.stamp.json").read_bytes()
    assert dopo == prima

    chiamate = len(porta.chiamate)
    _con_porta(porta, writer.bind_stamps)     # il giro dopo: non si ritenta
    assert len(porta.chiamate) == chiamate
    assert len(dispensa.timbri) == 0


def test_un_403_si_dice_e_si_smette_per_quella_stanza(tmp_path):
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _scatta(reg, FOTO_A)
    _scatta(reg, FOTO_B)
    store.giu = False
    dispensa.deliver()
    porta = PortaDelNodo(store, ordine, risposte=[403, 403])
    esito = _con_porta(porta, writer.bind_stamps)
    assert len(porta.chiamate) == 1           # la seconda non si chiede
    assert "non lascia legare" in esito["stopped"]
    assert len(dispensa.timbri) == 2          # restano, il ruolo si può ridare


def test_lo_scrivano_di_un_altro_non_lega_i_miei_timbri(tmp_path):
    """Il token va solo con lo scrivano della persona che ha scattato."""
    ordine = []
    writer, dispensa, store, reg = _in_stanza(tmp_path, ordine)
    _scatta(reg, FOTO_A)
    store.giu = False
    dispensa.deliver()
    marco = RoomWriter(CHIUSO, "stanza", "tok-marco", timeout=1.0,
                       fallback=writer.fallback, spool=dispensa)
    marco.who = "marco"
    porta = PortaDelNodo(store, ordine)
    _con_porta(porta, marco.bind_stamps)
    assert porta.chiamate == []
    _con_porta(porta, writer.bind_stamps)
    assert [c[2] for c in porta.chiamate] == ["tok-anna"]
