"""API du SaaS d'accueil téléphonique : webhooks Twilio multi-tenant, flux média, admin.

Un seul chemin d'appel : Twilio Media Streams → Pipecat (Deepgram, LLM via OpenRouter,
voix Voxtral de Mistral). La boucle Gather/Say et les moteurs locaux (Pocket
TTS, Kyutai en PyTorch) ont été retirés le 18/09/2026 : deux chemins, c'était deux
produits à tester, et le second n'était plus ni journalisé ni compté au forfait. Le code
reste lisible au tag `archive/moteurs-locaux`.
"""
import asyncio
import json
import mimetypes
import os
from contextlib import asynccontextmanager
from typing import Optional
from xml.sax.saxutils import escape  # nosemgrep: use-defused-xml — échappe le TwiML qu'on écrit, ne lit aucun XML

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import RedirectResponse, Response
from loguru import logger

from . import (calls, db, demos, en_cours, erreurs, llm, messages, metriques, notifications, rappel, renvoi,
               supervision, taches, telegram, tenants, tournee, twilio_signature, users)
from .voice import live


@asynccontextmanager
async def _cycle_de_vie(_app: FastAPI):
    """Démarrage puis arrêt, dans cet ordre et à un seul endroit.

    Remplace les quatre `@app.on_event` (dépréciés par FastAPI) : l'ordre y dépendait de
    l'ordre de déclaration dans le fichier, et rien ne garantissait que l'arrêt suive
    un démarrage qui aurait échoué à mi-chemin. Ici `finally` arrête les tâches de fond
    dans tous les cas."""
    # Cette version reprend les appels que la précédente laissait au restaurant pendant
    # qu'elle se vidait (ASSISTANTE-159).
    renvoi.fin_de_vidange()
    erreurs.initialiser()
    await _partager_le_modele_de_fin_de_tour()
    await _precharger_le_cerveau()
    await _prerender_greetings()
    await _demarrer_taches_de_fond()
    try:
        yield
    finally:
        await _arreter_taches_de_fond()


# Swagger (`/docs`), ReDoc (`/redoc`) et le schéma `/openapi.json` dressent la carte
# complète de l'API — au 05/12/2026, 80 routes, dont la structure multi-établissement
# (`/admin/tenants/{tenant_id}/…`) et les webhooks Twilio. Les routes restent protégées,
# mais ce plan offert fait gagner du temps à qui scanne (audit sécurité du 05/12/2026).
# Fermés par défaut, comme `/metrics` et `/supervision` : pas de réglage = pas de route.
# Les rouvrir (dev local, préproduction) demande EXPOSER_DOCS_API=1.
_exposer_docs = os.getenv("EXPOSER_DOCS_API", "").strip().lower() in ("1", "true")
app = FastAPI(
    title="Voice Assistant SaaS",
    lifespan=_cycle_de_vie,
    docs_url="/docs" if _exposer_docs else None,
    redoc_url="/redoc" if _exposer_docs else None,
    openapi_url="/openapi.json" if _exposer_docs else None,
)

db.init_db()
tenants.seed_demo_tenant()
users.seed_superadmin()

# --- Plateforme admin (dashboard Jinja2 + htmx) -------------------------------
# L'auth est portée par les DÉPENDANCES des routers admin (voir app/admin/) : les
# webhooks Twilio et /ws/voice ne traversent aucune logique d'auth. Le
# SessionMiddleware est global mais inerte hors admin (cookie posé seulement si la
# session est modifiée).
from starlette.middleware.sessions import SessionMiddleware
from fastapi.staticfiles import StaticFiles

from . import admin as admin_pkg

_session_secret = os.getenv("SESSION_SECRET", "")
if not _session_secret:
    import secrets as _secrets

    _session_secret = _secrets.token_hex(32)
    logger.warning("[admin] SESSION_SECRET absent : secret aléatoire (sessions perdues au "
                   "redémarrage).")
app.add_middleware(
    SessionMiddleware,
    secret_key=_session_secret,
    same_site="lax",
    https_only=os.getenv("SESSION_SECURE", "").lower() in ("1", "true"),
)
# Python ne connaît pas `.woff2` dans cette image : les deux polices partaient en
# `application/octet-stream` (recette du 05/10/2026). Les navigateurs les chargeaient quand
# même ; avec `X-Content-Type-Options: nosniff`, autant dire ce qu'elles sont.
mimetypes.add_type("font/woff2", ".woff2")
app.mount("/admin/static", StaticFiles(directory=str(admin_pkg.STATIC_DIR)), name="admin_static")


@app.get("/admin", include_in_schema=False)
def admin_sans_barre_finale():
    """Sans cette route, FastAPI redirige lui-même vers `/admin/` avec une adresse
    complète bâtie sur ce qu'il voit — du http, derrière Caddy. Relative, l'adresse garde
    le https du visiteur (recette du 05/10/2026)."""
    return RedirectResponse("/admin/", status_code=307)


app.include_router(admin_pkg.public_router)
app.include_router(admin_pkg.admin_router)

# --- Site vitrine (ASSISTANTE-119) : la page d'accueil et « Rappelez-moi » --------------
# Public, sans session ni CSRF : rien n'y est lu ni écrit au nom d'un compte.
from . import site as site_pkg

app.mount("/site/static", StaticFiles(directory=str(site_pkg.STATIC_DIR)), name="site_static")
app.include_router(site_pkg.router)


async def _partager_le_modele_de_fin_de_tour():
    """Charge le modèle smart-turn une seule fois pour tout le processus (#40).

    Sans ceci, il est relu du disque à CHAQUE appel, dans la boucle d'événements : au
    banc d'essai, huit appels simultanés produisaient huit chargements sérialisés et le
    dernier appelant attendait 6,2 s avant d'entendre l'accueil — un fichier WAV en
    cache, qui ne dépend pourtant d'aucun modèle.

    Posé au démarrage et non au premier appel : le détournement doit être en place avant
    que Pipecat ne construise son premier analyseur."""
    from .voice import modeles

    if modeles.partager_le_modele_de_fin_de_tour():
        logger.info("[voix] modèle de fin de tour : partagé entre les appels")


async def _precharger_le_cerveau():
    """Charge au démarrage ce que le premier travail confié au modèle chargeait en plein
    appel (ASSISTANTE-211) : le pipeline, et les quelque 500 modules qu'`openai` n'importe
    qu'à sa première requête. Importés dans la boucle d'événements, ils figeaient la voix :
    3,4 à 3,8 s sur les appels 306, 310 et 311, chacun le premier après un démarrage.

    Attendu avant de servir : aucun appel n'est en ligne, et un import en fond tiendrait
    encore le verrou de l'interpréteur pendant l'accueil du premier."""
    def charger():
        from .llm import get_client
        from .voice import bot  # noqa: F401 — importé pour être chargé

        get_client().chat.completions  # noqa: B018 — l'accès suffit à tout importer

    try:
        await asyncio.to_thread(charger)
    except Exception as exc:
        logger.warning(f"[voix] préchargement échoué, le premier appel attendra : {exc}")


async def _prerender_greetings():
    """Pré-rend les accueils HORS du chemin d'appel, pour que le tout premier appelant
    entende un accueil instantané."""
    from .voice import greeting as greeting_mod
    from .voice import voices

    if not voices.voxtral_disponible():
        return

    async def _prerender():
        try:
            from . import tenants

            for tenant in tenants.list_all():
                await greeting_mod.ensure_greeting_wav(tenant)
            # L'accueil du rappel (app/rappel.py), dans la voix de l'établissement de
            # démonstration : la personne rappelée décroche, Marie parle sans blanc.
            demo = rappel.etablissement() if rappel.actif() else None
            if demo is not None:
                await greeting_mod.ensure_greeting_wav(rappel.pour_la_demonstration(demo))
        except Exception as exc:
            logger.warning(f"Pré-rendu des accueils échoué (repli TTS live au 1er appel): {exc}")

    taches.lancer(_prerender(), nom="pré-rendu des accueils")
    if voices.voxtral_disponible():
        # Le catalogue des voix Mistral, relu au démarrage puis toutes les heures : une
        # voix ajoutée chez Mistral apparaît dans l'admin sans redéployer.
        taches.lancer(voices.boucle_catalogue(), nom="catalogue des voix Mistral")


async def _demarrer_taches_de_fond():
    """Deux boucles permanentes, chacune hors du chemin d'appel :

    - **relève des alertes Twilio** (#24) : hors de la sonde à dessein, c'est le seul
      contrôle qui exige un appel réseau et la sonde doit rester gratuite ;
    - **purge des données personnelles** (#22) : les durées de conservation ne valent
      rien tant que rien ne les APPLIQUE.

    Retenues par le registre `taches`, comme tout ce qui tourne en fond : une boucle
    infinie qu'on abandonne empêche la boucle d'événements de se fermer, et le processus
    — ou un TestClient — attend indéfiniment. Vécu le 23/08.
    """
    from . import rgpd

    taches.lancer(supervision.boucle_twilio(), nom="relève des alertes Twilio")
    taches.lancer(supervision.boucle_replication(), nom="relève de la réplication")
    taches.lancer(tournee.boucle(), nom="tournée quotidienne")
    taches.lancer(rgpd.boucle(), nom="purge des données personnelles")
    # Les séries de chaque établissement existent à zéro dès la première relève : une
    # série qui naît à 1 au premier secours échapperait à l'alerte (app/metriques.py).
    await db.hors_boucle(metriques.amorcer_le_parc)


async def _arreter_taches_de_fond():
    """Arrête proprement toutes les tâches de fond. Sans ça, l'arrêt du service traîne —
    et un service qui ne sait pas s'arrêter est un service qu'on finit par tuer au
    signal 9, en pleine écriture SQLite."""
    await taches.arreter_tout()


def _twiml(inner: str) -> Response:
    body = f"<Response>\n{inner}\n</Response>" if inner else "<Response></Response>"
    return Response(
        content=f'<?xml version="1.0" encoding="UTF-8"?>\n{body}',
        media_type="text/xml",
    )


def _stream_ws_url(request: Request) -> str:
    """URL WebSocket annoncée à Twilio. PUBLIC_WS_URL prime (derrière un proxy,
    l'hôte vu par l'app n'est pas forcément le domaine public).

    On retire TOUTE espace de l'URL : une URL n'en contient jamais, et une seule
    espace parasite (souvent une espace insécable \\xa0 issue d'un copier-coller
    depuis un navigateur ou un chat) suffit à empêcher Twilio de joindre le flux
    média — l'appel raccroche alors sans un mot."""
    explicit = os.getenv("PUBLIC_WS_URL")
    if explicit:
        # str.split() sans argument découpe sur toute espace Unicode, \xa0 compris ;
        # "".join(...) les supprime toutes (début, fin et milieu).
        return "".join(explicit.split())
    return f"wss://{request.url.netloc}/ws/voice"


def _stream_twiml(request: Request, to: str, call_sid: str, from_number: str = "",
                  demonstration: bool = False, rendez_vous: bool = False) -> Response:
    """Le TwiML qui branche l'appel sur le pipeline.

    `demonstration` : un rappel demandé sur le site (app/rappel.py). Le flux le saura
    par un paramètre, et l'appel n'est PAS renvoyé vers le restaurant s'il s'arrête : la
    personne rappelée n'a pas demandé à parler à la salle.
    `rendez_vous` : le gérant rappelé pendant un rendez-vous (app/demos.py). Appel sortant,
    sans renvoi non plus, mais l'assistante décroche comme son restaurant : il joue un client."""
    ws_url = _stream_ws_url(request)
    # Log explicite : si Twilio ne joint pas cette URL (mauvais tunnel ngrok, http
    # au lieu de wss...), le flux média ne se connecte jamais et l'appel raccroche.
    # Le numéro de l'appelant est tronqué : les journaux Docker n'ont pas de durée de
    # conservation, contrairement à la base (RETENTION_NUMERO_JOURS). Deux chiffres
    # suffisent à reconnaître son propre appel de test.
    appelant = f"…{from_number[-2:]}" if from_number else "masqué"
    logger.info(f"[stream] TwiML Media Stream → {ws_url}  (To={to}, From={appelant}, "
                f"CallSid={call_sid})")
    flux = (
        "    <Connect>\n"
        f'        <Stream url="{escape(ws_url)}">\n'
        f'            <Parameter name="To" value="{escape(to)}"/>\n'
        f'            <Parameter name="From" value="{escape(from_number)}"/>\n'
        f'            <Parameter name="CallSid" value="{escape(call_sid)}"/>\n'
        + ('            <Parameter name="Rappel" value="1"/>\n' if demonstration else "")
        + ('            <Parameter name="RendezVous" value="1"/>\n' if rendez_vous else "")
        + "        </Stream>\n"
        "    </Connect>\n"
    )
    if demonstration or rendez_vous:
        return _twiml(flux + "    <Hangup/>")
    return _twiml(
        flux
        # Twilio ne lit cette ligne que si le flux s'arrête SANS que l'appel soit
        # raccroché : pipeline effondré, flux injoignable, ou renvoi demandé par
        # l'assistante en panne (app/renvoi.py). Un appel qui se termine normalement
        # est raccroché avant, et n'arrive jamais ici.
        + '    <Redirect method="POST">/twilio/suite</Redirect>'
    )


def _raccrocher(texte: str) -> Response:
    """TwiML qui dit une phrase puis raccroche : le seul cas où l'application parle
    elle-même, sans le pipeline — un numéro que personne n'a configuré."""
    return _twiml(f'    <Say language="fr-FR">{escape(texte)}</Say>\n    <Hangup/>')


@app.get("/health")
async def health_check():
    """Sonde de VIE, volontairement bête et sans authentification.

    Elle répond « le processus tourne et sert du HTTP », rien de plus — c'est ce
    qu'attendent `scripts/deploy.sh` et un moniteur de disponibilité. L'état réel de
    la pile est une autre question, et elle a sa propre sonde : `/supervision`. Les
    mélanger coupleraient le déploiement à des verdicts sans rapport (une sauvegarde
    en retard n'a pas à empêcher de déployer un correctif).
    """
    return {"status": "ok", "model": llm.MODEL}


@app.get("/supervision")
async def supervision_probe(request: Request):
    """Sonde d'ÉTAT, pour un surveillant extérieur à la machine.

    Pourquoi extérieur : une supervision hébergée sur le serveur qu'elle surveille ne
    signale jamais la panne qui compte le plus — celle où le serveur ne répond plus.
    Ici, l'application se contente de dire la vérité ; c'est
    `.github/workflows/supervision.yml`, qui tourne chez GitHub, qui décide d'alerter.

    Authentifiée : la réponse décrit l'infrastructure et le trafic. Comparaison à temps
    constant, comme partout ailleurs dans ce projet. Jeton en EN-TÊTE uniquement : dans
    l'URL (`?token=`), il finirait dans les journaux de Caddy et l'historique des shells.

    Codes : **200** si tout va bien ou si la pile est dégradée mais sert les appels,
    **503** si un appelant qui téléphone maintenant n'est pas correctement servi. C'est
    ce code, et lui seul, qui déclenche une alerte.
    """
    import asyncio
    import hmac

    attendu = os.getenv("SUPERVISION_TOKEN", "").strip()
    if not attendu:
        # Pas de jeton configuré = pas de sonde ici. Répondre autre chose laisserait
        # croire qu'une supervision existe alors que rien ne la protège.
        raise HTTPException(status_code=404, detail="Not Found")
    fourni = request.headers.get("x-supervision-token") or ""
    if not hmac.compare_digest(attendu, fourni):
        raise HTTPException(status_code=401, detail="Jeton de supervision invalide")

    # Lectures SQLite synchrones : hors event loop, comme partout ailleurs, pour
    # qu'une sonde interrogée pendant un appel ne fasse pas bégayer la voix.
    etat = await asyncio.to_thread(supervision.etat)
    code = 503 if etat["niveau"] == supervision.PANNE else 200
    return Response(
        content=json.dumps(etat, ensure_ascii=False, indent=1),
        media_type="application/json",
        status_code=code,
    )


@app.get("/metrics")
async def metrics(request: Request):
    """Les mesures du parc au format Prometheus (app/metriques.py), relevées chaque
    minute par Grafana Cloud.

    Joignable de l'extérieur, comme `/supervision` : c'est Grafana Cloud qui vient les
    chercher, sans agent à faire tourner sur la machine des appels. Donc authentifiée :
    les séries décrivent le trafic de chaque client. Jeton porteur en en-tête
    (`Authorization: Bearer …`), le format que Grafana sait envoyer, comparé à temps
    constant ; sans `METRIQUES_TOKEN`, la route n'existe pas.
    """
    import asyncio
    import hmac

    attendu = os.getenv("METRIQUES_TOKEN", "").strip()
    if not attendu:
        raise HTTPException(status_code=404, detail="Not Found")
    fourni = request.headers.get("authorization") or ""
    if not hmac.compare_digest(f"Bearer {attendu}".encode(), fourni.encode()):
        raise HTTPException(status_code=401, detail="Jeton de métriques invalide")
    # La relève lit la base (supervision, établissements) : hors de la boucle, qui
    # porte l'audio des appels en cours.
    corps = await asyncio.to_thread(metriques.exposition)
    return Response(content=corps, media_type="text/plain; version=0.0.4; charset=utf-8")


# Les trois webhooks exigent la signature de Twilio (twilio_signature.exiger) : le numéro
# d'un restaurant est public, et sans elle n'importe qui ferait parler l'assistante — et
# payer le LLM. L'appel interne de twilio_webhook vers voice_webhook ne repasse pas par
# la dépendance : une seule vérification par requête.
@app.post("/twilio/voice", dependencies=[Depends(twilio_signature.exiger)])
async def voice_webhook(
    request: Request,
    CallSid: Optional[str] = Form(None),
    To: Optional[str] = Form(None),
    From: Optional[str] = Form(None),
):
    """Webhook vocal Twilio : branche l'appel sur le pipeline Pipecat via Media Streams.

    Le numéro appelé (`To`) désigne l'établissement ; un numéro que personne n'a
    configuré est raccroché poliment plutôt que routé au hasard."""
    tenant = await db.hors_boucle(tenants.get_by_phone, To)
    if tenant is None:
        return _raccrocher("Ce numéro n'est pas encore configuré. Au revoir.")
    # Une panne vient d'être constatée sur un autre appel : celui-ci ne la revit pas, il
    # est renvoyé d'emblée (ASSISTANTE-118). Passé le délai, un appel retente l'assistante.
    panne = renvoi.panne_recente(tenant.id)
    # Un déploiement attend la fin des appels en cours (ASSISTANTE-159) : un appel qui
    # commencerait maintenant serait coupé au redémarrage. Il va au restaurant.
    if not panne and renvoi.vidange_en_cours():
        panne = renvoi.VIDANGE
    if panne:
        form = await request.form()
        return await _secours(tenant, CallSid, From, To, form.get("ForwardedFrom"),
                              panne if panne in (renvoi.ESSAI, renvoi.VIDANGE)
                              else renvoi.PANNE_RECENTE)
    return _stream_twiml(request, To or "", CallSid or "", From or "")


async def _secours(tenant, call_sid: Optional[str], appelant: Optional[str],
                   ligne: Optional[str], transfere_depuis: Optional[str], motif: str) -> Response:
    """L'assistante ne sert pas cet appel : il sonne au restaurant, ou le client laisse
    un message (app/renvoi.py décide). L'appel est noté au journal dans tous les cas."""
    action, numero = renvoi.decision(tenant, appelant=appelant, transfere_depuis=transfere_depuis)
    logger.warning(f"[secours] appel {call_sid} (établissement {tenant.id}) : {motif} → "
                   f"{'renvoi vers le restaurant' if action == renvoi.RENVOI else 'répondeur'}")
    # Un message par établissement et par motif, pas par appel (30 minutes d'épisode). Un
    # essai de renvoi, ou la vidange d'un déploiement (ASSISTANTE-159), ne sont pas une
    # panne : pas d'alerte.
    if motif not in (renvoi.ESSAI, renvoi.VIDANGE):
        telegram.alerter(
            f"secours:{tenant.id}:{motif}",
            f"Helmane : un appel est passé en secours ({motif}), {tenant.name}. "
            f"Suite : {'renvoi vers le restaurant' if action == renvoi.RENVOI else 'répondeur'}.",
            valable_secondes=1800)
    try:
        await db.hors_boucle(calls.ouvrir_secours, call_sid, tenant.id,
                             calls.numero_appelant(appelant), motif)
    except Exception as exc:  # le journal ne doit jamais empêcher de servir le client
        logger.warning(f"[secours] journal KO (sans conséquence) : {exc}")
    if action == renvoi.RENVOI:
        return _twiml(renvoi.twiml_renvoi(numero, appelant=appelant, ligne=ligne))
    return _twiml(renvoi.twiml_repondeur())


@app.post("/twilio/suite", dependencies=[Depends(twilio_signature.exiger)])
async def suite_du_flux(
    request: Request,
    CallSid: Optional[str] = Form(None),
    To: Optional[str] = Form(None),
    From: Optional[str] = Form(None),
    ForwardedFrom: Optional[str] = Form(None),
    CallStatus: Optional[str] = Form(None),
):
    """Le flux média s'est arrêté et l'appel est toujours en ligne. S'il s'est terminé
    normalement, on raccroche ; si l'assistante a demandé le renvoi, ou si le flux ne
    s'est jamais ouvert chez nous, le client est passé au restaurant."""
    # Plus personne en ligne (raccroché au décroché, appel coupé) : rien à renvoyer, et
    # surtout pas une panne à signaler à tout le parc (ASSISTANTE-127).
    if renvoi.appel_fini(CallStatus):
        logger.info(f"[suite] appel {CallSid} déjà terminé chez Twilio ({CallStatus}) : rien à renvoyer")
        return _twiml("    <Hangup/>")
    motif = await renvoi.motif_apres_grace(CallSid)
    if motif is None:
        return _twiml("    <Hangup/>")
    tenant = await db.hors_boucle(tenants.get_by_phone, To)
    if tenant is None:
        return _twiml("    <Hangup/>")
    # Cet appel est renvoyé dans tous les cas ; le parc, lui, n'est mis en panne que si
    # rien ne montre que Twilio vient de joindre notre flux.
    if motif == renvoi.FLUX and not renvoi.flux_coupe_a_l_instant():
        renvoi.signaler_panne(renvoi.FLUX)
    return await _secours(tenant, CallSid, From, To, ForwardedFrom, motif)


@app.post("/twilio/secours/fin", dependencies=[Depends(twilio_signature.exiger)])
async def fin_du_renvoi(
    CallSid: Optional[str] = Form(None),
    To: Optional[str] = Form(None),
    DialCallStatus: Optional[str] = Form(None),
    DialCallDuration: Optional[str] = Form(None),
):
    """La sonnerie au restaurant a pris fin. Quelqu'un a décroché : l'appel est fini.
    Personne (occupé, pas de réponse, échec) : le client laisse un message."""
    if DialCallStatus in ("completed", "answered"):
        tenant = await db.hors_boucle(tenants.get_by_phone, To)
        secondes = int(DialCallDuration) if (DialCallDuration or "").isdecimal() else None
        await db.hors_boucle(
            lambda: calls.conclure_secours(CallSid, calls.SECOURS_RENVOYE,
                                           secondes_renvoi=secondes,
                                           numero=tenant.numero_secours if tenant else None))
        return _twiml("    <Hangup/>")
    return _twiml(renvoi.twiml_repondeur())


@app.post("/twilio/repondeur", dependencies=[Depends(twilio_signature.exiger)])
async def message_laisse(
    CallSid: Optional[str] = Form(None),
    To: Optional[str] = Form(None),
    From: Optional[str] = Form(None),
    RecordingDuration: Optional[str] = Form(None),
):
    """Le client a fini de dicter son message : il est noté, et le restaurant prévenu par
    e-mail tout de suite — l'audio, lui, arrive un peu après (`/twilio/repondeur/pret`)."""
    tenant = await db.hors_boucle(tenants.get_by_phone, To)
    secondes = int(RecordingDuration) if (RecordingDuration or "").isdecimal() else 0
    if tenant is None or secondes < 1:
        return _twiml(renvoi.twiml_sans_message())
    appelant = calls.numero_appelant(From)
    call_id = await db.hors_boucle(calls.conclure_secours, CallSid, calls.SECOURS_MESSAGE)
    details = (f"Message vocal de {secondes} s, laissé pendant une panne de l'assistante. "
               "À écouter dans la fiche de l'appel.")
    identifiant = await db.hors_boucle(
        lambda: messages.create_message(tenant.id, "Message vocal à rappeler", details,
                                        caller_number=appelant, call_id=call_id))
    notifications.planifier(tenant, "message_vocal", {
        "message_id": identifiant, "appel_id": call_id, "secondes": secondes,
        "caller_number": appelant})
    return _twiml(renvoi.twiml_merci())


@app.post("/twilio/repondeur/pret", dependencies=[Depends(twilio_signature.exiger)])
async def message_pret(
    CallSid: Optional[str] = Form(None),
    RecordingSid: Optional[str] = Form(None),
    RecordingStatus: Optional[str] = Form(None),
):
    """Twilio a fini d'écrire le message vocal : on le rapatrie en tâche de fond, puis on
    l'efface de chez lui (app/repondeur.py). Twilio n'attend rien de cette réponse."""
    if RecordingStatus == "completed":
        from . import repondeur

        taches.lancer(repondeur.rapatrier(CallSid, RecordingSid),
                      nom=f"message vocal de l'appel {CallSid}")
    return Response(status_code=204)


@app.post("/twilio/rappel", dependencies=[Depends(twilio_signature.exiger)])
async def rappel_decroche(
    request: Request,
    CallSid: Optional[str] = Form(None),
    To: Optional[str] = Form(None),
):
    """Le restaurateur rappelé depuis le site vient de décrocher (app/rappel.py) : Twilio
    demande quoi faire de l'appel. Pour un appel sortant, `To` est le numéro APPELÉ —
    celui du restaurateur ; l'établissement est celui de la démonstration.

    Signée comme les autres : sans cela, n'importe qui ferait ouvrir un flux — et payer
    le modèle — en visant cette adresse."""
    tenant = await db.hors_boucle(rappel.etablissement)
    if tenant is None:
        return _twiml("    <Hangup/>")
    return _stream_twiml(request, tenant.phone_number, CallSid or "", To or "",
                         demonstration=True)


@app.post("/twilio/demo", dependencies=[Depends(twilio_signature.exiger)])
async def demo_decroche(
    request: Request,
    CallSid: Optional[str] = Form(None),
    To: Optional[str] = Form(None),
    d: int = Query(0, ge=0, le=10**12),
):
    """Le gérant rappelé pendant un rendez-vous vient de décrocher (app/demos.py, Démo 5).
    `d` est la démonstration : il vient de l'adresse que nous avons donnée à Twilio, et la
    signature couvre l'adresse entière, paramètres compris — personne ne le change.
    L'établissement ne peut être qu'un établissement d'essai : `etablissement_a_rappeler`
    refuse tout le reste, et l'appel raccroche."""
    tenant = await db.hors_boucle(demos.etablissement_a_rappeler, d)
    if tenant is None:
        return _twiml("    <Hangup/>")
    return _stream_twiml(request, tenant.phone_number, CallSid or "", To or "",
                         rendez_vous=True)


@app.post("/twilio/sms", dependencies=[Depends(twilio_signature.exiger)])
async def sms_webhook(
    Body: str = Form(...),
    From: Optional[str] = Form(None),
    To: Optional[str] = Form(None),
):
    """Webhook SMS Twilio : réponse mono-tour via le LLM du tenant."""
    tenant = await db.hors_boucle(tenants.get_by_phone, To)
    if tenant is None:
        text = "Ce numéro n'est pas encore configuré."
    else:
        try:
            text, _ = await llm.respond(tenant, [], Body, calls.numero_appelant(From))
        except Exception as exc:
            logger.error(f"Erreur LLM pour le tenant {tenant.id}: {exc}")
            text = "Désolé, une erreur s'est produite. Réessayez dans quelques instants."

    return _twiml(f"    <Message>{escape(text)}</Message>")


@app.post("/twilio/webhook", dependencies=[Depends(twilio_signature.exiger)])
async def twilio_webhook(request: Request):
    """Webhook générique : route vers voice ou sms selon la charge utile."""
    form_data = await request.form()

    if "CallSid" in form_data:
        return await voice_webhook(
            request,
            CallSid=form_data.get("CallSid"),
            To=form_data.get("To"),
            From=form_data.get("From"),
        )
    if "Body" in form_data:
        return await sms_webhook(
            Body=form_data.get("Body"),
            From=form_data.get("From"),
            To=form_data.get("To"),
        )
    return _twiml("")


def _get_bot_runner():
    """Import paresseux du bot Pipecat (mockable en test)."""
    from .voice.bot import run_bot

    return run_bot


@app.websocket("/ws/recette")
async def flux_du_client_d_essai(websocket: WebSocket):
    """La jambe qui appelle, pendant un vrai appel d'essai (app/recette/appelant.py).
    Fermée tant que la recette automatique n'est pas activée dans le `.env`."""
    from .recette import appelant

    await appelant.servir(websocket)


@app.post("/recette/secours")
async def secours_de_la_recette(request: Request, action: str = Form(""),
                                nonce: str = Form(""), jeton: str = Form("")):
    """Met l'établissement d'essai sur répondeur (ou l'en retire) pour la recette d'appels
    (app/recette/secours.py). Fermée sans `RECETTE_JETON` ; le jeton est à usage unique.

    Appelée du conteneur lui-même, jamais d'Internet : ce qui arrive par Caddy vient d'une
    autre adresse et trouve porte close, jeton valable ou non."""
    from .recette import secours

    if (request.client.host if request.client else "") not in secours.LOCALES:
        return Response(status_code=404)
    # Hors boucle : la porte lit la fiche de l'établissement d'essai en base.
    return Response(status_code=await db.hors_boucle(secours.appliquer, action, nonce, jeton))


# Nombre max de messages lus avant le "start" Twilio (protocole: connected -> start)
_WS_START_MAX_MESSAGES = 10


@app.websocket("/ws/voice")
async def voice_stream(websocket: WebSocket):
    """Point d'entrée Twilio Media Streams : poignée de main puis pipeline Pipecat."""
    logger.info("[stream] WebSocket /ws/voice : connexion entrante (Twilio a joint l'URL).")
    # La signature de la poignée de main est vérifiée AVANT d'accepter : refuser ici
    # coûte une réponse HTTP ; accepter puis fermer aurait déjà ouvert un flux.
    if not twilio_signature.verifier_ws(websocket):
        await websocket.close(code=1008)
        return
    await websocket.accept()

    start_data = None
    try:
        for _ in range(_WS_START_MAX_MESSAGES):
            message = json.loads(await websocket.receive_text())
            if message.get("event") == "start":
                start_data = message
                break
    except (WebSocketDisconnect, json.JSONDecodeError, TypeError):
        pass

    if not start_data:
        # Twilio nous a joints, le flux n'est donc pas en panne : `/twilio/suite` ne doit
        # pas en conclure que tout le parc est injoignable (ASSISTANTE-127).
        renvoi.flux_coupe()
        await websocket.close(code=1002)  # protocole non respecté
        return

    start = start_data.get("start") or {}
    stream_sid = start_data.get("streamSid") or start.get("streamSid")
    call_sid = start.get("callSid")
    custom = start.get("customParameters") or {}
    to_number = custom.get("To")
    from_number = calls.numero_appelant(custom.get("From"))
    # Posé par `/twilio/rappel`, une route signée : un appelant ne peut pas le forger.
    demonstration = custom.get("Rappel") == "1"
    # Posé par `/twilio/demo`, signée aussi : le gérant rappelé en rendez-vous. L'appel est
    # sortant (chiffré comme tel), mais l'assistante décroche comme son restaurant.
    rendez_vous = custom.get("RendezVous") == "1"

    tenant = await db.hors_boucle(tenants.get_by_phone, to_number)
    if tenant is None or not stream_sid:
        logger.warning(f"Stream refusé: tenant inconnu ou streamSid manquant (To={to_number})")
        await websocket.close(code=1008)  # policy violation
        return
    # Recoupé côté serveur : seul un établissement d'essai est rappelé en rendez-vous.
    rendez_vous = rendez_vous and tenants.est_demo(tenant)

    # Le flux de cet appel est arrivé jusqu'ici : s'il s'arrête sans rien demander,
    # `/twilio/suite` saura que c'était une fin normale et non une panne.
    renvoi.flux_ouvert(call_sid)

    # Journal des appels (admin) : best-effort, ne doit JAMAIS faire échouer un appel.
    # L'identifiant rendu nomme les fichiers d'enregistrement (#88) ; à None, l'appel a
    # lieu normalement mais n'est pas enregistré — on n'invente pas de clé de fichier.
    call_id = None
    try:
        call_id = await db.hors_boucle(calls.start_call, call_sid, tenant.id, from_number,
                                       demonstration or rendez_vous)
        if demonstration:
            await db.hors_boucle(rappel.noter_decroche, call_sid)
    except Exception as exc:
        logger.warning(f"[calls] start_call KO (sans conséquence): {exc}")
    if demonstration:
        tenant = rappel.pour_la_demonstration(tenant)

    run_bot = _get_bot_runner()
    session_live = None
    # Compté ici, pour les deux moteurs, jusqu'à la fermeture du flux quelle qu'en soit
    # la cause : c'est la jauge « appels en cours » des tableaux de bord.
    etablissement_mesure = tenant.id
    metriques.appel_ouvert(etablissement_mesure, call_sid)
    en_cours.ouvrir(call_sid, tenant.id)
    erreurs.contexte_appel(tenant.id, call_sid)
    try:
        # GPT-Live (app/voice/live.py) : seulement pour les établissements dont c'est le
        # moteur, seulement s'il n'est pas à l'écart après un échec, et seulement si la
        # session s'ouvre. Sinon l'appel suit la chaîne classique, son secours.
        if live.actif(tenant) and not live.a_l_ecart(tenant):
            tenant_live, prompt_live = await live.preparer(tenant, from_number, demonstration)
            session_live = await live.ouvrir(tenant_live, prompt_live, bool(from_number))
        if session_live is not None:
            en_cours.moteur(call_sid, "temps_reel")
            await live.run_live(websocket, session_live, stream_sid, call_sid, tenant_live,
                                caller_number=from_number, call_id=call_id,
                                prompt_systeme=prompt_live)
        else:
            en_cours.moteur(call_sid, "classique")
            await run_bot(websocket, stream_sid, call_sid, tenant,
                          caller_number=from_number, call_id=call_id,
                          demonstration=demonstration)
    except Exception as exc:
        # Avec la pile d'appels : c'est l'erreur qu'on aura à diagnostiquer, et le
        # message seul (« 'NoneType' object… ») ne dit jamais où.
        logger.exception(f"Erreur pipeline vocal (tenant {tenant.id}, appel {call_sid}): {exc}")
        erreurs.capturer(exc)
        # Le client est toujours en ligne : à la fermeture du flux, Twilio le passe au
        # restaurant (ASSISTANTE-118).
        renvoi.demander(call_sid, renvoi.SESSION if session_live is not None else renvoi.PIPELINE)
        if session_live is not None:
            # C'est GPT-Live qui servait l'appel : la chaîne classique, elle, n'a rien
            # montré. Les appels suivants passent par elle, pas au restaurant.
            live.mettre_a_l_ecart(f"appel interrompu ({type(exc).__name__})")
        else:
            # Les appels suivants de cet établissement sont renvoyés aussi, le temps que
            # l'erreur passe.
            renvoi.signaler_panne(renvoi.PIPELINE, tenant.id)
        try:
            await websocket.close(code=1011)
        except RuntimeError:
            pass  # déjà fermée
    finally:
        metriques.appel_ferme(etablissement_mesure, call_sid)
        en_cours.fermer(call_sid)
