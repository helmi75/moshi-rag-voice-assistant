"""Prévenir le restaurateur : un e-mail à chaque réservation prise, modifiée, annulée, et à
chaque message pris au téléphone.

Jusqu'ici il fallait se connecter à l'admin pour savoir qu'une table venait d'être prise :
le produit travaillait, personne ne le voyait. Une réservation que la salle découvre à
l'heure du service, un rappel promis que personne ne passe — c'est le restaurateur qui
passe pour quelqu'un qui ne rappelle pas.

Deux règles, et elles priment sur tout :

1. **Jamais sur le chemin de l'appel.** `planifier` confie l'envoi au registre de tâches
   (app/taches.py) et rend la main : le résultat de l'outil revient au modèle sans
   attendre le SMTP, sinon chaque réservation coûterait 0,5 à 3 s de blanc au téléphone.
2. **Jamais d'exception vers l'appel.** Un SMTP en panne se journalise ; il ne fait pas
   s'excuser l'assistante d'un « problème technique » ni perdre la réservation.

Destinataires : les comptes restaurateurs de l'établissement (ils ont déjà un e-mail) et,
en plus, `tenants.notify_email` si le gérant veut une boîte partagée (salle@…).
SMTP générique (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`,
`SMTP_SSL`) : aucun fournisseur imposé. Sans `SMTP_HOST`, rien ne part et rien ne casse.

Le prompt dit au CLIENT que l'assistante n'envoie jamais d'e-mail : c'est vrai — ceux-ci
vont au restaurateur. Le SMS de confirmation au client, lui, est décrit dans app/sms.py.
"""
import asyncio
import os
import smtplib
import ssl
import time
from datetime import date
from email.message import EmailMessage
from typing import Optional

from loguru import logger

from . import db, horloge, placement, pousser, taches, telegram, tenants, users

EVENEMENTS = ("reservation_creee", "reservation_modifiee", "reservation_annulee", "message_pris",
              "message_vocal", "annonce_sans_trace")


def _config() -> dict:
    return {
        "host": os.getenv("SMTP_HOST", "").strip(),
        "port": int(os.getenv("SMTP_PORT", "").strip() or 587),
        "user": os.getenv("SMTP_USER", "").strip(),
        "password": os.getenv("SMTP_PASSWORD", ""),
        "from": os.getenv("SMTP_FROM", "").strip(),
        "ssl": os.getenv("SMTP_SSL", "0").strip().lower() in ("1", "true", "oui"),
        "timeout": float(os.getenv("SMTP_TIMEOUT", "").strip() or 10),
    }


def actif() -> bool:
    """Un serveur et un expéditeur : sans les deux, on n'envoie rien — et on ne casse rien."""
    cfg = _config()
    return bool(cfg["host"] and cfg["from"])


def destinataires(tenant) -> list[str]:
    """Les comptes restaurateurs de l'établissement, puis l'adresse de notification
    éventuelle ; sans doublon, dans cet ordre. Le super-admin n'y est jamais : il
    n'appartient à aucun établissement.

    Un établissement de démonstration (ASSISTANTE-139) ne prévient PERSONNE : on y fait
    essayer des réservations à un restaurateur démarché, et son `notify_email` ne doit
    jamais recevoir un essai comme s'il s'agissait d'un client."""
    if tenants.est_demo(tenant):
        return []
    adresses: list[str] = []
    for compte in users.list_users(tenant.id):
        if compte.email and compte.email not in adresses:
            adresses.append(compte.email)
    supplement = (getattr(tenant, "notify_email", None) or "").strip().lower()
    if supplement and supplement not in adresses:
        adresses.append(supplement)
    return adresses


def _date_lettres(iso) -> str:
    try:
        return horloge.en_toutes_lettres(date.fromisoformat(str(iso)))
    except (TypeError, ValueError):
        return str(iso)


def _heure(hhmm) -> str:
    texte = str(hhmm or "")
    return texte.replace(":", "h", 1) if ":" in texte else texte


def _lien(chemin: str) -> str:
    base = "".join(os.getenv("PUBLIC_URL", "").split()).rstrip("/")
    return f"{base}{chemin}" if base else ""


def _telephone(numero) -> str:
    return numero or "numéro masqué (pas de rappel possible)"


def _resa_lignes(r: dict) -> list[str]:
    lignes = [f"Nom : {r.get('customer_name') or '—'}",
              f"Date : {_date_lettres(r.get('date'))} à {_heure(r.get('time'))}",
              f"Couverts : {r.get('party_size')}",
              f"Téléphone : {_telephone(r.get('customer_phone'))}"]
    if r.get("table"):
        lignes.append(f"Table : {r['table']}")
    if r.get("notes"):
        lignes.append(f"Demandes : {r['notes']}")
    return lignes


def _avec_table(evenement: str, donnees: dict) -> dict:
    """La table attribuée (ASSISTANTE-214), relue au moment d'écrire. Le plan en panne ne
    retient pas l'e-mail."""
    resa = donnees.get("reservation")
    if not resa or not resa.get("tenant_id"):
        return donnees
    try:
        resa = placement.annoter([dict(resa)])[0]
        if evenement == "reservation_annulee" and resa["table"] == placement.A_PLACER:
            resa["table"] = None
        return {**donnees, "reservation": resa}
    except Exception as exc:
        logger.warning(f"e-mail sans la table ({type(exc).__name__}: {exc})")
        return donnees


def _commande_lignes(c: dict) -> list[str]:
    from . import carte

    lignes = [f"Nom : {c.get('customer_name') or '—'}",
              f"Retrait : {_heure(c.get('heure'))}",
              f"Téléphone : {_telephone(c.get('customer_phone') or c.get('numero_rappel'))}", ""]
    for x in c.get("lignes") or []:
        details = ", ".join(d for d in (x.get("options"), x.get("note")) if d)
        lignes.append(f"{x['quantite']} × {x['nom']}" + (f" ({details})" if details else ""))
    lignes += ["", f"Total : {carte.euros(c['total'])} €, à régler sur place"]
    if c.get("notes"):
        lignes.append(f"Demandes : {c['notes']}")
    return lignes


def sujet_et_corps(evenement: str, tenant, donnees: dict) -> tuple[str, str]:
    """Texte brut, en français, lisible sur un téléphone entre deux services."""
    nom_resto = tenant.name
    pied = []
    if _lien("/admin"):
        if evenement.startswith("commande_"):
            pied.append(f"Commandes : {_lien(f'/admin/tenants/{tenant.id}/commandes')}")
        else:
            pied.append(f"Réservations : {_lien('/admin/reservations')}")
        if donnees.get("appel_id"):
            pied.append(f"Réécouter l'appel : {_lien(f'/admin/calls/{donnees['appel_id']}')}")
    pied.append(f"— L'assistante téléphonique de {nom_resto}")

    if evenement == "reservation_creee":
        r = donnees["reservation"]
        sujet = (f"Nouvelle réservation — {r.get('customer_name')}, "
                 f"{_date_lettres(r.get('date'))} à {_heure(r.get('time'))}, {r.get('party_size')} couverts")
        corps = [f"Une réservation vient d'être prise au téléphone pour {nom_resto}.", ""]
        corps += _resa_lignes(r)
    elif evenement == "reservation_modifiee":
        avant, r = donnees.get("avant") or {}, donnees["reservation"]
        sujet = (f"Réservation modifiée — {r.get('customer_name')}, "
                 f"{_date_lettres(r.get('date'))} à {_heure(r.get('time'))}")
        corps = [f"Un client a modifié sa réservation par téléphone ({nom_resto}).", ""]
        if avant:
            corps.append(f"Avant : {_date_lettres(avant.get('date'))} à {_heure(avant.get('time'))}, "
                         f"{avant.get('party_size')} couverts")
        corps.append("Maintenant :")
        corps += _resa_lignes(r)
    elif evenement == "reservation_annulee":
        r = donnees["reservation"]
        sujet = (f"Réservation annulée — {r.get('customer_name')}, "
                 f"{_date_lettres(r.get('date'))} à {_heure(r.get('time'))}")
        corps = [f"Un client a annulé sa réservation par téléphone ({nom_resto}). La table est libérée.", ""]
        corps += _resa_lignes(r)
    elif evenement in ("commande_creee", "commande_annulee"):
        c = donnees["commande"]
        faite = evenement == "commande_creee"
        sujet = (f"{'Nouvelle commande' if faite else 'Commande annulée'} n° {c['numero']} — "
                 f"{c.get('customer_name')}, retrait {_heure(c.get('heure'))}")
        corps = [f"Une commande à emporter vient d'être {'prise' if faite else 'annulée'} au "
                 f"téléphone pour {nom_resto}.", ""]
        if donnees.get("remplacee_par"):
            corps += [f"Le client l'a changée : elle est remplacée par la n° {donnees['remplacee_par']}.", ""]
        corps += _commande_lignes(c)
    elif evenement == "message_pris":
        sujet = f"Rappel promis — {donnees.get('subject') or 'message pris au téléphone'}"
        corps = [f"L'assistante a pris un message et a promis un rappel ({nom_resto}).", "",
                 f"Objet : {donnees.get('subject') or '—'}"]
        if donnees.get("details"):
            corps.append(f"Message : {donnees['details']}")
        if donnees.get("customer_name"):
            corps.append(f"De la part de : {donnees['customer_name']}")
        rappel, appelant = donnees.get("numero_rappel"), donnees.get("caller_number")
        if rappel:
            # Dicté par l'appelant : le dire, pour qu'un numéro mal compris ne passe pas
            # pour un numéro vérifié.
            corps.append(f"Rappeler le : {rappel} (numéro donné par l'appelant"
                         f"{'' if appelant else ', appel masqué'})")
            if appelant and appelant != rappel:
                corps.append(f"Numéro de l'appel : {appelant}")
        else:
            corps.append(f"Rappeler le : {_telephone(appelant)}")
    elif evenement == "message_vocal":
        # ASSISTANTE-118 : l'assistante était en panne, le client a parlé au répondeur.
        # Personne ne lui a rien promis de vive voix : c'est au restaurant de rappeler.
        sujet = "Message vocal à rappeler — l'assistante était indisponible"
        corps = [f"L'assistante de {nom_resto} ne pouvait pas répondre : le client a laissé "
                 f"un message vocal de {donnees.get('secondes') or '?'} s.", "",
                 f"Rappeler le : {_telephone(donnees.get('caller_number'))}",
                 "Le message s'écoute dans la fiche de l'appel (lien ci-dessous), quelques "
                 "instants après cet e-mail."]
    elif evenement == "annonce_sans_trace":
        # ASSISTANTE-137 : le client est reparti en croyant sa table réservée. On ne dit
        # que ce qu'on sait : ce qu'elle a dit, et que rien n'est au carnet pour cet appel.
        sujet = "À vérifier — une réservation annoncée au téléphone n'est pas enregistrée"
        corps = [f"Pendant un appel pour {nom_resto}, l'assistante a dit au client :", "",
                 f"« {donnees.get('phrase') or '—'} »", "",
                 "Or rien n'a été enregistré pendant cet appel : ni réservation, ni message.",
                 "Le client pense probablement que sa table est réservée.", "",
                 f"Rappeler le : {_telephone(donnees.get('caller_number'))}",
                 "Ce qu'il a demandé (jour, heure, couverts, nom) se lit dans la fiche de l'appel."]
    else:
        raise ValueError(f"évènement inconnu : {evenement!r}")
    return sujet, "\n".join(corps + [""] + pied)


# Le 04/10/2026, une réservation modifiée n'a prévenu personne : le serveur de messagerie a
# refusé la poignée de main TLS (« tlsv1 alert protocol version »). Mesuré le même jour
# depuis le serveur : 2 connexions refusées sur 60, la suivante passe. Une seule tentative
# perdait donc un e-mail sur trente.
_TENTATIVES = 3
_PAUSE_ENTRE_TENTATIVES = 1.0          # secondes ; on est dans un thread, pas sur l'appel


def _envoyer_sync(adresses: list[str], sujet: str, corps: str) -> int:
    """Remet le message, et rend le nombre de tentatives qu'il a fallu.

    On ne retente que ce qui précède la remise (connexion, chiffrement, identification) :
    coupé pendant la remise, on ne sait pas si le serveur a pris le message, et le rejouer
    le ferait arriver en double."""
    cfg = _config()
    message = EmailMessage()
    message["Subject"] = sujet
    message["From"] = cfg["from"]
    message["To"] = ", ".join(adresses)
    message.set_content(corps)
    contexte = ssl.create_default_context()
    for tentative in range(1, _TENTATIVES + 1):
        remise = False
        try:
            if cfg["ssl"]:
                connexion = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=cfg["timeout"], context=contexte)
            else:
                connexion = smtplib.SMTP(cfg["host"], cfg["port"], timeout=cfg["timeout"])
            with connexion as serveur:
                if not cfg["ssl"]:
                    serveur.ehlo()
                    if serveur.has_extn("starttls"):
                        serveur.starttls(context=contexte)
                        serveur.ehlo()
                if cfg["user"]:
                    serveur.login(cfg["user"], cfg["password"])
                remise = True
                serveur.send_message(message)
            return tentative
        except smtplib.SMTPAuthenticationError:
            raise          # un mot de passe refusé ne devient pas bon ; insister bloque la boîte
        except OSError:    # réseau, TLS (ssl.SSLError) et erreurs SMTP en descendent tous
            if remise or tentative == _TENTATIVES:
                raise
            time.sleep(_PAUSE_ENTRE_TENTATIVES)
    return _TENTATIVES     # jamais atteint : la dernière tentative rend ou lève


async def notifier(tenant, evenement: str, donnees: dict) -> bool:
    """Envoie l'e-mail, dans un thread. Vrai s'il est parti. NE LÈVE JAMAIS : un SMTP en
    panne se journalise, il ne remonte pas jusqu'à l'appel en cours."""
    if not actif():
        return False
    try:
        adresses = await asyncio.to_thread(destinataires, tenant)
        if not adresses:
            logger.info(f"notification {evenement} : aucun destinataire pour {tenant.name}")
            return False
        sujet, corps = sujet_et_corps(evenement, tenant, await asyncio.to_thread(_avec_table, evenement, donnees))
        tentatives = await asyncio.to_thread(_envoyer_sync, adresses, sujet, corps)
        # Le nombre de tentatives reste au journal : c'est ainsi qu'on voit le serveur de
        # messagerie se dégrader avant qu'un e-mail ne soit perdu.
        logger.info(f"notification {evenement} envoyée à {len(adresses)} adresse(s) ({tenant.name})"
                    + (f", à la tentative {tentatives}" if tentatives > 1 else ""))
        return True
    except Exception as exc:
        logger.warning(f"notification {evenement} non envoyée ({type(exc).__name__}: {exc}) "
                       "— l'appel n'en sait rien, c'est voulu")
        return False


async def envoyer(adresses: list[str], sujet: str, corps: str) -> bool:
    """Un e-mail qui ne concerne aucun établissement (une demande de rappel venue du
    site, app/rappel.py). Même règle que `notifier` : NE LÈVE JAMAIS."""
    if not actif() or not adresses:
        return False
    try:
        await asyncio.to_thread(_envoyer_sync, adresses, sujet, corps)
        return True
    except Exception as exc:
        logger.warning(f"e-mail « {sujet} » non envoyé ({type(exc).__name__}: {exc})")
        return False


def planifier(tenant, evenement: str, donnees: dict) -> Optional[asyncio.Task]:
    """Ce que `run_tool` appelle : lance l'envoi en tâche de fond et rend la main tout de
    suite. L'e-mail et la notification du téléphone sont deux tâches : l'un éteint ou en panne
    ne retient pas l'autre. Rend la tâche de l'e-mail, None si le SMTP n'est pas configuré."""
    if pousser.actif():
        taches.lancer(pousser.notifier(tenant, evenement, donnees),
                      nom=f"notification {evenement} → {tenant.name}")
    if not actif():
        return None
    return taches.lancer(notifier(tenant, evenement, donnees),
                         nom=f"e-mail {evenement} → {tenant.name}")


async def prevenir_solde_twilio(solde: Optional[float], devise: Optional[str],
                                seuil: float) -> bool:
    """Le solde Twilio passe sous le seuil, ou le compte est suspendu (`solde` None) : on
    écrit aux super-admins, une fois par épisode (app/supervision.py). Le 12/10/2026 le
    compte s'est vidé et la ligne est restée morte onze jours sans que rien ne prévienne.
    NE LÈVE JAMAIS ; sans SMTP, rien."""
    if solde is None:
        telegram.expedier("Helmane : compte Twilio suspendu, la ligne ne prend plus d'appel.")
    else:
        telegram.expedier(f"Helmane : solde Twilio bas, {solde:.2f} {devise or 'USD'} "
                          f"(seuil {seuil:.2f}). À recharger dans la console Twilio.")
    if not actif():
        return False
    try:
        comptes = await db.hors_boucle(users.list_users)
        adresses = []
        for compte in comptes:
            if compte.is_superadmin and compte.email and compte.email not in adresses:
                adresses.append(compte.email)
        if solde is None:
            sujet = "Helmane — compte Twilio suspendu : la ligne ne prend plus d'appel"
            corps = ["Twilio refuse nos identifiants : le compte n'est plus actif, le plus souvent",
                     "faute de solde. Aucun appel n'est reçu ni émis, sur aucun numéro.", ""]
        else:
            sujet = f"Helmane — solde Twilio bas : {solde:.2f} {devise or 'USD'}"
            corps = [f"Le solde du compte Twilio est de {solde:.2f} {devise or 'USD'}, sous le seuil",
                     f"de {seuil:.2f}. À zéro, Twilio suspend le compte et la ligne ne prend plus",
                     "d'appel. La recette automatique ne part plus sous ce seuil.", ""]
        corps += ["À faire : recharger le compte dans la console Twilio (Billing). Le contrôle",
                  "« Solde Twilio » de la supervision repasse au vert à la relève suivante.", "",
                  "Pas d'autre e-mail pour cet épisode."]
        return await envoyer(adresses, sujet, "\n".join(corps))
    except Exception as exc:
        logger.warning(f"e-mail de solde Twilio non envoyé ({type(exc).__name__}: {exc})")
        return False


async def prevenir_credit_openai(le_utc: str) -> bool:
    """ASSISTANTE-151 : prévient les comptes super-admin que les sessions GPT-Live sont
    refusées faute de crédit. Aucun établissement n'est concerné (le restaurateur ne lit
    jamais « OpenAI ») : on n'écrit qu'à l'exploitant. NE LÈVE JAMAIS ; sans SMTP, rien."""
    telegram.expedier("Helmane : crédit OpenAI épuisé, GPT-Live est refusé. "
                      "La chaîne classique sert les appels ; recharger le crédit OpenAI.")
    if not actif():
        return False
    try:
        comptes = await db.hors_boucle(users.list_users)
        adresses = []
        for compte in comptes:
            if compte.is_superadmin and compte.email and compte.email not in adresses:
                adresses.append(compte.email)
        local = horloge.au_restaurant(le_utc)
        quand = local.strftime("%d/%m/%Y à %H h %M") if local else le_utc
        sujet = "Helmane — crédit OpenAI épuisé : GPT-Live est refusé"
        corps = [f"Le {quand}, une session GPT-Live a été refusée : crédit OpenAI épuisé.", "",
                 "Ce qui se passe : la chaîne classique sert les appels à la place, sans coupure ;",
                 "les établissements réglés sur GPT-Live n'ont plus cette voix tant que le crédit",
                 "n'est pas rechargé.", "",
                 "À faire : recharger le crédit dans la console OpenAI. Le contrôle « Crédit OpenAI »",
                 "de la supervision repasse au vert dès qu'une session s'ouvre de nouveau.", "",
                 "Pas d'autre e-mail pour cet épisode."]
        return await envoyer(adresses, sujet, "\n".join(corps))
    except Exception as exc:
        logger.warning(f"e-mail de crédit OpenAI non envoyé ({type(exc).__name__}: {exc})")
        return False
