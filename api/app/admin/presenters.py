"""Mise en forme des lignes d'appel pour l'admin.

Aucune requête ici : ces fonctions ne font que traduire ce qui est DÉJÀ en base en
libellés lisibles. Rien n'est déduit ni estimé — un appel dont le numéro n'a pas été
enregistré affiche « Numéro inconnu », pas un numéro plausible.
"""
import json
from typing import Optional

from .. import horloge, renvoi
from ..voice import voices

# Issues d'un appel, telles qu'elles existent réellement en base :
# `status` ∈ {in_progress, completed, failed} et `reservation_id` renseigné ou non.
OUTCOMES = {
    "reservation": ("Réservation", "chip-good", "dot-good"),
    "commande": ("Commande", "chip-good", "dot-good"),
    "failed": ("Échec", "chip-bad", "dot-bad"),
    "unfinished": ("Inachevé", "chip-warn", "dot-warn"),
    "info": ("Renseignement", "chip", "dot"),
    # L'assistante a annoncé un enregistrement que rien n'explique (ASSISTANTE-137).
    "a_verifier": ("À vérifier", "chip-bad", "dot-bad"),
    # L'assistante en panne a passé la main (ASSISTANTE-118).
    "forwarded": ("Renvoyé au restaurant", "chip-warn", "dot-warn"),
    "voicemail": ("Message vocal", "chip-warn", "dot-warn"),
    "unserved": ("Panne · client non servi", "chip-bad", "dot-bad"),
}


def voice_label(tenant=None) -> str:
    """Nom lisible de la voix RÉELLEMENT servie à cet établissement.

    Sans tenant (écran parc), c'est la voix par défaut du parc. Le nom vient du
    catalogue, jamais du chemin du fichier : afficher « 10087 11650 000028 0002 »
    ne dirait rien à un restaurateur."""
    return voices.label_for(tenant)


def outcome_key(call: dict) -> str:
    # Passé en secours : c'est ce qu'il est devenu qui compte, avant tout le reste — un
    # appel renvoyé après une erreur du pipeline n'est pas un « échec » sans suite.
    if call.get("secours_motif") and call.get("status") in ("forwarded", "voicemail", "unserved"):
        return call["status"]
    if call.get("status") == "failed":
        return "failed"
    if call.get("reservation_id") or call.get("reservation_externe"):
        return "reservation"
    if call.get("a_commande"):
        return "commande"
    if annonce_sans_trace(call):
        return "a_verifier"
    if not call.get("ended_at"):
        # Le worker n'a jamais clôturé l'appel (arrêt brutal) : l'appel n'est pas
        # « en cours » pour autant — on ne prétend pas suivre un état live.
        return "unfinished"
    return "info"


def annonce_sans_trace(call: dict) -> Optional[str]:
    """La phrase par laquelle l'assistante a annoncé un enregistrement alors que rien n'a
    été enregistré pendant l'appel, telle que la clôture l'a rangée au journal. Le journal
    n'est déplié que s'il porte ce constat : la liste des appels en lit vingt-cinq."""
    brut = call.get("journal") or ""
    if not isinstance(brut, str) or '"a_verifier"' not in brut:
        return None
    try:
        constat = json.loads(brut).get("a_verifier")
    except (TypeError, ValueError, AttributeError):
        return None
    return (constat.get("phrase") or "—") if isinstance(constat, dict) else None


def enregistrement_refuse(call: dict) -> Optional[str]:
    """L'instant, « mm:ss », où l'appelant a refusé l'enregistrement, tel que la clôture
    l'a rangé au journal (ASSISTANTE-202). Comme `annonce_sans_trace`, le journal n'est
    déplié que s'il porte ce constat."""
    brut = call.get("journal") or ""
    if not isinstance(brut, str) or '"refus_appelant"' not in brut:
        return None
    try:
        etat = json.loads(brut).get("enregistrement")
    except (TypeError, ValueError, AttributeError):
        return None
    instant = etat.get("refus_appelant") if isinstance(etat, dict) else None
    return instant if isinstance(instant, str) else None


def parse_transcript(raw: Optional[str]) -> list[dict]:
    """Transcript JSON → liste de tours ; défensif (une ligne corrompue n'échoue pas)."""
    try:
        parsed = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def first_customer_line(transcript: list[dict], limit: int = 90) -> str:
    """Première phrase de l'appelant : c'est l'extrait le plus parlant d'un appel."""
    for message in transcript:
        if isinstance(message, dict) and message.get("role") == "user":
            text = (message.get("content") or "").strip()
            if text:
                return f"« {text[:limit]}… »" if len(text) > limit else f"« {text} »"
    return ""


def format_duration(seconds) -> str:
    if not seconds:
        return "—"
    seconds = int(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


# « moshi » : les appels d'avant le retrait du GPU (28/11/2026) gardent leur étiquette.
MOTEURS_SERVIS = {"gpt-live": "GPT-Live", "voxtral": "chaîne classique",
                  "moshi": "chaîne classique, voix Moshi"}


def call_view(call: dict) -> dict:
    """Ligne d'appel prête à afficher (liste, panneau de détail, salle de contrôle)."""
    key = outcome_key(call)
    label, chip, dot = OUTCOMES[key]
    transcript = parse_transcript(call.get("transcript"))
    started = call.get("started_at") or ""
    # À l'heure du restaurant, pas à celle de la base (UTC). Un horodatage illisible
    # s'affiche tel quel plutôt que de faire tomber la page.
    local = horloge.au_restaurant(started)
    return {
        **call,
        "outcome": key,
        "outcome_label": label,
        "chip_class": chip,
        "dot_class": dot,
        "caller": call.get("caller_number") or "Numéro inconnu",
        # Le résumé d'appel s'il a pu être produit, sinon la première phrase de
        # l'appelant : mieux vaut un extrait brut qu'une ligne vide.
        "snippet": (call.get("summary") or "").strip() or first_customer_line(transcript),
        "transcript": transcript,
        "duration_label": format_duration(call.get("duration_seconds")),
        # Pourquoi l'assistante a passé la main, en clair (None si elle a servi l'appel).
        "secours_libelle": renvoi.LIBELLES.get(call.get("secours_motif") or ""),
        # C'est Marie qui a appelé : un rappel demandé sur le site (app/rappel.py). Le
        # numéro affiché est alors celui de la personne APPELÉE.
        "sortant": bool(call.get("sortant")),
        "annonce_sans_trace": annonce_sans_trace(call) if key == "a_verifier" else None,
        # L'appelant a refusé l'enregistrement en cours d'appel (ASSISTANTE-202) : « mm:ss ».
        "enregistrement_refuse": enregistrement_refuse(call),
        # Le moteur qui a RÉELLEMENT servi l'appel, lu à la voix rangée à sa clôture : un
        # établissement réglé sur GPT-Live peut avoir été servi par la chaîne classique.
        "moteur_libelle": MOTEURS_SERVIS.get(call.get("voix_fournisseur") or ""),
        "date_label": local.date().isoformat() if local else started[:10],
        "time_label": local.strftime("%H:%M") if local else started[11:16],
    }


def parse_journal(raw: Optional[str]) -> Optional[dict]:
    """Journal de bord d'un appel (#88). None si absent ou illisible.

    Défensif comme `parse_transcript` : un journal corrompu ne doit pas casser la page
    de diagnostic — c'est précisément la page qu'on ouvre quand quelque chose va mal."""
    if not raw:
        return None
    try:
        journal = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return journal if isinstance(journal, dict) else None


def format_mmss(millisecondes: Optional[int]) -> str:
    """`mm:ss` — le repère qu'on retrouve dans le lecteur audio."""
    if millisecondes is None:
        return "—"
    total = max(0, int(millisecondes)) // 1000
    return f"{total // 60}:{total % 60:02d}"


def tours_du_journal(journal: Optional[dict]) -> list[dict]:
    """Les tours, prêts à l'affichage : horodatage lisible et parts en pourcentage.

    Les parts sont calculées ICI et non dans le gabarit — un gabarit qui calcule finit
    par diverger de ce que le journal dit réellement."""
    if not journal:
        return []
    sortie = []
    for tour in journal.get("tours", []) or []:
        # Le total de référence est le silence RESSENTI, pas le blanc technique :
        # l'appelant entend aussi le temps de décision de fin de tour.
        ressenti = tour.get("blanc_ressenti_ms") or tour.get("blanc_ms") or 0
        etages = []
        for cle, libelle in (("attente_tour_ms", "Fin de tour détectée"),
                             ("llm_ms", "Compréhension"), ("outil_ms", "Outil"),
                             ("tts_ms", "Voix"), ("non_attribue_ms", "Non attribué")):
            valeur = tour.get(cle) or 0
            if valeur:
                etages.append({
                    "libelle": libelle, "ms": valeur,
                    "part": round(100 * valeur / ressenti) if ressenti else 0,
                })
        sortie.append({**tour,
                       "horodatage": format_mmss(tour.get("t_ms")),
                       "blanc_s": f"{ressenti / 1000:.1f}".replace(".", ","),
                       "etages": etages})
    return sortie
