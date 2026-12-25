"""Marie parle aussi espagnol et italien, sur GPT-Live (ASSISTANTE-215).

Constaté le 25/12/2026 avant ce lot : « una mesa para cuatro personas a las ocho » était
refusé, le serveur ne reconnaissant ni le nombre ni l'heure ; et une date notée le mauvais
jour passait, « sábado » n'étant pas un jour pour lui."""
import asyncio
import itertools
import json

import pytest

from app import accord, db, dits, langues, llm, reservations, tenants
from app.voice import bot, live

_NUMEROS = itertools.count(3150)
# Le 9 mars 2030 est un samedi.
GARCIA = {"customer_name": "García", "date": "2030-03-09", "time": "20:00", "party_size": 4}
ROSSI = {**GARCIA, "customer_name": "Rossi"}


def _dit(*paires):
    return [{"role": {"A": "assistant", "C": "user"}[qui], "content": quoi} for qui, quoi in paires]


ESPAGNOL = _dit(
    ("A", "Bonjour, Le Bouchon Doré. Je suis Marie, l'assistante vocale du restaurant."),
    ("C", "Buenas tardes, quisiera reservar una mesa para cuatro personas, el sábado a las ocho de la tarde."),
    ("A", "¿A qué nombre, por favor?"), ("C", "A nombre de García."),
    ("A", "Está libre. Confirmo: García, el sábado nueve de marzo, a las ocho de la tarde, cuatro personas. ¿Es correcto?"),
    ("C", "Sí."))
ITALIEN = _dit(
    ("A", "Bonjour, Le Bouchon Doré. Je suis Marie, l'assistante vocale du restaurant."),
    ("C", "Buonasera, vorrei prenotare un tavolo per quattro persone, sabato alle otto di sera."),
    ("A", "A che nome, per favore?"), ("C", "A nome Rossi."),
    ("A", "È libero. Riepilogo: Rossi, sabato nove marzo alle otto di sera, quattro persone. È corretto?"),
    ("C", "Sì."))


class TestCeQuiEstDit:
    @pytest.mark.parametrize("phrase, heure", [
        ("a las ocho de la tarde", "20:00"), ("a las ocho y media de la noche", "20:30"),
        ("sobre las nueve menos cuarto, gracias", "20:45"), ("a las siete y cuarto, gracias", "19:15"),
        ("a las siete y treinta y cinco, gracias", "19:35"), ("a las veinte treinta, gracias", "20:30"),
        ("a las ocho y cinco, gracias", "20:05"), ("a la una y media, gracias", "13:30"),
        ("al mediodía", "12:00"), ("a las 20:30, gracias", "20:30"),
        ("alle otto di sera", "20:00"), ("alle otto e mezza", "20:30"),
        ("alle nove meno un quarto", "20:45"), ("alle sette e un quarto", "19:15"),
        ("alle sette e trentacinque", "19:35"), ("alle venti e trenta", "20:30"),
        ("alle 20.30, grazie", "20:30"), ("alle ore venti", "20:00"),
        ("all'una e mezza, grazie", "13:30"), ("a mezzogiorno", "12:00"),
        ("sabato, le venti e trenta, quattro persone", "20:30")])
    def test_une_heure(self, phrase, heure):
        h, m = map(int, heure.split(":"))
        assert h * 60 + m in dits.heures(phrase), dits.heures(phrase)
        assert not llm._non_dit({"time": heure, "party_size": None}, phrase)

    @pytest.mark.parametrize("phrase, centimes", [
        ("veintitrés euros", 2300), ("son veintinueve euros con cincuenta", 2950),
        ("treinta y un euros", 3100), ("ventitré euro, grazie", 2300),
        ("ventinove euro e cinquanta", 2950), ("trentuno euro", 3100),
        ("ciento veintiún euros", 12100), ("centoventuno euro, grazie", 12100)])
    def test_un_montant(self, phrase, centimes):
        assert dits.montants(phrase) == {centimes}

    @pytest.mark.parametrize("phrase, couverts", [
        ("somos dos, gracias", 2), ("mi mujer y yo, para el sábado", 2), ("una mesa para once personas", 11),
        ("siamo in due, grazie", 2), ("mia moglie ed io, sabato", 2), ("un tavolo per sei persone", 6),
        ("una mesa para una persona", 1), ("un tavolo per una persona", 1)])
    def test_un_nombre_de_personnes(self, phrase, couverts):
        assert llm._non_dit({"party_size": couverts}, phrase) is None

    def test_chaque_nombre_se_relit(self):
        for n in range(2, 1000):
            assert langues._NOMBRES["es"][langues._espagnol(n)] == n
            assert langues._NOMBRES["it"][langues._italien(n)] == n

    def test_une_heure_jamais_dite_reste_refusee(self):
        for echanges, demande in ((ESPAGNOL, GARCIA), (ITALIEN, ROSSI)):
            tout = " ".join(t["content"] for t in echanges)
            assert "l'heure" in llm._non_dit({**demande, "time": "22:00"}, tout)
            assert "personnes" in llm._non_dit({**demande, "party_size": 7}, tout)


class TestLeFrancaisEtLAnglaisNeBougentPas:
    @pytest.mark.parametrize("phrase", [
        "Très bien, une quattro stagioni et une tre formaggi pour vingt-trois euros",
        "At once, it is due at eight p.m. for the two of us", "Au nom de Dos Santos, à vingt heures",
        "Il tarde, on sera six", "La sono est trop forte, quel nombre de personnes ?",
        "Je récapitule : Durand, samedi, midi, cinq personnes, c'est bien ça ?", ""])
    def test_le_texte_ressort_intact(self, phrase):
        assert langues.lisible(phrase) == phrase

    def test_rien_a_lire(self):
        assert langues.lisible(None) == ""


class TestLeJour:
    @pytest.mark.parametrize("jour", ["sábado", "el sabado", "sabato", "Sabato sera"])
    def test_un_mauvais_jour_est_repere(self, jour):
        assert llm._date_du_jour_dit("2030-03-10", jour) == "2030-03-09"
        assert llm._date_du_jour_dit("2030-03-09", jour) is None

    def test_toute_la_semaine(self):
        for semaine in ("lunes martes miércoles jueves viernes sábado domingo",
                        "lunedì martedì mercoledì giovedì venerdì sabato domenica"):
            assert [llm._JOURS_DITS[j] for j in semaine.split()] == list(range(7))


class TestLAccord:
    @pytest.mark.parametrize("echanges, demande", [(ESPAGNOL, GARCIA), (ITALIEN, ROSSI)])
    def test_un_recapitulatif_suivi_d_un_si_suffit(self, echanges, demande):
        assert accord.donne(echanges, demande)

    @pytest.mark.parametrize("echanges, demande", [(ESPAGNOL, GARCIA), (ITALIEN, ROSSI)])
    def test_sans_reponse_ou_avec_autre_chose_il_ne_suffit_pas(self, echanges, demande):
        assert not accord.donne(echanges[:-1], demande)
        assert not accord.donne(echanges[:-2], demande)
        for autre in ({"time": "22:00"}, {"party_size": 5}, {"date": "2030-03-10"}):
            assert not accord.donne(echanges, {**demande, **autre})

    @pytest.mark.parametrize("question", [
        "Hay sitio a las ocho para cuatro personas, ¿le va bien?",
        "C'è posto alle otto per quattro persone, va bene?"])
    def test_un_creneau_propose_n_est_pas_un_recapitulatif(self, question):
        assert not accord.donne(_dit(("A", question), ("C", "Sí")), GARCIA)

    @pytest.mark.parametrize("recapitulatif, redemande, oui", [
        ("Resumo: dos margheritas, veintitrés euros, a nombre de García, a las siete y media. ¿Es correcto?",
         "¿Cómo?", "Sí."),
        ("Riepilogo: due margherita, ventitré euro, a nome Rossi, alle sette e mezza. È corretto?",
         "Come, scusi?", "Sì.")])
    def test_une_commande(self, recapitulatif, redemande, oui):
        commande = {"total": 2300, "time": "19:30", "plats": ["Margherita"], "customer_name": "x"}
        assert accord.donne(_dit(("A", recapitulatif), ("C", oui)), commande)
        assert not accord.donne(_dit(("A", recapitulatif), ("C", redemande)), commande)
        assert not accord.donne(_dit(("A", recapitulatif), ("C", oui)), {**commande, "total": 2900})


class TestJusquALaBase:
    @pytest.mark.parametrize("echanges, demande", [(ESPAGNOL, GARCIA), (ITALIEN, ROSSI)])
    def test_la_table_est_enregistree(self, echanges, demande):
        db.init_db()
        resto = tenants.create_tenant(name="Langues", phone_number=f"+3319998{next(_NUMEROS):04d}",
                                      greeting="Bonjour.")

        def creer(tours):
            return json.loads(asyncio.run(llm.run_tool(
                resto, "create_reservation", dict(demande), "+33639980002",
                conversation=" ".join(t["content"] for t in tours), echanges=tours)))

        assert creer(echanges[:-1]).get("error")
        assert reservations.list_reservations(resto.id) == []
        assert not creer(echanges).get("error")
        assert len(reservations.list_reservations(resto.id)) == 1


class TestLesConsignes:
    def test_gpt_live_parle_les_deux_langues_et_le_secours_non(self):
        db.init_db()
        resto = tenants.create_tenant(name="Consignes", phone_number=f"+3319998{next(_NUMEROS):04d}",
                                      greeting="Bonjour.")
        prompt = llm.build_system_prompt(resto)
        assert "ESPAGNOL et ITALIEN" in live.configuration(resto, prompt)["instructions"]
        assert "espagnol ou italien" in live.consignes_du_cerveau(prompt)
        assert "espagnol" not in prompt.lower() and "italien" not in prompt.lower()

    @pytest.mark.parametrize("adieu", ["Gracias, ¡adiós!", "Hasta luego.", "Grazie, arrivederci.", "Buona serata!"])
    def test_un_au_revoir_est_reconnu(self, adieu):
        assert bot.has_taken_leave(_dit(("A", adieu)))

    @pytest.mark.parametrize("bonjour", ["Buenas tardes, dígame.", "Buonasera, mi dica."])
    def test_un_bonjour_n_est_pas_un_au_revoir(self, bonjour):
        assert not bot.has_taken_leave(_dit(("A", bonjour)))
