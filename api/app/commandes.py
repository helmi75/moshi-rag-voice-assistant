"""Les commandes à emporter, rattachées à un établissement (ASSISTANTE-208).

Trois étapes : `nouvelle`, `en_preparation`, `terminee`. Une commande annulée reste en base,
horodatée par `cancelled_at`, comme une réservation. Ses lignes COPIENT le nom et le prix de
la carte : changer la carte demain ne doit pas réécrire ce qu'un client a accepté hier.

`jour` et `heure` disent le retrait, à l'heure du restaurant ; `created_at` et les heures
d'étape sont en UTC, comme partout.
"""
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import Optional

from . import carte, db, horloge
from .reservations import nom_lisible

NOUVELLE, EN_PREPARATION, TERMINEE = "nouvelle", "en_preparation", "terminee"
STATUTS = (NOUVELLE, EN_PREPARATION, TERMINEE)


class Doublon(Exception):
    """Cet appel, ou ce numéro avec les mêmes plats, a déjà une commande en cours."""

    def __init__(self, commande: dict):
        super().__init__(f"commande n° {commande['numero']} déjà enregistrée")
        self.commande = commande


class NonRemplacable(Exception):
    """La commande à remplacer n'est plus en cours, ou la cuisine l'a commencée."""


class PrixChange(Exception):
    """La carte a changé entre l'accord du client et l'écriture."""


DELAI_DEFAUT = 20          # minutes
DELAI_MIN, DELAI_MAX = 5, 180


def _avec_lignes(conn, commandes: list[dict]) -> list[dict]:
    for c in commandes:
        c["lignes"] = [dict(r) for r in conn.execute(
            "SELECT nom, quantite, prix, options, note FROM commande_lignes "
            "WHERE commande_id = ? ORDER BY id", (c["id"],))]
    return commandes


def creer(tenant_id: int, *, nom: str, jour: str, heure: str, demandes: list[dict],
          telephone: Optional[str] = None, numero_rappel: Optional[str] = None,
          notes: Optional[str] = None, call_id: Optional[int] = None,
          total_annonce: Optional[int] = None, sans_doublon: bool = False,
          remplace: Optional[int] = None, en_plus: bool = False) -> dict:
    """Enregistre la commande, chiffrée ici depuis la carte, dans la même transaction : le
    prix ne vient jamais de l'appelant. Lève `carte.Refus`.

    `numero` : le numéro du jour, court, celui qu'on crie en cuisine. `total_annonce` : ce que
    le client a accepté ; un autre total lève `PrixChange`. `sans_doublon` : lève `Doublon`. `remplace` : l'identifiant
    de la commande que celle-ci remplace, annulée dans la même transaction ; annuler d'abord et
    recréer ensuite laissait le client sans rien si la seconde était refusée (ASSISTANTE-216)."""
    with db.get_conn() as conn:
        # Verrou dès la lecture : deux appels au même instant auraient le même numéro.
        conn.execute("BEGIN IMMEDIATE")
        lignes, total = carte.chiffrer(carte._articles(conn, tenant_id), demandes)
        if total_annonce is not None and total != total_annonce:
            raise PrixChange
        if remplace is not None and conn.execute(
                "UPDATE commandes SET cancelled_at = ? WHERE id = ? AND tenant_id = ? AND statut = ? "
                "AND cancelled_at IS NULL AND (customer_phone = ? OR call_id = ?)",
                (horloge.utc_iso(), remplace, tenant_id, NOUVELLE, telephone, call_id)).rowcount != 1:
            raise NonRemplacable
        if sans_doublon:
            for c in _de_l_appelant(conn, tenant_id, telephone, call_id):
                # Un autre nom est un autre client, même du même téléphone : l'appel 330 du
                # 25/12/2026 a pris l'un pour l'autre, et annulé la commande du premier. Pendant un
                # même appel, les mêmes plats sous un autre nom peuvent être un nom qu'on corrige :
                # on demande (`en_plus`).
                identique = c["jour"] == jour and c["total"] == total and _plats(c["lignes"]) == _plats(lignes)
                meme_appel = call_id is not None and c["call_id"] == call_id
                if (meme_client(c["customer_name"], nom) and (identique or meme_appel)) or (
                        identique and meme_appel and not en_plus):
                    raise Doublon(c)
        # Une commande de 23 h 50 pour 0 h 20 suit la numérotation de la soirée : les deux
        # jours sont ensemble à l'écran, deux « n° 1 » s'y confondraient.
        numero = conn.execute(
            "SELECT COALESCE(MAX(numero), 0) + 1 FROM commandes WHERE tenant_id = ? AND jour IN (?, ?)",
            (tenant_id, jour, horloge.aujourd_hui().isoformat())).fetchone()[0]
        commande_id = conn.execute(
            """INSERT INTO commandes (tenant_id, call_id, numero, customer_name, customer_phone,
                                      numero_rappel, jour, heure, total, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (tenant_id, call_id, numero, nom_lisible(nom), telephone, numero_rappel,
             jour, heure, total, notes)).lastrowid
        conn.executemany(
            """INSERT INTO commande_lignes (commande_id, nom, quantite, prix, options, note)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [(commande_id, ligne["nom"], ligne["quantite"], ligne["prix"], ligne["options"],
              ligne["note"]) for ligne in lignes])
        return _lire(conn, tenant_id, commande_id)


def meme_client(a: Optional[str], b: Optional[str]) -> bool:
    """Le même nom, à une erreur d'écoute près (« Durand », « Durant »), ou l'un des deux
    donné en entier (« Marco », « Marco Ferrero »)."""
    def mots(nom) -> list[str]:
        nu = unicodedata.normalize("NFD", str(nom or "").casefold())
        return "".join(c if c.isalnum() else " " for c in nu if not unicodedata.combining(c)).split()
    x, y = mots(a), mots(b)
    if not x or not y:
        return False
    return set(x) <= set(y) or set(y) <= set(x) or SequenceMatcher(None, " ".join(x), " ".join(y)).ratio() >= 0.75


def _plats(lignes: list[dict]) -> list[tuple]:
    return sorted((x["nom"], x["quantite"], x["options"] or "") for x in lignes)


def _de_l_appelant(conn, tenant_id: int, telephone: Optional[str], call_id: Optional[int]) -> list[dict]:
    """Celles d'hier seulement si elles viennent d'être prises (il est minuit passé) : une
    commande oubliée « En préparation » n'est plus « en cours » le lendemain."""
    return _avec_lignes(conn, [dict(r) for r in conn.execute(
        """SELECT * FROM commandes WHERE tenant_id = ? AND (jour >= ? OR created_at >= ?)
           AND cancelled_at IS NULL AND statut != 'terminee' AND (customer_phone = ? OR call_id = ?) ORDER BY id""",
        (tenant_id, horloge.aujourd_hui().isoformat(), horloge.utc_iso(horloge.maintenant() - timedelta(hours=6)), telephone, call_id))])


def de_l_appelant(tenant_id: int, telephone: Optional[str], call_id: Optional[int]) -> list[dict]:
    """Les commandes en cours de ce numéro, ou prises pendant cet appel (numéro masqué)."""
    with db.get_conn() as conn:
        return _de_l_appelant(conn, tenant_id, telephone, call_id)


def de_l_appel(call_id: int) -> list[dict]:
    """Les commandes prises pendant cet appel, annulées comprises : pour sa fiche."""
    with db.get_conn() as conn:
        return _avec_lignes(conn, [dict(r) for r in conn.execute(
            "SELECT * FROM commandes WHERE call_id = ? ORDER BY id", (call_id,))])


def _lire(conn, tenant_id: int, commande_id: int) -> Optional[dict]:
    row = conn.execute("SELECT * FROM commandes WHERE id = ? AND tenant_id = ?",
                       (commande_id, tenant_id)).fetchone()
    return _avec_lignes(conn, [dict(row)])[0] if row else None


def lire(tenant_id: int, commande_id: int) -> Optional[dict]:
    with db.get_conn() as conn:
        return _lire(conn, tenant_id, commande_id)


def lister(tenant_id: int, jour: str) -> list[dict]:
    """Les commandes à retirer ce jour-là, la plus urgente d'abord, annulées comprises."""
    with db.get_conn() as conn:
        return _avec_lignes(conn, [dict(r) for r in conn.execute(
            "SELECT * FROM commandes WHERE tenant_id = ? AND jour = ? ORDER BY heure, id",
            (tenant_id, jour))])


# --- L'écran de cuisine (ASSISTANTE-209) ---------------------------------------------------

def a_l_ecran(tenant_id: int) -> list[dict]:
    """Ce que montre l'écran : les commandes du jour, celles prises ce soir pour après minuit
    (la cuisine les prépare maintenant), et celles d'hier qui ne sont pas
    finies, ou l'ont été depuis minuit — « Terminer » à 0 h 05 ne doit pas la faire
    disparaître : une fausse manœuvre ne se rattraperait plus."""
    jour = horloge.aujourd_hui()
    minuit = horloge.utc_iso(horloge.debut_du_jour(jour))
    with db.get_conn() as conn:
        return _avec_lignes(conn, [dict(r) for r in conn.execute(
            """SELECT * FROM commandes WHERE tenant_id = ? AND (jour >= ? OR (
                   jour = ? AND (statut != 'terminee' OR terminee_at >= ?)
                   AND (cancelled_at IS NULL OR cancelled_at >= ?)))
               ORDER BY jour, heure, id""",
            (tenant_id, jour.isoformat(), (jour - timedelta(days=1)).isoformat(),
             minuit, minuit))])


def changer_d_etape(tenant_id: int, commande_id: int, de: str, vers: str) -> bool:
    """Fait passer la commande de `de` à `vers`. Faux si elle n'est PLUS à l'étape `de`
    (une autre tablette l'a déplacée), si elle est annulée, ou si elle est à un autre."""
    if de not in STATUTS or vers not in STATUTS or de == vers:
        return False
    instant = horloge.utc_iso()
    with db.get_conn() as conn:
        return conn.execute(
            """UPDATE commandes SET statut = ?,
                   en_preparation_at = CASE ? WHEN 'nouvelle' THEN NULL
                                              WHEN 'en_preparation' THEN ?
                                              ELSE en_preparation_at END,
                   terminee_at = CASE ? WHEN 'terminee' THEN ? ELSE NULL END
               WHERE id = ? AND tenant_id = ? AND statut = ? AND cancelled_at IS NULL""",
            (vers, vers, instant, vers, instant, commande_id, tenant_id, de)).rowcount == 1


def annuler(tenant_id: int, commande_id: int, de: str) -> bool:
    """Annule la commande si elle est encore à l'étape `de`. Elle reste en base."""
    with db.get_conn() as conn:
        return conn.execute(
            "UPDATE commandes SET cancelled_at = ? WHERE id = ? AND tenant_id = ? "
            "AND statut = ? AND cancelled_at IS NULL",
            (horloge.utc_iso(), commande_id, tenant_id, de)).rowcount == 1


def urgence(commande: dict, delai_min: int) -> Optional[str]:
    """« En retard de 5 min », « À lancer maintenant », ou None."""
    if commande["statut"] == TERMINEE or commande["cancelled_at"]:
        return None
    try:
        retrait = datetime.strptime(f"{commande['jour']} {commande['heure']}",
                                    "%Y-%m-%d %H:%M").replace(tzinfo=horloge.FUSEAU)
    except ValueError:
        return None
    reste = int((retrait - horloge.maintenant()).total_seconds() // 60)
    if reste < 0:
        return f"En retard de {_duree(-reste)}"
    if commande["statut"] == NOUVELLE and reste <= delai_min:
        return "À lancer maintenant"
    return None


def _duree(minutes: int) -> str:
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"


def recue_il_y_a(commande: dict) -> str:
    recue = horloge.lire_utc(commande["created_at"])
    minutes = int((horloge.maintenant() - recue).total_seconds() // 60) if recue else 0
    return f"Reçue il y a {_duree(minutes)}" if minutes > 0 else "Reçue à l'instant"
