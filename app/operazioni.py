"""LA SCHEDA DIVENTA OPERAZIONI — valori + ricetta → la lista che va nella stanza.

════════════════════════════════════════════════════════════════════════════════
## IL DIFETTO CHE QUESTO FILE CHIUDE

L'audit del 17 ottobre (`stratigraph-templates/.claude/wip/reports/
2026-10-17-AUDIT-dalla-norma-alla-stanza.md`) ha misurato la US 3014 intera
salvata dal modulo: **1 nodo `US` con 58 chiavi `data.<id_campo>` e 0 archi**, e
una proiezione RDF che non conteneva nessuno dei valori. I verdetti sul grafo
erano dichiarati, validati, e **non li leggeva nessuno** quando si scriveva.

Da allora `stratigraph-templates build` compila ogni definizione con una
RICETTA: per ogni campo, quali delle cinque operazioni di s3Dgraphy mandare
(`add_node`, `update_field`, `remove_node`, `add_edge`, `remove_edge`) e con
quali riferimenti al posto dei valori (templates SPEC §9.3).

**La correzione decisa con E.D. il 27 settembre:** l'orchestratore è StratiGraph
Server. Chi entra nella stanza manda operazioni, come EMStudio. Quindi qui non
c'è un importer e non c'è un applicatore a blocco: c'è **una funzione pura** che
dato ciò che il modulo ha raccolto, l'identità dell'unità e la ricetta, dice
**quali operazioni, in che ordine**. Chi le consegna (il socket, la porta REST,
il container locale) è un altro mestiere, e sta in `writer.py`.

════════════════════════════════════════════════════════════════════════════════
## LE DECISIONI CHE LA RICETTA NON PRENDE, E PERCHÉ QUESTE

La ricetta dichiara ciò che non decide (`open`, `when_missing: not decided by
the definition`). Qui una decisione serve per consegnare, e la si scrive:

1. **L'unità bersaglio di un rapporto che non c'è ancora → si crea MINIMA e
   SEGNATA** (`data.scheda.stub`). Non si rimanda l'arco. Rimandare vuol dire
   tenerlo da qualche parte, e l'unico posto sarebbe una chiave `data.copre` —
   il difetto che questo file esiste per togliere — o la memoria di un
   browser, che si svuota. E un arco verso un id che nessuno risolve è la
   «freccia nel vuoto» che `relate_su` rifiuta da settembre. Un rapporto è
   un'osservazione fatta ADESSO: chi scrive «copre 3018» sta dicendo che la
   3018 esiste. Lo stub porta il nome nella stessa chiave umana (lo stesso
   contesto: località, area), l'id che il servizio conia per quel numero, e
   chi l'ha nominato. Quando la 3018 riceve la SUA scheda lo stub viene
   **promosso**: un `add_node` più recente fonde e decide il tipo (`crdt.
   merge_payloads`: «the newer node stamp decides»).
   * Un **reperto** (`special_find_record`) che non c'è diventa un `SF`:
     la definizione non dà un tipo a quella chiave, e il datamodel di
     `is_part_of` nomina lo Special Find come ciò che sta DENTRO un'unità.
2. **`$anchor.<nome>` non definito → la proprietà si appende all'UNITÀ**, e la
   PropertyNode porta `data.scheda.anchor`. `anno` è l'anno della campagna in
   cui la US è stata scavata: detto dell'unità è approssimato, non falso; il
   segno dice a chi definirà l'atto quali nodi spostare. Lasciarlo cadere
   sarebbe perdere un campo che la persona ha compilato.
3. **Verdetto con passi vuoti (`open`, oggi `definizione`) → nessuna
   operazione, DETTO.** Qui non c'è un posto onesto: la definizione non dice di
   quale proprietà il concetto sia valore, e inventarlo sarebbe decidere al
   posto della definizione. Il campo torna in `silent` con la ragione, e la
   risposta a chi salva lo nomina.
4. **Il tipo dell'unità, quando la scheda non lo decide** (`formazione_segno`
   vuoto, o una definizione senza `node_type`) → `US`, **detto**: è il tipo che
   `create_su` ha sempre dato, e un'unità senza tipo non si crea. Un'unità che
   esiste già con un tipo diverso da quello che la scheda dice NON cambia tipo
   (la ricetta: «decided when the unit is CREATED») — si dice.
5. **Gli id li conia chi crea** (identity.uid.policy). Questo servizio li conia
   deterministici, così lo stesso salvataggio mandato due volte è la stessa
   operazione e si fonde (SPEC §1.2 lo permette: «un singolo strumento può
   derivare i propri id per ritrovare i propri nodi»): l'unità `US<n>` come da
   sempre (`tools.unit_id_for`); una proprietà `<unità>::<campo>[::<riga>]`; un
   documento `doc::path::<percorso>` come `pyarchinit_importer._add_path_document`,
   così un file importato e lo stesso file citato da una scheda sono un nodo;
   un nodo di contesto `stable_id(tipo, campo, nome)`.
6. **Un arco simmetrico** (`equals`, `bonded_to`) **ordina i capi**: «3014
   uguale a 3021» scritto dalla scheda della 3014 e da quella della 3021 è un
   arco, non due. È la regola che `relate_su` seguiva già.
7. **Il segno del generatore sui nodi che conia**: `data.scheda =
   {template, field, of, …}`. Non è un valore di campo — è la provenienza che
   permette il RITORNO (`values_from_graph`): cinque campi della US ICCD
   (`localita`, `area`, `saggio`, `settore`, `quadrato`) producono tutti
   `is_in_location` verso un `LocationNodeGroup`, e dal grafo soltanto non si
   saprebbe più quale casella era quale. Stessa cosa per le righe di una lista
   (`label`, perché «spessore max» e «spessore min» sono entrambe `thickness`).

8. **Quando più caselle producono LO STESSO arco verso LO STESSO tipo**, l'unità
   porta un puntatore per casella: `data.scheda_links.<campo> = [id…]`. Misurato
   sulla US ICCD: `responsabile_scientifico`, `responsabile_compilazione` e
   `responsabile_rielaborazione` diventano tutti `has_author → author`; la stessa
   persona in due ruoli è UN nodo (e deve esserlo: un ORCID è una persona), e
   dal grafo soltanto non si saprebbe più chi aveva quale ruolo. La ricetta
   perde il ruolo per costruzione (proposta nel referto); il puntatore lo
   tiene, con l'orologio per campo del CRDT come `data.authorship.<campo>`.
   Non è un valore: il valore è il nodo.
9. **Le rimozioni vanno in fondo alla lista**, e non si toglie ciò che la
   stessa lista aggiunge. Un `remove_edge` e un `add_edge` dello stesso arco con
   lo stesso `ts` lasciano l'arco RIMOSSO (la resurrezione vuole un orologio
   più recente, `crdt.apply_op_to_section`): se la persona sposta «E.
   Demetrescu» da compilazione a rielaborazione, l'arco verso di lui deve
   restare.

════════════════════════════════════════════════════════════════════════════════
## CHE COSA RIFIUTA, CAMPO PER CAMPO

Un valore della forma sbagliata **non si scrive e si nomina**, e gli altri
campi della stessa scheda passano: una stringa dove serve una lista
(`"3018, 3020"` per `copre`), un testo dove serve una riga di misura. Il
modulo oggi manda stringhe per quei tipi (audit B3); i widget strutturati sono
un pacchetto a sé, e fino ad allora la risposta dice quali caselle non sono
entrate e perché, invece di spezzare una stringa indovinando il separatore.

## CHE COSA NON FA

* **Non parla con nessuno.** Legge la sezione che gli si passa (lo stato
  attuale: stanza o container) e restituisce una lista. Nessun `if` per
  trasporto: la stessa lista va al socket, alla porta REST, al container.
* **Non timbra l'autore.** Il `ts` sì — uno per tutto l'atto, come
  `RoomWriter.update` —, l'autore lo mette il token alla consegna.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field as dc_field
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .scheda import Scheda, SchedaError

#: Il tipo dell'unità quando la scheda non lo decide (decisione 4).
DEFAULT_UNIT_TYPE = "US"
#: I tipi che contano come «unità» quando se ne cerca una per numero.
_UNIT_PREFIXES = ("US", "USV", "USD", "SF", "VSF", "RSF", "TSU", "UL", "USN",
                  "BR", "SE")
#: I tipi di campo che vogliono una LISTA. Una stringa qui è rifiutata.
LIST_TYPES = frozenset({"unit_ref_list", "resource_ref_list",
                        "record_ref_list", "quantity_list"})
#: Il tipo dello stub per ogni `kind` bersaglio di un arco (decisione 1).
STUB_TYPES = {"stratigraphic_unit": "US", "special_find_record": "SF"}
#: Dove il generatore mette il suo segno, dentro `data` (decisione 7).
MARK = "scheda"
#: I PUNTATORI PER RUOLO sull'unità (decisione 8): `data.scheda_links.<campo>`.
LINKS = "scheda_links"


class OperazioniError(SchedaError):
    """Una scheda che non si traduce in operazioni, con la frase che dice perché."""


@dataclass
class Plan:
    """Che cosa mandare, e che cosa dire a chi ha salvato."""

    unit_id: str
    number: str
    ops: List[Dict[str, Any]] = dc_field(default_factory=list)
    #: per ogni operazione, il campo che l'ha prodotta ("" = l'unità stessa,
    #: "~authorship" = il marcatore di chi l'ha composta)
    op_fields: List[str] = dc_field(default_factory=list)
    created: bool = False
    promoted: bool = False
    node_type: str = ""
    #: i campi che hanno prodotto operazioni (valori scritti o svuotati)
    written: List[str] = dc_field(default_factory=list)
    #: campo → perché NON è stato scritto (forma sbagliata, aggancio mancante)
    refused: Dict[str, str] = dc_field(default_factory=dict)
    #: campo → perché non produce operazioni PER DEFINIZIONE (none, open, …)
    silent: Dict[str, str] = dc_field(default_factory=dict)
    #: gli indici delle operazioni che, contro lo stato letto, NON cambiano
    #: niente (lo stesso valore, lo stesso arco): si mandano lo stesso — sono
    #: idempotenti e tengono convergente una copia che il piano non ha visto —
    #: ma non si contano come «aggiornato»
    noop: Set[int] = dc_field(default_factory=set)
    #: le unità (o i reperti) creati minimi perché un rapporto li nominava
    stubs: List[Dict[str, Any]] = dc_field(default_factory=list)
    notes: List[str] = dc_field(default_factory=list)
    #: il nome dell'unità, per dirla quando non ha un numero (15 novembre)
    name: str = ""
    #: la lingua in cui si compila (`lang` di `plan`), scritta come `data.lang`
    #: sui nodi che questo piano CREA — mai su quelli che già c'erano
    lang: str = ""
    #: i nodi già esistenti che dichiarano una lingua diversa da quella in cui
    #: si sta compilando adesso: non si corregge niente, si conta (la lingua
    #: dei dati, 2026-09-28 — il caso resta da decidere)
    lang_differs: List[str] = dc_field(default_factory=list)

    def counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for op in self.ops:
            out[op["op"]] = out.get(op["op"], 0) + 1
        return out


# ── lo stato su cui la ricetta si risolve ───────────────────────────────────

class _Context:
    """La sezione, in sola lettura, con gli indici che la ricetta interroga.

    Si aggiorna con ciò che il piano stesso aggiunge, così un secondo campo che
    cerca «Saggio III» trova il nodo che il primo ha appena coniato invece di
    coniarne un altro.
    """

    def __init__(self, section: Optional[Dict[str, Any]]) -> None:
        from s3dgraphy.crdt import live_edges, live_nodes

        section = section or {}
        self.nodes: Dict[str, Dict[str, Any]] = {
            str(n.get("id")): n for n in live_nodes(section)}
        self.edges: List[Dict[str, Any]] = list(live_edges(section))
        #: lo stato COME LETTO, prima che il piano ci aggiunga qualcosa: è
        #: contro questo che si decide se un'operazione non cambia niente
        self.before_nodes = {k: v for k, v in self.nodes.items()}
        self.before_edges = {(e.get("source"), e.get("edge_type"), e.get("target"))
                             for e in self.edges}
        #: IL NODO DI UN'ALTRA CASELLA (`$field.<id>.node`, E.D. 23 dicembre
        #: 2026): il sacchetto che CONTENITORE trova o crea, su cui i conteggi
        #: si appendono; e le unità che una casella di rapporto cita
        #: (`$field.<id>.items`: le unità di cui il reperto è parte)
        self.field_nodes: Dict[str, str] = {}
        self.field_items: Dict[str, List[str]] = {}

    def add_node(self, node: Dict[str, Any]) -> None:
        self.nodes.setdefault(str(node["id"]), node)

    def links_of(self, unit_id: str) -> Dict[str, List[str]]:
        """I puntatori per ruolo che l'unità porta (`data.scheda_links.<campo>`)."""
        data = (self.nodes.get(unit_id) or {}).get("data") or {}
        out: Dict[str, List[str]] = {}
        for key, value in data.items():
            if key.startswith(LINKS + ".") and isinstance(value, list):
                out[key[len(LINKS) + 1:]] = [str(v) for v in value]
        return out

    def edges_touching(self, node_id: str) -> List[Dict[str, Any]]:
        return [e for e in self.edges
                if node_id in (e.get("source"), e.get("target"))]


#: dove un nodo dichiara la lingua dei suoi testi (s3Dgraphy: il campo del nodo
#: narrativo, DP-63, esteso a ogni nodo dalla lingua dei dati, 2026-09-28)
LANG = "lang"


def _born_in(node: Optional[Dict[str, Any]], existing: Optional[Dict[str, Any]],
             lang: str) -> None:
    """`data.lang` su un nodo che il piano CREA. Un `add_node` su un nodo che
    c'era già (lo stub che diventa scheda) gliela dà solo se non ne aveva una:
    la lingua si decide alla nascita, come il tipo."""
    if not isinstance(node, dict):
        return
    had = str(((existing or {}).get("data") or {}).get(LANG) or "").strip()
    if had:
        # dev28: an add_node carries its language in the op even when it merges
        # into a node that is there — the one that node has, so nothing changes
        lang = had
    data = dict(node.get("data") or {})
    data.setdefault(LANG, lang)
    node["data"] = data


def _mark(node: Dict[str, Any]) -> Dict[str, Any]:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    mark = data.get(MARK)
    return mark if isinstance(mark, dict) else {}


def _is_unit(node: Dict[str, Any]) -> bool:
    return str(node.get("node_type") or "").startswith(_UNIT_PREFIXES)


class UnitConflict(OperazioniError):
    """Due unità della stanza con la stessa CHIAVE (15 novembre 2026; la chiave
    dal 12 novembre di E.D.): lo stesso tipo e lo stesso numero NELLA STESSA
    AREA — una coniata qui e una importata, o due importate. Si DICE — scrivere
    su una delle due sceglierebbe al posto di chi scava."""

    def __init__(self, number: str, nodes: List[Dict[str, Any]]) -> None:
        self.number = number
        self.nodes = nodes
        names = ", ".join(f"«{n.get('name') or n.get('id')}»" for n in nodes)
        super().__init__(
            f"Il numero {number} è di {len(nodes)} unità in questa stanza "
            f"({names}): è un conflitto, non lo risolvo scegliendone una. "
            f"Aprile dal loro nome, in lettura.")


class NumberInManyAreas(UnitConflict):
    """Un numero DA SOLO che più unità hanno, in aree diverse (`1.US2`,
    `2.US2`): non è un conflitto — l'area le distingue — ma il numero da solo
    non dice quale. Non si sceglie: si apre dal suo id."""

    def __init__(self, number: str, nodes: List[Dict[str, Any]]) -> None:
        self.number = number
        self.nodes = nodes
        names = ", ".join(f"«{n.get('name') or n.get('id')}»" for n in nodes)
        OperazioniError.__init__(
            self,
            f"Il numero {number} è di {len(nodes)} unità in aree diverse "
            f"({names}): il numero da solo non dice quale. Aprila "
            f"dall'elenco.")


def area_of(ctx: _Context, node: Dict[str, Any]) -> str:
    """L'area di un'unità nel contesto (`tools.area_of_unit`: il luogo
    `is_in_location` di livello area, o il prefisso del nome)."""
    from .tools import area_of_unit
    return area_of_unit(node, ctx.nodes, ctx.edges)[0]


def same_key(ctx: _Context, unit: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Le unità del contesto con la stessa CHIAVE di `unit` (tipo, numero,
    area), lei compresa; `[]` per un'unità senza numero."""
    from .tools import unit_key
    key = unit_key(unit, area_of(ctx, unit))
    if not key[1]:
        return []
    out = []
    for node in ctx.nodes.values():
        if not _is_unit(node):
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        if data.get("removed"):
            continue
        if unit_key(node, area_of(ctx, node)) == key:
            out.append(node)
    return out


def node_family(node: Optional[Dict[str, Any]]) -> str:
    """`find` per un reperto (la sua classe è `…SpecialFind…` nel registro di
    s3Dgraphy: SF, RSF, VSF), `unit` per ogni altra unità."""
    from .foto import classes_of
    chain = classes_of(str((node or {}).get("node_type") or ""))
    return "find" if chain and "SpecialFind" in chain[0] else "unit"


def mint_unit_id(number: str, family: str = "") -> str:
    """L'id che questo servizio conia per un'unità nuova di una definizione:
    `US<n>` (`tools.unit_id_for`, come da sempre) e, per una definizione di
    reperti, `SF<n>` — il reperto 1 e la US 1 sono due nodi (MICRO «le tre
    porte spente», 25 dicembre 2026: misurato che la scheda reperti numero 1
    scriveva sulla US 1)."""
    from .tools import unit_id_for
    return f"SF{str(number).strip()}" if family == "find" else unit_id_for(number)


def _find_unit(ctx: _Context, number: str, family: str = "",
               exclude: str = "") -> Optional[Dict[str, Any]]:
    """Un'unità per NUMERO, nel contesto: l'id che questo servizio conia, e
    qualunque unità il cui numero si legga dall'id o dal NOME
    (`tools.number_of_node`; `data.us` no, E.D. 12 novembre). Due unità con la
    stessa chiave (tipo, numero, area) sono un conflitto (`UnitConflict`); con
    lo stesso numero in aree diverse il numero da solo non basta
    (`NumberInManyAreas`). Mai la prima trovata.

    `family` (`find` · `unit`, dalla definizione: `Scheda.records`) cerca
    solo fra le unità di quella famiglia: la scheda reperti col numero 1 non
    trova la US 1, e la scheda US col numero 1 non trova il reperto 1. Vuota:
    tutte, come prima. `exclude`: l'unità che si sta scrivendo, che non è
    l'altra unità di un suo rapporto (il reperto 1 è parte della US 1)."""
    from .tools import number_key, number_of_node, unit_key

    def fits(node: Optional[Dict[str, Any]]) -> bool:
        return (node is not None and (not exclude or str(node.get("id")) != exclude)
                and (not family or node_family(node) == family))

    minted = ctx.nodes.get(mint_unit_id(number, family))
    if not fits(minted):
        minted = None
    found: List[Dict[str, Any]] = [minted] if minted is not None else []
    for node in ctx.nodes.values():
        if node is minted or not _is_unit(node) or not fits(node):
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        if data.get("removed"):
            continue
        # «3» detto trova «US_03» scritto (MICRO 18 dicembre): il numero si
        # confronta senza gli zeri davanti, e il nome resta com'è
        if number_key(number_of_node(node)) == number_key(number):
            found.append(node)
    if len(found) > 1:
        keys = {unit_key(n, area_of(ctx, n)) for n in found}
        if len(keys) == 1:
            raise UnitConflict(number, found)
        raise NumberInManyAreas(number, found)
    return found[0] if found else None


class NumberNotChanged(OperazioniError):
    """Un numero che sostituirebbe quello che l'unità ha già: i numeri non si
    cambiano (E.D., 12 novembre 2026)."""


class NumberNotAdded(OperazioniError):
    """Un numero mandato per un'unità il cui NOME non ne porta uno: il numero
    di un'unità si legge dal suo nome, e non si scrive in un'altra chiave
    (E.D., 12 novembre 2026: niente `data.us`)."""


def _unit_by_id(ctx: _Context, node_id: str,
                number: str) -> Tuple[Dict[str, Any], str]:
    """L'unità DAL SUO ID (15 novembre 2026), e il numero con cui dirla.

    * l'unità c'è ed è un'unità, o si rifiuta (dal suo id non si crea niente);
    * senza `number`: si scrive com'è, col numero che il suo nome dice, o senza;
    * con `number` uguale a quello del nome: lo stesso;
    * con un ALTRO numero: rifiuto, il numero non si cambia (`NumberNotChanged`);
    * con un numero per un'unità il cui nome non ne porta uno: rifiuto
      (`NumberNotAdded`) — il numero non si aggiunge in un'altra chiave.
    """
    from .tools import number_of_node

    unit = ctx.nodes.get(node_id)
    data = (unit or {}).get("data") if isinstance((unit or {}).get("data"), dict) else {}
    if unit is None or not _is_unit(unit) or data.get("removed"):
        raise OperazioniError(
            f"L'unità «{node_id}» non è in questo grafo: dal suo id si scrive "
            f"un'unità che c'è, non se ne crea una.")
    own = number_of_node(unit)
    if not number or number == own:
        return unit, own
    if own:
        raise NumberNotChanged(
            f"«{unit.get('name') or node_id}» ha già il numero {own}: un "
            f"numero non si cambia, e {number} non lo sostituisce.")
    raise NumberNotAdded(
        f"Il nome «{unit.get('name') or node_id}» non porta un numero: il "
        f"numero di un'unità si legge dal suo nome, e non lo scrivo in "
        f"un'altra chiave. La scheda si salva senza.")


# ── i valori, nella forma che la ricetta si aspetta ─────────────────────────

_EMPTY = object()


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _text(value: Any) -> str:
    """Un valore come testo: `name` e `description` sono stringhe (SPEC §9.3)."""
    if isinstance(value, dict):
        for key in ("name", "label", "value", "concept", "ref"):
            if value.get(key) not in (None, ""):
                return str(value[key]).strip()
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).strip()


def _normalise(ftype: str, value: Any) -> Any:
    """La forma di un valore, o `OperazioniError` con la frase per quel campo.

    Accetta i valori STRUTTURATI (SPEC §1.5) e le poche forme scalari che sono
    la stessa cosa detta più corta (un nome di persona come stringa); rifiuta
    una stringa dove serve una lista, senza indovinare un separatore.
    """
    if ftype in LIST_TYPES:
        if not isinstance(value, list):
            raise OperazioniError(
                f"vuole una lista ({ftype}) ed è arrivato un "
                f"{type(value).__name__}: {str(value)[:60]!r}. Non la spezzo "
                f"indovinando il separatore")
        items = []
        for item in value:
            if _is_empty(item):
                continue
            if ftype == "quantity_list":
                if not isinstance(item, dict) or _is_empty(item.get("value")):
                    raise OperazioniError(
                        f"ogni riga di una misura è {{qualia, label, value, "
                        f"unit}} con un valore; è arrivato {item!r}")
                row = {k: item[k] for k in ("qualia", "label", "value", "unit")
                       if not _is_empty(item.get(k))}
                # GLI ELEMENTI DI UNA RIGA (SPEC §2.4 `row_element`): la classe e
                # la parte di un conteggio del sacchetto. Fino al 23 dicembre si
                # perdevano qui, e un conteggio atterrava senza classe; li
                # controlla il piano contro i vocabolari dichiarati
                row.update({k: str(v).strip() for k, v in item.items()
                            if k not in row and k not in ("qualia", "label", "value", "unit")
                            and isinstance(v, str) and v.strip()})
                items.append(row)
            elif isinstance(item, dict):
                said = _text({k: item.get(k) for k in
                              ("number", "us", "ref", "path", "url", "name",
                               "value") if item.get(k) not in (None, "")})
                if not said:
                    raise OperazioniError(f"un elemento senza riferimento: {item!r}")
                items.append(said)
            elif isinstance(item, (str, int, float)):
                items.append(str(item).strip())
            else:
                raise OperazioniError(f"elemento illeggibile: {item!r}")
        return items
    if ftype == "term_list":
        # una lista di termini (ICCD 5.0.0 COLORE, i colori di DAI): ogni riga
        # è un termine, e può portare gli elementi della sua riga
        # (`reading_condition`, SPEC §2.4) — controllati dal piano contro il
        # vocabolario dichiarato
        if isinstance(value, (str, dict)):
            # UN termine (una parola, o {concept, label}) è una riga: la stessa
            # cosa detta più corta — e non si spezza niente (ICCD fino alla
            # 4.1.0 il colore era un termine solo, e così arriva ancora)
            value = [value]
        if not isinstance(value, list):
            raise OperazioniError(
                f"vuole una lista ({ftype}) ed è arrivato un "
                f"{type(value).__name__}: {str(value)[:60]!r}")
        rows = []
        for item in value:
            if _is_empty(item):
                continue
            if isinstance(item, (str, int, float)):
                rows.append({"label": str(item).strip()})
                continue
            if not isinstance(item, dict):
                raise OperazioniError(f"un termine è {{concept, label}}: è arrivato {item!r}")
            row = {k: str(v).strip() for k, v in item.items()
                   if isinstance(v, (str, int, float)) and str(v).strip()}
            if not row.get("concept") and not row.get("label"):
                raise OperazioniError(f"un termine senza concetto né etichetta: {item!r}")
            rows.append(row)
        return rows
    if ftype == "term":
        if isinstance(value, dict):
            concept = str(value.get("concept") or "").strip()
            label = str(value.get("label") or "").strip()
            if not concept and not label:
                raise OperazioniError(f"un termine senza concetto né etichetta: {value!r}")
            return {"concept": concept, "label": label}
        if isinstance(value, (str, int, float)):
            # una parola senza concetto: SPEC §3 la chiama `uncontrolled_string`
            return {"concept": "", "label": str(value).strip()}
        raise OperazioniError(f"un termine è {{concept, label}}: è arrivato {value!r}")
    if ftype in ("person_ref", "actor_ref", "epoch_ref", "activity_ref"):
        if isinstance(value, dict):
            name = str(value.get("name") or value.get("label") or "").strip()
            ref = str(value.get("ref") or "").strip()
            if not name and not ref:
                raise OperazioniError(f"un riferimento senza nome: {value!r}")
            return {"name": name, "ref": ref}
        if isinstance(value, (str, int)):
            return {"name": str(value).strip(), "ref": ""}
        raise OperazioniError(f"un riferimento è {{name, ref}}: è arrivato {value!r}")
    if isinstance(value, (dict, list)):
        raise OperazioniError(
            f"vuole un valore semplice ({ftype or 'testo'}) ed è arrivato "
            f"{type(value).__name__}")
    return value


# ── i riferimenti della ricetta ─────────────────────────────────────────────

class _Missing(Exception):
    """Un riferimento che non si risolve. Chi lo raccoglie decide."""


def _lookup(root: Any, path: List[str]) -> Any:
    here = root
    for key in path:
        if isinstance(here, dict) and not _is_empty(here.get(key)):
            here = here[key]
        else:
            raise _Missing(".".join(path))
    return here


def _resolve(template: Any, env: Dict[str, Any]) -> Any:
    """Sostituisce i `$riferimenti` di un passo (SPEC §9.3), ricorsivamente.

    Un riferimento che non si risolve DENTRO `data` fa cadere la chiave (una
    riga senza unità di misura non ha `units`); altrove solleva `_Missing`.
    """
    if isinstance(template, str) and template.startswith("$"):
        head, *rest = template[1:].split(".")
        if head == "field":
            fid = rest[0] if rest else ""
            if len(rest) > 1 and rest[1] == "node":
                # `$field.<id>.node`: il nodo che quell'altra casella ha trovato
                # o creato in QUESTO piano (il sacchetto dei conteggi)
                nodes = env.get("field_nodes") or {}
                if fid in nodes:
                    return nodes[fid]
                raise _Missing(template)
            # `$field.<id>.prop`
            props = env.get("field_props") or {}
            if fid in props:
                return props[fid]
            raise _Missing(template)
        if head == "anchor":
            return env["unit"]
        if head not in env:
            raise _Missing(template)
        value = env[head]
        if rest:
            return _lookup(value, rest)
        return value
    if isinstance(template, dict):
        out: Dict[str, Any] = {}
        for key, sub in template.items():
            if key == "data" and isinstance(sub, dict):
                data: Dict[str, Any] = {}
                for dkey, dsub in sub.items():
                    try:
                        data[dkey] = _resolve(dsub, env)
                    except _Missing:
                        continue
                out[key] = data
                continue
            out[key] = _resolve(sub, env)
        for key in ("name", "description"):
            if key in out and not isinstance(out[key], str):
                out[key] = _text(out[key])
        return out
    if isinstance(template, list):
        return [_resolve(sub, env) for sub in template]
    return template


# ── i nodi che una voce trova o crea ────────────────────────────────────────

def _find_node(ctx: _Context, spec: Dict[str, Any], fid: str,
               template_id: str, *, by_field: bool = True) -> Optional[Dict[str, Any]]:
    """Trova prima di creare (SPEC §9.3): per id/ref, per percorso, per nome.

    Per NOME un nodo segnato da un ALTRO campo non si riusa: «3B» come settore
    e «3B» come quadrato sono due posti. Tranne (`by_field=False`) per ciò che
    la ricetta cerca anche per `id`/ref — persone, epoche, attività: quelli
    hanno un'identità, e lo stesso nome in due caselle è la stessa entità.
    """
    node_type = spec.get("node_type")
    wanted_id = spec.get("id")
    if wanted_id:
        found = ctx.nodes.get(str(wanted_id))
        if found is not None and (not node_type
                                  or found.get("node_type") == node_type):
            return found
    url = spec.get("url")
    if url:
        for node in ctx.nodes.values():
            data = node.get("data") if isinstance(node.get("data"), dict) else {}
            if node.get("node_type") == node_type and data.get("url") == url:
                return node
        return None
    name = spec.get("name")
    if name:
        for node in ctx.nodes.values():
            if node.get("node_type") != node_type:
                continue
            if str(node.get("name") or "").strip() != str(name).strip():
                continue
            other = _mark(node).get("field")
            if (by_field and other and other != fid
                    and _mark(node).get("template") == template_id):
                continue
            return node
    return None


def _mint_found_id(spec: Dict[str, Any], fid: str) -> str:
    from .contract import stable_id

    node_type = str(spec.get("node_type") or "")
    if spec.get("url"):
        return f"doc::path::{spec['url']}"
    if spec.get("id"):
        return str(spec["id"])
    return stable_id(node_type, fid, str(spec.get("name") or ""))


def _among_of(ctx: _Context, scheda: Scheda, unit_id: str,
              among: Dict[str, Any]) -> List[str]:
    """I nodi fra cui una casella con `among` cerca il suo (SPEC §2.4): l'unità
    (`$unit`), o le unità che un'altra casella cita (`$field.<id>.items`) —
    quelle di questo piano, o, se la casella non è stata toccata, quelle che
    l'unità raggiunge già con l'arco di quella casella."""
    target = str(among.get("target") or "")
    if target == "$unit":
        return [unit_id]
    parts = target.split(".")
    if len(parts) != 3 or parts[0] != "$field" or parts[2] != "items":
        return []
    fid = parts[1]
    if fid in ctx.field_items:
        return list(ctx.field_items[fid])
    entry = ((scheda.recipe or {}).get("fields") or {}).get(fid) or {}
    emit = ((entry.get("steps") or [{}])[0]).get("emit") or {}
    if not emit.get("edge_type"):
        return []
    kind = str((((entry.get("resolve") or {}).get("$item") or {}).get("find") or {})
               .get("kind") or "stratigraphic_unit")
    out: List[str] = []
    for edge in _edge_footprint(ctx, unit_id, emit, False, kind):
        other = str(edge["target"] if edge["source"] == unit_id else edge["source"])
        if other not in out:
            out.append(other)
    return out


def _same_name(a: Any, b: Any) -> bool:
    """Il nome come è scritto, gli spazi in più a parte (`sampling.find_bag`)."""
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def _find_among(ctx: _Context, spec: Dict[str, Any], among: Dict[str, Any],
                where_from: List[str]) -> Optional[Dict[str, Any]]:
    """Il nodo di quel tipo e di quel nome che raggiunge, con l'arco di
    `among`, uno dei nodi `where_from`: il sacchetto P031 della US 12, non
    quello della US 14. Il primo dei `where_from` che ne ha uno."""
    node_type = spec.get("node_type")
    edge_type = among.get("edge_type")
    for anchor in where_from:
        for edge in ctx.edges:
            if edge.get("edge_type") != edge_type or edge.get("target") != anchor:
                continue
            node = ctx.nodes.get(str(edge.get("source")))
            if node is None or node.get("node_type") != node_type:
                continue
            if _same_name(node.get("name"), spec.get("name")):
                return node
    return None


def _host_of(entry: Dict[str, Any], ctx: _Context, unit_id: str) -> str:
    """Il nodo su cui una voce appende la sua proprietà: l'unità, o il nodo
    che un'altra casella ha trovato o creato (`$field.<id>.node`)."""
    for step in entry.get("steps") or []:
        emit = step.get("emit") or {}
        source = str(emit.get("source") or "")
        if emit.get("op") == "add_edge" and source.startswith("$field.") \
                and source.endswith(".node"):
            fid = source.split(".")[1]
            if fid in ctx.field_nodes:
                return ctx.field_nodes[fid]
            raise OperazioniError(
                f"va scritta sul nodo della casella «{fid}», che non è compilata: "
                f"compila prima quella")
    return unit_id


def _unsigned_rows(ctx: _Context, entry: Dict[str, Any], host: str) -> List[Dict[str, Any]]:
    """Le proprietà dell'ospite della qualia della voce che nessuna casella ha
    segnato (scritte da un'altra porta: la migrazione di s3Dgraphy)."""
    prop = entry.get("property") or {}
    qualia = set(prop.get("accepts") or [])
    for one in (prop.get("property_type"), (entry.get("defaults") or {}).get("$item.qualia")):
        if one:
            qualia.add(str(one))
    out = []
    for edge in ctx.edges:
        if edge.get("edge_type") != "has_property" or edge.get("source") != host:
            continue
        node = ctx.nodes.get(str(edge.get("target")))
        if node is None or _mark(node).get("field"):
            continue
        said = (node.get("data") or {}).get("property_type") or node.get("name")
        if said in qualia:
            out.append(node)
    return out


# ── il nome dell'unità ──────────────────────────────────────────────────────

def unit_name(scheda: Scheda, values: Dict[str, Any], number: str) -> str:
    """Il nome dal `pattern` della definizione (SPEC §1.2), tagliato al primo
    segnaposto che non ha un valore: «US 3014» invece di «US 3014 — {area}».
    """
    pattern = str(((scheda.raw.get("identity") or {}).get("human_key") or {})
                  .get("pattern") or "")
    unit_field = scheda.unit_field or (scheda.human_key[-1]
                                       if len(scheda.human_key) == 1 else "")
    filled = {k: _text(v) for k, v in values.items() if not _is_empty(v)}
    if unit_field:
        filled[unit_field] = number
    if not pattern:
        return number
    out = ""
    for piece in re.split(r"(\{[^}]+\})", pattern):
        match = re.fullmatch(r"\{([^}]+)\}", piece)
        if not match:
            out += piece
            continue
        key = match.group(1)
        if not filled.get(key):
            break
        out += filled[key]
    return out.rstrip(" —-·(,;:").strip() or number


# ── IL GENERATORE ───────────────────────────────────────────────────────────

def record_field(scheda: Scheda) -> str:
    """La casella che nomina l'OGGETTO del record (`per_record`, il sacchetto
    di em-sacchetto-campo-2026 1.2.0), o "" per una scheda che descrive l'unità."""
    for fid, entry in ((scheda.recipe or {}).get("fields") or {}).items():
        if entry.get("per_record"):
            return str(fid)
    return ""


def _ordered_fields(recipe: Dict[str, Any], scheda: Scheda,
                    values: Dict[str, Any]) -> List[str]:
    """L'ordine della definizione, e chi ha `after` dopo ciò che aspetta."""
    order = [str(f.get("id")) for f in scheda.fields if str(f.get("id")) in values]
    entries = recipe.get("fields") or {}
    later = [fid for fid in order if (entries.get(fid) or {}).get("after")]
    return [fid for fid in order if fid not in later] + later


def plan(scheda: Scheda, values: Dict[str, Any], *, number: str,
         section: Optional[Dict[str, Any]], ts: str, create: bool = False,
         authored_by: Optional[Dict[str, str]] = None,
         model: Optional[str] = None, additive: bool = False,
         relations: Optional[List[Tuple[str, str, str]]] = None,
         lang: Optional[str] = None,
         written_in: Optional[str] = None, node_id: str = "") -> Plan:
    """Valori + identità + ricetta → la lista di operazioni, in ordine.

    `lang` = la lingua IN CUI SI COMPILA (quella del modulo, o la lingua dei
    comandi del nodo per la voce): diventa `data.lang` di ogni nodo che questo
    piano crea — l'unità, le proprietà coniate, gli stub — e di nessun altro.
    Le modifiche successive non la toccano: un nodo che c'era e dichiara
    un'altra lingua non si corregge, si conta in `lang_differs`. Non è
    `source_language` della scheda, che è la lingua della NORMA (una scheda
    ICCD compilata in inglese resta `source_language: it`). Assente = nessuna
    lingua dichiarata, e nessuna si indovina.

    `relations` = `[(edge_type, direzione, altra unità)]`: i rapporti detti a
    voce che la scheda NON ha come casella ma il datamodel dichiara fra unità
    stratigrafiche («contemporaneo a» → `has_same_time`). Passano per la
    stessa via di una casella di rapporto (stub, simmetrici ordinati, id,
    `noop`), sempre additivi, e non portano un marcatore di autorialità:
    non c'è una casella di cui essere l'autore — l'autore è quello
    dell'operazione.

    `section` è lo stato attuale (la sezione attiva della stanza o del
    container), letto e mai scritto. `values` sono SOLO i campi che si
    vogliono toccare: un campo assente non si tocca, un campo presente e vuoto
    si svuota (le sue operazioni di rimozione).

    `additive=True` non toglie niente: è la voce che dice UN rapporto («la 12
    copre la 14») e non sta riscrivendo l'intera casella COPRE.
    """
    from . import authorship

    number = str(number or "").strip()
    node_id = str(node_id or "").strip()
    if not number and not node_id:
        raise OperazioniError("una scheda è di un'unità: manca il numero")
    recipe = scheda.recipe
    if recipe is None:
        raise OperazioniError(
            f"«{scheda.id}» è servita da una definizione YAML (la "
            f"sovrascrittura di sviluppo) e non dalla forma compilata: non ha "
            f"una ricetta, quindi nessuno sa che cosa le sue caselle siano nel "
            f"grafo. Si disegna e non si salva — `stratigraph-templates build` "
            f"e `./sync-schede.sh`.")
    unknown = sorted(k for k in values if k not in scheda._by_id)
    if unknown:
        raise OperazioniError(
            f"«{scheda.id}» non ha i campi {unknown}: una scheda compila le "
            f"caselle che lo standard dichiara, non altre.")

    ctx = _Context(section)
    entries = recipe.get("fields") or {}
    template_id = scheda.id

    # ── 1 · l'unità ─────────────────────────────────────────────────────────
    family = scheda.records()["family"]
    if node_id:
        existing, number = _unit_by_id(ctx, node_id, number)
    else:
        existing = _find_unit(ctx, number, family)
    unit_id = str(existing["id"]) if existing else mint_unit_id(number, family)
    out = Plan(unit_id=unit_id, number=number, lang=str(lang or "").strip(),
               name=str((existing or {}).get("name") or ""))
    current = {"field": ""}
    #: le rimozioni si RACCOLGONO e si mandano in fondo (decisione 9)
    removals: List[Tuple[str, str, Dict[str, Any]]] = []

    def drop(kind: str, **fields: Any) -> None:
        removals.append((current["field"], kind, fields))

    # s3Dgraphy dev28 (decision 12): the language a node is born in travels IN
    # THE OP and the producer decides it once — the form's (`lang`), else the
    # study's working language of this section, else `und` (not known, never
    # guessed). Read at arrival from each copy's study it could differ.
    from s3dgraphy.crdt import _section_language
    born_lang = out.lang or _section_language(section or {}) or "und"

    def op(kind: str, **fields: Any) -> Dict[str, Any]:
        from s3dgraphy import api
        if kind == "add_node":
            _born_in(fields.get("node"), ctx.nodes.get(str(fields.get("id"))),
                     born_lang)
        made = api.make_op(kind, ts=ts, **fields)
        out.ops.append(made)
        out.op_fields.append(current["field"])
        return made

    unit_recipe = recipe.get("unit") or {}
    decided = (unit_recipe.get("node_type") or {})
    decided_by = decided.get("decided_by")
    table = decided.get("table") or {}
    wanted_type = ""
    if decided_by and not _is_empty(values.get(decided_by)):
        row = table.get(str(values.get(decided_by)))
        if row is None:
            out.refused[decided_by] = (
                f"«{values.get(decided_by)}» non è un valore che decide il "
                f"tipo ({sorted(table)})")
        else:
            wanted_type = str(row.get("node_type") or "")

    is_stub = bool(existing and _mark(existing).get("stub"))
    if existing is None:
        if not create:
            raise OperazioniError(
                f"L'unità «{unit_id}» non è in questo grafo: non posso "
                f"aggiornare una scheda che non esiste. Creala prima.")
        out.node_type = wanted_type or DEFAULT_UNIT_TYPE
        if not wanted_type:
            out.notes.append(
                f"il tipo dell'unità non lo decide la scheda "
                f"({decided_by or 'nessun campo node_type'} vuoto): "
                f"{DEFAULT_UNIT_TYPE}, come a voce")
        node = {"id": unit_id, "node_type": out.node_type,
                "name": unit_name(scheda, values, number)}
        op("add_node", id=unit_id, node=node)
        ctx.add_node(node)
        out.created = True
    elif is_stub:
        # PROMOSSO: la sua scheda arriva adesso, e un `add_node` più recente
        # fonde e decide il tipo (decisione 1).
        out.node_type = wanted_type or str(existing.get("node_type") or DEFAULT_UNIT_TYPE)
        node = {"id": unit_id, "node_type": out.node_type,
                "name": unit_name(scheda, values, number)}
        op("add_node", id=unit_id, node=node)
        out.promoted = True
        out.notes.append(f"{unit_id} era segnata da un rapporto: ora ha la sua scheda")
    else:
        out.node_type = str(existing.get("node_type") or "")
        if wanted_type and wanted_type != out.node_type:
            out.notes.append(
                f"la scheda dice {wanted_type} ma {unit_id} è registrata come "
                f"{out.node_type}: il tipo si decide alla creazione e "
                f"un'operazione non lo cambia")

    # la lingua di un'unità che c'era non si corregge: se è un'altra, si conta
    declared = str(((existing or {}).get("data") or {}).get(LANG) or "").strip()
    if out.lang and declared and declared.lower() != out.lang.lower():
        out.lang_differs.append(unit_id)
        out.notes.append(
            f"{unit_id} è scritta in «{declared}» e la si sta compilando in "
            f"«{out.lang}»: la sua lingua non cambia")

    # quale definizione e quale versione l'ha compilata (audit B5b) — sull'unità,
    # o sull'OGGETTO DEL RECORD quando la scheda ne scrive uno per record (il
    # sacchetto, `per_record`): allora lo segna la sua casella, e l'unità resta
    # della scheda che l'ha descritta
    record_box = record_field(scheda)
    if not record_box:
        op("update_field", node_id=unit_id, field=f"data.{MARK}", value=scheda.ref)

    # ── 2 · i campi ─────────────────────────────────────────────────────────
    field_props: Dict[str, str] = {}
    # le proprietà già nel grafo, per `$field.<id>.prop` di un campo non toccato
    for node in ctx.nodes.values():
        mark = _mark(node)
        if mark.get("of") == unit_id and mark.get("field") and "index" not in mark:
            field_props.setdefault(str(mark["field"]), str(node["id"]))

    for fid in _ordered_fields(recipe, scheda, values):
        entry = entries.get(fid) or {}
        verdict = entry.get("verdict")
        ftype = str(scheda.field(fid).get("type") or "")
        raw = values.get(fid)
        if verdict == "identity":
            out.silent[fid] = "compone il nome dell'unità (identity)"
            continue
        if verdict == "none":
            blocked = entry.get("blocked_on") or {}
            out.silent[fid] = ("non entra nel grafo per la definizione"
                               + (f": {blocked.get('needs')}" if blocked.get("needs")
                                  else f" ({entry.get('reason')})" if entry.get("reason")
                                  else ""))
            continue
        if verdict == "node_type":
            out.silent[fid] = "decide il tipo dell'unità, alla creazione"
            continue
        if not entry.get("steps"):
            out.silent[fid] = ("la definizione non dice ancora che cosa sia nel "
                               "grafo: " + str(entry.get("open") or "open"))
            continue
        if isinstance(raw, dict) and concept_vocabulary_of(scheda, fid):
            # una casella di TESTO che un vocabolario può classificare (ICCD
            # 4.0.0, `definizione`): la parola scelta dal suggerimento arriva
            # come termine {concept, label}, il testo detto come stringa
            ftype = "term"
        try:
            value = _EMPTY if _is_empty(raw) else _normalise(ftype, raw)
        except OperazioniError as wrong:
            out.refused[fid] = str(wrong)
            continue
        if value is not _EMPTY and isinstance(value, list) and not value:
            value = _EMPTY
        # ── REGOLA 9 (E.D., 30 dicembre 2026, SF253b) ───────────────────────
        # Un rapporto stratigrafico proposto da un modello non si scrive
        # finché una persona non lo conferma, e lo scrive chi conferma: l'arco
        # porta `attributes.created_by` dell'operazione, cioè di chi firma. Una
        # casella di rapporto dichiarata `ai` non diventa un arco: resta da
        # confermare, e la persona la manda di nuovo a suo nome.
        if (verdict == "edge" and value is not _EMPTY
                and str((authored_by or {}).get(fid) or "") == authorship.AI):
            out.refused[fid] = ("un rapporto proposto da un modello aspetta una "
                                "persona: lo scrive chi lo conferma")
            continue
        before = len(out.ops)
        current["field"] = fid
        try:
            mine = len(removals)
            _expand(out, ctx, op, drop, scheda, fid, entry, value, values,
                    field_props, template_id, additive=additive)
        except OperazioniError as wrong:
            del out.ops[before:]
            del out.op_fields[before:]
            del removals[mine:]
            out.refused[fid] = str(wrong)
            continue
        out.written.append(fid)

    # ── 2ter · i rapporti senza casella, dal datamodel ─────────────────────
    said_relations: List[str] = []
    for edge_type, direction, other in relations or []:
        fid = f"{RELATION_PREFIX}{edge_type}"
        before = len(out.ops)
        current["field"] = fid
        try:
            _expand(out, ctx, op, drop, scheda, fid,
                    _relation_entry(scheda, edge_type, direction), [str(other)], values,
                    field_props, template_id, additive=True)
        except OperazioniError as wrong:
            del out.ops[before:]
            del out.op_fields[before:]
            out.refused[fid] = str(wrong)
            continue
        out.written.append(fid)
        said_relations.append(fid)

    # ── 2bis · le rimozioni, in fondo, tolto ciò che la lista stessa vuole ──
    added_edges = {(o["source"], o["edge_type"], o["target"])
                   for o in out.ops if o["op"] == "add_edge"}
    added_nodes = {o["id"] for o in out.ops if o["op"] == "add_node"}
    links = ctx.links_of(unit_id)
    for fid, kind, fields in removals:
        current["field"] = fid
        if kind == "remove_edge":
            triple = (fields["source"], fields["edge_type"], fields["target"])
            if triple in added_edges:
                continue
            other = fields["target"] if fields["source"] == unit_id else fields["source"]
            if any(other in ids for f, ids in links.items() if f != fid):
                continue          # un'altra casella ci punta ancora
        if kind == "remove_node" and fields.get("id") in added_nodes:
            continue
        op(kind, **fields)

    out.noop = {i for i, o in enumerate(out.ops) if _is_noop(ctx, o)}

    # ── 3 · chi ha composto ogni valore, accanto al valore ─────────────────
    current["field"] = "~authorship"
    marks = authorship.marks_for([f for f in out.written if f not in said_relations],
                                 authored_by, model=model)
    record_id = ctx.field_nodes.get(record_box, unit_id) if record_box else unit_id
    for key, mark in marks.items():
        op("update_field", node_id=record_id, field=f"data.{key}", value=mark)

    # ── 4 · DOVE È STATA SCRITTA LA DESCRIZIONE (14 novembre, CHNT) ─────────
    # Accanto al valore, nella stessa lista, come l'autorialità: l'insieme
    # delle posture da cui la descrizione dell'unità è stata scritta
    # (`app/unita.py` dice la fonte e quanto vale). Solo se la descrizione è
    # davvero cambiata: un salvataggio che la lascia com'era non la «scrive».
    from .unita import WRITTEN_IN, current_posture, merged
    posture = written_in or current_posture()
    wrote_description = any(
        o.get("op") == "update_field" and o.get("node_id") == unit_id
        and o.get("field") == "description" and i not in out.noop
        for i, o in enumerate(out.ops))
    if posture and wrote_description:
        before = ((ctx.nodes.get(unit_id) or {}).get("data") or {}).get(WRITTEN_IN)
        current["field"] = "~written_in"
        op("update_field", node_id=unit_id, field=f"data.{WRITTEN_IN}",
           value=merged(before, posture))
    return out


def _fallback_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """La voce di ripiego di una casella (`fallback`, stratigraph-templates
    SPEC §2.6) nella forma di una voce che conia la sua PropertyNode."""
    fb = entry.get("fallback") or {}
    return {"verdict": entry.get("verdict") or "property", "each": False,
            "resolve": fb.get("resolve") or {"$prop": {"mint": True}},
            "steps": fb.get("steps") or [], "property": fb.get("property") or {}}


def _host_in_graph(ctx: _Context, scheda: Scheda, unit_id: str,
                   ref: Any) -> Optional[str]:
    """La PropertyNode dell'unità che `$field.<id>.prop` nomina, quando c'è
    nel grafo senza essere stata coniata da quella casella: la proprietà del
    suo tipo (`property.property_type` della voce di <id>) appesa all'unità."""
    parts = str(ref or "").split(".")
    if len(parts) != 3 or parts[0] != "$field" or parts[2] != "prop":
        return None
    host = ((scheda.recipe or {}).get("fields") or {}).get(parts[1]) or {}
    ptype = (host.get("property") or {}).get("property_type")
    if not ptype or host.get("each"):
        return None
    for edge in ctx.edges:
        if edge.get("edge_type") != "has_property" or edge.get("source") != unit_id:
            continue
        node = ctx.nodes.get(str(edge.get("target"))) or {}
        kind = ((node.get("data") or {}).get("property_type") or node.get("name"))
        if node.get("node_type") == "property" and str(kind or "").lower() == ptype:
            return str(node["id"])
    return None


def _fallback_nodes(ctx: _Context, unit_id: str, fid: str,
                    fallback: Dict[str, Any]) -> List[Dict[str, Any]]:
    """I nodi di ripiego che la casella `fid` ha coniato su questa unità."""
    ptype = (fallback.get("property") or {}).get("property_type")
    out = []
    for node in ctx.nodes.values():
        mark = _mark(node)
        kind = (node.get("data") or {}).get("property_type")
        if mark.get("of") == unit_id and mark.get("field") == fid and kind == ptype:
            out.append(node)
    return out


def _fallback_text(ctx: _Context, scheda: Scheda, unit_id: str,
                   fid: str) -> Optional[Tuple[str, str]]:
    """`(id, testo)` del nodo di ripiego della casella `fid`, se c'è."""
    entry = ((scheda.recipe or {}).get("fields") or {}).get(fid) or {}
    fb = entry.get("fallback") or {}
    if not fb.get("moves_to_host"):
        return None
    for node in _fallback_nodes(ctx, unit_id, fid, fb):
        said = (node.get("data") or {}).get("value") or node.get("description")
        if said not in (None, ""):
            return str(node["id"]), str(said)
    return None


def _drop_fallback(ctx: _Context, drop, unit_id: str, fid: str,
                   fallback: Dict[str, Any]) -> None:
    for node in _fallback_nodes(ctx, unit_id, fid, fallback):
        for edge in ctx.edges_touching(str(node["id"])):
            drop("remove_edge", id=edge.get("id"), source=edge["source"],
                 edge_type=edge["edge_type"], target=edge["target"])
        drop("remove_node", id=str(node["id"]))


def _expand(out: Plan, ctx: _Context, op, drop, scheda: Scheda, fid: str,
            entry: Dict[str, Any], value: Any, values: Dict[str, Any],
            field_props: Dict[str, str], template_id: str, *,
            additive: bool = False) -> None:
    """Le operazioni di UN campo: ciò che deve esserci, e la rimozione di ciò
    che c'era e non c'è più."""
    unit_id = out.unit_id
    verdict = entry.get("verdict")
    each = bool(entry.get("each"))
    steps = entry.get("steps") or []
    resolve = entry.get("resolve") or {}
    items: List[Any] = [] if value is _EMPTY else (value if each else [value])

    # ── un arco verso un'altra unità (o un reperto) ─────────────────────────
    if verdict == "edge":
        spec = (resolve.get("$item") or {}).get("find") or {}
        kind = str(spec.get("kind") or "stratigraphic_unit")
        emit = steps[0]["emit"]
        symmetric = bool((entry.get("edge") or {}).get("symmetric"))
        wanted: Set[Tuple[str, str, str]] = set()
        cited: List[str] = []
        for item in items:
            target_id = _resolve_item(out, ctx, op, scheda, fid, kind, str(item),
                                      values)
            if target_id not in cited:
                cited.append(target_id)
            env = {"unit": unit_id, "item": target_id}
            source, target = _resolve(emit["source"], env), _resolve(emit["target"], env)
            if source == target:
                raise OperazioniError(f"l'unità {out.number} non può essere in "
                                      f"rapporto con se stessa")
            if symmetric:
                source, target = min(source, target), max(source, target)
            triple = (source, emit["edge_type"], target)
            if triple not in wanted:
                wanted.add(triple)
                _add_edge(op, ctx, *triple)
        # le unità che questa casella cita, per chi cerca `among` di loro
        # (DAL SACCHETTO fra i sacchetti delle unità del reperto)
        ctx.field_items[fid] = cited
        for edge in ([] if additive else
                     _edge_footprint(ctx, unit_id, emit, symmetric, kind)):
            triple = (edge["source"], edge["edge_type"], edge["target"])
            if triple not in wanted:
                drop("remove_edge", id=edge.get("id"), source=triple[0],
                     edge_type=triple[1], target=triple[2])
        return

    # ── un campo del nodo: `description`, o un ELEMENTO del nodo ───────────
    # (`definition` → `data.definition`, dichiarato dal datamodel dei nodi e
    # letto dalla ricetta: `entry.element`). `description` è una stringa;
    # l'elemento tiene il valore INTERO — un termine resta {concept, label},
    # senza le chiavi vuote (una parola detta a voce è {label}: nessun concetto
    # inventato).
    native = [s for s in steps if s["emit"]["op"] == "update_field"]
    if native and len(steps) == 1:
        emit = native[0]["emit"]
        # il nodo che la ricetta nomina: l'unità, o la proprietà coniata da
        # un'altra casella (`$field.definizione.prop`: l'INTERPRETAZIONE è la
        # descrizione della PropertyNode `definition`, ICCD 4.0.0)
        fallback = entry.get("fallback") or {}
        try:
            target = _resolve(emit.get("node_id") or "$unit",
                              {"unit": unit_id, "field_props": field_props})
        except _Missing:
            # l'ospite che un'altra casella conierebbe può esserci già senza
            # il nostro marchio (una definizione da un GraphML di EM, da
            # EMStudio): la ricetta 4.0.0 lo dice, «or the unit's existing
            # `definition`»
            target = _host_in_graph(ctx, scheda, unit_id, emit.get("node_id"))
            if target is not None:
                field_props.setdefault(
                    str(emit.get("node_id")).split(".")[1], target)
        if target is None:
            if fallback:
                # E.D., 30 novembre 2026: un'interpretazione SENZA definizione è
                # accettata. La ricetta (ICCD 4.1.0) dice dove: una PropertyNode
                # sua sull'unità (`interpretation`), che s3dgraphy.definition
                # legge come interpretazione quando la definizione non c'è.
                _expand(out, ctx, op, drop, scheda, fid, _fallback_entry(entry),
                        value, values, field_props, template_id, additive=additive)
                return
            if value is _EMPTY:
                return            # niente da svuotare dove niente c'è
            needs = str(emit.get("node_id") or "").split(".")[1:2]
            raise OperazioniError(
                f"va scritta sulla casella «{needs[0] if needs else '?'}», che "
                f"non c'è ancora: compila prima quella")
        if fallback.get("moves_to_host"):
            # l'ospite c'è: l'interpretazione sta lì, e quella scritta prima
            # sul nodo di ripiego non resta in un secondo posto
            _drop_fallback(ctx, drop, unit_id, fid, fallback)
        if value is _EMPTY:
            if target != unit_id:
                # la descrizione della proprietà torna il suo valore: senza
                # interpretazione, non vuota (s3dgraphy.definition)
                host = ctx.nodes.get(str(target)) or {}
                back = ((host.get("data") or {}).get("value"))
                if back not in (None, ""):
                    op("update_field", node_id=target, field=emit["field"],
                       value=str(back))
                return
            op("update_field", node_id=unit_id, field=emit["field"], remove=True)
        else:
            said = _resolve(emit["value"], {"unit": unit_id, "value": value})
            if entry.get("element"):
                said = ({k: v for k, v in said.items() if not _is_empty(v)}
                        if isinstance(said, dict) else said)
            else:
                said = _text(said)
            op("update_field", node_id=target, field=emit["field"], value=said)
        return

    minted_key = "$prop" if "$prop" in resolve else (
        "$node" if (resolve.get("$node") or {}).get("mint") else None)

    # ── una PropertyNode (o un nodo di contenuto) coniata per il campo ─────
    if minted_key:
        wanted_ids: Set[str] = set()
        prop_info = entry.get("property") or {}
        # L'OSPITE (E.D., 23 dicembre 2026): la proprietà si appende all'unità,
        # o al nodo che un'altra casella nomina (`attaches_to: field:<id>`, il
        # sacchetto di CONTENITORE): allora è DI QUEL nodo — il suo id, il suo
        # segno, e ciò che si toglie riscrivendo la casella è solo suo
        host = _host_of(entry, ctx, unit_id)
        for index, item in enumerate(items):
            minted = f"{host}::{fid}" + (f"::{index}" if each else "")
            wanted_ids.add(minted)
            mark: Dict[str, Any] = {"template": template_id, "field": fid,
                                    "of": host}
            if each:
                mark["index"] = index
            env: Dict[str, Any] = {"unit": unit_id, "value": item, "item": item,
                                   "field_props": field_props,
                                   "field_nodes": ctx.field_nodes,
                                   minted_key[1:]: minted}
            concept_spec = prop_info.get("concept") or {}
            chosen = _concept_of(item) if concept_spec else {}
            if concept_spec and not ftype_is_term(scheda, fid):
                # una casella di TESTO classificabile: il valore è il testo
                # (la parola del termine, se è stato scelto un termine)
                env["value"] = chosen.get("label") or _text(item)
                if chosen.get("concept"):
                    mark["concept_chosen"] = True
            if isinstance(item, dict) and ftype_is_term(scheda, fid):
                if not item.get("concept"):
                    # una parola senza concetto (SPEC §3 `uncontrolled_string`)
                    env["value"] = {**item, "concept": item.get("label")}
                    mark["uncontrolled"] = True
                if item.get("label"):
                    mark["label"] = item["label"]
            if each and isinstance(item, dict) and ftype_of(scheda, fid) == "term_list":
                # UN TERMINE IN LISTA (ICCD 5.0.0, COLORE): come il termine
                # solo, una parola senza concetto si scrive per quel che è
                # (`uncontrolled`) — e una riga può dire la CONDIZIONE in cui è
                # stata letta (`row_element`, SPEC §2.4): un valore del suo
                # vocabolario, o niente
                if not item.get("concept"):
                    env["item"] = {**item, "concept": item.get("label")}
                    mark["uncontrolled"] = True
                if item.get("label"):
                    mark["label"] = item["label"]
                _check_row_elements(scheda, fid, item)
            elif each and isinstance(item, dict):
                if item.get("label"):
                    mark["label"] = item["label"]
                _check_row_elements(scheda, fid, item)
                if _is_empty(item.get("qualia")):
                    default = (entry.get("defaults") or {}).get("$item.qualia")
                    fallback = default or prop_info.get("box") or fid
                    env["item"] = {**item, "qualia": fallback}
                    mark["qualia_missing"] = True
            anchored = [s for s in steps if "$anchor." in str(s["emit"].get("source"))]
            if anchored:
                mark["anchor"] = str(anchored[0]["emit"]["source"]).split(".", 1)[1]
            try:
                resolved = [(s, _resolve(s["emit"], env)) for s in steps]
            except _Missing as missing:
                raise OperazioniError(
                    f"la ricetta aggancia questo campo a {missing}, che non c'è "
                    f"(compila prima quel campo)") from None
            for step, emitted in resolved:
                if emitted["op"] == "add_node":
                    node = dict(emitted["node"])
                    data = dict(node.get("data") or {})
                    if concept_spec:
                        # `data.concept`: il termine come è arrivato — mai la
                        # parola promossa a concetto (`uncontrolled` sopra
                        # serve alla descrizione di una qualia, non qui)
                        data.pop("concept", None)
                        if chosen.get("concept"):
                            data["concept"] = chosen
                        elif ftype_is_term(scheda, fid) and chosen:
                            data["concept"] = chosen
                    before_node = ctx.nodes.get(minted) or {}
                    before_data = before_node.get("data") or {}
                    described_by = prop_info.get("described_by")
                    if (described_by and described_by not in values
                            and before_node.get("description") not in
                            (None, "", before_data.get("value"))):
                        # l'interpretazione già scritta resta: riscrivere la
                        # definizione non la cancella
                        node["description"] = before_node["description"]
                    elif described_by and described_by not in values:
                        # ICCD 4.1.0: l'interpretazione scritta PRIMA della
                        # definizione, sul nodo di ripiego, passa qui (la
                        # description di questa proprietà) e quel nodo si toglie
                        moved = _fallback_text(ctx, scheda, unit_id, described_by)
                        if moved is not None:
                            node["description"] = moved[1]
                            fb = ((scheda.recipe or {}).get("fields", {})
                                  .get(described_by) or {}).get("fallback") or {}
                            _drop_fallback(ctx, drop, unit_id, described_by, fb)
                    node["data"] = {**data, MARK: mark}
                    value_follows = description_follows = None
                    if before_node and not described_by:
                        said = node.get("description")
                        if (before_node.get("node_type") == "property"
                                and "value" not in data
                                and not _is_empty(before_data.get("value"))
                                and isinstance(said, str) and said.strip()):
                            # IL VALORE IN DUE POSTI: la scheda lo scrive nella
                            # descrizione; una proprietà scritta da s3Dgraphy
                            # (EMStudio) lo tiene anche in `data.value`, e lì la
                            # libreria lo legge. Riscriverne solo la descrizione
                            # lascerebbe il valore di prima a chi legge `value`.
                            node["data"]["value"] = said
                            if said != before_data.get("value"):
                                # un campo col suo orologio: un `add_node` che
                                # fonde non vince su un `data.value` più recente
                                value_follows = said
                        # il motivo accanto al valore resta (MICRO-LOS1):
                        # «1400 — perché» con 1450 diventa «1450 — perché»
                        node["description"] = keep_reason(before_node, said)
                        if ((value_follows is not None or reason_of(before_node)[1])
                                and node["description"] != before_node.get("description")):
                            description_follows = node["description"]
                    if concept_spec and before_node:
                        # la proprietà c'è già: si cambia CAMPO PER CAMPO, con
                        # l'orologio al millisecondo di `update_field` — un
                        # `add_node` che fonde decide allo stesso secondo per
                        # valore, e il termine scelto con un tocco subito dopo
                        # la dettatura poteva perdere contro il testo detto
                        from s3dgraphy.crdt import get_field
                        for name, said in (("description", node.get("description")),
                                           ("data.value", data.get("value"))):
                            if name == "description" and described_by in values:
                                continue      # la scrive la sua casella, dopo
                            if said not in (None, "") and said != get_field(before_node, name):
                                op("update_field", node_id=minted, field=name, value=said)
                        if data.get("concept"):
                            if data["concept"] != before_data.get("concept"):
                                op("update_field", node_id=minted,
                                   field="data.concept", value=data["concept"])
                        elif before_data.get("concept"):
                            # il testo nuovo non porta il termine di prima
                            op("update_field", node_id=minted, field="data.concept",
                               remove=True)
                        merged_node = dict(before_node)
                        merged_node["description"] = node.get("description")
                        merged_node["data"] = {**before_data, **node["data"]}
                        if not data.get("concept"):
                            merged_node["data"].pop("concept", None)
                        ctx.add_node(merged_node)
                        continue
                    op("add_node", id=minted, node=node)
                    if value_follows is not None:
                        op("update_field", node_id=minted, field="data.value",
                           value=value_follows)
                    if description_follows is not None:
                        op("update_field", node_id=minted, field="description",
                           value=description_follows)
                    if before_node and each and ftype_of(scheda, fid) == "term_list":
                        # il termine di una riga che c'era (7.5YR 4/3 → 5/4):
                        # un campo con il suo orologio, come per la definizione
                        # — un `add_node` che fonde nello stesso secondo decide
                        # per valore
                        if node.get("description") != before_node.get("description"):
                            op("update_field", node_id=minted, field="description",
                               value=node.get("description"))
                    if before_node:
                        # la condizione di una riga che c'era (umido → asciutto,
                        # o non più detta): un campo, con il suo orologio —
                        # un `add_node` che fonde non toglie una chiave
                        for path in row_element_paths(entry):
                            key = path.split(".", 1)[1]
                            now, was = data.get(key), before_data.get(key)
                            if now == was:
                                continue
                            if _is_empty(now):
                                op("update_field", node_id=minted, field=path, remove=True)
                                node["data"].pop(key, None)
                            else:
                                op("update_field", node_id=minted, field=path, value=now)
                    ctx.add_node(node)
                elif emitted["op"] == "add_edge":
                    _add_edge(op, ctx, emitted["source"], emitted["edge_type"],
                              emitted["target"])
        if not each and wanted_ids:
            field_props[fid] = next(iter(wanted_ids))
        # ciò che questo campo aveva coniato e non conia più
        for node in list(ctx.nodes.values()):
            mark = _mark(node)
            if (mark.get("of") == host and mark.get("field") == fid
                    and str(node["id"]) not in wanted_ids):
                for edge in ctx.edges_touching(str(node["id"])):
                    drop("remove_edge", id=edge.get("id"), source=edge["source"],
                         edge_type=edge["edge_type"], target=edge["target"])
                drop("remove_node", id=str(node["id"]))
        if host != unit_id:
            # sul nodo di un'altra casella ci possono essere righe scritte da
            # un'altra porta (la migrazione di s3Dgraphy: gli stessi conteggi,
            # senza segno): sono di questa casella, e la casella riscritta le
            # sostituisce invece di affiancarle
            for node in _unsigned_rows(ctx, entry, host):
                if str(node["id"]) in wanted_ids:
                    continue
                for edge in ctx.edges_touching(str(node["id"])):
                    drop("remove_edge", id=edge.get("id"), source=edge["source"],
                         edge_type=edge["edge_type"], target=edge["target"])
                drop("remove_node", id=str(node["id"]))
        return

    # ── un nodo di contesto, trovato o creato, e l'arco verso di lui ───────
    from .contract import stable_id

    spec_tmpl = (resolve.get("$node") or {}).get("find") or {}
    among = spec_tmpl.get("among") if isinstance(spec_tmpl.get("among"), dict) else None
    node_step = next((s for s in steps if s["emit"]["op"] == "add_node"), None)
    edge_step = next((s for s in steps if s["emit"]["op"] == "add_edge"), None)
    born_steps: List[Dict[str, Any]] = []
    if among:
        # con `among` l'arco della casella è quello SENZA `when`; gli altri
        # (`when: created`) legano il nodo appena nato dove lo si è cercato
        # (il sacchetto nuovo `collected_from` la prima unità del reperto)
        edge_step = next((s for s in steps if s["emit"]["op"] == "add_edge"
                          and not s.get("when")), edge_step)
        born_steps = [s for s in steps if s["emit"]["op"] == "add_edge"
                      and s.get("when") == "created" and s is not edge_step]
    wanted_targets: Set[str] = set()
    for item in items:
        env = {"unit": unit_id, "value": item, "item": item}
        spec: Dict[str, Any] = {}
        for key, sub in spec_tmpl.items():
            if key == "among":
                continue
            try:
                resolved = _resolve(sub, env)
            except _Missing:
                continue
            spec[key] = _text(resolved) if key in ("name", "url", "id") else resolved
        spec = {k: v for k, v in spec.items() if not _is_empty(v)}
        where_from: List[str] = []
        if among:
            where_from = _among_of(ctx, scheda, unit_id, among)
            if not where_from:
                of = str(among.get("target") or "").split(".")
                box = of[1] if len(of) > 2 else ""
                raise OperazioniError(
                    f"«{_text(item)}» si cerca fra i nodi delle unità della casella "
                    f"«{box}», che non ne cita nessuna: compila prima quella"
                    if box else f"«{_text(item)}» non ha un'unità a cui legarsi")
            found = _find_among(ctx, spec, among, where_from)
        else:
            found = _find_node(ctx, spec, fid, template_id,
                               by_field="id" not in spec_tmpl)
        record_mark = ({**scheda.ref, "field": fid} if entry.get("per_record") else None)
        if found is not None:
            node_id = str(found["id"])
            if record_mark is not None and _mark(found) != record_mark:
                # il record si segna sul suo oggetto (il sacchetto), non sull'unità
                op("update_field", node_id=node_id, field=f"data.{MARK}", value=record_mark)
        else:
            node_id = (_mint_found_id(spec, fid) if not among else
                       stable_id(str(spec.get("node_type") or ""), where_from[0],
                                 str(spec.get("name") or "")))
            if node_step is not None:
                env["node"] = node_id
                node = dict(_resolve(node_step["emit"]["node"], env))
                mark = record_mark or {"template": template_id, "field": fid}
                if isinstance(item, dict) and item.get("ref"):
                    mark["ref"] = item["ref"]
                node["data"] = {**(node.get("data") or {}), MARK: mark}
                op("add_node", id=node_id, node=node)
                ctx.add_node(node)
                for step in born_steps:
                    emitted = _resolve(step["emit"], {**env, "among": where_from[0]})
                    _add_edge(op, ctx, emitted["source"], emitted["edge_type"],
                              emitted["target"])
        wanted_targets.add(node_id)
        if not each:
            ctx.field_nodes[fid] = node_id
        if edge_step is not None:
            env["node"] = node_id
            emitted = _resolve(edge_step["emit"], env)
            _add_edge(op, ctx, emitted["source"], emitted["edge_type"],
                      emitted["target"])
    if edge_step is not None:
        emit = edge_step["emit"]
        outgoing = emit["source"] == "$unit"
        node_type = spec_tmpl.get("node_type")
        shared = _rivals(scheda, emit["edge_type"], node_type) > 1
        before_links = ctx.links_of(unit_id).get(fid)
        if shared:
            # decisione 8: il ruolo, tenuto dall'unità
            if wanted_targets:
                op("update_field", node_id=unit_id, field=f"data.{LINKS}.{fid}",
                   value=sorted(wanted_targets))
            elif before_links is not None:
                op("update_field", node_id=unit_id, field=f"data.{LINKS}.{fid}",
                   remove=True)
        for edge in ([] if entry.get("per_record") else list(ctx.edges)):
            # `per_record`: un altro valore è un altro record della stessa unità
            # (un altro sacchetto), e i nodi degli altri record restano
            if edge.get("edge_type") != emit["edge_type"]:
                continue
            if (edge.get("source") if outgoing else edge.get("target")) != unit_id:
                continue
            other_id = edge.get("target") if outgoing else edge.get("source")
            other = ctx.nodes.get(str(other_id))
            if other is None or other.get("node_type") != node_type:
                continue
            if other_id in wanted_targets:
                continue
            if before_links is not None:
                if other_id not in before_links:
                    continue
            elif not _belongs_to(other, fid, template_id, scheda, emit, node_type,
                                 by_edge=bool(among)):
                continue
            drop("remove_edge", id=edge.get("id"), source=edge["source"],
                 edge_type=edge["edge_type"], target=edge["target"])


def _is_noop(ctx: _Context, op: Dict[str, Any]) -> bool:
    """Questa operazione, applicata allo stato LETTO, lo lascerebbe com'è?"""
    from s3dgraphy.crdt import canonical, field_tombstone, get_field

    kind = op["op"]
    if kind == "add_edge":
        return (op["source"], op["edge_type"], op["target"]) in ctx.before_edges
    if kind == "update_field":
        node = ctx.before_nodes.get(str(op["node_id"]))
        if node is None:
            return False
        gone = field_tombstone(node, op["field"]) is not None
        if op.get("remove"):
            return gone or get_field(node, op["field"]) in (None, "")
        return (not gone and canonical(get_field(node, op["field"]))
                == canonical(op.get("value")))
    if kind == "add_node":
        node = ctx.before_nodes.get(str(op["id"]))
        if node is None:
            return False
        payload = op.get("node") or {}
        if payload.get("node_type") and payload["node_type"] != node.get("node_type"):
            return False
        for key in ("name", "description"):
            if key in payload and canonical(payload[key]) != canonical(node.get(key)):
                return False
        mine = node.get("data") or {}
        return all(canonical(v) == canonical(mine.get(k))
                   for k, v in (payload.get("data") or {}).items())
    return False


def ftype_is_term(scheda: Scheda, fid: str) -> bool:
    return str(scheda.field(fid).get("type") or "") == "term"


def ftype_of(scheda: Scheda, fid: str) -> str:
    try:
        return str(scheda.field(fid).get("type") or "")
    except Exception:
        return ""


def row_element_paths(entry: Dict[str, Any]) -> List[str]:
    """Gli elementi che una RIGA porta sul suo nodo (`property.row_element`
    della ricetta, SPEC §2.4): `["data.reading_condition"]` per COLORE di ICCD
    5.0.0. L'indirizzo è quello della ricetta (`em_json`)."""
    found = (entry.get("property") or {}).get("row_element") or {}
    return [str((spec or {}).get("em_json") or f"data.{name}")
            for name, spec in found.items()]


def _check_row_elements(scheda: Scheda, fid: str, item: Dict[str, Any]) -> None:
    """Una condizione che il vocabolario della riga non ha non si scrive."""
    from .scheda import row_element_values
    spec_f = scheda.field(fid)
    declared = spec_f.get("row_elements") or (spec_f.get("graph") or {}).get("row_element") or {}
    for name, spec in declared.items():
        said = item.get(name)
        if _is_empty(said):
            continue
        values = row_element_values(str((spec or {}).get("scheme") or ""), "en")
        if values and str(said) not in {v["key"] for v in values}:
            raise OperazioniError(
                f"«{said}» non è un valore di {spec.get('scheme')} "
                f"({', '.join(v['key'] for v in values)})")


def row_elements_from_words(scheda: Scheda, fid: str, words: str,
                            lang: str) -> Dict[str, str]:
    """Le parole che qualificano una riga detta a voce («allo stato umido»)
    lette come gli elementi della riga (`{"reading_condition": "moist"}`).

    Dalle etichette e dai sinonimi (skos:altLabel) del vocabolario dell'elemento:
    nessuna lista di parole nel codice. Prima la frase intera, poi un'etichetta
    a parole intere dentro la frase, la più lunga; altrimenti niente."""
    from .scheda import row_element_values
    try:
        spec_f = scheda.field(fid)
        declared = (spec_f.get("row_elements")
                    or (spec_f.get("graph") or {}).get("row_element") or {})
    except Exception:
        return {}
    said = re.sub(r"\s+", " ", str(words or "").strip().lower())
    if not said:
        return {}
    out: Dict[str, str] = {}
    for name, spec in declared.items():
        best: Optional[Tuple[int, str]] = None
        for value in row_element_values(str((spec or {}).get("scheme") or ""), lang):
            for word in [value.get("label")] + list(value.get("altLabels") or []):
                word = re.sub(r"\s+", " ", str(word or "").strip().lower())
                if not word:
                    continue
                if word == said:
                    best = (10_000, value["key"])
                    break
                if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", said):
                    if best is None or len(word) > best[0]:
                        best = (len(word), value["key"])
            if best and best[0] == 10_000:
                break
        if best:
            out[name] = best[1]
    return out


def concept_vocabulary_of(scheda: Scheda, fid: str) -> Dict[str, str]:
    """Lo schema che PUÒ classificare una casella di testo (SPEC, `concept_scheme`
    → `concept_vocabulary` del campo e `property.concept` della ricetta), o {}."""
    try:
        spec = scheda.field(fid)
    except Exception:
        return {}
    found = spec.get("concept_vocabulary") or {}
    return dict(found) if isinstance(found, dict) and found.get("scheme") else {}


def _concept_of(item: Any) -> Dict[str, str]:
    """Il termine così com'è arrivato, senza chiavi vuote e senza un concetto
    inventato: una parola senza URI resta {label}."""
    if not isinstance(item, dict):
        return {}
    return {k: str(item[k]).strip() for k in ("concept", "label")
            if str(item.get(k) or "").strip()}


def _belongs_to(node: Dict[str, Any], fid: str, template_id: str,
                scheda: Scheda, emit: Dict[str, Any], node_type: str,
                by_edge: bool = False) -> bool:
    """Un nodo di contesto raggiunto dall'unità: è di QUESTO campo?

    Dal segno, se c'è. Senza segno (creato da un'altra porta), solo se questo
    è l'unico campo della definizione che produce quell'arco verso quel tipo:
    altrimenti non si sa, e un arco che non si sa di chi sia non si toglie.

    `by_edge` (una casella con `among`, E.D. 23 dicembre 2026): il nodo ha
    una vita sua — il sacchetto lo scrive la sua scheda — e la casella
    possiede l'ARCO, non il nodo: decide solo quante caselle producono
    quell'arco verso quel tipo.
    """
    mark = _mark(node)
    if by_edge:
        return _rivals(scheda, emit["edge_type"], node_type) <= 1
    if mark.get("field"):
        return mark.get("field") == fid and mark.get("template") == template_id
    return _rivals(scheda, emit["edge_type"], node_type) <= 1


def _rivals(scheda: Scheda, edge_type: str, node_type: Any) -> int:
    """Quante caselle della definizione producono `edge_type` verso `node_type`."""
    rivals = 0
    for other in (scheda.recipe.get("fields") or {}).values():
        if (other.get("node") or {}).get("node_type") != node_type:
            continue
        if any((s.get("emit") or {}).get("op") == "add_edge"
               and (s.get("emit") or {}).get("edge_type") == edge_type
               for s in other.get("steps") or []):
            rivals += 1
    return rivals


def _edge_footprint(ctx: _Context, unit_id: str, emit: Dict[str, Any],
                    symmetric: bool, kind: str) -> List[Dict[str, Any]]:
    """Gli archi di questo campo che ci sono già: stesso tipo, l'unità allo
    stesso capo, e dall'altro capo qualcosa del tipo giusto."""
    out = []
    unit_is_source = emit["source"] == "$unit"
    # UN LETTORE riconosce ogni grafia che il datamodel accetta (`spellings`):
    # un `is_bonded_to` di un grafo vecchio È la casella SI LEGA A. Chi
    # scrive, scrive la canonica — e riscrivendo la casella la grafia vecchia
    # esce e la canonica entra.
    names = spellings(emit["edge_type"])
    for edge in ctx.edges:
        if edge.get("edge_type") not in names:
            continue
        ends = (edge.get("source"), edge.get("target"))
        if symmetric:
            if unit_id not in ends:
                continue
            other = ends[1] if ends[0] == unit_id else ends[0]
        else:
            if (ends[0] if unit_is_source else ends[1]) != unit_id:
                continue
            other = ends[1] if unit_is_source else ends[0]
        node = ctx.nodes.get(str(other))
        if node is None:
            continue
        if kind == "stratigraphic_unit" and not _is_unit(node):
            continue
        out.append(edge)
    return out


def _add_edge(op, ctx: _Context, source: str, edge_type: str, target: str) -> None:
    from .tools import edge_id_for

    edge = {"id": edge_id_for(source, edge_type, target), "source": source,
            "edge_type": edge_type, "target": target}
    op("add_edge", **edge)
    if not any((e.get("source"), e.get("edge_type"), e.get("target"))
               == (source, edge_type, target) for e in ctx.edges):
        ctx.edges.append(edge)


def _resolve_item(out: Plan, ctx: _Context, op, scheda: Scheda, fid: str,
                  kind: str, item: str, values: Dict[str, Any]) -> str:
    """L'altra unità di un rapporto, per chiave umana nel contesto; o uno stub."""
    from .contract import stable_id
    from .tools import NotAUnitNumber, unit_id_for, unit_number

    if kind == "stratigraphic_unit":
        # «US1», «us 1» e «1» sono la stessa unità; ciò che non è un numero si
        # rifiuta con la frase invece di diventare lo stub `USUS1`
        try:
            item = unit_number(item, scheda)
        except NotAUnitNumber as wrong:
            raise OperazioniError(str(wrong)) from None
        found = _find_unit(ctx, item, exclude=out.unit_id)
        if found is not None:
            return str(found["id"])
        stub_id = unit_id_for(item)
        name = unit_name(scheda, values, item)
    else:
        for node in ctx.nodes.values():
            if str(node.get("name") or "").strip() == item:
                return str(node["id"])
        stub_id = stable_id(kind, item)
        name = item
    stub = {"id": stub_id, "node_type": STUB_TYPES.get(kind, DEFAULT_UNIT_TYPE),
            "name": name,
            "data": {MARK: {"stub": True, "kind": kind, "declared_by": out.unit_id,
                            "field": fid, "template": scheda.id}}}
    op("add_node", id=stub_id, node=stub)
    ctx.add_node(stub)
    out.stubs.append({"id": stub_id, "kind": kind, "name": name, "field": fid})
    return stub_id


# ── IL RITORNO: dal nodo dell'unità, attraverso la stessa ricetta, ai valori ─

def values_from_graph(scheda: Scheda, section: Optional[Dict[str, Any]],
                      unit_id: str, lens: bool = False,
                      record: str = "") -> Dict[str, Any]:
    """La lettura inversa (audit B4): ciò che la scheda mostra riaprendo l'unità.

    Attraversa i verdetti al contrario, con la STESSA ricetta che li ha scritti:
    il campo nativo dal campo del nodo, le proprietà dai nodi coniati col segno
    del campo, i nodi di contesto dagli archi, i rapporti dagli archi con
    l'unità al capo giusto. Ciò che la definizione tiene fuori dal grafo
    (`none`, `open`) NON torna, e si dice in `silent`.

    **LA LENTE (`lens=True`, 2026-10-26).** Leggere un'unità con una scheda che
    NON l'ha scritta — la US 3014 compilata con l'ICCD, letta con la scheda del
    DAI. Il campo nativo, l'elemento del nodo (`data.definition`) e gli archi
    sono indirizzi del GRAFO e si leggono uguali; le proprietà invece portano il
    segno del campo che le ha coniate (`consistenza`, non `consistency`). Con la
    lente, un campo che non trova proprietà col proprio segno prende quelle
    appese all'unità (`has_property`) con la STESSA qualia, se nessun campo di
    questa scheda le ha già prese. Non si traduce niente: dove le due schede
    scrivono qualia diverse il campo resta vuoto — ed è il buco che la lente
    deve far vedere.

    **UN RECORD PER OGGETTO (`record`, E.D. 23 dicembre 2026).** Una scheda
    che scrive un oggetto per record (il sacchetto, `per_record`) si rilegge
    UN oggetto alla volta: quello nominato da `record` (il suo nome o il suo
    id), o il primo per nome. `records` dice quali ci sono, `record` quale si
    è letto; le caselle appese a lui (`$field.<id>.node`) leggono le sue
    proprietà, anche quelle senza segno (la migrazione di s3Dgraphy).

    **CIÒ CHE NESSUN CAMPO LEGGE (2026-09-28).** Una voce con una qualia FISSA
    (`property.property_type`) prende col proprio segno solo le proprietà di
    quella qualia: un nodo col segno del campo ma un'altra `property_type` è
    l'affermazione di un'altra versione della definizione (la US ICCD fino alla
    1.0.2 scriveva `formazione_natura` come `formation_mode` = «naturale», la
    2.0.0 come `origin_type` = `natural`), e mostrarlo nella casella nuova
    sarebbe tradurlo. Con la lente, le proprietà dell'unità che nessun campo ha
    letto tornano in `unread` — qualia, valore, campo che le ha scritte: non si
    perdono, si dicono. Senza lente la lettura si fa con la versione che
    l'unità dichiara, e il problema non si pone.
    """
    from . import authorship
    from .tools import number_of_node
    from s3dgraphy.crdt import get_field

    if scheda.recipe is None:
        raise OperazioniError(f"«{scheda.id}» non è compilata: non ha una ricetta "
                              f"con cui rileggere")
    ctx = _Context(section)
    unit = ctx.nodes.get(unit_id)
    if unit is None:
        raise OperazioniError(f"L'unità «{unit_id}» non è in questo grafo.")
    entries = scheda.recipe.get("fields") or {}
    values: Dict[str, Any] = {}
    silent: Dict[str, str] = {}
    #: il motivo scritto accanto al valore di una proprietà (MICRO-LOS1): la
    #: casella mostra il valore, la pagina il motivo, e salvare non lo toglie
    reasons: Dict[str, List[str]] = {}

    def number_of(node: Dict[str, Any]) -> str:
        return number_of_node(node) or str(node.get("name") or node.get("id"))

    # le proprietà coniate per questa unità, raggruppate per campo
    minted: Dict[str, List[Dict[str, Any]]] = {}
    for node in ctx.nodes.values():
        mark = _mark(node)
        if mark.get("of") == unit_id and mark.get("field"):
            minted.setdefault(str(mark["field"]), []).append(node)
    for rows in minted.values():
        rows.sort(key=lambda n: int(_mark(n).get("index") or 0))

    # LA LENTE: le proprietà dell'unità per qualia, meno quelle che un campo di
    # QUESTA scheda ha già coniato col proprio segno
    by_qualia: Dict[str, List[Dict[str, Any]]] = {}
    if lens:
        own = {str(f.get("id")) for f in scheda.fields}
        claimed = {str(n.get("id")) for fid in own for n in minted.get(fid, [])}
        for edge in ctx.edges:
            if edge.get("edge_type") != "has_property" or edge.get("source") != unit_id:
                continue
            node = ctx.nodes.get(str(edge.get("target")))
            if not node or str(node.get("id")) in claimed:
                continue
            qualia = (node.get("data") or {}).get("property_type") or node.get("name")
            if qualia:
                by_qualia.setdefault(str(qualia), []).append(node)
        for rows in by_qualia.values():
            rows.sort(key=lambda n: (str(_mark(n).get("field") or ""),
                                     int(_mark(n).get("index") or 0)))

    def borrowed(entry: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Per la lente: le proprietà della qualia che la voce conia."""
        prop = entry.get("property") or {}
        qualia = prop.get("property_type") or (entry.get("defaults") or {}).get("$item.qualia")
        return list(by_qualia.get(str(qualia), [])) if qualia else []

    def own(entry: Dict[str, Any], nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Col segno del campo, solo le proprietà della qualia fissa della voce."""
        fixed = (entry.get("property") or {}).get("property_type")
        if not fixed:
            return nodes
        return [n for n in nodes
                if ((n.get("data") or {}).get("property_type") or fixed) == fixed]

    used: Set[str] = set()

    # L'OGGETTO DEL RECORD (il sacchetto): quelli dell'unità, e quello letto
    record_box = record_field(scheda)
    records: Dict[str, List[str]] = {}
    chosen: Optional[Dict[str, Any]] = None
    if record_box:
        find = (((entries.get(record_box) or {}).get("resolve") or {}).get("$node")
                or {}).get("find") or {}
        among = find.get("among") or {}
        mine = [ctx.nodes[str(e.get("source"))] for e in ctx.edges
                if e.get("edge_type") == among.get("edge_type")
                and e.get("target") == unit_id and str(e.get("source")) in ctx.nodes
                and ctx.nodes[str(e.get("source"))].get("node_type") == find.get("node_type")]
        mine = sorted({str(n["id"]): n for n in mine}.values(),
                      key=lambda n: _natural_key(str(n.get("name") or "")))
        records[record_box] = [str(n.get("name") or n["id"]) for n in mine]
        chosen = next((n for n in mine if record and (str(n["id"]) == record
                                                      or _same_name(n.get("name"), record))),
                      None if record else (mine[0] if mine else None))

    for f in scheda.fields:
        fid = str(f.get("id"))
        ftype = str(f.get("type") or "")
        entry = entries.get(fid) or {}
        verdict = entry.get("verdict")
        steps = entry.get("steps") or []
        resolve = entry.get("resolve") or {}
        if fid == record_box:
            if chosen is not None:
                values[fid] = str(chosen.get("name") or "")
            continue
        hosted = next((str((s.get("emit") or {}).get("source")).split(".")[1]
                       for s in steps
                       if str((s.get("emit") or {}).get("source") or "").startswith("$field.")
                       and str((s.get("emit") or {}).get("source")).endswith(".node")), None)
        if hosted is not None:
            if hosted != record_box or chosen is None:
                continue
            host = str(chosen["id"])
            nodes = sorted((n for n in ctx.nodes.values()
                            if _mark(n).get("of") == host and _mark(n).get("field") == fid),
                           key=lambda n: int(_mark(n).get("index") or 0))
            nodes = nodes or _unsigned_rows(ctx, entry, host)
            if nodes:
                rows = [_row_of(entry, n) if entry.get("each")
                        else _typed(ftype, n.get("description")) for n in nodes]
                values[fid] = rows if entry.get("each") else rows[0]
            continue
        if verdict == "identity":
            if fid == scheda.unit_field or len(scheda.human_key) == 1:
                values[fid] = number_of(unit)
            continue
        if verdict == "node_type":
            for option, row in (entry.get("table") or {}).items():
                if row.get("node_type") == unit.get("node_type"):
                    values[fid] = option
            continue
        if verdict == "none" or not steps:
            silent[fid] = "non è nel grafo per la definizione"
            continue
        if verdict == "edge":
            emit = steps[0]["emit"]
            kind = str(((resolve.get("$item") or {}).get("find") or {}).get("kind")
                       or "stratigraphic_unit")
            symmetric = bool((entry.get("edge") or {}).get("symmetric"))
            items = []
            for edge in _edge_footprint(ctx, unit_id, emit, symmetric, kind):
                other = (edge["target"] if edge["source"] == unit_id
                         else edge["source"])
                node = ctx.nodes[str(other)]
                items.append(number_of(node) if kind == "stratigraphic_unit"
                             else str(node.get("name") or other))
            if items:
                values[fid] = items
            continue
        native = [s for s in steps if s["emit"]["op"] == "update_field"]
        if native and len(steps) == 1:
            # `description` in cima al nodo, un elemento in `data.<nome>`: lo
            # stesso indirizzo del CRDT, letto come lo legge il CRDT
            host_ref = str(native[0]["emit"].get("node_id") or "$unit")
            host = unit
            if host_ref.startswith("$field."):
                # la descrizione della proprietà di un'altra casella (ICCD
                # 4.0.0: INTERPRETAZIONE sulla PropertyNode della DEFINIZIONE)
                other = host_ref.split(".")[1]
                hosts = own(entries.get(other) or {}, minted.get(other) or [])
                # ICCD 4.1.0: senza la definizione, la PropertyNode di ripiego
                # che la casella ha coniato sull'unità (`fallback`)
                fb_type = (((entry.get("fallback") or {}).get("property") or {})
                           .get("property_type"))
                aside = [n for n in minted.get(fid) or []
                         if fb_type and (n.get("data") or {}).get("property_type") == fb_type]
                text = next((str((n.get("data") or {}).get("value") or n.get("description"))
                             for n in aside
                             if ((n.get("data") or {}).get("value") or n.get("description"))
                             not in (None, "")), None)
                used.update(str(n.get("id")) for n in aside)
                host_said = None
                if hosts:
                    host_said = get_field(hosts[0], native[0]["emit"]["field"])
                    if host_said == (hosts[0].get("data") or {}).get("value"):
                        host_said = None      # la descrizione che ripete il valore
                if host_said not in (None, ""):
                    values[fid] = _typed(ftype, host_said)
                elif text is not None:
                    values[fid] = _typed(ftype, text)
                continue
            said = get_field(host, native[0]["emit"]["field"])
            if said not in (None, ""):
                values[fid] = _typed(ftype, said)
            continue
        nodes = own(entry, minted.get(fid) or []) or (borrowed(entry) if lens else [])
        used.update(str(n.get("id")) for n in nodes)
        if nodes:
            rows = []
            for node in nodes:
                mark = _mark(node)
                data = node.get("data") or {}
                said = node.get("description")
                concept_spec = (entry.get("property") or {}).get("concept")
                head, tail = reason_of(node)
                if tail and not (entry.get("property") or {}).get("described_by"):
                    reasons.setdefault(fid, []).append(said)
                    if ftype not in ("term", "term_list"):
                        said = head
                if concept_spec:
                    # il VALORE della proprietà (la descrizione può essere
                    # l'interpretazione) e il termine che la classifica
                    text = data.get("value")
                    text = said if text in (None, "") else text
                    term = _concept_of(data.get("concept"))
                    if ftype == "term":
                        rows.append(term or {"label": text})
                    elif term.get("concept"):
                        rows.append({"concept": term["concept"],
                                     "label": text or term.get("label", "")})
                    else:
                        rows.append(_typed(ftype, text))
                    continue
                if ftype in ("term", "term_list"):
                    # un TERMINE, anche in lista: il concetto (o la parola
                    # dichiarata tale), non una riga di misura — `each` lo ha
                    # anche `term_list`, e prima di stanotte nessuna scheda lo usava
                    row = ({"label": mark.get("label") or said}
                           if mark.get("uncontrolled")
                           else {"concept": said,
                                 **({"label": mark["label"]} if mark.get("label") else {})})
                    # la condizione in cui la riga è stata letta (ICCD 5.0.0)
                    for path in row_element_paths(entry):
                        key = path.split(".", 1)[1]
                        if not _is_empty(data.get(key)):
                            row[key] = data[key]
                    rows.append(row)
                elif bool(entry.get("each")):
                    rows.append(_row_of(entry, node))
                else:
                    rows.append(_typed(ftype, said))
            values[fid] = rows if entry.get("each") else rows[0]
            continue
        # un nodo di contesto: dall'arco (con `among`, quello senza `when`: gli
        # altri legano il nodo appena nato dove lo si è cercato)
        edge_step = next((s for s in steps if s["emit"]["op"] == "add_edge"
                          and not (((resolve.get("$node") or {}).get("find") or {})
                                   .get("among") and s.get("when"))), None)
        node_type = ((resolve.get("$node") or {}).get("find") or {}).get("node_type")
        if edge_step is None:
            continue
        emit = edge_step["emit"]
        outgoing = emit["source"] == "$unit"
        pointed = ctx.links_of(unit_id).get(fid)
        found = []
        for edge in ctx.edges:
            if edge.get("edge_type") != emit["edge_type"]:
                continue
            if (edge.get("source") if outgoing else edge.get("target")) != unit_id:
                continue
            other = ctx.nodes.get(str(edge.get("target") if outgoing else edge.get("source")))
            if other is None or other.get("node_type") != node_type:
                continue
            if pointed is not None:
                if str(other["id"]) not in pointed:
                    continue
            elif not _belongs_to(other, fid, scheda.id, scheda, emit, node_type,
                                 by_edge=bool(((resolve.get("$node") or {}).get("find")
                                               or {}).get("among"))):
                continue
            found.append(other)
        if not found:
            continue
        if ftype == "resource_ref_list":
            values[fid] = [str((n.get("data") or {}).get("url") or n.get("name"))
                           for n in found]
        elif ftype in ("person_ref", "actor_ref"):
            node = found[0]
            ref = _mark(node).get("ref")
            values[fid] = {"name": node.get("name"), **({"ref": ref} if ref else {})}
        else:
            values[fid] = str(found[0].get("name") or "")

    authored = {}
    validated = []
    for fid in values:
        # la forma nuova sta sul nodo che la casella ha scritto: le sue
        # proprietà (`data.scheda.of`/`field`), oltre all'unità
        wrote = [n for n in ctx.nodes.values()
                 if _mark(n).get("of") == unit_id and _mark(n).get("field") == fid]
        said = authorship.read(chosen if chosen is not None else unit, fid, wrote)
        if said["declared"]:
            authored[fid] = said["by"] if not said["validated"] else "human"
            if said["validated"]:
                validated.append(fid)
            elif said["by"] == authorship.AI:
                authored[fid] = authorship.AI
    out = {"unit_id": unit_id, "values": values, "authored_by": authored,
           "validated": validated, "silent": silent,
           "declared": _mark(chosen if chosen is not None else unit) or None}
    if reasons:
        out["reasons"] = reasons
    if record_box:
        out["records"] = records
        out["record"] = str(chosen["id"]) if chosen is not None else ""
    if lens:
        unread = []
        for edge in ctx.edges:
            if edge.get("edge_type") != "has_property" or edge.get("source") != unit_id:
                continue
            node = ctx.nodes.get(str(edge.get("target")))
            if not node or str(node.get("id")) in used:
                continue
            mark = _mark(node)
            unread.append({
                "property": (node.get("data") or {}).get("property_type") or node.get("name"),
                "value": node.get("description"),
                **({"field": mark["field"]} if mark.get("field") else {}),
                **({"template": mark["template"]} if mark.get("template") else {})})
        out["unread"] = sorted(unread, key=lambda u: (str(u.get("field") or ""),
                                                      str(u["property"])))
    return out


def _row_of(entry: Dict[str, Any], node: Dict[str, Any]) -> Dict[str, Any]:
    """Una riga di misura dal suo nodo: qualia, etichetta, valore, unità, e
    gli elementi della riga (`row_element`: la classe e la parte di un
    conteggio)."""
    mark = _mark(node)
    data = node.get("data") or {}
    row: Dict[str, Any] = {}
    if not mark.get("qualia_missing"):
        row["qualia"] = data.get("property_type") or node.get("name")
    if mark.get("label"):
        row["label"] = mark["label"]
    head, _ = reason_of(node)
    row["value"] = head or (node.get("description") if node.get("description") not in (None, "")
                            else data.get("value"))
    if data.get("units"):
        row["unit"] = data["units"]
    for path in row_element_paths(entry):
        key = path.split(".", 1)[1]
        if not _is_empty(data.get(key)):
            row[key] = data[key]
    return row


def _natural_key(text: str) -> Tuple[Any, ...]:
    return tuple((0, int(p)) if p.isdigit() else (1, p.casefold())
                 for p in re.split(r"(\d+)", text) if p)


# ── la descrizione accanto a un valore (s3Dgraphy dev253, MICRO-LOS1) ───────
#
# Una proprietà tiene il valore in `data.value` e lo ripete in `description`.
# Quando la descrizione dice anche PERCHÉ — «1400 — Data messa d'ufficio: da
# ricontrollare.» — è il motivo del valore, e resta (`docs/data-to-nodes.md`,
# «The value and its reason»): se il valore diventa 1450, la descrizione
# diventa «1450 — Data messa d'ufficio…». La scheda legge le sue proprietà
# dalla descrizione e le riscrive con un `add_node` che la porta: senza questo
# la casella avrebbe mostrato il testo intero come valore, e salvare avrebbe
# cancellato il motivo.
#
# Solo la forma che la libreria segue: il valore in testa, una lineetta (—), il
# motivo. Una descrizione che dice il valore in un'altra grafia («145,30» per
# 145.3) non è un motivo: è come la scheda l'ha sempre scritta, e resta sua.

#: ciò che separa il valore dal suo motivo (`PropertyNode.REASON_MARK`)
REASON_MARK = "—"


def _value_text(value: Any) -> str:
    if value is None or isinstance(value, (dict, list)):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def reason_of(node: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    """`(valore, coda)` di una proprietà la cui descrizione è «valore — motivo»;
    `("", "")` altrimenti. La coda comincia con la lineetta (« — motivo»):
    riattaccata a un valore nuovo, ridà la forma della libreria."""
    node = node or {}
    if node.get("node_type") not in (None, "property"):
        return "", ""
    value = _value_text((node.get("data") or {}).get("value"))
    text = node.get("description")
    if not value or not isinstance(text, str) or not text.startswith(value):
        return "", ""
    tail = text[len(value):]
    if not tail.lstrip().startswith(REASON_MARK) or not tail.strip(f" {REASON_MARK}"):
        return "", ""
    return value, tail


def keep_reason(before: Optional[Dict[str, Any]], description: Any) -> Any:
    """La descrizione che la scheda scrive per il valore nuovo, col motivo che
    la proprietà portava (`reason_of`). Senza motivo, o senza valore nuovo,
    quella della scheda; se la porta già, com'è."""
    _, tail = reason_of(before)
    if not tail or not isinstance(description, str) or not description.strip():
        return description
    return description if description.endswith(tail) else description.rstrip() + tail


def _typed(ftype: str, said: Any) -> Any:
    """Il testo di un nodo, nel tipo del campo: `description` è una stringa."""
    if ftype == "integer":
        try:
            return int(str(said).strip())
        except ValueError:
            return said
    if ftype == "checkbox":
        return str(said).strip().lower() in ("true", "1", "sì", "si", "yes")
    return said


# ── la voce: ciò che si dice, nella forma che la ricetta vuole ──────────────

def spoken_value(scheda: Scheda, fid: str, text: str) -> Any:
    """UNA cosa detta, nella forma del campo.

    La voce è una superficie che sa di aver sentito UN valore: «la quota è
    145,30» è una riga di misura, «il colore è bruno» una parola senza
    concetto. Il generatore rifiuta una stringa dove serve una lista; è qui,
    e non là, che una frase diventa una riga — perché qui si sa che era una.
    """
    ftype = str(scheda.field(fid).get("type") or "")
    said = str(text or "").strip()
    if ftype == "quantity_list":
        return [{"label": said, "value": said}]
    if ftype in ("unit_ref_list", "resource_ref_list", "record_ref_list"):
        return [said]
    if ftype == "term":
        return {"label": said}
    if ftype == "term_list":
        # UNA parola detta: una riga della lista (ICCD 5.0.0, COLORE)
        return [{"label": said}]
    return said


def relation_phrases(scheda: Scheda, lang: str) -> Dict[str, Tuple[str, str, str]]:
    """Le frasi dei rapporti, DERIVATE dalla ricetta (audit B2).

    `frase → (edge_type, direzione, campo)`: la frase è l'etichetta della
    casella nella lingua dei comandi, più la forma al femminile per i
    participi («coperta da», che è come si parla di una US). La direzione è
    quella del passo: `$unit → $item` è `forward`, `$item → $unit` è `swap`,
    un arco simmetrico è `symmetric`.
    """
    out: Dict[str, Tuple[str, str, str]] = {}
    if scheda.recipe is None:
        return out
    for fid, entry in (scheda.recipe.get("fields") or {}).items():
        if entry.get("verdict") != "edge":
            continue
        kind = ((entry.get("resolve") or {}).get("$item") or {}).get("find", {}).get("kind")
        if kind != "stratigraphic_unit":
            continue
        emit = entry["steps"][0]["emit"]
        direction = ("symmetric" if (entry.get("edge") or {}).get("symmetric")
                     else "forward" if emit["source"] == "$unit" else "swap")
        label = str(((scheda.field(fid).get("labels") or {}).get(lang)) or "").strip().lower()
        if not label:
            continue
        # il nome passa per il datamodel: una ricetta compilata prima del
        # 2026-10-21 può ancora dire una grafia vecchia, e la voce scrive la
        # canonica
        edge_type, direction = canonical_relation(emit["edge_type"], direction)
        for phrase in _variants(label):
            out[phrase] = (edge_type, direction, fid)
    return out


# ── le relazioni stratigrafiche che il DATAMODEL dichiara ────────────────────
#
# Decisione di E.D. (2026-10-21): la voce accetta i rapporti della ricetta PIÙ
# le relazioni che s3Dgraphy dichiara fra unità stratigrafiche, anche senza
# casella. L'elenco si LEGGE dal datamodel delle connessioni (chi le dichiara,
# fra quali classi, simmetriche o no, quale inverso, quale grafia vecchia): qui
# non c'è nessun elenco di relazioni. Le parole con cui si dicono sono del
# frasario del nodo (`tools.RELATION_WORDS`), perché il datamodel non ne ha in
# nessuna lingua di comando.

#: il segno dei campi sintetici dei rapporti senza casella nel `Plan`
RELATION_PREFIX = "~relazione:"

#: la classe da cui discendono le unità stratigrafiche, nel datamodel
STRATIGRAPHIC_CLASS = "StratigraphicNode"


def _connections():
    from s3dgraphy.edges.connections_loader import get_connections_datamodel
    return get_connections_datamodel()


def spellings(edge_type: str) -> frozenset:
    """Ogni nome che il datamodel accetta per questa relazione (lettura)."""
    return _connections().spellings(edge_type)


def canonical_relation(edge_type: str, direction: str = "forward") -> Tuple[str, str]:
    """`(nome canonico, direzione)` per un nome che il datamodel accetta.

    `normalize_edge_name` porta una grafia vecchia alla canonica (stessa
    direzione) e un inverso al canonico: allora i capi si scambiano. Un arco
    simmetrico è `symmetric` qualunque cosa si sia detto. Un nome che il
    datamodel non ha è un errore, non un arco.
    """
    dm = _connections()
    canonical = dm.normalize_edge_name(edge_type, prefer_canonical=True)
    if canonical is None:
        raise OperazioniError(f"«{edge_type}» non è un arco del datamodel "
                              f"delle connessioni {dm.get_version()}")
    if dm.is_symmetric(canonical):
        return canonical, "symmetric"
    same_way = edge_type == canonical or edge_type in dm.spellings(canonical)
    flipped = {"forward": "swap", "swap": "forward"}.get(direction, direction)
    return canonical, (direction if same_way else flipped)


def datamodel_relations() -> Dict[str, Dict[str, Any]]:
    """Le relazioni canoniche che il datamodel dichiara FRA UNITÀ STRATIGRAFICHE.

    `nome → {symmetric, reverse, physical, label}`. `physical` è ciò che il
    datamodel stesso distingue: la famiglia AP11 (`AP11_has_physical_relation_to`:
    il contatto — copre, taglia, si lega…) o no (`is_after`, `has_same_time`,
    `changed_from`, ciascuna con la sua mappatura). Non si inventa una terza
    etichetta: COPRE è `overlies` (fisica) e POSTERIORE A è `is_after` (no),
    due righe, mai una.
    """
    dm = _connections()
    out: Dict[str, Dict[str, Any]] = {}
    for name in sorted(dm.get_all_edge_names()):
        if not dm.is_canonical(name):
            continue                      # un inverso o una grafia vecchia
        definition = dm.get_edge_definition(name) or {}
        if definition.get("deprecated") or definition.get("spelling_of"):
            continue
        if not (STRATIGRAPHIC_CLASS in (dm.get_allowed_sources(name) or [])
                and STRATIGRAPHIC_CLASS in (dm.get_allowed_targets(name) or [])):
            continue
        mapping = definition.get("mapping") or {}
        physical = str(mapping.get("extension_mapping") or "").startswith("AP11")
        out[name] = {"symmetric": dm.is_symmetric(name),
                     "reverse": dm.get_reverse_name(name) if not dm.is_symmetric(name) else None,
                     "physical": physical,
                     "label": definition.get("label")}
    return out


def datamodel_relation_phrases(words: Dict[str, str]) -> Dict[str, Tuple[str, str, str]]:
    """`frase → (edge_type, direzione, "")` per le parole del frasario che
    nominano una relazione del datamodel fra unità stratigrafiche (o il suo
    inverso). Una parola legata a un nome che il datamodel non dichiara
    così non entra: la sua assenza la dice `unsayable_words`."""
    declared = datamodel_relations()
    out: Dict[str, Tuple[str, str, str]] = {}
    for phrase, name in words.items():
        try:
            edge_type, direction = canonical_relation(name)
        except OperazioniError:
            continue
        if edge_type not in declared:
            continue
        for variant in _variants(phrase.strip().lower()):
            out[variant] = (edge_type, direction, "")
    return out


def unsayable_words(words: Dict[str, str]) -> Dict[str, str]:
    """Le parole del frasario che NON nominano una relazione stratigrafica
    del datamodel — e perché."""
    declared = datamodel_relations()
    out: Dict[str, str] = {}
    for phrase, name in words.items():
        try:
            edge_type, _ = canonical_relation(name)
        except OperazioniError as wrong:
            out[phrase] = str(wrong)
            continue
        if edge_type not in declared:
            out[phrase] = (f"«{edge_type}» non è dichiarato fra "
                           f"{STRATIGRAPHIC_CLASS} e {STRATIGRAPHIC_CLASS}")
    return out


def _relation_entry(scheda: Scheda, edge_type: str, direction: str) -> Dict[str, Any]:
    """La voce di ricetta di un rapporto senza casella: una casella di rapporto
    VERA della stessa ricetta (fra unità stratigrafiche), con il nome e i capi
    cambiati. La forma resta quella che il compilatore scrive (SPEC §9.3), e
    il rapporto passa per lo stesso ramo di `_expand`: nessuna seconda via e
    nessun passo scritto qui."""
    import copy

    for entry in ((scheda.recipe or {}).get("fields") or {}).values():
        find = ((entry.get("resolve") or {}).get("$item") or {}).get("find") or {}
        if entry.get("verdict") == "edge" and find.get("kind") == "stratigraphic_unit":
            made = copy.deepcopy(entry)
            emit = made["steps"][0]["emit"]
            emit["edge_type"] = edge_type
            emit["source"], emit["target"] = (("$item", "$unit") if direction == "swap"
                                              else ("$unit", "$item"))
            made["edge"] = {"symmetric": direction == "symmetric"}
            return made
    raise OperazioniError(
        f"«{scheda.id}» non ha nessuna casella di rapporto fra unità: non so in "
        f"che forma la sua ricetta scriva un rapporto")


def _variants(label: str) -> Iterable[str]:
    yield label
    # «coperto da» → «coperta da»: una US è femminile
    match = re.fullmatch(r"(.*\w)o (da|a)", label)
    if match:
        yield f"{match.group(1)}a {match.group(2)}"
