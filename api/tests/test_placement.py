"""Les réservations sur les tables (ASSISTANTE-214).

Ce qui compte : une réservation n'est jamais perdue à cause du plan, une table n'est jamais
donnée deux fois à la même heure, rien ne traverse d'un établissement à l'autre, et Marie ne
change pas."""
import asyncio
import json
import sqlite3
import threading
from datetime import date, datetime, timedelta

import pytest
from test_carte import _client, MDP
from test_salle import _espace, _resto, _table, resto, voisin  # noqa: F401 — fixtures

from app import db, export, horloge, llm, notifications, placement, reservations, rgpd, salle, tenants
from app.admin import calendrier

JOUR = "2030-03-05"


@pytest.fixture()
def horloge_fixe(monkeypatch):
    def poser(heure, minute=0, jour=JOUR, seconde=0):
        d = date.fromisoformat(jour)
        instant = datetime(d.year, d.month, d.day, heure, minute, seconde, tzinfo=horloge.FUSEAU)
        monkeypatch.setattr(horloge, "maintenant", lambda: instant)
    poser(18)
    return poser


@pytest.fixture()
def petite_salle(resto, horloge_fixe):  # noqa: F811
    """T1 : 2 places, T2 : 4 places, T3 : 4 places."""
    t = resto[0]
    espace = _espace(t)
    return t, espace, [_table(t, espace, places=n) for n in (2, 4, 4)]


def _resa(tenant, heure="19:30", couverts=2, jour=JOUR, nom="Durand"):
    return reservations.create_reservation(tenant.id, nom, jour, heure, couverts, "+33611111111")


def _tables(resa):
    with db.get_conn() as conn:
        return placement._tables_de(conn, resa["id"])


class TestPlacer:
    def test_la_plus_petite_table_libre(self, petite_salle):
        t, _, (deux, quatre, autre) = petite_salle
        assert _tables(_resa(t)) == [deux]
        assert _tables(_resa(t)) == [quatre]          # la petite est prise, l'ordre du plan départage
        assert _tables(_resa(t, couverts=3)) == [autre]
        assert _tables(_resa(t)) == []                # tout est pris : à placer, mais enregistrée
        assert len(reservations.list_reservations(t.id)) == 4

    def test_une_table_se_rend_a_l_heure_ou_la_suivante_commence(self, petite_salle):
        t, _, (deux, quatre, _) = petite_salle
        assert _tables(_resa(t, "19:00")) == [deux]
        assert _tables(_resa(t, "20:59")) == [quatre]
        assert _tables(_resa(t, "21:00")) == [deux]
        assert _tables(_resa(t, "17:00")) == [deux]

    def test_le_service_passe_minuit(self, petite_salle):
        t, _, (deux, quatre, _) = petite_salle
        assert _tables(_resa(t, "23:30")) == [deux]
        assert _tables(_resa(t, "00:30", jour="2030-03-06")) == [quatre]

    def test_la_duree_est_celle_du_restaurant(self, petite_salle):
        t, _, (deux, _, _) = petite_salle
        tenants.update_tenant(t.id, duree_table_min=60)
        assert _tables(_resa(t, "19:00")) == _tables(_resa(t, "20:00")) == [deux]

    def test_un_groupe_trop_grand_reste_a_placer(self, petite_salle):
        assert _tables(_resa(petite_salle[0], couverts=5)) == []

    def test_deux_appels_a_la_meme_seconde_n_ont_jamais_la_meme_table(self, resto, horloge_fixe):  # noqa: F811
        t = resto[0]
        _table(t, _espace(t), places=4)
        depart = threading.Barrier(6)

        def reserver():
            depart.wait()
            _resa(t)
        fils = [threading.Thread(target=reserver) for _ in range(6)]
        [f.start() for f in fils]
        [f.join() for f in fils]
        posees = [r for r in reservations.list_reservations(t.id) if _tables(r)]
        assert len(reservations.list_reservations(t.id)) == 6 and len(posees) == 1

    def test_modifier_garde_la_table_si_elle_convient(self, petite_salle):
        t, _, (deux, quatre, _) = petite_salle
        resa = _resa(t)
        reservations.update_reservation(resa["id"], time="20:00")
        assert _tables(resa) == [deux]
        reservations.update_reservation(resa["id"], party_size=4)
        assert _tables(resa) == [quatre]
        reservations.update_reservation(resa["id"], party_size=2)
        assert _tables(resa) == [quatre]              # elle convient encore : on ne déménage pas

    def test_une_note_ne_defait_pas_le_choix_du_restaurateur(self, petite_salle):
        t, _, (_, quatre, _) = petite_salle
        resa = _resa(t, couverts=5)
        assert placement.choisir(t.id, resa["id"], [quatre])
        reservations.update_reservation(resa["id"], notes="une chaise en plus")
        assert _tables(resa) == [quatre]

    def test_annuler_rend_la_table(self, petite_salle):
        t, _, (deux, _, _) = petite_salle
        reservations.cancel_reservation(_resa(t)["id"])
        assert _tables(_resa(t)) == [deux]

    def test_une_panne_du_plan_ne_perd_pas_la_reservation(self, petite_salle, monkeypatch):
        def en_panne(*_a, **_k):
            raise sqlite3.OperationalError("database is locked")
        monkeypatch.setattr(placement, "placer", en_panne)
        resa = _resa(petite_salle[0])
        assert reservations.get_reservation(resa["id"])["customer_name"] == "Durand"
        assert reservations.update_reservation(resa["id"], time="20:30")["time"] == "20:30"

    def test_une_heure_illisible_ne_casse_rien(self, petite_salle):
        t = petite_salle[0]
        assert _tables(_resa(t, "vers 20h")) == []
        assert placement.service(t.id, datetime(2030, 3, 5, 20))["a_placer"][0]["time"] == "vers 20h"

    def test_supprimer_la_table_rend_la_reservation_a_placer(self, petite_salle):
        t, _, (deux, _, _) = petite_salle
        resa = _resa(t)
        assert placement.a_venir_par_table(t.id) == {deux: 1}
        salle.supprimer(t.id, "tables", deux)
        assert _tables(resa) == [] and reservations.get_reservation(resa["id"])

    def test_dessiner_sa_salle_apres_coup(self, resto, horloge_fixe):  # noqa: F811
        t = resto[0]
        resas = [_resa(t), _resa(t, "20:00")]
        table = _table(t, _espace(t), places=2)
        assert placement.placer_le_jour(t.id, date.fromisoformat(JOUR)) == 1
        assert [_tables(r) for r in resas] == [[table], []]


class TestChoisir:
    def test_plusieurs_tables_pour_un_groupe(self, petite_salle):
        t, _, (_, b, c) = petite_salle
        groupe = _resa(t, couverts=8)
        assert placement.choisir(t.id, groupe["id"], [c, b, b]) and _tables(groupe) == [b, c]
        assert _tables(_resa(t, couverts=4)) == []

    def test_une_table_prise_se_refuse(self, petite_salle):
        t, _, (deux, quatre, _) = petite_salle
        premiere, seconde = _resa(t), _resa(t, nom="Martin")
        with pytest.raises(placement.Conflit, match="Durand"):
            placement.choisir(t.id, seconde["id"], [deux])
        assert _tables(seconde) == [quatre] and _tables(premiere) == [deux]
        with pytest.raises(salle.Refus):
            placement.choisir(t.id, seconde["id"], [])


class TestService:
    def _etat(self, tenant, table, heure=None):
        instant = heure or placement._maintenant()
        return next(x for e in placement.service(tenant.id, instant)["espaces"]
                    for x in e["tables"] if x["id"] == table)

    def test_libre_reservee_occupee_puis_libre(self, petite_salle, horloge_fixe):
        t, _, (deux, _, _) = petite_salle
        resa = _resa(t)
        horloge_fixe(15)
        assert self._etat(t, deux)["etat"] == "libre"
        horloge_fixe(18)                                 # installer quelqu'un là gênerait 19 h 30
        assert self._etat(t, deux)["etat"] == "reservee" and "Durand" in self._etat(t, deux)["detail"]
        horloge_fixe(19, 25)
        assert placement.installer(t.id, resa["id"]) and placement.installer(t.id, resa["id"])
        assert self._etat(t, deux)["mot"] == "Occupée"
        horloge_fixe(21, 50)                             # ils s'attardent : toujours là
        assert self._etat(t, deux)["etat"] == "occupee"
        placement.liberer(t.id, resa["id"], partis=True)
        assert self._etat(t, deux)["etat"] == "libre"

    def test_un_oubli_de_liberer_ne_dure_pas_jusqu_au_lendemain(self, petite_salle, horloge_fixe):
        t, _, (deux, _, _) = petite_salle
        horloge_fixe(12)
        placement.installer(t.id, _resa(t, "12:00")["id"])
        horloge_fixe(18, 30)
        assert self._etat(t, deux)["etat"] == "libre"

    def test_on_n_installe_pas_sur_des_clients_encore_a_table(self, petite_salle, horloge_fixe):
        t, _, (deux, _, _) = petite_salle
        premiers, suivants = _resa(t, "19:00"), _resa(t, "21:00", nom="Martin")
        horloge_fixe(19)
        placement.installer(t.id, premiers["id"])
        horloge_fixe(21, 5)
        with pytest.raises(placement.Conflit, match="Durand"):
            placement.installer(t.id, suivants["id"])
        placement.liberer(t.id, premiers["id"], partis=True)
        assert placement.installer(t.id, suivants["id"])

    def test_installer_demande_une_table_et_le_bon_jour(self, petite_salle):
        t = petite_salle[0]
        with pytest.raises(salle.Refus, match="table"):
            placement.installer(t.id, _resa(t, couverts=9)["id"])
        with pytest.raises(salle.Refus, match="aujourd'hui"):
            placement.installer(t.id, _resa(t, jour="2030-03-09")["id"])

    def test_des_clients_sans_reservation(self, petite_salle, horloge_fixe):
        t, _, (deux, quatre, _) = petite_salle
        assert placement.occuper(t.id, deux)
        assert self._etat(t, deux)["detail"] == "jusqu'à 20:00"
        with pytest.raises(placement.Conflit):
            placement.occuper(t.id, deux)
        assert _tables(_resa(t, "19:30")) == [quatre]    # la petite est prise jusqu'à 20 h
        assert _tables(_resa(t, "20:00")) == [deux]
        placement.rendre(t.id, deux)
        assert self._etat(t, deux)["sans_reservation"] is False

    def test_reporter_efface_l_arrivee(self, petite_salle, horloge_fixe):
        t = petite_salle[0]
        resa = _resa(t)
        placement.installer(t.id, resa["id"])
        assert reservations.update_reservation(resa["id"], date="2030-03-08")["installee_at"] is None

    def test_pas_venu_puis_il_rappelle_et_vient_plus_tard(self, petite_salle, horloge_fixe):
        t, _, (deux, quatre, _) = petite_salle
        resa = _resa(t, "20:00")
        horloge_fixe(20, 30)
        placement.liberer(t.id, resa["id"])
        assert _tables(_resa(t, "21:30")) == [deux]
        decalee = reservations.update_reservation(resa["id"], time="21:30")
        assert decalee["liberee_at"] is None and _tables(resa) == [quatre]

    def test_pas_venu_ne_vide_pas_la_table_de_clients_installes_entre_temps(self, petite_salle, horloge_fixe):
        t, _, (deux, _, _) = petite_salle
        resa = _resa(t, "19:30")
        horloge_fixe(19, 40)
        placement.installer(t.id, resa["id"])
        with pytest.raises(placement.Conflit, match="installés"):
            placement.liberer(t.id, resa["id"])
        assert self._etat(t, deux)["etat"] == "occupee"

    def test_on_n_installe_pas_a_midi_la_reservation_du_soir(self, petite_salle, horloge_fixe):
        t, _, (deux, quatre, _) = petite_salle
        resa = _resa(t, "20:00")
        horloge_fixe(12)
        with pytest.raises(salle.Refus, match="trop tôt"):
            placement.installer(t.id, resa["id"])
        assert _tables(_resa(t, "20:00")) == [quatre]

    def test_un_chevauchement_se_voit(self, petite_salle):
        t, _, (deux, _, _) = petite_salle
        _resa(t, "19:00")
        _resa(t, "21:00", nom="Martin")
        assert self._etat(t, deux)["alerte"] == ""
        tenants.update_tenant(t.id, duree_table_min=180)
        assert "Martin" in self._etat(t, deux)["alerte"]

    def test_decaler_garde_la_table_trop_petite_choisie_a_la_main(self, petite_salle):
        t, _, (_, quatre, _) = petite_salle
        resa = _resa(t, couverts=5)
        placement.choisir(t.id, resa["id"], [quatre])
        reservations.update_reservation(resa["id"], time="19:45")
        assert _tables(resa) == [quatre]
        reservations.update_reservation(resa["id"], party_size=6)
        assert _tables(resa) == []


class TestCloisonnement:
    def test_rien_sur_la_salle_du_voisin(self, petite_salle, voisin):  # noqa: F811
        t, _, tables = petite_salle
        v = voisin[0]
        resa, autre = _resa(t), _resa(v, nom="Ailleurs")
        sienne = _table(v, _espace(v))
        for geste, objet in ((placement.installer, resa["id"]), (placement.liberer, resa["id"]),
                             (placement.occuper, tables[2]), (placement.rendre, tables[2])):
            assert geste(v.id, objet) is False
        assert placement.choisir(v.id, resa["id"], [sienne]) is False
        with pytest.raises(placement.Conflit):        # la table d'un autre, pour sa propre réservation
            placement.choisir(v.id, autre["id"], [tables[0]])
        assert placement.choix(v.id, resa["id"]) is None
        assert _tables(autre) == [] and _tables(resa) == [tables[0]]


class TestMarieNeChangePas:
    def _jouer(self, tenant):
        async def appel():
            async def outil(nom, **e):
                return json.loads(await llm.run_tool(tenant, nom, e, caller_number="+33611111111", call_id=None))
            creee = await outil("create_reservation", customer_name="Durand", date=JOUR, time="19:30", party_size=2)
            rid = creee.pop("reservation_id")
            trouvee = await outil("find_reservation")
            modifiee = await outil("modify_reservation", reservation_id=rid, time="20:00")
            annulee = await outil("cancel_reservation", reservation_id=rid)
            for rendu in (trouvee["reservations"][0], modifiee, annulee):
                assert rendu.pop("reservation_id") == rid
            return json.dumps([creee, trouvee, modifiee, annulee])
        return asyncio.run(appel())

    def test_les_outils_rendent_la_meme_chose_avec_et_sans_plan(self, resto, voisin, horloge_fixe):  # noqa: F811
        avec, sans = resto[0], voisin[0]
        _table(avec, _espace(avec))
        rendu = self._jouer(avec)
        assert "confirmed" in rendu and rendu == self._jouer(sans)
        assert "table" not in rendu and "installee" not in rendu


class TestAutour:
    def test_la_table_dans_l_email_et_le_calendrier(self, petite_salle):
        t = petite_salle[0]
        resa, groupe = _resa(t), _resa(t, couverts=9)
        donnees = notifications._avec_table("reservation_creee", {"reservation": resa})
        assert "Table : T1, Rez-de-chaussée" in notifications.sujet_et_corps("reservation_creee", t, donnees)[1]
        assert [r["table"] for r in placement.annoter([resa, groupe])] == ["T1, Rez-de-chaussée", "À placer"]
        assert calendrier.interne(resa, t.id)["table"] == "T1, Rez-de-chaussée"

    def test_sans_plan_ni_table_ni_a_placer(self, resto, horloge_fixe):  # noqa: F811
        resa = _resa(resto[0])
        assert placement.annoter([resa])[0]["table"] is None
        donnees = notifications._avec_table("reservation_creee", {"reservation": resa})
        assert "Table" not in notifications.sujet_et_corps("reservation_creee", resto[0], donnees)[1]

    def test_effacement_et_purge_emportent_le_lien(self, petite_salle, monkeypatch):
        t = petite_salle[0]
        _resa(t)
        rgpd.effacer_appelant("+33611111111")
        with db.get_conn() as conn:
            assert conn.execute("SELECT COUNT(*) FROM reservation_tables").fetchone()[0] == 0

    def test_la_migration_passe_sur_une_base_remplie(self, tmp_path, monkeypatch):
        monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "ancienne.db"))
        toutes = db._MIGRATIONS
        monkeypatch.setattr(db, "_MIGRATIONS", toutes[:27])
        db.init_db()
        with db.get_conn() as conn:
            conn.execute("INSERT INTO tenants (id, name, phone_number) VALUES (1, 'Ancien', '+33600000001')")
            conn.execute("INSERT INTO reservations (tenant_id, customer_name, date, time, party_size) "
                         "VALUES (1, 'Durand', ?, '20:00', 2)", (JOUR,))
        monkeypatch.setattr(db, "_MIGRATIONS", toutes)
        db.init_db()
        assert tenants.get_by_id(1).duree_table_min == 120
        assert reservations.list_reservations(1)[0]["installee_at"] is None

    def test_l_export_porte_les_tables(self, petite_salle):
        import zipfile
        _resa(petite_salle[0])
        chemin = export.construire(petite_salle[0].id)
        with zipfile.ZipFile(chemin) as archive:
            assert len(archive.read("reservation_tables.csv").decode().split()) == 2
        chemin.unlink()


class TestLEcran:
    def _voir(self, client, tenant, suite=""):
        r = client.get(f"/admin/tenants/{tenant.id}/salle/service{suite}")
        assert r.status_code == 200
        return r.text.replace("&#39;", "'")

    def test_sans_table_on_commence_par_amenager(self, resto):  # noqa: F811
        client = _client(resto[1].email, MDP)
        r = client.get(f"/admin/tenants/{resto[0].id}/salle/service", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].endswith("/salle")

    def test_du_telephone_a_la_table(self, petite_salle, resto, horloge_fixe):  # noqa: F811
        t, _, (deux, quatre, _) = petite_salle
        resa, groupe = _resa(t), _resa(t, couverts=9, nom="Banquet")
        client = _client(resto[1].email, MDP)
        page = self._voir(client, t)
        assert f'data-objet="tables-{deux}"' in page and 'data-etat="reservee"' in page
        assert "À placer" in page and "Banquet" in page
        base = f"/admin/tenants/{t.id}/salle/service"
        assert "T2" in client.get(f"{base}/reservations/{resa['id']}/choix").text
        rendu = client.post(f"{base}/reservations/{resa['id']}/tables", data={"table": [quatre]})
        assert rendu.status_code == 200 and _tables(resa) == [quatre]
        assert client.post(f"{base}/reservations/{resa['id']}/installer").status_code == 200
        assert 'data-etat="occupee"' in self._voir(client, t)
        # Le second écran, qui montrait encore la table libre.
        refus = client.post(f"{base}/tables/{quatre}/occuper")
        assert refus.status_code == 409 and "déjà prise" in refus.text and 'id="plan"' in refus.text
        assert client.post(f"{base}/reservations/{groupe['id']}/installer").status_code == 422
        assert client.post(f"{base}/reservations/{resa['id']}/liberer", data={"partis": "1"}).status_code == 200
        assert client.post(f"{base}/tables/{quatre}/occuper").status_code == 200
        assert client.post(f"{base}/tables/{quatre}/rendre").status_code == 200
        assert client.post(f"{base}/placer").status_code == 200

    def test_installer_se_voit_tout_de_suite(self, petite_salle, resto, horloge_fixe):  # noqa: F811
        """L'écran compte en minutes : la table restait « Réservée » jusqu'à la minute suivante."""
        t = petite_salle[0]
        resa = _resa(t)
        horloge_fixe(19, 30, seconde=40)
        rendu = _client(resto[1].email, MDP).post(
            f"/admin/tenants/{t.id}/salle/service/reservations/{resa['id']}/installer")
        assert rendu.status_code == 200 and 'data-etat="occupee" data-detail="Durand"' in " ".join(rendu.text.split())

    def test_un_autre_jour_se_prepare_sans_bouton_d_arrivee(self, petite_salle, resto):  # noqa: F811
        t = petite_salle[0]
        _resa(t, jour="2030-03-09")
        page = self._voir(_client(resto[1].email, MDP), t, "/_plan?jour=2030-03-09&heure=20:00")
        assert "Durand" in page and "/installer" not in page and "/occuper" not in page and "/choix" in page

    @pytest.mark.parametrize("suite", ["?jour=demain&heure=99:99", "?jour=0001-01-01", "?jour=9999-12-31&heure=20:00"])
    def test_une_adresse_abimee_montre_aujourd_hui(self, petite_salle, resto, suite):  # noqa: F811
        self._voir(_client(resto[1].email, MDP), petite_salle[0], suite)

    def test_un_restaurateur_n_atteint_pas_la_salle_du_voisin(self, petite_salle, resto, voisin):  # noqa: F811
        t, _, (deux, _, _) = petite_salle
        resa = _resa(t)
        client = _client(voisin[1].email, MDP)
        chez_lui, chez_moi = (f"/admin/tenants/{x.id}/salle/service" for x in (t, voisin[0]))
        gestes = [f"/reservations/{resa['id']}/{g}" for g in ("tables", "installer", "liberer")]
        gestes += [f"/tables/{deux}/occuper", f"/tables/{deux}/rendre", "/placer"]
        for g in gestes:
            assert client.post(chez_lui + g, data={"table": deux}).status_code == 403
            if g != "/placer":
                assert client.post(chez_moi + g, data={"table": deux}).status_code == 409
        assert client.get(chez_lui).status_code == 403
        assert client.get(f"{chez_moi}/reservations/{resa['id']}/choix").status_code == 422
        assert _tables(resa) == [deux] and reservations.get_reservation(resa["id"])["liberee_at"] is None

    def test_la_duree_se_regle(self, petite_salle, resto):  # noqa: F811
        t = petite_salle[0]
        client = _client(resto[1].email, MDP)
        assert client.post(f"/admin/tenants/{t.id}/salle/duree", data={"minutes": "90"}).status_code == 200
        assert tenants.get_by_id(t.id).duree_table_min == 90
        for minutes in ("", "5", "9999", "²"):
            assert client.post(f"/admin/tenants/{t.id}/salle/duree", data={"minutes": minutes}).status_code == 422

    def test_le_calendrier_et_la_fiche_disent_la_table(self, petite_salle, resto):  # noqa: F811
        resa = _resa(petite_salle[0])
        client = _client(resto[1].email, MDP)
        assert "Table T1, Rez-de-chaussée" in client.get(f"/admin/reservations?vue=jour&jour={JOUR}").text
        assert "T1, Rez-de-chaussée" in client.get(
            f"/admin/tenants/{petite_salle[0].id}/reservations/{resa['id']}").text
