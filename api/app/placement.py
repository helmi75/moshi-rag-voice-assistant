"""Les réservations sur les tables du plan de salle (ASSISTANTE-214).

Une réservation tient sa table pendant la durée réglée par le restaurant
(`tenants.duree_table_min`). Elle reçoit toute seule la plus petite table libre qui convient ;
sinon elle reste « à placer » et le restaurateur choisit. Marie n'en sait rien : elle accepte
comme avant, et aucune table n'est annoncée au client.

Deux règles :
1. **Un défaut du plan ne fait jamais perdre une réservation.** Elle est enregistrée d'abord,
   la table ensuite, dans une autre transaction ; `placer_sans_risque` ne lève jamais.
2. **Deux réservations n'ont jamais la même table en même temps.** On lit et on écrit sous le
   même verrou (`BEGIN IMMEDIATE`), même quand deux appels réservent à la même seconde.

Les heures se comparent à l'heure du restaurant, sans fuseau : c'est ainsi qu'une réservation
est écrite. Les gestes (« installée », « libérée ») sont horodatés en UTC, comme le reste.
"""
import json
from datetime import date, datetime, timedelta
from typing import Optional

from loguru import logger

from . import db, horloge, salle

DUREE_MIN, DUREE_MAX = 30, 360
# Des clients installés gardent leur table tant qu'on ne l'a pas libérée ; au-delà, c'est un
# oubli, et la table ne doit pas rester prise jusqu'au lendemain.
_DEPASSEMENT = timedelta(hours=4)

LIBRE, RESERVEE, OCCUPEE = "libre", "reservee", "occupee"
MOTS = {LIBRE: "Libre", RESERVEE: "Réservée", OCCUPEE: "Occupée"}
A_PLACER = "À placer"


class Conflit(Exception):
    """L'état a changé entre-temps, ou la table est prise. Le message se lit tel quel."""


# --- Le temps ------------------------------------------------------------------------------

def _maintenant() -> datetime:
    return horloge.maintenant().replace(tzinfo=None, microsecond=0)


def _local(brut) -> Optional[datetime]:
    instant = horloge.au_restaurant(brut)
    return instant.replace(tzinfo=None) if instant else None


def debut(resa) -> Optional[datetime]:
    try:
        return datetime.strptime(f"{resa['date']} {resa['time']}", "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def _fenetre(resa, duree: int, maintenant: datetime) -> Optional[tuple[datetime, datetime]]:
    """De quand à quand cette réservation tient sa table ; None si elle ne la tient pas."""
    if resa["cancelled_at"] or resa["liberee_at"]:
        return None
    installee = _local(resa["installee_at"])
    if installee:                                   # l'écran compte en minutes
        installee = installee.replace(second=0, microsecond=0)
    depuis = installee or debut(resa)
    if depuis is None:
        return None
    jusqu_a = depuis + timedelta(minutes=duree)
    if installee:
        jusqu_a = max(jusqu_a, min(maintenant + timedelta(minutes=1), jusqu_a + _DEPASSEMENT))
    return depuis, jusqu_a


def _se_croisent(a: tuple, b: tuple) -> bool:
    return a[0] < b[1] and b[0] < a[1]


# --- Lire ----------------------------------------------------------------------------------

def _duree(conn, tenant_id: int) -> int:
    ligne = conn.execute("SELECT duree_table_min FROM tenants WHERE id = ?", (tenant_id,)).fetchone()
    return ligne[0] if ligne else 120


def _resa(conn, tenant_id: int, reservation_id: int) -> Optional[dict]:
    ligne = conn.execute("SELECT * FROM reservations WHERE id = ? AND tenant_id = ?",
                         (reservation_id, tenant_id)).fetchone()
    return dict(ligne) if ligne else None


def _tables_de(conn, reservation_id: int) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT table_id FROM reservation_tables WHERE reservation_id = ? ORDER BY table_id", (reservation_id,))]


def _placees(conn, tenant_id: int, du: date, au: date) -> list[dict]:
    """Une ligne par réservation active ET par table tenue. Deux jours de marge : un service
    passe minuit, et des clients peuvent être installés un autre jour que celui réservé."""
    return [dict(r) for r in conn.execute(
        "SELECT r.*, rt.table_id FROM reservations r JOIN reservation_tables rt ON rt.reservation_id = r.id "
        "WHERE r.tenant_id = ? AND r.cancelled_at IS NULL AND r.date BETWEEN ? AND ? ORDER BY r.date, r.time, r.id",
        (tenant_id, (du - timedelta(days=2)).isoformat(), (au + timedelta(days=2)).isoformat()))]


def _prises(conn, tenant_id: int, fenetre: tuple, sauf: Optional[int] = None) -> dict[int, str]:
    """Les tables tenues à un moment de cette fenêtre, et par qui."""
    maintenant, duree = _maintenant(), _duree(conn, tenant_id)
    prises = {}
    for r in _placees(conn, tenant_id, fenetre[0].date(), fenetre[1].date()):
        sienne = _fenetre(r, duree, maintenant)
        if r["id"] != sauf and sienne and _se_croisent(sienne, fenetre):
            prises[r["table_id"]] = f"{r['customer_name']}, {r['time']}"
    for t in salle._tables(conn, tenant_id):
        jusqu_a = _local(t["occupee_jusqu_a"])
        if jusqu_a and _se_croisent((maintenant, jusqu_a), fenetre):
            prises.setdefault(t["id"], f"des clients sans réservation, jusqu'à {jusqu_a:%H:%M}")
    return prises


# --- Attribuer une table -------------------------------------------------------------------

def _ecrire_tables(conn, reservation_id: int, tables: list[int]) -> None:
    conn.execute("DELETE FROM reservation_tables WHERE reservation_id = ?", (reservation_id,))
    conn.executemany("INSERT INTO reservation_tables (reservation_id, table_id) VALUES (?, ?)",
                     [(reservation_id, t) for t in tables])


def placer(reservation_id: int, garder: bool = False) -> list[int]:
    """Garde la table si elle convient encore, sinon la plus petite qui convient (à égalité,
    l'ordre du plan). `garder` : le groupe n'a pas grandi, une table encore libre reste la sienne
    même trop petite, car c'est le restaurateur qui l'a choisie. Rend les tables tenues ;
    vide = « à placer »."""
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        resa = conn.execute("SELECT * FROM reservations WHERE id = ?", (reservation_id,)).fetchone()
        if resa is None:
            return []
        tables = salle._tables(conn, resa["tenant_id"])
        tenues = _tables_de(conn, reservation_id)
        if not tables or resa["installee_at"]:      # à table : on ne les déplace pas
            return tenues
        fenetre = _fenetre(resa, _duree(conn, resa["tenant_id"]), _maintenant())
        if fenetre is None:
            return tenues
        prises = _prises(conn, resa["tenant_id"], fenetre, sauf=reservation_id)
        places = {t["id"]: t["places"] for t in tables}
        assez = garder or sum(places[t] for t in tenues) >= resa["party_size"]
        if tenues and assez and not prises.keys() & set(tenues):
            return tenues
        libres = [t for t in tables if t["id"] not in prises and t["places"] >= resa["party_size"]]
        choix = [min(libres, key=lambda t: t["places"])["id"]] if libres else []
        _ecrire_tables(conn, reservation_id, choix)
        return choix


def placer_sans_risque(reservation_id: int, garder: bool = False) -> None:
    """Appelée après chaque réservation, donc pendant un appel : une panne d'ici se journalise,
    la réservation déjà enregistrée reste « à placer »."""
    try:
        placer(reservation_id, garder)
    except Exception as exc:
        logger.warning(f"réservation {reservation_id} non placée sur le plan ({type(exc).__name__}: {exc})")


def placer_le_jour(tenant_id: int, jour: date) -> int:
    """Les réservations à placer de ce jour, dans l'ordre des heures. Rend combien l'ont été."""
    with db.get_conn() as conn:
        ids = [r[0] for r in conn.execute(
            "SELECT id FROM reservations WHERE tenant_id = ? AND date = ? AND cancelled_at IS NULL "
            "AND liberee_at IS NULL AND id NOT IN (SELECT reservation_id FROM reservation_tables) "
            "ORDER BY time, id", (tenant_id, jour.isoformat()))]
    return sum(bool(placer(i)) for i in ids)


def choisir(tenant_id: int, reservation_id: int, tables: list[int]) -> bool:
    """Le choix du restaurateur, plusieurs tables pour un grand groupe. Il peut mettre cinq
    personnes à une table de quatre ; il ne peut pas donner une table déjà prise."""
    voulues = sorted(set(tables))
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        resa = _resa(conn, tenant_id, reservation_id)
        if resa is None:
            return False
        siennes = {t["id"]: t["nom"] for t in salle._tables(conn, tenant_id)}
        if not voulues:
            raise salle.Refus("Choisissez au moins une table.")
        if not set(voulues) <= siennes.keys():
            raise Conflit("Une de ces tables n'existe plus.")
        fenetre = _fenetre(resa, _duree(conn, tenant_id), _maintenant())
        if fenetre is None:
            raise Conflit("Cette réservation est annulée ou déjà terminée.")
        prises = _prises(conn, tenant_id, fenetre, sauf=reservation_id)
        for t in voulues:
            if t in prises:
                raise Conflit(f"{siennes[t]} est déjà prise à cette heure ({prises[t]}).")
        _ecrire_tables(conn, reservation_id, voulues)
    return True


# --- Le service ----------------------------------------------------------------------------

def _trop_tot(resa, duree: int, maintenant: datetime) -> bool:
    """Installer à midi la réservation de 20 h rendrait sa table avant le dîner."""
    prevue = debut(resa)
    return prevue is not None and maintenant < prevue - timedelta(minutes=duree)


def installer(tenant_id: int, reservation_id: int) -> bool:
    maintenant = _maintenant()
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        resa = _resa(conn, tenant_id, reservation_id)
        if resa is None:
            return False
        if resa["cancelled_at"] or resa["liberee_at"]:
            raise Conflit("Cette réservation est annulée ou déjà terminée.")
        if resa["installee_at"]:                    # touché deux fois, ou sur deux écrans
            return True
        fenetre = _fenetre(resa, _duree(conn, tenant_id), maintenant)
        if resa["date"] != maintenant.date().isoformat() and not (
                fenetre and fenetre[0] <= maintenant < fenetre[1]):
            raise salle.Refus("Cette réservation n'est pas pour aujourd'hui.")
        if _trop_tot(resa, _duree(conn, tenant_id), maintenant):
            raise salle.Refus(f"Cette réservation est pour {resa['time']} : il est trop tôt pour l'installer.")
        tenues = _tables_de(conn, reservation_id)
        if not tenues:
            raise salle.Refus("Choisissez d'abord une table.")
        for r in _placees(conn, tenant_id, maintenant.date(), maintenant.date()):
            autre = _fenetre(r, _duree(conn, tenant_id), maintenant)
            if (r["id"] != reservation_id and r["table_id"] in tenues and r["installee_at"]
                    and autre and autre[0] <= maintenant < autre[1]):
                raise Conflit(f"Cette table est encore occupée ({r['customer_name']}). Libérez-la d'abord.")
        for t in salle._tables(conn, tenant_id):
            if t["id"] in tenues and (_local(t["occupee_jusqu_a"]) or maintenant) > maintenant:
                raise Conflit(f"{t['nom']} est encore occupée. Libérez-la d'abord.")
        conn.execute("UPDATE reservations SET installee_at = ? WHERE id = ?",
                     (horloge.utc_iso(horloge.maintenant()), reservation_id))
    return True


def liberer(tenant_id: int, reservation_id: int, partis: bool = False) -> bool:
    """La table est rendue, la réservation reste. `partis` : l'écran montrait des clients à table.
    Sinon c'est « Pas venu », refusé si un autre écran les a installés entre-temps : la table de
    clients assis serait redonnée."""
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        resa = _resa(conn, tenant_id, reservation_id)
        if resa is None:
            return False
        if resa["cancelled_at"]:
            raise Conflit("Cette réservation a été annulée.")
        if resa["installee_at"] and not resa["liberee_at"] and not partis:
            raise Conflit("Ces clients viennent d'être installés.")
        conn.execute("UPDATE reservations SET liberee_at = ? WHERE id = ? AND liberee_at IS NULL",
                     (horloge.utc_iso(horloge.maintenant()), reservation_id))
    return True


def occuper(tenant_id: int, table_id: int) -> bool:
    """Des clients sans réservation, pour la durée réglée."""
    maintenant = _maintenant()
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if salle._objet(conn, tenant_id, "tables", table_id) is None:
            return False
        prises = _prises(conn, tenant_id, (maintenant, maintenant + timedelta(minutes=1)))
        if table_id in prises:
            raise Conflit(f"Cette table est déjà prise ({prises[table_id]}).")
        fin = horloge.maintenant() + timedelta(minutes=_duree(conn, tenant_id))
        conn.execute("UPDATE salle_tables SET occupee_jusqu_a = ? WHERE id = ?", (horloge.utc_iso(fin), table_id))
    return True


def rendre(tenant_id: int, table_id: int) -> bool:
    """La table des clients sans réservation."""
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if salle._objet(conn, tenant_id, "tables", table_id) is None:
            return False
        conn.execute("UPDATE salle_tables SET occupee_jusqu_a = NULL WHERE id = ?", (table_id,))
    return True


# --- Ce que montre l'écran -----------------------------------------------------------------

def service(tenant_id: int, instant: datetime) -> dict:
    """La salle à cet instant. Une table est « réservée » dès que des clients installés
    maintenant s'y feraient déloger : `libre` veut donc dire « on peut y mettre quelqu'un »."""
    maintenant = _maintenant()
    espaces = salle.plan(tenant_id)
    with db.get_conn() as conn:
        duree = _duree(conn, tenant_id)
        placees = _placees(conn, tenant_id, instant.date(), instant.date())
        du_jour = [dict(r) for r in conn.execute(
            "SELECT * FROM reservations WHERE tenant_id = ? AND date = ? AND cancelled_at IS NULL "
            "ORDER BY time, id", (tenant_id, instant.date().isoformat()))]
    demain = instant + timedelta(minutes=duree)
    tenues = {r["id"] for r in placees}
    par_table: dict[int, list[dict]] = {}
    for r in placees:
        par_table.setdefault(r["table_id"], []).append(r)
    for t in (t for e in espaces for t in e["tables"]):
        t.update(etat=LIBRE, detail="", sans_reservation=False, resas=[], alerte="")
        tenue_par = []
        jusqu_a = _local(t["occupee_jusqu_a"])
        if jusqu_a and maintenant <= instant + timedelta(minutes=1) and instant < jusqu_a:
            t.update(etat=OCCUPEE, detail=f"jusqu'à {jusqu_a:%H:%M}", sans_reservation=True)
        for r in par_table.get(t["id"], []):
            fenetre = _fenetre(r, duree, maintenant)
            if not fenetre:
                continue
            if r["date"] == instant.date().isoformat() or fenetre[0] <= instant < fenetre[1]:
                r["installable"] = not r["installee_at"] and not _trop_tot(r, duree, maintenant)
                r["attendue"] = fenetre[0] <= maintenant
                t["resas"].append(r)
                tenue_par.append((*fenetre, r))
            if r["installee_at"] and fenetre[0] <= instant < fenetre[1]:
                t.update(etat=OCCUPEE, detail=r["customer_name"], sans_reservation=False)
            elif t["etat"] == LIBRE and _se_croisent(fenetre, (instant, demain)):
                t.update(etat=RESERVEE, detail=f"{r['time']} {r['customer_name']}")
        t["mot"] = MOTS[t["etat"]]
        # Durée rallongée après coup, clients en avance ou qui s'attardent : à lui de trancher.
        tenue_par.sort(key=lambda x: x[0])
        for (_, fin, avant), (depuis, _, apres) in zip(tenue_par, tenue_par[1:], strict=False):
            if depuis < fin:
                t["alerte"] = (f"{avant['time']} {avant['customer_name']} et {apres['time']} "
                               f"{apres['customer_name']} se chevauchent sur cette table.")
    for e in espaces:
        e["libres"] = sum(t["etat"] == LIBRE for t in e["tables"])
    toutes = [t for e in espaces for t in e["tables"]]
    return {
        "espaces": espaces, "duree": duree,
        "comptes": [(etat, MOTS[etat], sum(t["etat"] == etat for t in toutes)) for etat in MOTS],
        "a_placer": [r for r in du_jour if r["id"] not in tenues and not r["liberee_at"]],
        "heures": sorted({r["time"] for r in du_jour if not r["liberee_at"]}),
    }


def choix(tenant_id: int, reservation_id: int) -> Optional[dict]:
    """La réservation, et les tables qu'on peut lui donner."""
    espaces = salle.plan(tenant_id)
    with db.get_conn() as conn:
        resa = _resa(conn, tenant_id, reservation_id)
        fenetre = resa and _fenetre(resa, _duree(conn, tenant_id), _maintenant())
        if not fenetre:
            return None
        prises = _prises(conn, tenant_id, fenetre, sauf=reservation_id)
        tenues = _tables_de(conn, reservation_id)
    for e in espaces:
        e["tables"] = [{**t, "tenue": t["id"] in tenues} for t in e["tables"] if t["id"] not in prises]
    return {"resa": resa, "espaces": [e for e in espaces if e["tables"]]}


def a_venir_par_table(tenant_id: int) -> dict[int, int]:
    """Combien de réservations à venir une suppression de table rendrait « à placer »."""
    with db.get_conn() as conn:
        return dict(conn.execute(
            "SELECT rt.table_id, COUNT(*) FROM reservation_tables rt JOIN reservations r ON r.id = rt.reservation_id "
            "WHERE r.tenant_id = ? AND r.cancelled_at IS NULL AND r.liberee_at IS NULL AND r.date >= ? "
            "GROUP BY rt.table_id", (tenant_id, horloge.aujourd_hui().isoformat())).fetchall())


def annoter(resas: list[dict]) -> list[dict]:
    """Pose `table` sur chaque réservation : « T4, Terrasse », « À placer », ou None (pas de
    plan, annulée, ou passée sans table : il n'y a plus rien à y faire)."""
    if not resas:
        return resas
    with db.get_conn() as conn:
        noms: dict[int, list[str]] = {}
        for ligne in conn.execute(
                "SELECT rt.reservation_id, t.nom, e.nom AS espace FROM reservation_tables rt "
                "JOIN salle_tables t ON t.id = rt.table_id JOIN salle_espaces e ON e.id = t.espace_id "
                "WHERE rt.reservation_id IN (SELECT value FROM json_each(?)) ORDER BY e.position, t.id",
                (json.dumps([r["id"] for r in resas]),)):
            noms.setdefault(ligne[0], []).append(f"{ligne['nom']}, {ligne['espace']}")
        avec_plan = {r[0] for r in conn.execute(
            "SELECT DISTINCT e.tenant_id FROM salle_espaces e JOIN salle_tables t ON t.espace_id = e.id")}
    aujourd_hui = horloge.aujourd_hui().isoformat()
    for r in resas:
        r["table"] = None
        if not r.get("cancelled_at"):
            r["table"] = " + ".join(noms.get(r["id"], [])) or (
                A_PLACER if r["tenant_id"] in avec_plan and (r["date"] or "") >= aujourd_hui
                and not r.get("liberee_at") else None)
    return resas
