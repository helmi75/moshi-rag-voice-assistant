"""Marie ou Tomás au téléphone (ASSISTANTE-220) : la voix, les consignes et la mention
d'information s'accordent, et rien ne change pour qui n'a rien choisi."""
import asyncio
from dataclasses import replace
from pathlib import Path

import pytest

from app import llm, rappel, rgpd, tenants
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
    assert "cubain" not in consignes.lower() and consignes.startswith("PROMPT")


def test_tomas_a_sa_voix_et_n_est_pas_prie_de_parler_comme_une_parisienne(tomas):
    assert _voix(tomas) == {"id": personnages.TOMAS.voix_id}
    consignes = live.configuration(tomas, "PROMPT")["instructions"]
    assert "accent cubain très, très fort" in consignes and "masculin" in consignes
    assert "Parisienne" not in consignes and "aucun accent étranger" not in consignes
    # Les règles de conduite restent celles de tout le monde.
    assert "DÉLÈGUE" in consignes and "Après une question, tais-toi" in consignes


@pytest.mark.parametrize("cle", [None, *(p.cle for p in personnages.CATALOGUE)])
def test_aucun_repere_de_gabarit_ne_part_au_modele(tenant, cle):
    assert "<<" not in live.configuration(replace(tenant, personnage=cle), "PROMPT")["instructions"]


CUBAINS = [p for p in personnages.CATALOGUE if p is not personnages.MARIE]


@pytest.mark.parametrize("qui", CUBAINS, ids=lambda p: p.cle)
def test_la_description_de_la_voix_ouvre_les_consignes_et_l_accent_les_ferme(tenant, qui):
    """Le 30/12/2026, Tomás n'avait au téléphone ni la hauteur ni l'accent de la page d'écoute :
    sa description manquait, et l'accent se perdait au milieu des règles."""
    avec_commandes = replace(tenant, personnage=qui.cle, commandes_actives=True)
    for etablissement in (replace(tenant, personnage=qui.cle), avec_commandes):
        session = live.configuration(etablissement, llm.build_system_prompt(etablissement))
        consignes = session["instructions"]
        assert session["audio"]["output"]["voice"] == {"id": qui.voix_id}
        assert consignes.startswith(qui.ouverture) and "Voice: Accent: extremely strong" in qui.ouverture
        assert consignes.endswith(qui.rappel) and "sans accent est une ERREUR" in qui.rappel
        assert "Tu es l'assistant téléphonique" in consignes and "l'assistante téléphonique" not in consignes


def test_chaque_personnage_a_sa_voix_sa_cle_et_son_extrait():
    for champ in ("cle", "nom", "extrait", "voix_id", "ouverture"):
        assert len({getattr(p, champ) for p in personnages.CATALOGUE}) == 7, champ
    statiques = Path(live.__file__).parents[1] / "admin" / "static"
    assert all((statiques / p.extrait).stat().st_size > 10_000 for p in personnages.CATALOGUE)


def test_une_valeur_disparue_du_catalogue_rend_marie(tenant):
    assert personnages.de(replace(tenant, personnage="ancien")) is personnages.MARIE
    assert personnages.de(None) is personnages.MARIE


@pytest.mark.parametrize("enregistre", ["0", "1"])
def test_tomas_se_presente_au_masculin_et_informe_autant(tomas, monkeypatch, enregistre):
    monkeypatch.setenv("ENREGISTREMENT_APPELS", enregistre)
    dit = live.accueil(tomas)
    assert "assistant vocal" in dit and "assistante" not in dit
    assert dit == "¡Hola, buenas! " + rgpd.accueil(tomas).replace("l'assistante vocale", "l'assistant vocal")


@pytest.mark.parametrize("accueil", ["Holà, Le Test.", "¡Hola! Le Test.", "Hola buenas, Le Test.", "Le Test.",
                                     "Hola, buenas noches, Le Test.", "¡Hola, buenas tardes! Le Test."])
def test_une_voix_cubaine_ouvre_en_espagnol_une_seule_fois(tomas, accueil):
    """Les premiers mots posent l'accent : « Bonjour » d'abord, et la voix parle comme un Français."""
    dit = live.accueil(replace(tomas, greeting=accueil))
    assert dit.startswith("¡Hola, buenas! Le Test. ") and dit.lower().count("hol") == 1


def test_marie_ne_dit_pas_hola(tenant):
    assert live.accueil(tenant) == rgpd.accueil(tenant)


def test_un_restaurant_qui_s_appelle_holanda_garde_son_nom(tomas):
    assert "Holanda" in live.accueil(replace(tomas, greeting="Holanda, bonjour."))
    assert "Hola Tapas" in live.accueil(replace(tomas, greeting="Hola Tapas, bonjour."))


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
