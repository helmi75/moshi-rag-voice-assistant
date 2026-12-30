"""Marie ou Tomás au téléphone (ASSISTANTE-220) : la voix, les consignes et la mention
d'information s'accordent, et rien ne change pour qui n'a rien choisi."""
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
    assert "aucun accent étranger" in consignes and "Débit posé.\nAprès une question" in consignes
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
