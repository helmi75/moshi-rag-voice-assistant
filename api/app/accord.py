"""Le client a-t-il répondu à un récapitulatif de CETTE réservation ?

Appel 305, le 22/12/2026 : le modèle a créé la table dans la foulée de la vérification du
créneau, avant d'avoir récapitulé. Le client a annulé, l'assistante a dit que rien n'était
réservé, et la table existait. La règle était écrite dans le prompt ; ici, c'est le serveur
qui la tient (`llm.run_tool`, `create_reservation`).

Ce module ne juge pas le SENS de la réponse (« oui », « non finalement ») : c'est le travail
du modèle. Il exige que la question ait été posée, avec ce jour, cette heure et ce nombre de
personnes, et que le client ait parlé après. Pur : aucune lecture, aucune écriture.
"""
import re
from datetime import datetime
from typing import Optional

from . import dits

# Ce qui reconnaît un refus d'ici dans un résultat d'outil, même réencodé (accents échappés).
_TRACE = "[nom], [jour], [heure]"

# La même, pour une commande à emporter (ASSISTANTE-210).
_TRACE_COMMANDE = "[plats], [total], [nom], [heure]"

_FORMULES = re.compile(
    r"récapitul|c'est (?:bien )?(?:ça|cela|correct|exact)|\bconfirm|\btoujours\b"
    r"|\bcorrecto\s*\?|\bresumo\b|\b(?:corretto|giusto)\s*\?"
    r"|\briepilog|\bricapitol|\brecap|is that (?:right|correct|ok)|does that (?:sound|work)", re.IGNORECASE)
# Un mot glissé pendant que l'assistante parle ne coupe pas son récapitulatif en deux :
# GPT-Live écoute pendant qu'elle parle et découpe les tours en conséquence.
_ACQUIESCE = {"oui", "ouais", "ok", "okay", "d'accord", "hein", "euh", "hum", "mmh", "mhm",
              "voilà", "yes", "yeah", "allô", "sí", "vale", "claro", "sì", "certo", "va", "bene"}


# « Comment ? », « Allô ? » : il n'a pas entendu la question, il n'y a pas répondu.
_FAIT_REPETER = re.compile(
    r"comment(?: ça)?|pardon|quoi|allô|allo|hein|excusez[- ]moi|désolée?|répétez|redites"
    r"|(?:est-ce que )?(?:vous pouvez|pouvez[- ]vous|vous pourriez|pourriez[- ]vous) "
    r"(?:me )?(?:le |la )?(?:répéter|redire)"
    r"|(?:je n'ai|j'ai) (?:pas|rien) (?:bien |tout )?(?:compris|entendu)|je (?:ne |n')?(?:comprends|entends) (?:pas|rien)"
    r"|sorry|what|(?:can|could) you (?:repeat|say)(?: that)?(?: again)?"
    # Espagnol, puis italien (ASSISTANTE-215).
    r"|c[oó]mo(?: (?:dice|ha dicho|dijo))?|qu[eé](?: (?:dice|ha dicho|dijo))?|perd[oó]ne?|disculpe"
    r"|(?:me )?(?:lo )?(?:puede|podr[ií]a) (?:repetir|decir)(?:lo|me|melo)?(?: otra vez)?"
    r"|no (?:l[eoa] )?(?:he )?(?:entend[ií](?:do)?|entiendo|o[ií](?:do|go)?|escuch[eoé](?:ado)?|escuchado)"
    r"|(?:che )?cosa(?: (?:ha detto|dice))?|come(?: (?:ha detto|dice))?|scusi|prego"
    r"|(?:me lo |mi )?(?:può|puo|potrebbe) (?:ripetere|ripeterlo|ridire)"
    r"|non (?:l'ho |la |ho )?(?:capito|capisco|sentito|sento)"
    r"|i (?:didn't|don't) (?:catch|hear|understand|get)(?: that)?", re.IGNORECASE)
_REMPLISSAGE = {"euh", "ah", "oh", "s'il", "vous", "te", "plaît", "please",
                "le", "la", "les", "l'heure", "prix", "total", "montant", "fin", "the", "price", "time",
                "por", "favor", "bien", "nada", "lo", "siento", "mi", "dispiace", "bene", "niente", "per", "favore", "el", "precio", "il", "prezzo", "totale"}


def _signature(demande: dict) -> str:
    """La demande refusée, en ASCII : le refus ne se lève que pour elle."""
    if "total" in demande:
        return f"(ref commande {demande['total']} {demande.get('time')})"
    return f"(ref {demande.get('date')} {demande.get('time')} {demande.get('party_size')})"


def refus(demande: dict) -> str:
    """Ce que le modèle lit quand la table est refusée faute d'accord."""
    if "total" in demande:
        return ("Rien n'est enregistré : le client n'a pas encore répondu à un récapitulatif de cette "
                "commande, avec ce total et cette heure. Ne dis pas qu'elle est faite. Ta réponse est "
                f"cette seule question : « Je récapitule : {_TRACE_COMMANDE}, c'est bien ça ? » "
                f"Tu rappelleras cet outil quand il aura dit oui. {_signature(demande)}")
    return ("Rien n'est enregistré : le client n'a pas encore répondu à un récapitulatif de cette "
            "réservation. Ne dis pas qu'elle est faite. Ta réponse est cette seule question : "
            f"« Je récapitule : {_TRACE}, [nombre de personnes], c'est bien ça ? » "
            f"Tu rappelleras cet outil quand il aura dit oui. {_signature(demande)}")


def est_un_refus(resultat) -> bool:
    return any(trace in str(resultat or "") for trace in (_TRACE, _TRACE_COMMANDE))


def question(demande: dict) -> str:
    """Le récapitulatif que le serveur fait dire lui-même, quand le modèle ne le rend pas."""
    from .llm import _hhmm, _jour_en_clair

    heure, _, minutes = str(_hhmm(demande.get("time"))).partition(":")
    dite = {"12:00": "midi", "0:00": "minuit"}.get(
        f"{heure.lstrip('0') or '0'}:{minutes}",
        f"{heure.lstrip('0') or '0'} h" + ("" if minutes == "00" else f" {minutes}"))
    couverts = demande.get("party_size")
    jour = " ".join(_jour_en_clair(demande.get("date")).split()[:3])
    return (f"Je récapitule : {demande.get('customer_name')}, {jour}, {dite}, "
            f"{couverts} personne{'' if str(couverts) == '1' else 's'}, c'est bien ça ?")


def _propre(texte) -> str:
    return " ".join(str(texte or "").replace("’", "'").split())


def _simple_acquiescement(texte: str) -> bool:
    return all(mot in _ACQUIESCE for mot in re.findall(r"[\w']+", texte.casefold()))


def _fait_repeter(texte: str) -> bool:
    """Rien d'autre qu'une demande de répéter : « Pardon, oui » est une réponse."""
    reste, trouves = re.subn(rf"(?<![\w'])(?:{_FAIT_REPETER.pattern})(?![\w'])", " ", texte.casefold())
    return bool(trouves) and all(mot in _REMPLISSAGE for mot in re.findall(r"[\w']+", reste))


def _question_posee(propos: str) -> bool:
    """La dernière question est restée sans suite. « Vous m'entendez ? Je récapitule : deux
    Margherita, vingt-trois euros » : le récapitulatif, lui, n'est pas fini."""
    return "?" in propos and not dits.montants(propos.rpartition("?")[2])


def _dit_cette_demande(texte: str, demande: dict) -> bool:
    """Cette heure, ce nombre, et pas un autre jour de la semaine."""
    from .llm import _JOURS_DITS, _mots, _non_dit

    if not texte or _non_dit(demande, texte):
        return False
    # « Domingo », « Sabato » sont aussi des noms de famille : le nom du client n'est pas un jour.
    nom = _mots(str(demande.get("customer_name") or "")).split()
    jours = {_JOURS_DITS[mot] for mot in _mots(texte).split() if mot in _JOURS_DITS and mot not in nom}
    try:
        voulu = datetime.strptime(str(demande.get("date")), "%Y-%m-%d").weekday()
    except ValueError:
        return True
    return not jours or voulu in jours


def _dit_cette_commande(propos: str, avant: str, demande: dict) -> bool:
    """Ce total, cette heure, ces plats. Une correction (« avec le tiramisu, vingt-neuf euros,
    c'est bien ça ? ») peut taire l'heure ou les plats déjà récapitulés dans `avant`, mais ce
    qu'elle redit l'emporte : l'ancien total ne vaut plus."""
    total = propos if dits.montants(propos) else avant
    heure = propos if dits.heures(propos) else avant
    return (dits.total_dit(total, demande["total"]) and dits.heure_dite(heure, demande["time"])
            and dits.plats_dits(f"{avant} {propos}", demande.get("plats") or []))


def _a_la_forme(texte: str, demande: dict) -> bool:
    """Une formule de récapitulatif, ou une question qui porte le nom."""
    from .llm import _mots

    nom = dits.sans_accent(_mots(str(demande.get("customer_name") or ""))).split()
    dit = dits.sans_accent(_mots(texte))
    return bool(_FORMULES.search(texte)) or (
        "?" in texte and any(len(m) > 1 and f" {m} " in dit for m in nom))


def donne(echanges: Optional[list[dict]], demande: dict) -> bool:
    """Vrai si un récapitulatif de cette demande a été dit, puis suivi d'un mot du client.

    `echanges` : les tours `{"role", "content"}` dans l'ordre ; un tour `tool` porte ce
    qu'un outil a rendu. None : échange illisible, rien n'est vérifié.

    Deux assouplissements, pour ne pas faire tourner le client en rond : après un premier
    récapitulatif, une correction confirmée (« deux au lieu de quatre, c'est bien ça ? »)
    suffit ; et après un refus d'ici, une nouvelle QUESTION suivie d'une réponse suffit,
    pour cette même demande (et, pour une commande, si elle redit le total).

    Une commande que le client fait répéter (« Comment ? ») : ce n'est pas une réponse, et ces
    assouplissements tombent. Il faut redire le récapitulatif entier."""
    from .llm import _nombres_dits

    if echanges is None:
        return True
    propos, recapitule, refuse = "", "", False
    a_redire, en_suspens = False, None
    for tour in echanges:
        texte = _propre(tour.get("content"))
        if tour.get("role") == "tool":
            if est_un_refus(texte):
                refuse, propos, en_suspens = _signature(demande) in texte, "", None
        elif tour.get("role") == "assistant" and texte:
            en_suspens = None
            propos = f"{propos} {texte}".strip()
        elif tour.get("role") == "user" and texte:
            # Une commande résumée de tête en « tout est bon ? » après un « comment ? » a été
            # enregistrée sans que le client ait compris son total (appel 311, 23/12/2026) :
            # le récapitulatif entier est à redire, et c'est à lui que le client répond.
            if en_suspens:
                # « Allô », puis « oui, c'est ça » sans que l'assistante ait reparlé : la même
                # réponse, coupée en deux tours.
                propos, recapitule, a_redire = en_suspens
                en_suspens = None
            if "total" in demande and _question_posee(propos) and _fait_repeter(texte):
                en_suspens = (propos, recapitule, a_redire)
                propos, recapitule, a_redire = "", "", True
                continue
            # Une commande : la question doit au moins redire le total. « Autre chose ? »,
            # « Non merci » ne vaut pas accord.
            if refuse and not a_redire and "?" in propos and ("total" not in demande
                                                              or dits.nombre_dit(propos, demande["total"])):
                return True
            if _a_la_forme(propos, demande) and "total" in demande:
                if _dit_cette_commande(propos, recapitule if "?" in propos else "", demande):
                    return True
                if dits.montants(propos):
                    recapitule = propos
            elif _a_la_forme(propos, demande):
                if _dit_cette_demande(propos, demande) or (
                        recapitule and "?" in propos
                        and _dit_cette_demande(f"{recapitule} {propos}", demande)):
                    return True
                if len(_nombres_dits(propos)) >= 2 or "récapitul" in propos.casefold():
                    recapitule = propos
            # Une question finie est close par la réponse : la suivante repart de zéro,
            # sinon « pour cinq ? », « oui », « au nom de Durand ? » vaudraient un
            # récapitulatif. Une phrase coupée en plein milieu, elle, continue.
            finie = propos.endswith(("?", "!", "."))
            if "?" in propos or (finie and not _simple_acquiescement(texte)):
                propos = ""
    return False
