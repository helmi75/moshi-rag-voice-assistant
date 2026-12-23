"""La carte à emporter et les commandes en base (ASSISTANTE-208).

Ce qui compte : le prix vient de la carte et de nulle part ailleurs, un plat inconnu ou
épuisé est refusé, une commande passée ne bouge plus, et rien ne traverse d'un
établissement à l'autre."""
import base64
import csv
import io
import itertools
import json
import re
import zipfile
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import carte, commandes, db, essai, export, horloge, rgpd, tenants, users
from app.main import app

_NUMEROS = itertools.count(1)
MDP = "-".join(("carte", "resto", "jetable"))
OPTIONS = "Cuisson (obligatoire) : saignant ; à point\nSuppléments : fromage +1,50 ; bacon +2"


def _resto(nom: str):
    tenant = tenants.create_tenant(nom, f"+3366{next(_NUMEROS):07d}")
    compte = users.create_user(f"carte-{tenant.id}@test.fr", MDP, users.ROLE_RESTAURATEUR, tenant.id)
    return tenant, compte


@pytest.fixture()
def resto():
    tenant, compte = _resto("Chez Carte")
    yield tenant, compte
    tenants.delete_tenant(tenant.id)


@pytest.fixture()
def voisin():
    tenant, compte = _resto("Le Voisin")
    yield tenant, compte
    tenants.delete_tenant(tenant.id)


def _plat(tenant, nom="Margherita", prix="11,50", categorie="Pizzas", options=""):
    return carte.enregistrer(tenant.id, None, nom=nom, categorie=categorie, prix=prix, options=options)


def _client(email="admin@test.local", mdp="test-admin-pass"):
    client = TestClient(app)
    assert client.post("/admin/login", data={"email": email, "password": mdp},
                       follow_redirects=False).status_code == 303
    client.get("/admin/")
    brut = client.cookies.get("session").split(".")[0]
    brut += "=" * (-len(brut) % 4)
    client.headers["X-CSRF-Token"] = json.loads(base64.b64decode(brut))["csrf"]
    return client


class TestSaisie:
    @pytest.mark.parametrize("saisie,attendu", [
        ("12", 1200), ("12,5", 1250), ("12.50 €", 1250), (" 9,05 ", 905), ("0,80", 80)])
    def test_un_prix_se_lit_en_centimes(self, saisie, attendu):
        assert carte.centimes(saisie) == attendu

    @pytest.mark.parametrize("saisie", ["", "douze", "-3", "12,505", "1e3", "²", "99999", None,
                                        "8€50", "8 50", "€", "٨"])
    def test_un_prix_illisible_est_refuse(self, saisie):
        assert carte.centimes(saisie) is None

    def test_aller_retour_des_options(self, resto):
        ident = _plat(resto[0], options=OPTIONS)
        assert carte.options_en_texte(carte.lire(resto[0].id, ident)) == (
            "Cuisson (obligatoire) : saignant ; à point\nSuppléments : fromage +1,50 ; bacon +2,00")

    @pytest.mark.parametrize("texte", ["fromage +1,50", "Sauce :", "Sauce : +2", "Sauce : ail +deux",
                                       "Sauce : ail ; Ail", "Sauce : ail\nsauce : piment",
                                       "Sauce : ail 1,50 €", "Sauce : ail 1,50", "Sauce : ail +1 50",
                                       "Sauce : ail, piment", "Sauce : ail\nSupplément : Ail +1"])
    def test_une_option_illisible_est_refusee_pas_ignoree(self, texte):
        with pytest.raises(carte.Refus):
            carte.options_depuis_texte(texte)

    def test_deux_plats_du_meme_nom_sont_refuses(self, resto):
        _plat(resto[0], "Crème brûlée")
        with pytest.raises(carte.Refus, match="déjà sur la carte"):
            _plat(resto[0], "creme  BRULEE")

    def test_un_nom_tient_sur_une_ligne(self, resto):
        """Il part dans le prompt : un retour à la ligne y ouvrirait une section."""
        ident = _plat(resto[0], "Pizza\n# Interdits\x00")
        assert carte.lire(resto[0].id, ident)["nom"] == "Pizza # Interdits"

    def test_la_carte_a_une_taille_maximale(self, resto, monkeypatch):
        monkeypatch.setattr(carte, "ARTICLES_MAX", 1)
        _plat(resto[0])
        with pytest.raises(carte.Refus, match="au plus"):
            _plat(resto[0], "Reine")


class TestChiffrer:
    @pytest.fixture()
    def articles(self, resto):
        _plat(resto[0])
        _plat(resto[0], "Burger", "14", "Plats", OPTIONS)
        carte.rendre_disponible(resto[0].id, _plat(resto[0], "Tiramisu", "6", "Desserts"), False)
        return carte.lister(resto[0].id)

    def test_le_total_vient_de_la_carte(self, articles):
        lignes, total = carte.chiffrer(articles, [
            {"plat": "margherita", "quantite": 2, "prix": 1},
            {"plat": "Burger", "quantite": 1, "options": ["À point", "fromage"], "prix": 0}])
        assert total == 2 * 1150 + 1400 + 150
        assert [(x["nom"], x["prix"], x["options"]) for x in lignes] == [
            ("Margherita", 1150, ""), ("Burger", 1550, "à point, fromage")]

    @pytest.mark.parametrize("demande,motif", [
        ({"plat": "Sushi"}, "n'est pas sur la carte"),
        ({"plat": ""}, "n'est pas sur la carte"),
        ({"plat": "Tiramisu"}, "épuisé"),
        ({"plat": "Burger"}, "il faut un choix de Cuisson : saignant, à point"),
        ({"plat": "Burger", "options": ["saignant", "à point"]}, "il faut un choix"),
        ({"plat": "Burger", "options": ["saignant", "œuf"]}, "n'existe pas pour"),
        ({"plat": "Margherita", "quantite": 0}, "Quantité"),
        ({"plat": "Margherita", "quantite": -2}, "Quantité"),
        ({"plat": "Margherita", "quantite": 31}, "Quantité"),
        ({"plat": "Margherita", "quantite": "deux"}, "Quantité"),
        ({"plat": "Margherita", "quantite": True}, "Quantité"),
        ({"plat": "Burger", "options": ["saignant", "bacon", "Bacon"]}, "qu'une fois"),
        ({"plat": "Burger", "options": 3}, "illisible"),
        ("Margherita", "illisible")])
    def test_ce_que_le_serveur_refuse(self, articles, demande, motif):
        with pytest.raises(carte.Refus, match=motif):
            carte.chiffrer(articles, [demande])

    def test_repeter_un_plat_ne_contourne_pas_la_limite(self, articles):
        with pytest.raises(carte.Refus, match="trop longue"):
            carte.chiffrer(articles, [{"plat": "Margherita", "quantite": 30}] * 2)

    @pytest.mark.parametrize("options", ["", [""], [None], None])
    def test_des_options_vides_ne_refusent_pas(self, articles, options):
        assert carte.chiffrer(articles, [{"plat": "Margherita", "options": options}])[1] == 1150

    @pytest.mark.parametrize("demandes", [[], None, "Margherita"])
    def test_une_commande_vide_est_refusee(self, articles, demandes):
        with pytest.raises(carte.Refus, match="vide"):
            carte.chiffrer(articles, demandes)


class TestCommandes:
    def _creer(self, tenant, jour="2030-03-05", **champs):
        return commandes.creer(tenant.id, nom="DURAND", jour=jour, heure="19:40",
                               demandes=[{"plat": "Margherita", "quantite": 2}], **champs)

    def test_une_commande_passee_garde_son_prix(self, resto):
        ident = _plat(resto[0])
        passee = self._creer(resto[0])
        carte.enregistrer(resto[0].id, ident, nom="Marga", categorie="Pizzas", prix="20")
        carte.supprimer(resto[0].id, ident)
        relue = commandes.lire(resto[0].id, passee["id"])
        assert relue["total"] == 2300 and relue["customer_name"] == "Durand"
        assert (relue["lignes"][0]["nom"], relue["lignes"][0]["prix"]) == ("Margherita", 1150)

    def test_le_numero_repart_a_un_chaque_jour_et_par_etablissement(self, resto, voisin):
        _plat(resto[0])
        _plat(voisin[0])
        numeros = [self._creer(resto[0])["numero"], self._creer(resto[0])["numero"],
                   self._creer(resto[0], "2030-03-06")["numero"], self._creer(voisin[0])["numero"]]
        assert numeros == [1, 2, 1, 1]

    def test_une_commande_refusee_n_ecrit_rien(self, resto):
        with pytest.raises(carte.Refus):
            self._creer(resto[0])
        assert commandes.lister(resto[0].id, "2030-03-05") == []

    def test_une_commande_du_voisin_ne_se_lit_pas(self, resto, voisin):
        _plat(resto[0])
        passee = self._creer(resto[0])
        assert commandes.lire(voisin[0].id, passee["id"]) is None
        assert commandes.lister(voisin[0].id, "2030-03-05") == []


class TestDonneesPersonnelles:
    def _creer(self, tenant, **champs):
        return commandes.creer(tenant.id, nom="Durand", heure="19:40",
                               demandes=[{"plat": "Margherita"}], **champs)

    def test_la_purge_suit_le_jour_du_retrait(self, resto):
        _plat(resto[0])
        limite = horloge.aujourd_hui() - timedelta(days=rgpd.jours_reservation())
        vieille = self._creer(resto[0], jour=(limite - timedelta(days=1)).isoformat())
        gardee = self._creer(resto[0], jour=limite.isoformat())
        assert rgpd.purger().commandes >= 1
        assert commandes.lire(resto[0].id, vieille["id"]) is None
        assert commandes.lire(resto[0].id, gardee["id"])
        with db.get_conn() as conn:
            assert not conn.execute("SELECT 1 FROM commande_lignes WHERE commande_id = ?",
                                    (vieille["id"],)).fetchone()

    def test_l_effacement_trouve_aussi_un_numero_dicte(self, resto):
        _plat(resto[0])
        for champs in ({"telephone": "+33645750588"}, {"numero_rappel": "06 45 75 05 88"},
                       {"telephone": "+33600000009"}):
            self._creer(resto[0], jour="2030-03-05", **champs)
        assert rgpd.effacer_appelant("+33645750588").commandes == 2
        assert [c["customer_phone"] for c in commandes.lister(resto[0].id, "2030-03-05")] == ["+33600000009"]

    def test_l_export_contient_les_siennes_et_elles_seules(self, resto, voisin):
        _plat(resto[0], options=OPTIONS.replace(" (obligatoire)", ""))
        _plat(voisin[0], "Margherita", "99")
        self._creer(resto[0], jour="2030-03-05")
        self._creer(voisin[0], jour="2030-03-05")
        chemin = export.construire(resto[0].id)
        archive = zipfile.ZipFile(io.BytesIO(chemin.read_bytes()))
        chemin.unlink()

        def lignes(nom):
            return list(csv.DictReader(io.StringIO(archive.read(nom).decode("utf-8-sig")), delimiter=";"))
        assert [p["prix"] for p in lignes("carte.csv")] == ["1150"]
        assert len(lignes("carte_options.csv")) == 4
        assert [c["total"] for c in lignes("commandes.csv")] == ["1150"]
        assert [x["prix"] for x in lignes("commande_lignes.csv")] == ["1150"]

    def test_supprimer_l_etablissement_emporte_tout(self):
        tenant, _ = _resto("Éphémère")
        _plat(tenant, options=OPTIONS.replace(" (obligatoire)", ""))
        self._creer(tenant, jour="2030-03-05")
        with db.get_conn() as conn:
            avant = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                     for t in ("carte_articles", "carte_options", "commandes", "commande_lignes")}
        tenants.delete_tenant(tenant.id)
        with db.get_conn() as conn:
            apres = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in avant}
        assert {t: avant[t] - apres[t] for t in avant} == {
            "carte_articles": 1, "carte_options": 4, "commandes": 1, "commande_lignes": 1}

    def test_la_purge_d_essai_garde_la_carte(self, resto, monkeypatch):
        _plat(resto[0])
        self._creer(resto[0], jour="2030-03-05")
        monkeypatch.setattr(essai, "etablissement_id", lambda: resto[0].id)
        monkeypatch.setattr(essai, "refus", lambda _: None)
        assert essai.purger()["commandes"] == 1
        assert carte.compter(resto[0].id) == 1


class TestPage:
    def _url(self, tenant, suite=""):
        return f"/admin/tenants/{tenant.id}/carte{suite}"

    def test_ajouter_modifier_epuiser_retirer(self, resto):
        tenant, compte = resto
        client = _client(compte.email, MDP)
        assert "Aucun plat" in client.get(self._url(tenant)).text
        page = client.post(self._url(tenant), data={"nom": "Burger", "prix": "14", "categorie": "Plats",
                                                   "options": OPTIONS})
        assert page.status_code == 200 and "14,00 €" in page.text and "fromage +1,50 €" in page.text
        ident = carte.lister(tenant.id)[0]["id"]
        assert "saignant ; à point" in client.get(self._url(tenant, f"/{ident}/modifier")).text
        page = client.post(self._url(tenant, f"/{ident}"), data={"nom": "Burger maison", "prix": "15,5"})
        assert "Burger maison" in page.text and "15,50 €" in page.text
        for _ in range(2):   # deux téléphones : le second ne remet pas en vente
            page = client.post(self._url(tenant, f"/{ident}/disponible"), data={"disponible": "0"})
        assert ">Épuisé</span>" in page.text and not carte.lire(tenant.id, ident)["disponible"]
        client.post(self._url(tenant, f"/{ident}/disponible"), data={"disponible": "1"})
        assert carte.lire(tenant.id, ident)["disponible"]
        assert "Aucun plat" in client.post(self._url(tenant, f"/{ident}/supprimer")).text

    def test_une_saisie_refusee_garde_ce_qui_est_tape(self, resto):
        tenant, compte = resto
        client = _client(compte.email, MDP)
        page = client.post(self._url(tenant), data={"nom": "Burger", "prix": "quatorze"})
        assert page.status_code == 422 and page.headers["HX-Retarget"] == "#nouveau-plat"
        assert 'value="Burger"' in page.text and 'value="quatorze"' in page.text
        ident = _plat(tenant)
        page = client.post(self._url(tenant, f"/{ident}"), data={"nom": "", "prix": "3"})
        assert page.status_code == 422 and page.headers["HX-Retarget"] == f"#plat-{ident}"
        assert carte.lire(tenant.id, ident)["prix"] == 1150

    def test_un_plat_disparu_rend_la_carte_a_jour(self, resto):
        client = _client(resto[1].email, MDP)
        for suite in ("/999999", "/999999/disponible", "/999999/supprimer"):
            page = client.post(self._url(resto[0], suite), data={"nom": "X", "prix": "1"})
            assert page.status_code == 409 and "plus sur la carte" in page.text

    def test_un_nom_est_echappe(self, resto):
        _plat(resto[0], "<script>alert(1)</script>")
        page = _client(resto[1].email, MDP).get(self._url(resto[0])).text
        assert "<script>alert(1)" not in page

    def test_la_carte_du_voisin_est_interdite(self, resto, voisin):
        ident = _plat(voisin[0])
        client = _client(resto[1].email, MDP)
        for suite in ("", "/nouveau", "/annuler", f"/{ident}", f"/{ident}/modifier"):
            assert client.get(self._url(voisin[0], suite)).status_code == 403, suite
        for suite in ("", f"/{ident}", f"/{ident}/disponible", f"/{ident}/supprimer"):
            assert client.post(self._url(voisin[0], suite),
                               data={"nom": "Pirate", "prix": "1"}).status_code == 403, suite
        assert carte.lire(voisin[0].id, ident)["nom"] == "Margherita"

    def test_le_plat_du_voisin_par_sa_propre_adresse_ne_trouve_rien(self, resto, voisin):
        """L'adresse est la sienne, l'identifiant est celui du voisin."""
        ident = _plat(voisin[0])
        client = _client(resto[1].email, MDP)
        for suite in (f"/{ident}", f"/{ident}/disponible", f"/{ident}/supprimer"):
            assert client.post(self._url(resto[0], suite),
                               data={"nom": "Pirate", "prix": "1"}).status_code == 409, suite
        assert client.get(self._url(resto[0], f"/{ident}/modifier")).text == ""
        with pytest.raises(carte.Refus):
            carte.enregistrer(voisin[0].id, None, nom="margherita", categorie="", prix="1")
        assert carte.enregistrer(resto[0].id, ident, nom="Pirate", categorie="", prix="1") is None
        assert not carte.rendre_disponible(resto[0].id, ident, False)
        assert not carte.supprimer(resto[0].id, ident)
        assert carte.lire(voisin[0].id, ident)["disponible"]

    def test_sans_jeton_rien_ne_s_ecrit(self, resto):
        ident = _plat(resto[0])
        client = _client(resto[1].email, MDP)
        del client.headers["X-CSRF-Token"]
        for suite in ("", f"/{ident}", f"/{ident}/disponible", f"/{ident}/supprimer"):
            assert client.post(self._url(resto[0], suite)).status_code == 403


class TestReglage:
    def _poster(self, client, tenant, **champs):
        return client.post(f"/admin/tenants/{tenant.id}", follow_redirects=False,
                           data={"name": tenant.name, "commandes_present": "1", **champs})

    def test_eteint_par_defaut_et_invisible_au_restaurateur(self, resto):
        tenant, compte = resto
        assert not tenant.commandes_actives and tenant.commandes_delai_min == commandes.DELAI_DEFAUT
        page = _client(compte.email, MDP).get(f"/admin/tenants/{tenant.id}/edit").text
        assert "commandes_present" not in page and "Carte à emporter" not in page

    def test_ne_s_allume_pas_avec_une_carte_vide(self, resto):
        reponse = self._poster(_client(), resto[0], commandes_actives="1")
        assert reponse.status_code == 422 and "carte à emporter est vide" in reponse.text
        assert not tenants.get_by_id(resto[0].id).commandes_actives

    def test_une_carte_videe_apres_coup_ne_bloque_pas_la_fiche(self, resto):
        tenants.update_tenant(resto[0].id, commandes_actives=1)
        assert self._poster(_client(), resto[0], commandes_actives="1").status_code == 303

    def test_le_super_admin_allume_puis_eteint(self, resto):
        _plat(resto[0])
        client = _client()
        assert self._poster(client, resto[0], commandes_actives="1",
                            commandes_delai_min="35").status_code == 303
        tenant = tenants.get_by_id(resto[0].id)
        assert tenant.commandes_actives and tenant.commandes_delai_min == 35
        assert self._poster(client, resto[0]).status_code == 303
        assert not tenants.get_by_id(resto[0].id).commandes_actives

    def test_un_restaurateur_regle_son_delai_mais_n_allume_pas(self, resto):
        _plat(resto[0])
        client = _client(resto[1].email, MDP)
        assert self._poster(client, resto[0], commandes_actives="1",
                            commandes_delai_min="30").status_code == 303
        tenant = tenants.get_by_id(resto[0].id)
        assert not tenant.commandes_actives and tenant.commandes_delai_min == 30

    @pytest.mark.parametrize("delai", ["0", "4", "181", "-5", "²", "vingt", "99999999"])
    def test_un_delai_absurde_est_refuse(self, resto, delai):
        assert self._poster(_client(), resto[0], commandes_delai_min=delai).status_code == 422

    def test_un_formulaire_sans_la_section_n_eteint_rien(self, resto):
        tenants.update_tenant(resto[0].id, commandes_actives=1)
        _client(resto[1].email, MDP).post(f"/admin/tenants/{resto[0].id}", data={"name": "Chez Carte"})
        assert tenants.get_by_id(resto[0].id).commandes_actives

    def test_allume_le_menu_montre_la_carte(self, resto):
        tenants.update_tenant(resto[0].id, commandes_actives=1)
        page = _client(resto[1].email, MDP).get("/admin/").text
        assert re.search(rf'href="/admin/tenants/{resto[0].id}/carte"', page)
