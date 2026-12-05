"""Moins de récapitulatifs, plus naturels (ASSISTANTE-203).

L'assistante reprenait toute la réservation à chaque information reçue. La règle voulue :
elle collecte sans récapituler, accuse réception en reprenant la seule information reçue,
et fait deux récapitulatifs complets au plus — la question avant create_reservation, la
confirmation après son retour. Ce que ces tests tiennent, c'est la consigne écrite, dans
les deux moteurs ; ce que le modèle en fait se mesure au banc (`scripts/banc_recapitulatifs.py`).
"""
from app import llm
from app.voice import live

from test_system_prompt import _tenant


def _prompt() -> str:
    return llm.build_system_prompt(_tenant())


def _section(prompt: str, titre: str) -> str:
    debut = prompt.index(titre)
    fin = prompt.find("\n# ", debut + len(titre))
    return prompt[debut:fin if fin > 0 else None]


class TestLePipeline:
    def test_la_collecte_se_fait_sans_recapituler(self):
        reservation = _section(_prompt(), "# Réservation — dans l'ordre")
        assert "une par une, SANS récapituler" in reservation

    def test_l_accuse_de_reception_ne_reprend_que_l_information_recue(self):
        style = _section(_prompt(), "# Style oral")
        assert "QUE ce qu'il vient de dire" in style
        assert "« Très bien, Robert. »" in style
        assert "répète-le seul" in style
        # Banc du 05/12/2026 : « À quel nom… pour samedi, vingt heures, quatre personnes ? »
        assert "une question ne reprend rien" in style
        # L'ancienne règle autorisait un récapitulatif « final » sans dire lequel.
        assert "sauf pour le récapitulatif final" not in style

    def test_deux_recapitulatifs_complets_la_question_puis_la_confirmation(self):
        reservation = _section(_prompt(), "# Réservation — dans l'ordre")
        question = reservation.index("Récapitule TOUT sous forme de QUESTION")
        outil = reservation.index("tu DOIS appeler create_reservation")
        confirmation = reservation.index("« C'est enregistré :")
        assert question < outil < confirmation
        assert "APRÈS son retour seulement" in reservation

    def test_la_disponibilite_s_annonce_sans_recapituler(self):
        """Banc du 05/12/2026 : sept appels sur dix à trois récapitulatifs, le troisième
        étant « C'est disponible pour quatre personnes, samedi… »."""
        reservation = _section(_prompt(), "# Réservation — dans l'ordre")
        assert "« C'est libre. », sans rien répéter" in reservation

    def test_la_correction_du_nom_est_inchangee(self):
        """Hors du périmètre du ticket : la règle 2 et le filet de voice/bot.py restent."""
        reservation = _section(_prompt(), "# Réservation — dans l'ordre")
        assert "2. Le NOM : demande-le une seule fois." in reservation
        assert "relis-le lettre par" in reservation
        assert "N'ÉPELLE JAMAIS un nom qu'on ne t'a pas épelé." in reservation


class TestGPTLive:
    def test_la_voix_recoit_la_regle_des_deux_recapitulatifs(self):
        assert "deux complets au plus" in live._CONSIGNES_VOIX
        assert "« Très bien, Robert. »" in live._CONSIGNES_VOIX

    def test_le_cerveau_rend_la_confirmation_complete_apres_l_outil_seulement(self):
        """Cohérent avec ASSISTANTE-193 : « C'est enregistré » n'est dit qu'au retour de
        l'outil — c'est le cerveau qui le rend, après avoir créé la table."""
        consignes = live._CONSIGNES_ARRIERE
        assert "Une réservation créée se rend en confirmation complète" in consignes
        assert "Une vérification de\ncréneau ne récapitule rien" in consignes
        # La voix n'annonce toujours rien avant le retour de la délégation.
        assert "ni « c'est enregistré »" in live._CONSIGNES_VOIX
