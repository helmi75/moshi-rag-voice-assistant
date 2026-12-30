"""Marie ou Tomás au téléphone (ASSISTANTE-220) : la voix, les consignes et la mention
d'information s'accordent, et rien ne change pour qui n'a rien choisi."""
import asyncio
from dataclasses import replace

import pytest

from app import rappel, rgpd, tenants
from app.voice import greeting, live, personnages


@pytest.fixture()
def tenant():
    return tenants.Tenant(id=1, name="Le Test", business_type="restaurant", phone_number="+33900000001",
                          language="fr-FR", greeting="Bonjour, Le Test.", knowledge_base="")


@pytest.fixture()
def tomas(tenant):
    return replace(tenant, personnage="tomas")


def _voix(tenant):
    return live.configuration(tenant, "PROMPT")["audio"]["output"]["voice"]


def test_sans_choix_marie_garde_sa_voix_et_ses_consignes(tenant, monkeypatch):
    monkeypatch.setenv("GPT_LIVE_VOIX", "brise")
    assert _voix(tenant) == "brise" and _voix(replace(tenant, personnage="marie")) == "brise"
    consignes = live.configuration(tenant, "PROMPT")["instructions"]
    # Mot pour mot ce que Marie recevait avant qu'on puisse choisir.
    assert ("dis-le MOT POUR MOT, puis écoute.\nTu parles un français de France, standard et naturel, comme "
            "une Parisienne dont c'est la\nlangue maternelle : aucun accent étranger, aucune intonation "
            "anglophone. Débit posé.\nAprès une question, tais-toi") in consignes
    assert ("dès sa première phrase, avec l'accent d'une personne dont c'est la langue\nmaternelle, et "
            "garde-la jusqu'à la fin") in consignes
    assert "cubain" not in consignes.lower()


def test_tomas_a_sa_voix_et_n_est_pas_prie_de_parler_comme_une_parisienne(tomas):
    assert _voix(tomas) == {"id": personnages.TOMAS.voix_id}
    consignes = live.configuration(tomas, "PROMPT")["instructions"]
    assert "accent cubain très, très fort" in consignes and "masculin" in consignes
    assert "Parisienne" not in consignes and "aucun accent étranger" not in consignes
    # Les règles de conduite restent celles de tout le monde.
    assert "DÉLÈGUE" in consignes and "Après une question, tais-toi" in consignes


@pytest.mark.parametrize("cle", [None, "marie", "tomas"])
def test_aucun_repere_de_gabarit_ne_part_au_modele(tenant, cle):
    assert "<<" not in live.configuration(replace(tenant, personnage=cle), "PROMPT")["instructions"]


def test_une_valeur_disparue_du_catalogue_rend_marie(tenant):
    assert personnages.de(replace(tenant, personnage="ancien")) is personnages.MARIE
    assert personnages.de(None) is personnages.MARIE


@pytest.mark.parametrize("enregistre", ["0", "1"])
def test_tomas_se_presente_au_masculin_et_informe_autant(tomas, monkeypatch, enregistre):
    monkeypatch.setenv("ENREGISTREMENT_APPELS", enregistre)
    dit = live.accueil(tomas)
    assert "assistant vocal" in dit and "assistante" not in dit
    assert dit == rgpd.accueil(tomas).replace("l'assistante vocale", "l'assistant vocal")


def test_la_voix_de_secours_reste_au_feminin(tomas):
    """La chaîne classique répond avec une voix Mistral de femme : l'accueil qu'elle rend ne
    doit pas dire « l'assistant vocal »."""
    assert "assistante vocale" in greeting._texte(tomas)


def test_le_rappel_du_site_reste_marie(tomas):
    """« Bonjour, c'est Marie » dit par une voix d'homme : jamais."""
    assert personnages.de(rappel.pour_la_demonstration(tomas)) is personnages.MARIE


def test_la_voix_de_tomas_refusee_partout_ne_prive_pas_marie_de_la_sienne(tenant, tomas):
    """Deux refus chez deux établissements valent un défaut commun… sauf quand c'est la voix de
    Tomás qu'OpenAI refuse : ceux qui ont Marie n'y sont pour rien."""
    live.reinitialiser()
    try:
        for identifiant in (1, 2):
            live.mettre_a_l_ecart("session refusée (voice)", identifiant, voix_creee=True)
        assert live.a_l_ecart(tomas) and live.a_l_ecart() is None
        live.mettre_a_l_ecart("session refusée (x)", 3)
        assert live.a_l_ecart() is None, "un refus de Marie seul ne s'ajoute pas à ceux de Tomás"
        live.mettre_a_l_ecart("session refusée (voice)", 1, voix_creee=True)
        assert live.a_l_ecart() is None, "ni l'inverse"
        live.mettre_a_l_ecart("session refusée (x)", 4)
        assert live.a_l_ecart(), "deux refus de Marie : le défaut est commun, comme avant"
    finally:
        live.reinitialiser()


@pytest.mark.parametrize("cle, creee", [(None, False), ("tomas", True)])
def test_un_refus_a_l_ouverture_dit_si_la_voix_etait_la_notre(tenant, monkeypatch, cle, creee):
    class Refus:
        async def send(self, _): pass
        async def close(self): pass
        async def recv(self): return '{"type": "error", "error": {"code": "voice_denied"}}'

    async def connecter():
        return Refus()

    vus = []
    monkeypatch.setattr(live, "_connecter", connecter)
    monkeypatch.setattr(live, "mettre_a_l_ecart", lambda *a, voix_creee=False: vus.append(voix_creee))
    assert asyncio.run(live.ouvrir(replace(tenant, personnage=cle), "PROMPT")) is None
    assert vus == [creee]
