"""Transcript → intent + slots, with a rule fallback that always works.

Two parsers behind one function, and the order is the design:

1. **rules** — a small, explicit matcher over the intents the registry declares.
   Deterministic, instant, no model, and it is what the tests use. It is also
   what runs when the node has no model loaded, which on a dig is a Tuesday;
2. **the LLM seam** (N5) — the provider-neutral seam already built for the
   narrative AI-authoring: a local model on the Field Computing Node parses the
   sentence the rules could not. Provider-neutral because the node decides what
   it runs, and no call leaves the excavation.

The rules go **first**, not last. A field card's commands are a closed
vocabulary somebody designed on purpose ("crea una nuova scheda"), and asking a
model to interpret a phrase that matches exactly would be slower, less
predictable and occasionally wrong. The model is for the sentences a person
actually says when their hands are dirty.

**The registry is what it chooses from.** Both parsers are given the tools that
EXIST, so neither can route to a capability this node does not have — an
assistant confidently answering with a tool nobody installed is worse than one
saying it cannot.
"""

from __future__ import annotations

import contextvars
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol

from .contract import ToolRegistry
from .nomi import read as _read


log = logging.getLogger("stratifield.intent")


@dataclass
class Intent:
    """What was understood. `tool` is None when nothing was."""

    intent: str = ""
    tool: Optional[str] = None
    slots: Dict[str, Any] = field(default_factory=dict)
    #: Which parser answered — `rules` or `llm`. Reported because an operator
    #: debugging a field node needs to know whether the model was involved.
    via: str = "none"
    #: What was heard, kept so a caller can show it and a person can correct it.
    transcript: str = ""
    #: FERMATA (30 novembre 2026): una cancellazione o una negazione, sentita e
    #: NON scritta — la frase per la persona. `tool` resta None: chi ignora
    #: questo campo non scrive comunque.
    stopped: str = ""
    #: PROPOSTA: una dettatura lunga spezzata per campo, `[{tool, slots}]`, che
    #: una persona conferma prima della scrittura. `tool` resta None anche qui.
    proposal: List[Dict[str, Any]] = field(default_factory=list)
    #: Ciò che la frase diceva e che non si scrive (un rapporto negato).
    held: List[str] = field(default_factory=list)
    #: La proposta detta a una persona.
    message: str = ""
    #: CHI HA RISPOSTO, quando ha risposto un modello (30 novembre 2026):
    #: `{id, runs_at, sovereign, provider}` come lo dice il nodo, o il modello
    #: dell'endpoint locale di ripiego. Vuoto quando hanno risposto le regole.
    answered_by: Dict[str, Any] = field(default_factory=dict)
    #: La ricevuta del nodo (`call_ref`), da portare fino al deposito.
    call_ref: str = ""
    #: L'AVVISO DI USCITA: il ruolo è coperto solo da un servizio di terzi e il
    #: nodo non l'ha chiamato. `{message, warning}` come l'ha scritto il nodo.
    #: `tool` resta None: niente si scrive finché la persona non dice sì.
    external: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        out = {"intent": self.intent, "tool": self.tool, "slots": self.slots,
               "via": self.via, "transcript": self.transcript}
        if self.stopped:
            out["stopped"] = self.stopped
        if self.proposal:
            out["proposal"] = self.proposal
            out["held"] = self.held
        if self.answered_by:
            out["answered_by"] = self.answered_by
        if self.call_ref:
            out["call_ref"] = self.call_ref
        if self.external:
            out["external"] = self.external
        return out


class IntentModel(Protocol):
    """The N5 seam, seen from here: a sentence and the available tools in, a
    `{intent, slots}` out. Anything that satisfies this is a provider."""

    def parse(self, transcript: str, tools: List[Dict[str, Any]]
              ) -> Optional[Dict[str, Any]]:
        ...


# ── the rules ────────────────────────────────────────────────────────────────
#
# Slot extraction is deliberately narrow, and since 30 November 2026 it is
# narrow in the direction that matters: a rule that does not find something
# leaves the slot EMPTY and the node asks; a rule that finds too much writes the
# false in somebody's graph. The bench of 224 sentences from WP7/T7.3
# (`tests/dati/frasi-t73.csv`, `tests/test_le_regole_che_non_scrivono_il_falso.py`)
# measured four ways the second happened, and each guard below is one of them.

#: LE PAROLE CHE NOMINANO UN'UNITÀ (30 novembre 2026, S4 del banco di prova).
#:
#: Fino a oggi l'ultimo pattern prendeva «le cifre a fine frase»: «colore
#: Munsell: 10YR 3/2» scriveva sulla **US 2**. Regola EM di E.D. (12 novembre
#: 2026): i numeri delle unità non si inventano. Un numero è un'unità solo dove
#: la frase NOMINA l'unità — «US 105», «unità 105», «scheda 105», «numero 105»,
#: «il taglio 105», «la 105» — e mai quando è un pezzo di un codice (Munsell
#: `10YR 3/2`, `7.5YR`), una misura (`25 cm`, `42,35 m`), un'ora (`16:30`), una
#: data (`il 13 ottobre`) o un codice di reperto (`F032`, `Ca152`).
_UNIT_NOUN = (r"(?:u\.?\s?s\.?\s?[mnr]?|unit[aà](?:\s+(?:stratigrafic[ahe]|murari[ae]))?"
              r"|scheda|taglio|muro|muri|pavimento|riempimento|strato"
              r"|deposito(?:\s+di\s+crollo)?)")
#: Il numero, intero e da solo: niente lettere attaccate, niente barra, niente
#: decimali, niente ora.
_NUM = r"(?<![\w/.,:'\-])(?P<n>\d{1,5})(?![\w/°%]|[.,:]\d)"
_NAMED = re.compile(
    r"(?:(?<!\w)" + _UNIT_NOUN + r"\s*(?:,\s*)?(?:(?:numero|n\.)\s*)?"
    r"|(?<!\w)(?P<numero>numero)\s+"
    r"|(?<!\w)(?:la|il|lo|alla|dalla|della|nella|sulla|al|dal|del|nel|sul)\s+"
    r"|(?<!\w)(?:l|all|dall|dell|nell|sull)(?:'\s*|\s+))" + _NUM, re.I)
#: Dopo il numero, ciò che lo fa diventare una misura o una data.
_NOT_A_UNIT_AFTER = re.compile(
    r"\s*(?:m|cm|mm|metri|metro|centimetri|millimetri|kg|g|grammi|ml|l|litri|"
    r"ore|secolo|gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)(?!\w)", re.I)
#: «campione numero 7», «reperto numero 3»: il numero di qualcos'altro.
_OTHER_NUMBERED = re.compile(
    r"(?<!\w)(?:campione|campioni|reperto|reperti|sacchetto|foto|fotografia|"
    r"immagine|img|cassa|cassetta|punto|quadrato|pianta|sezione|disegno|"
    r"modello|prelievo|blocco)(?!\w)", re.I)


def _prepared(transcript: str) -> str:
    """La frase in minuscolo con un solo apostrofo — STESSA LUNGHEZZA, perché le
    posizioni di numeri, verbi e confini si confrontano fra loro."""
    return (transcript or "").replace("’", "'").replace("‘", "'").lower()


def unit_mentions(transcript: str) -> List[tuple]:
    """`(inizio, fine, numero)` di ogni unità NOMINATA nella frase."""
    text = _prepared(transcript)
    out = []
    for found in _NAMED.finditer(text):
        if _NOT_A_UNIT_AFTER.match(text, found.end()):
            continue
        if found.group("numero"):
            before = " ".join(text[:found.start()].split()[-5:])
            if _OTHER_NUMBERED.search(before):
                continue
        out.append((found.start("n"), found.end("n"), found.group("n")))
    return out


def extract_us(transcript: str) -> Optional[str]:
    """The unit number in a sentence, or None. Never a guess — and never the
    digits of something that is not a unit."""
    found = unit_mentions(transcript)
    return found[0][2] if found else None


#: TWO units and the verb between them — «la 12 copre la 18».
#:
#: The verb is looked up against `tools.RELATIONS`, which is the map measured
#: against the connections datamodel. **The lookup of the edge is not done
#: here**: this returns what was SAID, and the tool decides what it means.
#:
#: PIÙ RAPPORTI IN UNA FRASE (30 novembre 2026, S2): «l'US 1024 copre l'US 1031,
#: riempie il taglio 1035 ed è tagliata dall'US 1017» registrava il primo e
#: taceva gli altri. Adesso la frase dà TUTTI i suoi rapporti; il soggetto
#: sottinteso («riempie il taglio 1035» — chi? la 1024) si eredita dalla STESSA
#: frase e mai da una precedente: un `;` o un punto lo azzerano.
#:
#: LE PAROLE INTERE (A54, S6): «taglia» non sta dentro «tagliata», e «a» alla
#: fine del verbo regge le preposizioni articolate («al», «alla», «dall'»).
_CLAUSE_END = re.compile(r";|[.?!](?=\s|$)")
#: «non copre», «non sono ammorsati»: un rapporto NEGATO non è un'aggiunta.
_NEGATED_BEFORE = re.compile(r"(?<!\w)non\s+(?:(?:è|e|sono|si|ancora|lo|la|gli)\s+)*$")
#: Parole di rapporto che il frasario non scrive, ma che negate vanno sentite
#: per fermare la scrittura invece di passarle sotto silenzio.
_NEGATABLE_ONLY = re.compile(r"(?<!\w)non\s+(?:(?:è|e|sono|si|ancora)\s+)*"
                             r"(?:ammorsat\w*|legat\w*|appoggiat\w*|in\s+rapporto)")
_SUBJECT_GAP = re.compile(r"^\s*(?:(?:è|si|sono|non|gli)\s+)*$")
_LIST_NEXT = re.compile(r"\s*(?:,|e|ed)\s+(?:(?:la|il|le|l')\s*)?" + _NUM)


def _verb_pattern(verb: str) -> str:
    words = verb.split()
    parts = [re.escape(w) for w in words]
    if words[-1] in ("a", "da"):
        p = words[-1]
        parts[-1] = (rf"(?:{p}(?:l|ll[aoe]?|gli|i)?(?![\w'])|{p}ll')")
    else:
        parts[-1] = parts[-1] + r"(?!\w)"
    return r"(?<!\w)" + r"\s+".join(parts)


_VERBS: Optional[List[tuple]] = None


def _verbs() -> List[tuple]:
    global _VERBS
    if _VERBS is None:
        from .tools import RELATIONS
        _VERBS = [(verb, re.compile(_verb_pattern(verb)))
                  for verb in sorted(RELATIONS, key=len, reverse=True)]
    return _VERBS


def extract_relations(transcript: str) -> Dict[str, List[Dict[str, str]]]:
    """`{"said": [...], "negated": [...]}` — every relation in the sentence.

    Each is `{us, relation, other}`. `negated` holds what was said with «non»
    in front of the verb (and the negated words the phrasebook does not write,
    `{relation: "non sono ammorsati"}`): heard, and never added.
    """
    text = _prepared(transcript)
    taken: List[tuple] = []
    verbs: List[tuple] = []
    for verb, pattern in _verbs():
        for found in pattern.finditer(text):
            if any(found.start() < e and s < found.end() for s, e in taken):
                continue
            taken.append((found.start(), found.end()))
            negated = bool(_NEGATED_BEFORE.search(text[:found.start()]))
            verbs.append((found.start(), found.end(), verb, negated))
    negated_only = [{"relation": found.group(0).strip()}
                    for found in _NEGATABLE_ONLY.finditer(text)]

    mentions = {s: (s, e, n) for s, e, n in unit_mentions(transcript)}
    # il numero NUDO subito dopo un verbo è l'unità complemento: «copre 1031»
    for start, end, _verb, _neg in verbs:
        bare = re.compile(r"\s*" + _NUM).match(text, end)
        if bare and bare.start("n") not in mentions:
            mentions[bare.start("n")] = (bare.start("n"), bare.end("n"), bare.group("n"))
    # …e la lista che continua: «taglia le unità 2301 e 2302»
    grown = True
    while grown:
        grown = False
        for s, e, _n in list(mentions.values()):
            more = _LIST_NEXT.match(text, e)
            if more and more.start("n") not in mentions:
                mentions[more.start("n")] = (more.start("n"), more.end("n"), more.group("n"))
                grown = True

    events = ([(s, "unit", (s, e, n)) for s, e, n in mentions.values()]
              + [(v[0], "verb", v) for v in verbs]
              + [(m.start(), "end", None) for m in _CLAUSE_END.finditer(text)])
    events.sort(key=lambda ev: (ev[0], ev[1] != "end"))

    said: List[Dict[str, str]] = []
    negated: List[Dict[str, str]] = []
    subject: Optional[str] = None
    verb: Optional[tuple] = None
    for index, (_pos, kind, what) in enumerate(events):
        if kind == "end":
            subject, verb = None, None
        elif kind == "verb":
            verb = what
        else:
            _s, end, number = what
            nxt = next((ev for ev in events[index + 1:] if ev[1] != "unit"), None)
            leads = (nxt is not None and nxt[1] == "verb"
                     and _SUBJECT_GAP.match(text[end:nxt[0]]))
            if verb is None or leads:
                subject, verb = number, None
            elif subject and subject != number:
                rel = {"us": subject, "relation": verb[2], "other": number}
                bucket = negated if verb[3] else said
                if rel not in bucket:
                    bucket.append(rel)
    return {"said": said, "negated": negated + negated_only}


def extract_relation(transcript: str) -> Optional[Dict[str, str]]:
    """`{us, relation, other}` — the FIRST relation of a sentence, or None.
    Never a guess, and never a negated one."""
    found = extract_relations(transcript)["said"]
    return found[0] if found else None


#: CANCELLARE NON È AGGIUNGERE (30 novembre 2026, A57). «Elimina il rapporto
#: secondo cui la 2903 copre la 2904» AGGIUNGEVA quel rapporto. Un verbo di
#: cancellazione ferma la frase: da voce non si toglie niente (si fa dalla
#: scheda), e soprattutto non si scrive il contrario di ciò che è stato chiesto.
_CANCEL = re.compile(
    r"(?<!\w)(?:elimina|eliminare|elimini|eliminate|togli|togliere|toglila|"
    r"toglilo|cancella|cancellare|cancellala|cancellalo|rimuovi|rimuovere|"
    r"annulla|annullare)(?!\w)", re.I)


#: UN CAMPO DETTO A VOCE — «la definizione è strato di crollo».
#:
#: Il VALORE è ciò che segue la frase, verbatim: non si normalizza, non si
#: corregge. IL VALORE SI PRENDE DAL TRASCRITTO GREZZO, non da quello
#: normalizzato: su una quota la virgola È il dato («145,30»).
#:
#: E IL VALORE FINISCE DOVE FINISCE IL SUO CAMPO (30 novembre 2026, A55, A56,
#: A26, A28). Prima si portava dietro il resto della frase: «38,62 m sul livello
#: del mare, non 38,26» intero dentro la quota. Adesso si taglia dove comincia
#: un altro campo, una negazione, una correzione («non», «invece di», «da
#: mantenere», «scusa», «;»), una virgola seguita da spazio (la virgola
#: decimale non ha spazio dopo) o la fine del periodo.
_VALUE_STOP = re.compile(
    r";|,\s|[.?!](?=\s|$)|\s+non\s|\s+invece\s+di\s|\s+da\s+(?:mantenere|correggere)(?!\w)"
    r"|\s+mantieni(?!\w)|\s+ed?\s+(?:è|sono|ha|presenta|presentano)(?!\w)"
    r"|\s+scusa(?!\w)|\s+anzi(?!\w)", re.I)
#: «mantieni il colore bruno scuro»: un campo da TENERE non si riscrive.
_KEPT_BEFORE = re.compile(
    r"(?<!\w)(?:mantieni|mantenere|conserva|conservare|lascia|lasciare)"
    r"(?:\s+\S+){0,2}\s*$", re.I)
_UNIT_REF = re.compile(
    r"(?<!\w)(?:(?:di|del|della|dello|dei|nella|nel|per)\s+|(?:dell|nell|all)'\s*)?"
    r"(?:(?:la|il|lo|l')\s*)?" + _UNIT_NOUN + r"\s*\d{1,5}(?![\d,.]\d)"
    r"|(?<!\w)(?:della|del|dell')\s*\d{1,5}(?![\d,.]\d)", re.I)
_LINK = re.compile(r"(?:^|\s)(?:è\s+di|è|sono|pari\s+a|a|=)\s+|:\s+", re.I)
_TRAILING_JOIN = re.compile(r"\s+(?:e|ed)(?:\s+(?:la|il|lo|le|i|l'))?\s*$|\s+(?:la|il|lo|le|i)\s*$",
                            re.I)
_LEADING_OF = re.compile(r"^(?:della|del|dello|dei|delle|di|nel|nella)\s+", re.I)

#: Le parole che UNISCONO il nome del campo al suo valore. Da sole non sono un
#: valore, e la prima versione le prendeva per tale.
_CONNECTORS = frozenset({"e", "è", "sono", "la", "il", "lo", "di", "del",
                         "della", "dello"})

#: «è un / è una» apre la DEFINIZIONE — ma solo con un termine del suo
#: vocabolario (A32, A18, S3).
_DEFINITION_OPENERS = frozenset({"è un", "è uno", "è una"})

_SPOKEN = None


def _spoken_patterns():
    """Le frasi del vocabolario, compilate. Costruite dalla mappa e non scritte
    a mano: due elenchi divergono, ed è già successo."""
    from .tools import SPOKEN_FIELDS

    out = []
    for field, phrases in SPOKEN_FIELDS.items():
        for phrase in phrases:
            words = r"\s+".join(re.escape(w) for w in phrase.split())
            out.append((len(phrase), field, phrase,
                        re.compile(r"(?<!\w)" + words + r"(?!\w)", re.I)))
    out.sort(key=lambda item: -item[0])
    return out


def _cut_value(region: str) -> tuple:
    """`(valore, qualificazione)` dalla coda di un campo."""
    stop = _VALUE_STOP.search(region)
    if stop:
        region = region[:stop.start()]
    region = _TRAILING_JOIN.sub("", region)
    region = _UNIT_REF.sub(" ", region)
    region = re.sub(r"\s+", " ", region).strip(" .,;:")
    link = _LINK.search(region)
    if link:
        qualifier = region[:link.start()].strip(" .,;:")
        value = region[link.end():].strip(" .,;:")
        if len(qualifier.split()) <= 6 and value:
            return value, _LEADING_OF.sub("", qualifier)
    # «quota sommitale 42,35 m», «colore Munsell 10YR 3/2»: le parole prima
    # del primo numero dicono QUALE quota, non quanto vale
    lead = re.match(r"^(\D{1,40}?)\s+(-?\d.*)$", region)
    if lead and len(lead.group(1).split()) <= 3:
        return lead.group(2), _LEADING_OF.sub("", lead.group(1).strip())
    return region, ""


def _definition_terms(field: str) -> Dict[str, str]:
    """I termini del vocabolario del campo, `{minuscolo: come è scritto}`."""
    from .tools import reference_scheda
    from .scheda import vocabulary

    scheda = reference_scheda()
    if scheda is None or field not in scheda._by_id:
        return {}
    spec = scheda.field(field)
    schemes = spec.get("concept_vocabulary") or spec.get("vocabulary") or {}
    terms: Dict[str, str] = {}
    for key in ("scheme", "provisional"):
        found = vocabulary(schemes.get(key) or "", COMMAND_LANGUAGE) if schemes.get(key) else None
        for concept in (found or {}).get("concepts") or []:
            for label in [concept.get("label")] + list(concept.get("synonyms") or []):
                if label:
                    terms[str(label).strip().lower()] = str(label).strip()
    return terms


def extract_spoken_fields(transcript: str) -> List[Dict[str, str]]:
    """Ogni `{field, value, qualifier, phrase}` detto nella frase, in ordine.

    Le frasi si provano dalla PIÙ LUNGA («la definizione è» batte
    «definizione»), a PAROLE INTERE («misura» non sta dentro «misurato»). Una
    frase riconosciuta senza niente dopo non dà niente — «definizione» detto da
    solo è una domanda, non una scrittura.
    """
    global _SPOKEN
    if _SPOKEN is None:
        _SPOKEN = _spoken_patterns()
    text = (transcript or "").replace("’", "'").replace("‘", "'")
    if not text.strip():
        return []
    taken: List[tuple] = []
    for _length, field, phrase, pattern in _SPOKEN:
        for found in pattern.finditer(text):
            if any(found.start() < e and s < found.end() for s, e, *_ in taken):
                continue
            taken.append((found.start(), found.end(), field, phrase))
    taken.sort()
    out = []
    for index, (start, end, field, phrase) in enumerate(taken):
        if _KEPT_BEFORE.search(text[:start]):
            continue
        until = taken[index + 1][0] if index + 1 < len(taken) else len(text)
        value, qualifier = _cut_value(text[end:until])
        if not value or _normalise(value) in _CONNECTORS:
            continue
        if phrase in _DEFINITION_OPENERS:
            term = _definition_terms(field).get(value.lower())
            if term is None:
                continue
            value = term
        out.append({"field": field, "value": value, "qualifier": qualifier,
                    "phrase": phrase})
        # LA STESSA CASELLA, QUALIFICATA DUE VOLTE (A28, 30 novembre 2026):
        # «il colore … allo stato umido è 7.5YR 4/3; allo stato asciutto è
        # 10YR 6/3». La seconda proposizione non nomina il campo, ma dopo il
        # punto e virgola ha la STESSA forma della prima — «<qualificazione> è
        # <valore>» — e nessun altro campo in mezzo: continua quel campo. Solo
        # se la prima era qualificata, solo dopo «;», e solo nella forma con
        # «è»: altrimenti la proposizione resta di nessuno, come prima.
        if qualifier:
            rest = text[end:until]
            while True:
                semi = rest.find(";")
                if semi < 0:
                    break
                rest = rest[semi + 1:]
                clause = _VALUE_STOP.split(rest, maxsplit=1)[0]
                link = _LINK.search(clause)
                if not link or _UNIT_REF.search(clause[:link.start()]):
                    break
                more, more_qualifier = _cut_value(rest)
                if not more or not more_qualifier or _normalise(more) in _CONNECTORS:
                    break
                out.append({"field": field, "value": more,
                            "qualifier": more_qualifier, "phrase": phrase,
                            "continues": True})
    # una casella detta più volte con qualificazioni diverse: la qualificazione
    # entra nel testo della riga, o le righe diventerebbero indistinguibili
    repeated = {e["field"] for e in out if e.get("continues")}
    for e in out:
        if e["field"] in repeated:
            e["qualified"] = True
    return out


def extract_spoken_field(transcript: str) -> Optional[Dict[str, str]]:
    """`{field, value}` — il primo campo detto, o None. Mai un'invenzione."""
    found = extract_spoken_fields(transcript)
    return {"field": found[0]["field"], "value": found[0]["value"]} if found else None

#: The language the rules — and therefore this NODE — actually understand.
#:
#: The intent vocabulary is a phrasebook somebody designed on purpose ("crea una
#: nuova scheda", "questa foto è per la US"), and it is Italian. That is a fact
#: about this node, not a default to be embarrassed about; what WOULD be wrong is
#: leaving it unsaid, because then a page localised into Polish shows a Polish
#: example of a command this node would refuse — a lie in the one place where
#: somebody is standing in a trench with their hands full.
#:
#: So it is DECLARED, and `/v1/tools` and `/health` publish it, the way the node
#: already publishes which speech engine and which tools it has. The page's
#: chrome follows the reader; the conversation follows the node.
#:
#: Teaching a node a second command language means a second phrasebook beside
#: the tool descriptors, and it belongs to the node. It is not a page's to fake.
COMMAND_LANGUAGE = "it"


def _normalise(text: str) -> str:
    return re.sub(r"[^\w\s]", " ", (text or "").lower()).strip()


#: COME LO SENTE UN TELEFONO (31 ottobre 2026, iPhone vero). Il riconoscimento
#: vocale del browser scrive «crea l'unità di grafica numero uno» per «crea
#: l'unità stratigrafica numero 1», e il nodo rispondeva «non ho capito» a una
#: frase che una persona capisce al volo. Prima di cercare gli intenti la frase
#: si riporta alla sua forma canonica — «unità stratigrafica» e le sue storpiature
#: diventano «us», i numeri detti in lettere dopo «us»/«numero» diventano cifre.
#: Non si INDOVINA niente: una frase che resta senza intento resta senza intento,
#: e il numero si prende solo dove la frase lo dice.
_NUMBER_WORDS = {
    "zero": 0, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5,
    "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10, "undici": 11,
    "dodici": 12, "tredici": 13, "quattordici": 14, "quindici": 15,
    "sedici": 16, "diciassette": 17, "diciotto": 18, "diciannove": 19, "venti": 20,
}
_SU_SPOKEN = re.compile(
    r"\bunit[aà]\s+(?:(?:di|della)\s+)?(?:strati\s*)?(?:grafica|stratigrafica|stratigrafiche|strategica)\b"
    r"|\bu\s+s\b", re.I)


def canonical(transcript: str) -> str:
    """La frase com'è stata detta, riportata alla forma che gli intenti usano."""
    text = (transcript or "").lower().replace("’", "'")
    text = re.sub(r"\bl'", "l ", text)
    text = _SU_SPOKEN.sub("us", re.sub(r"[.]", " ", text))
    def figure(match):
        word = match.group(2)
        return f"{match.group(1)} {_NUMBER_WORDS[word]}"
    text = re.sub(r"\b(us|numero)\s+(" + "|".join(_NUMBER_WORDS) + r")\b", figure, text)
    text = re.sub(r"\bus\s+numero\s+(\d)", r"us \1", text)
    return re.sub(r"\s+", " ", text).strip()


#: LA DETTATURA LUNGA NON SCRIVE SUBITO (30 novembre 2026, punto 7).
#:
#: Il comando breve — «la 12 copre la 18», «il colore della us 12 è bruno» —
#: scrive come prima. Una frase con più campi o più rapporti, o più lunga di
#: questa soglia, diventa una PROPOSTA spezzata per campo: la persona la vede e
#: la conferma prima che qualcosa arrivi nel grafo. Quindici parole: i comandi
#: brevi dei test e del frasario stanno sotto le dodici («Crea una nuova unità
#: stratigrafica, numero 2041, nell'Area B, Saggio 4.» ne ha dodici), le
#: dettature del kit di 60 frasi sopra le quindici.
LONG_DICTATION_WORDS = 15


def _is_long(transcript: str) -> bool:
    return len((transcript or "").split()) > LONG_DICTATION_WORDS


def _field_slots(spoken: Dict[str, str]) -> Dict[str, Any]:
    """Un campo detto, nella forma che la ricetta vuole."""
    value: Any = spoken["value"]
    from .operazioni import row_elements_from_words, spoken_value
    from .tools import reference_scheda
    scheda = reference_scheda()
    if scheda is not None and spoken["field"] in scheda._by_id:
        value = spoken_value(scheda, spoken["field"], value)
        term_row = (isinstance(value, list) and value and isinstance(value[0], dict)
                    and "value" not in value[0])
        if spoken.get("qualifier") and term_row:
            # UNA RIGA DI TERMINI CON LA SUA CONDIZIONE (ICCD 5.0.0, 4 dicembre
            # 2026): «allo stato umido» è un valore del vocabolario della riga
            # (em-reading-condition, dalle sue altLabel), non testo del colore
            found = row_elements_from_words(scheda, spoken["field"],
                                            spoken["qualifier"], COMMAND_LANGUAGE)
            if found:
                value = [{**value[0], **found}]
            elif spoken.get("qualified"):
                value = [{**value[0],
                          "label": f"{value[0]['label']} ({spoken['qualifier']})"}]
        elif (spoken.get("qualifier") and isinstance(value, list) and value
                and isinstance(value[0], dict) and "label" in value[0]):
            value = [{**value[0], "label": spoken["qualifier"]}]
        elif spoken.get("qualified") and spoken.get("qualifier"):
            # un termine o un testo: la qualificazione nel testo del valore
            # («Munsell 7.5YR 4/3 (allo stato umido)»), perché la casella è
            # una sola e non ha un posto per «umido / asciutto»
            said = f"{spoken['value']} ({spoken['qualifier']})"
            value = spoken_value(scheda, spoken["field"], said)
    return {spoken["field"]: value}


def _row_text(field: str, row: Any) -> str:
    """Una riga di una lista, detta: «quota sommitale: 42,35», o il termine
    con la condizione in cui è stato letto, «Munsell 7.5YR 4/3 (umido)»."""
    if not isinstance(row, dict):
        return str(row)
    if "value" in row:
        return (f"{row.get('label')}: {row.get('value')}"
                if row.get("label") != row.get("value") else str(row.get("value")))
    said = str(row.get("label") or row.get("concept") or "")
    from .scheda import row_element_values
    from .tools import reference_scheda
    scheda = reference_scheda()
    try:
        declared = (scheda.field(field).get("row_elements") or {}) if scheda else {}
    except Exception:
        declared = {}
    for name, spec in declared.items():
        if not row.get(name):
            continue
        words = {v["key"]: v["label"] for v in row_element_values(
            str((spec or {}).get("scheme") or ""), COMMAND_LANGUAGE)}
        said += f" ({words.get(str(row[name]), row[name])})"
    return said


def describe_piece(piece: Dict[str, Any]) -> str:
    """Un pezzo di proposta, detto a una persona."""
    slots = piece.get("slots") or {}
    unit = f"US {slots['us']}" if slots.get("us") else "a quale unità?"
    if piece.get("tool") == "relate_su":
        return f"US {slots.get('us')} {slots.get('relation')} US {slots.get('other')}"
    if piece.get("tool") == "update_su":
        parts = []
        for name, value in (slots.get("fields") or {}).items():
            if isinstance(value, list):
                shown = "; ".join(_row_text(name, v) for v in value)
            elif isinstance(value, dict):
                shown = str(value.get("label"))
            else:
                shown = str(value)
            parts.append(f"{name} «{shown}»")
        return f"{unit} · " + ", ".join(parts)
    return f"{piece.get('tool')} " + ", ".join(f"{k}={v}" for k, v in slots.items())


def _proposal_message(pieces: List[Dict[str, Any]], held: List[str]) -> str:
    lines = "; ".join(f"{i + 1}) {describe_piece(p)}" for i, p in enumerate(pieces))
    out = (f"Ho capito {len(pieces)} "
           f"{'cosa' if len(pieces) == 1 else 'cose'} da scrivere: {lines}.")
    if held:
        out += " Non scrivo: " + "; ".join(held) + "."
    if any(p.get("tool") == "update_su" and not (p.get("slots") or {}).get("us")
           for p in pieces):
        out += " A quale unità?"
    return out + " Confermi?"


def _stopped(transcript: str, why: str, slots: Dict[str, Any]) -> Intent:
    return Intent(intent="fermata", tool=None, slots=slots, via="rules",
                  transcript=transcript, stopped=why)


def rules_parse(transcript: str, registry: ToolRegistry) -> Optional[Intent]:
    """Match the transcript against the intents the registry declares.

    Longest declared intent first, so "crea una nuova scheda" wins over "scheda"
    — a shorter phrase contained in a longer one must not steal it — and as
    WHOLE WORDS (30 November 2026, A54 and S6): «verifica» was found inside
    «verificare» and inside the Romanian «verificăm».

    Three answers besides a tool: `None` (nothing understood), a STOP
    (`stopped`: a cancellation or a negation, heard and not written) and a
    PROPOSAL (`proposal`: a long dictation, split by field, that a person
    confirms before anything is written).
    """
    said = _normalise(canonical(transcript))
    if not said:
        return None

    relations = extract_relations(transcript)
    if _CANCEL.search(_prepared(transcript)):
        found = relations["said"] + relations["negated"]
        what = ("; ".join(f"US {r['us']} {r['relation']} US {r['other']}" for r in found
                          if r.get("us")) or "")
        return _stopped(
            transcript,
            ("Ho capito che vuoi togliere qualcosa"
             + (f" ({what})" if what else "")
             + ": a voce non tolgo e non scrivo niente. Una rimozione si fa "
               "dalla scheda dell'unità."),
            {"rapporti": found} if found else {})

    candidates: List[tuple] = []
    for descriptor in registry.list():
        for phrase in descriptor.intents:
            key = _normalise(phrase)
            if not key or not re.search(_verb_pattern(key), said):
                continue
            # UNA PAROLA SOLA È UN COMANDO SOLO IN TESTA ALLA FRASE: «verifica»,
            # «traduci», «valida» sono imperativi, e dentro una dettatura sono
            # un'altra cosa («vom verifica secțiunea», S6 rumeno). I nomi dei
            # campi e i verbi dei rapporti stanno invece in mezzo alla frase.
            if (len(key.split()) == 1 and phrase not in _field_phrases()
                    and phrase not in _relation_words()
                    and not said.startswith(key + " ") and said != key):
                continue
            candidates.append((len(key), phrase, descriptor))
    candidates.sort(key=lambda c: -c[0])

    negated = relations["negated"]
    if negated and not relations["said"]:
        if not candidates or any({"other", "relation"} <= {s.name for s in c[2].input_schema}
                                 for c in candidates):
            return _stopped(
                transcript,
                "Ho sentito un rapporto negato ("
                + "; ".join(_say_negated(r) for r in negated)
                + "): un rapporto che non c'è non si scrive.",
                {"negati": negated})
    if not candidates:
        return None

    for _length, phrase, descriptor in candidates:
        declared = {s.name for s in descriptor.input_schema}
        slots: Dict[str, Any] = {}
        pieces: List[Dict[str, Any]] = []
        if {"other", "relation"} <= declared:
            pieces = [{"tool": descriptor.name, "slots": dict(r)}
                      for r in relations["said"]]
            if len(pieces) == 1:
                slots.update(pieces[0]["slots"])
        elif "fields" in declared:
            spoken = extract_spoken_fields(transcript)
            if not spoken and phrase in _DEFINITION_OPENERS | _field_phrases():
                # la frase era quella di un campo, e il campo non c'è (A18,
                # A32): non è una scrittura, è una frase che non ho capito
                continue
            number = extract_us(transcript) or extract_us(canonical(transcript))
            for one in spoken:
                pieces.append({"tool": descriptor.name,
                               "slots": {**({"us": number} if number else {}),
                                         "fields": _field_slots(one)}})
            if len(pieces) == 1:
                slots.update(pieces[0]["slots"])
        if "us" in declared and "us" not in slots:
            number = extract_us(transcript) or extract_us(canonical(transcript))
            if number:
                slots["us"] = number

        writes = getattr(descriptor, "writes", True) is not False
        if writes and (len(pieces) > 1 or negated or _is_long(transcript)):
            if not pieces:
                pieces = [{"tool": descriptor.name, "slots": dict(slots)}]
            held = [_say_negated(r) for r in negated]
            return Intent(intent="proposta", tool=None,
                          slots={}, via="rules", transcript=transcript,
                          proposal=pieces, held=held,
                          message=_proposal_message(pieces, held))
        return Intent(intent=phrase, tool=descriptor.name, slots=slots,
                      via="rules", transcript=transcript)
    return None


def _say_negated(relation: Dict[str, str]) -> str:
    if relation.get("us"):
        return f"US {relation['us']} non {relation['relation']} US {relation['other']}"
    return str(relation.get("relation"))


def _relation_words() -> frozenset:
    from .tools import RELATIONS
    return frozenset(RELATIONS)


def _field_phrases() -> frozenset:
    from .tools import SPOKEN_FIELDS
    return frozenset(p for phrases in SPOKEN_FIELDS.values() for p in phrases)


def confirmed_calls(intent: Intent, chosen: Any, given: Dict[str, Any]
                    ) -> List[Dict[str, Any]]:
    """I pezzi di una proposta che la persona ha confermato, pronti per gli
    strumenti: `chosen` è `True` (tutti) o gli indici (da 0). Gli slot che il
    dispositivo porta (`given`: l'unità chiesta con «A quale unità?») riempiono
    solo ciò che manca — non sostituiscono mai ciò che la frase ha detto.

    I campi di `update_su` sulla stessa unità diventano UNA chiamata: due quote
    dette nella stessa frase sono due righe della stessa casella, e due
    scritture separate della casella si sostituirebbero."""
    pieces = list(intent.proposal or [])
    if chosen is True:
        picked = pieces
    elif isinstance(chosen, (list, tuple)):
        picked = [pieces[i] for i in chosen
                  if isinstance(i, int) and 0 <= i < len(pieces)]
    else:
        picked = []
    calls: List[Dict[str, Any]] = []
    merged: Dict[str, Dict[str, Any]] = {}
    for piece in picked:
        slots = {**{k: v for k, v in given.items() if v is not None},
                 **piece["slots"]}
        if piece["tool"] == "update_su":
            key = str(slots.get("us") or slots.get("node") or "")
            if key in merged:
                fields = merged[key]["slots"]["fields"]
                for name, value in slots["fields"].items():
                    before = fields.get(name)
                    if isinstance(value, list) and isinstance(before, list):
                        fields[name] = before + value
                    elif (isinstance(value, dict) and isinstance(before, dict)
                          and not value.get("concept") and not before.get("concept")
                          and value.get("label") and before.get("label")):
                        # due parole per una casella che ne tiene una (A28,
                        # i due colori): una sola, con entrambe — sostituire
                        # perderebbe la prima
                        fields[name] = {"label": f"{before['label']}; {value['label']}"}
                    elif isinstance(value, str) and isinstance(before, str) and before:
                        fields[name] = f"{before}; {value}"
                    else:
                        fields[name] = value
                continue
            slots = {**slots, "fields": dict(slots["fields"])}
            merged[key] = {"tool": "update_su", "slots": slots}
            calls.append(merged[key])
        else:
            calls.append({"tool": piece["tool"], "slots": slots})
    return calls

# ── the seam ─────────────────────────────────────────────────────────────────

def llm_parse(transcript: str, registry: ToolRegistry,
              model: Optional[IntentModel]) -> Optional[Intent]:
    """Ask the local model, and believe it only if it names a tool that EXISTS.

    The check is the point: a model that hallucinated `dig_trench` would
    otherwise produce a confident answer about a capability nobody installed.
    """
    if model is None:
        return None
    asking = _ASKING.get()
    if asking is not None and asking.accept_external is False:
        # LA PERSONA HA DETTO NO all'avviso di uscita: non si chiama nessuno,
        # né il nodo né il ripiego. La frase resta non capita, ed è onesto.
        return None
    _LAST.set(None)
    try:
        answer = model.parse(transcript, [d.as_dict() for d in registry.list()])
    except ExternalModelWarning:
        # NON SI INGOIA: è una domanda per chi sta usando il telefono.
        raise
    except Exception:                              # noqa: BLE001
        # A model that fell over must not end the conversation: the rules
        # already had their turn, and "I did not understand" is a fine answer.
        return None
    if not isinstance(answer, dict):
        return None
    name = str(answer.get("tool") or answer.get("intent") or "")
    descriptor = registry.route(name)
    if descriptor is None:
        return None
    slots = answer.get("slots")
    call = last_call() or {}
    return Intent(intent=name, tool=descriptor.name,
                  slots=dict(slots) if isinstance(slots, dict) else {},
                  via="llm", transcript=transcript,
                  answered_by=dict(call.get("answered_by") or {}),
                  call_ref=str(call.get("call_ref") or ""))


def understand(transcript: str, registry: ToolRegistry, *,
               model: Optional[IntentModel] = None) -> Intent:
    """Rules first, the model second, and an honest nothing third.

    …and, since 30 November 2026, a fourth answer that is not a nothing: the
    node's WARNING that the only model covering the role is somebody else's
    service. It comes back as `external`, with no tool, so that a person decides
    — the node's sentence shown as it is, and a yes repeated with
    `accept_external: true`."""
    _LAST.set(None)
    found = rules_parse(transcript, registry)
    if found is not None:
        return found
    try:
        found = llm_parse(transcript, registry, model)
    except ExternalModelWarning as warned:
        return Intent(intent="avviso_esterno", tool=None, via="llm",
                      transcript=transcript, message=warned.message,
                      external=warned.as_dict())
    if found is not None:
        return found
    return Intent(via="none", transcript=transcript)


# ── the model, and the lever that turns it on ────────────────────────────────
#
# The seam above (`IntentModel`) has existed since the MVP and `llm_parse` was
# careful from the start. What was missing was the LEVER: `/health` declared
# `intent_model` as a boolean and nothing could set it. A capability that
# declares itself but cannot be configured is a promise with no switch — the one
# place where E.D.'s rule was not carried through:
#
#   > If the node has an AI you have functions; if it does not, you do not — and
#   > the surface says so.
#
# So this follows `speech.py` gesture for gesture: config-gated, never chosen in
# silence, **a half-configuration refuses with a sentence** instead of falling
# back, and nothing heavy is imported at module load — a node that never uses a
# model must not carry its dependencies.
#
# WHICH PROVIDER. The seam is provider-neutral on purpose (the node decides what
# it runs), and what is implemented here is the one road a Field Computing Node
# can actually walk offline: **an OpenAI-compatible local endpoint**, which covers
# Ollama and llama.cpp — and llamafile, and vLLM — without tying us to any of
# them. Anything else is refused BY NAME, saying what this build cannot do,
# rather than pretending.
#
# AND THERE IS NO DEFAULT ENDPOINT. That is not an omission: a default would be
# somebody's cloud, and design note §5 forbids exactly that — «an excavation's
# audio leaving for a third-party provider because the local model was not there
# is an incident, not a fallback». A model with no endpoint refuses.

#: `<provider>:<model>` — e.g. `openai:llama3.2`. The bare `<model>` is accepted
#: and means `openai:`. `node:` (or `node:<role>`) asks the node's switchboard
#: instead, with the person's token, and names no model at all — the node
#: chooses it, sovereign first; the local endpoint then becomes the FALLBACK,
#: named by `EM_STRATIFIELD_INTENT_FALLBACK`.
INTENT_MODEL_VAR = "EM_STRATIFIELD_INTENT_MODEL"
#: Where that model answers. Required, and deliberately without a default.
INTENT_ENDPOINT_VAR = "EM_STRATIFIELD_INTENT_ENDPOINT"
#: How long one intent call may take. Short: this sits between a person speaking
#: and a card appearing, and the rules have already had their turn — a model that
#: needs longer than this has effectively not answered.
INTENT_TIMEOUT_VAR = "EM_STRATIFIELD_INTENT_TIMEOUT"

#: The providers this build can actually speak. Two, and neither is a vendor:
#: an OpenAI-compatible endpoint (a family), and — since 30 November 2026 — the
#: node's own switchboard, `node:`, asked for a ROLE instead of a model.
PROVIDERS = ("openai", "node")

#: What the model is told. Short and closed on purpose: it must choose among the
#: tools the registry declares and answer JSON, and `llm_parse` refuses anything
#: that names a tool which does not exist — so a hallucination costs a shrug and
#: not a wrong record.
SYSTEM_PROMPT = (
    "You route a field archaeologist's dictated sentence to one of the tools "
    "listed below. Answer with JSON only: "
    '{"tool": "<one of the tool names>", "slots": {...}} '
    "— or {\"tool\": null} when none of them fits. Never invent a tool name. "
    "The slots you may fill are the ones each tool declares."
)


#: What the model is told when it TRANSLATES. Closed for the same reason: the
#: answer becomes a record (a TranslationNode, marked AI and waiting for a
#: person), so it must be the translation and nothing around it.
TRANSLATE_PROMPT = (
    "You translate a text written on an archaeological excavation from the "
    "language tagged {source} into the language tagged {target} (BCP 47). "
    "Answer with the translation only: no quotes, no comments, no notes. Keep "
    "unit numbers, codes and proper names as they are."
)


class IntentModelError(RuntimeError):
    """The configuration is half-done. Raised at STARTUP, where somebody is
    watching, and never converted into a quiet fallback."""


def _is_local(endpoint: str) -> bool:
    """Is this endpoint on the node, or on its LAN?

    Design note §5: nothing may silently leave the excavation. This does not
    decide anything by itself — it decides what the node SAYS (loudly, at
    startup and in what it publishes), because refusing outright is E.D.'s call
    and not this module's. See the report of 2026-09-02.

    Conservative on purpose: when the host cannot be read, the answer is «not
    local». A wrong «local» would silence exactly the warning that matters.
    """
    import ipaddress
    import urllib.parse

    host = (urllib.parse.urlsplit(endpoint).hostname or "").strip().lower()
    if not host:
        return False
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        return True
    # a bare hostname with no dots is a LAN name (the node's own `fcn`, say)
    if "." not in host and ":" not in host:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False          # a name that resolves somewhere: not our business
    return bool(address.is_loopback or address.is_private or address.is_link_local)


class OpenAICompatibleIntentModel:
    """An intent router over a local OpenAI-compatible `/chat/completions`.

    `urllib` and not a client library: this is one POST with a JSON body, and a
    dependency for that would be a dependency a node carries whether or not it
    ever loads a model. Imported inside the call for the same reason.
    """

    provider = "openai"

    def __init__(self, model: str, endpoint: str, timeout: float = 8.0):
        self.model = model
        self.endpoint = endpoint.rstrip("/")
        self.timeout = timeout

    @property
    def local(self) -> bool:
        return _is_local(self.endpoint)

    def describe(self) -> str:
        where = self.endpoint if self.local else f"{self.endpoint} — NOT LOCAL"
        return f"openai-compatible ({self.model} @ {where})"

    def _complete(self, messages: List[Dict[str, str]]) -> Optional[str]:
        """ONE POST to `/chat/completions`, the answer's text or None.

        Shared by the two things the node's model is asked — routing a
        sentence (`parse`) and translating a text (`translate`) — so the
        endpoint, the timeout and the refusal to raise are one rule, not two.
        """
        import json
        import urllib.error
        import urllib.request

        body = json.dumps({
            "model": self.model,
            "temperature": 0,
            "messages": messages,
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{self.endpoint}/chat/completions", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as answer:
                payload = json.loads(answer.read())
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.warning("the model at %s did not answer (%s) — the rules had "
                        "their turn and the assistant will say it did not "
                        "understand", self.endpoint, exc)
            return None
        try:
            return str(payload["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            log.warning("the model at %s answered a shape this build does "
                        "not know", self.endpoint)
            return None

    def parse(self, transcript: str, tools: List[Dict[str, Any]]
              ) -> Optional[Dict[str, Any]]:
        """A sentence and the available tools in, `{tool, slots}` out or None.

        Every failure returns None rather than raising: `llm_parse` already
        treats a model that fell over as «I did not understand», and the rules
        have had their turn. What must NOT happen here is an exception that ends
        somebody's dictation.
        """
        content = self._complete(_parse_messages(transcript, tools))
        if content is None:
            return None
        _note_call(self._answered_by(), "")
        return _read_json(content)

    def translate(self, text: str, *, source: str, target: str
                  ) -> Optional[str]:
        """The text in another language, or None — the second thing the node's
        model is asked (2026-10-31, «Traduci»). Same endpoint, same refusal
        to raise; what it answers becomes a TranslationNode `method: ai`, never
        the original (`app/traduzione.py`)."""
        content = self._complete(_translate_messages(text, source, target))
        if content is None:
            return None
        _note_call(self._answered_by(), "")
        return _clean_translation(content)

    def _answered_by(self) -> Dict[str, Any]:
        """Chi ha risposto, detto come lo dice il nodo. `sovereign` è falso: un
        modello che nessuno ha validato, anche se gira qui, il nodo lo conta
        come esterno (REST-API, «Which models this node offers») — e qui non
        c'è nessuno che l'abbia validato."""
        return {"id": self.model, "runs_at": "local" if self.local else "external",
                "sovereign": False, "provider": "openai-compatible"}


def _parse_messages(transcript: str, tools: List[Dict[str, Any]]
                    ) -> List[Dict[str, str]]:
    """What the model is told to ROUTE a sentence — the same words whether it
    answers on this machine or behind the node's switchboard."""
    import json

    catalogue = [
        {"name": tool.get("name"), "intents": tool.get("intents"),
         "slots": tool.get("slots")}
        for tool in tools
    ]
    return [
        {"role": "system",
         "content": SYSTEM_PROMPT + "\n\nTools:\n"
                    + json.dumps(catalogue, ensure_ascii=False)},
        {"role": "user", "content": transcript},
    ]


def _read_json(content: str) -> Optional[Dict[str, Any]]:
    """The first `{...}` of an answer, or None.

    A local model often wraps its JSON in prose or a fence. Reading the first
    `{...}` is not sloppiness: refusing an otherwise good answer because it
    arrived inside a code fence would make the capability look broken on half
    the models an operator might install."""
    import json

    text = (content or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        found = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def _translate_messages(text: str, source: str, target: str) -> List[Dict[str, str]]:
    return [
        {"role": "system",
         "content": TRANSLATE_PROMPT.format(source=source, target=target)},
        {"role": "user", "content": text},
    ]


def _clean_translation(content: str) -> Optional[str]:
    said = (content or "").strip()
    # a fence around a plain text is the same habit as around JSON
    if said.startswith("```") and said.endswith("```"):
        said = said.strip("`").split("\n", 1)[-1].strip()
    return said or None


# ── il nodo al posto dell'endpoint (30 novembre 2026) ───────────────────────
#
# Il nodo ha un CENTRALINO: un cliente chiede un RUOLO e il nodo sceglie il
# modello che lo copre, i sovrani davanti (`stratigraph-server`, REST-API,
# «Asking a model something»). Qui si aggiunge il fornitore che gli parla —
# `node:` — senza toccare la forma del seam: un fornitore in più.
#
# TRE COSE CHE CAMBIANO PER CHI SCAVA, e ciascuna ha il suo pezzo qui sotto:
#
# 1. la risposta dice SEMPRE chi ha risposto (`answered_by`), e la si porta
#    fino allo schermo e fino al processo scritto nel grafo;
# 2. un ruolo coperto solo da un servizio di terzi risponde 409 con l'AVVISO:
#    non è un errore da ingoiare, è `ExternalModelWarning`, che `understand`
#    restituisce come domanda a chi ha il telefono in mano;
# 3. ogni chiamata lascia una RICEVUTA (`call_ref`), che viaggia con ciò che
#    ne nasce fino a `transformation.model_call`.
#
# E NESSUNA CHIAVE QUI. Le chiavi dei servizi sono del nodo; StratiField gli
# presenta soltanto la firma della persona che parla — la stessa che presenta
# alla stanza, mai scritta, mai registrata.

#: I ruoli che il centralino conosce (REST-API, «Which models this node
#: offers»). StratiField ne chiede due: l'instradamento di una frase e la
#: traduzione. Gli altri si nominano solo per rifiutare un refuso all'avvio.
ROLES = ("translation", "sheet_and_commands", "long_reasoning",
         "transcription", "image_reading")
#: Il ruolo che instrada una frase detta in trincea verso uno strumento.
PARSE_ROLE = "sheet_and_commands"
#: Il ruolo che traduce («Traduci»).
TRANSLATE_ROLE = "translation"

#: Il modello LOCALE di ripiego, quando il fornitore è `node:` — `openai:<m>`
#: o `<m>`, all'indirizzo di `EM_STRATIFIELD_INTENT_ENDPOINT`. Facoltativo: senza,
#: un telefono staccato dal nodo si affida alle regole sole.
INTENT_FALLBACK_VAR = "EM_STRATIFIELD_INTENT_FALLBACK"


class ExternalModelWarning(Exception):
    """Il nodo NON ha chiamato: il ruolo è coperto solo da un servizio di terzi.

    Porta la frase del nodo così com'è (è scritta per essere letta) e i suoi
    pezzi (`warning`: il modello, il fornitore, la stanza, chi ha depositato
    materiale sotto embargo). Non è un rifiuto: un sì è a un campo di distanza.
    """

    def __init__(self, message: str, warning: Optional[Dict[str, Any]] = None,
                 role: str = ""):
        super().__init__(message)
        self.message = message
        self.warning = dict(warning or {})
        self.role = role

    def as_dict(self) -> Dict[str, Any]:
        return {"message": self.message, "warning": self.warning,
                "role": self.role,
                "service": str(self.warning.get("model") or ""),
                "provider": str(self.warning.get("provider") or "")}


class NodeUnreachable(Exception):
    """Il nodo non ha dato una risposta da usare. Per chi chiama è la
    condizione normale di un telefono staccato: si ripiega, se si può."""


@dataclass
class Asking:
    """A NOME DI CHI si chiede al nodo, e dove — per una richiesta sola.

    Lo mette `main._scope` all'inizio di ogni richiesta. `bearer` è la firma
    della persona: si presenta al nodo che il nodo stesso ha nominato e a
    nessun altro, e non si scrive da nessuna parte."""

    server: str = ""
    bearer: str = ""
    room: str = ""
    #: `None` — nessuno ha ancora chiesto; `True` — la persona ha visto
    #: l'avviso e dice di andare avanti; `False` — ha detto di no
    accept_external: Optional[bool] = None

    def __repr__(self) -> str:            # la firma non finisce in un log
        return (f"Asking(server={self.server!r}, room={self.room!r}, "
                f"accept_external={self.accept_external!r})")


_ASKING: "contextvars.ContextVar[Optional[Asking]]" = contextvars.ContextVar(
    "stratifield_asking", default=None)
_LAST: "contextvars.ContextVar[Optional[Dict[str, Any]]]" = contextvars.ContextVar(
    "stratifield_last_call", default=None)


def asking_as(server: str = "", bearer: str = "", room: str = "",
              accept_external: Optional[bool] = None) -> Asking:
    """Dichiara a nome di chi, per QUESTA richiesta, si chiede al nodo."""
    asking = Asking(server=(server or "").rstrip("/"), bearer=bearer or "",
                    room=room or "", accept_external=accept_external)
    _ASKING.set(asking)
    _LAST.set(None)
    return asking


def accept_external(value: Optional[bool]) -> None:
    """La risposta della persona all'avviso di uscita, per questa richiesta."""
    asking = _ASKING.get()
    if asking is None:
        asking = Asking()
        _ASKING.set(asking)
    asking.accept_external = value


def _note_call(answered_by: Dict[str, Any], call_ref: str,
               caveat: Any = None) -> None:
    _LAST.set({"answered_by": dict(answered_by), "call_ref": call_ref or "",
               **({"caveat": caveat} if caveat else {})})


def last_call() -> Optional[Dict[str, Any]]:
    """L'ultima risposta di un modello in questa richiesta: `{answered_by,
    call_ref}`, o None. È ciò che lo schermo mostra e il grafo ricorda."""
    found = _LAST.get()
    return dict(found) if found else None


def transformation() -> Dict[str, Any]:
    """`{"model_call": <call_ref>}` per il deposito di un file nato da una
    risposta del nodo — o `{}`, quando nessuna ricevuta c'è da portare."""
    found = _LAST.get() or {}
    ref = str(found.get("call_ref") or "")
    return {"model_call": ref} if ref else {}


class NodeAskModel:
    """Il fornitore `node:` — chiede al CENTRALINO del nodo un ruolo.

    `POST <server>/v1/ask` col token della persona, `{role, messages, room}`.
    Nessun nome di modello: lo sceglie chi gestisce il nodo. `urllib` per la
    stessa ragione di `OpenAICompatibleIntentModel`.
    """

    provider = "node"
    #: il centralino è il nodo: niente lascia il telefono verso un indirizzo
    #: che il nodo non abbia nominato
    local = True

    def __init__(self, timeout: float = 8.0, parse_role: str = PARSE_ROLE):
        self.timeout = timeout
        self.parse_role = parse_role
        self.model = ""

    def describe(self) -> str:
        return (f"node (POST /v1/ask, ruolo {self.parse_role} e "
                f"{TRANSLATE_ROLE}: il modello lo sceglie il nodo)")

    def ask(self, role: str, messages: List[Dict[str, str]]) -> str:
        """UNA domanda al centralino. Il testo della risposta, oppure:

        * `ExternalModelWarning` — 409, l'avviso di uscita;
        * `NodeUnreachable` — tutto il resto (nessun nodo, nessuna firma,
          nessuna rete, un 5xx, un 4xx): chi chiama ripiega se può.
        """
        import json
        import urllib.error
        import urllib.request

        asking = _ASKING.get()
        if asking is None or not asking.server:
            raise NodeUnreachable("nessun nodo nominato per questa richiesta")
        if not asking.bearer:
            raise NodeUnreachable("nessuna firma da presentare al nodo")
        body: Dict[str, Any] = {"role": role, "messages": messages,
                                "temperature": 0}
        if asking.room:
            body["room"] = asking.room
        if asking.accept_external:
            body["accept_external"] = True
        request = urllib.request.Request(
            f"{asking.server}/v1/ask",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {asking.bearer}"},
            method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as answer:
                payload = json.loads(answer.read())
        except urllib.error.HTTPError as refused:
            status = refused.code
            try:
                said = json.loads(refused.read() or b"{}")
            except ValueError:
                said = {}
            detail = said.get("detail") if isinstance(said, dict) else None
            if status == 409 and isinstance(detail, dict) and detail.get("message"):
                raise ExternalModelWarning(str(detail["message"]),
                                           detail.get("warning"), role) from None
            if status == 409 and isinstance(detail, str) and detail:
                raise ExternalModelWarning(detail, {}, role) from None
            log.warning("the node at %s did not answer the role %s (HTTP %s) — "
                        "falling back where a local model exists",
                        asking.server, role, status)
            raise NodeUnreachable(f"HTTP {status}") from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.warning("the node at %s is not reachable (%s) — falling back "
                        "where a local model exists", asking.server,
                        type(exc).__name__)
            raise NodeUnreachable(type(exc).__name__) from None
        if not isinstance(payload, dict) or "answer" not in payload:
            raise NodeUnreachable("a shape this build does not know")
        answered_by = payload.get("answered_by") or {}
        if not isinstance(answered_by, dict):
            answered_by = {}
        self.model = str(answered_by.get("id") or "")
        _note_call(answered_by, str(payload.get("call_ref") or ""),
                   payload.get("caveat"))
        return str(payload.get("answer") or "")


class NodeFirst:
    """IL NODO PER PRIMO, L'ENDPOINT LOCALE COME RIPIEGO.

    Dove il nodo risponde, risponde lui: così il conto esiste, la provenienza
    esiste, e il modello lo sceglie chi gestisce il nodo. Quando non risponde —
    la condizione normale di un telefono staccato — l'endpoint locale di oggi,
    SE C'È. Un avviso di uscita NON fa ripiegare: è una domanda per la persona,
    e girarle intorno con un altro modello sarebbe ingoiarla.
    """

    provider = "node"

    def __init__(self, node: NodeAskModel,
                 fallback: Optional["OpenAICompatibleIntentModel"] = None):
        self.node = node
        self.fallback = fallback

    @property
    def local(self) -> bool:
        """Il nodo è il nodo; ciò che può uscire è il RIPIEGO, se non è locale
        (decisione di E.D. del 30 novembre 2026: un caveat, non un rifiuto)."""
        return self.fallback is None or self.fallback.local

    @property
    def model(self) -> str:
        found = last_call() or {}
        return str((found.get("answered_by") or {}).get("id") or "")

    def describe(self) -> str:
        tail = (f"; ripiego locale {self.fallback.describe()}" if self.fallback
                else "; nessun ripiego locale: senza nodo, le regole sole")
        return self.node.describe() + tail

    def parse(self, transcript: str, tools: List[Dict[str, Any]]
              ) -> Optional[Dict[str, Any]]:
        try:
            content = self.node.ask(self.node.parse_role,
                                    _parse_messages(transcript, tools))
        except NodeUnreachable:
            return self.fallback.parse(transcript, tools) if self.fallback else None
        return _read_json(content)

    def translate(self, text: str, *, source: str, target: str) -> Optional[str]:
        try:
            content = self.node.ask(TRANSLATE_ROLE,
                                    _translate_messages(text, source, target))
        except NodeUnreachable:
            if self.fallback is None:
                return None
            return self.fallback.translate(text, source=source, target=target)
        return _clean_translation(content)


def intent_model_from_env(environ: Optional[Dict[str, str]] = None
                          ) -> Optional[IntentModel]:
    """The model when the node names one, `None` otherwise.

    Raises :class:`IntentModelError` on a HALF configuration — a model with no
    endpoint, an endpoint with no model, an unknown provider — because falling
    back would leave an operator believing dictation is being interpreted on
    their node when it is not. Same refusal `speech.py` makes, and same reason.
    """
    env = dict(environ if environ is not None else os.environ)
    spec = _read(INTENT_MODEL_VAR, env)
    endpoint = _read(INTENT_ENDPOINT_VAR, env)

    if not spec:
        if endpoint:
            raise IntentModelError(
                f"{INTENT_ENDPOINT_VAR} is set but {INTENT_MODEL_VAR} is not, so "
                f"this node names a place and no model. Refusing to start rather "
                f"than running with the rules only while somebody believes a "
                f"model is answering. Set {INTENT_MODEL_VAR} "
                f"(e.g. openai:llama3.2), or unset both.")
        return None

    timeout = _timeout_from(env)

    head = spec.split(":", 1)[0].strip().lower()
    if head == "node":
        return _node_from(env, spec, endpoint, timeout)
    if _read(INTENT_FALLBACK_VAR, env):
        raise IntentModelError(
            f"{INTENT_FALLBACK_VAR} is set but {INTENT_MODEL_VAR}={spec!r} does "
            f"not ask the node: a fallback is the local model used when the node "
            f"does not answer, and here there is no node to fall back from. Set "
            f"{INTENT_MODEL_VAR}=node: or unset {INTENT_FALLBACK_VAR}.")
    engine = _openai_from(spec, endpoint, timeout, INTENT_MODEL_VAR)
    if engine.local:
        log.info("intent: %s", engine.describe())
    else:
        # LOUD, and in two places (here and what the node publishes): this is the
        # one configuration that can send an excavation's words off the site.
        log.warning(
            "intent: the model endpoint %s is NOT local (not loopback, not a "
            "private address, not a .local name). Every sentence somebody "
            "dictates will leave this node. Design note §5 calls that an "
            "incident, not a fallback — if it is deliberate, it is at least now "
            "on the record.", endpoint)
    return engine


def _timeout_from(env: Dict[str, str]) -> float:
    raw_timeout = _read(INTENT_TIMEOUT_VAR, env)
    if not raw_timeout:
        return 8.0
    try:
        return float(raw_timeout)
    except ValueError:
        raise IntentModelError(
            f"{INTENT_TIMEOUT_VAR}={raw_timeout!r} is not a number of "
            f"seconds.") from None


def _openai_from(spec: str, endpoint: str, timeout: float,
                 var: str) -> OpenAICompatibleIntentModel:
    """`openai:<model>` (o `<model>`) all'indirizzo `endpoint`, o il rifiuto."""
    provider, _, model = spec.partition(":")
    if not model:
        provider, model = "openai", provider     # a bare model name
    provider = provider.strip().lower()
    model = model.strip()
    if provider not in PROVIDERS or provider == "node":
        raise IntentModelError(
            f"{var}={spec!r} names the provider {provider!r}, which "
            f"this build cannot speak here. It speaks: {', '.join(PROVIDERS)} — "
            f"the node's switchboard (`node:`), or an OpenAI-compatible "
            f"endpoint, which is what Ollama, llama.cpp, llamafile and vLLM all "
            f"expose. Saying so beats pretending.")
    if not model:
        raise IntentModelError(f"{var}={spec!r} names no model.")
    if not endpoint:
        raise IntentModelError(
            f"{var} names {model!r} but {INTENT_ENDPOINT_VAR} is "
            f"not set, and there is NO DEFAULT — a default would be somebody's "
            f"cloud, and an excavation's words must not leave it because a "
            f"variable was missing (design note §5). Point it at the model on "
            f"this node, e.g. http://127.0.0.1:11434/v1")
    return OpenAICompatibleIntentModel(model, endpoint, timeout)


def _node_from(env: Dict[str, str], spec: str, endpoint: str,
               timeout: float) -> NodeFirst:
    """`node:` — o `node:<ruolo>` per instradare le frasi con un altro ruolo.

    Il ripiego è `EM_STRATIFIELD_INTENT_FALLBACK` + `EM_STRATIFIELD_INTENT_ENDPOINT`.
    Un ripiego NON LOCALE non si rifiuta all'avvio (decisione di E.D. del 30
    novembre 2026, che rovescia quella della mattina): è un CAVEAT. Il nodo si
    avvia, il log lo dice forte (WARNING), `/health` lo pubblica
    (`capabilities[intent].missing`, `engine` «NOT LOCAL»), e ogni risposta che
    arriva da lì porta il segno di modello esterno (`answered_by.runs_at =
    "external"`, `sovereign: false`), che il telefono mostra come «servizio
    ESTERNO». Lo stesso trattamento di `openai:` da solo con un endpoint non
    locale.
    """
    role = spec.split(":", 1)[1].strip() if ":" in spec else ""
    role = role or PARSE_ROLE
    if role not in ROLES:
        raise IntentModelError(
            f"{INTENT_MODEL_VAR}={spec!r} asks the node for the role {role!r}, "
            f"which the node's switchboard does not know. Roles: "
            f"{', '.join(ROLES)}. A model is never named here: the node chooses "
            f"it.")
    fallback_spec = _read(INTENT_FALLBACK_VAR, env)
    fallback: Optional[OpenAICompatibleIntentModel] = None
    if fallback_spec:
        fallback = _openai_from(fallback_spec, endpoint, timeout, INTENT_FALLBACK_VAR)
        if not fallback.local:
            # LOUD, and published (`/health`): a caveat, not a refusal
            log.warning(
                "intent: the FALLBACK %s at %s is NOT local (not loopback, not a "
                "private address, not a .local name). When the node does not "
                "answer, every sentence somebody dictates will leave this node, "
                "and each answer from there is marked as an external model. "
                "Design note §5 calls that an incident, not a fallback — if it "
                "is deliberate, it is at least now on the record.",
                fallback.model, endpoint)
    elif endpoint:
        raise IntentModelError(
            f"{INTENT_ENDPOINT_VAR} is set but {INTENT_FALLBACK_VAR} is not: with "
            f"{INTENT_MODEL_VAR}=node: the endpoint is the LOCAL FALLBACK, and it "
            f"needs the model it serves (e.g. openai:llama3.2). Set it, or unset "
            f"the endpoint.")
    engine = NodeFirst(NodeAskModel(timeout=timeout, parse_role=role), fallback)
    log.info("intent: %s", engine.describe())
    return engine


def describe(model: Optional[IntentModel]) -> str:
    """For `/health`: WHICH engine is interpreting, not whether one is.

    A boolean was not enough (design note §4): that string is provenance, and a
    datum without the name of the engine that produced it is a datum nobody can
    argue about later.

    WHAT THIS NO LONGER SAYS, and why. It used to name the two variables here
    too, because when it was written the node published them nowhere else. It
    does now — `capabilities[].missing`, which the room server forwards and the
    node's front door renders — and carrying them in both places made the front
    door read them out twice, once inside this sentence and once under «needs».
    Measured on screen on 2026-09-02.

    So the division is: this says WHICH ENGINE, `missing` says WHAT WOULD
    CONFIGURE ONE. One fact, one field.
    """
    if model is None:
        return "rules only"
    described = getattr(model, "describe", None)
    if callable(described):
        return str(described())
    return type(model).__name__
