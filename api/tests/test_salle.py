"""Le plan de salle (ASSISTANTE-213) : dessiner ses étages et ses tables.

Ce qui compte : rien ne traverse d'un établissement à l'autre, une table ne sort jamais de son
espace, un nom ne désigne qu'une table, et la page sert aussi sans le dessin."""
import csv
import io
import itertools
import re
import zipfile
from pathlib import Path

import pytest
from test_carte import MDP, _client

from app import db, export, salle, tenants, users

_NUMEROS = itertools.count(1)
STATIQUE = Path(salle.__file__).parent / "admin" / "static"


def _resto(nom):
    tenant = tenants.create_tenant(nom, f"+3367{next(_NUMEROS):07d}")
    return tenant, users.create_user(f"salle-{tenant.id}@test.fr", MDP, users.ROLE_RESTAURATEUR, tenant.id)


@pytest.fixture()
def resto():
    tenant, compte = _resto("Chez Plan")
    yield tenant, compte
    tenants.delete_tenant(tenant.id)


@pytest.fixture()
def voisin():
    tenant, compte = _resto("Le Voisin")
    yield tenant, compte
    tenants.delete_tenant(tenant.id)


def _espace(tenant, nom="Rez-de-chaussée", **champs):
    return salle.creer_espace(tenant.id, nom=nom, **champs)


def _table(tenant, espace, places=4, forme="rectangle"):
    return salle.ajouter_table(tenant.id, espace, forme=forme, places=places)


def _lue(tenant, table_id):
    return next(t for e in salle.plan(tenant.id) for t in e["tables"] if t["id"] == table_id)


def _modifier(tenant, table_id, **champs):
    return salle.modifier_table(tenant.id, table_id, **{"nom": "T1", "forme": "ronde", "places": "4",
                                                        "x": "2", "y": "2", "rotation": "0", **champs})


class TestLePlan:
    def test_trois_etages_et_une_terrasse(self, resto):
        t = resto[0]
        for nom in ("Rez-de-chaussée", "1er étage", "2e étage"):
            _espace(t, nom)
        terrasse = _espace(t, "Terrasse", genre="terrasse", largeur="6,5", profondeur="4")
        assert [e["nom"] for e in salle.plan(t.id)] == ["Rez-de-chaussée", "1er étage", "2e étage", "Terrasse"]
        assert salle.plan(t.id)[3]["largeur"] == 650
        salle.deplacer_espace(t.id, terrasse, -1)
        assert [e["nom"] for e in salle.plan(t.id)][2:] == ["Terrasse", "2e étage"]
        for _ in range(5):
            salle.deplacer_espace(t.id, terrasse, -1)
        assert salle.plan(t.id)[0]["nom"] == "Terrasse"

    @pytest.mark.parametrize("largeur,profondeur", [("10", "7"), ("6", "5")])
    def test_quarante_tables_ajoutees_de_suite_ont_chacune_leur_place(self, resto, largeur, profondeur):
        t = resto[0]
        espace = _espace(t, largeur=largeur, profondeur=profondeur)
        for _ in range(40):
            _table(t, espace, places=2)
        assert len({(x["x"], x["y"]) for x in salle.plan(t.id)[0]["tables"]}) == 40

    def test_les_tables_ajoutees_se_nomment_et_ne_se_cachent_pas(self, resto):
        t = resto[0]
        bas, haut = _espace(t), _espace(t, "1er étage")
        for espace in (bas, bas, bas, haut):
            _table(t, espace)
        plan = salle.plan(t.id)
        assert [x["nom"] for e in plan for x in e["tables"]] == ["T1", "T2", "T3", "T4"]
        assert len({(x["x"], x["y"]) for x in plan[0]["tables"]}) == 3
        assert plan[0]["places"] == 12

    def test_un_nom_ne_designe_qu_une_table_meme_a_un_autre_etage(self, resto):
        t = resto[0]
        _table(t, _espace(t))
        autre = _table(t, _espace(t, "1er étage"))
        with pytest.raises(salle.Refus, match="déjà le nom"):
            _modifier(t, autre, nom=" t1 ")
        assert _modifier(t, autre, nom="Fenêtre")

    @pytest.mark.parametrize("champs", [
        {"nom": ""}, {"nom": "x" * 13}, {"places": "0"}, {"places": "31"}, {"places": "²"},
        {"forme": "étoile"}, {"x": "10,5"}, {"y": "-1"}, {"x": "loin"}, {"rotation": "400"}])
    def test_une_saisie_impossible_est_refusee(self, resto, champs):
        t = resto[0]
        table = _table(t, _espace(t))
        avant = _lue(t, table)
        with pytest.raises(salle.Refus):
            _modifier(t, table, **champs)
        assert _lue(t, table) == avant

    def test_une_table_glissee_dehors_revient_au_bord(self, resto):
        t = resto[0]
        table = _table(t, _espace(t))
        assert salle.deplacer(t.id, "tables", table, 99999, -50)
        assert (_lue(t, table)["x"], _lue(t, table)["y"]) == (1000, 0)

    def test_retrecir_un_espace_garde_ses_tables_dedans(self, resto):
        t = resto[0]
        espace = _espace(t)
        table = _table(t, espace)
        salle.deplacer(t.id, "tables", table, 1000, 700)
        salle.modifier_espace(t.id, espace, nom="Petit", genre="salle", largeur="4", profondeur="3")
        assert (_lue(t, table)["x"], _lue(t, table)["y"]) == (400, 300)

    def test_le_decor(self, resto):
        t = resto[0]
        bar = salle.ajouter_decor(t.id, _espace(t), genre="bar")
        assert salle.modifier_decor(t.id, bar, x="5", y="1", largeur="4,2", profondeur="0,7", rotation="92")
        d = salle.plan(t.id)[0]["decors"][0]
        assert (d["largeur"], d["profondeur"], d["rotation"]) == (420, 70, 90)
        assert salle.supprimer(t.id, "decors", bar) and salle.plan(t.id)[0]["decors"] == []

    def test_les_limites(self, resto, monkeypatch):
        t = resto[0]
        espace = _espace(t)
        for nom in ("TABLES_MAX", "ESPACES_MAX", "DECORS_MAX"):
            monkeypatch.setattr(salle, nom, 1)
        _table(t, espace)
        salle.ajouter_decor(t.id, espace, genre="mur")
        for action in (lambda: _table(t, espace), lambda: _espace(t, "B"),
                       lambda: salle.ajouter_decor(t.id, espace, genre="mur")):
            with pytest.raises(salle.Refus, match="au plus"):
                action()

    @pytest.mark.parametrize("cm,dit", [(250, "2,5"), (205, "2,05"), (1000, "10"), (15, "0,15"), (0, "0")])
    def test_les_metres_aller_retour(self, cm, dit):
        assert salle.metres(cm) == dit and salle.centimetres(dit, 0, 4000, "x") == cm


class TestCloisonnement:
    def test_rien_du_voisin_ne_s_ecrit(self, resto, voisin):
        """Son propre établissement devant l'identifiant d'une table du voisin."""
        t, v = resto[0], voisin[0]
        espace = _espace(v)
        table, decor = _table(v, espace), salle.ajouter_decor(v.id, espace, genre="bar")
        avant = salle.plan(v.id)
        assert not salle.modifier_espace(t.id, espace, nom="À moi", genre="salle", largeur="5", profondeur="5")
        assert not salle.deplacer_espace(t.id, espace, 1)
        assert not salle.supprimer_espace(t.id, espace)
        assert _table(t, espace) is None
        assert salle.ajouter_decor(t.id, espace, genre="mur") is None
        assert not _modifier(t, table)
        assert not salle.modifier_decor(t.id, decor, x="1", y="1", largeur="1", profondeur="1", rotation="0")
        for sorte, objet in (("tables", table), ("decors", decor)):
            assert not salle.deplacer(t.id, sorte, objet, 1, 1)
            assert not salle.supprimer(t.id, sorte, objet)
        assert salle.plan(v.id) == avant and salle.plan(t.id) == []

    def test_les_adresses_du_voisin_repondent_403(self, resto, voisin):
        v = voisin[0]
        espace = _espace(v)
        table = _table(v, espace)
        client = _client(resto[1].email, MDP)
        base = f"/admin/tenants/{v.id}/salle"
        for page in (base, f"{base}/_plan"):
            assert client.get(page).status_code == 403, page
        for suite, champs in _ecritures(espace, table):
            assert client.post(base + suite, data=champs).status_code == 403, suite
        assert _lue(v, table)["nom"] == "T1"

    def test_sans_jeton_rien_ne_s_ecrit(self, resto):
        t = resto[0]
        espace = _espace(t)
        table = _table(t, espace)
        client = _client(resto[1].email, MDP)
        del client.headers["X-CSRF-Token"]
        for suite, champs in _ecritures(espace, table):
            assert client.post(f"/admin/tenants/{t.id}/salle{suite}", data=champs).status_code == 403, suite


def _ecritures(espace, table):
    dims = {"nom": "X", "genre": "salle", "largeur": "5", "profondeur": "5"}
    return [("/espaces", dims), (f"/espaces/{espace}", dims), (f"/espaces/{espace}/ordre", {"sens": "1"}),
            (f"/espaces/{espace}/supprimer", {}), (f"/espaces/{espace}/tables", {"forme": "ronde", "places": "2"}),
            (f"/espaces/{espace}/decors", {"genre": "bar"}),
            (f"/tables/{table}", {"nom": "Z", "forme": "ronde", "places": "2", "x": "1", "y": "1", "rotation": "0"}),
            (f"/decors/{table}", {"x": "1", "y": "1", "largeur": "1", "profondeur": "1", "rotation": "0"}),
            (f"/tables/{table}/position", {"x": "1", "y": "1"}), (f"/tables/{table}/supprimer", {})]


class TestLaPage:
    def test_du_premier_espace_a_la_table_supprimee(self, resto):
        t = resto[0]
        client = _client(resto[1].email, MDP)
        base = f"/admin/tenants/{t.id}/salle"
        page = client.get(base).text
        assert "Commencez par un premier espace" in page and "Rez-de-chaussée" in page
        assert f'href="{base}/service"' in client.get("/admin/").text
        client.post(f"{base}/espaces", data={"nom": "Salle <b>", "genre": "salle", "largeur": "8", "profondeur": "6"})
        espace = salle.plan(t.id)[0]["id"]
        rendu = client.post(f"{base}/espaces/{espace}/tables", data={"forme": "ronde", "places": "2"}).text
        table = salle.plan(t.id)[0]["tables"][0]["id"]
        assert re.search(rf'data-objet="tables-{table}" data-nom="T1"[^>]*open', rendu)
        assert "Salle &lt;b&gt;" in rendu and "Salle <b>" not in rendu
        rendu = client.post(f"{base}/tables/{table}/position", data={"x": "120", "y": "340"}).text
        assert 'data-x="120" data-y="340"' in rendu and 'value="3,4"' in rendu
        assert client.post(f"{base}/tables/{table}/supprimer").status_code == 200
        assert salle.plan(t.id)[0]["tables"] == []

    def test_un_refus_se_lit_et_une_table_disparue_aussi(self, resto):
        t = resto[0]
        table = _table(t, _espace(t))
        client = _client(resto[1].email, MDP)
        base = f"/admin/tenants/{t.id}/salle"
        champs = {"nom": "T1", "forme": "ronde", "places": "99", "x": "1", "y": "1", "rotation": "0"}
        refus = client.post(f"{base}/tables/{table}", data=champs)
        assert refus.status_code == 422 and "places par table" in refus.text
        # Le message seul, à sa place : rendre le plan effacerait la saisie à corriger.
        assert 'id="plan"' not in refus.text and refus.headers["HX-Retarget"] == "#salle-refus"
        salle.supprimer(t.id, "tables", table)
        for suite in (f"/tables/{table}/position", f"/tables/{table}/supprimer"):
            assert client.post(base + suite, data={"x": "1", "y": "1"}).status_code == 409
        assert client.post(f"{base}/users/1/supprimer").status_code == 404

    def test_la_3d_n_est_chargee_que_sur_cette_page(self, resto):
        client = _client(resto[1].email, MDP)
        assert "salle.js" in client.get(f"/admin/tenants/{resto[0].id}/salle").text
        assert "salle.js" not in client.get("/admin/").text
        script = (STATIQUE / "salle.js").read_text()
        fichier = re.search(r'from "\./(three-[\d.]+\.min\.js)"', script)[1]
        assert client.get(f"/admin/static/{fichier}").headers["content-type"].startswith("text/javascript")
        assert "https://" not in script and "innerHTML" not in script


class TestDonnees:
    def test_l_export_et_la_suppression_couvrent_le_plan(self, resto, voisin):
        for t in (resto[0], voisin[0]):
            espace = _espace(t)
            _table(t, espace)
            salle.ajouter_decor(t.id, espace, genre="plante")
        chemin = export.construire(resto[0].id)
        try:
            with zipfile.ZipFile(chemin) as z:
                for nom in ("salle_espaces.csv", "salle_tables.csv", "salle_decors.csv"):
                    lignes = list(csv.DictReader(io.StringIO(z.read(nom).decode("utf-8-sig")), delimiter=";"))
                    assert len(lignes) == 1, nom
        finally:
            chemin.unlink()
        ephemere = tenants.create_tenant("Éphémère", f"+3368{next(_NUMEROS):07d}")
        _table(ephemere, _espace(ephemere))
        with db.get_conn() as conn:
            avant = conn.execute("SELECT COUNT(*) FROM salle_tables").fetchone()[0]
        tenants.delete_tenant(ephemere.id)
        with db.get_conn() as conn:
            assert conn.execute("SELECT COUNT(*) FROM salle_tables").fetchone()[0] == avant - 1
