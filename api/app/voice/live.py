"""GPT-Live, la voix-à-voix d'OpenAI, pour les établissements qui l'ont comme moteur.

Pourquoi un essai (docs/TEMPS_REEL.md, 04/10/2026) : notre défaut mesuré est le découpage
en tours — l'assistante attend la fin d'une phrase, se trompe sur cette fin une fois sur
trois sans délai de garde. GPT-Live écoute pendant qu'elle parle et décide seule quand
répondre et quand se taire. Reste à l'entendre en français, sur de vrais appels.

Ce module ne passe PAS par Pipecat : GPT-Live accepte le format du téléphone tel quel
(µ-law 8 kHz), rend un flux continu au rythme de la parole, silences compris, et gère
elle-même les interruptions. Il n'y a donc rien à détecter ni à assembler : on relaie
l'audio dans les deux sens, et on répond à ses *délégations* — le travail qu'elle confie
à un second modèle, lequel appelle nos outils. Pipecat 1.5 ne connaissait pas ce service
quand ce relais a été écrit (1.14 en a un, `services/openai/live`, non essayé).

GPT-Live n'est que la voix. Le cerveau reste le nôtre : le modèle de `llm.MODEL`
(Gemini 2.5 Flash par OpenRouter), celui qui sert déjà tous les appels et pour lequel
le prompt a été réglé (décision de Helmi, 04/10/2026). `GPT_LIVE_MODELE` permet de
confier ce rôle à un modèle hébergé par OpenAI, pour comparer.

Ce qui ne change pas : `llm.run_tool` reste le seul endroit où un outil écrit, avec tous
ses refus ; l'appel est au journal, enregistré, chiffré. Et si la session ne s'ouvre pas
(clé, crédit, réseau), l'appel est servi par le pipeline habituel : `ouvrir` rend None.

Le moteur se choisit par établissement dans l'admin (fiche de l'établissement, super-admin
seulement : `tenants.moteur_voix`, décision de Helmi du 05/10/2026) ; sans choix enregistré,
c'est GPT-Live (décision du 28/11/2026). La chaîne classique
est le secours de GPT-Live : après un échec, les appels suivants passent d'emblée par elle
pendant `MISE_A_L_ECART_SECONDES`, sans faire attendre chaque appelant à son tour.

Le protocole suit le service `OpenAILiveLLMService` de Pipecat 1.12, lu le 04/10/2026.
"""
import asyncio
import base64
import itertools
import json
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from loguru import logger
from starlette.websockets import WebSocketDisconnect
from websockets.asyncio.client import connect as _connexion

from .. import a_emporter, accord, annonce, db, llm, rgpd
from ..tenants import Tenant
from . import personnages, ulaw

URL = "wss://api.openai.com/v1/live/sessions"
# gpt-live-1 est déprécié et s'arrête le 01/06/2027 ; OpenAI renvoie vers gpt-live-1.1, même
# route, même prix à la minute (0,05 $), transcription plus juste et accent plus stable d'une
# langue à l'autre (fiche du modèle, relevée le 03/12/2026, ASSISTANTE-195). Depuis le
# 22/12/2026, gpt-live-1.2 : même route, même prix ; « brise » y est acceptée. Choisie par
# Helmi à l'écoute (ASSISTANTE-205). Elle comble les silences bien plus que la 1.1 : d'où le
# paragraphe « Après une question, tais-toi » de `_CONSIGNES_VOIX`.
MODELE = "gpt-live-1.2"
FOURNISSEUR = "gpt-live"

# Silence qui sépare deux tours d'un même locuteur : les fragments de transcription
# arrivent par trames de 200 ms, ce délai doit couvrir les pauses ordinaires d'une phrase.
_ECART_DE_TOUR_MS = 800
# L'accueil est donné au modèle comme un propos à dire (`session.commentary.append`). Une
# CONSIGNE (« dis l'accueil ») ne suffit pas : le 04/10/2026, six voix sur huit sont
# restées muettes avec elle, alors que le propos à dire les a toutes fait parler, mot pour
# mot. Passé ce délai sans un mot, il lui est redonné une fois.
_ATTENTE_DE_L_ACCUEIL = 2.5
# Après un « au revoir » de l'assistante, combien de silence avant de raccrocher.
_SILENCE_AVANT_DE_RACCROCHER = 2.0
# Plus personne ne parle depuis ce temps-là : la ligne est rendue. Un combiné posé sans
# raccrocher coûterait sinon cinq centimes de dollar par minute jusqu'à ce que Twilio coupe.
_SILENCE_MAXIMAL = 45.0
# Le cerveau a ce temps-là pour rendre son travail. Au-delà, l'assistante le dit au client
# plutôt que de le laisser attendre dans le vide.
_DELAI_DU_CERVEAU = 20.0
# Une génération du cerveau qui ne revient pas est abandonnée et redemandée. Le 09/10/2026
# (appels 268 et 269), une seule requête restée sans réponse a mangé les vingt secondes :
# le client a eu vingt secondes de silence puis « rappelez dans quelques minutes », alors
# que le même modèle répondait en une seconde trente secondes plus tard. Le délai ci-dessus
# reste la borne de tout le travail : trois essais de six secondes y tiennent pour UNE
# génération, pas pour les deux ou trois d'une réservation.
_ESSAIS_PAR_GENERATION = 3
# Ce qu'on dit au client quand un outil a écrit mais que le modèle n'a pas rendu sa phrase.
# Ce que la voix dit, mot pour mot, quand elle a annoncé seule un enregistrement que rien
# n'a fait (ASSISTANTE-193) : un propos hors d'un travail confié est lu tel quel.
_PARDON_JE_VERIFIE = "Pardon, un instant, je vérifie que c'est bien noté."
_C_EST_BIEN_NOTE = "Voilà, c'est bien noté."
_PAS_PU_ENREGISTRER = ("Excusez-moi, je n'ai pas pu l'enregistrer. Pouvez-vous rappeler dans quelques "
                       "minutes, s'il vous plaît ?")

_FAIT = {"create_reservation": "la réservation est enregistrée",
         "modify_reservation": "la réservation est modifiée",
         "cancel_reservation": "la réservation est annulée",
         "create_order": "la commande est enregistrée",
         "cancel_order": "la commande est annulée",
         "take_message": "le message est pris et sera transmis au restaurant",
         # ASSISTANTE-202 : l'audio est arrêté, le client doit l'entendre même si le cerveau
         # n'a pas rendu sa phrase.
         "stop_recording": "la suite de l'appel n'est plus enregistrée"}


def _delai_generation() -> float:
    """Entre une et quinze secondes : au-delà, une seule requête mangerait tout le délai."""
    try:
        return min(15.0, max(1.0, float(os.getenv("GPT_LIVE_DELAI_GENERATION", "").strip() or 6.0)))
    except ValueError:
        return 6.0
# L'enregistreur absorbe des tranches, pas des trames : on lui en donne cinq par seconde.
_TRANCHE_ENREGISTREMENT = 1600
_SILENCE_ULAW = b"\xff"                 # un échantillon de silence, au format du téléphone
_OCTETS_PAR_SECONDE = 8000             # µ-law 8 kHz : un octet par échantillon


def cle() -> str:
    return os.getenv("OPENAI_API_KEY", "").strip()


# Les deux moteurs d'un appel, tels qu'ils sont rangés dans `tenants.moteur_voix`.
GPT_LIVE, CLASSIQUE = "gpt_live", "classique"
MOTEURS = (GPT_LIVE, CLASSIQUE)


def moteur(tenant: Optional[Tenant]) -> str:
    """Le moteur CHOISI pour cet établissement. Le choix fait dans l'admin l'emporte ;
    sans choix enregistré, GPT-Live (décision de Helmi du 28/11/2026) : la voix Mistral de
    la chaîne classique a été refusée par Mistral le 25/11 (HTTP 402, compte sans budget)
    et les démonstrations, créées sans choix, restaient muettes. La chaîne classique reste
    le secours, et celle qu'on a choisie dans la fiche est respectée."""
    if tenant is None:
        return CLASSIQUE
    choix = (tenant.moteur_voix or "").strip()
    if choix in MOTEURS:
        return choix
    return GPT_LIVE


def actif(tenant: Optional[Tenant]) -> bool:
    """Cet établissement est-il servi par GPT-Live ? Il faut que ce soit son moteur ET
    qu'une clé existe : sans clé, l'appel suit la chaîne classique."""
    return bool(tenant is not None and cle() and moteur(tenant) == GPT_LIVE)


# ---- Le secours : la chaîne classique -------------------------------------------------
# Après un échec de GPT-Live (session refusée, trop longue à s'ouvrir, tombée en cours
# d'appel), les appels suivants passent d'emblée par la chaîne classique pendant ce
# temps-là. Sans cette mémoire, chaque appelant attendrait à son tour une session qui ne
# s'ouvre pas : jusqu'à GPT_LIVE_DELAI_OUVERTURE secondes de silence au décroché. Passé le
# délai, un appel retente GPT-Live. Même durée que la mémoire des pannes (app/renvoi.py).
MISE_A_L_ECART_SECONDES = 180.0
_echec: dict = {}          # le dernier échec commun : {"depuis": horloge monotone, "le": UTC, "motif": …}
# Une session REFUSÉE par OpenAI peut ne tenir qu'à l'établissement (ses consignes, son
# réglage) : lui seul est mis à l'écart. Un seul échec pour tout le processus envoyait
# tous les restaurants sur la chaîne classique pour le défaut d'un seul (ASSISTANTE-128).
# On ne devine pas la cause au code d'erreur : si un DEUXIÈME établissement est refusé
# pendant que le premier est à l'écart, le défaut est commun et tout le monde l'est. Un
# refus est rendu tout de suite : l'appelant qui le découvre n'attend pas.
_echecs_propres: dict[int, dict] = {}

# Le crédit OpenAI épuisé (ASSISTANTE-151). Le 10/10/2026 il s'est vidé sans prévenir : la
# chaîne classique a servi les appels et personne ne l'a su. OpenAI ne donne pas le solde
# par son API : on n'en estime aucun, on constate le PREMIER refus. Ce refus tient au
# compte, pas à l'établissement : tout le parc est écarté. La mémoire reste posée jusqu'à
# ce qu'une session s'ouvre (le crédit est revenu), et c'est elle qui garde l'e-mail de
# n'être envoyé qu'une fois par épisode.
CODE_CREDIT_EPUISE = "credit_balance_exhausted"
_credit_epuise: dict = {}


def credit_epuise() -> Optional[dict]:
    """None, ou {"le": UTC du premier refus, "dernier": UTC du dernier, "refus": leur
    nombre} pour l'épisode en cours."""
    return dict(_credit_epuise) if _credit_epuise else None


def _credit_en_cause(erreur: dict) -> bool:
    # `code` ou `type` : le journal du 10/10/2026 affiche l'un OU l'autre, sans dire lequel
    # portait le motif.
    return CODE_CREDIT_EPUISE in (erreur.get("code"), erreur.get("type"))


def _credit_refuse(motif: str) -> None:
    premier = not _credit_epuise
    if premier:
        _credit_epuise["le"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        _credit_epuise["refus"] = 0
    _credit_epuise["refus"] += 1
    _credit_epuise["dernier"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    mettre_a_l_ecart(motif)
    if premier:
        # Jamais sur le chemin de l'appel : l'appelant est déjà rendu à la chaîne classique.
        from .. import notifications, taches
        try:
            taches.lancer(notifications.prevenir_credit_openai(_credit_epuise["le"]),
                          nom="e-mail crédit OpenAI épuisé")
        except Exception as exc:
            logger.warning(f"[gpt-live] alerte de crédit non lancée ({type(exc).__name__})")


def _frais(echec: Optional[dict]) -> bool:
    return bool(echec) and time.monotonic() - echec["depuis"] <= MISE_A_L_ECART_SECONDES


def _echec_de(motif: str) -> dict:
    return {"depuis": time.monotonic(), "motif": motif,
            "le": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def mettre_a_l_ecart(motif: str, tenant_id: Optional[int] = None, voix_creee: bool = False) -> None:
    """GPT-Live vient d'échouer : la chaîne classique sert les appels qui suivent. Avec
    `tenant_id`, ceux de cet établissement seulement — sauf si un autre l'est déjà.
    `voix_creee` : la session demandait une voix à nous (Tomás). Supprimée chez OpenAI, elle
    serait refusée à tous ceux qui l'ont choisie, sans que Marie soit en cause : ces refus ne
    comptent jamais pour un défaut commun (ASSISTANTE-220)."""
    if tenant_id is not None:
        ailleurs = not voix_creee and any(
            _frais(e) and not e["voix_creee"] for autre, e in _echecs_propres.items() if autre != tenant_id)
        _echecs_propres[tenant_id] = {**_echec_de(motif), "voix_creee": voix_creee}
        if not ailleurs:
            logger.warning(f"[gpt-live] établissement {tenant_id} mis à l'écart "
                           f"{MISE_A_L_ECART_SECONDES:.0f} s ({motif}) : la chaîne classique sert ses appels")
            return
        motif = f"{motif}, chez plusieurs établissements"
    _echec.clear()
    _echec.update(_echec_de(motif))
    logger.warning(f"[gpt-live] mis à l'écart {MISE_A_L_ECART_SECONDES:.0f} s ({motif}) : "
                   "la chaîne classique sert les appels")


def a_l_ecart(tenant: Optional[Tenant] = None) -> Optional[str]:
    """Le motif de l'échec encore frais qui concerne cet établissement — commun à tous,
    ou propre à lui —, sinon None. Sans établissement : l'échec commun seulement."""
    if _frais(_echec):
        return _echec["motif"]
    propre = _echecs_propres.get(tenant.id) if tenant is not None else None
    return propre["motif"] if _frais(propre) else None


def dernier_echec() -> Optional[dict]:
    """Pour l'admin : quand GPT-Live a échoué pour la dernière fois depuis le démarrage, et
    pourquoi. `a_l_ecart` : tout le parc ; `etablissement` : celui que l'échec concerne
    seul, et `etablissement_a_l_ecart` s'il l'est encore. La mémoire est celle du
    processus : un redéploiement l'efface."""
    candidats = [(e["depuis"], None, e) for e in ([_echec] if _echec else [])]
    candidats += [(e["depuis"], tenant_id, e) for tenant_id, e in _echecs_propres.items()]
    if not candidats:
        return None
    _, tenant_id, echec = max(candidats, key=lambda c: c[0])
    return {"le": echec["le"], "motif": echec["motif"], "a_l_ecart": _frais(_echec),
            "etablissement": tenant_id,
            "etablissement_a_l_ecart": tenant_id is not None and _frais(echec)}


def reinitialiser() -> None:
    """Pour les tests."""
    _echec.clear()
    _echecs_propres.clear()
    _credit_epuise.clear()


def voix() -> str:
    """La voix du parc, celle de Marie."""
    return os.getenv("GPT_LIVE_VOIX", "").strip() or "marin"


def voix_de(tenant: Optional[Tenant]) -> str | dict:
    """La voix de cet établissement, au format de la session : un nom pour une voix du
    catalogue d'OpenAI, un identifiant pour une voix que nous avons créée."""
    identifiant = personnages.de(tenant).voix_id
    return {"id": identifiant} if identifiant else voix()


def modele_openai() -> str:
    """Un modèle de texte hébergé par OpenAI pour raisonner à la place du nôtre
    (`GPT_LIVE_MODELE=gpt-6-luna`). Vide, le cas normal : c'est notre modèle qui raisonne."""
    return os.getenv("GPT_LIVE_MODELE", "").strip()


def modele_arriere() -> str:
    """Le modèle de texte qui raisonne et appelle les outils pendant l'appel."""
    return modele_openai() or llm.MODEL


def _delai_ouverture() -> float:
    try:
        return max(1.0, float(os.getenv("GPT_LIVE_DELAI_OUVERTURE", "").strip() or 4.0))
    except ValueError:
        return 4.0


# ---- Ce que chacun des deux modèles reçoit ---------------------------------------------

_CONSIGNES_VOIX = """

# Comment tu travailles
Quand on te donne l'accueil à dire, dis-le MOT POUR MOT, puis écoute.
<<accent>>Après une question, tais-toi et laisse au client le temps de répondre. « Euh », « pour le
nom… », une phrase inachevée, une lettre seule : il cherche, il n'a pas fini. Tant qu'il se
tait ou qu'il cherche, ne dis RIEN, pas même « je vous écoute », « prenez votre temps » ou
« à quel nom ? » : relance une seule fois par question, et seulement après un long silence
d'une dizaine de secondes.
S'il te fait répéter, ou si tu n'as pas compris, redis-la autrement. Des gens parlent
parfois autour de lui : à une phrase dite à quelqu'un d'autre, ne réponds pas, attends.
S'il te pose une autre question, réponds-lui.
Après un renseignement, tais-toi aussi : pas de « Autre chose ? », il enchaînera.
Tu n'as AUCUN outil toi-même. Chaque fois que les consignes ci-dessus disent d'appeler
un outil — vérifier un créneau, enregistrer, retrouver, modifier ou annuler une
réservation, prendre un message, arrêter l'enregistrement de l'appel quand le client le
refuse — DÉLÈGUE ce travail, et dis une phrase courte pendant l'attente (« Je vérifie
tout de suite. »). N'annonce jamais un résultat avant le retour de la délégation : ni
« c'est possible », ni « c'est enregistré », ni « c'est annulé », ni « l'appel n'est plus
enregistré ».
Ne devine pas. Si la délégation rend un refus, dis-le simplement et propose la suite.
Récapitulatifs : deux complets au plus, la question avant de confier l'enregistrement,
puis la confirmation après son retour. Entre les deux, ne reprends que l'information que
le client vient de donner (« Très bien, Robert. »), jamais l'ensemble.
"""

# Sur GPT-Live seulement (ASSISTANTE-215) : la chaîne de secours n'entend et ne dit que le
# français et l'anglais, donc rien de ceci n'est dans le prompt commun (`llm.py`).
_LANGUES_VOIX = """Ici tu parles aussi ESPAGNOL et ITALIEN, selon la même règle que l'anglais : réponds dans la
langue du client dès sa première phrase, <<accent_langues>>, et garde-la jusqu'à la fin de l'appel, au revoir compris. Ce que la délégation te
rend est en français : dis-le dans SA langue, jamais en français. Ces langues disent l'heure
sur douze heures : si « las ocho » ou « le otto » peut être le matin ou le soir, les horaires
du restaurant tranchent.
"""
_LANGUES_ARRIERE = """Le client peut parler français, anglais, espagnol ou italien : fais le même travail dans les
quatre langues, et ne prends jamais un message parce qu'il est étranger. Tu réponds toujours en
français, l'assistante traduit.
"""

_CONSIGNES_ARRIERE = """

# Ton rôle ici
Tu es l'arrière-plan de l'assistante vocale : tu ne parles pas au client, c'est elle qui
lui parle. Fais le travail demandé avec les outils, en suivant les règles ci-dessus, puis
rends le résultat en une ou deux phrases factuelles : ce qui est fait, ce qui est refusé
et pourquoi, ou l'information qu'il te manque. Écris les dates et les heures en toutes
lettres, comme elles se disent. Une réservation créée se rend en confirmation complète :
« C'est enregistré : Robert, samedi vingt heures, quatre personnes. » Un créneau libre
s'annonce sans rien récapituler. N'écris PAS de phrase d'attente (« Je vérifie tout de
suite. ») : l'assistante vient de la dire, elle la redirait.
"""


# Ajoutées seulement si l'établissement prend des commandes à emporter (ASSISTANTE-210).
_COMMANDES_VOIX = """Une commande à emporter se délègue aussi : la vérifier, l'enregistrer, la relire,
la changer, l'annuler. « Commande » n'est jamais une table : précise-le en déléguant. Ne dis
jamais un prix de plat, un total ou une heure de retrait que ni la délégation, ni la carte, ni
la section « Commande à emporter » ne donnent. Fermé ou pas de retrait avant telle heure : cette
section le sait déjà, dis-le aussitôt, sans déléguer. Son récapitulatif se dit en entier, avec le total et l'heure.
S'il te le fait répéter (« comment ? », « pardon ? », « allô ? »), redis-le EN ENTIER, plats,
total, nom et heure, plus lentement : c'est l'exception, ne le résume pas en « tout est bon ? ».
"""
_COMMANDES_ARRIERE = """Commande à emporter : après check_order, rends son `recapitulatif` MOT POUR MOT, et rien
d'autre. Si le client vient d'y répondre oui, appelle create_order, sans rappeler check_order.
"""


def _prend_des_commandes(tenant: Optional[Tenant]) -> bool:
    return tenant is not None and tenant.commandes_actives


def outils(numero_connu: bool = True, tenant: Optional[Tenant] = None) -> list[dict]:
    """`llm.outils_pour` au format des fonctions de l'API Responses.

    Quand le numéro de l'appelant est connu, le champ `callback_number` est retiré : le
    serveur l'ajoute lui-même (`llm.run_tool`). Laissé là, le modèle d'arrière-plan le
    croyait à remplir et réclamait « le numéro où vous rappeler » au lieu d'enregistrer
    la table (essai du 04/10/2026)."""
    fonctions = []
    for outil in llm.outils_pour(tenant):
        schema = outil["input_schema"]
        if numero_connu and "callback_number" in schema.get("properties", {}):
            schema = {**schema, "properties": {
                nom: champ for nom, champ in schema["properties"].items() if nom != "callback_number"}}
        fonctions.append({"type": "function", "name": outil["name"],
                          "description": outil["description"], "parameters": schema})
    return fonctions


_NUMERO_CONNU = """Le numéro de téléphone du client est déjà connu du système et joint
d'office à sa réservation ou à son message : ne le demande jamais, et n'attends pas de
l'avoir pour appeler un outil.
"""


def configuration(tenant: Tenant, prompt_systeme: str, numero_connu: bool = True) -> dict:
    """La session, fixée une fois pour toutes à l'ouverture : modèle, voix, format du
    téléphone, et le modèle d'arrière-plan avec nos outils."""
    qui = personnages.de(tenant)
    if qui.homme:       # le prompt commun dit « l'assistante » : une consigne contraire à la voix
        prompt_voix = prompt_systeme.replace("Tu es l'assistante téléphonique", "Tu es l'assistant téléphonique")
    else:
        prompt_voix = prompt_systeme
    return {
        "model": MODELE,
        "instructions": (qui.ouverture + prompt_voix + _CONSIGNES_VOIX.replace("<<accent>>", qui.accent)
                         + _LANGUES_VOIX.replace("<<accent_langues>>", qui.accent_langues)
                         + (_COMMANDES_VOIX if _prend_des_commandes(tenant) else "") + qui.rappel),
        "audio": {"format": {"type": "audio/pcmu", "rate": 8000},
                  "output": {"voice": voix_de(tenant)}},
        "delegation": delegation(prompt_systeme, numero_connu, tenant),
    }


def consignes_du_cerveau(prompt_systeme: str, numero_connu: bool = True,
                         tenant: Optional[Tenant] = None) -> str:
    return (prompt_systeme + _CONSIGNES_ARRIERE + _LANGUES_ARRIERE + (_NUMERO_CONNU if numero_connu else "")
            + (_COMMANDES_ARRIERE if _prend_des_commandes(tenant) else ""))


def delegation(prompt_systeme: str, numero_connu: bool = True,
               tenant: Optional[Tenant] = None) -> dict:
    """À qui GPT-Live confie le travail. Par défaut à nous (`client`) : c'est alors
    `Appel._travail_delegue` qui fait raisonner notre modèle. Avec `GPT_LIVE_MODELE`, à
    un modèle hébergé par OpenAI, qui reçoit nos consignes et nos outils."""
    if not modele_openai():
        return {"type": "client"}
    return {"type": "responses", "responses": {
        "model": modele_openai(),
        "instructions": consignes_du_cerveau(prompt_systeme, numero_connu, tenant),
        "tools": outils(numero_connu, tenant), "tool_choice": "auto", "parallel_tool_calls": False}}


def accueil(tenant: Tenant) -> str:
    """Ce que l'assistante dit en décrochant : l'accueil de l'établissement, avec la
    mention d'information (`rgpd.accueil`), accordée à la voix qui la dit."""
    qui = personnages.de(tenant)
    texte = rgpd.accueil(tenant, homme=qui.homme)
    return personnages.saluer(texte) if qui.homme else texte


async def preparer(tenant: Tenant, caller_number: Optional[str],
                   demonstration: bool = False) -> tuple[Tenant, str]:
    """L'établissement tel que l'appel le voit et son prompt système, comme le fait
    `bot.run_bot` : même fiche, mêmes règles, même nom du dernier passage."""
    from .. import connecteurs

    nom_connu = None
    if caller_number:
        try:
            nom_connu = await connecteurs.pour(tenant).dernier_nom(caller_number)
        except Exception as exc:
            logger.warning(f"[gpt-live] nom du dernier passage introuvable (sans conséquence): {exc}")
    return tenant, llm.build_system_prompt(
        tenant, appelant=nom_connu, numero_masque=not (caller_number or "").strip(),
        demonstration=demonstration,
        carte=await db.hors_boucle(a_emporter.carte_du_prompt, tenant))


# ---- La session -----------------------------------------------------------------------

async def _connecter():
    """La connexion à OpenAI. Isolée pour que les tests la remplacent."""
    return await _connexion(URL, additional_headers={"Authorization": f"Bearer {cle()}"},
                            open_timeout=_delai_ouverture(), max_size=None)


def _evenement(genre: str, **champs) -> str:
    return json.dumps({"type": genre, "event_id": uuid.uuid4().hex, **champs})


async def ouvrir(tenant: Tenant, prompt_systeme: str, numero_connu: bool = True):
    """Ouvre la session et attend qu'elle soit prête. Rend la connexion, ou None — et
    alors l'appel est servi par le pipeline habituel. NE LÈVE JAMAIS."""
    ws = None
    try:
        ws = await _connecter()
        await ws.send(_evenement("session.start",
                                 session=configuration(tenant, prompt_systeme, numero_connu)))
        fin = time.monotonic() + _delai_ouverture()
        while time.monotonic() < fin:
            evt = json.loads(await asyncio.wait_for(ws.recv(), timeout=max(0.1, fin - time.monotonic())))
            if evt.get("type") == "session.started":
                _credit_epuise.clear()
                return ws
            if evt.get("type") == "error":
                erreur = evt.get("error") or {}
                motif = f"session refusée ({erreur.get('code') or erreur.get('type')})"
                if _credit_en_cause(erreur):
                    _credit_refuse(motif)
                else:
                    mettre_a_l_ecart(motif, tenant.id, voix_creee=isinstance(voix_de(tenant), dict))
                break
        else:
            mettre_a_l_ecart("session trop longue à s'ouvrir")
    except asyncio.TimeoutError:
        # Le cas ordinaire d'une ouverture lente : c'est l'attente d'un message qui expire,
        # ou la connexion elle-même. Dit en clair, l'admin l'affiche tel quel.
        mettre_a_l_ecart("session trop longue à s'ouvrir")
    except Exception as exc:
        mettre_a_l_ecart(f"ouverture impossible ({type(exc).__name__})")
    if ws is not None:
        try:
            await ws.close()
        except Exception:  # noqa: S110 — fermeture au mieux d'une session qui n'a pas pu s'ouvrir
            pass
    return None


class Appel:
    """Un appel relayé entre Twilio et GPT-Live."""

    def __init__(self, twilio, session, stream_sid: str, call_sid: Optional[str], tenant: Tenant,
                 caller_number: Optional[str], call_id: Optional[int], prompt_systeme: str = ""):
        self.consignes_du_cerveau = consignes_du_cerveau(prompt_systeme, bool(caller_number), tenant)
        self.twilio = twilio
        self.session = session
        self.stream_sid = stream_sid
        self.call_sid = call_sid
        self.tenant = tenant
        self.caller_number = caller_number
        self.call_id = call_id
        self.fragments: list[dict] = []      # {"role", "texte", "debut", "fin"}
        self.outils_appeles: list[dict] = []
        self.delegations: list[dict] = []    # ce que le cerveau a rendu, travail par travail
        self.reservations: list = []
        # Où en était l'échange quand le serveur a refusé une table faute d'accord du client.
        self._refus_d_accord: Optional[tuple[int, str]] = None
        # Les annulations faites, à leur place dans l'échange : un même « oui » n'en vaut
        # qu'une (ASSISTANTE-216).
        self._annulations: list[tuple[int, str]] = []
        self.secondes_voix: Optional[float] = None
        self.jetons = {"generations": 0, "jetons_entree": 0, "jetons_cache": 0, "jetons_sortie": 0}
        self.raccroche_par_nous = False
        self.cout_annonce: Optional[float] = None
        self._reponses: dict[str, dict] = {}  # délégation → appels d'outils en attente
        self._outils_en_cours: set[asyncio.Task] = set()
        self._dernier_controle = 0.0
        self._debut = time.monotonic()
        self.accueil_relance = False
        # Les annonces que la voix a faites d'elle-même, reprises sur-le-champ (ASSISTANTE-193).
        self.reprises: list[dict] = []
        self._dernier_son = {"user": 0.0, "assistant": 0.0}
        self._tampons = {"appelant": bytearray(), "assistante": bytearray()}
        self._ecrits = {"appelant": 0, "assistante": 0}   # octets par piste, calage compris
        self._horloge = time.monotonic
        self._decroche: Optional[float] = None   # l'instant du décroché, à notre horloge
        self.file_de_la_ligne = {"max": 0, "fin": 0}   # octets envoyés, pas encore joués
        self.enregistreur = None

    # -- Twilio → GPT-Live ---------------------------------------------------------------

    async def ecouter_twilio(self) -> None:
        """Relaie la voix du client, telle que Twilio l'envoie. Finit quand il raccroche."""
        while True:
            try:
                message = json.loads(await self.twilio.receive_text())
            except (WebSocketDisconnect, RuntimeError):
                return
            except (ValueError, TypeError):
                continue
            genre = message.get("event")
            if genre == "media":
                charge = (message.get("media") or {}).get("payload")
                if charge:
                    await self.session.send(_evenement("session.input_audio.append", audio=charge))
                    self._enregistrer("appelant", charge)
            elif genre == "stop":
                return

    # -- GPT-Live → Twilio ---------------------------------------------------------------

    async def ecouter_la_session(self) -> None:
        """Relaie la voix de l'assistante, note ce qui se dit, exécute les outils. Finit
        quand la session se ferme, ou quand l'assistante a pris congé."""
        while True:
            # Le flux de la session est continu, silences compris : on ne peut pas
            # compter sur un silence du réseau pour regarder si l'appel est fini.
            if time.monotonic() - self._dernier_controle >= 0.25:
                self._dernier_controle = time.monotonic()
                if self._a_pris_conge():
                    self.raccroche_par_nous = True
                    return
                await self._relancer_l_accueil_si_muette()
            try:
                brut = await asyncio.wait_for(self.session.recv(), timeout=0.25)
            except asyncio.TimeoutError:
                continue
            evt = json.loads(brut)
            genre = evt.get("type", "")
            if genre == "session.output_audio.delta":
                charge = evt.get("delta") or ""
                try:
                    await self.twilio.send_text(json.dumps({
                        "event": "media", "streamSid": self.stream_sid,
                        "media": {"payload": charge}}))
                except (WebSocketDisconnect, RuntimeError):
                    # Le client a raccroché pendant qu'elle parlait : l'appel est fini. Ce
                    # n'est une panne ni de GPT-Live ni de l'établissement — levée, cette
                    # erreur renvoyait l'appel vers le restaurant et mettait de côté le
                    # moteur pour tout le monde (revue du 06/10/2026).
                    return
                self._enregistrer("assistante", charge)
            elif genre in ("session.input_transcript.delta", "session.output_transcript.delta"):
                self._noter_fragment("user" if "input" in genre else "assistant", evt)
                if genre == "session.output_transcript.delta":
                    await self._reprendre_une_annonce_sans_trace()
            elif genre == "response.event":
                await self._evenement_d_arriere_plan(evt)
            elif genre == "session.delegation.created":
                confie = evt.get("delegation") or {}
                if confie.get("target") == "client" and confie.get("id"):
                    tache = asyncio.create_task(self._travail_delegue(confie["id"]))
                    self._outils_en_cours.add(tache)
                    tache.add_done_callback(self._outils_en_cours.discard)
            elif genre == "session.usage.updated":
                self._noter_usage(evt.get("usage"))
            elif genre == "session.closed":
                self._noter_usage(evt.get("usage"))
                return
            elif genre == "error":
                erreur = evt.get("error") or {}
                logger.warning(f"[gpt-live] erreur de session : {erreur.get('code') or erreur.get('type')} "
                               f"— {str(erreur.get('message'))[:160]}")
                if _credit_en_cause(erreur):
                    # Le crédit s'épuise aussi en pleine conversation : même épisode, même alerte.
                    _credit_refuse("session interrompue (crédit épuisé)")

    async def _relancer_l_accueil_si_muette(self) -> None:
        """Personne n'a encore rien dit et le délai est passé : l'accueil est redonné, une
        seule fois, comme un propos à prononcer."""
        if (self.accueil_relance or self.fragments
                or time.monotonic() - self._debut < _ATTENTE_DE_L_ACCUEIL):
            return
        self.accueil_relance = True
        logger.warning("[gpt-live] l'assistante n'a pas ouvert l'appel : accueil redonné")
        await self.session.send(_evenement("session.commentary.append", delegation_id=None,
                                           content=accueil(self.tenant)))

    def _noter_usage(self, usage) -> None:
        secondes = (usage or {}).get("seconds")
        if isinstance(secondes, (int, float)):
            self.secondes_voix = float(secondes)   # cumul rendu par l'API, pas un incrément

    def _noter_fragment(self, role: str, evt: dict) -> None:
        texte = evt.get("delta") or ""
        if not texte:
            return
        self.fragments.append({"role": role, "texte": texte,
                               "debut": evt.get("start_ms"), "fin": evt.get("end_ms")})
        self._dernier_son[role] = time.monotonic()

    def _a_pris_conge(self) -> bool:
        """L'assistante a dit au revoir et plus personne ne parle : on raccroche, comme le
        fait le pipeline habituel (`bot.has_taken_leave`)."""
        from .bot import has_taken_leave

        dernier = max(self._dernier_son.values())
        if time.monotonic() - (dernier or self._debut) >= _SILENCE_MAXIMAL:
            logger.info(f"[gpt-live] appel {self.call_sid} : plus personne ne parle, ligne rendue")
            return True
        if not dernier or time.monotonic() - dernier < _SILENCE_AVANT_DE_RACCROCHER:
            return False
        return has_taken_leave(self.transcription())

    # -- Les outils ----------------------------------------------------------------------

    async def _evenement_d_arriere_plan(self, evt: dict) -> None:
        """Le modèle d'arrière-plan a produit quelque chose. Une fonction à exécuter part
        en tâche de fond — la voix de l'assistante continue d'être relayée pendant que
        l'outil travaille — et quand tous ses appels ont leur réponse, on lui dit de
        continuer."""
        interne = evt.get("event") or {}
        genre = interne.get("type") or ""
        cle_suivi = evt.get("delegation_id") or "sans"
        if genre == "response.output_item.done":
            element = interne.get("item") or {}
            if element.get("type") != "function_call" or element.get("status") != "completed":
                return
            identifiant, nom = element.get("call_id"), element.get("name")
            if not identifiant or not nom:
                return
            suivi = self._suivi(cle_suivi)
            if identifiant in suivi["vus"]:
                return                      # le même appel annoncé deux fois : une seule exécution
            suivi["vus"].add(identifiant)
            suivi["attendus"].add(identifiant)
            try:
                arguments = json.loads(element.get("arguments") or "{}")
            except ValueError:
                arguments = {}
            tache = asyncio.create_task(self._repondre_a_l_outil(
                cle_suivi, identifiant, nom, arguments if isinstance(arguments, dict) else {}))
            self._outils_en_cours.add(tache)
            tache.add_done_callback(self._outils_en_cours.discard)
        elif genre in ("response.completed", "response.incomplete", "response.failed"):
            if genre == "response.completed":
                self._noter_jetons((interne.get("response") or {}).get("usage"))
            else:
                logger.warning(f"[gpt-live] travail délégué interrompu ({genre})")
            self._suivi(cle_suivi)["finie"] = True
            await self._continuer_si_pret(cle_suivi)

    def _suivi(self, cle_suivi: str) -> dict:
        return self._reponses.setdefault(cle_suivi, {"attendus": set(), "vus": set(), "finie": False})

    async def _repondre_a_l_outil(self, cle_suivi: str, identifiant: str, nom: str,
                                  arguments: dict) -> None:
        resultat = await self._executer(nom, arguments)
        await self.session.send(_evenement("response.item.create", item={
            "type": "function_call_output", "call_id": identifiant, "output": resultat}))
        self._suivi(cle_suivi)["attendus"].discard(identifiant)
        await self._continuer_si_pret(cle_suivi)

    async def _continuer_si_pret(self, cle_suivi: str) -> None:
        """La réponse a fini d'énumérer ses appels ET chacun a reçu son résultat : le
        modèle d'arrière-plan peut reprendre. Avant, l'API refuserait la commande."""
        suivi = self._reponses.get(cle_suivi)
        if suivi and suivi["finie"] and suivi["vus"] and not suivi["attendus"]:
            del self._reponses[cle_suivi]
            await self.session.send(_evenement("response.create"))

    # -- Le cerveau est le nôtre ---------------------------------------------------------

    async def _travail_delegue(self, delegation_id: str) -> None:
        """GPT-Live confie un travail sans dire lequel : c'est à nous de le lire dans la
        conversation. Notre modèle raisonne, appelle les outils, et ce qu'il rend est
        donné à dire à l'assistante. Elle garde la parole tant que rien ne revient : un
        cerveau en panne rend donc lui aussi une phrase."""
        deja = len(self.outils_appeles)
        durees: list = []
        debut = time.monotonic()
        try:
            texte = await asyncio.wait_for(self._raisonner(durees), timeout=_DELAI_DU_CERVEAU)
        except Exception as exc:
            logger.warning(f"[gpt-live] le cerveau n'a pas rendu son travail ({type(exc).__name__})")
            texte = ""
        if not texte:
            # Un outil encore en train d'écrire quand le délai est tombé finit son travail
            # (`_executer`) : on l'attend un instant, pour dire au client ce qui est vrai.
            if self._outils_en_cours - {asyncio.current_task()}:
                await asyncio.wait(self._outils_en_cours - {asyncio.current_task()}, timeout=3)
            faits = annonce.ecritures(self.outils_appeles[deja:]) + self._refus_appliques(deja)
            if faits:
                # Le modèle n'a pas rendu sa phrase, mais l'écriture est faite : dire
                # « rappelez » ferait réserver le client une seconde fois.
                texte = ("Voici ce qui est fait : " + ", ".join(_FAIT[nom] for nom in dict.fromkeys(faits))
                         + ". Dis-le simplement au client, puis demande s'il veut autre chose.")
            elif question := self._question_refusee(deja):
                texte = self._a_reposer(question)
            else:
                texte = ("Le travail demandé n'a pas pu être fait. Dis-le simplement au client, sans "
                         "inventer de raison, et propose-lui de rappeler dans quelques minutes.")
        dementi = self._dementi(texte, deja)
        refus = [f"{o['nom']} : {motif[:200]}" for o in self.outils_appeles[deja:]
                 if (motif := llm.motif_de_refus(o["resultat"]))]
        self.delegations.append({
            "t_ms": int((time.monotonic() - self._debut) * 1000),
            "outils": [o["nom"] for o in self.outils_appeles[deja:]],
            # Pourquoi un outil a dit non (ASSISTANTE-216) : sans cela, un appel qui tourne en
            # rond ne s'explique pas après coup.
            **({"refus": refus} if refus else {}),
            # La durée du travail, et celle de chaque génération demandée au modèle (None :
            # restée sans réponse) : le 09/10/2026, rien ne disait où le temps était passé.
            "ms": int((time.monotonic() - debut) * 1000), "generations_ms": durees[:12],
            "rendu": texte[:300], "dementi": bool(dementi)})
        if dementi:
            logger.warning(f"[gpt-live] appel {self.call_sid} : le cerveau annonce un enregistrement "
                           "qu'aucun outil n'a fait, phrase remplacée")
            texte = dementi
        await self.session.send(_evenement("session.commentary.append", delegation_id=delegation_id,
                                           content=texte[:1800]))

    def _refus_appliques(self, deja: int) -> list[str]:
        """« stop_recording » quand l'audio s'est réellement arrêté pendant ce travail
        (ASSISTANTE-202) : ce n'est pas une écriture au sens d'`annonce`, mais le client
        doit l'entendre."""
        return [o["nom"] for o in self.outils_appeles[deja:] if o["nom"] == "stop_recording"
                and '"recording_stopped"' in str(o.get("resultat") or "")]

    def _question_refusee(self, deja: int) -> Optional[str]:
        """Le récapitulatif à dire quand ce travail s'est vu refuser l'écriture faute d'accord
        reconnu : c'est une question à poser, pas une panne à annoncer."""
        refusee = next((o for o in reversed(self.outils_appeles[deja:])
                        if o["nom"] in ("create_reservation", "create_order")
                        and accord.est_un_refus(o["resultat"])), None)
        if refusee is None:
            return None
        if refusee["nom"] == "create_order":
            # Le total est celui du serveur : lui seul sait écrire ce récapitulatif.
            return json.loads(refusee["resultat"])["recapitulatif"]
        return accord.question(refusee["arguments"])

    @staticmethod
    def _a_reposer(question: str) -> str:
        return ("Rien n'est enregistré. Ne dis surtout pas que c'est fait. Pose cette seule question au "
                f"client, dans sa langue : « {question} » Quand il aura répondu oui, confie de nouveau ce travail.")

    def _dementi(self, texte: str, deja: Optional[int] = None) -> Optional[str]:
        """Le cerveau rend « c'est enregistré » alors qu'aucun outil n'a rien enregistré de
        tout l'appel : ce n'est pas donné à dire. Le serveur sait ce qui est écrit, le
        modèle le suppose (ASSISTANTE-137, appel 265 du 08/10/2026)."""
        if not annonce.phrase_d_annonce(texte) or annonce.expliquee(self.outils_appeles):
            return None
        if any(d["dementi"] for d in self.delegations):
            # Deuxième fois dans le même appel : on ne tourne pas en rond avec le client.
            return (f"{self._quoi} n'a pas pu être enregistrée. Dis-le simplement au client, sans "
                    "inventer de raison, et propose-lui de rappeler dans quelques minutes.")
        # Appels 349 à 351, 30/12/2026 : « tu l'enregistres maintenant » après un refus d'accord
        # refaisait le même appel, refusé de même, et le client était prié de rappeler.
        question = self._question_refusee(deja) if deja is not None else None
        if question:
            return self._a_reposer(question)
        return (f"Rien n'a été enregistré : {self._quoi[0].lower() + self._quoi[1:]} n'existe pas encore. Ne dis surtout pas "
                "qu'elle est faite. Dis au client que tu l'enregistres maintenant, et confie de "
                "nouveau ce travail.")

    @property
    def _quoi(self) -> str:
        """Ce que le client attend, quand on ne sait pas laquelle des deux il a demandée."""
        return "La réservation ou la commande" if _prend_des_commandes(self.tenant) else "La réservation"

    def _constat_commande(self) -> str:
        return (" Pour une commande à emporter confirmée, appelle create_order."
                if _prend_des_commandes(self.tenant) else "")

    def _annonce_a_reprendre(self, tours: list[dict]) -> Optional[str]:
        """La phrase FINIE par laquelle la voix vient d'annoncer un enregistrement que rien
        n'explique, ou None. Seules les phrases closes par « . », « ! » ou « ? » comptent :
        « C'est bien enregistré » ou « C'est bien enregistré… » peut encore devenir une
        question."""
        if not tours or tours[-1]["role"] != "assistant" or annonce.expliquee(self.outils_appeles):
            return None
        dit = tours[-1]["content"]
        fin = max(dit.rfind(signe) for signe in ".!?")
        return annonce.phrase_d_annonce(dit[:fin + 1]) if fin >= 0 else None

    async def _reprendre_une_annonce_sans_trace(self) -> None:
        """La voix dit « c'est enregistré » d'elle-même, sans rien avoir confié : le serveur
        la reprend tout de suite, pendant que le client est encore en ligne. Le démenti
        (`_dementi`) ne voit que ce que rend le cerveau, et `a_verifier` ne prévient le
        restaurateur qu'une fois l'appel fini : le 16/11/2026 (recette, T17), le client
        a raccroché en croyant sa table réservée (ASSISTANTE-193).

        Ce qui part vers la voix hors d'un travail confié est un propos qu'elle dit MOT POUR
        MOT (c'est ainsi que passe l'accueil) : on ne lui envoie donc que des phrases pour
        le client, jamais une consigne. Le travail, c'est le serveur qui le fait faire au
        cerveau (`_enregistrer_apres_reprise`), sans attendre qu'elle veuille le confier.

        Pas pendant un travail en cours : son résultat arrive, et c'est lui qui fait foi.
        Deux reprises au plus par appel, une par phrase : on ne tourne pas en rond."""
        if self._outils_en_cours or len(self.reprises) >= 2:
            return
        tours = self.transcription()
        phrase = self._annonce_a_reprendre(tours)
        if not phrase or any(r["tour"] == len(tours) - 1 for r in self.reprises):
            return
        reprise = {"t_ms": int((time.monotonic() - self._debut) * 1000),
                   "tour": len(tours) - 1, "phrase": phrase[:200], "outils": []}
        self.reprises.append(reprise)
        logger.warning(f"[gpt-live] appel {self.call_sid} : la voix annonce un enregistrement "
                       "qu'aucun outil n'a fait, reprise")
        if len(self.reprises) > 1 or any(d["dementi"] for d in self.delegations):
            await self._dire(_PAS_PU_ENREGISTRER)
            return
        await self._dire(_PARDON_JE_VERIFIE)
        tache = asyncio.create_task(self._enregistrer_apres_reprise(reprise))
        self._outils_en_cours.add(tache)
        tache.add_done_callback(self._outils_en_cours.discard)

    async def _enregistrer_apres_reprise(self, reprise: dict) -> None:
        """Le cerveau reprend la conversation, avec le constat que rien n'est écrit. Ce qui
        est dit ensuite au client est décidé par ce que les outils ont FAIT, pas par le
        texte du cerveau, qui serait lu tel quel."""
        deja = len(self.outils_appeles)
        texte = ""
        try:
            texte = await asyncio.wait_for(self._raisonner(), timeout=_DELAI_DU_CERVEAU)
        except Exception as exc:
            logger.warning(f"[gpt-live] après une reprise, le cerveau n'a pas rendu son travail "
                           f"({type(exc).__name__})")
        reprise["outils"] = [o["nom"] for o in self.outils_appeles[deja:]]
        reprise["rendu"] = (texte or "")[:300]
        # Le travail est fini : ce que la voix dira ensuite doit pouvoir être repris à
        # son tour, sans attendre que la tâche soit retirée après coup.
        self._outils_en_cours.discard(asyncio.current_task())
        # `expliquee` couvre aussi la réservation RETROUVÉE : la voix parlait d'une table
        # qui existait déjà, et c'est vrai.
        if annonce.expliquee(self.outils_appeles):
            await self._dire(_C_EST_BIEN_NOTE)
            return
        # Refusée faute de récapitulatif reconnu : poser la question, pas « rappelez ».
        await self._dire(self._question_refusee(deja) or _PAS_PU_ENREGISTRER)

    async def _dire(self, texte: str) -> None:
        await self.session.send(_evenement("session.commentary.append", delegation_id=None,
                                           content=texte))

    def a_verifier(self) -> Optional[dict]:
        """L'assistante a annoncé au client un enregistrement que rien n'explique dans ce
        que les outils ont fait : le restaurateur doit le savoir (`annonce.sans_trace`)."""
        dit = self.transcription()
        phrase = annonce.sans_trace(dit, self.outils_appeles)
        if not phrase and any(d["dementi"] for d in self.delegations):
            # Après un démenti, on lui a fait dire qu'elle enregistrait : si rien n'a suivi
            # (elle n'a pas reconfié le travail, le client a raccroché), il attend sa table.
            phrase = annonce.promesse_sans_suite(dit, self.outils_appeles)
        return {"motif": annonce.MOTIF, "phrase": phrase[:200]} if phrase else None

    def _demande_au_cerveau(self) -> str:
        """La conversation telle qu'elle s'est dite, et ce que les outils ont déjà rendu
        pendant cet appel : le cerveau repart de là à chaque fois."""
        lignes = ["Voici l'appel en cours, tel qu'il a été entendu :"]
        for tour in self.transcription():
            lignes.append(("Client : " if tour["role"] == "user" else "Assistante : ") + tour["content"])
        if self.outils_appeles:
            lignes.append("")
            lignes.append("Outils déjà appelés pendant cet appel :")
            # 1 500 caractères : deux commandes retrouvées avec leurs options dépassent 600, et un
            # plat coupé serait un plat inventé (ASSISTANTE-216).
            for outil in self.outils_appeles:
                lignes.append(f"- {outil['nom']}({json.dumps(outil['arguments'], ensure_ascii=False)}) "
                              f"→ {str(outil.get('resultat'))[:1500]}")
        if any(d["dementi"] for d in self.delegations):
            lignes.append("")
            lignes.append("Constat du serveur : RIEN n'est enregistré pour cet appel à cet instant. Si le "
                          "client a confirmé sa réservation, appelle create_reservation maintenant."
                          + self._constat_commande())
        elif self.reprises and not annonce.expliquee(self.outils_appeles):
            # La voix a annoncé seule : une table que le client vient de confirmer, ou une
            # réservation qui existait déjà et dont il demandait des nouvelles.
            lignes.append("")
            lignes.append("Constat du serveur : l'assistante vient d'annoncer un enregistrement, mais RIEN "
                          "n'est enregistré pour cet appel. Si le client a confirmé une nouvelle "
                          "réservation, appelle create_reservation maintenant ; s'il parlait d'une "
                          "réservation déjà faite, appelle find_reservation." + self._constat_commande())
        lignes.append("")
        lignes.append("L'assistante vocale te confie la suite : fais ce que le client vient de demander.")
        return "\n".join(lignes)

    async def _raisonner(self, durees: Optional[list] = None) -> str:
        """Un tour de notre modèle (`llm.MODEL`), outils compris — la même boucle que
        `llm.respond`, sur la conversation entendue."""
        from .bot import llm_extra_body

        client = llm.get_client()
        messages = [{"role": "system", "content": self.consignes_du_cerveau},
                    {"role": "user", "content": self._demande_au_cerveau()}]
        # Ce que le cerveau a lu, et rien d'autre : `run_tool` refuse un couvert ou une
        # heure qui n'y figurent pas (ASSISTANTE-91). L'appel direct d'un outil par la voix
        # temps réel n'est pas vérifié : la transcription du client peut y arriver après lui.
        entendu = "\n".join(t["content"] for t in self.transcription())
        message = None
        for _ in range(llm.MAX_TOOL_ROUNDS):
            reponse = await self._generation(client, messages, llm_extra_body(), durees)
            self._noter_jetons_du_cerveau(getattr(reponse, "usage", None))
            message = reponse.choices[0].message
            if not message.tool_calls:
                break
            messages.append({"role": "assistant", "content": message.content, "tool_calls": [
                {"id": a.id, "type": "function",
                 "function": {"name": a.function.name, "arguments": a.function.arguments}}
                for a in message.tool_calls]})
            for a in message.tool_calls:
                try:
                    arguments = json.loads(a.function.arguments or "{}")
                except ValueError:
                    arguments = {}
                resultat = await self._executer(a.function.name,
                                                arguments if isinstance(arguments, dict) else {},
                                                entendu)
                messages.append({"role": "tool", "tool_call_id": a.id, "content": resultat})
        return (getattr(message, "content", None) or "").strip()

    async def _generation(self, client, messages: list, extra: dict, durees: Optional[list] = None):
        """Une réponse de notre modèle, redemandée si elle ne revient pas ou si le
        fournisseur échoue. Rien n'est rejoué deux fois : un outil ne s'exécute qu'une fois
        la réponse reçue, donc après cette fonction."""
        for essai in range(1, _ESSAIS_PAR_GENERATION + 1):
            debut = time.monotonic()
            try:
                reponse = await asyncio.wait_for(client.chat.completions.create(
                    model=llm.MODEL, tools=llm._openai_tools(self.tenant), messages=messages,
                    # Dix plats avec leurs options dépassent 400 jetons : l'appel d'outil serait coupé.
                    max_tokens=1000 if _prend_des_commandes(self.tenant) else 400,
                    **extra), timeout=_delai_generation())
            except asyncio.CancelledError:
                if durees is not None:
                    durees.append(None)      # le délai du travail entier est tombé pendant celle-ci
                raise
            except Exception as exc:
                if durees is not None:
                    durees.append(None)
                logger.warning(f"[gpt-live] appel {self.call_sid} : génération du cerveau sans réponse "
                               f"({type(exc).__name__}, {time.monotonic() - debut:.1f} s, essai {essai})")
                if essai == _ESSAIS_PAR_GENERATION:
                    raise
                continue
            if durees is not None:
                durees.append(int((time.monotonic() - debut) * 1000))
            return reponse

    def _noter_jetons_du_cerveau(self, usage) -> None:
        if usage is None:
            return
        details = getattr(usage, "prompt_tokens_details", None)
        self.jetons["generations"] += 1
        self.jetons["jetons_entree"] += int(getattr(usage, "prompt_tokens", 0) or 0)
        self.jetons["jetons_cache"] += int(getattr(details, "cached_tokens", 0) or 0)
        self.jetons["jetons_sortie"] += int(getattr(usage, "completion_tokens", 0) or 0)
        cout = getattr(usage, "cost", None)
        if isinstance(cout, (int, float)):       # ce qu'OpenRouter dit avoir facturé, s'il le dit
            self.cout_annonce = (self.cout_annonce or 0.0) + float(cout)

    async def _executer(self, nom: str, arguments: dict,
                        conversation: Optional[str] = None) -> str:
        """Exécute l'outil, à l'abri d'une annulation : le délai du travail confié peut
        tomber pendant une écriture (les essais du cerveau la repoussent vers la fin). La
        réservation serait alors créée sans que l'appel en garde la trace."""
        tache = asyncio.ensure_future(self._executer_jusqu_au_bout(nom, arguments, conversation))
        self._outils_en_cours.add(tache)
        tache.add_done_callback(self._outils_en_cours.discard)
        return await asyncio.shield(tache)

    async def _executer_jusqu_au_bout(self, nom: str, arguments: dict,
                                      conversation: Optional[str] = None) -> str:
        try:
            # Sans `conversation` (outil appelé par la voix elle-même), rien n'est vérifié :
            # la transcription du client peut arriver après l'appel.
            resultat = await llm.run_tool(self.tenant, nom, arguments, self.caller_number,
                                          self.call_id, conversation,
                                          self._echanges() if conversation is not None else None)
        except Exception as exc:
            resultat = f"Erreur outil {nom}: {exc}"
        self.outils_appeles.append({"nom": nom, "arguments": arguments, "resultat": resultat,
                                    # Le tour en cours : ce qui a été dit avant ne compte plus
                                    # après une commande annulée puis refusée (`annonce`).
                                    "tour": max(0, len(self.transcription()) - 1)})
        if nom in ("create_reservation", "create_order", "cancel_reservation", "cancel_order"):
            if accord.est_un_refus(resultat):
                self._refus_d_accord = (len(self.fragments), str(resultat))
                logger.info(f"[gpt-live] appel {self.call_sid} : {nom} refusé, le client n'a pas "
                            "encore répondu à la question")
            elif nom.startswith("cancel_") and llm.motif_de_refus(resultat) is None:
                self._annulations.append((len(self.fragments), str(resultat)))
            try:
                reference = json.loads(resultat).get("reservation_id")
                if reference and nom == "create_reservation":
                    self.reservations.append(reference)
            except (ValueError, TypeError, AttributeError):
                pass
        return resultat

    def _echanges(self) -> list[dict]:
        """L'échange pour `accord.donne`, le dernier refus d'accord à la place où il est tombé."""
        reperes = sorted(self._annulations + ([self._refus_d_accord] if self._refus_d_accord else []),
                         key=lambda r: r[0])
        echanges, depuis = [], 0
        for ou, resultat in reperes:
            echanges += [*self.transcription(self.fragments[depuis:ou]), {"role": "tool", "content": resultat}]
            depuis = ou
        return echanges + self.transcription(self.fragments[depuis:])

    def _noter_jetons(self, usage) -> None:
        if not isinstance(usage, dict):
            return
        self.jetons["generations"] += 1
        self.jetons["jetons_entree"] += int(usage.get("input_tokens") or 0)
        self.jetons["jetons_cache"] += int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)
        self.jetons["jetons_sortie"] += int(usage.get("output_tokens") or 0)

    # -- Ce qui reste de l'appel ----------------------------------------------------------

    def brancher_l_enregistreur(self, enregistreur) -> None:
        """Au refus de l'appelant (ASSISTANTE-202), le cinquième de seconde gardé en tampon
        par piste est écrit avant l'arrêt : il a été dit avant le refus."""
        self.enregistreur = enregistreur
        enregistreur.avant_refus(self.vider_les_tampons)

    def _enregistrer(self, piste: str, charge_b64: str) -> None:
        if self.enregistreur is None:
            return
        try:
            son = base64.b64decode(charge_b64)
            maintenant = self._horloge()
            if piste == "appelant":
                # Twilio envoie 20 ms toutes les 20 ms depuis le décroché, silences compris :
                # la trame qui finit à l'octet N a été dite N/8000 s après le décroché. La
                # plus ponctuelle de toutes dit donc quand il a eu lieu — celles qui ont
                # attendu (pendant l'ouverture de la session, ou un à-coup) ne le reculent pas.
                decroche = maintenant - (self._ecrits["appelant"] + len(son)) / _OCTETS_PAR_SECONDE
                if self._decroche is None or decroche < self._decroche:
                    self._decroche = decroche
            elif self._decroche is not None:
                # Les deux fichiers sont rejoués côte à côte depuis leur premier octet, et
                # OpenAI n'envoie rien tant que la session s'ouvre et que l'accueil se
                # prépare. Sans ce calage, sa voix était collée au début du fichier : à la
                # réécoute, l'assistante répondait avant la question (Helmi, 04/10/2026 ;
                # mesuré : 2,5 s d'avance au premier mot, 4 s en fin d'appel). On fait ce que
                # fait la ligne : un son est joué à son arrivée, ou à la suite du précédent.
                retard = round((maintenant - self._decroche) * _OCTETS_PAR_SECONDE) - self._ecrits["assistante"]
                if retard > 0:
                    son = _SILENCE_ULAW * retard + son
                # Le flux d'OpenAI est continu : un son arrivé d'un bloc après un à-coup
                # n'est jamais rattrapé, la ligne le joue à la suite et tout ce que dit
                # l'assistante ensuite est entendu d'autant plus tard. On le mesure.
                self.file_de_la_ligne["fin"] = max(0, -retard)
                self.file_de_la_ligne["max"] = max(self.file_de_la_ligne["max"], -retard)
            self._ecrits[piste] += len(son)
            tampon = self._tampons[piste]
            tampon += son
            if len(tampon) >= _TRANCHE_ENREGISTREMENT:
                self.enregistreur.ecrire(piste, ulaw.decoder(bytes(tampon)))
                tampon.clear()
        except Exception:  # noqa: S110 — l'enregistrement ne doit jamais faire échouer un appel
            pass

    def vider_les_tampons(self) -> None:
        """La dernière fraction de seconde de chaque piste, avant de fermer les fichiers."""
        if self.enregistreur is None:
            return
        for piste, tampon in self._tampons.items():
            if tampon:
                self.enregistreur.ecrire(piste, ulaw.decoder(bytes(tampon)))
                tampon.clear()

    def tours(self, fragments: Optional[list[dict]] = None) -> list[dict]:
        """Les fragments regroupés en tours : même locuteur, moins de 0,8 s d'écart."""
        tours: list[dict] = []
        for f in self.fragments if fragments is None else fragments:
            dernier = tours[-1] if tours else None
            proche = (dernier is not None and dernier["role"] == f["role"]
                      and (f["debut"] is None or dernier["fin"] is None
                           or f["debut"] - dernier["fin"] <= _ECART_DE_TOUR_MS))
            if proche:
                dernier["texte"] += f["texte"]
                dernier["fin"] = f["fin"] if f["fin"] is not None else dernier["fin"]
            else:
                tours.append(dict(f))
        return tours

    def transcription(self, fragments: Optional[list[dict]] = None) -> list[dict]:
        return [{"role": t["role"], "content": " ".join(t["texte"].split())}
                for t in self.tours(fragments) if t["texte"].strip()]

    def blancs_ms(self) -> list[int]:
        """Le silence entre la fin d'une phrase du client et le début de la réponse, tour
        par tour : la mesure qui se compare au pipeline habituel (`turn_latencies`)."""
        blancs = []
        tours = self.tours()
        for avant, apres in itertools.pairwise(tours):
            if (avant["role"] == "user" and apres["role"] == "assistant"
                    and avant["fin"] is not None and apres["debut"] is not None
                    and apres["debut"] > avant["fin"]):
                blancs.append(int(apres["debut"] - avant["fin"]))
        return blancs

    def premiere_parole_ms(self) -> Optional[int]:
        """Quand l'assistante a commencé à parler, sur la ligne de temps de la session."""
        debuts = [f["debut"] for f in self.fragments
                  if f["role"] == "assistant" and f["debut"] is not None]
        return int(min(debuts)) if debuts else None

    def _file_ms(self, quand: str) -> Optional[int]:
        if self.enregistreur is None or self._decroche is None:
            return None
        return round(self.file_de_la_ligne[quand] * 1000 / _OCTETS_PAR_SECONDE)

    def journal(self, etat_enregistrement: dict) -> dict:
        """Le journal de bord, dans la forme que l'admin sait lire (voice/journal.py)."""
        blancs = self.blancs_ms()
        return {
            "version": 2, "tronque": False, "enregistrement": etat_enregistrement or {},
            "accueil": {"premiere_parole_ms": self.premiere_parole_ms(),
                        "relance": self.accueil_relance}, "langue": None,
            "voix": {"fournisseur": FOURNISSEUR, "modele": MODELE,
                     "voix": personnages.de(self.tenant).voix_id or voix(),
                     "arriere_plan": modele_arriere(),
                     "cerveau": "openai" if modele_openai() else "le nôtre"},
            "consommation": {**self.jetons, "secondes_voix": self.secondes_voix,
                             "cout_cerveau_annonce": self.cout_annonce},
            "compteurs": {"blanc_median_ms": sorted(blancs)[len(blancs) // 2] if blancs else None,
                          "outils": len(self.outils_appeles),
                          # Pas de mesure sans enregistrement : c'est lui qui tient l'horloge.
                          "file_ligne_max_ms": self._file_ms("max"),
                          "file_ligne_fin_ms": self._file_ms("fin")},
            "tours": [], "evenements": [],
            # Ce que le cerveau a rendu à la voix, travail par travail : le 08/10/2026, rien
            # ne permettait de dire lequel des deux modèles avait annoncé à tort.
            "delegations": self.delegations[-40:],
            "reprises": self.reprises,
            **({"a_verifier": constat} if (constat := self.a_verifier()) else {}),
        }


async def run_live(websocket, session, stream_sid: str, call_sid: Optional[str], tenant: Tenant,
                   caller_number: Optional[str] = None, call_id: Optional[int] = None,
                   prompt_systeme: str = "") -> None:
    """Sert l'appel avec la session déjà ouverte, puis le clôt au journal."""
    from .. import calls as calls_mod
    from .enregistrement import Enregistreur

    appel = Appel(websocket, session, stream_sid, call_sid, tenant, caller_number, call_id,
                  prompt_systeme)
    enregistreur = Enregistreur(tenant.id, call_id)
    if await enregistreur.demarrer():
        appel.brancher_l_enregistreur(enregistreur)
    texte_accueil = accueil(tenant)
    appel._debut = time.monotonic()      # le délai de relance court à partir de l'accueil demandé
    await session.send(_evenement("session.commentary.append", delegation_id=None,
                                  content=texte_accueil))
    logger.info(f"[gpt-live] appel {call_sid} (établissement {tenant.id}) : voix « {personnages.de(tenant).voix_id or voix()} », "
                f"arrière-plan {modele_arriere()}")
    taches = [asyncio.create_task(appel.ecouter_twilio()),
              asyncio.create_task(appel.ecouter_la_session())]
    erreur: Optional[BaseException] = None
    try:
        finies, _ = await asyncio.wait(taches, return_when=asyncio.FIRST_COMPLETED)
        erreur = next((t.exception() for t in finies if not t.cancelled() and t.exception()), None)
    finally:
        for tache in taches:
            tache.cancel()
        await asyncio.gather(*taches, return_exceptions=True)
        if appel._outils_en_cours:
            # Un outil en train d'écrire (une réservation) finit son travail : l'annuler
            # ici laisserait au journal un appel sans la réservation qu'il vient de créer.
            _, restants = await asyncio.wait(appel._outils_en_cours, timeout=5)
            for tache in restants:
                tache.cancel()
        await _fermer(session, appel)
        etat = {}
        try:
            appel.vider_les_tampons()
            await enregistreur.fermer()
            etat = enregistreur.etat()
        except Exception as exc:
            logger.warning(f"[gpt-live] fermeture de l'enregistrement KO (sans conséquence): {exc}")
        if call_sid:
            try:
                from .bot import _octets_enregistres

                identifiant = await asyncio.to_thread(
                    calls_mod.finish_call, call_sid, "completed", appel.transcription() or None,
                    appel.reservations[0] if appel.reservations else None,
                    appel.blancs_ms() or None, appel.journal(etat), _octets_enregistres(etat))
                from .. import resume

                resume.planifier(identifiant)
                _prevenir_si_annonce_sans_trace(appel, identifiant)
            except Exception as exc:
                logger.warning(f"[gpt-live] clôture au journal KO (sans conséquence): {exc}")
    if erreur is not None:
        # La session est tombée en cours d'appel : main.py passe le client au restaurant.
        raise erreur
    if appel.raccroche_par_nous:
        try:
            await websocket.close()
        except RuntimeError:
            pass


def _prevenir_si_annonce_sans_trace(appel: Appel, identifiant: Optional[int]) -> None:
    """Le client est reparti en croyant sa table réservée : le restaurant reçoit de quoi
    le rappeler. Accessoire à l'appel, donc muet en cas d'échec."""
    constat = appel.a_verifier()
    if not constat:
        return
    logger.warning(f"[gpt-live] appel {appel.call_sid} : enregistrement annoncé au client, rien "
                   f"d'enregistré (« {constat['phrase'][:80]} »)")
    from .. import notifications

    notifications.planifier(appel.tenant, "annonce_sans_trace", {
        "phrase": constat["phrase"], "caller_number": appel.caller_number, "appel_id": identifiant})


async def _fermer(session, appel: Appel) -> None:
    """Demande la fermeture et attend le décompte final des secondes, sans s'éterniser."""
    try:
        await session.send(_evenement("session.close"))
        fin = time.monotonic() + 2.0
        while time.monotonic() < fin:
            evt = json.loads(await asyncio.wait_for(session.recv(), timeout=max(0.05, fin - time.monotonic())))
            if evt.get("type") == "session.closed":
                appel._noter_usage(evt.get("usage"))
                break
    except Exception:  # noqa: S110 — fermeture au mieux, l'appel est déjà fini
        pass
    try:
        await session.close()
    except Exception:  # noqa: S110 — fermeture au mieux, l'appel est déjà fini
        pass
