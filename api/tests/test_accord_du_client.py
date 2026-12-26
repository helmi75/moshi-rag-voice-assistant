"""Aucune table sans l'accord du client (ASSISTANTE-206).

Appel 305, le 22/12/2026 : le cerveau a vérifié le créneau puis créé la réservation dans le
même travail, avant tout récapitulatif. Le client a annulé, la voix a répondu « aucune table
n'a été réservée », et la table 113 était en base, SMS parti."""
import asyncio
import itertools
import json

import pytest

from app import accord, db, llm, reservations, tenants
from app.voice import bot, live

APPELANT = "+33639980001"
_NUMEROS = itertools.count(2060)
CINQ_A_MIDI = {"customer_name": "Durand", "date": "2030-03-05", "time": "12:00", "party_size": 5}
DEUX_A_VINGT = {"customer_name": "Wiem", "date": "2030-03-07", "time": "20:00", "party_size": 2}


def _dit(*paires):
    return [{"role": {"A": "assistant", "C": "user"}[qui], "content": quoi} for qui, quoi in paires]


APPEL_305 = _dit(
    ("C", "Imaginons, on est cinq personnes, c'est possible ?"),
    ("A", "Oui, cinq personnes, c'est possible. C'est pour quel jour ?"),
    ("C", "Là maintenant"),
    ("A", "Aujourd'hui, on réserve à partir de midi. Ça vous irait, pour cinq ?"),
    ("C", "Ouais, c'est parti"),
    ("A", "C'est au nom de Durand, comme la dernière fois ?"),
    ("C", "C'est ça, ouais"),
    ("A", "Je vérifie tout de suite pour midi."))
APPEL_308 = _dit(
    ("C", "Deux personnes"), ("A", "Très bien, deux personnes. Pour quelle date ?"),
    ("C", "Jeudi à vingt heures"), ("A", "Très bien, vingt heures. C'est à quel nom ?"),
    ("C", "Non, c'est W, I, E, M"), ("A", "W, I, E, M, c'est bien ça ?"),
    ("C", "C'est ça ouais"))
RECAP_308 = ("A", "C'est libre. Je récapitule : Wiem, jeudi sept mars à vingt heures, "
                  "pour deux personnes, c'est bien ça ?")


@pytest.fixture
def resto():
    db.init_db()
    numero = f"+3319999{next(_NUMEROS):04d}"
    return tenants.create_tenant(name="Accord", phone_number=numero, greeting="Bonjour.")


class TestLaRegle:
    def test_l_appel_305_n_avait_aucun_accord(self):
        assert not accord.donne(APPEL_305, CINQ_A_MIDI)

    def test_un_nom_epele_et_confirme_n_est_pas_un_recapitulatif(self):
        assert not accord.donne(APPEL_308, DEUX_A_VINGT)

    def test_un_recapitulatif_sans_reponse_ne_suffit_pas(self):
        assert not accord.donne(APPEL_308 + _dit(RECAP_308), DEUX_A_VINGT)

    def test_un_recapitulatif_suivi_d_un_oui_suffit(self):
        assert accord.donne(APPEL_308 + _dit(RECAP_308, ("C", "Oui")), DEUX_A_VINGT)

    def test_un_changement_apres_le_recapitulatif_en_demande_un_autre(self):
        tours = APPEL_308 + _dit(RECAP_308, ("C", "Non, plutôt vingt et une heures"))
        assert not accord.donne(tours, {**DEUX_A_VINGT, "time": "21:00"})

    def test_un_recapitulatif_coupe_par_un_oui_reste_un_recapitulatif(self):
        tours = _dit(("C", "Au nom de Wiem"), ("A", "Je récapitule : Wiem, jeudi"), ("C", "Oui."),
                     ("A", "à vingt heures, pour deux"), ("C", "ouais"),
                     ("A", "personnes, c'est bien ça ?"), ("C", "Parfait"))
        assert accord.donne(tours, DEUX_A_VINGT)

    @pytest.mark.parametrize("recap", [
        "So that's Wiem, Thursday at eight pm, for two people, is that right?",
        "Donc jeudi, vingt heures, deux personnes, au nom de Wiem ?",
        "Alors, deux couverts jeudi à 20h, je confirme ?"])
    def test_les_autres_facons_de_recapituler(self, recap):
        assert accord.donne(_dit(("A", recap), ("C", "Yes, oui")), DEUX_A_VINGT)

    def test_apres_un_refus_et_une_nouvelle_question_on_n_insiste_pas(self):
        """Un récapitulatif dit d'une façon que la règle ne reconnaît pas ne doit pas faire
        tourner le client en rond."""
        # json.dumps échappe les accents, comme Pipecat peut le faire.
        refus = {"role": "tool", "content": json.dumps({"error": accord.refus(DEUX_A_VINGT)})}
        debut = [*APPEL_308, refus]
        assert not accord.donne(debut, DEUX_A_VINGT)
        assert not accord.donne(debut + _dit(("C", "euh")), DEUX_A_VINGT)
        # « Je vérifie » n'est pas une question : « d'accord » n'y répond pas.
        assert not accord.donne(debut + _dit(("A", "tout de suite."), ("C", "D'accord")), DEUX_A_VINGT)
        fin = debut + _dit(("A", "On part là-dessus ?"), ("C", "Oui"))
        assert accord.donne(fin, DEUX_A_VINGT)
        assert not accord.donne(fin, {**DEUX_A_VINGT, "time": "21:00"})   # une autre demande

    @pytest.mark.parametrize("oui", ["Oui.", "ok", "Ouais, c'est parti"])
    def test_des_questions_separees_ne_valent_pas_un_recapitulatif(self, oui):
        tours = _dit(("A", "On réserve à partir de midi, pour cinq ?"), ("C", oui),
                     ("A", "C'est au nom de Durand ?"), ("C", oui))
        assert not accord.donne(tours, CINQ_A_MIDI)

    def test_un_recapitulatif_coupe_par_une_phrase_du_client(self):
        tours = _dit(("A", "Je récapitule : Wiem, jeudi vingt heures,"), ("C", "Oui, c'est ça."),
                     ("A", "pour deux personnes, c'est bien ça ?"), ("C", "Oui."))
        assert accord.donne(tours, DEUX_A_VINGT)

    def test_une_correction_confirmee_ne_fait_pas_tout_redire(self):
        quatre = ("A", "Je récapitule : Wiem, jeudi, vingt heures, quatre personnes, c'est bien ça ?")
        tours = _dit(quatre, ("C", "Non, on sera deux"),
                     ("A", "Très bien, deux personnes au lieu de quatre, c'est bien ça ?"), ("C", "Oui."))
        assert accord.donne(tours, DEUX_A_VINGT)
        assert not accord.donne(tours[:2], DEUX_A_VINGT)

    def test_la_question_courte_que_le_prompt_recommande(self):
        assert accord.donne(_dit(("A", "Jeudi, toujours vingt heures pour deux ?"), ("C", "Oui")),
                            DEUX_A_VINGT)

    def test_un_autre_jour_que_celui_du_recapitulatif_est_refuse(self):
        tours = _dit(RECAP_308, ("C", "Non, plutôt vendredi"))
        vendredi = {**DEUX_A_VINGT, "date": "2030-03-08"}
        assert not accord.donne(tours, vendredi)
        assert accord.donne(tours + _dit(("A", "Vendredi, c'est bien ça ?"), ("C", "Oui")), vendredi)


class TestLeServeur:
    def _creer(self, resto, tours):
        return json.loads(asyncio.run(llm.run_tool(
            resto, "create_reservation", dict(CINQ_A_MIDI), APPELANT, echanges=tours)))

    def test_il_refuse_et_n_ecrit_rien(self, resto):
        assert self._creer(resto, APPEL_305)["error"] == accord.refus(CINQ_A_MIDI)
        assert reservations.list_reservations(resto.id) == []

    def test_il_enregistre_apres_l_accord(self, resto):
        tours = APPEL_305 + _dit(("A", "Je récapitule : Durand, mardi à midi, cinq personnes, "
                                       "c'est bien ça ?"), ("C", "Oui"))
        assert self._creer(resto, tours)["status"] == "confirmed"

    def test_sans_echange_lisible_rien_n_est_verifie(self, resto):
        assert self._creer(resto, None)["status"] == "confirmed"


class TestLesDeuxMoteurs:
    def test_gpt_live_transmet_l_echange_et_ses_refus(self, resto):
        appel = live.Appel.__new__(live.Appel)
        appel.fragments, appel.tenant, appel.caller_number, appel.call_id = [], resto, APPELANT, None
        appel.outils_appeles, appel.reservations, appel._refus_d_accord = [], [], None
        appel.call_sid, appel._annulations = "CA-accord", []

        def entendre(tours):
            for t in tours:
                n = len(appel.fragments) * 2000
                appel.fragments.append({"role": t["role"], "texte": t["content"], "debut": n, "fin": n + 1000})

        async def creer():
            return json.loads(await appel._executer_jusqu_au_bout(
                "create_reservation", dict(CINQ_A_MIDI), "cinq à midi"))

        entendre(APPEL_305)
        assert asyncio.run(creer())["error"] == accord.refus(CINQ_A_MIDI)
        assert asyncio.run(creer())["error"] == accord.refus(CINQ_A_MIDI)      # sans nouvel échange, encore non
        assert reservations.list_reservations(resto.id) == []
        entendre(_dit(("A", "On part là-dessus ?"), ("C", "Oui")))
        assert asyncio.run(creer())["status"] == "confirmed"

    def test_le_pipeline_transmet_les_roles_et_les_refus(self):
        class Contexte:
            def get_messages(self):
                return [{"role": "system", "content": "Ouvert à midi"}, *APPEL_308,
                        {"role": "tool", "content": "{}"},
                        {"role": "user", "content": [{"type": "text", "text": "Oui"}]}]
        tours = bot.echanges_de_la_conversation(Contexte())
        assert [t["role"] for t in tours[-3:]] == ["user", "tool", "user"]
        assert tours[-1]["content"] == "Oui" and tours[0] == APPEL_308[0]
        assert bot.echanges_de_la_conversation(None) is None


    def test_la_reprise_d_une_annonce_pose_la_question_au_lieu_de_perdre_la_table(self, resto):
        """La voix annonce seule « c'est enregistré », sans récapitulatif reconnu : le serveur
        refuse la table, mais ne dit pas au client de rappeler. Il lui pose la question."""
        appel = live.Appel(None, None, "MZ", "CA-reprise", resto, APPELANT, None, "PROMPT")
        dits = []

        async def dire(texte):
            dits.append(texte)

        async def raisonner(durees=None):
            await appel._executer("create_reservation", dict(CINQ_A_MIDI), "cinq à midi")
            return "peu importe"

        appel._dire, appel._raisonner = dire, raisonner
        appel.fragments = [{"role": "user", "texte": "cinq à midi", "debut": 0, "fin": 900}]
        asyncio.run(appel._enregistrer_apres_reprise({}))
        assert dits == ["Je récapitule : Durand, mardi 5 mars, midi, 5 personnes, c'est bien ça ?"]
        assert reservations.list_reservations(resto.id) == []


class TestMoinsDeRelances:
    """Appels 305 à 308 : « Autre chose ? » 2,5 fois par appel, quatre relances pendant que
    le client cherchait un nom."""

    def test_autre_chose_seulement_apres_une_reservation_ou_un_message(self, resto):
        prompt = llm.build_system_prompt(resto)
        assert "Une fois la demande réglée, demande « Autre chose ? »" not in prompt
        assert "jamais après un renseignement" in " ".join(prompt.split())

    def test_la_voix_se_tait_pendant_une_hesitation(self):
        consignes = " ".join(live._CONSIGNES_VOIX.split())
        assert "il n'a pas fini" in consignes and "prenez votre temps" in consignes
        assert "autour de lui" in consignes
