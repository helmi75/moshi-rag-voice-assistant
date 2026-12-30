"""Config voix admin : aperçu greeting, statut, choix de la voix."""
import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import tenants, users
from app.main import app
from app.voice import greeting as greeting_mod
from app.voice import personnages, voices


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def resto(tmp_path, monkeypatch):
    monkeypatch.setenv("GREETING_CACHE_DIR", str(tmp_path / "greet"))
    tenant = tenants.create_tenant("Voix Test", f"+3362{id(object()) % 10_000_000:07d}")
    yield tenant
    tenants.delete_tenant(tenant.id)


def _login(client, email="admin@test.local", mot_de_passe="test-admin-pass"):
    resp = client.post("/admin/login",
                       data={"email": email, "password": mot_de_passe},
                       follow_redirects=False)
    assert resp.status_code == 303
    return client


def _csrf(client) -> str:
    client.get("/admin/")
    import base64, json

    raw = client.cookies.get("session").split(".")[0]
    raw += "=" * (-len(raw) % 4)
    return json.loads(base64.b64decode(raw))["csrf"]


def _wav_bytes(rate=44100, channels=2, seconds=0.2) -> bytes:
    n = int(rate * seconds)
    samples = (np.sin(np.linspace(0, 50, n * channels)) * 20000).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


class TestVoiceSettings:
    def test_page_renders(self, client, resto):
        _login(client)
        resp = client.get(f"/admin/tenants/{resto.id}/voice")
        assert resp.status_code == 200

    def test_greeting_wav_404_when_not_rendered(self, client, resto):
        _login(client)
        assert client.get(f"/admin/tenants/{resto.id}/greeting.wav").status_code == 404

    def test_greeting_wav_served_from_cache(self, client, resto, tmp_path):
        # Simule un WAV déjà rendu dans le cache.
        path = greeting_mod._cache_path(resto)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(b"\x00\x00" * 800)
        _login(client)
        resp = client.get(f"/admin/tenants/{resto.id}/greeting.wav")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("audio/wav")

    def test_l_apercu_suit_la_voix_et_dit_le_texte_prononce(self, client, resto, monkeypatch):
        """SCRUM-106 : à adresse fixe, le navigateur rejouait sa copie — l'ancienne voix
        et l'ancien texte. L'adresse porte désormais l'empreinte du rendu."""
        from app import rgpd

        monkeypatch.setenv("MISTRAL_API_KEY", "cle-de-test")

        def rendre(tenant):
            chemin = greeting_mod._cache_path(tenant)
            chemin.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(chemin), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(8000)
                w.writeframes(b"\x00\x00" * 800)
            return chemin

        _login(client)
        premier = rendre(resto)
        page = client.get(f"/admin/tenants/{resto.id}/greeting/status").text
        assert f"greeting.wav?v={premier.stem}" in page
        assert rgpd.accueil(resto) in page.replace("&#39;", "'")
        tenants.update_tenant(resto.id, voice="voxtral/fr_marie_happy")
        second = rendre(tenants.get_by_id(resto.id))
        assert second.stem != premier.stem
        assert f"greeting.wav?v={second.stem}" in client.get(
            f"/admin/tenants/{resto.id}/greeting/status").text
        assert client.get(f"/admin/tenants/{resto.id}/greeting.wav").headers[
            "cache-control"] == "no-cache"

    def test_greeting_status_fragment(self, client, resto):
        _login(client)
        resp = client.get(f"/admin/tenants/{resto.id}/greeting/status")
        assert resp.status_code == 200
        assert "Rendu de la voix en cours" in resp.text


class TestChoixDeVoix:
    """Le sélecteur de voix : ce qu'il propose, ce qu'il accepte d'enregistrer, et
    surtout ce qu'il refuse — une voix hors catalogue serait servie sans erreur par la
    voix par défaut, sans que rien ne le signale."""

    @pytest.fixture(autouse=True)
    def _mistral(self, monkeypatch):
        """Les voix se choisissent chez Mistral : il faut la clé. Le re-rendu de
        l'accueil est neutralisé — pas d'appel réseau dans les tests."""
        from unittest.mock import AsyncMock

        monkeypatch.setenv("MISTRAL_API_KEY", "cle-de-test")
        monkeypatch.setattr(greeting_mod, "ensure_greeting_wav", AsyncMock())

    def _autre_voix(self):
        return next(v for v in voices.catalogue() if v.id != voices.VOIX_PAR_DEFAUT)

    def _poster(self, client, tenant_id, **champs):
        return client.post(
            f"/admin/tenants/{tenant_id}/voice",
            data=champs,
            headers={"X-CSRF-Token": _csrf(client)},
            follow_redirects=False,
        )

    def test_le_selecteur_liste_le_catalogue(self, client, resto):
        _login(client)
        page = client.get(f"/admin/tenants/{resto.id}/voice")
        for voice in voices.catalogue():
            assert voice.label in page.text
        # Un restaurateur doit lire un nom, jamais un chemin de fichier.
        assert "unmute-prod-website" not in page.text and ".wav" not in page.text.replace(
            "/extrait.wav", "")

    def test_enregistre_une_voix_du_catalogue(self, client, resto):
        _login(client)
        autre = self._autre_voix()
        assert self._poster(client, resto.id, voice=autre.id).status_code == 303
        assert tenants.get_by_id(resto.id).voice == autre.id

    def test_refuse_une_voix_hors_catalogue(self, client, resto):
        _login(client)
        autre = self._autre_voix()
        self._poster(client, resto.id, voice=autre.id)
        self._poster(client, resto.id, voice="dossier-bidon/inconnue.wav")
        assert tenants.get_by_id(resto.id).voice == autre.id, (
            "une valeur forgée ne doit pas remplacer un réglage valide"
        )

    def test_changer_la_voix_ne_touche_pas_a_l_accueil(self, client, resto):
        _login(client)
        self._poster(client, resto.id, greeting="Bonjour, ici Le Test.")
        self._poster(client, resto.id, voice=self._autre_voix().id)
        assert tenants.get_by_id(resto.id).greeting == "Bonjour, ici Le Test."

    def test_changer_l_accueil_ne_reinitialise_pas_la_voix(self, client, resto):
        _login(client)
        autre = self._autre_voix()
        self._poster(client, resto.id, voice=autre.id)
        self._poster(client, resto.id, greeting="Nouvel accueil.")
        assert tenants.get_by_id(resto.id).voice == autre.id

    def test_la_voix_choisie_invalide_l_accueil_deja_rendu(self, client, resto):
        """Sans ça, l'établissement entendrait l'ancienne voix au décroché et la
        nouvelle dès la première réponse."""
        _login(client)
        avant = greeting_mod._cache_path(resto)
        self._poster(client, resto.id, voice=self._autre_voix().id)
        apres = greeting_mod._cache_path(tenants.get_by_id(resto.id))
        assert avant != apres


class TestUnEtablissementSurLaVoixAVoix:
    """ASSISTANTE-133 : le client n'entend ni les voix du catalogue ni l'aperçu pré-rendu.
    La page ne les propose donc pas, et ne nomme pas le moteur au restaurateur. Elle propose
    Marie ou Tomás (ASSISTANTE-220)."""

    @pytest.fixture()
    def en_direct(self, resto, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-jamais-utilisee")
        tenants.update_tenant(resto.id, moteur_voix="gpt_live")
        return tenants.get_by_id(resto.id)

    def _choisir(self, client, tenant_id, personnage):
        return client.post(f"/admin/tenants/{tenant_id}/voice", data={"personnage": personnage},
                           headers={"X-CSRF-Token": _csrf(client)}, follow_redirects=False)

    def test_la_page_propose_marie_ou_tomas_sans_le_catalogue_ni_l_apercu(self, client, en_direct):
        page = _login(client).get(f"/admin/tenants/{en_direct.id}/voice").text.replace("&#39;", "'")
        assert 'value="marie" checked' in page and 'value="tomas"' in page
        for extrait in [p.extrait for p in personnages.CATALOGUE]:
            assert client.get(f"/admin/static/{extrait}").status_code == 200, extrait
            assert extrait in page
        assert 'name="voice"' not in page and "extrait.wav" not in page
        assert "greeting.wav" not in page and "Rendu de la voix en cours" not in page
        assert "Musique d'attente" not in page
        assert "GPT" not in page and "OpenAI" not in page
        # L'accueil reste modifiable : c'est le texte qu'elle dit au décroché.
        assert 'name="greeting"' in page and "Texte prononcé au décroché" in page

    def test_le_fragment_d_etat_ne_fait_pas_ecouter_l_apercu(self, client, en_direct):
        fragment = _login(client).get(f"/admin/tenants/{en_direct.id}/greeting/status").text
        assert "<audio" not in fragment and "hx-get" not in fragment

    def test_un_formulaire_bricole_ne_change_pas_la_voix(self, client, en_direct, monkeypatch):
        monkeypatch.setenv("MISTRAL_API_KEY", "cle-de-test")
        autre = next(v for v in voices.voix_voxtral() if v.id != voices.resolve(en_direct))
        _login(client)
        resp = client.post(f"/admin/tenants/{en_direct.id}/voice", data={"voice": autre.id},
                           headers={"X-CSRF-Token": _csrf(client)}, follow_redirects=False)
        assert resp.status_code == 303
        assert tenants.get_by_id(en_direct.id).voice == en_direct.voice

    def test_sans_cle_la_chaine_classique_sert_et_la_page_redevient_la_sienne(self, client, en_direct, monkeypatch):
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        page = _login(client).get(f"/admin/tenants/{en_direct.id}/voice").text
        assert 'name="voice"' in page and 'name="personnage"' not in page

    def test_un_etablissement_sur_la_chaine_classique_garde_son_choix(self, client, resto):
        page = _login(client).get(f"/admin/tenants/{resto.id}/voice").text
        assert 'name="voice"' in page and 'name="personnage"' not in page

    def test_le_restaurateur_choisit_tomas_puis_revient_a_marie(self, client, en_direct):
        users.create_user("patron-voix@test.local", "mot-de-passe-long", users.ROLE_RESTAURATEUR, en_direct.id)
        _login(client, "patron-voix@test.local", "mot-de-passe-long")
        assert self._choisir(client, en_direct.id, "tomas").status_code == 303
        choisi = tenants.get_by_id(en_direct.id)
        assert choisi.personnage == "tomas" and choisi.greeting == en_direct.greeting
        page = client.get(f"/admin/tenants/{en_direct.id}/voice").text.replace("&#39;", "'")
        assert 'value="tomas" checked' in page
        assert "Je suis l'assistant vocal" in page, "le texte affiché est celui que Tomás prononce"
        assert "GPT" not in page and "OpenAI" not in page
        self._choisir(client, en_direct.id, "marie")
        assert tenants.get_by_id(en_direct.id).personnage == "marie"

    def test_un_restaurateur_ne_choisit_pas_la_voix_d_un_autre(self, client, en_direct):
        autre = tenants.create_tenant("Voisin", f"+3364{id(object()) % 10_000_000:07d}")
        users.create_user("voisin-voix@test.local", "mot-de-passe-long", users.ROLE_RESTAURATEUR, autre.id)
        _login(client, "voisin-voix@test.local", "mot-de-passe-long")
        assert self._choisir(client, en_direct.id, "tomas").status_code == 403
        assert tenants.get_by_id(en_direct.id).personnage is None

    def test_un_personnage_inconnu_ne_change_rien(self, client, en_direct):
        _login(client)
        self._choisir(client, en_direct.id, "tomas")
        self._choisir(client, en_direct.id, "voice_forgee")
        assert tenants.get_by_id(en_direct.id).personnage == "tomas"

    def test_enregistrer_l_accueil_garde_tomas(self, client, en_direct):
        _login(client)
        self._choisir(client, en_direct.id, "tomas")
        client.post(f"/admin/tenants/{en_direct.id}/voice", data={"greeting": "Bonjour, c'est Marie."},
                    headers={"X-CSRF-Token": _csrf(client)})
        assert tenants.get_by_id(en_direct.id).personnage == "tomas"
        assert "Prénom à vérifier" in client.get(f"/admin/tenants/{en_direct.id}/voice").text

    @pytest.mark.parametrize("graphie", ["Tomás", "Tomas", "Thomas"])
    def test_marie_qui_dit_s_appeler_tomas_est_signalee(self, client, en_direct, graphie):
        tenants.update_tenant(en_direct.id, greeting=f"Bonjour, c'est {graphie}.")
        assert "Prénom à vérifier" in _login(client).get(f"/admin/tenants/{en_direct.id}/voice").text


class TestMusiqueDAttenteRetiree:
    def test_les_routes_d_envoi_n_existent_plus(self, client, resto):
        """Retrait de Moshi (ASSISTANTE-103) : plus de GPU à réveiller, donc plus de musique."""
        _login(client)
        token = _csrf(client)
        for chemin in ("hold-music", "hold-music/delete"):
            resp = client.post(f"/admin/tenants/{resto.id}/{chemin}",
                               headers={"X-CSRF-Token": token}, follow_redirects=False)
            assert resp.status_code in (404, 405)
        assert "Musique d'attente" not in client.get(f"/admin/tenants/{resto.id}/voice").text
