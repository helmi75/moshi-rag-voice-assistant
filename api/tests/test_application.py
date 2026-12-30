"""L'application Android (ASSISTANTE-219) : la session d'un téléphone, les appareils prévenus,
et ce qui part sur leur écran verrouillé. Aucun réseau : `httpx.post` est doublé."""
import asyncio
import base64
import json
import threading
import time
from unittest.mock import MagicMock, patch

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

from app import appareils, db, notifications, pousser, taches, tenants, users
from app.admin import throttle
from app.main import app

ADRESSE = "https://fcm.googleapis.com/fcm/send/abc"
# L'exemple de la RFC 8291, annexe A.
RFC = {"cle": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
       "secret": "BTBZMqHH6r4Tts7J_aSIgg"}
MDP = "mot-de-passe-long"
RESA = {"customer_name": "Durand", "customer_phone": "+33612345678", "date": "2027-01-02",
        "time": "20:00", "party_size": 4, "notes": "allergie noix"}


@pytest.fixture(autouse=True)
def _aucun_echec_en_memoire():
    throttle.vider()
    yield
    throttle.vider()


@pytest.fixture()
def cle(monkeypatch):
    monkeypatch.setenv("PUSH_CLE_PRIVEE", pousser._b64((7).to_bytes(32, "big")))


@pytest.fixture()
def restos(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "app.db"))
    db.init_db()
    un, deux = tenants.create_tenant("Chez Un", "+33199000001"), tenants.create_tenant("Chez Deux", "+33199000002")
    users.create_user("un@test.fr", MDP, users.ROLE_RESTAURATEUR, un.id)
    users.create_user("deux@test.fr", MDP, users.ROLE_RESTAURATEUR, deux.id)
    return un, deux


def _client(email="un@test.fr", mot_de_passe=MDP) -> TestClient:
    client = TestClient(app)
    reponse = client.post("/admin/login", data={"email": email, "password": mot_de_passe}, follow_redirects=False)
    assert reponse.status_code == 303
    return client


def _session(client) -> dict:
    return json.loads(base64.b64decode(client.cookies["session"].split(".")[0]))


def _poser_session(client, contenu: dict) -> None:
    signe = TimestampSigner("test-session-secret").sign(base64.b64encode(json.dumps(contenu).encode()))
    client.cookies.clear()
    client.cookies.set("session", signe.decode())


def _post(client, chemin, **donnees):
    return client.post(chemin, data=donnees, headers={"X-CSRF-Token": _session(client)["csrf"]},
                       follow_redirects=False)


def _activer(client, adresse=ADRESSE):
    return _post(client, "/admin/notifications", adresse=adresse, **RFC)


def _id(email):
    return users.get_by_email(email).id


class TestSession:
    def test_un_usage_quotidien_prolonge_la_session(self, restos):
        client = _client()
        client.get("/admin/")
        contenu = _session(client)
        assert contenu["vu"] == int(time.time() // 86400)
        assert "set-cookie" not in client.get("/admin/").headers      # une fois par jour, pas plus
        _poser_session(client, {**contenu, "vu": contenu["vu"] - 1})
        assert "set-cookie" in client.get("/admin/").headers

    def test_changer_le_mot_de_passe_ferme_les_autres_telephones_mais_pas_celui_ci(self, restos):
        perdu, ici = _client(), _client()
        assert _post(ici, f"/admin/users/{_id('un@test.fr')}/password", password="un-autre-mot-de-passe",
                     actuel=MDP).status_code == 303
        assert ici.get("/admin/", follow_redirects=False).status_code == 200
        refus = perdu.get("/admin/", follow_redirects=False)
        assert refus.status_code == 303 and refus.headers["location"] == "/admin/login"

    def test_changer_son_mot_de_passe_exige_l_actuel(self, restos):
        """Sinon, un téléphone volé et ouvert suffirait à enfermer dehors son propriétaire."""
        voleur = _client()
        reponse = _post(voleur, f"/admin/users/{_id('un@test.fr')}/password", password="celui-du-voleur", actuel="au-hasard")
        assert reponse.status_code == 403 and "actuel" in reponse.text
        assert users.verify_password(MDP, users.get_by_email("un@test.fr").password_hash)

    def test_les_essais_du_mot_de_passe_actuel_sont_comptes(self, restos):
        client = _client()
        for _ in range(throttle.MAX_ECHECS):
            _post(client, f"/admin/users/{_id('un@test.fr')}/password", password="celui-du-voleur", actuel="au-hasard")
        assert _post(client, f"/admin/users/{_id('un@test.fr')}/password", password="celui-du-voleur",
                     actuel=MDP).status_code == 429

    def test_la_page_mon_compte_mene_au_changement(self, restos):
        client = _client()
        assert "/admin/compte" in client.get("/admin/").text
        assert f"/admin/users/{_id('un@test.fr')}/password" in client.get("/admin/compte").text

    def test_une_session_refusee_arrive_a_la_page_de_connexion_sans_tourner_en_rond(self, restos):
        client = _client()
        users.update_password(_id("un@test.fr"), "un-autre-mot-de-passe")
        assert "Se connecter" in client.get("/admin/").text

    def test_une_session_d_avant_le_deploiement_reste_ouverte(self, restos):
        client = _client()
        with db.get_conn() as conn:      # ce que la migration donne aux comptes existants
            conn.execute("UPDATE users SET session_version = 1")
        _poser_session(client, {"user_id": _id("un@test.fr"), "csrf": "x"})
        assert client.get("/admin/", follow_redirects=False).status_code == 200


    def test_le_compte_suivant_n_herite_pas_de_la_session_d_un_compte_supprime(self, restos):
        """SQLite redonne l'identifiant : le cookie de l'ancien ouvrait le compte du nouveau."""
        ancien, _id_deux = _client("deux@test.fr"), _id("deux@test.fr")
        users.delete_user(_id_deux)
        nouveau = users.create_user("trois@test.fr", MDP, users.ROLE_RESTAURATEUR, restos[0].id)
        assert nouveau.id == _id_deux
        assert ancien.get("/admin/", follow_redirects=False).status_code == 303
        _poser_session(ancien, {"user_id": nouveau.id, "csrf": "x"})     # cookie d'avant ce lot
        assert ancien.get("/admin/", follow_redirects=False).status_code == 303


class TestAppareils:
    def test_activer_puis_voir_son_appareil_sans_montrer_son_adresse(self, restos, cle):
        client = _client()
        assert _activer(client).status_code == 303
        page = client.get("/admin/notifications").text
        assert appareils.empreinte(ADRESSE) in page and ADRESSE not in page

    def test_sans_jeton_csrf_rien_ne_s_active(self, restos, cle):
        assert _client().post("/admin/notifications", data={"adresse": ADRESSE, **RFC}).status_code == 403

    @pytest.mark.parametrize("adresse", [
        "http://fcm.googleapis.com/x", "https://localhost/x", "https://api:8000/x", "https://exemple.fr/x",
        "https://fcm.googleapis.com.exemple.fr/x", "https://fcm.googleapis.com@exemple.fr/x",
        "https://fcm.googleapis.com:8000/x", "https://exemplepush.apple.com/x", "", "https://[x",
        "https://169.254.169.254/latest"])
    def test_une_adresse_inconnue_est_refusee(self, restos, cle, adresse):
        assert _activer(_client(), adresse).status_code == 400
        assert not appareils.lister(_id("un@test.fr"))

    def test_des_cles_illisibles_sont_refusees(self, restos, cle):
        reponse = _post(_client(), "/admin/notifications", adresse=ADRESSE, cle="AAAA", secret=RFC["secret"])
        assert reponse.status_code == 400

    @pytest.mark.parametrize("action", ["essai", "retirer"])
    def test_l_appareil_d_un_autre_etablissement_est_refuse(self, restos, cle, action):
        _activer(_client())
        sien = appareils.lister(_id("un@test.fr"))[0]["id"]
        with patch.object(httpx, "post") as envoi:
            assert _post(_client("deux@test.fr"), f"/admin/notifications/{sien}/{action}").status_code == 403
        envoi.assert_not_called()
        assert appareils.lister(_id("un@test.fr"))

    def test_un_telephone_qui_change_de_compte_quitte_l_ancien(self, restos, cle):
        _activer(_client())
        _activer(_client("deux@test.fr"))
        assert not appareils.lister(_id("un@test.fr"))
        assert len(appareils.lister(_id("deux@test.fr"))) == 1

    def test_se_deconnecter_coupe_ce_telephone_seulement(self, restos, cle):
        client = _client()
        _activer(client)
        _activer(client, ADRESSE + "2")
        _post(client, "/admin/logout", appareil=appareils.empreinte(ADRESSE))
        assert [a["adresse"] for a in appareils.lister(_id("un@test.fr"))] == [ADRESSE + "2"]

    def test_mot_de_passe_change_ou_compte_supprime_plus_aucun_appareil(self, restos, cle):
        _activer(_client())
        _activer(_client("deux@test.fr"), ADRESSE + "2")
        users.update_password(_id("un@test.fr"), "un-autre-mot-de-passe")
        users.delete_user(_id("deux@test.fr"))
        with db.get_conn() as conn:
            assert conn.execute("SELECT COUNT(*) FROM appareils").fetchone()[0] == 0

    def test_dix_appareils_au_plus_le_plus_ancien_part(self, restos):
        for i in range(12):
            appareils.enregistrer(_id("un@test.fr"), f"{ADRESSE}{i}", **RFC, nom="Android")
        restent = [a["adresse"] for a in appareils.lister(_id("un@test.fr"))]
        assert len(restent) == 10 and ADRESSE + "0" not in restent

    def test_sans_cle_la_page_et_son_lien_n_existent_pas(self, restos, monkeypatch):
        monkeypatch.delenv("PUSH_CLE_PRIVEE", raising=False)
        client = _client()
        assert client.get("/admin/notifications").status_code == 404
        assert "/admin/notifications" not in client.get("/admin/").text

    def test_le_super_admin_n_a_pas_de_notifications(self, restos, cle):
        users.create_user("chef@test.fr", MDP, users.ROLE_SUPERADMIN)
        assert _client("chef@test.fr").get("/admin/notifications").status_code == 403


class TestEnvoi:
    def test_le_chiffrement_est_celui_de_la_rfc_8291(self):
        prive = ec.derive_private_key(int.from_bytes(pousser._octets(
            "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
        chiffre = pousser.chiffrer(b"When I grow up, I want to be a watermelon", **RFC,
                                   sel=pousser._octets("DGv6ra1nlYgDCS1FRnbzlw"), ephemere=prive)
        assert pousser._b64(chiffre) == (
            "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
            "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")

    def test_la_signature_se_verifie_avec_la_cle_publique(self, cle):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

        jeton, publique = pousser._autorisation(ADRESSE).removeprefix("vapid t=").split(", k=")
        corps, signature = jeton.rsplit(".", 1)
        octets = pousser._octets(signature)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pousser._octets(publique)).verify(
            encode_dss_signature(int.from_bytes(octets[:32], "big"), int.from_bytes(octets[32:], "big")),
            corps.encode(), ec.ECDSA(hashes.SHA256()))
        demandes = json.loads(pousser._octets(corps.split(".")[1]))
        assert demandes["aud"] == "https://fcm.googleapis.com" and demandes["sub"].startswith("https://")
        assert demandes["exp"] <= time.time() + 24 * 3600     # au-delà, le service refuse

    def test_seul_l_etablissement_concerne_est_prevenu(self, restos, cle):
        _activer(_client())
        _activer(_client("deux@test.fr"), ADRESSE + "2")
        with patch.object(httpx, "post", return_value=MagicMock(status_code=201, is_success=True)) as envoi:
            assert asyncio.run(pousser.notifier(restos[0], "reservation_creee", {"reservation": RESA})) == 1
        assert [a.args[0] for a in envoi.call_args_list] == [ADRESSE]
        assert envoi.call_args.kwargs["follow_redirects"] is False

    @pytest.mark.parametrize("code", [404, 410])
    def test_un_appareil_disparu_est_retire(self, restos, cle, code):
        _activer(_client())
        with patch.object(httpx, "post", return_value=MagicMock(status_code=code, is_success=False)):
            asyncio.run(pousser.notifier(restos[0], "reservation_creee", {"reservation": RESA}))
        assert not appareils.lister(_id("un@test.fr"))

    def test_une_panne_ne_remonte_pas_et_garde_l_appareil(self, restos, cle):
        _activer(_client())
        with patch.object(httpx, "post", side_effect=httpx.ConnectError(ADRESSE)):
            assert asyncio.run(pousser.notifier(restos[0], "reservation_creee", {"reservation": RESA})) == 0
        assert appareils.lister(_id("un@test.fr"))

    def test_un_service_muet_ne_prend_pas_les_fils_de_la_base(self, restos, cle):
        for i in range(8):
            appareils.enregistrer(_id("un@test.fr"), f"{ADRESSE}{i}", **RFC, nom="Android")
        fils = []
        with patch.object(httpx, "post", side_effect=lambda *a, **k: fils.append(threading.current_thread().name)):
            asyncio.run(pousser.notifier(restos[0], "reservation_creee", {"reservation": RESA}))
        assert len(fils) == 8 and all(f.startswith("notification") for f in fils)

    def test_une_demonstration_ne_previent_personne(self, restos, cle):
        _activer(_client())
        with patch.object(httpx, "post") as envoi, patch.object(tenants, "est_demo", return_value=True):
            assert asyncio.run(pousser.notifier(restos[0], "reservation_creee", {"reservation": RESA})) == 0
        envoi.assert_not_called()

    @pytest.mark.parametrize("smtp", ["", "smtp.exemple.fr"])
    @pytest.mark.parametrize("pousse", [True, False])
    def test_e_mail_et_notification_partent_l_un_sans_l_autre(self, restos, monkeypatch, smtp, pousse):
        monkeypatch.setenv("SMTP_HOST", smtp)
        monkeypatch.setenv("SMTP_FROM", "a@exemple.fr")
        monkeypatch.setenv("PUSH_CLE_PRIVEE", pousser._b64((7).to_bytes(32, "big")) if pousse else "")
        partis = []

        async def note(quoi):
            partis.append(quoi)

        monkeypatch.setattr(pousser, "notifier", lambda *a: note("téléphone"))
        monkeypatch.setattr(notifications, "notifier", lambda *a: note("e-mail"))

        async def scenario():
            notifications.planifier(restos[0], "reservation_creee", {"reservation": RESA})
            await asyncio.gather(*taches.retenues())

        asyncio.run(scenario())
        assert sorted(partis) == sorted(["téléphone"] * pousse + ["e-mail"] * bool(smtp))


COMMANDE = {"numero": 12, "customer_name": "Durand", "customer_phone": "+33612345678", "heure": "19:30",
            "total": 2650, "notes": "sans oignon", "lignes": [{"nom": "Margherita", "quantite": 2, "note": "Durand"}]}
RAPPEL = {"subject": "Durand veut un devis", "details": "rappeler Durand", "customer_name": "Durand",
          "caller_number": "+33612345678", "numero_rappel": "+33612345678", "appel_id": 9, "phrase": "Durand"}


class TestEcranVerrouille:
    @pytest.mark.parametrize("evenement,donnees,titre,texte", [
        ("reservation_creee", {"reservation": RESA}, "Nouvelle réservation", "Samedi 2 janvier à 20 h, 4 couverts"),
        ("reservation_modifiee", {"reservation": RESA | {"time": "20:30", "party_size": 1}, "avant": RESA},
         "Réservation modifiée", "Samedi 2 janvier à 20 h 30, 1 couvert"),
        ("reservation_annulee", {"reservation": RESA}, "Réservation annulée", "Samedi 2 janvier à 20 h, 4 couverts"),
        ("commande_creee", {"commande": COMMANDE}, "Nouvelle commande n° 12", "Retrait à 19 h 30, 2 articles"),
        ("commande_annulee", {"commande": COMMANDE, "remplacee_par": 13}, "Commande n° 12 annulée", "Remplacée par la n° 13"),
        ("message_pris", RAPPEL, "Un client attend un rappel", "Son message est dans l'application"),
        ("message_vocal", RAPPEL, "Message vocal à écouter", "L'assistante était indisponible"),
        ("annonce_sans_trace", RAPPEL, "Réservation à vérifier", "Annoncée au téléphone, mais pas enregistrée"),
    ])
    def test_ni_nom_ni_numero_ni_propos_du_client(self, evenement, donnees, titre, texte):
        recu = pousser.message(evenement, 3, donnees)
        assert recu[:2] == (titre, texte) and recu[2].startswith("/admin/")
        for interdit in ("Durand", "612345678", "allergie", "oignon", "Margherita", "devis"):
            assert interdit not in " ".join(recu)


class TestFichiersDeLApplication:
    def test_le_manifeste_et_ses_icones_se_lisent_sans_session(self):
        client = TestClient(app)
        manifeste = client.get("/admin/manifest.webmanifest")
        assert manifeste.headers["content-type"] == "application/manifest+json"
        for icone in manifeste.json()["icons"]:
            image = client.get(icone["src"])
            assert image.status_code == 200
            cote = int.from_bytes(image.content[16:20], "big")
            assert icone["sizes"] == f"{cote}x{cote}"

    def test_le_service_worker_ne_garde_aucune_page(self):
        reponse = TestClient(app).get("/admin/sw.js")
        assert reponse.headers["cache-control"] == "no-cache"
        assert "caches" not in reponse.text and "/admin/" in reponse.text

    def test_sans_empreinte_valable_pas_de_lien_android(self, monkeypatch):
        monkeypatch.setenv("ANDROID_EMPREINTES", "pas-une-empreinte")
        assert TestClient(app).get("/.well-known/assetlinks.json").status_code == 404

    def test_le_lien_android_porte_le_paquet_et_l_empreinte(self, monkeypatch):
        empreinte = ":".join(["AB"] * 32)
        monkeypatch.setenv("ANDROID_EMPREINTES", empreinte.lower())
        monkeypatch.setenv("ANDROID_PAQUET", "fr.helmane.app.preprod")
        cible = TestClient(app).get("/.well-known/assetlinks.json").json()[0]["target"]
        assert cible == {"namespace": "android_app", "package_name": "fr.helmane.app.preprod",
                         "sha256_cert_fingerprints": [empreinte]}
