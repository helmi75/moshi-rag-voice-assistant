"""Le plan de salle d'un établissement : espaces, tables, décor (ASSISTANTE-213).

Un espace est un étage, une salle ou une terrasse. Les positions sont des CENTIMÈTRES depuis
le coin en haut à gauche de l'espace, au centre de la table : le dessin (relief ou à plat) se
déduit de ces nombres, il n'est jamais enregistré.

Toute lecture et toute écriture portent `tenant_id` : l'identifiant d'une table vient d'une
adresse, il n'ouvre rien à lui seul. Les positions sont bornées ICI, pas dans le navigateur :
une table hors de son espace ne se verrait plus, donc ne se rattraperait plus.
"""
import re
import unicodedata
from typing import Optional

from . import db

NOM_MAX = 40
NOM_TABLE_MAX = 12          # écrit au-dessus de la table, sur le dessin
ESPACES_MAX = 12
TABLES_MAX = 150            # par établissement
DECORS_MAX = 40             # par espace
PLACES_MAX = 30
COTE_MIN, COTE_MAX = 200, 4000      # un espace, de 2 à 40 m de côté
DECOR_MIN, DECOR_MAX = 10, 4000
LARGEUR_DEFAUT, PROFONDEUR_DEFAUT = 1000, 700
PAS_ROTATION = 15

GENRES = {"salle": "Salle", "terrasse": "Terrasse"}
FORMES = {"ronde": "Ronde", "rectangle": "Rectangle"}
# Ce qu'on peut poser, avec ses dimensions de départ.
DECORS = {"mur": ("Mur", 300, 15), "bar": ("Bar", 300, 70), "plante": ("Plante", 50, 50)}

_METRES = re.compile(r"([0-9]{1,2})(?:[.,]([0-9]{1,2}))?\s*m?")


class Refus(Exception):
    """La saisie ne tient pas. Le message se lit tel quel."""


# --- La saisie ----------------------------------------------------------------------------

def _ligne(texte) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in str(texte or "")).split())


def _cle(nom) -> str:
    return unicodedata.normalize("NFKC", _ligne(nom)).casefold()


def _nom(saisie, maximum: int, quoi: str) -> str:
    nom = _ligne(saisie)
    if not nom:
        raise Refus(f"Donnez un nom à {quoi}.")
    if len(nom) > maximum:
        raise Refus(f"Le nom de {quoi} fait {maximum} caractères au plus.")
    return nom


def centimetres(saisie, mini: int, maxi: int, quoi: str) -> int:
    """« 2,5 » mètres → 250. Lève `Refus` hors des bornes, plutôt que de corriger en silence."""
    trouve = _METRES.fullmatch(_ligne(saisie))
    valeur = int(trouve[1]) * 100 + int((trouve[2] or "0").ljust(2, "0")) if trouve else None
    if valeur is None or not mini <= valeur <= maxi:
        raise Refus(f"{quoi} : un nombre de mètres entre {metres(mini)} et {metres(maxi)}.")
    return valeur


def metres(cm: int) -> str:
    """250 → « 2,5 »."""
    entier, reste = divmod(int(cm), 100)
    return f"{entier},{reste:02d}".rstrip("0").rstrip(",") if reste else str(entier)


def _entier(saisie, mini: int, maxi: int, message: str) -> int:
    texte = str(saisie if saisie is not None else "").strip()
    if not (texte.isascii() and texte.isdigit() and len(texte) <= 6) or not mini <= int(texte) <= maxi:
        raise Refus(message)
    return int(texte)


def _choix(saisie, permis: dict, quoi: str) -> str:
    if saisie not in permis:
        raise Refus(f"{quoi} : choix inconnu.")
    return saisie


def _rotation(saisie) -> int:
    degres = _entier(saisie, 0, 360, "La rotation se donne en degrés, de 0 à 360.")
    return round(degres / PAS_ROTATION) * PAS_ROTATION % 360


def _dans(valeur, maximum: int) -> int:
    return max(0, min(int(valeur), maximum))


# --- Lire ----------------------------------------------------------------------------------

def _espace(conn, tenant_id: int, espace_id: int) -> Optional[dict]:
    ligne = conn.execute("SELECT * FROM salle_espaces WHERE id = ? AND tenant_id = ?",
                         (espace_id, tenant_id)).fetchone()
    return dict(ligne) if ligne else None


# Une table et un décor n'ont pas de `tenant_id` : ils le tiennent de leur espace, et ne
# peuvent donc pas s'en écarter. Toute recherche passe par cette jointure.
_OBJET = {
    "tables": "SELECT o.*, e.largeur AS e_largeur, e.profondeur AS e_profondeur FROM salle_tables o "
              "JOIN salle_espaces e ON e.id = o.espace_id WHERE o.id = ? AND e.tenant_id = ?",
    "decors": "SELECT o.*, e.largeur AS e_largeur, e.profondeur AS e_profondeur FROM salle_decors o "
              "JOIN salle_espaces e ON e.id = o.espace_id WHERE o.id = ? AND e.tenant_id = ?"}
_DEPLACER = {"tables": "UPDATE salle_tables SET x = ?, y = ? WHERE id = ?",
             "decors": "UPDATE salle_decors SET x = ?, y = ? WHERE id = ?"}
_SUPPRIMER = {"tables": "DELETE FROM salle_tables WHERE id = ?",
              "decors": "DELETE FROM salle_decors WHERE id = ?"}


def _objet(conn, tenant_id: int, sorte: str, objet_id: int) -> Optional[dict]:
    ligne = conn.execute(_OBJET[sorte], (objet_id, tenant_id)).fetchone()
    return dict(ligne) if ligne else None


def _tables(conn, tenant_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT t.* FROM salle_tables t JOIN salle_espaces e ON e.id = t.espace_id "
        "WHERE e.tenant_id = ? ORDER BY e.position, e.id, t.id", (tenant_id,))]


def plan(tenant_id: int) -> list[dict]:
    """Les espaces dans l'ordre, chacun avec ses `tables` et ses `decors`."""
    with db.get_conn() as conn:
        espaces = [dict(r) for r in conn.execute(
            "SELECT * FROM salle_espaces WHERE tenant_id = ? ORDER BY position, id", (tenant_id,))]
        tables = _tables(conn, tenant_id)
        decors = [dict(r) for r in conn.execute(
            "SELECT d.* FROM salle_decors d JOIN salle_espaces e ON e.id = d.espace_id "
            "WHERE e.tenant_id = ? ORDER BY d.id", (tenant_id,))]
    for e in espaces:
        e["tables"] = [t for t in tables if t["espace_id"] == e["id"]]
        e["decors"] = [d for d in decors if d["espace_id"] == e["id"]]
        e["places"] = sum(t["places"] for t in e["tables"])
    return espaces


# --- Les espaces ---------------------------------------------------------------------------

def _champs_espace(nom, genre, largeur, profondeur) -> tuple:
    return (_nom(nom, NOM_MAX, "l'espace"), _choix(genre, GENRES, "Type d'espace"),
            centimetres(largeur, COTE_MIN, COTE_MAX, "Largeur"),
            centimetres(profondeur, COTE_MIN, COTE_MAX, "Profondeur"))


def creer_espace(tenant_id: int, *, nom, genre="salle", largeur="10", profondeur="7") -> int:
    champs = _champs_espace(nom, genre, largeur, profondeur)
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        nombre, derniere = conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(position), 0) FROM salle_espaces WHERE tenant_id = ?",
            (tenant_id,)).fetchone()
        if nombre >= ESPACES_MAX:
            raise Refus(f"{ESPACES_MAX} espaces au plus.")
        return conn.execute(
            "INSERT INTO salle_espaces (nom, genre, largeur, profondeur, tenant_id, position) "
            "VALUES (?, ?, ?, ?, ?, ?)", (*champs, tenant_id, derniere + 1)).lastrowid


def modifier_espace(tenant_id: int, espace_id: int, *, nom, genre, largeur, profondeur) -> bool:
    """Rétrécir un espace ramène à l'intérieur ce qui dépasserait."""
    champs = _champs_espace(nom, genre, largeur, profondeur)
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if _espace(conn, tenant_id, espace_id) is None:
            return False
        conn.execute("UPDATE salle_espaces SET nom = ?, genre = ?, largeur = ?, profondeur = ? "
                     "WHERE id = ?", (*champs, espace_id))
        conn.execute("UPDATE salle_tables SET x = MIN(x, ?), y = MIN(y, ?) WHERE espace_id = ?",
                     (champs[2], champs[3], espace_id))
        conn.execute("UPDATE salle_decors SET x = MIN(x, ?), y = MIN(y, ?) WHERE espace_id = ?",
                     (champs[2], champs[3], espace_id))
    return True


def deplacer_espace(tenant_id: int, espace_id: int, sens: int) -> bool:
    """Un cran avant (-1) ou après (+1) dans les onglets."""
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ids = [r[0] for r in conn.execute(
            "SELECT id FROM salle_espaces WHERE tenant_id = ? ORDER BY position, id", (tenant_id,))]
        if espace_id not in ids:
            return False
        depuis = ids.index(espace_id)
        vers = max(0, min(depuis + (1 if sens > 0 else -1), len(ids) - 1))
        ids.insert(vers, ids.pop(depuis))
        conn.executemany("UPDATE salle_espaces SET position = ? WHERE id = ?",
                         [(rang, i) for rang, i in enumerate(ids, 1)])
    return True


def supprimer_espace(tenant_id: int, espace_id: int) -> bool:
    """Ses tables et son décor partent avec lui (ON DELETE CASCADE)."""
    with db.get_conn() as conn:
        return conn.execute("DELETE FROM salle_espaces WHERE id = ? AND tenant_id = ?",
                            (espace_id, tenant_id)).rowcount > 0


# --- Les tables et le décor ----------------------------------------------------------------

def _nom_libre(noms: set[str]) -> str:
    return next(f"T{n}" for n in range(1, TABLES_MAX + 2) if _cle(f"T{n}") not in noms)


def _place_libre(espace: dict, occupees: list[tuple[int, int]]) -> tuple[int, int]:
    """Le premier endroit dégagé, pour que deux tables ajoutées de suite ne se cachent pas."""
    marge = 100
    for ecart, pas in ((200, 100), (100, 100), (50, 50)):
        for y in range(marge, max(marge, espace["profondeur"] - marge) + 1, pas):
            for x in range(marge, max(marge, espace["largeur"] - marge) + 1, pas):
                if all(abs(x - ox) >= ecart or abs(y - oy) >= ecart for ox, oy in occupees):
                    return x, y
    return espace["largeur"] // 2, espace["profondeur"] // 2


def _occupees(conn, espace_id: int) -> list[tuple[int, int]]:
    return [(r["x"], r["y"]) for r in conn.execute(
        "SELECT x, y FROM salle_tables WHERE espace_id = ? "
        "UNION ALL SELECT x, y FROM salle_decors WHERE espace_id = ?", (espace_id, espace_id))]


def ajouter_table(tenant_id: int, espace_id: int, *, forme, places) -> Optional[int]:
    """Nommée et posée toute seule ; None si l'espace n'est pas (ou plus) à cet établissement."""
    forme = _choix(forme, FORMES, "Forme")
    places = _entier(places, 1, PLACES_MAX, f"De 1 à {PLACES_MAX} places par table.")
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        espace = _espace(conn, tenant_id, espace_id)
        if espace is None:
            return None
        noms = {_cle(t["nom"]) for t in _tables(conn, tenant_id)}
        if len(noms) >= TABLES_MAX:
            raise Refus(f"{TABLES_MAX} tables au plus.")
        x, y = _place_libre(espace, _occupees(conn, espace_id))
        return conn.execute(
            "INSERT INTO salle_tables (espace_id, nom, forme, places, x, y) VALUES (?, ?, ?, ?, ?, ?)",
            (espace_id, _nom_libre(noms), forme, places, x, y)).lastrowid


def modifier_table(tenant_id: int, table_id: int, *, nom, forme, places, x, y, rotation) -> bool:
    nom = _nom(nom, NOM_TABLE_MAX, "la table")
    forme = _choix(forme, FORMES, "Forme")
    places = _entier(places, 1, PLACES_MAX, f"De 1 à {PLACES_MAX} places par table.")
    rotation = _rotation(rotation)
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        table = _objet(conn, tenant_id, "tables", table_id)
        if table is None:
            return False
        x = centimetres(x, 0, table["e_largeur"], "Depuis la gauche")
        y = centimetres(y, 0, table["e_profondeur"], "Depuis le fond")
        # Un nom par établissement, pas par étage : « T4 » doit désigner une seule table.
        if any(_cle(t["nom"]) == _cle(nom) and t["id"] != table_id for t in _tables(conn, tenant_id)):
            raise Refus(f"« {nom} » est déjà le nom d'une autre table.")
        conn.execute("UPDATE salle_tables SET nom = ?, forme = ?, places = ?, x = ?, y = ?, rotation = ? "
                     "WHERE id = ?", (nom, forme, places, x, y, rotation, table_id))
    return True


def ajouter_decor(tenant_id: int, espace_id: int, *, genre) -> Optional[int]:
    genre = _choix(genre, DECORS, "Décor")
    _, largeur, profondeur = DECORS[genre]
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        espace = _espace(conn, tenant_id, espace_id)
        if espace is None:
            return None
        if conn.execute("SELECT COUNT(*) FROM salle_decors WHERE espace_id = ?",
                        (espace_id,)).fetchone()[0] >= DECORS_MAX:
            raise Refus(f"{DECORS_MAX} éléments de décor au plus par espace.")
        x, y = _place_libre(espace, _occupees(conn, espace_id))
        return conn.execute(
            "INSERT INTO salle_decors (espace_id, genre, x, y, largeur, profondeur) VALUES (?, ?, ?, ?, ?, ?)",
            (espace_id, genre, x, y, largeur, profondeur)).lastrowid


def modifier_decor(tenant_id: int, decor_id: int, *, x, y, largeur, profondeur, rotation) -> bool:
    largeur = centimetres(largeur, DECOR_MIN, DECOR_MAX, "Longueur")
    profondeur = centimetres(profondeur, DECOR_MIN, DECOR_MAX, "Épaisseur")
    rotation = _rotation(rotation)
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        decor = _objet(conn, tenant_id, "decors", decor_id)
        if decor is None:
            return False
        conn.execute(
            "UPDATE salle_decors SET x = ?, y = ?, largeur = ?, profondeur = ?, rotation = ? WHERE id = ?",
            (centimetres(x, 0, decor["e_largeur"], "Depuis la gauche"),
             centimetres(y, 0, decor["e_profondeur"], "Depuis le fond"),
             largeur, profondeur, rotation, decor_id))
    return True


def deplacer(tenant_id: int, sorte: str, objet_id: int, x: int, y: int) -> bool:
    """Fin d'un glisser sur le dessin : ramené dans l'espace plutôt que refusé."""
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        objet = _objet(conn, tenant_id, sorte, objet_id)
        if objet is None:
            return False
        conn.execute(_DEPLACER[sorte], (_dans(x, objet["e_largeur"]), _dans(y, objet["e_profondeur"]),
                                        objet_id))
    return True


def supprimer(tenant_id: int, sorte: str, objet_id: int) -> bool:
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if _objet(conn, tenant_id, sorte, objet_id) is None:
            return False
        conn.execute(_SUPPRIMER[sorte], (objet_id,))
    return True
