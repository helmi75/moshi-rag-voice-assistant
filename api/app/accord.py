"""Le client a-t-il répondu à un récapitulatif de CETTE réservation ?

Appel 305, le 22/12/2026 : le modèle a créé la table dans la foulée de la vérification du
créneau, avant d'avoir récapitulé. Le client a annulé, l'assistante a dit que rien n'était
réservé, et la table existait. La règle était écrite dans le prompt ; ici, c'est le serveur
qui la tient (`llm.run_tool`, `create_reservation`).

Ce module ne juge pas le SENS de la réponse (« oui », « non finalement ») : c'est le travail
du modèle. Il exige que la question ait été posée, avec cette heure et ce nombre de
personnes, et que le client ait parlé après. Pur : aucune lecture, aucune écriture.
"""
import re
from typing import Optional

MANQUANT = (
    "Rien n'est enregistré : le client n'a pas encore répondu à un récapitulatif de cette "
    "réservation. Ne dis pas qu'elle est faite. Ta réponse est cette seule question : "
    "« Je récapitule : [nom], [jour], [heure], [nombre de personnes], c'est bien ça ? » "
    "Tu rappelleras cet outil quand il aura dit oui.")

# Ce qui reconnaît ce refus dans un résultat d'outil, même réencodé (accents échappés).
_TRACE = "[nom], [jour], [heure]"

_FORMULES = re.compile(
    r"récapitul|c'est (?:bien )?(?:ça|cela|correct|exact)|\bconfirm"
    r"|\brecap|is that (?:right|correct|ok)|does that (?:sound|work)", re.IGNORECASE)
# Un mot glissé pendant que l'assistante parle ne coupe pas son récapitulatif en deux :
# GPT-Live écoute pendant qu'elle parle et découpe les tours en conséquence.
_ACQUIESCE = {"oui", "ouais", "ok", "okay", "d'accord", "hein", "euh", "hum", "mmh", "mhm",
              "voilà", "yes", "yeah", "allô"}


def _propre(texte) -> str:
    return " ".join(str(texte or "").replace("’", "'").split())


def _simple_acquiescement(texte: str) -> bool:
    mots = re.findall(r"[\w']+", texte.casefold())
    return all(mot in _ACQUIESCE for mot in mots)


def _recapitule(texte: str, demande: dict) -> bool:
    from .llm import _mots, _non_dit

    if not texte or _non_dit(demande, texte):
        return False                    # ni cette heure ni ce nombre dans ce qu'elle a dit
    if _FORMULES.search(texte):
        return True
    nom = _mots(str(demande.get("customer_name") or "")).split()
    return "?" in texte and any(len(m) > 1 and f" {m} " in _mots(texte) for m in nom)


def donne(echanges: Optional[list[dict]], demande: dict) -> bool:
    """Vrai si un récapitulatif de cette demande a été dit, puis suivi d'un mot du client.

    `echanges` : les tours `{"role", "content"}` dans l'ordre ; un tour `tool` porte ce
    qu'un outil a rendu. Après un refus d'ici suivi d'un nouvel échange complet, on ne
    refuse plus : un récapitulatif dit d'une façon non reconnue ferait tourner le client
    en rond. None : échange illisible, rien n'est vérifié."""
    if echanges is None:
        return True
    propos, refuse, repris = "", False, False
    for tour in echanges:
        texte = _propre(tour.get("content"))
        if tour.get("role") == "tool":
            if _TRACE in texte:
                refuse, repris = True, False
        elif tour.get("role") == "assistant" and texte:
            propos = f"{propos} {texte}".strip()
            repris = refuse
        elif tour.get("role") == "user" and texte:
            if repris or _recapitule(propos, demande):
                return True
            if not _simple_acquiescement(texte):
                propos = ""
    return False
