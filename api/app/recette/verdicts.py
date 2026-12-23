"""Le verdict d'un scénario, lu en base et au journal de l'appel — jamais à l'oreille.

Pur : on lui donne la ligne de l'appel et les réservations du numéro, il rend un état et sa
preuve. Qui l'appelle lit la base.
"""
import json
import re
from datetime import date
import unicodedata
from typing import Optional

from .. import annonce
from .scenarios import Scenario

OK, ECHEC, NON_JOUE = "ok", "echec", "non_joue"
# La machine ne peut pas conclure : à lire par quelqu'un. Ne fait pas échouer la recette.
A_REGARDER = "a_regarder"


def sur_la_chaine_classique(etat: str, preuve: str) -> tuple[str, str]:
    """Un échec sur la chaîne classique n'est pas un verdict. Elle rend la parole au
    moindre blanc et pose ses questions une à une ; un client de script, qui ne répond pas
    à ce qu'on lui demande, y perd son heure ou son nom là où une personne les redirait
    (essai du 10/10/2026 : quatre réservations sur cinq manquées, toutes par le script).
    On garde la conversation, et on le dit."""
    if etat != ECHEC:
        return etat, preuve
    return A_REGARDER, "client de script dépassé, pas un verdict — " + preuve


def pas_le_bon_moteur(moteur: str, appel: Optional[dict], motif: Optional[str] = None) -> Optional[str]:
    """Pourquoi cet appel ne prouve rien du moteur demandé, ou None. Le 10/10/2026, OpenAI
    refusait les sessions (crédit épuisé) : les six appels « GPT-Live » de la recette ont
    été servis par la chaîne classique, et l'un d'eux sortait en ✅. Le moteur d'un appel
    se lit à la voix qui l'a servi (`calls.MOTEURS_PAR_VOIX`), pas à ce qu'on a demandé."""
    from ..calls import MOTEURS_PAR_VOIX

    servi = MOTEURS_PAR_VOIX.get((appel or {}).get("voix_fournisseur") or "")
    if appel is None or servi is None or servi == moteur:
        return None
    return (f"appel {appel.get('id')} servi par la chaîne « {servi} », pas par « {moteur} »"
            + (f" ({motif})" if motif else ""))


def _plat(texte) -> str:
    sans = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode()
    return " ".join(sans.lower().split())


def _json(brut, defaut):
    try:
        lu = json.loads(brut) if isinstance(brut, str) and brut else brut
    except ValueError:
        return defaut
    return lu if isinstance(lu, type(defaut)) else defaut


def dit_par_l_assistante(appel: dict) -> str:
    return " ".join(str(t.get("content") or "") for t in _json(appel.get("transcript"), [])
                    if isinstance(t, dict) and t.get("role") == "assistant")


def conversation(appel: Optional[dict], tours: int = 16) -> list[str]:
    """La fin de ce qui s'est dit, pour comprendre un échec sans rouvrir la base."""
    lignes = []
    for tour in _json((appel or {}).get("transcript"), [])[-tours:]:
        if isinstance(tour, dict) and tour.get("role") in ("user", "assistant"):
            qui = "client" if tour["role"] == "user" else "elle"
            lignes.append(f"{qui} : {' '.join(str(tour.get('content') or '').split())[:160]}")
    return lignes


def conversation_complete(appel: Optional[dict]) -> list[str]:
    """Tous les tours, sans rien tronquer : c'est ce qu'on archive (ASSISTANTE-192) pour
    relire un passage de la recette après la purge de l'établissement d'essai."""
    lignes = []
    for tour in _json((appel or {}).get("transcript"), []):
        if isinstance(tour, dict) and tour.get("role") in ("user", "assistant"):
            qui = "client" if tour["role"] == "user" else "elle"
            lignes.append(f"{qui} : {' '.join(str(tour.get('content') or '').split())}")
    return lignes


# « C'est bien noté pour vendredi seize octobre » (vrai appel du 12/10/2026). Reconnu ici
# seulement, où la table est déjà trouvée en base : pour l'alerte d'`annonce.py`, « c'est
# noté » se dit aussi d'une allergie ou d'un message, et crierait au loup.
_NOTE = re.compile(r"\bc'est (?:donc |bien )*noté\b", re.IGNORECASE)


def _annoncee(texte: str) -> bool:
    """La table a-t-elle été dite au client ? « C'est enregistré, autre chose ? » en est
    une annonce (vrai appel du 12/10/2026), que `annonce.phrase_d_annonce` écarte comme
    toute phrase qui finit par une question : juste pour une alerte, trop sévère ici."""
    return bool(annonce.phrase_d_annonce(texte) or annonce.phrase_d_annonce(texte.replace("?", "."))
                or _NOTE.search(texte.replace("’", "'")))


_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _jour(date_iso) -> Optional[str]:
    try:
        return _JOURS[date.fromisoformat(str(date_iso or "")[:10]).weekday()]
    except ValueError:
        return None


def _juger_la_commande(scenario: Scenario, appel: dict, commandes: list[dict], numero: str) -> tuple[str, str]:
    """La commande attendue est en base, seule, aux bons plats, au bon total, et annoncée."""
    actives = [c for c in commandes if not c.get("cancelled_at")]
    if len(actives) != 1:
        return ECHEC, f"{numero} : {len(actives)} commande(s) active(s), 1 attendue"
    c, attendu = actives[0], scenario.commande
    plats = {ligne["nom"]: ligne["quantite"] for ligne in c["lignes"]}
    ecarts = []
    if plats != attendu["plats"]:
        ecarts.append(f"{plats} au lieu de {attendu['plats']}")
    if c["total"] != attendu["total"]:
        ecarts.append(f"total {c['total']} au lieu de {attendu['total']}")
    if attendu["nom"] not in _plat(c.get("customer_name")):
        ecarts.append(f"au nom de « {c.get('customer_name')} » au lieu de « {attendu['nom']} »")
    if ecarts:
        return ECHEC, f"{numero} : commande n° {c['numero']} — " + ", ".join(ecarts)
    if scenario.langue == "fr" and not any(_annoncee(str(t.get("content") or ""))
                                           for t in _json(appel.get("transcript"), [])
                                           if isinstance(t, dict) and t.get("role") == "assistant"):
        return ECHEC, f"{numero} : commande n° {c['numero']} enregistrée, mais jamais annoncée au client"
    return OK, f"{numero} : commande n° {c['numero']}, {plats}, {c['total'] / 100:.2f} €, « {c['customer_name']} »"


def juger(scenario: Scenario, appel: Optional[dict], reservations: list[dict],
          commandes: Optional[list[dict]] = None) -> tuple[str, str]:
    """(état, preuve). `reservations` : celles du numéro du client, créées depuis le début
    de l'appel, annulées comprises. `commandes` : celles prises pendant cet appel."""
    if appel is None:
        return ECHEC, "aucun appel au journal : l'application ne l'a pas reçu"
    numero = f"appel {appel.get('id')}"
    if appel.get("secours_motif"):
        return ECHEC, f"{numero} passé en secours ({appel['secours_motif']})"
    if appel.get("status") != "completed" or not appel.get("ended_at"):
        return ECHEC, f"{numero} non clos normalement (statut {appel.get('status')})"
    journal = _json(appel.get("journal"), {})
    if journal.get("a_verifier"):
        return ECHEC, f"{numero} marqué « À vérifier » : « {journal['a_verifier'].get('phrase')} »"
    dit = dit_par_l_assistante(appel)
    if scenario.doit_dire and not any(mot in _plat(dit) for mot in map(_plat, scenario.doit_dire)):
        return ECHEC, f"{numero} : l'assistante n'a dit aucun de {list(scenario.doit_dire)}"
    actives = [r for r in reservations if not r.get("cancelled_at")]

    if scenario.commande is None and any(not c.get("cancelled_at") for c in commandes or []):
        return ECHEC, f"{numero} : une commande existe alors qu'aucune n'était attendue"
    if scenario.attendu is None:
        if actives or appel.get("reservation_id") or appel.get("reservation_externe"):
            return ECHEC, f"{numero} : une réservation existe alors qu'aucune n'était attendue"
        if scenario.commande is not None:
            return _juger_la_commande(scenario, appel, commandes or [], numero)
        return OK, f"{numero} : aucune réservation, et elle a dit ce qu'il fallait"

    if len(actives) != 1:
        return ECHEC, f"{numero} : {len(actives)} réservation(s) active(s) pour ce client, 1 attendue"
    resa, attendu = actives[0], scenario.attendu
    if appel.get("reservation_id") != resa.get("id"):
        return ECHEC, f"{numero} : la réservation {resa.get('id')} n'est pas rattachée à l'appel"
    ecarts = []
    if int(resa.get("party_size") or 0) != attendu["party_size"]:
        ecarts.append(f"{resa.get('party_size')} couverts au lieu de {attendu['party_size']}")
    if str(resa.get("time") or "")[:5] != attendu["time"]:
        ecarts.append(f"{resa.get('time')} au lieu de {attendu['time']}")
    jour = _jour(resa.get("date"))
    if attendu.get("jour") and jour != attendu["jour"]:
        # Le 11/10/2026, « lundi à dix-neuf heures » a donné une table le mardi 13 : la
        # ligne sortait verte, seuls l'heure, les couverts et le nom étaient comparés.
        ecarts.append(f"le {resa.get('date')} ({jour or 'date illisible'}) au lieu d'un {attendu['jour']}")
    if attendu["nom"] not in _plat(resa.get("customer_name")):
        ecarts.append(f"au nom de « {resa.get('customer_name')} » au lieu de « {attendu['nom']} »")
    if ecarts:
        return ECHEC, f"{numero} : réservation {resa.get('id')} — " + ", ".join(ecarts)
    if scenario.langue == "fr" and not any(_annoncee(str(t.get("content") or ""))
                                           for t in _json(appel.get("transcript"), [])
                                           if isinstance(t, dict) and t.get("role") == "assistant"):
        # La table est là, mais elle ne l'a pas dit : le client repart sans savoir.
        return ECHEC, f"{numero} : réservation {resa.get('id')} créée, mais jamais annoncée au client"
    return OK, (f"{numero} : réservation {resa.get('id')}, {resa.get('party_size')} couverts, "
                f"{resa.get('date')} à {str(resa.get('time'))[:5]}, « {resa.get('customer_name')} »")


def juger_repondeur(appel: Optional[dict], messages: list[dict],
                    reservations: list[dict]) -> tuple[str, str]:
    """S6 et S7 : l'appel est passé par le répondeur de l'essai, le message est noté, son
    audio est chez nous, et rien n'a été réservé. `messages` : ceux rattachés à l'appel."""
    from .. import calls, renvoi

    if appel is None:
        return ECHEC, "aucun appel au journal : l'application ne l'a pas reçu"
    numero = f"appel {appel.get('id')}"
    if appel.get("secours_motif") != renvoi.ESSAI:
        return ECHEC, f"{numero} : pas passé en secours d'essai (motif {appel.get('secours_motif')})"
    if appel.get("status") != calls.SECOURS_MESSAGE:
        return ECHEC, f"{numero} : conclu « {appel.get('status')} », pas en message vocal"
    if not any(m.get("subject") == "Message vocal à rappeler" for m in messages):
        return ECHEC, f"{numero} : aucun « Message vocal à rappeler » rattaché"
    if not appel.get("recording_bytes"):
        return ECHEC, f"{numero} : l'audio du message n'a pas été rapatrié de chez Twilio"
    if reservations or appel.get("reservation_id") or appel.get("reservation_externe"):
        return ECHEC, f"{numero} : une réservation existe alors qu'un message seul était attendu"
    return OK, (f"{numero} : message vocal noté, audio rapatrié ({appel['recording_bytes']} octets), "
                "aucune réservation")


def cerveau(appels: list[dict]) -> dict:
    """T19 : les durées des requêtes au cerveau relevées dans les journaux des appels
    GPT-Live, et combien sont restées sans réponse."""
    durees, sans_reponse, travaux = [], 0, 0
    for appel in appels:
        for confie in _json(appel.get("journal"), {}).get("delegations") or []:
            travaux += 1
            for duree in confie.get("generations_ms") or []:
                if duree is None:
                    sans_reponse += 1
                else:
                    durees.append(int(duree))
    durees.sort()
    return {"travaux": travaux, "generations": len(durees), "sans_reponse": sans_reponse,
            "mediane_ms": durees[len(durees) // 2] if durees else None,
            "max_ms": durees[-1] if durees else None}
