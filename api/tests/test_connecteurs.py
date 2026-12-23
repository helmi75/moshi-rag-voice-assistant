"""Le carnet de réservations (`app/connecteurs/`), après le retrait de resOS (ASSISTANTE-204).

Un seul carnet, le nôtre. Ce qui reste à tenir : tout établissement y écrit, y compris
celui qu'une ancienne fiche disait sur resOS (migration v26), et `run_tool` garde sa
réponse prudente pour les trois cas qu'un prochain carnet pourra lever — jamais
« c'est enregistré » quand rien ne l'est.
"""
import asyncio
import json
import sqlite3
from datetime import timedelta
from unittest.mock import patch

import pytest

from app import connecteurs, db, horloge, llm, reservations, tenants
from app.connecteurs.interne import ConnecteurInterne

APPELANT = "+33612345678"


def _dans(jours: int = 3) -> str:
    return (horloge.aujourd_hui() + timedelta(days=jours)).isoformat()


@pytest.fixture()
def resto(tmp_path):
    with patch.object(db, "DB_PATH", str(tmp_path / "carnet.db")):
        db.init_db()
        yield tenants.create_tenant("Chez Nous", "+33199000778")


def _outil(tenant, nom, args, numero=APPELANT):
    return json.loads(asyncio.run(llm.run_tool(tenant, nom, args, numero)))


def _creer(tenant):
    return _outil(tenant, "create_reservation", {
        "customer_name": "Dupont", "date": _dans(), "time": "20:00", "party_size": 2})


class TestUnSeulCarnet:
    def test_tout_etablissement_ecrit_dans_le_notre(self, resto):
        assert isinstance(connecteurs.pour(resto), ConnecteurInterne)
        creee = _creer(resto)
        assert creee["status"] == "confirmed"
        assert [r["id"] for r in reservations.list_reservations(resto.id)] == [creee["reservation_id"]]

    def test_retrouver_modifier_annuler(self, resto):
        creee = _creer(resto)
        trouvees = _outil(resto, "find_reservation", {})["reservations"]
        assert [r["reservation_id"] for r in trouvees] == [creee["reservation_id"]]
        modifiee = _outil(resto, "modify_reservation",
                          {"reservation_id": str(creee["reservation_id"]), "party_size": 4})
        assert modifiee["status"] == "modified" and modifiee["party_size"] == 4
        annulee = _outil(resto, "cancel_reservation", {"reservation_id": creee["reservation_id"]})
        assert annulee["status"] == "cancelled"
        assert _outil(resto, "find_reservation", {})["reservations"] == []


class TestLaMigration:
    def test_un_etablissement_reste_sur_resos_retombe_sur_le_notre(self, tmp_path):
        """v26 : la base d'un serveur qui aurait encore un établissement sur resOS ou sur
        son faux resOS le remet sur notre carnet, et ne touche pas aux autres."""
        chemin = str(tmp_path / "ancienne.db")
        with patch.object(db, "DB_PATH", chemin):
            db.init_db()
            ids = [tenants.create_tenant(f"Resto {n}", f"+3319900010{n}").id for n in range(4)]
            conn = sqlite3.connect(chemin)
            for tid, valeur in zip(ids, ("resos", "resos_demo", None, "interne")):
                conn.execute("UPDATE tenants SET booking_provider = ? WHERE id = ?", (valeur, tid))
            # Rejouer v26 SEULE : les suivantes ajoutent des colonnes, déjà là.
            v26 = next(n for n, script in enumerate(db._MIGRATIONS)
                       if "booking_provider IN ('resos', 'resos_demo')" in script)
            conn.execute(f"PRAGMA user_version = {v26}")
            conn.commit()
            conn.close()
            with patch.object(db, "_MIGRATIONS", db._MIGRATIONS[:v26 + 1]):
                db.init_db()
            conn = sqlite3.connect(chemin)
            valeurs = [conn.execute("SELECT booking_provider FROM tenants WHERE id = ?", (tid,))
                       .fetchone()[0] for tid in ids]
            conn.close()
        assert valeurs == ["interne", "interne", None, "interne"]


class _CarnetEnPanne:
    def __init__(self, erreur):
        self.erreur = erreur

    async def creer(self, **_):
        raise self.erreur

    async def retrouver(self, *_, **__):
        return []

    async def disponibilite(self, *_):
        raise self.erreur


class TestLeContratDUnProchainCarnet:
    """Aucun de ces cas n'arrive avec notre carnet ; un carnet externe les lèvera."""

    @pytest.mark.parametrize("erreur, attendu", [
        (connecteurs.Injoignable("délai"), llm.CARNET_INJOIGNABLE),
        (connecteurs.Refus("400"), llm.CARNET_REFUSE),
    ])
    def test_rien_n_est_annonce_comme_enregistre(self, resto, erreur, attendu):
        with patch.object(connecteurs, "pour", return_value=_CarnetEnPanne(erreur)):
            reponse = _creer(resto)
        assert reponse == {"error": attendu}

    def test_un_creneau_complet_propose_les_autres(self, resto):
        with patch.object(connecteurs, "pour",
                          return_value=_CarnetEnPanne(connecteurs.Complet(["19:30", "21:00"]))):
            reponse = _outil(resto, "check_availability",
                             {"date": _dans(), "time": "20:00", "party_size": 2})
        assert reponse["autres_horaires"] == ["19:30", "21:00"]
