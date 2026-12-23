"""Les commandes à emporter, rattachées à un établissement (ASSISTANTE-208).

Trois étapes : `nouvelle`, `en_preparation`, `terminee`. Une commande annulée reste en base,
horodatée par `cancelled_at`, comme une réservation. Ses lignes COPIENT le nom et le prix de
la carte : changer la carte demain ne doit pas réécrire ce qu'un client a accepté hier.

`jour` et `heure` disent le retrait, à l'heure du restaurant ; `created_at` et les heures
d'étape sont en UTC, comme partout.
"""
from typing import Optional

from . import carte, db
from .reservations import nom_lisible

NOUVELLE, EN_PREPARATION, TERMINEE = "nouvelle", "en_preparation", "terminee"
STATUTS = (NOUVELLE, EN_PREPARATION, TERMINEE)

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
          notes: Optional[str] = None, call_id: Optional[int] = None) -> dict:
    """Enregistre la commande, chiffrée ici depuis la carte, dans la même transaction : le
    prix ne vient jamais de l'appelant. Lève `carte.Refus`.

    `numero` : le numéro du jour, court, celui qu'on crie en cuisine."""
    with db.get_conn() as conn:
        # Verrou dès la lecture : deux appels au même instant auraient le même numéro.
        conn.execute("BEGIN IMMEDIATE")
        lignes, total = carte.chiffrer(carte._articles(conn, tenant_id), demandes)
        numero = conn.execute(
            "SELECT COALESCE(MAX(numero), 0) + 1 FROM commandes WHERE tenant_id = ? AND jour = ?",
            (tenant_id, jour)).fetchone()[0]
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
