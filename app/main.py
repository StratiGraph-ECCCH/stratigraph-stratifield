"""StratiField — the field assistant, as a service.

*An orchestrator.* Voice or text comes in, an intent comes out, a tool acts, and
what changes is a **DTC-attributed write on the shared graph**. It does not
rebuild the pieces that exist: ARC's ATRIUM captures voice, Whisper transcribes
on the Field Computing Node, PyArchInit and iDAI.field record contexts, Tropy
and the object store hold media. What was missing — and what this is — is the
**convergence and orchestration layer** (design note §1).

The centre of gravity is `contract.py`, not this file. Everything here is
plumbing over it: a route that takes audio or text, the engine that turns it
into words, the parser that turns words into an intent, the registry that turns
an intent into an act. Read that file first; this one only wires.

**Three rules, inherited and not re-litigated:**

1. **the domain lives in s3Dgraphy.** What a stratigraphic unit is, what a
   resource attached to one means — the library decides, and the tools ask it;
2. **the author is the token's.** Never a field the client filled in. A record
   without a verifiable hand behind it is one nobody can defend;
3. **offline-first.** The node is the host. Nothing here calls out to a cloud,
   and everything works with no network beyond the trench — the room adds reach,
   it is not a precondition.

`/health` says what this node can actually do: which tools are registered, which
speech engine is listening, whether an intent model is loaded, where writes are
going. On a dig, "is what I just said reaching the others?" is the first
question anybody asks, and it deserves an answer that is one GET away.
"""

from __future__ import annotations

import base64
import contextlib
import contextvars
import json
import logging
import os
import pathlib
import time

from typing import Any, Dict, List, Optional, Tuple

from fastapi import (APIRouter, Body, FastAPI, File, Form, HTTPException,
                     Request, UploadFile, WebSocket, WebSocketDisconnect)
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import assets, handoff
from .assets import describe as asset_describe
from .bridge import bridge_for, queues_beside
from .nomi import container_path, stratifield, warn_old_names
from .spool import describe as larder_describe
from .spool import shared_name, spool_from_env
from .auth import _TOKEN_SUFFIX as TOKEN_SUFFIX
from .auth import AuthDependency, authenticator, principal_orcid
from .contract import GraphDelta, ToolResult, invoke, stable_id
from . import conversazione
from .intent import COMMAND_LANGUAGE, understand
from .intent import describe as intent_describe
from .intent import (accept_external as _accept_external, asking_as,
                     intent_model_from_env, last_call)
from .speech import describe as stt_describe
from .speech import stt_from_env, voice_from_env, describe_voice
from . import carta, frasario, ingresso, nodo, nome, voce
from .tools import build_registry, is_recording, make_deposit_dictation
from .scrivani import NotTrusted, Scrivani
from .writer import AccessRefused, LocalWriter, RoomRefused, RoomWriter
from .writer import BURSTS, SEATED
from .writer import describe as writer_describe
from .writer import rooms_listed
from .writer import writer_from_env

try:
    import s3dgraphy  # noqa: F401  — the domain; a clear failure beats a mystery
except ImportError as exc:  # pragma: no cover
    raise RuntimeError(
        "StratiField needs s3dgraphy importable: pip install s3dgraphy "
        f"(or -e ../s3Dgraphy). {exc}") from exc

# THE VERSION, and the convention is not this service's to invent.
#
#     <major EM>.<minor EM>.<the tool's own iteration>
#
# The first two segments declare which Extended Matrix language this build
# speaks; the third is its own history. **A tool cannot be more stable than the
# language it speaks**: while s3Dgraphy is `1.6.0.devN`, so is this.
#
# Measured, not assumed: s3Dgraphy is `1.6.0.dev17`, and EM-blender-tools
# already carries `1.6.0-dev.8` beside an s3dgraphy wheel of `1.6.0.dev16`, so
# the convention existed and was adopted half-way. `0.1.0.dev0` meant this
# service had never been versioned at all.
#
# The third segment is the COORDINATE OF A TEST REPORT: «on dev2 this no longer
# happens» is information, «on the latest version» is not.
__version__ = "1.6.0.dev21"

log = logging.getLogger("stratifield")


@contextlib.asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Sedersi all'avvio, e alzarsi quando il servizio finisce.

    **All'avvio e non alla prima consegna**, ed è tutta la differenza fra un
    seduto e un corrispondente: se il posto si prendesse alla prima operazione,
    un assistente aperto e fermo — che è la maggior parte del tempo di un
    telefono in cantiere — non sarebbe nella stanza, e nessuno lì dentro
    saprebbe che c'è.

    **Non può impedire l'avvio.** La stanza può essere giù, il token scaduto, il
    telefono senza campo: sono i casi normali, non guasti di configurazione. Ci
    si siede alla prima occasione utile (`_seated`), e nel frattempo il servizio
    lavora sul container locale — che è il ponte già costruito.
    """
    # SOLO SE IL NODO L'HA DICHIARATO (1 dicembre): `EM_STRATIFIELD_SEAT=seated`
    # è il nodo headless che sta davvero nella stanza. Senza, consegna a
    # raffiche come tutti quelli che non dichiarano niente — un nodo muto non
    # occupa un posto nel roster degli altri.
    sit = (getattr(WRITER, "_seated", None)
           if getattr(WRITER, "seat_mode", None) == SEATED else None)
    if sit is not None:
        WRITER.declare_seated(None)
        try:
            sit()
            log.info("seduti nella stanza")
        except Exception as exc:      # noqa: BLE001
            log.info("non seduti (per ora): %s", exc)
        # …e si RESTA seduti: il sorvegliante riprende il posto quando cade,
        # che è quello che succede a ogni riavvio del relay e a ogni buco di
        # rete. Senza, «seduto» durerebbe fino al primo singhiozzo.
        # Dal 12 ottobre col rientro dello SCRIVANO (`RoomWriter.keep_seated`),
        # che attraversa la coda: il socket da solo non la consegnava.
        # (`declare_seated` qui sopra lo ha già messo, col battito)
    yield
    leave = getattr(WRITER, "close", None)
    if leave is not None:
        try:
            leave()
        except Exception:             # noqa: BLE001 — alzarsi non deve fallire
            pass
    # …e si alzano anche le persone: ognuna sedeva a nome suo
    SCRIVANI.close_all()


app = FastAPI(
    lifespan=_lifespan,
    title="StratiField",
    version=__version__,
    summary="The StratiGraph field assistant: voice → intent → tool → a "
            "DTC-attributed write on the shared graph.",
    description=__doc__,
)

#: GLI SCRIVANI CHE QUESTA RICHIESTA HA USATO — riempita da `_scope_of`, letta
#: da `_leave_the_room_after` quando la risposta è pronta. Una lista e non un
#: valore: il contesto si copia nel thread della rotta, l'oggetto no.
_TOUCHED: "contextvars.ContextVar[Optional[List[Any]]]" = contextvars.ContextVar(
    "stratifield_touched", default=None)


def _touch(writer: Any) -> None:
    touched = _TOUCHED.get()
    enter = getattr(writer, "enter_request", None)
    if touched is None or enter is None:
        return
    enter()
    touched.append(writer)


@app.middleware("http")
async def _leave_the_room_after(request: Request, call_next):
    """A RAFFICHE, il socket si chiude quando finisce l'atto che l'ha aperto.

    Il confine è la richiesta, e non l'operazione: una scheda è molte
    operazioni, una dettatura legge e poi scrive, e chiudere in mezzo vorrebbe
    dire rientrare (e ricomparire nel roster) tre volte per un gesto solo. Chi
    ha dichiarato di sedere (`RoomWriter.declare_seated`) non passa di qui: il
    suo posto lo decide la dichiarazione.
    """
    touched: List[Any] = []
    token = _TOUCHED.set(touched)
    try:
        return await call_next(request)
    finally:
        _TOUCHED.reset(token)
        for writer in touched:
            if writer.leave_request() == 0 and writer.seat_mode != SEATED:
                # chiudere aspetta il lettore (fino a un secondo): non nel loop
                await run_in_threadpool(writer.pass_by)

#: Built at import, so a misconfiguration fails at STARTUP rather than in a
#: trench. The order matters: the writer may refuse (a room with no token).
#: LA DISPENSA, costruita UNA VOLTA e data a tutti e due — lo scrivano, che
#: decide quando i byte salgono, e i tool, che ce li mettono. Due istanze sulla
#: stessa directory sarebbero due processi con la stessa coda: il difetto che il
#: `flock` di `bridge.py` esiste per chiudere, riaperto un metro più in là.
#:
#: E costruita QUI e non dentro `writer_from_env` per una ragione misurata
#: stanotte: senza stanza lo scrivano è un `LocalWriter`, che non ha una
#: dispensa — e un nodo senza stanza è esattamente il nodo di campo, cioè
#: quello che ne ha più bisogno. La prima versione la prendeva dal writer e
#: `/health` diceva «nessuna» con la variabile impostata.
#: UN NOME SOLO (30 novembre 2026): un nodo acceso con soli `EM_CHATBOT_*` lo
#: dice in una riga, una volta, e continua — i nomi vecchi sono alias.
warn_old_names()

LARDER = spool_from_env()

#: IL CONTAINER LOCALE, costruito qui e passato: dal 2 ottobre lo scrivano si
#: può sostituire a caldo (`POST /v1/room`), e ogni scrivano nuovo deve ricevere
#: **questo** container e non costruirsene un secondo sullo stesso file.
LOCAL = LocalWriter(container_path(),
                    study=stratifield("STUDY") or "Scavo")
WRITER = writer_from_env(spool=LARDER, local=LOCAL)

STT = stt_from_env()
#: I DUE MOTORI DI ARC (18 dicembre 2026): `None` dove il nodo non li nomina.
#: Mai un sostituto silenzioso: senza streaming la pagina offre di scrivere.
STREAMING, OFFLINE = voice_from_env()
#: who reads a confirmed command (`EM_STRATIFIELD_INTERPRETER`): a wrong value
#: stops the start, as a wrong command mode does
INTERPRETER = carta.interpreter_road()

#: LO STORE CHE I TOOL VEDONO. Se questo nodo ha una dispensa è quella, e non
#: il bucket S3: `Spool` implementa lo stesso `AssetStore`, quindi nessun tool sa la
#: differenza — cambia solo QUANDO si parla con la rete. Un nodo di scrivania
#: senza dispensa continua a scrivere diritto nel bucket, che è la cosa giusta
#: quando la rete è sotto il tavolo.
#: E `assets.ASSET_STORE` si LEGGE solo se non c'è una dispensa: leggerlo è
#: quello che lo costruisce, e costruirlo è un giro di rete. Un nodo di campo
#: con la dispensa non deve chiedere niente a nessuno per accendersi.
STORE = LARDER if LARDER is not None else assets.ASSET_STORE

#: The intent model is OPTIONAL and absent by default. The rules answer the
#: field card's commands, which is what the MVP needs; a model is used on the
#: node when the node names one, and `/health` says WHICH.
#:
#: Built at import for the reason `WRITER` and `STT` are: a HALF configuration
#: must refuse where somebody is watching, not on the first dictation in a
#: trench. Until 2026-09-02 this was a bare `None` and nothing could set it —
#: `/health` declared a capability that had no switch.
#:
#: The order is untouched and stays untouched: **rules first, model second.** The
#: field vocabulary is closed and designed on purpose; asking a model to
#: interpret a sentence that matches it exactly would be slower, less
#: predictable, and occasionally wrong. And the model still chooses only among
#: the tools the registry declares (`llm_parse`).
INTENT_MODEL = intent_model_from_env()

#: «TRADUCI» (2026-10-31) — the node's model, asked the second thing it can be
#: asked. Not a second configuration: one model on the node, the one
#: `EM_STRATIFIELD_INTENT_MODEL` names. What it translates becomes a TranslationNode
#: `method: ai` beside the original (`tools.translate_text`), never the original.
TRANSLATOR = (INTENT_MODEL if callable(getattr(INTENT_MODEL, "translate", None))
              else None)
REGISTRY = build_registry(WRITER, STORE, translator=TRANSLATOR)

v1 = APIRouter(prefix="/v1", dependencies=[AuthDependency])
public = APIRouter()


# ── health ────────────────────────────────────────────────────────────────────

class Health(BaseModel):
    ok: bool = True
    service: str = "stratifield"
    #: The name this service answered with until 30 November 2026. Kept beside
    #: the new one while the server half of the rename (stratigraph-server, part
    #: B) is not up everywhere: somebody out there compares this field.
    service_was: str = "stratigraph-chatbot"
    version: str
    #: WHICH graph language this process is actually running. The other two
    #: services of the stack publish it already; this one did not, and that is
    #: how three images installing three different specs went unnoticed. They
    #: share em.json files and one vocabulary — a version that differs is a study
    #: the catalogue indexes differently from how the server wrote it.
    s3dgraphy: str = ""
    auth: str = "dev-no-auth"
    #: WHERE what you say ends up. `local container` means the others will see
    #: it at the next sync, not now — and an operator has to be able to tell.
    writes_to: str = "local container"
    asset_store: str = "memory"
    #: LA DISPENSA: i byte che non hanno ancora raggiunto lo store condiviso.
    #: Detta anche quando è vuota, perché «nessuna dispensa» è una
    #: configurazione — su un nodo di campo vuol dire che una foto scattata
    #: senza rete si perde — e non un dettaglio.
    larder: str = "nessuna (i byte vanno diritti allo store: senza rete si perdono)"
    #: SE IL NODO È SEDUTO NELLA STANZA, adesso: una sessione tenuta di
    #: `app/session.py` — quella del nodo o quella di una persona (dal 25
    #: ottobre ogni persona ha la sua) — letta dal suo `seated` e non dedotta
    #: da `writes_to`. È una proprietà della RETE fra il nodo e la stanza.
    #: È ciò da cui il browser ricava la POSTURA (spec del Foglio §4 bis):
    #: seduto = scrivania, nessuna sessione = in campo, dove il dispositivo
    #: consegna per REST e se ne va. Un booleano e non una frase, perché una
    #: frase si legge male il giorno che cambia forma.
    seated: bool = False
    #: LE CODE CHE QUESTO NODO HA SUL DISCO, una per stanza, con quanto c'è
    #: dentro. Da quando le code sono per stanza esiste un modo nuovo di perdere
    #: del lavoro — ripuntare via da una stanza e dimenticarsene — e l'unica
    #: difesa è che si veda.
    queues: List[Dict[str, Any]] = Field(default_factory=list)
    #: IL SERVER CHE QUESTO NODO USEREBBE, se chi punta dice solo una stanza.
    #: Un indirizzo non è un permesso — è la stessa cosa che il link di consegna
    #: porta in chiaro — e senza, la pagina dovrebbe chiedere di scrivere due
    #: campi per fare una cosa sola.
    server_hint: str = ""
    speech: str = "passthrough"
    #: LA VOCE IN DUE TEMPI (18 dicembre 2026): i due motori di ARC, streaming
    #: (il comando) e offline (il diario), ciascuno con `available`, `engine` e
    #: `mock` — un finto si dice, perché la pagina mostri la casella del testo
    #: da far «sentire» e nessuno scambi una prova per una misura. E il
    #: frasario che le regole leggono (`phrasebook/`, versione e digest).
    voice: Dict[str, Any] = Field(default_factory=dict)
    #: Kept, and DERIVED from the line below: a probe that only ever asked
    #: "is there one?" must not break the day the answer got longer.
    intent_model: bool = False
    #: WHICH engine is interpreting, and which model — or which variable would
    #: name one. A boolean was not enough (design note §4): that string is
    #: PROVENANCE, and a datum without the name of the engine that produced it
    #: is a datum nobody can argue about later. Same shape as `speech` above.
    intent: str = "rules only"
    #: The node's AI capabilities, in the shape design note §4 asks for: a name,
    #: a state, the engine when there is one, and what would configure it when
    #: there is not. This is what `/v1/node`'s public reduction forwards, so a
    #: surface never keeps a list of its own.
    capabilities: List["Capability"] = Field(default_factory=list)
    #: The language this node's command vocabulary is written in. A surface
    #: localised into another language still has to show ITS examples, or it
    #: offers a phrase the node would refuse.
    command_language: str = COMMAND_LANGUAGE
    #: Whether a dictation can be accepted AT ALL. False when no identity
    #: provider is configured: the tools would refuse the write anyway ("Non
    #: posso scrivere senza sapere chi sei"), so a field page that offered an
    #: input box would be collecting words it could never attribute.
    accepts_dictation: bool = True
    #: …and when it cannot, WHAT IS IN THE WAY, by name. Empty otherwise.
    missing: List[str] = Field(default_factory=list)
    #: The registry IS the documentation: what this node can do, by name.
    tools: List[Dict[str, Any]] = Field(default_factory=list)


class Capability(BaseModel):
    """One AI capability of this node, as design note §4 asks it to be said."""

    name: str
    #: `absent` — this node does not do it · `configured` — it names an engine
    #: and the configuration is coherent · `active` — it is loaded here.
    #:
    #: There is no `active` for `intent`, and that is honest rather than lazy:
    #: knowing it would mean reaching the model's endpoint, and a health probe
    #: that makes a network call at import is a health probe that can hang. A
    #: model that does not answer surfaces on FIRST USE, with a line in the log
    #: and an «I did not understand» — the rules having already had their turn.
    state: str = "absent"
    #: which engine and which model. Never empty: when nothing is configured it
    #: says so, because "" would read as a missing field.
    engine: str = ""
    #: the variable(s) that would configure it, when it is absent
    missing: List[str] = Field(default_factory=list)


def _capabilities() -> List[Capability]:
    """What this node can do, and what would make it able.

    ONE builder, so `/health` and — through the room server's probe — the public
    reduction in `/v1/node` cannot tell two different stories. A probe and a gate
    that disagree send two people looking in two places.
    """
    from .intent import INTENT_ENDPOINT_VAR, INTENT_MODEL_VAR

    speech_engine = stt_describe(STT)
    on_node = not speech_engine.startswith("passthrough")
    capabilities = [
        Capability(
            name="speech",
            state="active" if on_node else "absent",
            engine=speech_engine,
            missing=[] if on_node else ["EM_STRATIFIELD_WHISPER_MODEL"],
        ),
        Capability(
            name="intent",
            state="configured" if INTENT_MODEL is not None else "absent",
            engine=intent_describe(INTENT_MODEL),
            missing=([] if INTENT_MODEL is not None
                     else [INTENT_MODEL_VAR, INTENT_ENDPOINT_VAR]),
        ),
        Capability(
            name="translation",
            state="configured" if TRANSLATOR is not None else "absent",
            engine=intent_describe(TRANSLATOR),
            missing=([] if TRANSLATOR is not None
                     else [INTENT_MODEL_VAR, INTENT_ENDPOINT_VAR]),
        ),
    ]
    # …and the one configuration that can send an excavation's words off the
    # site is SAID here as well as logged at startup. Design note §5: silent is
    # what makes it an incident.
    local = getattr(INTENT_MODEL, "local", True)
    if INTENT_MODEL is not None and not local:
        if getattr(INTENT_MODEL, "fallback", None) is not None:
            # `node:` with a non-local fallback (E.D., 30 Nov 2026): a caveat
            said = ("WARNING: the intent FALLBACK endpoint is NOT local — when "
                    "the node does not answer, every dictated sentence leaves "
                    "this node, and its answers are marked as an external model")
        else:
            said = ("WARNING: the intent endpoint is NOT local — every dictated "
                    "sentence leaves this node")
        next(c for c in capabilities if c.name == "intent").missing.append(said)
    return capabilities


def _identity_gaps() -> List[str]:
    """What stands between this node and an ATTRIBUTABLE dictation, by name.

    The habit this follows is the one `auth.py` set when it refuses to start on
    a half-configured realm: say what is not there, rather than behave oddly.
    A field page that meets a bare gate cannot tell «sign in» from «somebody
    forgot a variable», and the person meeting it is standing in a trench.

    Empty when this node enforces tokens — there is then nothing in the way.
    """
    settings = authenticator.settings
    if getattr(settings, "enforcing", False):
        return []
    gaps: List[str] = []
    if not getattr(settings, "issuer", ""):
        gaps.append("OIDC_ISSUER (or TOKEN_ENDPOINT)")
    if not getattr(settings, "audience", ""):
        gaps.append("OIDC_AUDIENCE (or CLIENT_ID_em)")
    if getattr(settings, "anon_declared", False):
        # Not a missing variable — a declared one, and it is still in the way:
        # an anonymous dictation has nobody to attribute.
        gaps.append("EM_STRATIFIELD_ALLOW_ANON is on, and an anonymous dictation "
                    "has no author")
    return gaps


def _s3dgraphy_version() -> str:
    try:
        import s3dgraphy

        return str(getattr(s3dgraphy, "__version__", "") or "")
    except Exception:                                  # noqa: BLE001
        return ""


def _health() -> Health:
    return Health(
        version=__version__,
        s3dgraphy=_s3dgraphy_version(),
        auth=authenticator.settings.describe(),
        writes_to=writer_describe(WRITER),
        # Con la dispensa, lo store condiviso si NOMINA dalla configurazione e
        # non si costruisce: costruirlo è un giro di rete, e una spia che si
        # blocca quando la rete manca è la spia che si spegne quando serve.
        asset_store=(asset_describe(assets.ASSET_STORE) if LARDER is None
                     else shared_name()),
        larder=larder_describe(LARDER),
        seated=(bool(getattr(getattr(WRITER, "session", None), "seated", False))
                or SCRIVANI.seated()),
        queues=queues_beside(LOCAL.path),
        server_hint=(getattr(WRITER, "base_url", "")
                     or (os.environ.get("EM_SERVER_URL") or "").strip()),
        speech=stt_describe(STT),
        voice={**describe_voice(STREAMING, OFFLINE),
               "phrasebook": frasario.version()},
        intent_model=INTENT_MODEL is not None,
        intent=intent_describe(INTENT_MODEL),
        capabilities=_capabilities(),
        accepts_dictation=bool(authenticator.settings.enforcing),
        missing=_identity_gaps(),
        tools=[{"name": d.name, "intents": d.intents, "writes": d.writes,
                "service": d.service} for d in REGISTRY.list()],
    )


@public.get("/health", response_model=Health, tags=["meta"])
def health() -> Health:
    return _health()


@public.get("/v1/health", response_model=Health, tags=["meta"])
def health_v1() -> Health:
    """Same answer as `/health`. A probe belongs to the infrastructure and must
    not have to be edited the day the API is versioned."""
    return _health()


# ── how a browser signs in ────────────────────────────────────────────────────

class AuthConfig(BaseModel):
    """What a BROWSER needs to sign in against this node's realm.

    Public by construction — an issuer and a client id are not secrets, and the
    one thing that would be (a client secret) does not exist for this client: the
    field page is a PUBLIC OIDC client and uses PKCE instead.

    **Why this node answers it rather than the room server.** StratiGraph Server
    exposes the same document, and behind Caddy it is one fetch away at
    `/em/v1/auth-config`. Reaching for it would mean this page knowing that the
    room server lives under `/em` — a second deployment fact, true today,
    invisible when it stops being true, and wrong in the development loop where
    the page is served bare at `:8020`. The page derives everything from its own
    URL (`new URL(".", location.href)`); this route is what makes that enough.
    The SHAPE is deliberately the room server's, field for field, so a client
    that speaks to one speaks to the other.
    """

    #: the realm, e.g. `https://sso.example.org/realms/em`. Empty when this node
    #: runs in dev-no-auth, and the page then SAYS so instead of offering a
    #: sign-in that cannot work.
    issuer: str = ""
    #: the PUBLIC client the browser authenticates as
    client_id: str = ""
    #: where the IdP sends the browser back. Advertised so a deployment can be
    #: read from one place, but the page computes its OWN from the document's
    #: URL — it is served bare at `:8020/` and under `/chat/` behind the proxy —
    #: and sends that. The two must agree with what the realm allows.
    redirect_uri: str = ""
    #: derived from the issuer the way Keycloak lays them out, for the reason
    #: `auth.py` gives about the issuer and the JWKS: two URLs that must agree
    #: are two URLs that will one day disagree.
    authorization_endpoint: str = ""
    token_endpoint: str = ""
    #: the one that closes the shared-device trap. Without it "esci" only
    #: forgets a token, and the next sign-in walks back in on Keycloak's cookie
    #: as the previous person — a tablet that changes hands without changing
    #: author.
    end_session_endpoint: str = ""
    scope: str = "openid profile email"
    #: False when this node enforces nothing. The page then shows the gate with
    #: the honest sentence — a node that cannot attribute must not be offered a
    #: dictation box, because `contract.py` would refuse the write anyway.
    enforcing: bool = False
    #: When it is False, WHAT IS IN THE WAY, by name — the same list `/health`
    #: publishes, from the same helper, so the gate and the probe cannot tell
    #: two different stories. A bare gate leaves the person in front of it
    #: unable to tell «sign in» from «somebody forgot a variable».
    missing: List[str] = Field(default_factory=list)
    #: DOPO QUANTI MINUTI SENZA USO la firma scade su questo nodo da campo, e
    #: la pagina torna a chiedere chi la usa (E.D., 22 dicembre 2026): un
    #: telefono lasciato sul tavolo non resta firmato a nome di chi l'ha
    #: lasciato. `EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES`, 30 se non è scritta;
    #: 0 vuol dire mai.
    idle_minutes: int = 30


def signature_idle_minutes() -> int:
    """`EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES`: un intero ≥ 0, 30 se manca o
    non si legge (detto nel log)."""
    raw = stratifield("SIGNATURE_IDLE_MINUTES", default="30").strip()
    try:
        value = int(raw)
    except ValueError:
        log.warning("EM_STRATIFIELD_SIGNATURE_IDLE_MINUTES=%r non è un numero: "
                    "la firma scade dopo 30 minuti senza uso", raw)
        return 30
    return max(0, value)


@public.get("/v1/auth-config", response_model=AuthConfig, tags=["meta"])
def auth_config() -> AuthConfig:
    """How a browser signs in to THIS node. No secret, by construction.

    `EM_STRATIFIELD_CLIENT_ID` names the public client. It defaults to `em-console`,
    which is the stack's existing PUBLIC browser client, rather than inventing a
    second one: a realm object that does not exist yet produces a Sign in that
    fails at the last step, and this stack already argues (in `auth.py`, about
    the issuer and the JWKS) that two spellings of one thing are two things that
    will disagree. A deployment that wants the field client to be its own realm
    client sets the variable; what it must NOT be is `CLIENT_ID_em`, which is
    confidential and does not do this flow.

    Whichever client it is, the realm must list this page's URL among its valid
    redirect URIs — bare at `:8020/` in development, `…/chat/` behind the node's
    Caddy. That is configuration, not code.
    """
    settings = authenticator.settings
    issuer = str(getattr(settings, "issuer", "") or "")
    client_id = stratifield("CLIENT_ID", default="em-console")
    return AuthConfig(
        issuer=issuer,
        client_id=client_id if issuer else "",
        redirect_uri=stratifield("REDIRECT_URI"),
        authorization_endpoint=(f"{issuer}/protocol/openid-connect/auth"
                                if issuer else ""),
        token_endpoint=(f"{issuer}/protocol/openid-connect/token"
                        if issuer else ""),
        end_session_endpoint=(f"{issuer}/protocol/openid-connect/logout"
                              if issuer else ""),
        scope=stratifield("SCOPE", default="openid profile email"),
        enforcing=bool(getattr(settings, "enforcing", False)),
        missing=_identity_gaps(),
        idle_minutes=signature_idle_minutes(),
    )


# ── the door of a field node: surname (or iD) and password ────────────────────
#
# MICRO le quattro frasi d'accesso (E.D., 1 gennaio 2027). La carta e l'ingresso
# col nome sono del nodo; qui si girano e basta, verso il server che il nodo ha
# nell'ambiente (`app/ingresso.py`).

class FieldSignInIn(BaseModel):
    who: str
    password: str
    new_password: str = ""


class FieldRefreshIn(BaseModel):
    refresh_token: str


@public.get("/v1/entrance", tags=["meta"])
def entrance_card() -> Dict[str, Any]:
    """Della carta del nodo, ciò che serve alla porta: tipo, figlio di, chi lo
    gestisce, e se si entra col cognome."""
    return ingresso.entrance(_node_server())


def _through(path: str, body: Dict[str, Any]) -> Response:
    server = _node_server()
    if not server:
        return JSONResponse(status_code=503, content={"reason": "no_node", "detail": (
            "StratiField does not know which node to ask: EM_SERVER_URL is not set")})
    try:
        status, payload = ingresso.forward(server, path, body)
    except nodo.NodeError as exc:
        return JSONResponse(status_code=502, content={"reason": "no_answer", "detail": str(exc)})
    headers = {}
    if status == 429 and isinstance(payload, dict) and payload.get("retry_after"):
        headers["Retry-After"] = str(payload["retry_after"])
    return JSONResponse(status_code=status, content=payload, headers=headers)


@public.post("/v1/field-sign-in", tags=["meta"])
def field_sign_in(body: FieldSignInIn) -> Response:
    """`POST /v1/field-sign-in` del nodo, senza toccarlo: stato e corpo tornano
    com'erano, e la password non si registra."""
    payload: Dict[str, Any] = {"who": body.who, "password": body.password}
    if body.new_password:
        payload["new_password"] = body.new_password
    return _through("/v1/field-sign-in", payload)


@public.post("/v1/field-sign-in/refresh", tags=["meta"])
def field_sign_in_refresh(body: FieldRefreshIn) -> Response:
    """Il rinnovo di una sessione aperta col cognome: passa dal nodo, perché il
    cliente con cui il nodo entra è suo."""
    return _through("/v1/field-sign-in/refresh", {"refresh_token": body.refresh_token})


# ── the tools, declared ───────────────────────────────────────────────────────

@public.get("/v1/tools", tags=["contract"])
def list_tools() -> Dict[str, Any]:
    """The registry, in full — the interoperability surface, readable.

    Unauthenticated on purpose: a partner writing an adapter needs to see what
    the contract looks like on a node, and a descriptor names capabilities, not
    data. What is behind them is protected; what they ARE is public.
    """
    return {"tools": [d.as_dict() for d in REGISTRY.list()],
            "intents": REGISTRY.intents(),
            # …and WHICH LANGUAGE those phrases are in. Without it a client can
            # read the vocabulary and not know that it is a vocabulary — that
            # these are the words, not a translation of the words.
            "command_language": COMMAND_LANGUAGE}


# ── the schede, as DATA ──────────────────────────────────────────────────────
#
# THE CONSTRAINT THIS SERVES, and it is a hard one (E.D., 5 September): a new
# definition must reach the telephone **without a release of the app**. If
# showing the Spanish sheet meant rebuilding the front-end, the format would not
# be travelling as data — it would be getting compiled into the code.
#
# So: a directory of definitions, listed and served. Dropping a file in makes it
# appear. The JS renderer reads what comes back and draws the module; nothing
# here draws anything, and nothing here knows what a field means to the graph.

@public.get("/v1/schede", tags=["scheda"])
def list_schede() -> Dict[str, Any]:
    """Which definitions this node can serve.

    Unauthenticated for the same reason as `/v1/tools`: a definition names a
    STANDARD, not somebody's excavation. What is behind a scheda is protected;
    which schede exist is public — and a partner writing a client needs to be
    able to see it.
    """
    from . import scheda as schede

    found = schede.available()
    return {
        "schede": [{"id": s.id,
                    # WHICH version is served, and whether it can be saved
                    # (compiled, with a recipe) or only drawn (a YAML source
                    # from the development override)
                    "version": s.version,
                    "saveable": s.recipe is not None,
                    "languages": s.languages,
                    # `short`: IL NOME PER PERSONE, se la definizione lo
                                    # dichiara (decisione D4 della scrivania
                                    # StratiField, 31 ottobre): una stringa o
                                    # un dizionario per lingua. Assente, il
                                    # client compone autorità · codice.
                    "standard": {k: s.standard.get(k) for k in
                                 ("authority", "code", "version", "invented", "short")},
                    "fields": len(s.fields),
                    # The three counts, so a client can SEE that a definition
                    # has not been decided yet instead of discovering it as an
                    # empty phone form.
                    "recorded_in": s.counts(),
                    # CHE COSA CREA (25 dicembre 2026): i tipi della sua unità
                    # e la loro famiglia (`find`, `unit`, o vuota), dalla
                    # ricetta e dal datamodel. La scrivania accende «Nuova
                    # scheda reperti» su una definizione di famiglia `find`,
                    # senza conoscerne il nome.
                    "records": s.records(),
                    # THE COMMUNITY PACKAGE it came with (MICRO-PL13), or
                    # absent for a scheda of the core: {name, iri, prefix,
                    # version}. Its vocabularies answer at
                    # /v1/vocabolario/<prefix>:<slug>.
                    **({"package": schede.package_of(s)} if schede.package_of(s) else {})}
                   for s in found],
        # Said out loud rather than left to be inferred from an empty list: a
        # node with no definitions is not broken, it is a node that takes
        # dictation. Absent means the assistant is exactly what it was.
        "serving": schede.schede_dir() is not None,
    }


@public.get("/v1/schede/{scheda_id}", tags=["scheda"])
def get_scheda(scheda_id: str, lang: str = "it") -> Dict[str, Any]:
    """ONE definition, in ONE language, as the data the module is drawn from.

    `lang` is not a preference with a fallback: a language the definition does
    not declare is a **400**. The alternative is serving a label nobody wrote
    for that standard, which is the measured defect this whole arc exists to
    avoid (`pdf_export` in pyarchinit-mini printed «Notifica» where the sheet
    says FLOTTAZIONE).
    """
    from . import scheda as schede

    found = schede.find(scheda_id)
    if found is None:
        raise HTTPException(
            status_code=404,
            detail=f"questo nodo non serve una scheda «{scheda_id}»")
    try:
        return found.for_browser(lang)
    except schede.SchedaError as problem:
        raise HTTPException(status_code=400, detail=str(problem)) from problem


@public.get("/v1/schede/{scheda_id}/vicini", tags=["scheda"])
def near_terms_of(scheda_id: str, campo: str, testo: str = "",
                  lang: str = "it", version: str = "") -> Dict[str, Any]:
    """I TERMINI VICINI a ciò che è stato scritto o detto in una casella
    (decisione di E.D. del 30 novembre 2026): quelli del vocabolario della
    casella (schema e provvisorio) che hanno parole in comune, la stessa radice
    o un sinonimo dichiarato. Si SUGGERISCONO e basta: sceglierne uno è un
    tocco della persona, che scrive il termine col suo concetto; altrimenti
    resta il suo testo. Pubblica come i vocabolari: non è il dato di nessuno."""
    from . import scheda as schede

    found = schede.find(scheda_id, version=version or None)
    if found is None:
        raise HTTPException(
            status_code=404,
            detail=f"questo nodo non serve una scheda «{scheda_id}»")
    if campo not in found._by_id:
        raise HTTPException(status_code=400,
                            detail=f"«{scheda_id}» non ha la casella «{campo}»")
    return {"campo": campo, "testo": testo, "lang": lang,
            "terms": schede.near_terms_for(found, campo, testo, lang)}


@public.get("/v1/schede/{scheda_id}/numero", tags=["scheda"])
def unit_number_of(scheda_id: str, detto: str = "") -> Dict[str, Any]:
    """Il numero di un'unità da come la si è scritta, con la regola della
    definizione (`tools.unit_number`) — la stessa che scheda e voce usano.

    Esiste perché il widget non abbia una seconda copia della regola: «US1»,
    «us 1» e «1» sono la 1, e ciò che non è un numero è un 400 con la frase.
    """
    from . import scheda as schede
    from .tools import NotAUnitNumber, unit_number

    found = schede.find(scheda_id)
    if found is None:
        raise HTTPException(
            status_code=404,
            detail=f"questo nodo non serve una scheda «{scheda_id}»")
    try:
        return {"number": unit_number(detto, found)}
    except NotAUnitNumber as wrong:
        raise HTTPException(status_code=400, detail=str(wrong)) from None


@public.get("/v1/vocabolario/{scheme_id}", tags=["scheda"])
def get_vocabulary(scheme_id: str, lang: str = "it") -> Dict[str, Any]:
    """The CONCEPTS of one scheme, labelled in ONE language — what a `term` box
    offers (2026-10-22).

    Public like the definitions: a vocabulary is not somebody's record, and the
    phone has to cache it before it goes into the trench. Vendored by
    `sync-schede.sh`, resolved by `stratigraph-templates` (own scheme, then
    alignment): a concept with no word in `lang` comes back with `label: null`
    and the word it has elsewhere, never with a translation made up here.

    A `declared` scheme answers too, with no concepts and its status: the norm
    prescribes a vocabulary that nobody has published as SKOS, and the widget
    then says so and writes a word without a concept.
    """
    from . import scheda as schede

    found = schede.vocabulary(scheme_id, lang)
    if found is None:
        raise HTTPException(
            status_code=404,
            detail=f"questo nodo non ha il vocabolario «{scheme_id}»")
    return found


# ── the act ───────────────────────────────────────────────────────────────────

class Say(BaseModel):
    """What the device sends when it already has words."""
    transcript: str = ""
    #: Slots the device knows and the sentence cannot carry — the photo it just
    #: took, the GPS fix. Never the author.
    slots: Dict[str, Any] = Field(default_factory=dict)


class Answer(BaseModel):
    ok: bool
    #: The sentence to read out loud. Present on every path, including failure.
    message: str
    #: WHAT WAS HEARD. Only interesting on `/listen`, where the node did the
    #: transcribing and the device has no idea what it sent — `intent.py` keeps
    #: it for exactly this ("so a caller can show it and a person can correct
    #: it"), and until now nothing carried it back out.
    said: str = ""
    intent: Optional[str] = None
    tool: Optional[str] = None
    slots: Dict[str, Any] = Field(default_factory=dict)
    via: str = "none"
    data: Dict[str, Any] = Field(default_factory=dict)
    #: LA STANZA HA DETTO DI NO A CHI SCRIVE, durante questa richiesta — un
    #: ruolo in sola lettura, un accesso revocato, una firma che non vale più.
    #: Non un errore di questa rotta (la risposta è 200, e `message` porta la
    #: frase della stanza): un FATTO che il browser deve poter distinguere da
    #: «non ho capito», perché una nota rifiutata non si mette in coda come se
    #: la rete mancasse, e una già in coda non se ne va come se fosse arrivata.
    refused: bool = False
    #: …E SE QUELLO CHE NON È PASSATO È RIMASTO IN CODA SUL NODO. Con
    #: `refused` vero, dice al browser se la sua copia serve ancora: se il nodo
    #: la tiene (la stanza ha rifiutato la CONSEGNA), la copia del telefono
    #: sarebbe un doppione; se no (la stanza ha rifiutato l'ATTO), la nota resta
    #: sul dispositivo.
    queued: bool = False
    #: L'ORA DELLA CONFERMA (14 novembre): l'istante, sull'orologio del NODO,
    #: in cui la scrittura è stata accettata — dalla stanza, o dal container
    #: locale — e non è rimasta in coda né è stata rifiutata. `None` altrimenti.
    #: È l'ora che la barra dice («salvato alle hh:mm»): mai un'ora inventata
    #: dal browser.
    saved_at: Optional[str] = None
    #: CHI HA RISPOSTO, quando ha risposto un modello (30 novembre 2026): il
    #: modello, dove gira, se è sovrano — come lo dice il nodo. Vuoto quando
    #: hanno risposto le regole. `via` dice ancora `rules` o `llm`; questo dice
    #: QUALE modello, perché una scheda compilata da un servizio esterno e una
    #: compilata dal nodo non devono assomigliarsi sullo schermo.
    answered_by: Dict[str, Any] = Field(default_factory=dict)
    #: La ricevuta del nodo per quella chiamata: ciò che ne nasce e si deposita
    #: la porta come `transformation.model_call`.
    call_ref: str = ""


def _model_said() -> Dict[str, Any]:
    """`answered_by` e `call_ref` dell'ultima risposta di un modello in questa
    richiesta, pronti per `Answer(**…)`."""
    call = last_call() or {}
    return {"answered_by": dict(call.get("answered_by") or {}),
            "call_ref": str(call.get("call_ref") or "")}


def _external_answer(transcript: str, external: Dict[str, Any]) -> Answer:
    """L'AVVISO DI USCITA, detto e non ingoiato.

    La frase del nodo così com'è (è scritta per essere letta), e i suoi pezzi
    in `data.avviso_esterno` — il servizio, il fornitore, chi ha depositato
    sotto embargo — perché il dispositivo chieda a chi lo tiene in mano. Un sì
    è la stessa frase rimandata con `slots.accept_external: true`; un no non
    chiama nessuno."""
    return Answer(ok=False, message=str(external.get("message") or ""),
                  said=transcript or "", intent="avviso_esterno", tool=None,
                  via="llm", data={"avviso_esterno": external})


def _accepting(slots: Dict[str, Any]) -> Optional[bool]:
    """`slots.accept_external`, tolto dagli slot (non è un dato per uno
    strumento) e detto al seam per questa richiesta."""
    raw = slots.pop("accept_external", None)
    if raw is None:
        value = None
    elif isinstance(raw, str):
        value = raw.strip().lower() not in ("", "false", "0", "no")
    else:
        value = bool(raw)
    _accept_external(value)
    return value


def _author(request: Request) -> Optional[str]:
    """Who is speaking — from the token. In dev mode there is no identity, and
    the tools then refuse to write, which is the correct outcome: a node with
    auth off must not produce records attributed to nobody."""
    principal = authenticator.require_token(request)
    if principal.get("em_dev_mode"):
        return None
    return principal_orcid(principal)


def _refusals(scope: "Scope") -> int:
    """Quante volte la stanza ha detto di no a questa persona IN QUESTA
    richiesta (`RoomWriter._access`, per thread). Letto prima e dopo un atto."""
    here = getattr(scope.writer, "refusals_here", None)
    return int(here()) if here else 0


def _queued(scope: "Scope") -> int:
    here = getattr(scope.writer, "queued_here", None)
    return int(here()) if here else 0


def _told(result: ToolResult, scope: "Scope", prima: tuple,
          in_coda: str = "") -> Dict[str, Any]:
    """`refused`, `queued` e la frase giusta, dopo un atto.

    Se la stanza ha rifiutato la CONSEGNA di qualcosa che il nodo ha tenuto,
    il tool dice «ho creato» — ed è vero per il container locale — ma la
    persona deve leggere l'altra metà.

    `in_coda` è la frase di CHI CHIAMA per l'atto rimasto in coda, se ne ha
    una sua: la scheda dice quale unità aspetta (12 ottobre).
    """
    refused = _refusals(scope) > prima[0]
    queued = _queued(scope) > prima[1]
    message = result.message
    if refused and queued and result.ok:
        message = (f"{message} La stanza ha rifiutato la consegna "
                   f"({getattr(scope.writer, 'last_access_refusal', '')}): "
                   f"resta in coda su questo nodo.")
    elif queued and result.ok and len(getattr(scope.writer, "bridge", None) or ()):
        # …e la stanza che semplicemente NON RISPONDE si dice anche lei: «ho
        # creato la US 310» era vero per il container locale e taceva che nella
        # stanza non c'era ancora (misurato in campo il 28 settembre)
        message = (f"{message} " + (in_coda or "La stanza non risponde: è in "
                                    "coda su questo nodo, e parte al ritorno."))
    from .unita import wrote as _wrote
    wrote = bool(result.ok and not refused and not queued and _wrote())
    return {"refused": refused, "queued": queued, "message": message,
            "saved_at": _node_now() if wrote else None}


def _node_now() -> str:
    """L'ora del nodo, al secondo, in UTC con la zona: il browser la mostra
    nella sua (`hh:mm`)."""
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


#: Gli strumenti di cui dare una frase d'esempio, in quest'ordine: i gesti di
#: tutti i giorni in trincea. Gli altri si trovano, ma non si elencano.
_EXAMPLE_TOOLS = ("create_su", "attach_photo_to_su", "query_kg", "which_project")


def _not_understood(registry) -> str:
    """«Non ho capito», e tre o quattro frasi che invece si capiscono."""
    examples = []
    for name in _EXAMPLE_TOOLS:
        found = registry.route(name)
        intents = list(getattr(found, "intents", None) or [])
        if found is not None and getattr(found, "handler", None) and intents:
            examples.append(f"«{intents[0]}»")
    tail = (" Prova a dire, per esempio: " + ", ".join(examples) + ".") if examples else ""
    return "Non ho capito." + tail


def _run(transcript: str, slots: Dict[str, Any], scope: "Scope") -> Answer:
    """La frase, capita e portata allo strumento — con lo scrivano di CHI la
    dice, nel posto dove la dice (`_scope`)."""
    registry = scope.registry
    prima = (_refusals(scope), _queued(scope))
    slots = dict(slots)
    accepted = _accepting(slots)
    understood = understand(transcript, registry, model=INTENT_MODEL)
    if understood.external:
        return _external_answer(understood.transcript, understood.external)
    if understood.stopped or understood.proposal:
        return _held_or_proposed(understood, slots, scope, prima)
    if accepted is False and understood.tool is None:
        # LA PERSONA HA DETTO NO: nessuno è stato chiamato, e la frase resta
        # non capita. È un esito onesto, e si dice per quello che è.
        return Answer(ok=False, said=understood.transcript or "",
                      message=("Non l'ho mandata fuori dall'ecosistema: nessun "
                               "modello l'ha letta, e la frase resta non capita."),
                      intent=None, tool=None, via="none",
                      data={"avviso_esterno": {"declined": True}})
    descriptor = registry.route(understood.tool or "")
    merged = {**understood.slots, **{k: v for k, v in slots.items()
                                     if v is not None}}
    # A SENTENCE is said in the node's command language — the one it is
    # transcribed and understood in — so what it creates is written in it.
    merged.setdefault("lang", COMMAND_LANGUAGE)
    result: ToolResult = invoke(descriptor, merged, scope.who, registry=registry)
    if descriptor is None and not result.ok:
        # A CHI È IN TRINCEA SI DICONO FRASI, non nomi di strumenti (31
        # ottobre, dal telefono vero: «So fare: attach_photo_to_su,
        # build_model, …»). Il contratto resta quello che è, per le macchine;
        # qui, per una persona, gli esempi sono le frasi che il nodo capisce.
        result = ToolResult(False, _not_understood(registry), result.delta, result.data)
    return Answer(ok=result.ok, said=understood.transcript or "",
                  intent=understood.intent or None, tool=understood.tool,
                  slots={k: v for k, v in merged.items()
                         if not isinstance(v, (bytes, bytearray))},
                  via=understood.via,
                  data=_with_receipt(result.data, understood.call_ref),
                  answered_by=dict(understood.answered_by),
                  call_ref=understood.call_ref,
                  **_told(result, scope, prima))


def _with_receipt(data: Dict[str, Any], call_ref: str) -> Dict[str, Any]:
    """I dati di un atto, con la ricevuta pronta per il deposito
    (`transformation.model_call`) quando a rispondere è stato il nodo."""
    if not call_ref:
        return data
    return {**(data or {}), "transformation": {"model_call": call_ref}}


def _held_or_proposed(understood, slots: Dict[str, Any], scope: "Scope",
                      prima: tuple) -> Answer:
    """LA FRASE CHE NON SCRIVE SUBITO (30 novembre 2026).

    * FERMATA — una cancellazione («elimina il rapporto…») o una negazione
      («non copre»): sentita, detta, e niente arriva nel grafo. Da voce non si
      toglie: la rimozione si fa dalla scheda dell'unità.
    * PROPOSTA — una dettatura lunga, o con più campi o più rapporti, spezzata
      per campo (`data.proposta`). Non scrive finché la stessa frase non torna
      con `slots.conferma`: `true` per tutti i pezzi, o la lista degli indici
      confermati. Gli altri slot che il dispositivo manda (l'unità chiesta con
      «A quale unità?») riempiono soltanto ciò che la frase non diceva.

    Non è `validate_field` né «confermo»: quelli trasferiscono a una persona
    l'autorialità di un campo COMPOSTO DA UN MODELLO, e qui nessun modello ha
    composto niente — la persona conferma di aver detto ciò che il nodo ha
    capito. Ogni pezzo confermato passa dallo stesso strumento (e dalle stesse
    operazioni firmate) del comando breve.
    """
    from .intent import confirmed_calls

    shown = {k: v for k, v in understood.slots.items()}
    if understood.stopped:
        return Answer(ok=False, message=understood.stopped,
                      said=understood.transcript or "", intent="fermata",
                      tool=None, slots=shown, via=understood.via,
                      data={"fermata": True})
    pieces = list(understood.proposal)
    chosen = slots.get("conferma")
    given = {k: v for k, v in slots.items() if k != "conferma"}
    data: Dict[str, Any] = {"proposta": pieces, "non_scritto": list(understood.held)}
    if not chosen:
        return Answer(ok=True, message=understood.message,
                      said=understood.transcript or "", intent="proposta",
                      tool=None, slots={}, via=understood.via, data=data)
    registry = scope.registry
    results = []
    for call in confirmed_calls(understood, chosen, given):
        call["slots"].setdefault("lang", COMMAND_LANGUAGE)
        result = invoke(registry.route(call["tool"]), call["slots"], scope.who,
                        registry=registry)
        results.append({"tool": call["tool"], "slots": call["slots"],
                        "ok": result.ok, "message": result.message,
                        "data": result.data})
    if not results:
        return Answer(ok=False, message="Non hai confermato nessun pezzo: non ho scritto niente.",
                      said=understood.transcript or "", intent="proposta",
                      tool=None, slots={}, via=understood.via, data=data)
    data["scritto"] = results
    ok = all(r["ok"] for r in results)
    told = _told(ToolResult(ok, " ".join(r["message"] for r in results)),
                 scope, prima)
    return Answer(ok=ok, said=understood.transcript or "", intent="proposta",
                  tool=None, slots={}, via=understood.via, data=data, **told)


@v1.post("/say", response_model=Answer, tags=["assistant"])
def say(request: Request, body: Say = Body(...)) -> Answer:
    """A sentence in, an act and a sentence out.

    The whole assistant in one route, on purpose: a field device should have one
    thing to call, and everything that varies (which tool, which engine) varies
    behind it rather than in the client's code.
    """
    return _run(body.transcript, body.slots, _scope(request))


class SchedaIn(BaseModel):
    """A filled scheda, on its way to the tools that already exist."""

    #: The unit the scheda is about. Not derived from the values, even when a
    #: field of the definition holds it: WHICH unit a record is about is the
    #: caller's statement, and reading it out of a box would make a typo in that
    #: box silently address a different unit.
    us: str = ""
    #: THE UNIT'S ID, for a unit that has no number (15 November 2026): an
    #: imported unit (`1.US2`, a uuid) opens AND IS WRITTEN from its id. With
    #: `node`, `us` is optional — and if it is given it must be the number the
    #: unit's NAME already says: a number is never changed nor added in another
    #: key (E.D., 12 Nov 2026: no `data.us`).
    node: str = ""
    #: `{field id: value}`, with the ids the DEFINITION declares. Anything else
    #: is refused — a form is not a way to put arbitrary keys into the graph.
    #: A field sent as `null` is EMPTIED (its operations of removal); a field
    #: not sent is not touched.
    values: Dict[str, Any] = Field(default_factory=dict)
    #: WHICH version of the definition the form was drawn from. Absent means
    #: the latest this node serves.
    version: str = ""
    #: `{field id: "human"|"ai"}`. Absent means human: whoever said nothing
    #: wrote it themselves.
    authored_by: Dict[str, str] = Field(default_factory=dict)
    #: Which model composed the `ai` ones — what stays legible after a person
    #: validates them.
    model: str = ""
    #: True the first time, so a unit that does not exist yet gets created
    #: before its boxes are filled. Declared by the caller rather than guessed
    #: from whether the unit is there: «create it if missing» is how a mistyped
    #: number becomes a new unit, which is the whole reason `update_su` exists.
    create: bool = False
    #: The language the form was FILLED IN — the one it was drawn in
    #: (`GET /v1/schede/{id}?lang=`), one of those the definition declares. It
    #: becomes `data.lang` of the nodes this save creates (la lingua dei dati,
    #: 2026-09-28). NOT `source_language`, which is the language of the norm.
    #: Absent (an older page, a queued save) = no language declared.
    lang: str = ""


@v1.post("/scheda/{scheda_id}", response_model=Answer, tags=["scheda"])
def submit_scheda(scheda_id: str, request: Request,
                  body: SchedaIn = Body(...)) -> Answer:
    """A filled scheda becomes the SAME act a voice would have produced.

    THE POINT OF THE WHOLE ARC, in one route: this does not write to the graph.
    It hands the values to `update_su` — the tool a sentence reaches too — and
    the tool hands them to the generator (`app/operazioni.py`), which reads the
    definition's RECIPE and says which of s3Dgraphy's five operations to send.
    The browser talks to the service; the service talks to the tools; the tools
    talk to the writer — and `tests/test_one_write_path.py` keeps that the only
    road.

    **Since 2026-10-19 one act, not two.** A first save used to be `create_su`
    then `update_su`; now the generator creates the unit inside the same list
    when `create` is declared — with the TYPE the scheda decides (`formazione_
    segno: negativa` → USN), which `create_su` could not know.
    """
    from . import scheda as schede

    found = schede.find(scheda_id, version=body.version or None)
    if found is None:
        raise HTTPException(
            status_code=404,
            detail=(f"questo nodo non serve una scheda «{scheda_id}»"
                    + (f" nella versione {body.version}" if body.version else "")))
    node_id = (body.node or "").strip()
    if not (body.us or "").strip() and not node_id:
        # SENZA NUMERO SI SCRIVE (15 novembre): basta l'id dell'unità. Senza
        # nessuno dei due non si sa di quale unità sia la scheda.
        raise HTTPException(
            status_code=400,
            detail="una scheda è di un'unità: manca il numero, o il suo id")
    unknown = sorted(k for k in body.values if k not in found._by_id)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=(f"«{found.id}» non ha i campi {unknown}: una scheda compila "
                    f"le caselle che lo standard dichiara, non altre."))

    lang = (body.lang or "").strip()
    if lang and lang not in found.languages:
        raise HTTPException(
            status_code=400,
            detail=(f"«{found.id}» dichiara {found.languages} e non «{lang}»: "
                    f"una scheda si compila in una lingua che la definizione "
                    f"dichiara"))

    scope = _scope(request)
    author, registry = scope.who, scope.registry
    # Il campo-identità non è un valore da scrivere: è il numero, e viaggia in
    # `us` (lo stesso motivo per cui `payloadFor` lo toglie nel browser).
    values = {k: v for k, v in body.values.items() if k != found.unit_field}
    slots: Dict[str, Any] = {"us": body.us.strip(), "fields": values,
                             "scheda": found.id, "version": found.version,
                             "create": bool(body.create),
                             "authored_by": dict(body.authored_by),
                             # declared even when empty: the form said which
                             # language it speaks, or that it does not know
                             "lang": lang}
    if node_id:
        slots["node"] = node_id
    if body.model:
        slots["model"] = body.model
    prima = (_refusals(scope), _queued(scope))
    if not values and node_id:
        # un'unità dal suo id che riceve SOLO il numero (o niente): è
        # `update_su` lo stesso (il numero si legge dal nome: non si aggiunge)
        slots["fields"] = {}
        result = invoke(registry.get("update_su"), slots, author, registry=registry)
        label = slots["us"] or str((result.data or {}).get("name") or node_id)
        return Answer(ok=result.ok, tool="update_su",
                      slots={"us": slots["us"], "node": node_id, "fields": []},
                      data=result.data,
                      **_told(result, scope, prima,
                              in_coda=f"La scheda di «{label}» è sul nodo: la "
                                      f"consegno appena la stanza risponde."))
    if not values:
        # una scheda che dice solo il numero: crearla è l'atto intero
        if not body.create:
            raise HTTPException(status_code=400,
                                detail="nessuna casella da scrivere")
        slots["fields"] = {}
    result: ToolResult = invoke(registry.get("update_su"), slots, author,
                                registry=registry) if values else invoke(
        registry.get("create_su"), {"us": slots["us"], "lang": lang}, author,
        registry=registry)
    return Answer(ok=result.ok,
                  tool="update_su" if values else "create_su",
                  slots={"us": slots["us"], "fields": sorted(values),
                         **({"node": node_id} if node_id else {})},
                  data=result.data,
                  **_told(result, scope, prima,
                          in_coda=(f"La scheda {_della(found, slots['us'] or node_id)} è "
                                   f"sul nodo: la consegno appena la stanza "
                                   f"risponde.")))


def _della(found: Any, number: str) -> str:
    """«della US 11», «della Contexto 14», «dell'unità Befund 3»: il prefisso
    è quello della definizione (`tools.unit_prefix`)."""
    from .tools import unit_prefix

    prefix = unit_prefix(found)
    return f"della {prefix} {number}" if prefix else f"dell'unità {number}"


@v1.get("/scheda/{scheda_id}/unita", tags=["scheda"])
def read_scheda(scheda_id: str, request: Request, us: str = "",
                lente: bool = False, node: str = "",
                record: str = "") -> Dict[str, Any]:
    """IL RITORNO (audit B4): i valori di un'unità, riletti dal grafo.

    Dal nodo dell'unità nella sezione — la stanza, o il container locale —
    attraverso la STESSA ricetta che li ha scritti, ai valori della scheda.
    È ciò che il modulo (Foglio e Campi) mostra riaprendo un'unità: prima di
    stanotte una scheda riaperta era vuota, perché nessuno sapeva leggere
    all'indietro.

    **Se l'unità dichiara un'altra definizione** (`data.scheda`) e questo nodo
    la serve, si rilegge con quella, e lo si dice (`read_with`, `note`): le
    caselle di uno standard non sono quelle di un altro, e rileggere una US
    ungherese con la ricetta ICCD darebbe una scheda vuota che sembra vera.

    **Con `lente=1` si legge con QUELLA chiesta, e lo si dice** (2026-10-26): è
    la lente ICCD ↔ DAI sulla stessa unità. Non è la rilettura per correggere —
    le caselle di un altro standard non si riscrivono su un'unità compilata con
    questo — ma la risposta a «che cosa di questa unità sa dire la scheda X».
    `lens` dice con che cosa è stata scritta, quali caselle il grafo riempie e
    quali restano vuote.

    **Una scheda che scrive un oggetto per record** (il sacchetto, E.D. 23
    dicembre 2026) si rilegge con sé stessa, qualunque scheda abbia descritto
    l'unità: `record` nomina il sacchetto (nome o id), senza è il primo, e
    `records` dice quali sacchetti l'unità ha.
    """
    from . import scheda as schede
    from .operazioni import MARK, OperazioniError, record_field, values_from_graph

    scope = _scope(request)            # firma valida, o 401 dall'autenticatore
    number = (us or "").strip()
    by_id = (node or "").strip()
    if not number and not by_id:
        raise HTTPException(status_code=400, detail="quale unità? manca `us`")
    asked = schede.find(scheda_id)
    if asked is None:
        raise HTTPException(status_code=404,
                            detail=f"questo nodo non serve una scheda «{scheda_id}»")
    try:
        section = scope.writer.section()
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(status_code=502,
                            detail=f"Non riesco a leggere il grafo: {chiusa}") from None
    from .operazioni import (UnitConflict, _Context, _find_unit, area_of, mint_unit_id,
                             same_key)
    from .tools import number_of_node, unit_label
    from .unita import is_unit
    ctx = _Context(section)
    if by_id:
        # DAL SUO ID (14 novembre): un'unità importata il cui id non porta un
        # numero (`1.US5`, uuid di PyArchInit) si apre lo stesso — e dal 15
        # novembre SI SCRIVE dal suo id (`POST /v1/scheda` con `node`): il
        # numero è buona pratica, non un obbligo, e non si indovina.
        unit = next((n for n in section.get("nodes") or []
                     if str(n.get("id")) == by_id), None)
        if unit is None or not is_unit(unit):
            raise HTTPException(status_code=404,
                                detail=f"nessuna unità «{by_id}» in questo grafo")
    else:
        try:
            unit = _find_unit(ctx, number, asked.records()["family"])
        except UnitConflict as doppio:
            raise HTTPException(status_code=409, detail=str(doppio)) from None
    unit_id = (str(unit["id"]) if unit
               else mint_unit_id(number, asked.records()["family"]))
    declared = ((unit or {}).get("data") or {}).get(MARK) or {}
    read_with, note = asked, ""
    if lente or record_field(asked):
        pass                           # la lente, o il record: con quella chiesta
    elif isinstance(declared, dict) and declared.get("template") and not declared.get("stub"):
        if (declared.get("template"), declared.get("version")) != (asked.id, asked.version):
            other = schede.find(str(declared["template"]),
                                version=str(declared.get("version") or "") or None)
            if other is not None:
                read_with = other
                note = (f"l'unità è stata compilata con «{other.id}» "
                        f"{other.version}: riletta con quella, non con "
                        f"«{asked.id}» {asked.version}")
            else:
                note = (f"l'unità dichiara «{declared.get('template')}» "
                        f"{declared.get('version') or ''}, che questo nodo non "
                        f"serve: riletta con «{asked.id}» {asked.version}")
    try:
        read = values_from_graph(read_with, section, unit_id, lens=lente,
                                 record=(record or "").strip())
    except OperazioniError as problem:
        raise HTTPException(status_code=404, detail=str(problem)) from None
    unread = read.pop("unread", [])
    from .unita import origin_of, to_refine, words
    told = words((unit or {}).get("description"))
    where = origin_of(unit or {})
    out = {"us": number, "node_id": unit_id,
           # aperta dal suo id, cioè senza un numero con cui riscriverla
           "by_id": bool(by_id), "name": str((unit or {}).get("name") or ""),
           # IL NUMERO CHE L'UNITÀ HA (15 novembre), anche aperta dal suo id:
           # dal suo NOME (12 novembre, E.D.); `""` = il nome non ne porta uno,
           # e la scheda lo dice e si scrive lo stesso
           "number": number_of_node(unit) if unit else number,
           # come la si dice («US 2 · area 1» per un nome dell'importer) e
           # quante unità hanno la sua chiave (tipo, numero, area): più di una
           # è un conflitto, e allora si legge soltanto
           "label": unit_label(unit, area_of(ctx, unit)) if unit else "",
           "conflict": (lambda n: n if n > 1 else 0)(len(same_key(ctx, unit)))
                       if unit else 0,
           # LA DESCRIZIONE: quale casella la scrive (la ricetta), dove è stata
           # scritta e quante parole ha — il riquadro «Dettata in trincea»
           "description_field": schede.description_field(read_with),
           "written_in": where, "words": told,
           "to_refine": to_refine(where, told),
           "read_with": read_with.ref, "declared": read.pop("declared"),
           "note": note, **read,
           "where": writer_describe(scope.writer)}
    if lente:
        written = ({"template": declared.get("template"), "version": declared.get("version")}
                   if isinstance(declared, dict) and declared.get("template") else None)
        filled = sorted(k for k, v in read["values"].items() if v not in (None, "", [], {}))
        out["lens"] = {"read_with": read_with.ref, "written_with": written,
                       "filled": filled,
                       "holes": [str(f.get("id")) for f in read_with.fields
                                 if str(f.get("id")) not in filled],
                       # ciò che l'unità dice e nessun campo di questa scheda
                       # legge (2026-09-28): detto, non perso
                       "unread": unread}
    return out


@v1.get("/scheda/{scheda_id}/allegati", tags=["scheda"])
def scheda_allegati(scheda_id: str, request: Request, us: str = "",
                    lang: str = "it") -> Dict[str, Any]:
    """R2 (4 ottobre 2026): gli allegati dell'unità e dove sono, detti dal
    risolutore UNICO di s3Dgraphy con i segni dell'elenco comune."""
    from . import allegati
    from .assets import ASSET_STORE
    from . import scheda as schede
    from .operazioni import UnitConflict, _Context, _find_unit, mint_unit_id

    scope = _scope(request)
    number = (us or "").strip()
    if not number:
        raise HTTPException(status_code=400, detail="quale unità? manca `us`")
    # la famiglia della definizione: gli allegati del reperto 1 non sono quelli
    # della US 1 (25 dicembre 2026)
    asked = schede.find(scheda_id)
    family = asked.records()["family"] if asked is not None else ""
    try:
        section = scope.writer.section()
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(status_code=502,
                            detail=f"Non riesco a leggere il grafo: {chiusa}") from None
    try:
        unit = _find_unit(_Context(section), number, family)
    except UnitConflict as doppio:
        raise HTTPException(status_code=409, detail=str(doppio)) from None
    unit_id = str(unit["id"]) if unit else mint_unit_id(number, family)
    rows = allegati.state_of(allegati.attachments_of(section, unit_id),
                             store_has=allegati.store_probe(ASSET_STORE), lang=lang)
    return {"us": number, "node_id": unit_id, "attachments": rows,
            "in_room": bool(getattr(scope.writer, "room_id", None))}


class UploadIn(BaseModel):
    path: str


@v1.post("/allegati/carica", tags=["scheda"])
def carica_allegato(request: Request, body: UploadIn = Body(...)) -> Dict[str, Any]:
    """«Carica nella stanza»: i byte di un allegato che è sul disco di questo
    nodo vanno nello store condiviso. Solo un percorso che il risolutore ha
    trovato dentro le cartelle dichiarate (`EM_PROJECT_ROOT`,
    `STRATIFIELD_FILE_ROOTS`): non si legge un file qualsiasi del disco."""
    import mimetypes
    from . import allegati
    from .assets import ASSET_STORE

    _scope(request)
    path = os.path.abspath(body.path)
    where = allegati.roots()
    allowed = [os.path.abspath(r) for r in ([where["project_root"]] if where["project_root"] else [])
               + where["base_dirs"]]
    if not any(path == r or path.startswith(r + os.sep) for r in allowed):
        raise HTTPException(status_code=403,
                            detail="questo percorso non è in una cartella dichiarata del nodo")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail=f"non c'è: {path}")
    stored = allegati.upload(ASSET_STORE, path, mimetypes.guess_type(path)[0] or "application/octet-stream")
    return {"ok": True, **{k: stored.get(k) for k in ("ref", "size", "created", "spooled")}}


class ValidateIn(BaseModel):
    us: str = ""
    fields: List[str] = Field(default_factory=list)


@v1.post("/validate", response_model=Answer, tags=["scheda"])
def validate(request: Request, body: ValidateIn = Body(...)) -> Answer:
    """A person confirms the boxes a model composed. One gesture, one act."""
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    result: ToolResult = invoke(
        scope.registry.get("validate_field"),
        {"us": body.us, "fields": list(body.fields)},
        scope.who, registry=scope.registry)
    return Answer(ok=result.ok, tool="validate_field", data=result.data,
                  **_told(result, scope, prima))


class TranslateIn(BaseModel):
    """«Traduci» su un testo: di quale unità (o nodo), quale casella (o campo),
    in quale lingua. NIENTE TESTO: la traduzione la compone il modello del nodo,
    e un testo mandato da fuori e marcato `ai` sarebbe un'attribuzione falsa."""

    us: str = ""
    node_id: str = ""
    #: la casella della scheda (`descrizione`, `osservazioni`) o il campo del
    #: grafo (`description`, `data.<chiave>`)
    field: str = ""
    lang: str = ""
    scheda: str = ""
    version: str = ""
    #: la risposta della persona all'avviso di uscita del nodo: `true` dopo
    #: averlo visto, `false` se ha detto di no (allora non si chiama nessuno)
    accept_external: Optional[bool] = None


@v1.post("/translate", response_model=Answer, tags=["scheda"])
def translate(request: Request, body: TranslateIn = Body(...)) -> Answer:
    """A text, translated by the node's model: a TranslationNode beside the
    original, `method: ai`, waiting for a person (`api.to_review`)."""
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    slots = {k: v for k, v in body.model_dump().items()
             if v and k != "accept_external"}
    _accept_external(body.accept_external)
    result: ToolResult = invoke(scope.registry.get("translate_text"), slots,
                                scope.who, registry=scope.registry)
    said = _model_said() if result.ok else {}
    return Answer(ok=result.ok, tool="translate_text",
                  data=_with_receipt(result.data, said.get("call_ref", "")),
                  **said, **_told(result, scope, prima))


class VerifyIn(BaseModel):
    """«Verifica» su un nodo che aspetta una persona — un nodo AI, una
    revisione chiesta, una traduzione AI. Chi firma è l'identità della stanza;
    come era entrata lo timbra il relay."""

    node_id: str = ""


@v1.post("/verify", response_model=Answer, tags=["scheda"])
def verify(request: Request, body: VerifyIn = Body(...)) -> Answer:
    """A person signs what waited for them: s3Dgraphy `api.verify`, in the room."""
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    result: ToolResult = invoke(scope.registry.get("verify_node"),
                                {"node_id": body.node_id}, scope.who,
                                registry=scope.registry)
    return Answer(ok=result.ok, tool="verify_node", data=result.data,
                  **_told(result, scope, prima))


class NumeroIn(BaseModel):
    """«Aggiungi il numero» (15 novembre 2026): l'unità senza numero (il suo
    id), il numero, la scelta fra le proposte (`app/numero.CHOICES`) e, per
    `libero`, il nome scritto da chi scava."""

    node: str
    number: str = ""
    choice: str = "sposta"
    name: str = ""


@v1.get("/numero/proposte", tags=["scheda"])
def numero_proposte(request: Request, node: str, number: str = "") -> Dict[str, Any]:
    """Le proposte per dare `number` all'unità `node`: il prefisso dal suo
    tipo, le tre scelte (nome e descrizione dopo), e le unità che hanno già
    quel tipo e quel numero NELLA STESSA AREA (`taken`: allora non si salva).
    Non scrive niente."""
    from . import numero as N
    scope = _scope(request)
    try:
        return N.proposal(scope.writer.section(), node.strip(), number)
    except N.NumeroError as wrong:
        raise HTTPException(status_code=404, detail=str(wrong))


@v1.post("/numero", response_model=Answer, tags=["scheda"])
def numero_aggiungi(request: Request, body: NumeroIn = Body(...)) -> Answer:
    """Il numero a un'unità che non lo ha: il NOME cambia secondo la scelta
    (`tools.number_unit`), un'operazione firmata della stanza. Un numero già
    di un'altra unità nella stessa area: niente si salva (`data.conflict`)."""
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    slots = {"node": body.node, "number": body.number, "choice": body.choice,
             "name": body.name}
    result: ToolResult = invoke(scope.registry.get("number_unit"), slots,
                                scope.who, registry=scope.registry)
    return Answer(ok=result.ok, tool="number_unit", slots=slots, data=result.data,
                  **_told(result, scope, prima))


@v1.get("/to-review", tags=["scheda"])
def to_review_route(request: Request) -> Dict[str, Any]:
    """What waits for a person in this room, and why (`api.to_review`): the
    list the page draws «Verifica» from — or «si riallinea in EMStudio»."""
    from . import verifica as V
    scope = _scope(request)
    return {"rows": V.to_review(scope.writer.section())}


@v1.post("/listen", response_model=Answer, tags=["assistant"])
async def listen(request: Request,
                 audio: UploadFile = File(...),
                 us: Optional[str] = Form(default=None),
                 language: Optional[str] = Form(default=None),
                 photo: Optional[UploadFile] = File(default=None),
                 photo_sha256: Optional[str] = Form(default=None),
                 only: Optional[str] = Form(default=None),
                 recorded_at: Optional[str] = Form(default=None)) -> Answer:
    """Audio in — transcribed on the node, then exactly as `/say`.

    `only=text` (14 novembre, «Detta il resto»): trascrivi e basta. La voce
    che AGGIUNGE a un testo lungo sul telefono passa per la stessa strada e
    lo stesso motore, ma il suo esito è il testo, che la casella mette in coda
    a ciò che c'era: niente comando, niente scrittura.

    A photo may ride along, because that is how the gesture actually happens:
    somebody takes a picture and says what it is of, in one act. Making them two
    requests would mean the device has to hold state between them, in a place
    where the network drops.

    `language` is WHICH language to transcribe as, and it was not being passed at
    all: the call fell through to the engine's default, which used to be a
    hard-coded `"it"`. A wrong transcription language does not fail — it produces
    words, the wrong ones, and the fault presents itself as "the assistant
    misunderstands me", which sends somebody looking in the wrong place for an
    afternoon. Absent means "let the engine decide", which for Whisper is
    detection; it no longer means "assume Italian".

    The caller that knows is the page: it sends the language its NODE speaks
    (`command_language`), not the one its own chrome is drawn in.

    LA DETTATURA SI DEPOSITA (1 dicembre 2026, decisione di E.D.): quando
    quello che arriva SUONA (`tools.is_recording` — il passthrough riceve
    anche testo già trascritto, e un testo non è un documento audio), la
    registrazione diventa una risorsa del grafo di qui, legata all'unità detta
    o alla stanza, con i byte nella dispensa e il timbro emesso offline
    (`tools.make_deposit_dictation`). Dopo la trascrizione, perché l'unità
    detta si sa solo dopo; e anche quando la trascrizione non riesce, perché la
    registrazione è il dato e la trascrizione una sua lettura. Un deposito che
    non riesce non cambia la risposta: si dice in `data.dictation`.
    """
    raw = await audio.read()
    recording = is_recording(raw, audio.content_type, audio.filename)
    try:
        transcript = (STT.transcribe(raw, language=language)
                      if language else STT.transcribe(raw))
    except Exception as exc:                       # noqa: BLE001
        kept = ""
        if recording:
            deposited = _deposit_dictation(_scope(request), raw, audio, us,
                                           recorded_at, "")
            if deposited.get("ok"):
                kept = (" The recording itself is kept on this node "
                        f"({deposited.get('resource_id')}).")
        raise HTTPException(
            status_code=501,
            detail=f"this node cannot transcribe audio: {exc}{kept}") from None
    if (only or "").strip() == "text":
        scope = _scope(request)        # firma valida, come ogni altra richiesta
        answer = Answer(ok=bool(transcript.strip()), message="", said=transcript)
        if recording:
            answer.data["dictation"] = _deposit_dictation(
                scope, raw, audio, us, recorded_at, "")
        return answer
    slots: Dict[str, Any] = {}
    if us:
        slots["us"] = us
    if photo is not None:
        slots["photo"] = await photo.read()
        slots["filename"] = photo.filename
        slots["media_type"] = photo.content_type
        if photo_sha256:
            slots["sha256"] = photo_sha256
    scope = _scope(request)
    answer = _run(transcript, slots, scope)
    if recording:
        answer.data["dictation"] = _deposit_dictation(
            scope, raw, audio, us or str(answer.slots.get("us") or ""),
            recorded_at, answer.call_ref)
    return answer


def _deposit_dictation(scope: "Scope", raw: bytes, audio: UploadFile,
                       us: Optional[str], recorded_at: Optional[str],
                       call_ref: str) -> Dict[str, Any]:
    """La registrazione, depositata con lo scrivano di chi parla. Mai
    un'eccezione: la risposta della dettatura non dipende da questo."""
    slots: Dict[str, Any] = {"audio": raw, "media_type": audio.content_type,
                             "filename": audio.filename}
    if us:
        slots["us"] = us
    if recorded_at:
        slots["recorded_at"] = recorded_at
    if call_ref:
        slots["model_call"] = call_ref
    try:
        result = invoke(make_deposit_dictation(scope.writer, STORE), slots,
                        scope.who)
    except Exception as exc:                       # noqa: BLE001
        log.warning("la dettatura non si è depositata: %s", exc)
        return {"ok": False, "message": f"La registrazione non si è depositata: {exc}"}
    return {"ok": result.ok, "message": result.message,
            **{k: v for k, v in (result.data or {}).items()
               if k in ("resource_id", "sha256", "us", "media_type", "stamp")}}


# ── LA VOCE IN DUE TEMPI (18 dicembre 2026) ──────────────────────────────────
#
# Le tavole di Daniel Tejerina, «StratiField at the excavation», e la riunione
# T7.3 con ARC del 15 dicembre. Una voce non diventa MAI un'operazione in un
# colpo solo:
#
#   1 · ascolto (`WS /v1/voce/ascolto`): ARC in streaming, parziali che possono
#       ancora cambiare e un finale — niente agisce;
#   2 · CONFERMA DEL TESTO: la pagina mostra il finale in una casella che si
#       corregge a dito; solo il testo confermato arriva qui sotto;
#   3 · la proposta (`POST /v1/voce/proponi`): frasario o centralino, poi lo
#       strumento MCP del nodo, che costruisce la rilettura;
#   4 · CONFERMA DELL'AZIONE (`POST /v1/voce/proposte/{id}`): un tocco, e il
#       nodo scrive con la persona come autore.
#
# Il diario (`/v1/diario…`) fa la stessa strada a frasi, dopo la revisione.


def _voice_scope(request: Request) -> "Scope":
    """Lo `_scope` di ogni rotta della voce, con la stanza OBBLIGATORIA: le
    proposte nascono accanto a una stanza del nodo, o non nascono."""
    scope = _scope(request)
    if not scope.room:
        raise HTTPException(status_code=409, detail=(
            "La voce propone nella stanza di un nodo: scegli prima una stanza."))
    return scope


def _node_refused(exc: "nodo.NodeError") -> HTTPException:
    status = exc.status if 400 <= (exc.status or 0) < 500 else 502
    return HTTPException(status_code=status, detail=str(exc))


@app.websocket("/v1/voce/ascolto")
async def voce_ascolto(socket: WebSocket) -> None:
    """L'ASCOLTO, in streaming: il browser manda l'audio, ARC risponde con i
    parziali e un finale, e questa rotta li passa com'erano (`app/arc.py` è
    l'unico che sa la loro forma).

    Un WebSocket del browser non porta header: la firma arriva nel PRIMO
    messaggio, `{token, language, mock_text?, audio?}`, e si verifica come in
    ogni altra rotta prima che un byte d'audio vada da qualche parte. Poi pezzi
    binari, e `{"stop": true}` quando la persona tocca Stop. Il finale è
    soltanto TESTO: la pagina lo fa rileggere e confermare, e questa rotta non
    propone niente.

    L'AUDIO è quello che il microfono dà: PCM16 alla frequenza del telefono,
    dichiarata in `audio: {encoding: "pcm16", rate, channels}`. La conversione
    a 16 kHz mono la fa il nodo (`app/pcm.py`), perché il motore di ARC non
    ricampiona e la pagina non deve sapere il suo formato (28 dicembre 2026).
    """
    import asyncio
    import queue as _queue
    import time as _time

    await socket.accept()
    try:
        first = await socket.receive_json()
    except Exception:                              # noqa: BLE001
        await socket.close(code=1003)
        return
    first = first if isinstance(first, dict) else {}
    try:
        if authenticator.settings.enforcing:
            principal = authenticator.verify(str(first.get("token") or ""))
            who = principal_orcid(principal)
        else:
            who = None
    except HTTPException as refused:
        await socket.send_json({"type": "error", "message": str(refused.detail)})
        await socket.close(code=1008)
        return
    if STREAMING is None:
        await socket.send_json({"type": "error", "message": (
            "Questo nodo non ha un motore di ascolto in streaming "
            "(EM_STRATIFIELD_ARC_STREAM_URL): scrivi la frase.")})
        await socket.close(code=1000)
        return
    language = str(first.get("language") or COMMAND_LANGUAGE)
    mock_text = str(first.get("mock_text") or "") if STREAMING.mock else ""
    from .pcm import Resampler, to_target
    declared = first.get("audio") if isinstance(first.get("audio"), dict) else {}
    try:
        rate = int(declared.get("rate") or 16000)
        channels = int(declared.get("channels") or 1)
        if str(declared.get("encoding") or "pcm16").lower() != "pcm16":
            raise ValueError(f"audio {declared.get('encoding')!r}")
        Resampler(rate, channels)                  # refuses a rate it cannot read
    except (TypeError, ValueError) as exc:
        await socket.send_json({"type": "error", "message": (
            f"Questo audio non lo so leggere ({exc}): il nodo vuole PCM16.")})
        await socket.close(code=1003)
        return
    chunks: "_queue.Queue[Optional[bytes]]" = _queue.Queue()
    loop = asyncio.get_running_loop()
    began = _time.monotonic()
    server = (first.get("server") or _node_server() or "").rstrip("/")
    room = str(first.get("room") or "")
    bearer = str(first.get("token") or "")
    # LA CARTA DEL NODO (29 dicembre 2026): il modo `auto` legge la classe, e
    # l'archivio annunciato decide se l'audio del comando si trattiene. Letta
    # solo quando serve, fuori dal ciclo dell'evento: è un giro di rete.
    mode = ""
    held = None
    wants_keep = bool(first.get("keep")) and bool(room)
    if server and (getattr(STREAMING, "mode", "") == "auto" or wants_keep):
        told = await loop.run_in_executor(None, carta.voice, server)
        if getattr(STREAMING, "mode", "") == "auto":
            mode = carta.mode_for(told)
        if wants_keep and told.keeps:
            # TRATTENUTO IN MEMORIA, mai su disco: va all'archivio del nodo con
            # l'esito (`POST /v1/voce/archivio`), o sparisce dopo 15 minuti
            ref, held = carta.hold(
                who=who or "", server=server, room=room,
                rate=16000 if not STREAMING.mock else rate,
                channels=1 if not STREAMING.mock else channels,
                language=language)
            await socket.send_json({"type": "keeping", "ref": ref})

    def run() -> None:
        try:
            audio = iter(chunks.get, None)
            if not STREAMING.mock:
                audio = to_target(audio, rate, channels)
            if held is not None:
                audio = _kept_as_heard(audio, held)
            for heard in STREAMING.listen(language, audio, mock_text=mock_text,
                                          **({"mode": mode} if mode else {})):
                asyncio.run_coroutine_threadsafe(
                    socket.send_json(heard.as_dict()), loop).result(10)
                if heard.final:
                    if held is not None:
                        held.engine = heard.engine or getattr(STREAMING, "engine", "")
                    break
        except Exception as exc:                   # noqa: BLE001
            asyncio.run_coroutine_threadsafe(socket.send_json(
                {"type": "error", "message": str(exc)}), loop).result(10)
        finally:
            # IL CONTO (`POST /v1/ask/usage`): i secondi che il motore ha
            # ascoltato, a nome di chi parlava. Mai un errore del comando.
            if who and server and bearer:
                asking_as(server=server, bearer=bearer, room=room)
                nodo.usage(getattr(STREAMING, "engine", "") or "arc-asr",
                           _time.monotonic() - began)

    worker = loop.run_in_executor(None, run)
    try:
        while not worker.done():
            receive = asyncio.ensure_future(socket.receive())
            done, _ = await asyncio.wait({receive, worker},
                                         return_when=asyncio.FIRST_COMPLETED)
            if receive not in done:
                receive.cancel()
                break
            message = receive.result()
            if message.get("type") == "websocket.disconnect":
                break
            if message.get("bytes"):
                chunks.put(message["bytes"])
            elif message.get("text"):
                try:
                    said = json.loads(message["text"])
                except ValueError:
                    said = {}
                if isinstance(said, dict) and said.get("stop"):
                    chunks.put(None)
    except WebSocketDisconnect:
        pass
    finally:
        chunks.put(None)
        try:
            await asyncio.wait_for(worker, timeout=15)
        except Exception:                          # noqa: BLE001
            pass
        try:
            await socket.close()
        except Exception:                          # noqa: BLE001
            pass


def _kept_as_heard(audio, held: "carta.Held"):
    """The audio the engine hears, copied into `held` as it passes."""
    for piece in audio:
        if piece:
            held.pcm.append(bytes(piece))
            held.seconds += len(piece) / float(2 * held.channels * held.rate)
        yield piece


# ── LA CARTA DELLA VOCE, IL CONSENSO, L'ARCHIVIO (29 dicembre 2026) ─────────
#
# `docs/VOICE-ARCHIVE-CONTRACT.md`. La carta del nodo dice la classe, se c'è
# «capisci questo comando», e se l'archivio degli audio è acceso; il consenso
# di ciascuno sta sul nodo; l'audio di un comando ci va con il suo esito.


def _voice_card(request: Request) -> Tuple["Scope", "carta.Voice"]:
    scope = _scope(request)
    if not scope.server:
        raise HTTPException(status_code=409, detail=(
            "La voce legge la carta di un nodo: scegli prima una stanza."))
    return scope, carta.voice(str(scope.server))


@v1.get("/voce/nodo", tags=["voce"])
def voce_nodo(request: Request, language: str = "") -> Dict[str, Any]:
    """Quello che la carta del nodo dice alla voce: classe, modo dei comandi,
    chi capisce i comandi, l'archivio (col disclaimer del nodo, nella lingua
    chiesta) e il consenso di chi chiede. Una carta senza `voice` è un nodo di
    ieri: `archive: null`, e la voce resta com'era."""
    scope, v = _voice_card(request)
    road = carta.interpreter_road()
    out: Dict[str, Any] = {
        **v.as_dict(),
        "mode": (carta.mode_for(v) if getattr(STREAMING, "mode", "") == "auto"
                 else getattr(STREAMING, "mode", "")),
        "interpreter": ("local" if road == "local" else
                        "node" if (road == "node" or v.understand) else "local"),
        "consent": None,
        "ai_feedback": None}
    fb = carta.feedback_of(carta.card(str(scope.server)))
    if fb.on:
        out["ai_feedback"] = fb.as_dict()
    if v.keeps:
        a = v.archive
        d = a.get("disclaimer") if isinstance(a.get("disclaimer"), dict) else {}
        out["archive"] = {
            "on": True, "until": str(a.get("until") or ""),
            "retention_days": a.get("retention_days"),
            "disclaimer": {"version": str(d.get("version") or ""),
                           "text": carta.disclaimer_text(a, language or COMMAND_LANGUAGE),
                           "url": str(d.get("url") or "")}}
        try:
            out["consent"] = carta.consent(v)
        except nodo.NodeError as exc:
            # senza il consenso letto non si trattiene niente: la pagina lo sa
            out["consent"] = {"consent": False, "unknown": True,
                              "changeable": False, "why": str(exc)}
    return out


class VoceConsenso(BaseModel):
    consent: bool


@v1.put("/voce/consenso", tags=["voce"])
def voce_consenso(request: Request, body: VoceConsenso = Body(...)) -> Dict[str, Any]:
    """Dare o togliere il consenso alla conservazione dei propri audio, sul
    nodo (`/v1/me/voice-consent`, o la rotta che la carta nomina)."""
    _scope_, v = _voice_card(request)
    if not v.keeps:
        raise HTTPException(status_code=409, detail=(
            "Questo nodo non conserva gli audio: non c'è consenso da dare."))
    try:
        return carta.set_consent(v, body.consent)
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None


class VoceArchivio(BaseModel):
    """L'esito di un comando, per l'archivio degli audio del nodo."""
    ref: str
    outcome: str
    #: quello che il motore ha sentito, e il testo che la persona ha confermato
    heard: str = ""
    text: str = ""
    phrase: str = ""
    path: str = ""
    interpreter: str = ""
    proposals: List[str] = Field(default_factory=list)


@v1.post("/voce/archivio", tags=["voce"])
def voce_archivio(request: Request, body: VoceArchivio = Body(...)) -> Dict[str, Any]:
    """L'AUDIO DI UN COMANDO ALL'ARCHIVIO DEL NODO, con il suo esito
    (confermato, corretto, annullato). Solo un audio trattenuto da
    `WS /v1/voce/ascolto` per questa persona, una volta sola; il nodo
    ricontrolla il consenso. Niente pantry, niente grafo, niente disco."""
    scope = _voice_scope(request)
    outcome = (body.outcome or "").strip().lower()
    if outcome not in carta.OUTCOMES:
        raise HTTPException(status_code=400, detail=(
            "outcome: " + " | ".join(carta.OUTCOMES)))
    held = carta.take(body.ref, scope.who or "")
    if held is None:
        return {"ok": True, "kept": False, "why": "nothing held under this ref"}
    v = carta.voice(held.server)
    if not v.keeps:
        return {"ok": True, "kept": False, "why": "the node's archive is off"}
    meta = {"heard": body.heard, "text": body.text or body.heard,
            "phrase": body.phrase, "path": body.path, "outcome": outcome,
            "proposals": [str(p) for p in body.proposals][:32],
            **({"interpreter": body.interpreter} if body.interpreter else {})}
    try:
        return carta.file_command(held, v, meta)
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None


class VoceRiscontroAI(BaseModel):
    """Un pollice su ciò che StratiField ha sentito (`voice.transcription`) o
    capito (`voice.understand`), per il nodo (`POST /v1/ai-feedback`)."""
    mechanism: str
    verdict: str
    comment: str = ""
    #: `archive`, `proposals`, `call`, `phrase`, `path`, `text`
    ref: Dict[str, Any] = Field(default_factory=dict)
    language: str = ""
    engine: str = ""


@v1.post("/voce/riscontro-ai", tags=["voce"])
def voce_riscontro_ai(request: Request,
                      body: VoceRiscontroAI = Body(...)) -> Dict[str, Any]:
    """IL POLLICE, AL NODO CHE LO RACCOGLIE. Solo se la carta del nodo lo
    annuncia per quel meccanismo; altrimenti 409 e la pagina nasconde i
    pollici. Non blocca niente e non sostituisce la conferma. Un errore di
    rete è 502: la pagina tiene il riscontro in coda e riprova."""
    scope = _voice_scope(request)
    fb = carta.feedback(str(scope.server))
    if body.mechanism not in fb.mechanisms:
        raise HTTPException(status_code=409, detail=(
            "Questo nodo non raccoglie riscontri su questo meccanismo."))
    # il consenso alla voce: senza, il pollice resta ma non porta le parole
    # sentite né il legame con l'audio (che senza consenso non c'è)
    ref = dict(body.ref or {})
    v = carta.voice(str(scope.server))
    if v.keeps:
        try:
            if not carta.consent(v).get("consent"):
                ref.pop("text", None)
                ref.pop("archive", None)
        except nodo.NodeError:
            ref.pop("text", None)
            ref.pop("archive", None)
    try:
        sent = carta.feedback_body(fb, mechanism=body.mechanism, verdict=body.verdict,
                                   comment=body.comment, ref=ref,
                                   language=body.language, room=scope.room or "",
                                   engine=body.engine,
                                   client=f"stratifield/{__version__}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    try:
        told = nodo.call("POST", fb.submit, sent)
    except nodo.NodeError as exc:
        if exc.status == 409:
            carta.forget()          # leggi di nuovo la carta: i pollici spariscono
        raise _node_refused(exc) from None
    told = told if isinstance(told, dict) else {}
    return {"ok": True, "id": str(told.get("id") or ""),
            "replaced": bool(told.get("replaced"))}


class VoceRiscontroAIModifica(BaseModel):
    verdict: Optional[str] = None
    comment: Optional[str] = None


@v1.patch("/voce/riscontro-ai/{feedback_id}", tags=["voce"])
def voce_riscontro_ai_modifica(request: Request, feedback_id: str,
                               body: VoceRiscontroAIModifica = Body(...)) -> Dict[str, Any]:
    """Il commento (o il pollice cambiato) di un riscontro già dato:
    `PATCH /v1/ai-feedback/{id}` del nodo, che lo consente a chi l'ha dato."""
    import re as _re

    scope = _voice_scope(request)
    if not _re.fullmatch(r"fb-[A-Za-z0-9_-]{1,80}", feedback_id or ""):
        raise HTTPException(status_code=400, detail="id: fb-…")
    fb = carta.feedback(str(scope.server))
    if not fb.on:
        raise HTTPException(status_code=409, detail=(
            "Questo nodo non raccoglie riscontri."))
    sent: Dict[str, Any] = {}
    if body.verdict is not None:
        if body.verdict not in carta.FEEDBACK_VERDICTS:
            raise HTTPException(status_code=400, detail="verdict: up | down")
        sent["verdict"] = body.verdict
    if body.comment is not None:
        sent["comment"] = body.comment.strip()[:fb.comment_max]
    if not sent:
        raise HTTPException(status_code=400, detail="verdict o comment")
    try:
        nodo.call("PATCH", f"{fb.submit.rstrip('/')}/{feedback_id}", sent)
    except nodo.NodeError as exc:
        if exc.status == 409:
            carta.forget()
        raise _node_refused(exc) from None
    return {"ok": True, "id": feedback_id}


@v1.post("/voce/registrazione", tags=["voce"])
async def voce_registrazione(request: Request,
                             audio: UploadFile = File(...),
                             mode: str = Form(default="diary"),
                             recorded_at: Optional[str] = Form(default=None),
                             duration_seconds: Optional[float] = Form(default=None),
                             us: Optional[str] = Form(default=None)) -> Dict[str, Any]:
    """IL DIARIO, DEPOSITATO: i byte nella dispensa, una risorsa della stanza,
    il timbro. È la stessa strada di `/v1/listen` (`tools.make_deposit_dictation`),
    e il suo digest è il `source.object` delle proposte che ne nascono. Il
    diario si manda da qui quando la persona tocca «Send and transcribe»: fino
    a lì resta sul telefono.

    L'AUDIO DI UN COMANDO NON SI CONSERVA (E.D., 28 dicembre 2026, che supera
    la decisione 5 del 15 dicembre): vive in memoria il tempo di sentirlo
    (`WS /v1/voce/ascolto`) e di confermarlo, poi sparisce. `mode=command` si
    rifiuta qui, prima di leggere un byte: niente file, niente bucket, niente
    registro."""
    scope = _voice_scope(request)
    if (mode or "").strip().lower() == "command":
        raise HTTPException(status_code=400, detail=(
            "L'audio di un comando non si conserva: restano il testo "
            "confermato e la proposta."))
    raw = await audio.read()
    if not raw or not is_recording(raw, audio.content_type, audio.filename):
        raise HTTPException(status_code=400, detail=(
            "Questo non è audio: una registrazione si deposita, un testo si "
            "conferma nella casella."))
    slots: Dict[str, Any] = {"audio": raw, "media_type": audio.content_type,
                             "filename": audio.filename,
                             "mode": (mode or "").strip().lower()}
    if us:
        slots["us"] = us
    if recorded_at:
        slots["recorded_at"] = recorded_at
    if duration_seconds:
        slots["duration_seconds"] = duration_seconds
    result = invoke(make_deposit_dictation(scope.writer, STORE), slots, scope.who)
    if not result.ok:
        raise HTTPException(status_code=400, detail=result.message)
    data = result.data or {}
    return {"ok": True, "message": result.message, "ref": data.get("sha256"),
            "resource_id": data.get("resource_id"), "mode": slots["mode"],
            "media_type": data.get("media_type")}


class VoceProponi(BaseModel):
    """Il testo CONFERMATO dalla persona, e da dove viene."""
    text: str
    #: la lingua in cui il testo è stato detto (e letto indietro)
    language: str = ""
    #: l'unità attiva sulla pagina: il soggetto di «copre la US 106»
    active: str = ""
    #: l'area scelta in alto: dove nasce un'unità che non dice la sua
    area: str = ""
    #: `{object, start, end, transcript_version, engine}` — la registrazione
    source: Dict[str, Any] = Field(default_factory=dict)


@v1.post("/voce/proponi", tags=["voce"])
def voce_proponi(request: Request, body: VoceProponi = Body(...)) -> Dict[str, Any]:
    """DAL TESTO CONFERMATO, LA PROPOSTA: frasario o centralino, poi lo
    strumento MCP del nodo. Niente si scrive: la risposta porta la rilettura di
    ogni proposta e il suo id, per la conferma."""
    _voice_scope(request)
    try:
        return voce.propose(body.text, language=body.language or COMMAND_LANGUAGE,
                            active=body.active, area=body.area, source=body.source)
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None


class VoceAtto(BaseModel):
    action: str = "confirm"
    #: il gesto che conferma: `touch` dal bottone. Mai `voice` da qui.
    gesture: str = "touch"


@v1.post("/voce/proposte/{proposal_id}", tags=["voce"])
def voce_proposta(proposal_id: str, request: Request,
                  body: VoceAtto = Body(...)) -> Dict[str, Any]:
    """CONFERMA o SCARTA una proposta. Conferma = il nodo scrive, e l'autore è
    chi ha toccato. «Modifica» sulla pagina è uno scarto seguito dal testo
    rimesso nella casella: la proposta vecchia non resta ad aspettare."""
    _voice_scope(request)
    action = (body.action or "").strip().lower()
    if action not in ("confirm", "discard"):
        raise HTTPException(status_code=400, detail="action: confirm | discard")
    gesture = (body.gesture or "touch").strip().lower()
    if gesture == "voice":
        raise HTTPException(status_code=400, detail=(
            "Da questa pagina si conferma con un tocco: la voce non conferma."))
    try:
        if action == "confirm":
            return voce.confirm(proposal_id, gesture=gesture)
        return voce.discard(proposal_id)
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None


class VoceRiscontro(BaseModel):
    phrase_id: str = ""
    worked: bool
    note: str = ""
    text: str = ""
    #: `rules` o `llm`: un riscontro su una frase capita da un modello non ha
    #: una frase del frasario, e si manda con l'id `llm`
    path: str = ""


@v1.post("/voce/riscontro", tags=["voce"])
def voce_riscontro(request: Request, body: VoceRiscontro = Body(...)) -> Dict[str, Any]:
    """IL RISCONTRO DI UN TOCCO: 👍 / 👎 e una nota facoltativa, alla rotta dei
    riscontri del nodo (`POST /v1/phrasebook/feedback`), per la task force del
    frasario. Senza una frase del frasario il riscontro dice la strada."""
    _voice_scope(request)
    phrase = body.phrase_id or (f"path:{body.path}" if body.path else "path:none")
    try:
        told = nodo.feedback(phrase, body.worked, note=body.note.strip(),
                             text=body.text.strip())
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None
    return {"ok": True, "node": told}


# ── il diario ───────────────────────────────────────────────────────────────

@v1.get("/diario", tags=["voce"])
def diario_elenco(request: Request) -> Dict[str, Any]:
    """I diari della stanza, dall'elenco delle registrazioni del NODO
    (`GET /v1/rooms/{room}/recordings`): ciò che le persone della stanza
    possono vedere, e niente altro."""
    scope = _voice_scope(request)
    try:
        found = nodo.recordings()
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None
    return {"room": scope.room,
            "diaries": [r for r in found if r.get("mode") == "diary"],
            "commands": sum(1 for r in found if r.get("mode") == "command")}


class DiarioTrascrivi(BaseModel):
    language: str = ""
    #: SOLO per il finto di ARC: il testo che «sente». Ignorato da un motore vero.
    mock_text: str = ""


@v1.post("/diario/{ref}/trascrivi", tags=["voce"])
def diario_trascrivi(ref: str, request: Request,
                     body: DiarioTrascrivi = Body(...)) -> Dict[str, Any]:
    """«SEND AND TRANSCRIBE», la seconda metà: il nodo dà l'indirizzo a
    scadenza, l'offline di ARC ha l'audio da lì (il finto lo legge
    dall'indirizzo; il motore vero lo vuole caricato, e `app/arc.py` legge i
    byte dall'indirizzo e li carica: decisione aperta, 28 dicembre 2026), e la
    trascrizione si deposita come versione 1. È una BOZZA:
    «Transcript ready · Draft for review»."""
    scope = _voice_scope(request)
    if OFFLINE is None:
        raise HTTPException(status_code=501, detail=(
            "Questo nodo non ha un motore di trascrizione offline "
            "(EM_STRATIFIELD_ARC_OFFLINE_URL). L'audio resta nella stanza."))
    engine = getattr(OFFLINE, "engine", "") or "arc-asr-offline"
    # «SEND» VUOL DIRE ADESSO: la dispensa fa salire i byte che aspettano (mai
    # dentro il gesto di chi registra — ma questo È il gesto di mandare), perché
    # il nodo dà un indirizzo solo per byte che ha.
    deliver = getattr(STORE, "deliver", None)
    if callable(deliver):
        try:
            deliver()
        except Exception as exc:                   # noqa: BLE001
            log.warning("la dispensa non ha consegnato prima della trascrizione: %s", exc)
    try:
        given = nodo.address(ref, engine)
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None
    from .arc import ArcError
    try:
        heard = OFFLINE.transcribe_url(
            str(given.get("url") or ""), language=body.language or COMMAND_LANGUAGE,
            mock_text=body.mock_text if OFFLINE.mock else "")
    except ArcError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    engine = heard.engine or engine
    from .tools import make_deposit_transcript
    result = invoke(make_deposit_transcript(scope.writer, STORE),
                    {"transcript_of": ref, "text": heard.text, "version": 1,
                     "engine": engine, "segments": heard.segments,
                     "language": heard.language or body.language}, scope.who)
    if not result.ok:
        raise HTTPException(status_code=400, detail=result.message)
    return {"ok": True, "ref": ref, "version": 1, "engine": engine,
            "mock": heard.mock, "text": heard.text, "segments": heard.segments,
            "signed_by": given.get("signed_by"),
            "transcript": (result.data or {}).get("sha256")}


@v1.get("/diario/{ref}/trascrizione", tags=["voce"])
def diario_trascrizione(ref: str, request: Request,
                        checksum: str = "") -> Any:
    """Una versione della trascrizione, letta dalla dispensa di qui o, se
    non c'è, dalla stanza (`GET /v1/rooms/{room}/asset/{ref}`)."""
    _voice_scope(request)
    if not checksum.startswith("sha256:"):
        raise HTTPException(status_code=400, detail="checksum: sha256:<hex>")
    raw = None
    try:
        raw = STORE.get(checksum)
    except Exception:                              # noqa: BLE001
        raw = None
    if raw:
        try:
            return json.loads(raw)
        except ValueError:
            raise HTTPException(status_code=502, detail="trascrizione illeggibile") from None
    try:
        return nodo.call("GET", f"/v1/rooms/{nodo._r(nodo.room())}/asset/{checksum}")
    except nodo.NodeError as exc:
        from .in_viaggio import response as in_transit
        from .in_viaggio import transit_of
        viaggio = transit_of(exc.status, exc.body)
        if viaggio:
            return in_transit(viaggio, "file")
        raise _node_refused(exc) from None


class DiarioRevisione(BaseModel):
    text: str
    #: la versione da cui la persona è partita
    previous: int = 1
    engine: str = ""
    language: str = ""
    #: i tempi della versione di partenza: la revisione li conserva, perché
    #: «Replay» e le proposte leggono le frasi contro l'audio
    segments: List[Dict[str, Any]] = Field(default_factory=list)


@v1.post("/diario/{ref}/revisione", tags=["voce"])
def diario_revisione(ref: str, request: Request,
                     body: DiarioRevisione = Body(...)) -> Dict[str, Any]:
    """«SAVE REVISION»: una versione nuova, la precedente resta. L'autore
    della revisione è chi l'ha salvata (il D7 di `make_deposit_transcript`)."""
    scope = _voice_scope(request)
    from .tools import make_deposit_transcript
    version = max(int(body.previous or 1), 1) + 1
    result = invoke(make_deposit_transcript(scope.writer, STORE),
                    {"transcript_of": ref, "text": body.text, "version": version,
                     "engine": body.engine, "segments": body.segments,
                     "language": body.language, "revision": True,
                     "previous": f"v{body.previous}"}, scope.who)
    if not result.ok:
        raise HTTPException(status_code=400, detail=result.message)
    return {"ok": True, "ref": ref, "version": version,
            "transcript": (result.data or {}).get("sha256"),
            "message": result.message}


class DiarioProposte(BaseModel):
    text: str
    version: int = 1
    engine: str = ""
    language: str = ""
    area: str = ""
    segments: List[Dict[str, Any]] = Field(default_factory=list)


@v1.post("/diario/{ref}/proposte", tags=["voce"])
def diario_proposte(ref: str, request: Request,
                    body: DiarioProposte = Body(...)) -> Dict[str, Any]:
    """«THE REVISED TEXT GENERATES PROPOSALS»: frase per frase, ognuna col suo
    posto nella registrazione. I rapporti incerti restano incerti (una nota
    sull'unità, mai un arco)."""
    _voice_scope(request)
    try:
        return voce.propose_diary(
            body.text, language=body.language or COMMAND_LANGUAGE, area=body.area,
            recording=ref, version=f"v{body.version}", engine=body.engine,
            segments=body.segments)
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None


class DiarioScelta(BaseModel):
    ids: List[str] = Field(default_factory=list)
    #: `accept` (Accept selected) o `keep` (Keep diary only)
    action: str = "accept"


@v1.post("/diario/proposte", tags=["voce"])
def diario_scelta(request: Request, body: DiarioScelta = Body(...)) -> Dict[str, Any]:
    """«ACCEPT SELECTED» / «KEEP DIARY ONLY», in un gesto. «Keep diary only»
    scarta le proposte di QUESTO diario (gli `ids`), non quelle di altri."""
    _voice_scope(request)
    action = (body.action or "").strip().lower()
    if action not in ("accept", "keep"):
        raise HTTPException(status_code=400, detail="action: accept | keep")
    if not body.ids:
        return {"ok": True, "node": None, "message": "Nessuna proposta scelta."}
    try:
        return voce.act_on(body.ids, keep_diary_only=action == "keep")
    except nodo.NodeError as exc:
        raise _node_refused(exc) from None


class PhotoBody(BaseModel):
    """A photo the device already has, base64'd — the PWA's path when it is
    sending a picture with a sentence rather than a recording."""
    transcript: str = ""
    us: Optional[str] = None
    #: L'UNITÀ SCELTA DALL'ELENCO (22 dicembre 2026): l'id del suo nodo, che
    #: vale più del numero — un'unità importata ha un id che il numero non dà
    node: Optional[str] = None
    photo_base64: str = ""
    filename: Optional[str] = None
    media_type: str = "image/jpeg"
    #: IL DIGEST CHE IL MITTENTE SI ASPETTA — `sha256:<hex>`, o il solo hex.
    #: Facoltativo, e verificato quando c'è: un base64 troncato a un multiplo
    #: di 4 si decodifica in mezza foto con un riferimento valido, e senza
    #: questa riga nessuno può più accorgersene. Chi non lo manda passa come
    #: prima, dichiaratamente (vedi `spool.verify`).
    sha256: str = ""


@v1.post("/photo", response_model=Answer, tags=["assistant"])
def photo(request: Request, body: PhotoBody = Body(...)) -> Answer:
    try:
        raw = base64.b64decode(body.photo_base64 or "", validate=True)
    except Exception:                              # noqa: BLE001
        raise HTTPException(status_code=400,
                            detail="photo_base64 is not base64") from None
    slots: Dict[str, Any] = {"photo": raw, "media_type": body.media_type}
    if body.sha256:
        slots["sha256"] = body.sha256
    if body.us:
        slots["us"] = body.us
    if body.node:
        slots["node"] = body.node
    if body.filename:
        slots["filename"] = body.filename
    return _run(body.transcript or "questa foto è per la US", slots,
                _scope(request))


class RetractIn(BaseModel):
    """«Ritira» su una foto arrivata al nodo (23 dicembre 2026): il digest
    (`sha256:<hex>`) ritira ogni risorsa della stanza con quei byte, l'id del
    nodo ritira quella risorsa. `confirm` è il sì alla domanda in più che si
    fa per una foto già verificata."""

    sha256: str = ""
    node_id: str = ""
    confirm: bool = False


#: I ruoli della stanza che possono ritirare la foto di un altro. Gli stessi
#: nomi che la stanza dice alla porta (`your_role`); chi l'ha mandata può sempre.
RETRACT_ROLES = ("owner", "admin")


def _may_retract_any(scope: "Scope") -> bool:
    """Chi firma può ritirare la foto di un altro? Lo dice il ruolo che la
    STANZA espone (`host_info.role`, o la porta REST); nel contenitore locale
    del nodo non c'è un'ACL da chiedere, e chi ci scrive è di questo nodo."""
    writer = scope.writer
    if not isinstance(writer, RoomWriter):
        return True
    role = writer.role
    if not role:
        try:
            role = writer.role_by_rest().get("role")
        except Exception:                          # noqa: BLE001 — rete
            role = None
    return role in RETRACT_ROLES


def _retract_local_copy(scope: "Scope", resources: List[str]) -> None:
    """La copia locale della stessa foto (stessi id) esce anche dal contenitore
    del nodo, con gli stessi due atti: altrimenti tornando al contenitore la
    foto ricomparirebbe."""
    from .foto import plan_retract, timed_ops
    from .writer import _op_now
    if scope.writer is LOCAL or not resources:
        return
    try:
        for rid in resources:
            section = LOCAL.section()
            plan = plan_retract(section, node_id=rid)
            if plan["resources"]:
                LOCAL.send(timed_ops(section, plan, _op_now()), author=scope.who)
    except Exception as exc:                       # noqa: BLE001 — la stanza conta
        log.warning("ritiro: la copia locale di %s non è uscita: %s", resources, exc)


@v1.post("/photo/retract", response_model=Answer, tags=["assistant"])
def photo_retract(request: Request, body: RetractIn = Body(...)) -> Answer:
    """Una foto mandata per errore esce dalla stanza (`tools.retract_photo`):
    i due atti di `retract_ops` per ciò che la foto ha creato, un D7 che
    registra il ritiro, e i byte li toglie il server se nessuna stanza li nomina
    più (`DELETE /v1/rooms/{id}/asset/{ref}`). Firmata: chi l'ha mandata, o chi
    ha il ruolo."""
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    result, slots = retract_for(scope, body)
    return Answer(ok=result.ok, tool="retract_photo", slots=slots, data=result.data,
                  **_told(result, scope, prima))


# ── la serie per la fotogrammetria (23 dicembre 2026, `app/serie.py`) ─────────

class SeriesShotIn(BaseModel):
    """Uno scatto di una serie: i byte, il digest atteso, l'id della serie."""

    serie: str
    photo_base64: str = ""
    sha256: str = ""
    media_type: str = "image/jpeg"
    filename: Optional[str] = None


class SeriesIn(BaseModel):
    """Una serie chiusa: gli scatti per digest, le US, il nome."""

    serie: str
    name: str = ""
    subjects: List[str] = []
    shots: List[Dict[str, Any]] = []
    markers: List[Dict[str, Any]] = []
    crs: Optional[str] = None
    #: il rilievo dei capisaldi (MICRO GCP sul campo, 26 dic): {filename, text}
    survey: Optional[Dict[str, Any]] = None


class SurveyIn(BaseModel):
    """Un rilievo da leggere: il testo del CSV e il nome del file."""

    text: str
    filename: str = ""


def _series_act(request: Request, tool: str, slots: Dict[str, Any]) -> Answer:
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    result: ToolResult = invoke(scope.registry.get(tool), slots, scope.who,
                                registry=scope.registry)
    public = {k: v for k, v in slots.items() if k != "photo"}
    return Answer(ok=result.ok, tool=tool, slots=public, data=result.data,
                  **_told(result, scope, prima))


@v1.post("/serie/scatto", response_model=Answer, tags=["serie"])
def series_shot(request: Request, body: SeriesShotIn = Body(...)) -> Answer:
    """Uno scatto della serie arriva al nodo: nello store (la dispensa, se il
    nodo ne ha una), niente nella stanza finché la serie non si chiude."""
    try:
        raw = base64.b64decode(body.photo_base64 or "", validate=True)
    except Exception:                              # noqa: BLE001
        raise HTTPException(status_code=400,
                            detail="photo_base64 is not base64") from None
    return _series_act(request, "series_shot", {
        "serie": body.serie, "photo": raw, "sha256": body.sha256,
        "media_type": body.media_type})


@v1.post("/serie", response_model=Answer, tags=["serie"])
def series_close(request: Request, body: SeriesIn = Body(...)) -> Answer:
    """La serie chiusa diventa UNA acquisizione nella stanza — solo se tutti i
    suoi byte sono arrivati; altrimenti dice quali mancano."""
    return _series_act(request, "close_series", body.model_dump())


@v1.post("/serie/rilievo", response_model=Answer, tags=["serie"])
def series_survey(request: Request, body: SurveyIn = Body(...)) -> Answer:
    """I CAPISALDI DI UN RILIEVO (MICRO GCP sul campo, 26 dic 2026): i punti
    del CSV letti con la regola di s3Dgraphy, per cercarli per nome sullo
    scavo. Non scrive: il file entra nella stanza con la serie."""
    return _series_act(request, "read_survey", body.model_dump())


class SeriesBuildIn(BaseModel):
    """«Ricostruisci»: l'acquisizione della serie."""

    acquisition: str


@v1.post("/serie/ricostruisci", response_model=Answer, tags=["serie"])
def series_build(request: Request, body: SeriesBuildIn = Body(...)) -> Answer:
    """La serie al motore del server (`POST /v1/photogrammetry`): cluster =
    l'acquisizione, subject = la prima US, mode locale o assoluto secondo i
    marker (`serie.engine_gcps`). Torna il lavoro, che si segue sotto."""
    return _series_act(request, "reconstruct_series", {"acquisition": body.acquisition})


@v1.get("/serie/ricostruzione/{job_id}", tags=["serie"])
def series_job(request: Request, job_id: str) -> Dict[str, Any]:
    """Come va un lavoro di ricostruzione, chiesto al server con la firma di
    chi guarda (`GET /v1/photogrammetry/{id}`)."""
    from urllib.parse import quote

    from .serie import job_view
    scope = _scope(request)
    reader = getattr(scope.writer, "read", None)
    if reader is None:
        return {"status": "unreachable"}
    return job_view(reader(f"/v1/photogrammetry/{quote(job_id, safe='')}"))


def _room_asset(writer: Any, ref: str) -> Tuple[Optional[bytes], Optional[Dict[str, Any]]]:
    """I byte di una risorsa dalla stanza, o il suo segno «in viaggio»
    (`RoomWriter.asset_answer`, `app/in_viaggio.py`); uno scrivano che sa solo
    `asset_bytes` dà i byte o niente. `(None, None)`: non c'è."""
    answer = getattr(writer, "asset_answer", None)
    if answer is not None:
        return answer(ref)
    legacy = getattr(writer, "asset_bytes", None)
    return (legacy(ref) if legacy is not None else None), None


@v1.get("/photo/{digest}/thumb", tags=["assistant"])
def photo_thumb(request: Request, digest: str, size: int = 0) -> Response:
    """LA MINIATURA DI UNA FOTO GIÀ CONSEGNATA, per digest (MICRO i residui
    della prova in Chrome, 23 dic 2026, punto 2): la galleria del telefono, la
    sezione Foto della scrivania e il pannello «altro numero» la chiedono qui
    invece di disegnare una casella grigia.

    Firmata, e solo per un digest che la stanza di chi chiede nomina in un
    nodo vivo: la stanza la legge lo scrivano di quella persona, e chi non la
    vede riceve il suo rifiuto (403). Una miniatura (`app/miniature.py`), mai
    l'originale; immutabile per il browser, perché il digest è il contenuto."""
    from .miniature import (CACHE_CONTROL, MAX_SIZE, SEEN, SIZE, THUMBNAILS,
                            hex_of)
    hexd = hex_of(digest)
    if not hexd:
        raise HTTPException(status_code=400, detail="Questo non è il digest di una foto.")
    lato = max(64, min(int(size or SIZE), MAX_SIZE))
    scope = _scope(request)
    chiave = (scope.who, scope.server, scope.room, id(scope.writer))
    try:
        nominata = SEEN.names(chiave, hexd, scope.writer.section)
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(status_code=502,
                            detail=f"Non riesco a leggere la stanza: {chiusa}") from None
    if not nominata:
        raise HTTPException(status_code=404, detail="Questa foto non è nella stanza.")
    etag = f'"{hexd[:32]}-{lato}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": CACHE_CONTROL})
    miniatura = THUMBNAILS.get(hexd, lato, STORE.get)
    if miniatura is None:
        # NON QUI: la stanza (il server) li ha, o li aspetta. In viaggio
        # (27 dic 2026, `app/in_viaggio.py`) si dice, non si confonde col
        # file mancante; il segno non si tiene, la pagina richiede
        corpo, viaggio = _room_asset(scope.writer, f"sha256:{hexd}")
        if viaggio:
            from .in_viaggio import response as in_transit
            return in_transit(viaggio, "file")
        if corpo:
            miniatura = THUMBNAILS.get(hexd, lato, lambda _ref: corpo)
    if miniatura is None:
        raise HTTPException(status_code=404,
                            detail="Di questa foto il nodo non ha un'anteprima.")
    return Response(content=miniatura, media_type="image/jpeg",
                    headers={"ETag": etag, "Cache-Control": CACHE_CONTROL})


@v1.get("/model/{digest}", tags=["assistant"])
def model_glb(request: Request, digest: str) -> Response:
    """IL GLB DI UN MODELLO 3D DELLA STANZA, per digest (MICRO la serie vista
    dall'iPad, 23 dic 2026, punto 2): il visore della sezione «Modelli 3D» lo
    legge qui, come le miniature (`photo_thumb`), con `seam.request`.

    Firmata, e solo per un digest che la stanza di chi chiede nomina come
    MODELLO 3D in un nodo vivo (`serie.models_of`): l'originale di una foto da
    qui non esce. I byte dalla dispensa del nodo o, se non li ha (il glb lo
    scrive il server nel suo store), dalla stanza con la stessa firma
    (`RoomWriter.asset_bytes`). Immutabile per il browser: il digest è il
    contenuto."""
    from .miniature import CACHE_CONTROL, hex_of
    from .serie import models_of
    hexd = hex_of(digest)
    if not hexd:
        raise HTTPException(status_code=400, detail="Questo non è il digest di un modello.")
    scope = _scope(request)
    try:
        sezione = scope.writer.section()
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(status_code=502,
                            detail=f"Non riesco a leggere la stanza: {chiusa}") from None
    modello = next((m for m in models_of(sezione).values()
                    if hex_of(m.get("sha256") or m.get("url") or "") == hexd), None)
    if modello is None:
        raise HTTPException(status_code=404, detail="Questo modello non è nella stanza.")
    etag = f'"{hexd[:32]}-glb"'
    headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    ref = f"sha256:{hexd}"
    try:
        corpo = STORE.get(ref)
    except Exception:                  # noqa: BLE001
        corpo = None
    if not corpo:
        corpo, viaggio = _room_asset(scope.writer, ref)
        if viaggio:
            # IN VIAGGIO (27 dic 2026): il visore aspetta, non dice «mancante»
            from .in_viaggio import response as in_transit
            return in_transit(viaggio, "modello")
    if not corpo:
        raise HTTPException(status_code=404,
                            detail="Di questo modello il nodo non ha i byte, e la stanza non li dà.")
    return Response(content=corpo, media_type=modello.get("media_type") or "model/gltf-binary",
                    headers=headers)


@v1.post("/model/carta", tags=["assistant"])
async def model_card_read(request: Request) -> Dict[str, Any]:
    """LA CARTA D'IDENTITÀ DI UN MODELLO, LETTA DAL FILE (MICRO «l'import
    chiede la carta d'identità», 27 dic 2026): il primo passo dell'import.
    Multipart: `scan` il file (glb, usdz, ply). I byte vanno nello store del
    nodo (per digest), e la risposta dice che cosa il file sa
    (`s3dgraphy.api.read_model_card`) e che cosa resta da chiedere, con chi
    firma proposto come autore (`app/scansione.py::read_card`). Nel grafo
    non scrive niente. Firmata."""
    from s3dgraphy.model_card import MEDIA_TYPES, kind_of

    from .scansione import read_card

    who = _scope(request).who
    if not who:
        raise HTTPException(status_code=401, detail="Per importare un modello serve la firma.")
    form = await request.form()
    upload = form.get("scan")
    if upload is None or not hasattr(upload, "read"):
        raise HTTPException(status_code=400, detail="Manca il file del modello.")
    raw = await upload.read()
    filename = getattr(upload, "filename", "") or ""
    media_type = getattr(upload, "content_type", "") or ""
    kind = kind_of(raw, filename, media_type)
    if not kind:
        return {"ok": False, "reason": "not-a-scan", "filename": filename,
                "message": (f"«{filename}» non è un modello che so leggere: "
                            f"porta un glb, un usdz o un ply.")}
    stored = STORE.put(raw, MEDIA_TYPES[kind])
    out = read_card(raw, filename, media_type, signer={"name": _signer_name(request), "orcid": who})
    return {"ok": True, "sha256": stored["ref"], "filename": filename,
            "format": kind, "size": len(raw), **out}


def _signer_name(request: Request) -> str:
    """Il nome di chi firma: quello che il nodo tiene per la persona, e solo se
    il nodo tace o non la conosce quello del gettone (`name`, o nome e
    cognome). È una proposta per la carta d'identità, non un'identità. Il nome di
    ORCID non scavalca quello scelto (2 gen 2027, `app/nome.py`)."""
    kept = nome.of_person(_node_server(), _bearer(request))
    if kept["name"]:
        return kept["name"]
    try:
        principal = authenticator.require_token(request)
    except Exception:                              # noqa: BLE001
        return ""
    return str(principal.get("name") or " ".join(
        str(principal.get(k) or "") for k in ("given_name", "family_name")).strip())


@v1.get("/me/name", tags=["meta"])
def my_name(request: Request) -> Dict[str, Any]:
    """Il nome della persona come lo tiene il nodo e, a parte, la proposta di
    ORCID se aspetta (`app/nome.py`). Sola lettura: accettare o lasciare è di
    chi gestisce il nodo."""
    return nome.of_person(_node_server(), _bearer(request))


@v1.post("/model/scansione", response_model=Answer, tags=["assistant"])
async def model_scan(request: Request) -> Answer:
    """UN MODELLO NELLA STANZA CON LA SUA CARTA D'IDENTITÀ (MICRO GCP sul
    campo e scansioni LiDAR, 26 dic 2026; la carta, 27 dic): il file che
    un'app ha esportato (glb, usdz, ply) diventa un modello della stanza
    (`app/scansione.py`, la scrittura è `s3dgraphy.api.build_model_card_delta`).
    Multipart: `scan` il file, o `sha256` i byte che `POST /v1/model/carta` ha
    già messo nello store; `subjects` le US separate da virgole; `card` la
    carta detta (JSON: `made_by`, `date`, `tool`, `software_name`,
    `placement`); `name` facoltativo. Firmata."""
    form = await request.form()
    upload = form.get("scan")
    digest = str(form.get("sha256") or "").strip()
    if (upload is None or not hasattr(upload, "read")) and not digest:
        raise HTTPException(status_code=400, detail="Manca il file della scansione.")
    raw = await upload.read() if upload is not None and hasattr(upload, "read") else b""
    try:
        card = json.loads(str(form.get("card") or "{}"))
    except ValueError:
        raise HTTPException(status_code=400, detail="La carta d'identità non si legge.")
    subjects = [s.strip() for s in str(form.get("subjects") or "").split(",") if s.strip()]
    slots = {"scan": raw, "sha256": digest,
             "filename": getattr(upload, "filename", "") or str(form.get("filename") or ""),
             "media_type": getattr(upload, "content_type", "") or str(form.get("media_type") or ""),
             "subjects": subjects, "name": str(form.get("name") or ""),
             "card": card if isinstance(card, dict) else {}}
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    result: ToolResult = invoke(scope.registry.get("import_scan"), slots, scope.who,
                                registry=scope.registry)
    public = {k: v for k, v in slots.items() if k != "scan"}
    return Answer(ok=result.ok, tool="import_scan", slots=public, data=result.data,
                  **_told(result, scope, prima))


class RetractModelIn(BaseModel):
    """«Ritira» su un modello 3D (23 dicembre 2026): l'id della risorsa."""

    node_id: str


@v1.post("/model/retract", response_model=Answer, tags=["assistant"])
def model_retract(request: Request, body: RetractModelIn = Body(...)) -> Answer:
    """Un modello esce dalla stanza (`app/modello.py`): la risorsa e la sua
    registrazione coi due atti, un D7 di ritiro che cita quello di
    ricostruzione (che resta), e i byte — del glb e dei prodotti secondari —
    li toglie il server. La serie resta. Firmata: chi ha chiesto la
    ricostruzione, o chi ha il ruolo."""
    from .foto import MAY_ANY
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    slots = {"node_id": body.node_id}
    ruolo = MAY_ANY.set(_may_retract_any(scope))
    try:
        result: ToolResult = invoke(scope.registry.get("retract_model"), slots,
                                    scope.who, registry=scope.registry)
    finally:
        MAY_ANY.reset(ruolo)
    return Answer(ok=result.ok, tool="retract_model", slots=slots, data=result.data,
                  **_told(result, scope, prima))


def retract_for(scope: "Scope", body: RetractIn) -> Tuple[ToolResult, Dict[str, Any]]:
    """Il ritiro per questa persona in questo posto: chi può per ruolo, lo
    strumento, e la copia locale della stessa foto. Dove altro stanno i byte lo
    conta il server, non questo nodo (23 dicembre 2026)."""
    from .foto import MAY_ANY
    slots = {k: v for k, v in body.model_dump().items() if v}
    ruolo = MAY_ANY.set(_may_retract_any(scope))
    try:
        result: ToolResult = invoke(scope.registry.get("retract_photo"), slots,
                                    scope.who, registry=scope.registry)
    finally:
        MAY_ANY.reset(ruolo)
    if result.ok:
        _retract_local_copy(scope, list(result.data.get("resources") or []))
    return result, slots




# ── chi scrive, e dove ────────────────────────────────────────────────────────
#
# DAL 25 OTTOBRE OGNI SCRITTURA PORTA CHI E DOVE. Il chi è il token (come
# sempre); il dove sono due header che il browser manda con ogni richiesta,
# `X-StratiGraph-Server` e `X-StratiGraph-Room`, e in loro assenza la stanza che
# il NODO ha nell'ambiente. Lo scrivano è di quella persona in quel posto
# (`app/scrivani.py`), col suo token: nella stanza l'autore è chi ha scritto, e
# i permessi sono i suoi. La scelta e le forme scartate sono nella docstring di
# quel modulo.
#
# Senza stato fra una richiesta e l'altra: il posto lo tiene il browser (è un
# luogo, non una credenziale), e un riavvio del nodo non sposta nessuno.

#: I due header del dove. Nomi e non un link intero: un header è una riga che
#: si legge nei log, un link è una stringa che si deve saper spezzare.
HEADER_SERVER = "X-StratiGraph-Server"
HEADER_ROOM = "X-StratiGraph-Room"

#: IL REGISTRO DEGLI SCRIVANI PER PERSONA. Riceve il container e la dispensa
#: costruiti qui sopra — gli stessi, per la ragione scritta accanto a `LOCAL`.
SCRIVANI = Scrivani(local=LOCAL, spool=LARDER,
                    build_registry=lambda writer: build_registry(
                        writer, STORE, translator=TRANSLATOR))


class Scope(BaseModel):
    """Chi scrive, con quale scrivano, e dove."""

    model_config = {"arbitrary_types_allowed": True}

    who: Optional[str] = None
    writer: Any = None
    registry: Any = None
    server: Optional[str] = None
    room: Optional[str] = None


def _bearer(request: Request) -> str:
    """La firma di chi chiama, cruda — per presentarla alla stanza.

    Solo a un server che il nodo ha nominato (`Scrivani.where`), mai scritta,
    mai registrata, e mai in un ambiente di processo.
    """
    raw = request.headers.get("authorization") or ""
    return raw.split(" ", 1)[1].strip() if raw.lower().startswith("bearer ") else ""


def _node_server() -> str:
    """Il server che il nodo ha nell'ambiente, se ne ha uno."""
    return (getattr(WRITER, "base_url", "")
            or (os.environ.get("EM_SERVER_URL") or "").strip()).rstrip("/")


def _scope_of(who: Optional[str], bearer: str, server: str, room: str) -> Scope:
    """Il posto dichiarato, o quello del nodo, per questa persona."""
    if not who:
        # NESSUNA PERSONA — il modo sviluppo, o un nodo headless: lo scrivano del
        # nodo, come è sempre stato. Senza un nome non si scrive niente nella
        # stanza (i tool rifiutano), quindi non c'è niente da attribuire.
        _touch(WRITER)
        return Scope(who=None, writer=WRITER, registry=REGISTRY,
                     server=getattr(WRITER, "base_url", None),
                     room=getattr(WRITER, "room_id", None))
    if room:
        try:
            where = SCRIVANI.where(server or _node_server(), room)
        except NotTrusted as lontano:
            raise HTTPException(status_code=403, detail=str(lontano)) from None
        except ValueError as storto:
            raise HTTPException(status_code=400, detail=str(storto)) from None
    elif isinstance(WRITER, RoomWriter):
        # la stanza del NODO, ma con la firma della persona: l'ambiente sceglie
        # il posto, mai l'autore
        where = SCRIVANI.configured(WRITER.base_url, WRITER.room_id)
    else:
        # nessuna stanza da nessuna parte: il container locale, dove l'autore è
        # già quello del token (`created_by` dal `_author` di ogni richiesta)
        return Scope(who=who, writer=WRITER, registry=REGISTRY)
    writer, registry = SCRIVANI.writer(who, bearer, where)
    _touch(writer)
    return Scope(who=who, writer=writer, registry=registry,
                 server=where.server, room=where.room)


def _scope(request: Request) -> Scope:
    """Chi (dal token, verificato) e dove (dagli header, o dal nodo).

    …E DA DOVE (14 novembre): la postura di questa richiesta — dichiarata dal
    dispositivo (`X-SG-Posture`), o dal trasporto — per il segno
    `written_in.description` che il generatore scrive accanto alla descrizione
    (`app/unita.py`)."""
    from .unita import HEADER as POSTURE_HEADER, posture_from, set_posture

    bearer = _bearer(request)
    scope = _scope_of(_author(request), bearer,
                      (request.headers.get(HEADER_SERVER) or "").strip(),
                      (request.headers.get(HEADER_ROOM) or "").strip())
    set_posture(posture_from(request.headers.get(POSTURE_HEADER), scope.writer))
    # IL NODO AL POSTO DELL'ENDPOINT (30 novembre 2026): a nome di chi, e a
    # quale nodo, si chiede un ruolo al centralino in questa richiesta. Il
    # server è quello che il nodo stesso ha nominato (`Scrivani.where`, o il
    # suo ambiente) — la firma non va a nessun altro, e non si scrive.
    asking_as(server=(scope.server or _node_server()), bearer=bearer,
              room=scope.room or "")
    return scope


def _refused(problem: Exception) -> HTTPException:
    """Una stanza che dice di no, detta come tale: 403 e la sua frase."""
    return HTTPException(status_code=403, detail=str(problem))


def _room_view(scope: Scope, *, enter: bool, sit: bool = False) -> Dict[str, Any]:
    """Dove scrive questa persona, con quale ruolo, e cosa le è rimasto indietro.

    `enter` apre la sessione per SAPERE il ruolo: è la stanza che lo dice alla
    porta (`host_info.role`), e un ruolo dedotto qui sarebbe una seconda
    implementazione dell'ACL. Una porta chiusa non è un errore di questa rotta:
    è la risposta, e si dice (`member: false`).
    """
    writer = scope.writer
    stato: Dict[str, Any] = {
        "writes_to": writer_describe(writer),
        "room": scope.room, "server": scope.server,
        "who": scope.who,
        "role": None, "can_write": True, "member": True, "reachable": True,
        "refused": None,
        "seated": bool(getattr(getattr(writer, "session", None), "seated", False)),
        "queues": queues_beside(LOCAL.path),
    }
    if not isinstance(writer, RoomWriter):
        stato["role"] = "local"
        return stato
    def by_rest(perche: str) -> bool:
        # IN CAMPO il socket può mancare con la porta REST aperta: si chiede a
        # lei il ruolo, e si resta corrispondenti (`seated` falso). Torna vero
        # se la porta ha dato una risposta (un ruolo, o un rifiuto).
        porta = writer.role_by_rest()
        if porta["status"] == 200:
            ruolo = porta["role"]
            stato.update(role=ruolo, via="rest",
                         can_write=ruolo in ("editor", "admin", "owner"))
            return True
        if porta["status"] in (401, 403):
            stato.update(member=False, can_write=False,
                         refused=writer.last_access_refusal)
            return True
        stato.update(reachable=False, refused=None, unreachable=perche)
        return False

    asked = tried = False
    if enter and not sit and writer.seat_mode != SEATED:
        # A RAFFICHE IL RUOLO SI CHIEDE PRIMA ALLA PORTA REST, non sedendosi.
        # Questa rotta la chiama il battito della pagina ogni otto secondi:
        # aprire il socket per saperlo vorrebbe dire entrare e uscire dalla
        # stanza otto volte al minuto — una riga che lampeggia nel roster degli
        # altri, che è peggio di nessuna riga. Solo se la porta REST non dà
        # risposta si prova il socket, come atto (chiuso a fine richiesta).
        # «Scrivi qui» invece si siede subito (`sit`): è un gesto raro.
        asked = by_rest("la porta REST della stanza non risponde")
        tried = True
        if not asked:
            stato.update(reachable=True, unreachable=None)
    if enter and not asked:
        try:
            writer._seated(write=False)
        except RoomRefused as chiusa:
            stato.update(member=False, can_write=False, refused=str(chiusa))
        except Exception as lontana:   # noqa: BLE001 — rete, relay giù
            if not tried:
                by_rest(f"{type(lontana).__name__}: {lontana}")
            else:
                stato.update(reachable=False,
                             unreachable=f"{type(lontana).__name__}: {lontana}")
    if stato.get("via") != "rest":
        stato["role"] = writer.role
        if writer.can_write is not None:
            stato["can_write"] = bool(writer.can_write) and stato["member"]
        if enter and stato["member"] and stato["reachable"]:
            # IL RUOLO DI ADESSO, non quello del join. Misurato nel browser: una
            # sessione aperta ripeteva il ruolo che la stanza aveva detto alla
            # porta, e una revoca a metà lavoro non si vedeva fino al primo
            # rifiuto. L'ACL la legge la stanza; qui le si chiede ancora.
            porta = writer.role_by_rest()
            if porta["status"] == 200 and porta["role"] != stato["role"]:
                ruolo = porta["role"]
                stato.update(role=ruolo,
                             can_write=ruolo in ("editor", "admin", "owner"))
                # la sessione sa un ruolo vecchio: si riapre al prossimo uso
                writer.session.close(quiet=True)
            elif porta["status"] in (401, 403):
                stato.update(member=False, can_write=False, role=None,
                             refused=writer.last_access_refusal)
                writer.session.close(quiet=True)
    stato["seated"] = bool(writer.session.seated)
    #: COME questa persona sta nella stanza da qui: `seated` o `bursts`
    stato["seat"] = writer.seat_state()
    #: la coda DI QUESTA PERSONA per questa stanza, e perché non si svuota
    bridge = writer.bridge
    stato["pending"] = len(bridge) if bridge is not None else 0
    stato["pending_refused"] = getattr(bridge, "last_refusal", None) if bridge else None
    stato["last_refusal"] = writer.last_refusal
    #: …e l'ultima volta che è PARTITA: una coda che si consegna da sola al
    #: ritorno della stanza si legge qui, non si indovina dal contatore a zero
    consegna = getattr(writer, "last_delivery", None)
    stato["last_delivery"] = (
        {**consegna, "message": f"ultima consegna: {consegna['count']} "
                                f"operazioni, alle {consegna['hhmm']}"}
        if consegna else None)
    return stato


class PointAt(BaseModel):
    """Dove vuole scrivere chi chiama. Un link, oppure le due cose che ci sono
    dentro — perché un tablet in tenda non sempre ha da dove incollare."""

    link: str = ""
    server: str = ""
    room: str = ""


@v1.get("/room", tags=["room"])
def room_state(request: Request) -> Dict[str, Any]:
    """Dove scrive CHI CHIAMA, e con quale ruolo — detto dalla stanza.

    Sotto `/v1` e non in `/health`: il ruolo è di una persona, e `/health` è
    pubblica.
    """
    return _room_view(_scope(request), enter=True)


@v1.get("/rooms", tags=["room"])
def my_rooms(request: Request) -> Dict[str, Any]:
    """Le stanze in cui CHI CHIAMA ha un ruolo, sul server dove scrive — per
    sceglierne una con un tocco invece di scriverne il nome (31 ottobre, iPhone:
    «Dove scrivo» chiedeva un nome a memoria).

    È l'elenco del server (`GET /v1/rooms`, già filtrato dall'ACL), chiesto con
    la firma di chi chiama e solo a un server che il nodo ha nominato. Il nodo
    non aggiunge e non toglie niente: riduce ogni stanza a nome, titolo e ruolo.
    """
    who = _author(request)
    bearer = _bearer(request)
    server = ((request.headers.get(HEADER_SERVER) or "").strip()
              or _node_server()).rstrip("/")
    if not who or not bearer:
        raise HTTPException(status_code=403,
                            detail="Per vedere le tue stanze serve la firma.")
    if not server:
        return {"server": "", "rooms": []}
    try:
        dial = SCRIVANI.where(server, "-").dial
    except NotTrusted as lontano:
        raise HTTPException(status_code=403, detail=str(lontano)) from None
    status, listed = rooms_listed(dial, bearer)
    if status in (401, 403):
        raise HTTPException(status_code=403,
                            detail=f"Il server ha risposto {status}.")
    if status != 200:
        raise HTTPException(status_code=502,
                            detail=f"Il server non ha risposto ({status or 'rete'}).")
    rooms = [{"room": r.get("room_id"), "title": r.get("title") or r.get("room_id"),
              "role": r.get("your_role")}
             for r in (listed if isinstance(listed, list) else [])
             if r.get("room_id") and not r.get("archived_at")]
    rooms.sort(key=lambda r: (r["title"] or "").lower())
    return {"server": server, "rooms": rooms}


@v1.post("/room", tags=["room"])
def point_at(request: Request, body: PointAt = Body(...)) -> Dict[str, Any]:
    """Prova la porta di una stanza a nome di chi chiama, e di' cosa si trova.

    **Non sposta il nodo**: dal 25 ottobre il nodo non ha un posto solo. La
    risposta dice se la porta si apre per questa persona e con quale ruolo; il
    browser tiene il posto e lo manda con ogni richiesta (`HEADER_ROOM`). Una
    porta che non si apre si dice con la frase della stanza — «non sei membro»,
    «sola lettura» — e non come una rete che manca.
    """
    who = _author(request)
    if not who:
        raise HTTPException(
            status_code=403,
            detail="Questo nodo non chiede una firma (auth in modo dev), quindi "
                   "non sa a nome di chi entreresti. Nella stanza quello che si "
                   "scrive porta il nome di chi scrive: senza un nome, non si "
                   "entra.")
    try:
        dove = (handoff.parse(body.link) if body.link.strip()
                else {"server": body.server.strip().rstrip("/") or _node_server(),
                      "room": body.room.strip()})
    except handoff.HandoffError as storto:
        raise HTTPException(status_code=400, detail=str(storto)) from None
    if not dove.get("server") or not dove.get("room"):
        raise HTTPException(
            status_code=400,
            detail="serve un link di consegna, oppure un server e una stanza.")
    scope = _scope_of(who, _bearer(request), dove["server"], dove["room"])
    stato = _room_view(scope, enter=True, sit=True)
    if not stato["reachable"]:
        raise HTTPException(
            status_code=502,
            detail=f"La stanza «{dove['room']}» non ha risposto: "
                   f"{stato.get('unreachable')}.")
    if not stato["member"]:
        raise HTTPException(status_code=403, detail=stato["refused"])
    stato["ok"] = True
    stato["message"] = (
        f"Scrivo nella stanza «{dove['room']}» su {dove['server']}, a nome tuo."
        if stato["can_write"] else
        f"Entri nella stanza «{dove['room']}» per leggere: il tuo ruolo è "
        f"{stato['role'] or 'sconosciuto'}.")
    return stato


@v1.delete("/room", tags=["room"])
def unpoint(request: Request) -> Dict[str, Any]:
    """Torna al posto del nodo — la sua stanza, o il container locale.

    Non c'è niente da spostare sul nodo: il posto lo tiene il browser, e
    tornare indietro è smettere di mandarlo. La rotta resta per dire DOVE si
    torna, e per chiudere le sessioni di chi chiama nelle stanze che lascia.
    Il lavoro non si perde: la coda di quella stanza è su disco, ed è sua.
    """
    who = _author(request)
    lasciate = 0
    for writer in SCRIVANI.mine(who or ""):
        if (writer.base_url, writer.room_id) != (getattr(WRITER, "base_url", None),
                                                 getattr(WRITER, "room_id", None)):
            writer.session.close()
            lasciate += 1
    stato = _room_view(_scope_of(who, _bearer(request), "", ""), enter=False)
    stato["ok"] = True
    stato["message"] = (
        (f"Torno alla stanza del nodo, «{stato['room']}»." if stato["room"]
         else "Torno a scrivere nel container locale di questo nodo.")
        + (f" Restano {sum(q['pending'] for q in stato['queues'])} operazioni "
           f"in coda: ripartono quando torni nella loro stanza."
           if stato["queues"] else ""))
    return stato


#: QUANTO VALE UNA DICHIARAZIONE «SEDUTO», in secondi, se nessuno la rinnova.
#: La pagina la rinnova a un terzo di questo (`refresh_every` nella risposta, e
#: non un numero scritto nella pagina). Novanta perché un browser rallenta i
#: timer di una scheda nascosta fino a uno al minuto — e chi lavora in EMStudio
#: accanto è ancora seduto — mentre una pagina chiusa senza salutare deve
#: uscire dal roster entro un minuto e mezzo, non venti.
SEAT_LEASE = float(stratifield("SEAT_LEASE") or 90)


class SeatAsk(BaseModel):
    """Come chi chiama sta nella stanza: `seated` o `bursts`."""

    mode: str = Field(default=BURSTS, description="seated | bursts")


def _seat_answer(scope: Scope, writer: RoomWriter) -> Dict[str, Any]:
    stato = writer.seat_state()
    stato.update(ok=True, room=scope.room, lease_seconds=SEAT_LEASE,
                 refresh_every=round(SEAT_LEASE / 3, 1))
    return stato


@v1.post("/room/seat", tags=["room"])
def declare_seat(request: Request, body: SeatAsk = Body(...)) -> Dict[str, Any]:
    """«Sono seduto a questo computer», oppure «consegno e me ne vado».

    **Una dichiarazione, mai un'euristica.** La pagina la manda solo quando
    chi la usa ha acceso l'interruttore, e la rinnova finché resta aperta: il
    posto dura quanto la dichiarazione (`SEAT_LEASE`), non quanto la rete regge.
    Prendere il posto può fallire — la stanza è giù — e non è un errore di
    questa rotta: la dichiarazione resta, e il nodo rientra quando può, finché
    vale.
    """
    mode = (body.mode or "").strip().lower()
    if mode not in (SEATED, BURSTS):
        raise HTTPException(status_code=400,
                            detail="mode è «seated» oppure «bursts».")
    scope = _scope(request)
    writer = scope.writer
    if not isinstance(writer, RoomWriter):
        return {"ok": True, "mode": BURSTS, "seated": False, "room": None,
                "message": "Questo nodo scrive nel container locale: non c'è "
                           "nessuna stanza in cui sedersi."}
    if mode == BURSTS:
        writer.declare_bursts()
        return _seat_answer(scope, writer)
    writer.declare_seated(SEAT_LEASE)
    try:
        writer._seated(write=False)
    except RoomRefused as chiusa:
        writer.declare_bursts()
        raise _refused(chiusa) from None
    except Exception:             # noqa: BLE001 — il sorvegliante rientrerà
        pass
    return _seat_answer(scope, writer)


@v1.delete("/room/seat", tags=["room"])
def leave_seat(request: Request) -> Dict[str, Any]:
    """Mi alzo: la pagina si chiude, o si spegne l'interruttore. Il socket si
    chiude adesso e la riga esce dal roster degli altri."""
    scope = _scope(request)
    writer = scope.writer
    if not isinstance(writer, RoomWriter):
        return {"ok": True, "mode": BURSTS, "seated": False, "room": None}
    writer.declare_bursts()
    return _seat_answer(scope, writer)


@v1.get("/room/who", tags=["room"])
def who_is_in_the_room(request: Request, since: str = "") -> Dict[str, Any]:
    """Chi c'è nella stanza di chi chiama — `GET /v1/rooms/{room}/who` della
    stanza, chiesto con la sua firma e ridato com'è.

    **Una lettura, non una presenza**: passa dalla porta REST e non apre il
    socket, quindi chiedere chi c'è non mette chi chiede fra quelli che ci
    sono. Le liste (`seated`, `wrote_recently`, `left`) non si fondono qui: le
    tiene separate il server, e la pagina le disegna separate.
    """
    scope = _scope(request)
    writer = scope.writer
    if not isinstance(writer, RoomWriter):
        return {"room": None, "seated": [], "wrote_recently": [], "left": [],
                "beat": {}, "counts": {}}
    try:
        detto = writer.who_is_here(since=since)
    except AccessRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as lontana:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"La stanza non ha risposto: {type(lontana).__name__}") from None
    detto["room"] = scope.room
    return detto


@v1.post("/room/deliver", tags=["room"])
def deliver_now(request: Request) -> Dict[str, Any]:
    """«Consegna ora»: la coda di CHI CHIAMA per la sua stanza, adesso.

    Col token di questa richiesta — quello rinnovato dal browser — e non con
    quello con cui la coda era stata scritta: un'operazione in coda non porta
    l'autore, lo mette la stanza da chi consegna, ed è la stessa persona. Se la
    stanza le ha tolto il ruolo nel frattempo, **la coda resta sul nodo** e la
    risposta lo dice (`refused`), invece di sembrare consegnata o persa.
    """
    scope = _scope(request)
    writer = scope.writer
    if not isinstance(writer, RoomWriter):
        return {"ok": True, "delivered": 0, "left": 0, "refused": False,
                "message": "Questo nodo scrive nel container locale: non c'è "
                           "niente da consegnare."}
    try:
        esito = writer.deliver_pending()
    except AccessRefused as chiusa:
        rimaste = len(writer.bridge) if writer.bridge is not None else 0
        return {"ok": False, "delivered": 0, "left": rimaste, "refused": True,
                "room": scope.room,
                "message": (f"La stanza «{scope.room}» ha rifiutato la tua coda: "
                            f"{chiusa}. Le {rimaste} operazioni restano su "
                            f"questo nodo, non sono perse.")}
    return {"ok": not esito["left"], **esito, "refused": False,
            "room": scope.room,
            "message": (f"Consegnate {esito['delivered']}: la stanza le ha."
                        if not esito["left"] else
                        f"Consegnate {esito['delivered']}, ne restano "
                        f"{esito['left']} ({esito['stopped'] or 'la stanza non risponde'}).")}


# ── LA MENSOLA DEI TIMBRI (1 dicembre 2026, decisione di E.D.) ──────────────
#
# Fino a stamattina un timbro in conflitto o rifiutato si vedeva solo aprendo
# `<dispensa>/stamps/` sul disco. Qui la mensola si LEGGE (`GET /v1/stamps`,
# protetta dalla firma come ogni rotta di `v1`), e i due gesti di un conflitto
# — «riprova», «lascia com'è» — passano dalle funzioni della dispensa
# (`Timbri.retry`, `Timbri.leave`). «Consegna ora» per uno che aspetta è la
# rotta di sempre (`POST /v1/room/deliver`), che lega i timbri per primi.
#
# NESSUN GESTO SOVRASCRIVE: né il timbro di qui (il file non si tocca), né
# quello del nodo (si rimanda lo stesso, e il nodo dice di nuovo 409 finché
# ha il suo). Un timbro è una dichiarazione datata.

def _shelf() -> Any:
    return getattr(LARDER, "timbri", None) if LARDER is not None else None


def _signed_here(entry: Dict[str, Any]) -> bool:
    """La persona di questa voce ha uno scrivano su questo nodo, per quel
    server e quella stanza? Senza, nessun altro token può legare il suo
    timbro."""
    server = str(entry.get("server") or "").rstrip("/")
    for writer in [*SCRIVANI.everyone(), WRITER]:
        if (str(getattr(writer, "base_url", "") or "").rstrip("/") == server
                and getattr(writer, "room_id", None) == entry.get("room")
                and (getattr(writer, "who", None) or "") == (entry.get("who") or "")):
            return True
    return False


@v1.get("/stamps", tags=["room"])
def stamps_shelf(request: Request) -> Dict[str, Any]:
    """La mensola dei timbri di questo nodo, per stato. Sola lettura."""
    scope = _scope(request)
    shelf = _shelf()
    if shelf is None:
        return {"available": False, "counts": {}, "rows": [], "who": scope.who}
    rows = shelf.shelf(bytes_waiting=LARDER.waiting(), signed_here=_signed_here)
    counts: Dict[str, int] = {}
    for row in rows:
        counts[row.get("state") or "?"] = counts.get(row.get("state") or "?", 0) + 1
    return {"available": True, "counts": counts, "rows": rows,
            "why": shelf.last_refusal, "who": scope.who}


def _shelf_act(request: Request, ref: str, act: str) -> Dict[str, Any]:
    scope = _scope(request)
    shelf = _shelf()
    if shelf is None:
        raise HTTPException(status_code=404,
                            detail="Questo nodo non ha una dispensa: non ci sono timbri.")
    ref = ref if ref.startswith("sha256:") else f"sha256:{ref}"
    try:
        entry = (shelf.retry(ref) if act == "retry"
                 else shelf.leave(ref, scope.who))
    except LookupError as missing:
        raise HTTPException(status_code=404, detail=str(missing)) from None
    except ValueError as wrong:
        raise HTTPException(status_code=409, detail=str(wrong)) from None
    bound = None
    if act == "retry" and isinstance(scope.writer, RoomWriter):
        # SUBITO, con lo scrivano di chi ha chiesto: lega solo i SUOI timbri
        # (la regola di stamattina); quelli di un altro aspettano il suo.
        bound = scope.writer.bind_stamps()
        entry = shelf.where(ref) or {"ref": ref, "state": "bound"}
    return {"ok": True, "entry": entry, "bound": bound}


@v1.post("/stamps/{ref}/retry", tags=["room"])
def stamps_retry(request: Request, ref: str) -> Dict[str, Any]:
    """«Riprova» un conflitto: lo STESSO timbro torna a bussare al nodo."""
    return _shelf_act(request, ref, "retry")


@v1.post("/stamps/{ref}/leave", tags=["room"])
def stamps_leave(request: Request, ref: str) -> Dict[str, Any]:
    """«Lascia com'è»: visto, e niente cambia — si ricorda chi e quando."""
    return _shelf_act(request, ref, "leave")


class Detto(BaseModel):
    """Una frase, e basta. Non c'è dove scrivere un autore.

    L'identità la mette il relay dal token — `writer.py` non manda mai un
    `author` e il relay lo butterebbe comunque — quindi questo modello non offre
    la casella. Un campo che non esiste è più forte di un campo ignorato.
    """

    said: str = ""


@v1.post("/room/chat", tags=["room"])
def say_to_the_room(request: Request, body: Detto = Body(...)) -> Dict[str, Any]:
    """Dì una frase alla stanza.

    **Niente di nuovo sul filo**: una frase è un nodo, e lo scrivano sa già
    mandare un nodo. Il che porta in dote la cosa che serve di più in trincea —
    **la coda di quando non c'è rete**: se la stanza non risponde, il nodo
    finisce nel contenitore locale e parte al ritorno, esattamente come una
    fotografia. Una frase detta in un fosso senza campo non si perde.

    L'istante è di chi parla (`writer.apply` timbra col proprio clock), perché
    una frase detta alle dieci e sincronizzata alle diciotto porta le dieci.
    """
    #: SENZA UN NOME NON SI DICE NIENTE. Una riga di conversazione senza autore
    #: è peggio di una riga in meno — in una discussione «chi l'ha detto» è
    #: metà di quello che si legge.
    scope = _scope(request)
    if not scope.who:
        raise HTTPException(
            status_code=403,
            detail="Questo nodo non chiede una firma (auth in modo dev), quindi "
                   "una frase detta da qui non porterebbe il nome di nessuno. "
                   "In una conversazione «chi l'ha detto» è metà di quello che "
                   "si legge.")
    testo = body.said.strip()
    if not testo:
        raise HTTPException(status_code=400, detail="non hai detto niente.")
    #: l'id da CHI PARLA e QUANDO, non da un contatore: due nodi di campo che
    #: parlano insieme non si sovrascrivono a vicenda
    node_id = stable_id("chat", scope.who, testo, str(time.time()))
    try:
        scope.writer.apply(GraphDelta(
            nodes=[conversazione.message_node(testo, node_id=node_id)]))
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    return {"ok": True, "id": node_id, "said": testo,
            "writes_to": writer_describe(scope.writer), "room": scope.room,
            "message": "Detto."}


@v1.get("/room/chat", tags=["room"])
def read_the_room(request: Request) -> Dict[str, Any]:
    """Rileggi cosa ci si è detti — dalla stanza, che è l'unica che lo sa.

    Non c'è una copia locale della conversazione, e la mancanza è dichiarata:
    una copia sarebbe un secondo database, e questo nodo ne ha già uno (il
    contenitore) che esiste per un'altra ragione. Senza rete si può **dire** e
    non si può **rileggere**, che è la metà onesta di quello che si può
    promettere.
    """
    scope = _scope(request)
    if not (getattr(scope.writer, "base_url", None)
            and getattr(scope.writer, "room_id", None)):
        raise HTTPException(
            status_code=409,
            detail="questo nodo scrive nel contenitore locale: non c'è una "
                   "stanza in cui si stia parlando.")
    #: LA DOMANDA LA FA CHI PARLA GIÀ CON LA STANZA — lo scrivano di questa
    #: persona, col suo token (`test_one_write_path`: niente `urlopen` qui).
    try:
        letto = scope.writer.conversation()
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(
            status_code=502,
            detail=f"La stanza «{scope.room}» non ha risposto: {chiusa}") from None
    letto["room"] = scope.room
    return letto


@v1.get("/room/units", tags=["room"])
def room_units(request: Request) -> Dict[str, Any]:
    """LE SCHEDE DI QUESTA STANZA — cioè le unità che ci sono già.

    Chi arriva dal link del server ha già scelto una stanza: sta continuando un
    lavoro, non ne comincia uno, e la prima cosa che deve trovare è **cosa
    c'è**. Risponde anche quando il nodo scrive nel contenitore locale, con la
    stessa forma; `where` dice quale dei due sta parlando. Un viewer legge
    (la sua sessione si siede per leggere); chi non è membro riceve la frase
    della stanza, 403.
    """
    scope = _scope(request)
    try:
        elenco = scope.writer.units()
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(
            status_code=502,
            detail=f"Non riesco a leggere le unità: {chiusa}") from None
    from .unita import REFINE_UNDER_WORDS, unit_types
    labels = {t["class"]: t["label"] for t in unit_types()["others"]}
    return {"units": elenco, "total": len(elenco), "room": scope.room,
            "where": writer_describe(scope.writer),
            # i nodi di tipo unità che il nome dice essere altro (documenti,
            # estrattori, proprietà, continuità importati come US): FUORI
            # dall'elenco, e contati, perché l'elenco lo dica una volta
            "left_out": [{"class": k, "label": labels.get(k) or k, "count": n}
                         for k, n in sorted((getattr(elenco, "left_out", {})
                                             or {}).items())],
            # la soglia di «da rifinire alla scrivania», UNA costante
            "refine_under_words": REFINE_UNDER_WORDS}


@v1.get("/room/places", tags=["room"])
def room_places(request: Request) -> Dict[str, Any]:
    """I LUOGHI DELLO SCAVO in albero (14 novembre, la sezione «Scavo» della
    scrivania): sito, aree, saggi, settori — i `LocationNodeGroup` — con il
    genitore e quante unità vi stanno. Una lettura (`app/unita.py`)."""
    from .unita import places_tree
    scope = _scope(request)
    try:
        section = scope.writer.section()
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(
            status_code=502,
            detail=f"Non riesco a leggere la stanza: {chiusa}") from None
    from .luoghi import levels
    # CREARE UN LUOGO (25 dicembre 2026, `create_place`): chi può scrivere
    # nella stanza. Un ruolo che non scrive (`can_write` falso) lo sa prima di
    # compilare; non saperlo (None) non chiude: decide la stanza alla scrittura.
    can = getattr(scope.writer, "can_write", None) if isinstance(scope.writer, RoomWriter) else True
    return {"places": places_tree(section), "room": scope.room,
            "levels": levels(), "can_create": can is not False}


class PlaceIn(BaseModel):
    """«Nuova area» (25 dicembre 2026): il nome come è scritto, il livello
    (`em-place-level`), il luogo padre (il suo id; vuoto solo per il sito)."""

    name: str
    level: str
    parent: str = ""


@v1.post("/room/places", response_model=Answer, tags=["room"])
def room_places_create(request: Request, body: PlaceIn = Body(...)) -> Answer:
    """Un luogo nuovo nello scavo: `tools.create_place`, operazioni firmate
    della stanza (`app/luoghi.py`). Un grafo per sito: un secondo sito, o un
    luogo senza padre che non sia il sito, si rifiutano con la frase."""
    scope = _scope(request)
    prima = (_refusals(scope), _queued(scope))
    slots = {"name": body.name, "level": body.level, "parent": body.parent}
    result: ToolResult = invoke(scope.registry.get("create_place"), slots,
                                scope.who, registry=scope.registry)
    return Answer(ok=result.ok, tool="create_place", slots=slots, data=result.data,
                  **_told(result, scope, prima))


@v1.get("/room/choices", tags=["room"])
def room_choices(request: Request) -> Dict[str, Any]:
    """FRA CHE COSA SI SCEGLIE in questa stanza: periodi, attività, foto.

    È ciò che i widget di una scheda offrono (22 ottobre), letto dal grafo e non
    da un elenco di questa pagina. Una lettura sola; scrivere resta di
    `POST /v1/scheda`.
    """
    scope = _scope(request)
    try:
        scelte = scope.writer.choices()
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(
            status_code=502,
            detail=f"Non riesco a leggere la stanza: {chiusa}") from None
    # «RITIRA» SI OFFRE A CHI PUÒ (23 dicembre 2026): chi l'ha mandata, o chi
    # ha il ruolo nella stanza. Il ruolo è quello che la sessione sa già
    # (`writer.role`): questa lettura passa a ogni ridisegno, e non chiede la
    # porta REST per una scritta. Decide comunque `POST /v1/photo/retract`.
    tutti = (not isinstance(scope.writer, RoomWriter)
             or scope.writer.role in RETRACT_ROLES)
    return {**mark_retractable(scelte, who=scope.who, anyone=tutti), "room": scope.room}


def mark_retractable(scelte: Dict[str, Any], *, who: Optional[str],
                     anyone: bool) -> Dict[str, Any]:
    """`can_retract` su ogni foto e ogni modello delle scelte, e sul modello
    della riga di una serie: chi l'ha mandata (la foto) o chi ha chiesto la
    ricostruzione (il modello, `by`), o chi ha il ruolo (`anyone`). Decidono
    comunque `POST /v1/photo/retract` e `POST /v1/model/retract`."""
    def mine(by: Any) -> bool:
        return bool(anyone or (by and who and by == who))
    for foto in scelte.get("photos") or []:
        foto["can_retract"] = mine(foto.get("by"))
    modelli = {}
    for modello in scelte.get("models") or []:
        modello["can_retract"] = mine(modello.get("by"))
        modelli[modello.get("id")] = modello
    for riga in scelte.get("series") or []:
        m = riga.get("model")
        if isinstance(m, dict):
            m["can_retract"] = bool((modelli.get(m.get("id")) or {}).get("can_retract")
                                    or anyone)
    return scelte


@v1.get("/room/map", tags=["room"])
def room_map(request: Request) -> Dict[str, Any]:
    """LA MAPPA DELLA STANZA (12 novembre): i luoghi — sito, aree, saggi — e i
    tagli con la loro impronta, LETTI dal grafo (`app/mappa.py`), più le basi
    che il nodo sa servire. Niente US positive: la loro geometria è il proxy.

    Una lettura sola, come `/room/units`; la pagina la tiene sul dispositivo,
    così senza rete la mappa delle impronte c'è."""
    from .mappa import imagery
    scope = _scope(request)
    try:
        letto = scope.writer.mappa()
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    except Exception as chiusa:        # noqa: BLE001 — rete o porta chiusa
        raise HTTPException(
            status_code=502,
            detail=f"Non riesco a leggere la stanza: {chiusa}") from None
    return {**letto, "room": scope.room, "server": scope.server,
            "bases": imagery(), "where": writer_describe(scope.writer)}


@v1.get("/room/map/pyarchinit/{node_id}", tags=["room"])
def room_map_pyarchinit(node_id: str, request: Request) -> Response:
    """«APRI IN PYARCHINIT»: PyArchInit non ha (misurato il 12 novembre) un
    modo di essere aperto dall'esterno, quindi il pulsante dà la cosa più utile
    che c'è — un file di scambio con gli identificativi del luogo o
    dell'unità, il link della stanza e il filtro della scheda di PyArchInit.
    La proposta di contratto per Enzo è nel referto della notte."""
    from .mappa import pyarchinit_exchange
    scope = _scope(request)
    try:
        doc = scope.writer.document()
        body = pyarchinit_exchange(doc, node_id, server=scope.server or "",
                                   room=scope.room or "")
    except KeyError:
        raise HTTPException(status_code=404,
                            detail=f"Nella stanza non c'è il nodo «{node_id}».") from None
    except RoomRefused as chiusa:
        raise _refused(chiusa) from None
    name = "".join(c if c.isalnum() or c in "-_." else "_"
                   for c in str((body.get("node") or {}).get("name") or node_id))
    return Response(
        content=json.dumps(body, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition":
                 f'attachment; filename="pyarchinit-open-{name}.json"'})


@public.get("/v1/bases", tags=["map"])
def map_bases() -> Dict[str, Any]:
    """Il catalogo delle basi (immagini) che il ponte serve: lo stesso di
    EMStudio, con la licenza e il flag `offline` di ciascuna fonte."""
    from .mappa import catalogue, imagery
    return {"sources": imagery(), "default": catalogue().get("default_imagery")}


@public.get("/v1/tiles/{source}/{z}/{x}/{y}", tags=["map"])
def map_tile(source: str, z: int, x: int, y: str) -> Response:
    """IL PONTE DEI TASSELLI: un tassello per richiesta, dalla cache su disco
    del nodo o dalla fonte (User-Agent dichiarato, intestazioni di cache
    rispettate). Nessun prefetch, per nessuna fonte — per OSM la policy lo
    vieta. Pubblico come lo è la fonte: un `<img>` non porta una firma, e un
    tassello del mondo non è un dato della stanza."""
    from .mappa import TileRefused, tile
    y_num = y.split(".", 1)[0]
    if not y_num.isdigit():
        raise HTTPException(status_code=404, detail="non è un tassello")
    try:
        body, headers = tile(source, z, x, int(y_num), version=__version__)
    except TileRefused as no:
        raise HTTPException(status_code=no.status, detail=str(no)) from None
    return Response(content=body, media_type=headers.pop("Content-Type", None),
                    headers=headers)


# ── the device ────────────────────────────────────────────────────────────────

@public.get("/", response_class=HTMLResponse, tags=["device"])
def device(request: Request) -> Any:
    """The field client, served by the node itself (design note §6).

    A PWA rather than a native app: ATRIUM is already a web app, the ecosystem
    is web-first, and one codebase reaches phones and tablets on both platforms
    with camera, microphone and GPS through the browser. The heavy AI stays on
    the node; the device stays thin.
    """
    page = _WEB / "index.html"
    if not page.is_file():
        return HTMLResponse("<h1>StratiField</h1>"
                            "<p>Il client di campo non è installato su questo "
                            "nodo.</p>", status_code=200)
    return _revalidated(request, page.read_bytes(), "text/html")


# ── MAI UN FILE VECCHIO (2026-10-24) ─────────────────────────────────────────
#
# Il nome della cache del worker cambia col digest, ma `install` la riempie
# passando dalla CACHE HTTP del browser: senza istruzioni, il browser può tenersi
# un `shell.css` di ieri per euristica (misurato sulla :8024 il 22 ottobre) e
# metterlo DENTRO la cache nuova, che ha il nome giusto e il contenuto sbagliato.
#
# Due argini, uno per parte. Il worker scarica con `cache: "reload"` (web/sw.js);
# il nodo serve la shell con `Cache-Control: no-cache` e un ETag di CONTENUTO, e
# risponde 304 a chi ha già quei byte. `no-cache` non vuol dire «non tenere»: vuol
# dire «chiedi prima di usare». La domanda costa un 304 senza corpo, la risposta
# è sempre il file sul disco.
#
# L'ETag è un digest dei byte e non mtime+dimensione (quello di `FileResponse`):
# un file riscritto uguale non costa uno scaricamento, uno cambiato della stessa
# lunghezza nello stesso secondo non passa per vecchio.
_REVALIDATE = "no-cache"

#: La directory della shell, UNA per le tre rotte che la servono (`/`, `/sw.js`,
#: il jolly): un nome solo, così un test la può puntare su una copia e cambiare
#: un file «sul disco» senza toccare `web/`.
_WEB = pathlib.Path(__file__).resolve().parent.parent / "web"


def _etag_of(body: bytes) -> str:
    import hashlib
    return '"' + hashlib.sha256(body).hexdigest()[:32] + '"'


def _revalidated(request: Request, body: bytes, media_type: str) -> Response:
    """`body` con ETag di contenuto e `no-cache`, o un 304 se chi chiede lo ha."""
    etag = _etag_of(body)
    headers = {"ETag": etag, "Cache-Control": _REVALIDATE}
    asked = request.headers.get("if-none-match", "")
    if etag in {tag.strip().removeprefix("W/") for tag in asked.split(",")}:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type=media_type, headers=headers)


#: What never goes in the precache, whatever is on disk. Two kinds of thing:
#: the worker itself (the browser fetches it outside the cache, and caching it
#: is how a worker becomes impossible to update) and anything that is not part
#: of the shell.
_NOT_SHELL = {"sw.js"}
_SHELL_SUFFIXES = {".html", ".css", ".js", ".mjs", ".woff2", ".woff", ".svg",
                   ".png", ".webmanifest", ".json"}


def _shell_files(web: pathlib.Path) -> List[str]:
    """Everything under `web/` the device needs to open with no signal.

    GENERATED, and the prompt's §4 asks for exactly this: *«se dividi, la cache
    list si genera, non si scrive a mano»*. A file present is a file cached —
    so splitting the front-end into modules cannot leave one of them out of the
    cache, which is the failure that only shows up in a trench.

    `"./"` first, because the shell is the page and the page is served at the
    app's root rather than as `index.html`.
    """
    found = ["./"]
    for path in sorted(web.rglob("*")):
        if not path.is_file() or path.name in _NOT_SHELL:
            continue
        if path.suffix.lower() not in _SHELL_SUFFIXES:
            continue
        relative = path.relative_to(web).as_posix()
        if relative == "index.html":
            continue                       # already there as "./"
        found.append(f"./{relative}")
    return found


@public.get("/sw.js", tags=["device"])
def service_worker(request: Request) -> Any:
    """The service worker, with its precache list and cache name SUBSTITUTED.

    Two things are filled in, and both are things a person forgets:

    * **the file list**, from what is on disk (`_shell_files`);
    * **the cache name**, from a digest of those files' bytes. A hand-bumped
      version is a step somebody skips, and skipping it leaves a device serving
      yesterday's page from cache with no way to notice — an offline bug that
      looks like it works.

    Served as text rather than `FileResponse` because it is now rendered. The
    file on disk stays a valid worker on its own (the placeholders have literal
    fallbacks), so it can still be read and reasoned about without a server.
    """
    import hashlib
    import json as _json

    web = _WEB
    worker = web / "sw.js"
    if not worker.is_file():
        raise HTTPException(status_code=404, detail="no service worker")

    files = _shell_files(web)
    digest = hashlib.sha256()
    for relative in files:
        candidate = web / relative.removeprefix("./")
        if candidate.is_file():
            digest.update(candidate.read_bytes())
        else:
            digest.update(relative.encode("utf-8"))
    source = worker.read_text(encoding="utf-8")
    source = source.replace("__SHELL_FILES__", _json.dumps(files))
    source = source.replace("__SHELL_VERSION__", digest.hexdigest()[:12])
    # Il worker si rivalida come il resto: il browser lo ricontrolla da sé a
    # ogni navigazione (è la regola dei worker), e un 304 lì costa zero byte.
    return _revalidated(request, source.encode("utf-8"),
                        "application/javascript")


@public.get("/{shell_file:path}", tags=["device"], include_in_schema=False)
def shell_file(shell_file: str, request: Request) -> Any:
    """Any file of the shell, from `web/`.

    ONE DIRECTORY, ONE SOURCE. `_shell_files` decides what the service worker
    precaches; this decides what the node serves, and they read the same
    directory with the same suffix allowlist. Two lists would be two answers,
    and the failure mode is precisely the one §3 is about: a file that is
    cached and not served, or served and not cached, and neither shows up until
    somebody is in a trench.

    Registered LAST among the public routes so `/`, `/health` and `/v1/...`
    match first — a catch-all declared earlier would swallow them.

    The suffix allowlist is what keeps this from being a directory browser: a
    `.py` or a `.md` next to the page is not the shell, and the resolved path is
    checked to be INSIDE `web/` so `..` cannot walk out of it.
    """
    web = _WEB
    candidate = (web / shell_file).resolve()
    try:
        candidate.relative_to(web.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="not part of the shell")
    if (not candidate.is_file()
            or candidate.name in _NOT_SHELL
            or candidate.suffix.lower() not in _SHELL_SUFFIXES):
        raise HTTPException(status_code=404, detail="not part of the shell")
    kind = {".css": "text/css", ".js": "application/javascript",
            ".mjs": "application/javascript", ".html": "text/html",
            ".svg": "image/svg+xml", ".json": "application/json",
            ".webmanifest": "application/manifest+json"}.get(
                candidate.suffix.lower(), "application/octet-stream")
    return _revalidated(request, candidate.read_bytes(), kind)


# The BRAND, served beside the page that asks for it. Static files, no route of
# their own: they are the vendored copy from `stratigraph-brand/` (see
# `sync-brand.sh`), and the service worker precaches them so the assistant opens
# looking like itself on a device that has never had signal.
#
# Mounted rather than listed one by one because the set is data, not code:
# adding a font weight to the brand should not mean editing this file.
_BRAND = pathlib.Path(__file__).resolve().parent.parent / "web" / "brand"
if _BRAND.is_dir():
    from fastapi.staticfiles import StaticFiles

    class _BrandFiles(StaticFiles):
        """`StaticFiles` fa già ETag e 304; manca solo l'ordine di chiedere
        prima di usare, che è la metà che conta (vedi `_REVALIDATE`)."""

        def file_response(self, *args: Any, **kwargs: Any) -> Response:
            answer = super().file_response(*args, **kwargs)
            answer.headers["Cache-Control"] = _REVALIDATE
            return answer

    app.mount("/brand", _BrandFiles(directory=str(_BRAND)), name="brand")

# L'ORDINE CONTA, ED È QUESTO PER UNA RAGIONE MISURATA.
#
# `public` finisce con la rotta jolly della conchiglia (`/{shell_file:path}`), e
# FastAPI prova le rotte nell'ordine in cui sono registrate. Con `public` per
# primo, **ogni GET sotto `/v1/` che vive su questo router veniva raccolto dal
# jolly** e rispondeva `404 not part of the shell` senza mai arrivare al suo
# gestore: misurato il 2 ottobre su `GET /v1/room`, che esisteva e non si
# raggiungeva. Le altre `/v1/...` in GET non se n'erano accorte perché stanno
# tutte su `public`, dichiarate PRIMA del jolly.
#
# I due router non condividono nessun percorso, quindi invertirli non cambia
# niente per nessuno tranne che il jolly resta l'ultimo — che è l'unica cosa che
# un jolly deve essere. `test_la_conchiglia_non_mangia_le_rotte_di_v1` lo tiene.
app.include_router(v1)
app.include_router(public)
