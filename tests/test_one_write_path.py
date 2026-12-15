"""Una sola via di scrittura verso il grafo, e questo è il test che la tiene.

`§0` del prompt di stanotte: *«La scheda NON scrive nella stanza per conto suo.
Passa dagli stessi tool e dallo stesso `writer`. Se ti accorgi di aprire una
seconda via di scrittura verso il grafo, sei nel file sbagliato.»*

Un test e non un grep nel referto, perché un grep dimostra oggi e un test
dimostra anche domani. È lo stesso argomento che `contract.py` fa per la forma
del contratto: *«due contratti che oggi vanno d'accordo e divergono al primo
rifiuto che qualcuno aggiunge a uno dei due.»*
"""

from __future__ import annotations

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

APP = pathlib.Path(__file__).resolve().parent.parent / "app"

#: I moduli che PARLANO A QUALCUNO, e con chi. Dichiarato qui, così un modulo
#: nuovo che apre un socket fa fallire questo test finché qualcuno non scrive
#: in questa tabella con chi sta parlando — che è la conversazione che si vuole
#: avere, invece di scoprirlo dopo.
ALLOWED = {
    # 2026-10-05 · un verbo in più, dichiarato: `RoomWriter.conversation()`
    # CHIEDE alla stanza cosa ci si è detti. È una lettura, non una via al
    # grafo, e sta qui per la ragione per cui questa tabella esiste: scritta la
    # prima volta in `main.py`, il cancello è scattato — una `urlopen` nella
    # porta d'ingresso avrebbe fatto del front-end un secondo interlocutore
    # della stanza, con un token in mano.
    "writer.py": "la STANZA (scrive sul socket, e le chiede la conversazione) "
                 "e il contenitore locale — l'unica via al grafo",
    # 2026-09-26 · IL CANCELLO È SCATTATO, e la conversazione che voleva avere è
    # questa: `session.py` NON è una seconda via di scrittura. È il socket che
    # `writer.py` usava già, estratto e **tenuto aperto** invece di essere aperto
    # e chiuso a ogni consegna.
    #
    # Il motivo dell'estrazione è l'invariante di progetto: StratiField SIEDE al
    # tavolo della stanza, non è un corrispondente che imbuca lettere. Fino a
    # stanotte `_send_ops` faceva `with connect(...)` — apre, entra, manda,
    # chiude — e fra una consegna e l'altra nessuno nella stanza sapeva che
    # esistesse. Il difetto di persistenza del relay è la stessa cosa vista
    # dall'altro lato: il client che avrebbe dovuto chiedere `request_save` se
    # n'era già andato.
    #
    # Le operazioni CRDT continuano a partire da `writer.py` e da nessun altro
    # posto — lo tiene il test qui sotto, che guarda i verbi e non i socket.
    "session.py": "la STANZA, tenuta aperta: il socket di writer.py, seduto",
    "intent.py": "il modello di intento sul nodo (/chat/completions)",
    # 2026-10-02 · aggiunto lo SCAMBIO (RFC 8693): il nodo chiede al realm un
    # token per la stanza a nome di chi ha firmato qui. Stessa controparte di
    # prima — il realm — e un verbo in più, dichiarato perché questa tabella
    # esiste per dire con chi si parla e non solo quanti lo fanno.
    "handoff.py": "il realm (scambio del codice OIDC, scambio del token "
                  "RFC 8693) e /v1/auth-config",
    "assets.py": "lo store degli asset del nodo",
    # 2026-09-30 · IL CANCELLO NON È SCATTATO, e lo dichiaro lo stesso, perché
    # è la conversazione che questa tabella esiste per avere.
    #
    # `spool.py` non apre niente da sé: chiama `assets.py`, che è già
    # dichiarato. Ma è LUI che decide QUANDO si parla con lo store condiviso —
    # mai dentro il gesto di chi fotografa, solo al rientro — e quella
    # decisione è la cura di una misura precisa: 306 153 ms con il telefono in
    # mano, e la foto persa in fondo. Un modulo che governa il momento in cui
    # si tocca la rete appartiene a questa tabella anche se la regex non lo
    # vede, altrimenti la tabella dice meno di quello che si sa.
    #
    # NON è una seconda via verso il GRAFO: `spool.py` non compone operazioni
    # CRDT (lo tiene il test qui sotto) e non parla con la stanza.
    "spool.py": "lo store condiviso, ma SOLO al rientro: mai dentro il gesto",
    "auth.py": "il realm (JWKS, discovery)",
    # 2026-12-01 · IL CANCELLO È SCATTATO, e la conversazione è questa:
    # `timbro.py` parla con il NODO, una porta sola — `POST /v1/rooms/{room}/
    # objects/{ref}/stamp` — per LEGARE un timbro DTC ai byte di una foto che
    # sono già saliti. Non è una via al grafo: non compone operazioni CRDT, e il
    # nodo scrive il legame nel registro degli oggetti, non nella stanza. Lo
    # chiama solo `RoomWriter.bind_stamps`, con l'indirizzo, la stanza e il
    # token di quello scrivano — cioè solo verso un server che il nodo ha
    # nominato (`EM_ROOM_SERVERS`), come vuole `scrivani.py`.
    #
    # 2026-12-01 (pomeriggio) · UN VERBO IN PIÙ, dichiarato: a un `409` la
    # legatura LEGGE il timbro che il nodo ha già (`GET …/objects/{ref}/dtc`, poi
    # `GET …/asset/{stamp_ref}`), perché la mensola mostri i due uno accanto
    # all'altro. Due letture, stesso nodo, stesso token: nessuna via al grafo.
    "timbro.py": "il NODO: la porta che lega un timbro ai suoi byte "
                 "(…/objects/{ref}/stamp) e, a un 409, la lettura del timbro "
                 "che il nodo ha già (…/dtc, …/asset), col token dello scrivano",
    # 2026-12-18 · LA VOCE IN DUE TEMPI, e IL CANCELLO È SCATTATO DUE VOLTE.
    #
    # `arc.py` parla coi due motori di ARC (streaming e offline): legge un testo,
    # non scrive niente da nessuna parte. L'offline riceve un INDIRIZZO a
    # scadenza, mai i byte e mai un token.
    #
    # `nodo.py` è la conversazione che questa tabella vuole: la superficie MCP
    # del nodo (`POST /v1/mcp`, `tools/call`), le sue proposte (`…/proposals`),
    # le registrazioni, il centralino, i riscontri sul frasario. È una SECONDA
    # STRADA VERSO LA STANZA, e si dice: uno strumento MCP PROPONE e non
    # scrive; la conferma di una persona fa scrivere il NODO, con le sue
    # operazioni firmate, `via: mcp`, il `source` e il gesto. StratiField non
    # compone operazioni CRDT su questa strada (lo tiene il test qui sotto) — ma
    # ciò che la stanza riceve passa ora da due porte: lo scrivano (la
    # scrivania, la scheda, `/v1/say`) e le proposte (la voce del campo).
    # Deciso dal prompt del 18 dicembre («poi strumento MCP del nodo … solo la
    # conferma scrive»); se e quando la scrivania passi anche lei dalle
    # proposte è una decisione aperta del referto.
    "arc.py": "i motori di ARC: streaming (WebSocket) e offline (REST, che "
              "riceve un indirizzo a scadenza): legge testo, non scrive",
    "nodo.py": "il NODO a nome della persona: strumenti MCP (che PROPONGONO), "
               "conferma delle proposte (scrive il nodo), registrazioni, "
               "indirizzi, centralino, riscontri — la voce del campo",
}

#: I GENERI DI NODO DTC CHE `tools.py` COSTRUISCE, e perché. Dichiarati qui per
#: la stessa ragione di `ALLOWED`: un genere nuovo che entra nel grafo fa
#: fallire `test_the_dtc_kinds_tools_build_are_declared` finché qualcuno non
#: scrive che cosa è e per quale strada entra. La strada è una sola per tutti:
#: la `GraphDelta` del tool, che `graph_writer.apply` manda con le stesse
#: operazioni firmate del resto.
DTC_NODES = {
    "DTC_PROCESS": "l'atto EDITORIALE di ogni tool (`_process_node`, crmdig:D7)",
    # 2026-12-01 · decisione di E.D.: il «come» è nato un artefatto. Per una
    # foto l'evento di scatto dall'EXIF (strumento e istante, mai la
    # posizione); per una dettatura la registrazione. È ciò che il timbro
    # chiama `how` (`dtc_had_output` verso la risorsa).
    "DTC_ACQUISITION": "l'acquisizione d'origine di una foto (EXIF) o di una "
                       "dettatura, nella delta del tool che la deposita",
    # 2026-12-01 · lo strumento dello scatto, come NODO (`dtc_happened_on_
    # device`) con l'id derivato da s3Dgraphy (`dtc.devices.device_identity`).
    "DTC_DEVICE": "la fotocamera dell'EXIF (Make/Model), nella stessa delta",
}


def _talkers():
    """I moduli di `app/` che aprono qualcosa verso l'esterno."""
    pattern = re.compile(r"urlopen\(|websockets|\bconnect\(|httpx|requests\.")
    found = {}
    for py in sorted(APP.glob("*.py")):
        text = py.read_text(encoding="utf-8")
        # le righe di commento non contano: una spiegazione non apre un socket
        code = "\n".join(line for line in text.split("\n")
                         if not line.strip().startswith("#"))
        if pattern.search(code):
            found[py.name] = text
    return found


def test_only_the_declared_modules_reach_outside():
    talkers = _talkers()
    undeclared = sorted(set(talkers) - set(ALLOWED))
    assert not undeclared, (
        f"{undeclared} apre una connessione e non è dichiarato in ALLOWED. "
        f"Se è una via nuova verso il GRAFO, è la seconda, e il prompt di "
        f"§0 dice di fermarsi; se parla con qualcun altro, scrivi con chi.")


def test_the_graph_is_written_from_exactly_one_module():
    """Le operazioni CRDT — `add_node`, `update_field`, `add_edge` — messe sul
    filo o applicate a una sezione: solo `writer.py`.

    `tools.py` COSTRUISCE i delta e non li scrive: chiama `graph_writer`. La
    differenza è la ragione per cui una scheda non è un sottosistema nuovo.
    """
    verbs = re.compile(r'"op":\s*"(add_node|update_field|add_edge|remove_node'
                       r'|remove_edge)"')
    guilty = {}
    for py in sorted(APP.glob("*.py")):
        if py.name == "writer.py":
            continue
        text = py.read_text(encoding="utf-8")
        code = "\n".join(line for line in text.split("\n")
                         if not line.strip().startswith("#"))
        found = verbs.findall(code)
        if found:
            guilty[py.name] = sorted(set(found))
    assert not guilty, (
        f"{guilty} compone operazioni CRDT: la sola via al grafo è "
        f"`writer.py`, e due posti che scrivono operazioni sono due posti che "
        f"decidono la semantica del merge")


def _code_of(py: pathlib.Path) -> str:
    """Il sorgente senza commenti e senza docstring.

    Serve perché la prosa che NOMINA una funzione non la chiama: `tools.py`
    spiega nel proprio docstring perché `update_su` esiste, e cita
    `apply_op_to_section` per farlo. Un controllo sul testo grezzo lo
    scambiava per un chiamante — cioè misurava una spiegazione.

    Il flusso di token, non una regex: è il modo che in questo ecosistema ha
    già fatto passare due prove che non mordevano, e la lezione era
    esattamente questa.
    """
    import io
    import tokenize

    kept, previous = [], tokenize.INDENT
    with open(py, "rb") as handle:
        for token in tokenize.tokenize(handle.readline):
            if token.type in (tokenize.COMMENT, tokenize.ENCODING):
                continue
            if token.type == tokenize.STRING and previous in (
                    tokenize.INDENT, tokenize.NEWLINE, tokenize.DEDENT,
                    tokenize.NL):
                continue                       # un docstring
            kept.append(token.string)
            previous = token.type
    return " ".join(kept)


def test_apply_op_to_section_is_called_from_exactly_one_module():
    """Il CRDT si invoca, non si reimplementa — e da un posto solo, altrimenti
    il salvataggio locale e la stanza divergono al primo conflitto."""
    callers = [py.name for py in sorted(APP.glob("*.py"))
               if "apply_op_to_section (" in _code_of(py)]
    assert callers == ["writer.py"], callers


def test_that_the_docstring_filter_actually_removes_prose():
    """Una guardia che non morde dà lo stesso verde di una che funziona.

    `tools.py` NOMINA `apply_op_to_section` in un docstring e non la chiama:
    se il filtro non togliesse i docstring, comparirebbe fra i chiamanti — e il
    test qui sopra sarebbe rosso per il motivo sbagliato. Quindi si verifica
    che il nome ci sia nel testo grezzo e NON nel codice.
    """
    raw = (APP / "tools.py").read_text(encoding="utf-8")
    assert "apply_op_to_section" in raw, (
        "la prosa non c'è più: questa prova non misura più il filtro")
    assert "apply_op_to_section" not in _code_of(APP / "tools.py")


def test_the_scheda_adapter_writes_nothing():
    """L'adattatore del formato è una funzione da definizione a dati. Se
    scrivesse, sarebbe la seconda via."""
    text = (APP / "scheda.py").read_text(encoding="utf-8")
    for forbidden in ("urlopen", "websockets", "apply_op_to_section",
                      "graph_writer", ".apply(", ".update("):
        assert forbidden not in text, f"scheda.py contiene {forbidden!r}"


def test_the_tools_reach_the_graph_only_through_the_seam():
    """Ogni scrittura in `tools.py` passa da un metodo del writer, e i metodi
    sono quelli dichiarati dal protocollo — non un socket, non un file."""
    text = (APP / "tools.py").read_text(encoding="utf-8")
    used = set(re.findall(r"graph_writer\.(\w+)", text))
    from app.writer import GraphWriter
    declared = {n for n in dir(GraphWriter) if not n.startswith("_")}
    # `call` è del nodo (fotogrammetria), non del grafo: dichiarato a parte
    assert used - declared - {"call", "room_id"} == set(), used - declared


def test_the_dtc_kinds_tools_build_are_declared():
    """Ogni `DTC_*` che `tools.py` definisce come genere di nodo è in
    `DTC_NODES`, e ognuno entra solo da una `GraphDelta` — mai da un'operazione
    composta lì (lo tiene `test_the_graph_is_written_from_exactly_one_module`)."""
    text = (APP / "tools.py").read_text(encoding="utf-8")
    defined = set(re.findall(r'^(DTC_[A-Z_]+)\s*=\s*"dtc_', text, re.M))
    assert defined == set(DTC_NODES), (
        f"generi DTC non dichiarati: {sorted(defined - set(DTC_NODES))}; "
        f"dichiarati e spariti: {sorted(set(DTC_NODES) - defined)}")


def test_the_shot_enters_the_room_through_the_same_delta():
    """Lo scatto non ha una strada sua: è nella delta di `attach_photo_to_su`,
    che lo scrivano applica come ogni altra."""
    code = _code_of(APP / "tools.py")
    assert "GraphDelta ( nodes = [ resource , * scatto_nodi ]" in code
    assert "GraphDelta ( nodes = [ resource , * rec_nodes ]" in code
