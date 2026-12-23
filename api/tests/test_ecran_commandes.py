"""L'écran de cuisine (ASSISTANTE-209) : trois colonnes, deux tablettes sans conflit, et rien
qui traverse d'un établissement à l'autre."""
import re
from datetime import datetime, timedelta

import pytest

from app import carte, commandes, db, horloge, tenants
from test_carte import MDP, OPTIONS, _client, _plat, resto, voisin  # noqa: F401 — fixtures

N, P, T = commandes.STATUTS


def _commander(tenant, nom="Durand", heure="23:59", jour=None, **champs):
    if not carte.compter(tenant.id):
        _plat(tenant, "Burger", "14", "Plats", OPTIONS)
    return commandes.creer(tenant.id, nom=nom, heure=heure,
                           jour=(jour or horloge.aujourd_hui()).isoformat(),
                           demandes=[{"plat": "Burger", "quantite": 2, "options": ["saignant"],
                                      "note": "sans oignon"}], **champs)


def _url(tenant, suite=""):
    return f"/admin/tenants/{tenant.id}/commandes{suite}"


def _colonne(page: str, etape: str) -> str:
    return re.split(r'class="tableau-colonne" data-etape="', page.split(f'data-etape="{etape}"', 1)[1])[0]


class TestEtapes:
    def test_aller_retour_et_heures(self, resto):  # noqa: F811
        t, c = resto[0].id, _commander(resto[0])["id"]
        assert commandes.changer_d_etape(t, c, N, P) and commandes.lire(t, c)["en_preparation_at"]
        assert commandes.changer_d_etape(t, c, P, T)
        finie = commandes.lire(t, c)
        assert finie["terminee_at"] and finie["en_preparation_at"]
        assert commandes.changer_d_etape(t, c, T, P) and commandes.lire(t, c)["terminee_at"] is None
        assert commandes.changer_d_etape(t, c, P, N) and commandes.lire(t, c)["en_preparation_at"] is None

    def test_la_seconde_tablette_ne_fait_pas_avancer_deux_fois(self, resto):  # noqa: F811
        t, c = resto[0].id, _commander(resto[0])["id"]
        assert commandes.changer_d_etape(t, c, N, P)
        assert not commandes.changer_d_etape(t, c, N, P)
        assert commandes.lire(t, c)["statut"] == P

    def test_une_annulee_ne_bouge_plus(self, resto):  # noqa: F811
        t, c = resto[0].id, _commander(resto[0])["id"]
        assert commandes.annuler(t, c, N) and not commandes.annuler(t, c, N)
        assert not commandes.changer_d_etape(t, c, N, P)

    @pytest.mark.parametrize("de,vers", [(N, "livree"), ("", P), (N, N)])
    def test_une_etape_inconnue_est_refusee(self, resto, de, vers):  # noqa: F811
        assert not commandes.changer_d_etape(resto[0].id, _commander(resto[0])["id"], de, vers)


class TestCeQueMontreLEcran:
    def test_le_jour_et_les_inachevees_d_hier(self, resto):  # noqa: F811
        t, hier = resto[0].id, horloge.aujourd_hui() - timedelta(days=1)
        en_cours = _commander(resto[0], jour=hier)["id"]
        finie, annulee = _commander(resto[0], jour=hier)["id"], _commander(resto[0], jour=hier)["id"]
        commandes.changer_d_etape(t, finie, N, T)
        commandes.annuler(t, annulee, N)
        # Finies ou annulées à l'instant : encore là, pour rattraper une fausse manœuvre.
        assert {finie, annulee} <= {c["id"] for c in commandes.a_l_ecran(t)}
        with db.get_conn() as conn:
            conn.execute("UPDATE commandes SET terminee_at = ?, cancelled_at = CASE WHEN id = ? THEN ? END "
                         "WHERE id IN (?, ?)", (horloge.il_y_a(1), annulee, horloge.il_y_a(1), finie, annulee))
        _commander(resto[0], jour=hier - timedelta(days=1))
        apres_minuit = _commander(resto[0], jour=hier + timedelta(days=2))["id"]
        jour = _commander(resto[0])["id"]
        assert [c["id"] for c in commandes.a_l_ecran(t)] == [en_cours, jour, apres_minuit]

    @pytest.mark.parametrize("statut,heure,attendu", [
        (N, "20:30", None), (N, "20:20", "À lancer maintenant"), (N, "19:55", "En retard de 5 min"),
        (P, "20:20", None), (P, "18:50", "En retard de 1 h 10"), (T, "18:00", None), (N, "?", None)])
    def test_l_urgence(self, monkeypatch, statut, heure, attendu):
        monkeypatch.setattr(horloge, "maintenant",
                            lambda: datetime(2030, 3, 5, 20, 0, tzinfo=horloge.FUSEAU))
        assert commandes.urgence({"statut": statut, "jour": "2030-03-05", "heure": heure,
                                  "cancelled_at": None}, 20) == attendu


class TestPage:
    def test_une_commande_traverse_les_trois_colonnes(self, resto):  # noqa: F811
        tenant, compte = resto
        c = _commander(tenant, telephone="+33612345678", notes="Sonner à l'arrivée")
        client = _client(compte.email, MDP)
        page = client.get(_url(tenant)).text
        carte_html = _colonne(page, N)
        for attendu in ("n° 1", "Durand", "23:59", "2 ×</b> Burger", "saignant", "sans oignon",
                        "Sonner à l&#39;arrivée", "28,00 €", "tel:+33612345678", ">Commencer<"):
            assert attendu in carte_html, attendu
        page = client.post(_url(tenant, f"/{c['id']}/etape"), data={"de": N, "vers": P}).text
        assert "Durand" not in _colonne(page, N) and ">Terminer<" in _colonne(page, P)
        page = client.post(_url(tenant, f"/{c['id']}/etape"), data={"de": P, "vers": T}).text
        assert "Durand" in _colonne(page, T) and ">← En préparation<" in _colonne(page, T)

    def test_un_conflit_rend_le_tableau_a_jour(self, resto):  # noqa: F811
        c = _commander(resto[0])["id"]
        commandes.changer_d_etape(resto[0].id, c, N, P)
        client = _client(resto[1].email, MDP)
        for suite in ("etape", "annuler"):
            reponse = client.post(_url(resto[0], f"/{c}/{suite}"), data={"de": N, "vers": T})
            assert reponse.status_code == 409 and "Durand" in _colonne(reponse.text, P)
        assert commandes.lire(resto[0].id, c)["cancelled_at"] is None

    def test_un_bouton_touche_deux_fois_ne_signale_rien(self, resto):  # noqa: F811
        c = _commander(resto[0])["id"]
        client = _client(resto[1].email, MDP)
        assert [client.post(_url(resto[0], f"/{c}/etape"), data={"de": N, "vers": P}).status_code
                for _ in range(2)] == [200, 200]
        assert commandes.lire(resto[0].id, c)["statut"] == P

    def test_annuler_la_retire_des_colonnes(self, resto):  # noqa: F811
        c = _commander(resto[0])["id"]
        page = _client(resto[1].email, MDP).post(_url(resto[0], f"/{c}/annuler"), data={"de": N}).text
        assert "Durand" not in _colonne(page, N) and "Annulées aujourd'hui" in page

    def test_suspendre_puis_reprendre(self, resto):  # noqa: F811
        tenants.update_tenant(resto[0].id, commandes_actives=1)
        client = _client(resto[1].email, MDP)
        for _ in range(2):   # l'état voulu est dans la demande : deux fois ne reprend pas
            page = client.post(_url(resto[0], "/pause"), data={"pause": "1"}).text
        assert "Commandes suspendues" in page and tenants.get_by_id(resto[0].id).commandes_pause
        assert "Commandes ouvertes" in client.post(_url(resto[0], "/pause"), data={"pause": "0"}).text

    def test_ce_que_dicte_un_appelant_est_echappe(self, resto):  # noqa: F811
        _commander(resto[0], nom="<img src=x onerror=alert(1)>", notes="<script>x</script>")
        page = _client(resto[1].email, MDP).get(_url(resto[0])).text
        assert "<img src=x" not in page.casefold() and "<script>x" not in page

    def test_l_ecran_du_voisin_est_interdit(self, resto, voisin):  # noqa: F811
        c = _commander(voisin[0])["id"]
        client = _client(resto[1].email, MDP)
        for suite in ("", "/_tableau"):
            assert client.get(_url(voisin[0], suite)).status_code == 403
        for suite in ("/pause", f"/{c}/etape", f"/{c}/annuler"):
            assert client.post(_url(voisin[0], suite),
                               data={"de": N, "vers": P, "pause": "1"}).status_code == 403, suite
        # Son adresse à lui, la commande du voisin.
        for suite in (f"/{c}/etape", f"/{c}/annuler"):
            assert client.post(_url(resto[0], suite), data={"de": N, "vers": P}).status_code == 409
        intacte = commandes.lire(voisin[0].id, c)
        assert intacte["statut"] == N and intacte["cancelled_at"] is None
        assert "Durand" not in client.get(_url(resto[0])).text

    def test_sans_jeton_rien_ne_bouge(self, resto):  # noqa: F811
        c = _commander(resto[0])["id"]
        client = _client(resto[1].email, MDP)
        del client.headers["X-CSRF-Token"]
        for suite in ("/pause", f"/{c}/etape", f"/{c}/annuler"):
            assert client.post(_url(resto[0], suite), data={"de": N, "vers": P}).status_code == 403

    def test_le_menu_suit_l_option(self, resto):  # noqa: F811
        client = _client(resto[1].email, MDP)
        lien = f'href="{_url(resto[0])}"'
        assert lien not in client.get("/admin/").text
        tenants.update_tenant(resto[0].id, commandes_actives=1)
        assert lien in client.get("/admin/").text

    def test_l_ecran_passe_par_un_index(self):
        with db.get_conn() as conn:
            plan = " ".join(r["detail"] for r in conn.execute(
                "EXPLAIN QUERY PLAN SELECT * FROM commandes WHERE tenant_id = 1 AND "
                "(jour = '2030-01-02' OR (jour = '2030-01-01' AND statut != 'terminee'))"))
        assert "idx_commandes_jour" in plan
