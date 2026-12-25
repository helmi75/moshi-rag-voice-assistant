"""Pipeline vocal streaming : Twilio Media Streams + Pipecat.

Un seul assemblage : Deepgram (nova-3, décroché bilingue) pour entendre, le LLM via
OpenRouter pour comprendre et agir (llm.py), la voix Voxtral de Mistral (son API) pour parler. Les moteurs locaux — Pocket TTS, Kyutai TTS/STT en PyTorch, Cartesia —
ont été retirés le 18/09/2026 (tag `archive/moteurs-locaux`) : trois moteurs à maintenir
pour un seul en production, et `torch` dans l'image par défaut. Le cerveau métier
(llm.py, tenants.py) ignore toujours le transport.

Les imports Pipecat sont faits à l'intérieur des fonctions : ils sont lourds, et les tests
qui ne construisent pas de pipeline n'ont pas à les payer.
"""
import asyncio
import json
import os
import re
from typing import Optional

from loguru import logger

from .. import a_emporter, db, llm, renvoi, taches, twilio_region
from ..tenants import Tenant
from .rattrapage import PARDON, pardon


def texte_de_la_conversation(context) -> Optional[str]:
    """Ce que le client et l'assistante se sont dit, pour `llm.run_tool` (ASSISTANTE-91).

    Ni le prompt système, qui cite les horaires et rendrait toute heure « dite », ni les
    résultats d'outils, que le client n'a pas entendus. Un contexte illisible rend None :
    la vérification saute plutôt que de bloquer une réservation."""
    try:
        morceaux = []
        for message in context.get_messages():
            # Un message propre à un fournisseur (`LLMSpecificMessage`) n'est pas un dict :
            # on le saute, plutôt que de couper la vérification pour tout l'appel.
            if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
                continue
            contenu = message.get("content")
            if isinstance(contenu, str):
                morceaux.append(contenu)
            elif isinstance(contenu, list):
                morceaux += [p.get("text", "") for p in contenu
                             if isinstance(p, dict) and p.get("type") == "text"]
        return "\n".join(m for m in morceaux if m)
    except Exception:
        return None


def echanges_de_la_conversation(context) -> Optional[list[dict]]:
    """Les mêmes propos tour par tour, pour `accord.donne` (ASSISTANTE-206) : qui a parlé
    après quoi. Les résultats d'outils y restent, sous le rôle `tool` : c'est là que se lit
    un refus déjà opposé. Illisible : None, et la vérification saute."""
    try:
        tours = []
        for message in context.get_messages():
            if not isinstance(message, dict) or message.get("role") not in ("user", "assistant", "tool"):
                continue
            contenu = message.get("content")
            if isinstance(contenu, list):
                contenu = " ".join(p.get("text", "") for p in contenu
                                   if isinstance(p, dict) and p.get("type") == "text")
            if isinstance(contenu, str) and contenu:
                tours.append({"role": message["role"], "content": contenu})
        return tours
    except Exception:
        return None


def brancher_le_refus(enregistreur, audiobuffer) -> None:
    """Au refus de l'appelant (ASSISTANTE-202), le tampon de Pipecat (jusqu'à dix secondes)
    est vidé dans les fichiers, puis il cesse d'enregistrer. Sans ce vidage, la phrase même
    du refus, dite avant lui, serait perdue ; après lui, plus rien n'arrive au disque."""
    enregistreur.avant_refus(audiobuffer.stop_recording)


def make_tool_handler(
    tenant: Tenant,
    created_reservations: list[int | str] | None = None,
    caller_number: str | None = None,
    call_id: int | None = None,
):
    """Handler Pipecat commun aux outils métier : délègue à llm.run_tool.

    `created_reservations` (journal des appels) : collecte les ids des réservations
    créées pendant l'appel — le handler voit passer tous les résultats d'outils.
    `caller_number` : numéro Twilio de l'appelant, transmis à `run_tool` qui en fait la
    source de vérité — téléphone de la réservation, et surtout autorisation d'accès à une
    réservation existante (#33). L'injection se fait LÀ-BAS et non ici : le webhook SMS
    passe par `llm.respond` sans traverser ce handler, et deux points d'injection
    finiraient par diverger.
    `call_id` : rattache un message pris à l'appel qui l'a produit, pour qu'on puisse
    réécouter ce qui a été dit."""

    async def handle(params):  # params: pipecat FunctionCallParams
        args = dict(params.arguments or {})
        try:
            result = await llm.run_tool(tenant, params.function_name, args,
                                        caller_number, call_id,
                                        texte_de_la_conversation(getattr(params, "context", None)),
                                        echanges_de_la_conversation(getattr(params, "context", None)))
        except Exception as exc:
            result = f"Erreur outil {params.function_name}: {exc}"
        if created_reservations is not None and params.function_name == "create_reservation":
            try:
                import json

                rid = json.loads(result).get("reservation_id")
                if rid:
                    created_reservations.append(rid)
            except (ValueError, TypeError, AttributeError):
                pass  # résultat d'erreur ou format inattendu : pas de lien de résa
        await params.result_callback(result)

    return handle


def build_tts(tenant: Optional[Tenant] = None):
    """Le service TTS de la voix de l'établissement : Marie et ses sœurs, via l'API Voxtral
    de Mistral (HTTPS en flux).

    `tenant` choisit la voix (voices.resolve — la même décision que l'accueil pré-rendu,
    sinon un appel mélangerait deux voix). Une ancienne voix Moshi enregistrée est servie
    par la voix par défaut. Sans clé Mistral on refuse de construire le pipeline : une
    erreur franche vaut mieux qu'un appel muet, et la supervision annonce déjà cette
    absence."""
    from . import voices
    from .voxtral_tts import VoxtralTTSService

    if not voices.voxtral_disponible():
        raise ValueError("MISTRAL_API_KEY manquante : aucune voix à joindre")
    voix = voices.get(voices.resolve(tenant))
    if voix is None:
        # Catalogue relu chez Mistral sans la voix par défaut, ou illisible : avant le
        # retrait de Moshi, ce cas partait vers lui. Une erreur qui dit la cause.
        raise ValueError("voix par défaut absente du catalogue Mistral")
    logger.info(f"Voix Voxtral : {voix.label}")
    return VoxtralTTSService(voix_id=voix.voxtral_id)


def detection_de_langue() -> bool:
    """Vrai si l'appel décroche en bilingue et laisse voice/langue.py fixer la langue.

    Seulement nova-3 — le seul modèle Deepgram qui étiquette chaque mot en `multi` — et
    seulement si DEEPGRAM_LANGUAGE n'impose rien."""
    return (os.getenv("DEEPGRAM_MODEL", "nova-3").strip().startswith("nova-3")
            and not os.getenv("DEEPGRAM_LANGUAGE", "").strip())


def langue_du_rattrapage(detecteur, langue_du_lieu: str) -> str:
    """La langue dans laquelle retranscrire une voix perdue (voice/rattrapage.py).

    Jamais `multi` : sur une phrase courte, le bilingue invente de l'anglais sûr de lui.
    Appel 204 (28/09/2026) : la première phrase de l'appelant, rattrapée en `multi`, est
    revenue « All I have taken, can I assist her name for forward? » à 0,71 de confiance,
    et l'assistante est passée à l'anglais pour rien. Mesuré la veille sur l'appel 199 :
    « Ouais ouais » donne « Well, what? » en `multi`, « Ouais ouais » en `fr`.

    Donc : la langue fixée du STT ; sinon l'anglais s'il est avéré dans l'appel ; sinon
    la langue de l'établissement."""
    if detecteur is not None:
        if detecteur.langue_stt != "multi":
            return detecteur.langue_stt
        if detecteur.langue == "en":
            return "en"
    depart = langue_de_depart(langue_du_lieu)
    return depart if depart != "multi" else langue_du_lieu


def langue_de_depart(language: str) -> str:
    """La langue demandée à Deepgram au décroché."""
    forcee = os.getenv("DEEPGRAM_LANGUAGE", "").strip()
    if forcee:
        return forcee
    return "multi" if detection_de_langue() else language


def build_stt(tenant: Tenant, language: str):
    """Le service STT : Deepgram nova-3 en flux, avec le vocabulaire de l'établissement.

    Kyutai STT a été essayé puis abandonné pour le
    téléphone — dérive vers l'anglais sur du µ-law 8 kHz bruité — et retiré le
    18/09/2026 (tag `archive/moteurs-locaux`)."""
    from pipecat.services.deepgram.stt import DeepgramSTTService, LiveOptions

    # nova-3 : nettement meilleur sur les noms propres au téléphone (validé à
    # l'oreille le 30/07/2026, là où nova-2 écrivait « fouguez » pour Fouquet's).
    model = os.getenv("DEEPGRAM_MODEL", "nova-3").strip()
    boost = vocabulaire(tenant, model)

    # Langue : voir voice/langue.py. On décroche en `multi` — un anglophone est compris
    # dès sa première phrase — puis le détecteur fixe la langue de l'établissement dès
    # qu'elle est avérée. DEEPGRAM_LANGUAGE impose une langue pour tout l'appel et
    # coupe la détection. (Le constat du 30/07/2026, « `fr` ne ponctue pas », ne tient
    # plus : rejouées le 10/09/2026, les pistes des appels 100 à 106 sortent en `fr`
    # ponctuées et avec « 20 heures » ; c'est `multi` qui écrit « vingt heures ».)
    return DeepgramSTTService(
        api_key=os.getenv("DEEPGRAM_API_KEY", ""),
        live_options=LiveOptions(
            model=model,
            language=langue_de_depart(language),
            # smart_format : dates/nombres proprement formatés (« 20 h » plutôt que
            # « vingt heures ») -> le LLM extrait mieux date/heure/couverts.
            smart_format=True,
            # Activé par défaut chez Pipecat : il retire ou remplace les mots jugés
            # grossiers, autant de trous dans ce que le modèle reçoit. Un restaurant
            # n'a rien à censurer, et un client énervé doit être compris tel quel.
            profanity_filter=False,
            **boost,
        ),
    )


def vocabulaire(tenant: Tenant, model: str | None = None) -> dict:
    """Le vocabulaire poussé à Deepgram : le nom de l'établissement + le lexique de la
    réservation. Réduit les transcriptions farfelues sur l'audio téléphone 8 kHz (mots
    inventés à la place de « réservation », noms propres écorchés...). Le flux ET le
    rattrapage (voice/rattrapage.py) s'en servent : un nom rattrapé doit s'écrire
    comme un nom entendu."""
    model = model or os.getenv("DEEPGRAM_MODEL", "nova-3").strip()
    name_words = [w for w in (tenant.name or "").replace("'", " ").split() if len(w) > 2]
    lexicon = [
        ("réservation", 3), ("réserver", 3), ("couverts", 2), ("personnes", 2),
        ("table", 2), ("midi", 1), ("soir", 1), ("demain", 1),
        ("allergie", 2), ("terrasse", 2), ("annuler", 2),
        # Ajoutés le 01/09/2026 après trois appels réels : « je voudrais annuler »
        # est revenu en « je voudrais l'abuler », et il a fallu TROIS relances avant
        # qu'elle comprenne. Trois relances, c'est le moment où un client raccroche.
        ("annulation", 3), ("modifier", 2), ("décaler", 2), ("changer", 2),
        ("confirmation", 2), ("réservé", 2),
    ]
    extra = [k.strip() for k in os.getenv("DEEPGRAM_KEYWORDS", "").split(",") if k.strip()]
    if model.startswith("nova-3"):
        # nova-3 a REMPLACÉ `keywords` par `keyterm` (termes nus, sans pondération).
        # Lui envoyer `keywords` renvoie un HTTP 400 « Keywords are not supported
        # for Nova-3 » : le STT ne démarre pas et TOUS les appels sont muets.
        # Contrat vérifié contre l'API Deepgram le 30/07/2026.
        boost = {"keyterm": name_words + [w for w, _ in lexicon]
                 + [k.split(":")[0] for k in extra]}
    else:
        return {"keywords": [f"{w}:5" for w in name_words]
                + [f"{w}:{n}" for w, n in lexicon] + extra}
    return boost


def amorce_assistante(tenant: Tenant) -> list[dict]:
    """Ce que l'assistante a DÉJÀ dit et que le pipeline n'inscrira pas tout seul.

    Règle : on pré-inscrit au contexte **uniquement ce qui ne traverse pas le
    pipeline**. L'accueil pré-rendu part par `output_transport.send_audio()` droit vers
    Twilio — aucun processeur ne le voit passer, c'est donc à nous de l'inscrire, sinon
    le modèle re-salue un client déjà salué.

    La phrase de reprise (« Merci d'avoir patienté, je vous écoute »), elle, est dite
    par le TTS DU pipeline : l'agrégateur assistant l'inscrit tout seul. L'inscrire ici
    aussi la faisait figurer DEUX fois — dans le contexte du modèle et dans la
    transcription rendue au restaurateur (appels 138, 140 et 141 du 20/09/2026).

    Sans WAV en cache, l'accueil passe lui aussi par le pipeline (repli TTS de
    `jouer_intro`) : on n'inscrit alors rien du tout.
    """
    from . import greeting

    if not greeting.pre_rendu_possible(tenant) or not (tenant.greeting or "").strip():
        return []
    if greeting.cached_greeting_path(tenant) is None:
        return []
    return [{"role": "assistant", "content": tenant.greeting}]


# Formules par lesquelles l'assistante prend congé (registre imposé par le prompt
# système). Servent à reconnaître une fin de conversation, jamais à en produire une.
_FORMULES_DE_CONGE = (
    "au revoir", "bonne journée", "bonne soirée", "à bientôt", "au plaisir",
    "excellente journée", "excellente soirée", "bonne fin de journée",
    "bonne fin de soirée", "à très bientôt",
    # Appel en anglais (voice/langue.py) : même règle, autres mots.
    "goodbye", "have a nice day", "have a good day", "have a great day",
    "have a nice evening", "have a good evening", "have a lovely",
)
# En espagnol et en italien (GPT-Live seulement, ASSISTANTE-215), au mot près : « votre pizza
# presto » contient « a presto ». « Buenas noches » salue aussi en décrochant : seulement à la
# fin, après autre chose.
_CONGES_ETRANGERS = re.compile(
    r"\badi[oó]s\b|\bhasta (?:luego|pronto|el|la)\b|\bque tenga (?:un buen|una buena|buen)\b"
    r"|\w.*\bbuenas noches\W*$|\barriveder(?:ci|la)\b|\bbuona (?:giornata|serata)\b|\ba presto\b",
    re.IGNORECASE | re.DOTALL)


def has_taken_leave(transcript: list[dict] | None) -> bool:
    """Le DERNIER tour de l'assistante est-il une prise de congé ?

    Après un « au revoir », le silence du client est normal : il a terminé. Relancer
    « Je vous écoute, que puis-je faire pour vous ? » à ce moment-là est le pire
    moment possible pour parler — c'est ce que faisait la relance d'inactivité.
    On raccroche à la place.

    Ne regarde que le dernier tour de l'assistante : un « bonne journée » prononcé en
    milieu de conversation appartient au passé et ne doit pas clore l'appel.
    """
    for message in reversed(transcript or []):
        if message.get("role") != "assistant":
            continue
        texte = (message.get("content") or "").lower()
        return any(formule in texte for formule in _FORMULES_DE_CONGE) or bool(
            _CONGES_ETRANGERS.search(texte))
    return False


# Relances d'un silence, dans la langue de l'appel. La première était « Je vous écoute,
# que puis-je faire pour vous ? » : en pleine réservation, c'était faire comme si rien
# n'avait été dit. La dernière prend congé : le pipeline raccroche derrière.
_RELANCES = {
    "fr": ("Vous êtes toujours là ?",
           "Je ne vous entends plus. Êtes-vous toujours en ligne ?",
           "Je n'ai plus personne en ligne, je vous souhaite une bonne journée. Au revoir."),
    "en": ("Are you still there?",
           "I can't hear you anymore. Are you still on the line?",
           "There's no one on the line anymore. Have a nice day, goodbye."),
}


# « Je vérifie tout de suite. » … puis RIEN : ni outil, ni question. L'appelant attend
# poliment, l'assistante aussi, et huit secondes plus tard : « Vous êtes toujours là ? ».
# Relevé 8 fois sur 27 relances le 27/09/2026 (appels 184, 187, 194, 196, 198).
_ANNONCES = re.compile(
    r"\b(je vérifie|je vais vérifier|je regarde|je vais regarder|je cherche|"
    r"je vais chercher|je consulte|je dois (?:la |les )?retrouver|besoin de la retrouver|"
    r"un (?:petit )?instant|je transmets|je procède|j'enregistre|je lance|"
    r"let me check|i'll check|i will check|one moment|just a moment|let me look|"
    r"i'm checking)\b",
    re.IGNORECASE)
# Délai avant de relancer le modèle : le temps qu'un appel d'outil parti avec l'annonce
# apparaisse dans le contexte, pas plus — l'appelant est déjà dans le silence.
PROMESSE_DELAI_SECONDES = 1.5
CONSIGNE_PROMESSE = (
    "L'appelant attend en silence : tu as annoncé une action sans la faire. Fais-la "
    "MAINTENANT en appelant l'outil, sans répéter ton annonce.")


def _champ_message(message, nom):
    return message.get(nom) if isinstance(message, dict) else getattr(message, nom, None)


def promesse_en_suspens(messages) -> bool:
    """Le dernier tour de l'assistante ANNONCE une action (« je vérifie »), et aucun
    outil n'a suivi depuis que l'appelant a parlé.

    Rien avant la première parole de l'appelant : l'accueil dit « un instant s'il vous
    plaît », ce n'est pas une promesse. Une annonce qui finit par une question attend
    une réponse, pas un outil."""
    depuis_l_appelant = []
    for message in reversed(list(messages or [])):
        if _champ_message(message, "role") == "user":
            break
        depuis_l_appelant.append(message)
    else:
        return False
    if any(_champ_message(m, "tool_calls") or _champ_message(m, "role") == "tool"
           for m in depuis_l_appelant):
        return False
    for message in depuis_l_appelant:
        contenu = _champ_message(message, "content")
        if _champ_message(message, "role") == "assistant" and isinstance(contenu, str) and contenu.strip():
            texte = contenu.strip()
            return not texte.endswith("?") and bool(_ANNONCES.search(texte))
    return False


def phrases_du_pipeline() -> frozenset[str]:
    """Tout ce que l'assistante dit SANS le modèle : la reprise après l'accueil et les
    relances d'un silence.

    La supervision s'en sert pour distinguer un appel où l'assistante a vraiment
    RÉPONDU d'un appel où seul le décor a fonctionné. Lu ici, à côté des phrases
    elles-mêmes : une relance ajoutée demain y entre sans que personne y pense."""
    from . import greeting

    return frozenset({
        greeting.texte_de_reprise(),
        *greeting.REPRISES_HISTORIQUES,
        *(texte for textes in _RELANCES.values() for texte in textes),
        *PARDON.values(),
    })


def relance(n: int, langue: str | None) -> tuple[str, bool]:
    """La n-ième relance (1, 2, 3…) dans la langue de l'appel, et s'il faut raccrocher
    après l'avoir dite. Langue inconnue → français, la langue de l'accueil."""
    textes = _RELANCES.get((langue or "").split("-")[0].lower(), _RELANCES["fr"])
    n = max(1, n)
    return textes[min(n, len(textes)) - 1], n >= len(textes)


def une_seule_reponse_par_tour(aggregateur) -> bool:
    """Le modèle ne répond qu'une fois par fin de tour, avec TOUT ce que le client a dit.

    Pipecat lance le modèle dès que la fin de tour est pressentie
    (`on_user_turn_inference_triggered`), puis la valide. Les deux arrivent d'ordinaire
    ensemble — mais si l'appelant a repris la parole entre-temps, la validation est
    refusée, le tour reste ouvert, et le modèle a déjà reçu un bout de phrase. Il répond
    à ce bout, puis répond encore à la phrase entière : deux réponses, la première
    prononcée par-dessus le client puis oubliée du contexte. Relevé le 10/09/2026 : 1,27
    génération par fin de tour au lieu d'une.

    On retire l'envoi anticipé et on garde le signal : le texte part au modèle à la
    validation (`_maybe_emit_user_turn_stopped` pousse tout ce qui a été accumulé). Sur
    un tour franc, pressentiment et validation sont consécutifs : aucun délai ajouté.

    Touche l'intérieur de Pipecat (vérifié sur 1.14) : si sa forme change, on le signale et on garde le
    comportement d'origine — un appel qui répond deux fois vaut mieux qu'un appel muet.
    Renvoie True si la correction est en place."""
    controleur = getattr(aggregateur, "_user_turn_controller", None)
    origine = getattr(aggregateur, "_on_user_turn_inference_triggered", None)
    evenement = getattr(controleur, "_event_handlers", {}).get("on_user_turn_inference_triggered")
    if origine is None or evenement is None or origine not in evenement.handlers:
        logger.warning("réponse anticipée : structure de Pipecat inattendue, "
                       "comportement d'origine conservé")
        return False

    # `*_reste` : Pipecat 1.14 passe aussi `speculation` (une inférence anticipée, qu'on ne
    # lance pas plus que l'autre). Sans lui, une TypeError à chaque fin de tour (avalée et
    # journalisée par Pipecat, mais le signal ne partait plus).
    async def _signal_seulement(_controleur, strategie, *_reste):
        await aggregateur._call_event_handler("on_user_turn_inference_triggered", strategie)

    controleur.remove_event_handler("on_user_turn_inference_triggered", origine)
    controleur.add_event_handler("on_user_turn_inference_triggered", _signal_seulement)
    return True


def interruption_strategies():
    """Ce qui autorise le client à couper la parole à l'assistante.

    Par défaut, Pipecat ouvre un tour sur DEUX signaux : le VAD (du SON) ou une
    transcription (des MOTS). C'est la branche VAD qui coupe l'assistante sur un
    souffle, un « mm » ou un bruit de ligne — et comme ce son ne produit aucun mot,
    rien ne repart derrière : le client n'entend pas la fin de la question et croit la
    ligne coupée. Mesuré le 30/07/2026 sur un appel réel : 2 coupures en pleine phrase,
    2 « allô », exactement aux mêmes instants.

    `INTERRUPTION=mots` ne garde que la transcription : l'assistante ne s'arrête que
    si le client a réellement DIT quelque chose. Contrepartie : la coupure attend le
    premier résultat de Deepgram (résultats intermédiaires, donc rapide) au lieu de
    partir au premier son. Sur une ligne trop bruitée pour être transcrite, il vaut
    mieux revenir à `INTERRUPTION=voix`, qui rend la main aux défauts Pipecat.

    Défaut du projet : `mots` (validé à l'oreille le 30/07/2026). Renvoie None quand
    on repasse en `voix`, pour laisser Pipecat décider (VAD + transcription).
    """
    # Seul « voix » rend la main à Pipecat : une faute de frappe ne doit pas ramener
    # silencieusement les coupures sur bruit (même garde-fou que LLM_REASONING).
    if os.getenv("INTERRUPTION", "mots").strip().lower() == "voix":
        return None
    from pipecat.processors.aggregators.llm_response_universal import UserTurnStrategies
    from pipecat.turns.user_start.transcription_user_turn_start_strategy import (
        TranscriptionUserTurnStartStrategy,
    )

    # `stop` laissé à None : Pipecat garde son analyseur de fin de tour (smart-turn v3),
    # celui qui a été réglé à l'oreille. On ne touche QUE l'ouverture du tour.
    return UserTurnStrategies(start=[TranscriptionUserTurnStartStrategy()])


def llm_extra_body() -> dict:
    """Paramètres bruts ajoutés au corps de la requête LLM (champ OpenRouter `extra`).

    Sert à couper le « raisonnement » de Gemini 2.5, activé par défaut chez le
    fournisseur. Au téléphone cette réflexion est du SILENCE PUR : mesuré le
    30/07/2026 sur le tour de confirmation de réservation (8 tirages), la réponse
    passe de 6,16 s de médiane (p90 9,07 s, pointe 11,27 s) à 0,59 s (p90 0,68 s).
    Même modèle, donc aucune perte sur l'extraction date/heure/nom. L'appelant, lui,
    croyait la ligne coupée et disait « allô ».

    Le paramètre DOIT être emballé dans `extra_body` : pipecat déballe ce dict en
    arguments de `AsyncCompletions.create()`, et le SDK OpenAI refuse tout mot-clé
    inconnu — un `reasoning` nu lève TypeError et TOUS les appels deviennent muets.
    Vécu en production le 30/07/2026. `extra_body` est l'échappatoire prévue par le
    SDK pour les champs propres à un fournisseur ; elle traverse jusqu'au corps HTTP.

    `LLM_REASONING=on` rend la main au modèle si un cas complexe le justifie un jour.
    """
    if os.getenv("LLM_REASONING", "off").strip().lower() == "on":
        return {}
    return {"extra_body": {"reasoning": {"max_tokens": 0}}}


def build_function_schemas(tenant: Optional[Tenant] = None):
    """Convertit les outils de l'établissement (schéma neutre) en FunctionSchema Pipecat."""
    from pipecat.adapters.schemas.function_schema import FunctionSchema

    return [
        FunctionSchema(
            name=tool["name"],
            description=tool["description"],
            properties=tool["input_schema"]["properties"],
            required=tool["input_schema"]["required"],
        )
        for tool in llm.outils_pour(tenant)
    ]


def serialiseur_twilio(stream_sid: str, call_sid: Optional[str]):
    """Le sérialiseur Twilio de Pipecat, qui sait aussi NE PAS raccrocher.

    Le sien raccroche l'appel (API Twilio) dès que le pipeline s'arrête. C'est ce qu'on
    veut à la fin d'une conversation, pas quand l'assistante en panne rend la ligne pour
    qu'elle sonne au restaurant (ASSISTANTE-118) : raccrocher couperait le client au
    moment précis où on allait enfin lui passer quelqu'un. `garder_la_ligne` est levé
    juste avant d'arrêter le pipeline ; Twilio lit alors la suite du TwiML."""
    from pipecat.frames.frames import CancelFrame, EndFrame
    from pipecat.serializers.twilio import TwilioFrameSerializer

    class Serialiseur(TwilioFrameSerializer):
        garder_la_ligne = False

        async def serialize(self, frame):
            if self.garder_la_ligne and isinstance(frame, (EndFrame, CancelFrame)):
                return None
            return await super().serialize(frame)

    # Le raccrochage automatique en fin de session nécessite les identifiants
    # Twilio ; sans eux (dev/tests), on le désactive au lieu de planter. Il s'adresse à
    # la région choisie (app/twilio_region.py) : demandé à l'autre, Twilio répond qu'il
    # ne connaît pas l'appel, et c'est alors /twilio/suite qui raccroche.
    account_sid, auth_token = twilio_region.identifiants() or (None, None)
    lieu = twilio_region.acces()
    return Serialiseur(
        stream_sid=stream_sid,
        call_sid=call_sid,
        account_sid=account_sid,
        auth_token=auth_token,
        region=twilio_region.choisie() if lieu else None,
        edge=lieu,
        params=TwilioFrameSerializer.InputParams(
            auto_hang_up=bool(account_sid and auth_token)
        ),
    )


def passer_la_main(maillon: str, *, call_sid: Optional[str], tenant_id: int,
                   serializer, task) -> None:
    """La vigie a vu deux échecs de suite sur la voix, le modèle ou la transcription : le
    client attend dans le silence. On rend la ligne SANS raccrocher — Twilio lit alors la
    suite du TwiML, qui fait sonner le restaurant ou prend un message (app/renvoi.py).
    Les appels suivants sont renvoyés d'emblée, le temps que la panne passe."""
    logger.warning(f"[secours] appel {call_sid} (établissement {tenant_id}) : "
                   f"{renvoi.LIBELLES[maillon]} — l'assistante passe la main.")
    # Avant toute attente : si Pipecat arrête déjà le pipeline (erreur fatale), le
    # raccrochage automatique ne doit pas passer devant.
    serializer.garder_la_ligne = True
    renvoi.demander(call_sid, maillon)
    renvoi.signaler_panne(maillon, tenant_id)
    # Hors de l'observateur : arrêter le pipeline depuis sa propre file d'observation
    # reviendrait à s'attendre soi-même.
    taches.lancer(task.cancel(), nom=f"renvoi de l'appel {call_sid}")


async def run_bot(
    websocket,
    stream_sid: str,
    call_sid: str | None,
    tenant: Tenant,
    caller_number: str | None = None,
    call_id: int | None = None,
    demonstration: bool = False,
) -> None:
    """Construit et exécute le pipeline Pipecat pour un appel Twilio Media Streams.

    `demonstration` : l'appel est un rappel demandé sur le site (app/rappel.py) — c'est
    l'assistante qui a appelé, le prompt le lui dit.

    `caller_number` : numéro de l'appelant (Twilio From), rattaché d'office à toute
    réservation créée pendant l'appel.
    `call_id` : identifiant SQLite de l'appel, qui nomme les fichiers d'enregistrement
    (#88). À None, l'appel se déroule normalement mais n'est pas enregistré — on
    n'invente pas de clé de fichier."""
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.audio.vad.vad_analyzer import VADParams
    from pipecat.frames.frames import EndFrame, TTSSpeakFrame

    from .journal import JournalDeBord
    from .latency import TurnLatencyObserver
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.runner import PipelineRunner
    from pipecat.pipeline.task import PipelineParams, PipelineTask
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.processors.aggregators.llm_response_universal import (
        LLMContextAggregatorPair,
        LLMUserAggregatorParams,
    )
    from pipecat.services.openai.llm import OpenAILLMService
    from pipecat.transports.websocket.fastapi import (
        FastAPIWebsocketParams,
        FastAPIWebsocketTransport,
    )

    # "fr-FR" (Twilio/tenant) -> "fr" (Deepgram)
    language = (tenant.language or "fr-FR").split("-")[0]

    serializer = serialiseur_twilio(stream_sid, call_sid)

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            add_wav_header=False,
            serializer=serializer,
        ),
    )

    # Le STT : Deepgram.
    stt = build_stt(tenant, language)

    # Langue de l'appel (voice/langue.py) : décroché bilingue, puis fixée. Le journal de
    # bord est créé plus bas ; la décision arrive bien après, en pleine conversation.
    detecteur = None
    if detection_de_langue():
        from pipecat.frames.frames import STTUpdateSettingsFrame
        from pipecat.services.deepgram.stt import DeepgramSTTService

        from .langue import DetecteurDeLangue

        detecteur = DetecteurDeLangue(
            language,
            reglage=lambda langue: STTUpdateSettingsFrame(
                delta=DeepgramSTTService.Settings(language=langue)),
            noter=lambda langue: bord.noter_langue(langue),
        )

    def langue_appel() -> str:
        return (detecteur.langue if detecteur is not None else None) or language

    # La voix que le VAD entend et que le STT ne rend pas (voice/rattrapage.py) :
    # retranscrite à part, ou « Pardon, je n'ai pas bien entendu ». RATTRAPAGE_PAROLE=off
    # le retire sans redéployer de code.
    rattrapage = None
    if os.getenv("RATTRAPAGE_PAROLE", "on").strip().lower() != "off":
        from .rattrapage import RattrapageDeParole, transcrire_deepgram

        termes = vocabulaire(tenant).get("keyterm")

        async def _pardonner() -> None:
            await task.queue_frames([TTSSpeakFrame(pardon(langue_appel()))])

        rattrapage = RattrapageDeParole(
            transcrire=lambda pcm, taux, langue: transcrire_deepgram(pcm, taux, langue, termes),
            langue=lambda: langue_du_rattrapage(detecteur, language),
            pardonner=_pardonner,
            noter=lambda quoi, **details: bord.noter_rattrapage(quoi, **details),
        )

    # TTS dans la voix choisie pour cet établissement (même décision que l'accueil
    # pré-rendu : voices.resolve, sinon un appel mélangerait deux voix).
    tts = build_tts(tenant)

    headers = {}
    if os.getenv("OPENROUTER_SITE_URL"):
        headers["HTTP-Referer"] = os.getenv("OPENROUTER_SITE_URL")
    if os.getenv("OPENROUTER_APP_NAME"):
        headers["X-Title"] = os.getenv("OPENROUTER_APP_NAME")
    # Gemini 2.5 « réfléchit » avant de répondre. Au téléphone, cette réflexion est du
    # SILENCE PUR : mesuré le 30/07/2026 sur le prompt réel, produire un appel d'outil
    # prend 2,61 s de médiane (pointes à 4,52 s) avec le raisonnement, 0,58 s sans —
    # 4,5× plus rapide, MÊME modèle, donc aucune perte sur l'extraction date/heure/nom.
    # L'appelant, lui, croyait la ligne coupée et disait « allô ».
    # LLM_REASONING=on rend la main au modèle (si un jour un cas complexe le justifie).
    llm_kwargs = {}
    extra = llm_extra_body()
    if extra:
        llm_kwargs["params"] = OpenAILLMService.InputParams(extra=extra)
    llm_service = OpenAILLMService(
        api_key=os.getenv("OPENROUTER_API_KEY", ""),
        base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        model=llm.MODEL,
        default_headers=headers or None,
        **llm_kwargs,
    )
    # Le nom du dernier passage, cherché une fois au décroché (une requête indexée, hors
    # boucle) : l'assistante le PROPOSE au lieu de le redemander. Best-effort : sans lui,
    # l'appel se déroule comme avant.
    from .. import connecteurs

    nom_connu = None
    if caller_number:
        try:
            nom_connu = await connecteurs.pour(tenant).dernier_nom(caller_number)
        except Exception as exc:
            logger.warning(f"nom du dernier passage introuvable (sans conséquence): {exc}")
    prompt_systeme = llm.build_system_prompt(
        tenant, appelant=nom_connu, numero_masque=not (caller_number or "").strip(),
        demonstration=demonstration,
        carte=await db.hors_boucle(a_emporter.carte_du_prompt, tenant))

    # Journal des appels : collecte les réservations créées pendant CET appel.
    created_reservations: list[int | str] = []
    tool_handler = make_tool_handler(tenant, created_reservations, caller_number, call_id)
    for tool in llm.outils_pour(tenant):
        llm_service.register_function(tool["name"], tool_handler)

    # Warmup LLM (audit latence : 1er tour mesuré à 4,5 s contre 0,5 s ensuite —
    # connexion HTTPS froide + préchauffage du prompt côté fournisseur). On envoie
    # 1 token AVEC le même client HTTP et le même prompt système, pendant l'accueil :
    # le 1er vrai tour retombe au régime nominal. Best-effort, coût ~0,02 ct.
    async def _warm_llm():
        import time as _time

        try:
            t0 = _time.monotonic()
            client = getattr(llm_service, "_client", None) or llm.get_client()
            await client.chat.completions.create(
                model=llm.MODEL,
                messages=[
                    {"role": "system", "content": prompt_systeme},
                    {"role": "user", "content": "Bonjour"},
                ],
                max_tokens=1,
            )
            logger.info(f"warmup LLM : OK en {_time.monotonic() - t0:.2f}s")
        except Exception as exc:
            logger.warning(f"warmup LLM échoué (sans conséquence): {exc}")

    taches.lancer(_warm_llm(), nom=f"préchauffage du LLM {call_sid}")

    messages = [{"role": "system", "content": prompt_systeme}]
    from . import greeting as greeting_mod

    messages += amorce_assistante(tenant)
    context = LLMContext(
        messages=messages,
        tools=build_function_schemas(tenant),
    )
    # Relance douce si le client reste muet après une réponse (comble le « blanc »).
    idle_timeout = float(os.getenv("USER_IDLE_TIMEOUT", "8"))
    # Naturalité de la conversation (tout surchargeable par env, sans redéploiement) :
    # - VAD Silero : start_secs bas = barge-in rapide ; stop_secs un peu relevé = tolère
    #   les pauses courtes en milieu de phrase (moins de re-segmentation) ; confidence
    #   relevée = moins de faux départs sur le bruit de fond (téléphone bruyant).
    # - user_turn_stop_timeout : filet quand smart-turn v3 dit que le client n'a PAS
    #   fini. Défaut Pipecat 5 s -> « lente à reprendre » ; on l'avait ramené à 1 s à
    #   l'oreille, et six appels enregistrés ont montré le prix de ce réglage : sur 48
    #   tours, 16 (33 %) ont reçu une réponse alors que la phrase n'était pas finie —
    #   « Alors moi, c'est… » a produit une récapitulation au nom de « Mada ».
    #   Le chiffre qui tranche : quand smart-turn dit « pas fini », le client reprend
    #   effectivement la parole 62 % du temps. Il avait raison et on le coupait.
    #   Porté à 2 s. Ce délai ne se paie QUE sur les tours où smart-turn hésite : un
    #   tour franc part toujours à ~550 ms. C'est ce qui le distingue de VAD_STOP_SECS,
    #   qui alourdirait tous les tours sans distinction — mesuré, pas supposé.
    vad_params = VADParams(
        confidence=float(os.getenv("VAD_CONFIDENCE", "0.85")),
        start_secs=float(os.getenv("VAD_START_SECS", "0.2")),
        stop_secs=float(os.getenv("VAD_STOP_SECS", "0.5")),
    )
    turn_stop_timeout = float(os.getenv("USER_TURN_STOP_TIMEOUT", "2.0"))
    context_aggregator = LLMContextAggregatorPair(
        context,
        # VAD Silero pour le début de tour ; fin de tour via smart-turn v3 (défaut
        # Pipecat, modèle ONNX embarqué) -> barge-in et coupures naturelles.
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=vad_params),
            # Émet on_user_turn_idle si le client est inactif ce délai APRÈS que le bot
            # a fini de parler (donc jamais pendant l'accueil).
            user_idle_timeout=idle_timeout,
            # Filet de fin de tour quand smart-turn v3 n'est pas sûr (2 s au lieu de 5).
            user_turn_stop_timeout=turn_stop_timeout,
            # Ce qui autorise le client à couper la parole (cf. interruption_strategies).
            user_turn_strategies=interruption_strategies(),
            # Pipecat 1.14 relance le modèle, avec une consigne en anglais au rôle
            # « developer », après un tour fini sans transcription pendant que l'assistante
            # parlait. Pas en 1.5 : on garde ce comportement, celui qu'on a mesuré
            # (relecture d'ASSISTANTE-179). Le « toujours là ? » a son propre filet.
            empty_user_turn=None,
        ),
    )

    # Relances progressives, plafonnées ; le compteur repart dès que le client parle.
    _idle = {"n": 0}
    _user_agg = context_aggregator.user()
    # REPONSE_ANTICIPEE=on rend le comportement de Pipecat (comparaison au banc).
    if os.getenv("REPONSE_ANTICIPEE", "off").strip().lower() != "on":
        une_seule_reponse_par_tour(_user_agg)

    @_user_agg.event_handler("on_user_turn_idle")
    async def _on_user_idle(aggregator):
        # L'assistante a déjà pris congé : ce silence est la fin normale de l'appel.
        # On raccroche (EndFrame -> auto_hang_up du sérialiseur Twilio) au lieu de
        # relancer « Je vous écoute » juste après un « au revoir ».
        if has_taken_leave(_extract_transcript(context)):
            await task.queue_frames([EndFrame()])
            return
        # « Je vérifie… » sans rien vérifier : ce n'est pas l'appelant qui est parti,
        # c'est l'assistante qui n'a pas fini. On la relance, elle, pas lui.
        if not _promesse["relancee"] and promesse_en_suspens(context.get_messages()):
            await _relancer_le_modele()
            return
        # L'appelant a parlé, on ne l'a pas compris : « Vous êtes toujours là ? » à
        # quelqu'un qui vient de répondre est ce qui agaçait le plus (27/09/2026).
        # Deux fois au plus d'affilée : sur une ligne qui ne rend que du bruit, on
        # reprend l'escalade normale, qui finit par raccrocher.
        if rattrapage is not None and rattrapage.voix_depuis_le_bot() and rattrapage.pardons_de_suite < 2:
            rattrapage.pardons_de_suite += 1
            await task.queue_frames([TTSSpeakFrame(pardon(langue_appel()))])
            return
        _idle["n"] += 1
        texte, raccrocher = relance(_idle["n"], langue_appel())
        # Après deux relances sans réponse, la ligne est abandonnée : on prend congé et
        # on libère, plutôt que de facturer des minutes Twilio pour du silence.
        await task.queue_frames([TTSSpeakFrame(texte)] + ([EndFrame()] if raccrocher else []))

    @_user_agg.event_handler("on_user_turn_stopped")
    async def _reset_idle(aggregator, *args):
        _idle["n"] = 0

    # Une annonce sans outil (« Je vérifie tout de suite. » puis rien) : relancer le
    # MODÈLE après PROMESSE_DELAI_SECONDES, au lieu de laisser l'appelant huit secondes
    # dans le silence. Une seule fois d'affilée : s'il recommence, la relance
    # d'inactivité reprend la main.
    _promesse = {"tour": 0, "relancee": False}

    async def _relancer_le_modele() -> None:
        from pipecat.frames.frames import LLMMessagesAppendFrame

        _promesse["relancee"] = True
        logger.info("annonce sans outil : le modèle est relancé")
        bord.noter_rattrapage("promesse_relancee")
        await task.queue_frames([LLMMessagesAppendFrame(
            messages=[{"role": "system", "content": CONSIGNE_PROMESSE}], run_llm=True)])

    @_user_agg.event_handler("on_user_turn_started")
    async def _promesse_caduque(aggregator, *args):
        _promesse["tour"] += 1
        _promesse["relancee"] = False

    @context_aggregator.assistant().event_handler("on_assistant_turn_stopped")
    async def _promesse_tenue(aggregator, message):
        _promesse["tour"] += 1
        tour = _promesse["tour"]
        if _promesse["relancee"] or getattr(message, "interrupted", False):
            return

        async def _verifier() -> None:
            await asyncio.sleep(PROMESSE_DELAI_SECONDES)
            if _promesse["tour"] == tour and not _promesse["relancee"] \
                    and promesse_en_suspens(context.get_messages()):
                await _relancer_le_modele()

        taches.lancer(_verifier(), nom=f"annonce sans outil {call_sid}")

    # Réf. sur le transport de sortie : le flux « standardiste » y injecte l'accueil
    # via send_audio() (DIRECT vers Twilio), sans traverser STT/VAD.
    output_transport = transport.output()

    # --- Enregistrement des deux pistes (#88) --------------------------------
    # TOUT ce bloc est sous try/except : un enregistrement impossible ne doit jamais
    # empêcher un appel d'avoir lieu. En cas d'échec, `audiobuffer` reste None, la
    # liste du pipeline s'en passe, et l'appel se déroule exactement comme avant.
    enregistreur = None
    audiobuffer = None
    try:
        from .enregistrement import Enregistreur

        enregistreur = Enregistreur(tenant_id=tenant.id, call_id=call_id)
        if await enregistreur.demarrer():
            from pipecat.processors.audio.audio_buffer_processor import (
                AudioBufferProcessor,
            )

            # `buffer_size` non nul est ESSENTIEL : à zéro, la bibliothèque garde tout
            # l'appel en mémoire et n'émet qu'à la fin. 160 000 octets ≈ 10 s de PCM
            # 8 kHz : assez rare pour ne rien coûter, assez fréquent pour borner la RAM.
            audiobuffer = AudioBufferProcessor(
                sample_rate=8000, num_channels=1,
                buffer_size=160_000, enable_turn_audio=False,
            )

            @audiobuffer.event_handler("on_track_audio_data")
            async def _sur_audio(buffer, audio_client, audio_bot, sample_rate, canaux):
                # Deux dépôts non bloquants, RIEN d'autre. Ce gestionnaire est appelé
                # sur le chemin des frames : un `await` sur une écriture disque ici
                # ferait bégayer la voix.
                enregistreur.ecrire("appelant", audio_client)
                enregistreur.ecrire("assistante", audio_bot)

            brancher_le_refus(enregistreur, audiobuffer)
    except Exception as exc:  # pragma: no cover — vérifié par mutation
        logger.warning(f"enregistrement indisponible ({exc}) — l'appel continue sans")
        audiobuffer = None

    etapes = [
        transport.input(),
        stt,
        context_aggregator.user(),
        llm_service,
        tts,
        output_transport,
    ]
    if audiobuffer is not None:
        # APRÈS output_transport : l'audio est déjà parti chez Twilio quand on le voit,
        # donc zéro milliseconde ajoutée sur le chemin sortant. C'est aussi le seul
        # point où passent à la fois l'audio entrant et l'audio sortant.
        etapes.append(audiobuffer)
    etapes.append(context_aggregator.assistant())
    if detecteur is not None:
        # Juste derrière le STT : c'est vers lui qu'il renvoie le changement de langue.
        etapes.insert(etapes.index(stt) + 1, detecteur)
    if rattrapage is not None:
        # Entre le STT et le détecteur : le texte rattrapé compte pour la langue comme
        # un texte entendu, et les signaux du VAD remontent jusqu'ici.
        etapes.insert(etapes.index(stt) + 1, rattrapage)
    pipeline = Pipeline(etapes)

    # Deux observateurs : rien n'est inséré sur le chemin de l'audio, le turn-taking
    # n'est pas touché.
    #   - `latence` (historique) alimente calls.latency_stats et le contrôle de
    #     supervision « Blanc ressenti ». Laissé INCHANGÉ : y toucher risquerait la
    #     seule mesure qui fonctionne aujourd'hui.
    #   - `bord` décompose le blanc par étage et trace coupures et transcriptions (#88).
    # Les deux mesurent le même intervalle : un test de recoupement le vérifie.
    latence = TurnLatencyObserver()
    bord = JournalDeBord()
    from . import voices as voices_mod

    _voix_appel = voices_mod.get(voices_mod.resolve(tenant))
    if _voix_appel is not None:
        bord.noter_voix(_voix_appel.fournisseur, _voix_appel.id)
    async def _passer_la_main(maillon: str) -> None:
        passer_la_main(maillon, call_sid=call_sid, tenant_id=tenant.id,
                       serializer=serializer, task=task)

    from .vigie import Vigie

    vigie = Vigie(_passer_la_main, tenant.id)
    task = PipelineTask(
        pipeline,
        observers=[latence, bord, vigie],
        params=PipelineParams(
            # Twilio Media Streams est en 8 kHz : caler tout le pipeline dessus
            # évite des rééchantillonnages inutiles.
            audio_in_sample_rate=8000,
            audio_out_sample_rate=8000,
            # Les services publiaient déjà leur temps jusqu'au premier octet ; sans
            # ceci, personne ne le ramassait. C'est ce qui rend le blanc décomposable.
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
    )

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info(f"Appel terminé (tenant {tenant.id}, {call_sid}), arrêt du pipeline.")
        await task.cancel()

    # Message d'accueil : mis en file AVANT le démarrage du pipeline (déterministe,
    # ne dépend pas de l'événement on_client_connected qui peut être manqué puisque
    # les messages Twilio "connected"/"start" ont déjà été consommés par le webhook).
    logger.info(f"Démarrage du pipeline vocal (tenant {tenant.id}, {call_sid}).")

    # Phase 3 — flux « standardiste » : accueil pré-rendu (latence 0) → reprise
    # proactive (« Je vous écoute. »). Lancé en
    # tâche de fond, en parallèle du pipeline, pour injecter les frames au fil de l'eau.
    # Le transport de sortie jette l'audio reçu avant le StartFrame : l'intro attend ce
    # signal avant d'émettre l'accueil (sinon il part dans le vide).
    #
    # UN SEUL gestionnaire pour cet événement, enregistré INCONDITIONNELLEMENT : le
    # démarrage de l'enregistrement ne dépend pas du fournisseur de TTS. Le placer dans
    # une branche propre à un fournisseur aurait fait qu'aucun appel ne serait enregistré
    # sur les autres pipelines — une panne silencieuse, invisible aux tests qui n'y passent pas.
    pipeline_ready = asyncio.Event()

    @task.event_handler("on_pipeline_started")
    async def _on_pipeline_started(task, frame):
        pipeline_ready.set()
        # L'enregistrement ne démarre pas tout seul (auto_start_recording=False) : on
        # attend que le pipeline tourne, sinon les premières tranches arriveraient avant
        # que les fichiers ne soient ouverts.
        if audiobuffer is not None:
            try:
                await audiobuffer.start_recording()
            except Exception as exc:
                logger.warning(f"enregistrement : démarrage KO ({exc}) — appel non enregistré")

    intro_task = asyncio.create_task(
        greeting_mod.run_switchboard_intro(task, output_transport, tenant, pipeline_ready)
    )
    # Pré-rendu de secours si le WAV d'accueil n'est pas encore en cache (le flux
    # retombe alors sur du TTS live ; ceci le rend instantané dès l'appel suivant).
    if greeting_mod.cached_greeting_path(tenant) is None:
        taches.lancer(greeting_mod.ensure_greeting_wav(tenant),
                      nom=f"accueil de l'établissement {tenant.id}")

    runner = PipelineRunner(handle_sigint=False)
    status = "completed"
    try:
        await runner.run(task)
    except Exception:
        status = "failed"
        raise
    finally:
        intro_task.cancel()
        # Fermeture de l'enregistrement AVANT la clôture en base : `etat()` doit refléter
        # ce qui a réellement été écrit, y compris les tranches perdues. Son propre
        # try/except : une fermeture imparfaite ne doit pas masquer l'erreur qui nous a
        # amenés dans ce `finally`.
        etat_enregistrement = {}
        if enregistreur is not None:
            try:
                await enregistreur.fermer()
                etat_enregistrement = enregistreur.etat()
            except Exception as exc:
                logger.warning(f"enregistrement : fermeture KO (sans conséquence): {exc}")
        # Journal des appels : clôture best-effort, hors chemin de latence (l'appel est
        # déjà terminé) et en thread (écriture SQLite hors event loop).
        if call_sid:
            try:
                from .. import calls as calls_mod

                call_id = await asyncio.to_thread(
                    calls_mod.finish_call,
                    call_sid,
                    status,
                    _extract_transcript(context),
                    created_reservations[0] if created_reservations else None,
                    latence.samples,
                    bord.journal(etat_enregistrement),
                    _octets_enregistres(etat_enregistrement),
                )
                # Le résumé part APRÈS la clôture, en tâche de fond : l'appelant a
                # raccroché, personne n'attend, et un modèle indisponible ne doit pas
                # faire rater la dernière écriture de l'appel.
                from .. import resume

                resume.planifier(call_id)
            except Exception as exc:
                logger.warning(f"[calls] finish_call KO (sans conséquence): {exc}")


def _octets_enregistres(etat: dict) -> int | None:
    """Ce qu'on écrit dans `calls.recording_bytes`, qui porte TROIS états distincts :
    NULL = on n'a pas enregistré (fonction coupée), 0 = tenté et rien écrit (disque
    plein, droits manquants), N = N octets réellement sur le disque.

    Écrire 0 quand la fonction est désactivée les confondrait, et le contrôle de
    supervision compterait ces appels comme enregistrés : il afficherait « 6 / 15
    enregistrés · 0 Mo ». C'est faux dans la direction dangereuse — le contrôle existe
    précisément pour voir « 0 sur 12 », l'enregistrement cassé en silence, et des
    appels jamais tentés gonfleraient le numérateur jusqu'à masquer la panne."""
    from .enregistrement import DESACTIVE

    if etat.get("raison") == DESACTIVE:
        return None
    return etat.get("octets")


def _decrire_outil(appel) -> str | None:
    """Un appel d'outil tel qu'un humain le relit : son nom et ce que le modèle y a écrit."""
    fonction = appel.get("function") if isinstance(appel, dict) else getattr(appel, "function", None)
    nom = fonction.get("name") if isinstance(fonction, dict) else getattr(fonction, "name", None)
    if not nom:
        return None
    brut = fonction.get("arguments") if isinstance(fonction, dict) else getattr(fonction, "arguments", None)
    try:
        arguments = json.loads(brut) if isinstance(brut, str) else (brut or {})
    except ValueError:
        arguments = {}
    details = " · ".join(f"{cle} : {valeur}" for cle, valeur in arguments.items()
                         if valeur not in (None, "")) if isinstance(arguments, dict) else ""
    return f"{nom} — {details}"[:240] if details else nom


def _extract_transcript(context) -> list[dict] | None:
    """Extrait du LLMContext Pipecat les tours de parole ET les appels d'outils, sans le
    prompt système ni les résultats bruts des outils. Défensif : au pire None.

    Les appels d'outils y figurent sous le rôle « outil » depuis le 24/09/2026. Avant,
    ils étaient jetés, et l'appel 152 en a montré le prix : le modèle avait pris DEUX
    messages pour l'équipe au lieu de la réservation, et rien ne le montrait — ni au
    restaurateur, qui ne voyait pas qu'un rappel avait été promis, ni au diagnostic : un
    rejeu à partir de la transcription ne peut pas reproduire ce qui passe par un outil."""
    try:
        get_messages = getattr(context, "get_messages", None)
        messages = get_messages() if callable(get_messages) else getattr(context, "messages", [])
        transcript = []
        for message in messages:
            role = message.get("role") if isinstance(message, dict) else getattr(message, "role", None)
            content = (
                message.get("content") if isinstance(message, dict) else getattr(message, "content", None)
            )
            if role in ("user", "assistant") and isinstance(content, str) and content.strip():
                transcript.append({"role": role, "content": content.strip()})
            if role == "assistant":
                appels = (message.get("tool_calls") if isinstance(message, dict)
                          else getattr(message, "tool_calls", None)) or []
                for appel in appels:
                    description = _decrire_outil(appel)
                    if description:
                        transcript.append({"role": "outil", "content": description})
        return transcript or None
    except Exception:
        return None
