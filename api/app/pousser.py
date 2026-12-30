"""Notifications sur le téléphone du restaurateur (ASSISTANTE-219), au standard Web Push.

Le message passe par le service du fabricant du navigateur (Google pour Chrome), chiffré pour
l'appareil : ce service voit qu'un message part, pas ce qu'il dit. Il s'affiche pourtant sur
un écran VERROUILLÉ, au comptoir : jamais de nom, de numéro ni de propos d'un client (Helmi,
23/12/2026).

Mêmes règles que l'e-mail (app/notifications.py) : jamais sur le chemin de l'appel, jamais
d'exception vers lui. Sans `PUSH_CLE_PRIVEE`, rien ne part et la page est masquée.

Le chiffrement (RFC 8291) et la signature (RFC 8292) sont écrits ici avec `cryptography`,
vérifiés contre l'exemple de la RFC : pywebpush aurait ajouté quatre paquets, et suit les
redirections, ce qu'on refuse (voir `adresse_admise`).

    python -m app.pousser     # fabrique une clé, à poser dans le .env du serveur
"""
import asyncio
import base64
import functools
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Optional
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from loguru import logger

from . import appareils, db, horloge, tenants

# L'adresse d'envoi vient du navigateur, donc de l'utilisateur : sans cette liste, un compte
# ferait appeler l'adresse de son choix par notre serveur, réseau interne compris.
_HOTES = ("fcm.googleapis.com", "updates.push.services.mozilla.com")
_DOMAINES = (".push.apple.com", ".notify.windows.com")
# Un téléphone éteint reçoit au rallumage ce qui a moins de quatre heures : au-delà, le
# service est passé et la page dit la même chose.
_DUREE_SECONDES = 4 * 3600
# Ses propres fils : ceux d'asyncio servent la base pendant les appels, et quelques téléphones
# vers un service d'envoi muet (10 s chacun) les prendraient tous — un blanc au bout du fil.
_FILS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="notification")


def _b64(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode("ascii")


def _octets(texte: str) -> bytes:
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


def _point(cle: ec.EllipticCurvePublicKey) -> bytes:
    return cle.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


@functools.lru_cache(maxsize=2)
def _lire_cle(texte: str) -> Optional[ec.EllipticCurvePrivateKey]:
    if not texte:
        return None
    try:
        return ec.derive_private_key(int.from_bytes(_octets(texte), "big"), ec.SECP256R1())
    except ValueError:
        logger.error("[notifications] PUSH_CLE_PRIVEE illisible : aucune notification ne partira")
        return None


def _cle() -> Optional[ec.EllipticCurvePrivateKey]:
    return _lire_cle(os.getenv("PUSH_CLE_PRIVEE", "").strip())


def actif() -> bool:
    return _cle() is not None


def cle_publique() -> str:
    """Celle que le navigateur demande pour s'abonner."""
    cle = _cle()
    return _b64(_point(cle.public_key())) if cle else ""


def adresse_admise(adresse: str) -> bool:
    try:
        url = urlsplit(adresse)
        port = url.port
    except ValueError:
        return False
    hote = url.hostname or ""
    return (len(adresse) <= 1000 and url.scheme == "https" and port in (None, 443)
            and url.username is None and url.password is None
            and (hote in _HOTES or hote.endswith(_DOMAINES)))


def cles_valides(cle: str, secret: str) -> bool:
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _octets(cle))
        return len(_octets(secret)) == 16
    except ValueError:
        return False


def _hkdf(sel: bytes, matiere: bytes, info: bytes, taille: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=taille, salt=sel, info=info).derive(matiere)


def chiffrer(clair: bytes, cle: str, secret: str, *, sel: Optional[bytes] = None,
             ephemere: Optional[ec.EllipticCurvePrivateKey] = None) -> bytes:
    """RFC 8291 : lisible par ce seul appareil. `sel` et `ephemere` ne servent qu'au test."""
    sel = sel or os.urandom(16)
    ephemere = ephemere or ec.generate_private_key(ec.SECP256R1())  # nosemgrep: insufficient-ec-key-size — P-256 imposée par la RFC 8291
    a_lui, a_nous = _octets(cle), _point(ephemere.public_key())
    commun = ephemere.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), a_lui))
    matiere = _hkdf(_octets(secret), commun, b"WebPush: info\0" + a_lui + a_nous, 32)
    chiffre = AESGCM(_hkdf(sel, matiere, b"Content-Encoding: aes128gcm\0", 16)).encrypt(
        _hkdf(sel, matiere, b"Content-Encoding: nonce\0", 12), clair + b"\x02", None)
    return sel + (4096).to_bytes(4, "big") + bytes([len(a_nous)]) + a_nous + chiffre


def _autorisation(adresse: str) -> str:
    """RFC 8292 : signe l'envoi, pour ce service-là et douze heures au plus."""
    contact = "".join(os.getenv("PUBLIC_URL", "").split())
    url = urlsplit(adresse)
    corps = ".".join(_b64(json.dumps(x, separators=(",", ":")).encode()) for x in (
        {"typ": "JWT", "alg": "ES256"},
        {"aud": f"https://{url.hostname}", "exp": int(time.time()) + 12 * 3600,
         "sub": contact if contact.startswith("https://") else "https://helmane.fr"}))
    r, s = decode_dss_signature(_cle().sign(corps.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={corps}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={cle_publique()}"


def envoyer(appareil: dict, titre: str, texte: str, chemin: str) -> bool:
    """Un envoi, vers un appareil. Vrai si le service l'a pris. NE LÈVE JAMAIS, et n'écrit
    jamais l'adresse au journal. Un appareil que le service ne connaît plus est retiré."""
    try:
        if not adresse_admise(appareil["adresse"]):
            return False
        message = json.dumps({"titre": titre, "texte": texte, "chemin": chemin}, ensure_ascii=False)
        reponse = httpx.post(
            appareil["adresse"], content=chiffrer(message.encode(), appareil["cle"], appareil["secret"]),
            headers={"Authorization": _autorisation(appareil["adresse"]), "Content-Encoding": "aes128gcm",
                     "Content-Type": "application/octet-stream", "TTL": str(_DUREE_SECONDES),
                     "Urgency": "high"},
            timeout=10, follow_redirects=False)
        if reponse.status_code in (404, 410):
            appareils.retirer(appareil["id"])
            logger.info(f"[notifications] appareil {appareil['id']} retiré : il n'existe plus")
            return False
        if not reponse.is_success:
            logger.warning(f"[notifications] appareil {appareil['id']} : refus HTTP {reponse.status_code}")
            return False
        appareils.noter_envoi(appareil["id"])
        return True
    except Exception as exc:   # jamais le message : httpx y recopie l'adresse
        logger.warning(f"[notifications] appareil {appareil.get('id')} : échec ({type(exc).__name__})")
        return False


def _quand(jour, heure) -> str:
    try:
        jour = horloge.en_toutes_lettres(date.fromisoformat(str(jour))).rsplit(" ", 1)[0]
    except ValueError:
        jour = str(jour)
    return f"{jour[:1].upper()}{jour[1:]} à {str(heure).replace(':', ' h ', 1).removesuffix(' 00')}"


def message(evenement: str, tenant_id: int, donnees: dict) -> tuple[str, str, str]:
    """(titre, texte, page à ouvrir). Rien de personnel : voir l'en-tête du module."""
    appel = donnees.get("appel_id")
    fiche = f"/admin/calls?open={int(appel)}" if appel else "/admin/calls"
    if evenement.startswith("reservation_"):
        r = donnees["reservation"]
        titre = {"reservation_creee": "Nouvelle réservation", "reservation_modifiee": "Réservation modifiée",
                 "reservation_annulee": "Réservation annulée"}[evenement]
        couverts = int(r.get("party_size") or 0)
        return (titre, f"{_quand(r.get('date'), r.get('time'))}, {couverts} couvert{'s' if couverts > 1 else ''}",
                f"/admin/reservations?vue=jour&jour={r.get('date')}")
    if evenement.startswith("commande_"):
        c = donnees["commande"]
        page = f"/admin/tenants/{tenant_id}/commandes"
        if evenement == "commande_creee":
            articles = sum(int(x["quantite"]) for x in c.get("lignes") or [])
            return (f"Nouvelle commande n° {c['numero']}",
                    f"Retrait à {str(c.get('heure')).replace(':', ' h ', 1).removesuffix(' 00')}, "
                    f"{articles} article{'s' if articles > 1 else ''}", page)
        suite = donnees.get("remplacee_par")
        return (f"Commande n° {c['numero']} annulée",
                f"Remplacée par la n° {suite}" if suite else "Le client l'a annulée au téléphone", page)
    return {
        "message_pris": ("Un client attend un rappel", "Son message est dans l'application", fiche),
        "message_vocal": ("Message vocal à écouter", "L'assistante était indisponible", fiche),
        "annonce_sans_trace": ("Réservation à vérifier",
                               "Annoncée au téléphone, mais pas enregistrée", fiche),
    }[evenement]


async def notifier(tenant, evenement: str, donnees: dict) -> int:
    """Prévient les téléphones de l'établissement ; rend combien ont été servis. NE LÈVE JAMAIS.
    Un établissement de démonstration ne prévient personne, comme pour l'e-mail."""
    try:
        if tenants.est_demo(tenant):
            return 0
        cibles = await db.hors_boucle(appareils.de_l_etablissement, tenant.id)
        if not cibles:
            return 0
        contenu = message(evenement, tenant.id, donnees)
        servis = sum(await asyncio.gather(*(
            asyncio.get_running_loop().run_in_executor(_FILS, envoyer, a, *contenu) for a in cibles)))
        logger.info(f"[notifications] {evenement} : {servis} appareil(s) sur {len(cibles)} ({tenant.name})")
        return servis
    except Exception as exc:
        logger.warning(f"[notifications] {evenement} non envoyée ({type(exc).__name__})")
        return 0


if __name__ == "__main__":
    _neuve = ec.generate_private_key(ec.SECP256R1())  # nosemgrep: insufficient-ec-key-size — P-256 imposée par la RFC 8292
    print("PUSH_CLE_PRIVEE=" + _b64(_neuve.private_numbers().private_value.to_bytes(32, "big")))
