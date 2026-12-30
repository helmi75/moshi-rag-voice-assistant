"""Les téléphones qui reçoivent les notifications (ASSISTANTE-219).

Un appareil appartient à un COMPTE, donc à l'établissement de ce compte. Il part avec le
compte (ON DELETE CASCADE), au changement de mot de passe (`users.update_password`), à la
déconnexion, et quand le service d'envoi dit qu'il n'existe plus.

L'adresse d'envoi est un secret : qui la connaît peut viser l'appareil. Elle ne sort jamais
dans une page ni dans un journal ; une page porte son `empreinte`.
"""
import hashlib
from typing import Optional

from . import db, horloge

# Un compte partagé par une équipe a plusieurs téléphones ; au-delà, le plus ancien part.
MAX_PAR_COMPTE = 10


def empreinte(adresse: str) -> str:
    """La même que calcule admin.js pour reconnaître « ce téléphone »."""
    return hashlib.sha256(adresse.encode("utf-8")).hexdigest()[:16]


def enregistrer(user_id: int, adresse: str, cle: str, secret: str, nom: str) -> None:
    """Ajoute l'appareil. Déjà connu (autre compte sur le même téléphone) : il change de compte,
    sinon l'ancien continuerait d'y recevoir ses notifications."""
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO appareils (user_id, adresse, empreinte, cle, secret, nom) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(adresse) DO UPDATE SET "
            "user_id = excluded.user_id, cle = excluded.cle, secret = excluded.secret, nom = excluded.nom",
            (user_id, adresse, empreinte(adresse), cle, secret, nom))
        conn.execute(
            "DELETE FROM appareils WHERE user_id = ? AND id NOT IN "
            "(SELECT id FROM appareils WHERE user_id = ? ORDER BY id DESC LIMIT ?)",
            (user_id, user_id, MAX_PAR_COMPTE))


def lister(user_id: int) -> list[dict]:
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM appareils WHERE user_id = ? ORDER BY id", (user_id,))]


def trouver(user_id: int, appareil_id: int) -> Optional[dict]:
    """L'appareil, seulement s'il est à ce compte."""
    with db.get_conn() as conn:
        ligne = conn.execute("SELECT * FROM appareils WHERE id = ? AND user_id = ?",
                             (appareil_id, user_id)).fetchone()
    return dict(ligne) if ligne else None


def de_l_etablissement(tenant_id: int) -> list[dict]:
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT a.* FROM appareils a JOIN users u ON u.id = a.user_id "
            "WHERE u.tenant_id = ? ORDER BY a.id", (tenant_id,))]


def retirer(appareil_id: int) -> None:
    with db.get_conn() as conn:
        conn.execute("DELETE FROM appareils WHERE id = ?", (appareil_id,))


def retirer_empreinte(user_id: int, valeur: str) -> None:
    with db.get_conn() as conn:
        conn.execute("DELETE FROM appareils WHERE user_id = ? AND empreinte = ?", (user_id, valeur))


def noter_envoi(appareil_id: int) -> None:
    with db.get_conn() as conn:
        conn.execute("UPDATE appareils SET dernier_envoi_at = ? WHERE id = ?",
                     (horloge.utc_iso(), appareil_id))
