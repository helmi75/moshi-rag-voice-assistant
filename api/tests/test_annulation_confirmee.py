"""Annuler ou changer une commande ou une table sans se tromper (ASSISTANTE-216).

Les appels d'essai du 25/12/2026 : 330 (la commande d'une autre personne annulée comme un
doublon), 331 (« l'autre commande » : une table annulée, puis la mauvaise commande), 333 (une
table de quatre à passer à dix), 327 et 326 (refus d'horaire qui tournent en rond)."""
import asyncio
import json
from datetime import date, timedelta

import pytest

from app import accord, annonce, calls, commandes, llm, reservations, tenants
from app.voice import live
from test_carte import resto, voisin  # noqa: F401 — fixtures
from test_commande_vocale import (AUTRE, CLIENT, DEUX, _creer, _dit, _outil, horloge_fixe,  # noqa: F401
                                  pizzeria, tenant_envois)

UNE = [{"dish": "Margherita", "quantity": 1}]
SAMEDI = "2030-03-09"


def _table(tenant, nom="María del Mar", heure="21:00", couverts=5, jour=SAMEDI, tel=CLIENT):
    return reservations.create_reservation(tenant_id=tenant.id, customer_name=nom, date=jour, time=heure,
                                           party_size=couverts, customer_phone=tel)


def _actives(tenant):
    return [c["numero"] for c in commandes.a_l_ecran(tenant.id) if not c["cancelled_at"]]


class TestAnnulerUneTable:
    def _annuler(self, tenant, r, *tours):
        return _outil(tenant, "cancel_reservation", reservation_id=r["id"], echanges=_dit(*tours))

    def test_l_appel_331_ne_l_annule_plus(self, pizzeria):
        r = _table(pizzeria)
        rendu = self._annuler(pizzeria, r, ("A", "Voulez-vous autre chose ?"), ("C", "Oui, annulez l'autre commande."))
        assert accord.est_un_refus(rendu["error"]) and "María del Mar, samedi 9 mars à 21 h, pour 5" in rendu["error"]
        assert reservations.get_reservation(r["id"])["cancelled_at"] is None

    @pytest.mark.parametrize("question,reponse,passe", [
        ("Vous voulez annuler la réservation de María del Mar, samedi à vingt et une heures ?", "Oui", True),
        ("Vous souhaitez annuler votre table de samedi soir ?", "Oui, s'il vous plaît", True),
        ("¿Quiere cancelar la reserva de María del Mar, el sábado a las nueve?", "Sí", True),
        ("Vuole annullare la prenotazione di María del Mar per sabato?", "Sì", True),
        ("You want to cancel the booking for Maria del Mar on Saturday?", "Yes please", True),
        ("Vous voulez annuler la réservation de María del Mar ?", "Non, gardez-la", False),
        ("Vous voulez annuler la réservation de María del Mar ?", "Non", False),
        ("Vous voulez annuler la réservation de María del Mar ?", "Non, ne l'annulez pas", False),
        ("Vous voulez annuler la réservation de María del Mar ?", "Comment ?", False),
        ("Vous voulez annuler la commande de María del Mar ?", "Oui", False),
        ("Vous voulez annuler ?", "Oui", False),
        ("Vous souhaitez annuler votre réservation ?", "Exactement", True),
        ("C'est noté : on annule la table de samedi. C'est bien ça ?", "Oui", True),
        ("Votre table, samedi à vingt et une heures. Vous voulez l'annuler ?", "Oui", True),
        ("Vous confirmez l'annulation de la table de María del Mar ?", "Je confirme", True),
        ("Vous avez une table samedi, au nom de María del Mar. Vous voulez annuler la commande de Durand ?", "Oui", False),
        ("Je ne touche pas à votre réservation de samedi. Vous voulez annuler la commande de María del Mar ?", "Oui", False),
        ("Vous voulez annuler la commande et garder votre table de samedi ?", "Oui", False),
        ("Vous voulez annuler la table de samedi et garder votre commande ?", "Oui", True),
        ("Vous voulez annuler la table de dimanche à midi, au nom de Paul ?", "Oui", False),
        ("Vous voulez annuler la table de Paul ?", "Oui", False),
        ("Vous voulez annuler la réservation de Marco ?", "Oui", False),
        ("Vous voulez annuler la réservation de Marco, samedi à vingt et une heures ?", "Oui", False),
        ("Vous voulez annuler la réservation Dupont, samedi ?", "Oui", False),
        ("Vous voulez annuler la table de Paul, samedi à vingt et une heures ?", "Oui", False),
        ("Vous voulez annuler la réservation de María, samedi seize mars ?", "Oui", False),
        ("Vous voulez annuler la réservation de Marie, samedi neuf mars à vingt et une heures ?", "Oui", True),
        ("Vous voulez annuler la table de María del Mar, dimanche ?", "Oui", False),
        ("Vous voulez annuler la table de Mme. Del Mar pour cinq personnes ?", "Oui", True),
        ("You want to cancel the table for five on Saturday at nine p.m.?", "Yes", True),
        ("María del Mar samedi, Marco dimanche : laquelle de ces tables voulez-vous annuler ?", "Celle de Marco", False),
        ("Votre table de samedi est à vingt et une heures, c'est bien ça ?", "Oui", False)])
    def test_il_faut_une_question_qui_la_nomme_et_une_reponse(self, pizzeria, question, reponse, passe):
        r = _table(pizzeria)
        rendu = self._annuler(pizzeria, r, ("C", "Je veux annuler"), ("A", question), ("C", reponse))
        assert (rendu.get("status") == "cancelled") is passe
        assert bool(reservations.get_reservation(r["id"])["cancelled_at"]) is passe

    @pytest.mark.parametrize("reponse,passe", [
        ("Oui, annulez-la, mais gardez la commande", True), ("Oui, et gardez ma commande", True),
        ("Oui, je ne veux pas la garder", True), ("Oui, laissez tomber", True), ("No, that's right", True),
        ("No, cancel it", True), ("No, cancélela", True), ("No, annullala", True), ("Non c'est bon annulez", True),
        ("Non, c'est bon.", False), ("Pas celle-là, l'autre", False), ("Attendez…", False), ("No la cancele", False),
        ("Non, je la garde", False), ("Celle de Marco", False), ("À quelle heure ?", False),
        # Relecture du 26/12/2026 : tout « non » qui contenait « annuler » valait un oui.
        ("Non, annulez la commande", False), ("Non, annulez l'autre", False), ("Oui, annulez la commande", False),
        ("Non, je ne veux plus annuler", False), ("No, I don't want to cancel", False), ("No quiero cancelar", False),
        ("Non voglio annullare", False), ("Oui, enfin non, la commande", False), ("Un instant, s'il vous plaît", False),
        ("Je ne sais pas si je viens", False), ("Je préfère la garder", False), ("On va la garder finalement", False),
        ("Finalement on vient", False), ("Annulez-la", True), ("Vous pouvez l'annuler", True), ("S'il vous plaît", True),
        ("Oui, la commande", False), ("Oui, celle de dimanche", False), ("Oui, mais pas celle-là", False),
        ("Oui, gardez la table", False), ("Ok, ne touchez pas à la table", False), ("Si, je viens", False),
        ("Bien sûr que je viens", False), ("Oui, je voudrais la déplacer", False), ("Oui, un instant", False),
        ("Yes, but keep the table", False), ("No, I won't cancel it", False), ("No, you can't cancel it", False),
        ("Oui, merci beaucoup.", True), ("Oui, oui, allez-y.", True), ("Oui, je ne viens plus", True),
        ("¡Sí, claro!", True), ("Oui, vous pouvez annuler", True), ("Oui, je veux l'annuler", True),
        ("Effectivement", True), ("Oui, madame", True), ("Oui, s'il-vous-plaît", True), ("Yes, that's it", True),
        ("Yes, I do", True), ("Correcto", True), ("Sí, cancela", True), ("Corretto", True), ("Sì, la annulli", True),
        ("Tout à fait", True), ("Oui, annulez la table", True), ("Sí, por favor", True), ("Sì, certo", True)])
    @pytest.mark.parametrize("apres_un_refus", [False, True])
    def test_ce_que_vaut_la_reponse(self, pizzeria, reponse, passe, apres_un_refus):
        r = _table(pizzeria)
        debut = [("O", json.dumps(self._annuler(pizzeria, r)))] if apres_un_refus else []
        rendu = self._annuler(pizzeria, r, *debut, ("A", "Vous voulez annuler la réservation de María del Mar ?"), ("C", reponse))
        assert (rendu.get("status") == "cancelled") is passe

    def test_un_oui_repris_aussitot_ne_vaut_plus(self, pizzeria):
        r = _table(pizzeria)
        question = ("A", "Vous voulez annuler la réservation de María del Mar ?")
        for reprise in ([("C", "Oui"), ("C", "Non attendez, gardez-la !")],
                        [("C", "Oui"), ("A", "Je m'en occupe."), ("C", "Attendez, je la garde")],
                        [("C", "Oui"), ("A", "Je m'en occupe."), ("C", "Non, finalement non.")],
                        [("C", "Oui"), ("A", "Je m'en occupe."), ("C", "Non, stop !")],
                        [("C", "Oui"), ("A", "Et la commande, je l'annule aussi ?"), ("C", "Attendez, gardez tout, je viens")],
                        [("C", "Oui"), ("A", "Et la commande, je l'annule aussi ?"), ("C", "Non, seulement la commande")],
                        [("C", "Oui"), ("A", "Autre chose ?"), ("C", "Non, je viens quand même")]):
            assert "error" in self._annuler(pizzeria, r, question, *reprise)

    def test_comment_puis_oui_a_la_question_redite(self, pizzeria):
        r = _table(pizzeria)
        question = ("A", "Vous voulez annuler la réservation de María del Mar, samedi ?")
        assert "error" in self._annuler(pizzeria, r, question, ("C", "Pardon ?"), ("A", "Autre chose ?"), ("C", "Oui"))
        assert self._annuler(pizzeria, r, question, ("C", "Pardon ?"), question, ("C", "Oui"))["status"] == "cancelled"

    def test_entre_deux_tables_la_question_doit_dire_laquelle(self, pizzeria):
        samedi, dimanche = _table(pizzeria), _table(pizzeria, jour="2030-03-10")
        vague = ("A", "Vous voulez annuler la réservation de María del Mar ?")
        claire = ("A", "Vous voulez annuler la réservation de María del Mar, dimanche ?")
        assert "error" in self._annuler(pizzeria, dimanche, vague, ("C", "Oui"))
        assert "error" in self._annuler(pizzeria, samedi, claire, ("C", "Oui"))
        assert self._annuler(pizzeria, dimanche, claire, ("C", "Oui"))["status"] == "cancelled"

    def test_apres_un_refus_une_question_courte_suffit_pour_celle_la(self, pizzeria):
        r, autre = _table(pizzeria), _table(pizzeria, nom="Durand", jour="2030-03-08", heure="12:30")
        refus = json.dumps(self._annuler(pizzeria, r))          # réencodé, comme au téléphone
        suite = [("O", refus), ("A", "Je l'annule, alors ?"), ("C", "Oui")]
        assert "error" in self._annuler(pizzeria, autre, *suite)
        assert self._annuler(pizzeria, r, *suite)["customer_name"] == "María del Mar"

    def test_non_merci_a_autre_chose_ne_reprend_rien(self, pizzeria):
        r = _table(pizzeria)
        assert self._annuler(pizzeria, r, ("A", "Vous voulez annuler la réservation de María del Mar ?"), ("C", "Oui"),
                             ("A", "D'accord. Autre chose ?"), ("C", "Non merci"))["status"] == "cancelled"

    def test_un_oui_ne_sert_qu_une_fois(self, pizzeria):
        """La question décrit aussi bien la table suivante : seul l'usage unique la protège."""
        premiere_table = _table(pizzeria)

        class Session:
            async def send(self, message):
                pass

        async def derouler():
            appel = live.Appel(None, Session(), "MZ", "CA", pizzeria, CLIENT, None, "PROMPT")
            appel.fragments.append({"role": "assistant", "texte": "Vous voulez annuler votre réservation ?", "debut": 0, "fin": 900})
            appel.fragments.append({"role": "user", "texte": "Oui.", "debut": 2000, "fin": 2500})
            premiere = json.loads(await appel._executer("cancel_reservation", {"reservation_id": premiere_table["id"]}, "x"))
            autre = _table(pizzeria, jour="2030-03-10")
            return premiere, autre, json.loads(
                await appel._executer("cancel_reservation", {"reservation_id": autre["id"]}, "x"))

        premiere, autre, seconde = asyncio.run(derouler())
        assert premiere["status"] == "cancelled" and "Rien n'est annulé" in seconde["error"]
        assert reservations.get_reservation(autre["id"])["cancelled_at"] is None

    def test_gpt_live_transmet_ce_qui_s_est_dit(self, pizzeria):
        """Le vrai chemin de l'appel : refus, question, « oui », annulation."""
        r = _table(pizzeria)

        class Session:
            async def send(self, message):
                pass

        async def derouler():
            appel = live.Appel(None, Session(), "MZ", "CA", pizzeria, CLIENT, None, "PROMPT")
            appel.fragments.append({"role": "user", "texte": "Annulez l'autre commande.", "debut": 0, "fin": 900})
            premier = await appel._executer("cancel_reservation", {"reservation_id": r["id"]}, "x")
            appel.fragments.append({"role": "assistant", "texte": "Vous voulez bien annuler la table de samedi ?", "debut": 2000, "fin": 3000})
            appel.fragments.append({"role": "user", "texte": "Oui.", "debut": 5000, "fin": 5500})
            return premier, await appel._executer("cancel_reservation", {"reservation_id": r["id"]}, "x")

        premier, second = asyncio.run(derouler())
        assert "Rien n'est annulé" in premier and json.loads(second)["status"] == "cancelled"


class TestAnnulerUneCommande:
    def test_l_appel_331_n_annule_que_celle_qu_on_a_nommee(self, pizzeria):
        _creer(pizzeria)                                       # n° 1, 23 €
        _creer(pizzeria, items=UNE, time="20:00")              # n° 2, 11,50 €
        oui = _dit(("A", "Vous voulez annuler la commande de Durand, vingt-trois euros ?"), ("C", "Oui"))
        assert "error" in _outil(pizzeria, "cancel_order", order_number=2, echanges=oui)
        rendu = _outil(pizzeria, "cancel_order", order_number=1, echanges=oui)
        assert rendu["status"] == "cancelled" and rendu["items"][0]["quantity"] == 2
        assert [c["order_number"] for c in rendu["restent"]] == [2] and _actives(pizzeria) == [2]
        autre = _dit(("A", "Vous voulez annuler la commande de Marco, vingt-trois euros ?"), ("C", "Oui"))
        assert "error" in _outil(pizzeria, "cancel_order", echanges=autre)

    def test_sans_question_rien_n_est_annule(self, pizzeria):
        _creer(pizzeria)
        rendu = _outil(pizzeria, "cancel_order", echanges=_dit(("C", "Je veux annuler ma commande")))
        assert "deux Margherita, vingt-trois euros" in rendu["error"] and _actives(pizzeria) == [1]


class TestLaQuestionDuServeur:
    """Celle que le refus fait dire doit suffire, sinon le client tourne en rond."""

    @pytest.mark.parametrize("heure", ["12:30", "19:00", "20:15", "21:00"])
    def test_redite_telle_quelle_puis_oui(self, pizzeria, heure):
        r = _table(pizzeria, heure=heure)
        _table(pizzeria, jour="2030-03-10", heure=heure)
        _creer(pizzeria, time="20:30")
        _creer(pizzeria, items=UNE)
        for nom, args in (("cancel_reservation", {"reservation_id": r["id"]}), ("cancel_order", {"order_number": 1})):
            motif = _outil(pizzeria, nom, echanges=[], **args)["error"]
            question = motif.split("cette seule question : « ")[1].split(" » Tu")[0]
            assert _outil(pizzeria, nom, echanges=_dit(("A", question), ("C", "Oui")), **args)["status"] == "cancelled"


class TestRetrouver:
    def test_plats_prix_et_heure(self, pizzeria):
        _creer(pizzeria, items=[{"dish": "Burger", "quantity": 1, "options": ["saignant"], "note": "sans oignon"}])
        (c,) = _outil(pizzeria, "find_order")["commandes"]
        assert (c["order_number"], c["customer_name"], c["time"], c["modifiable"]) == (1, "Durand", "19:35", True)
        assert "saignant" in c["items"][0]["options"].casefold() and c["items"][0]["note"] == "sans oignon"
        assert c["total_euros"]

    def test_ni_celles_d_un_autre_numero_ni_celles_du_voisin(self, pizzeria, voisin):  # noqa: F811
        _creer(pizzeria)
        chez_lui = tenants.update_tenant(voisin[0].id, commandes_actives=1)
        for rendu in (_outil(pizzeria, "find_order", numero=AUTRE), _outil(pizzeria, "find_order", numero=None),
                      _outil(chez_lui, "find_order")):
            assert rendu["commandes"] == []


class TestDeuxClientsUnTelephone:
    def test_l_appel_330_garde_les_deux(self, pizzeria):
        assert _creer(pizzeria, customer_name="María del Mar")["status"] == "confirmed"
        assert _creer(pizzeria, customer_name="Marco Ferrero")["status"] == "confirmed"
        assert _actives(pizzeria) == [1, 2]

    def test_pendant_le_meme_appel(self, pizzeria):
        appel = calls.start_call("CA-deux", pizzeria.id, CLIENT)
        _creer(pizzeria, call_id=appel, customer_name="María del Mar")
        assert _creer(pizzeria, call_id=appel, customer_name="Marco Ferrero", items=UNE)["status"] == "confirmed"
        # Mêmes plats, autre nom : un nom corrigé ou une autre personne ? On demande.
        doute = _creer(pizzeria, call_id=appel, customer_name="Paul Petit")
        assert "Je corrige le nom" in doute["error"] and _actives(pizzeria) == [1, 2]
        assert _creer(pizzeria, call_id=appel, customer_name="Paul Petit", in_addition=True)["status"] == "confirmed"
        assert _actives(pizzeria) == [1, 2, 3]

    @pytest.mark.parametrize("a,b,meme", [
        ("Durand", "Durant", True), ("Marco", "Marco Ferrero", True), ("María del Mar", "maria del mar", True),
        ("María del Mar", "Marco Ferrero", False), ("Marco Pelo", "Marco Ferrero", False), ("", "Durand", False)])
    def test_meme_client(self, a, b, meme):
        assert commandes.meme_client(a, b) is meme


class TestChangerUneCommande:
    def test_elle_remplace_l_ancienne_d_un_coup(self, pizzeria):
        _creer(pizzeria)
        verif = _outil(pizzeria, "check_order", items=UNE, time="19:35", replaces_order=1)
        assert verif["recapitulatif"].startswith("Je récapitule, à la place de la précédente : Margherita")
        assert "Durand" in verif["recapitulatif"]
        rendu = _creer(pizzeria, items=UNE, replaces_order=1, echanges=_dit(("A", verif["recapitulatif"]), ("C", "Oui")))
        assert rendu["status"] == "confirmed" and "remplace la précédente" in rendu["consigne"]
        assert _actives(pizzeria) == [2]
        assert [e for e, _ in tenant_envois[pizzeria.id]][-2:] == ["commande_annulee", "commande_creee"]

    def test_un_refus_laisse_l_ancienne_en_place(self, pizzeria):
        _creer(pizzeria)
        assert "error" in _creer(pizzeria, items=UNE, replaces_order=1, echanges=[])
        assert "error" in _creer(pizzeria, items=[{"dish": "Tiramisu", "quantity": 1}], replaces_order=1)
        assert _actives(pizzeria) == [1]

    def test_jamais_celle_d_une_autre_personne(self, pizzeria, voisin):  # noqa: F811
        _creer(pizzeria, customer_name="María del Mar")
        assert "autre personne" in _creer(pizzeria, customer_name="Marco Ferrero", replaces_order=1)["error"]
        assert "Aucune commande" in _creer(pizzeria, numero=AUTRE, replaces_order=1)["error"]
        assert _actives(pizzeria) == [1]

    def test_un_doublon_ne_laisse_pas_l_ancienne_annulee(self, pizzeria):
        """Annuler puis refuser dans la même transaction : la première doit revenir."""
        _creer(pizzeria)
        _creer(pizzeria, items=UNE)
        assert "déjà enregistrée" in _creer(pizzeria, items=UNE, replaces_order=1)["error"]
        assert _actives(pizzeria) == [1, 2]

    def test_ni_une_commande_que_la_cuisine_a_commencee(self, pizzeria):
        _creer(pizzeria)
        c = commandes.a_l_ecran(pizzeria.id)[0]
        commandes.changer_d_etape(pizzeria.id, c["id"], "nouvelle", "en_preparation")
        assert "déjà commencé" in _creer(pizzeria, items=UNE, replaces_order=1)["error"]
        with pytest.raises(commandes.NonRemplacable):
            commandes.creer(pizzeria.id, nom="Durand", jour=c["jour"], heure="19:35", telephone=CLIENT,
                            demandes=[{"plat": "Margherita", "quantite": 1}], remplace=c["id"])
        assert _actives(pizzeria) == [1]

    def test_la_base_refuse_celle_du_voisin_ou_d_un_autre_numero(self, pizzeria, voisin):  # noqa: F811
        _creer(pizzeria)
        c = commandes.a_l_ecran(pizzeria.id)[0]
        with pytest.raises(commandes.NonRemplacable):
            commandes.creer(pizzeria.id, nom="Durand", jour=c["jour"], heure="19:35", telephone=AUTRE,
                            demandes=[{"plat": "Margherita", "quantite": 1}], remplace=c["id"])
        assert _actives(pizzeria) == [1]


class TestUneTableDeQuatreADix:
    def test_l_appel_333_est_signale_des_la_verification(self, pizzeria):
        r = _table(pizzeria, nom="Marco Pelo", couverts=4)
        rendu = _outil(pizzeria, "check_availability", date=SAMEDI, time="21:00", party_size=10)
        assert rendu["deja_a_ce_numero"][0]["reservation_id"] == r["id"]
        assert "Je la passe à 10 ?" in rendu["consigne_deja"] and "ne prends pas de message" in rendu["consigne_deja"]
        assert _outil(pizzeria, "modify_reservation", reservation_id=r["id"], party_size=10)["party_size"] == 10

    def test_une_autre_heure_se_signale_sans_bloquer(self, pizzeria):
        _table(pizzeria)
        rendu = _outil(pizzeria, "check_availability", date=SAMEDI, time="19:30", party_size=2)
        assert "autre heure" in rendu["consigne_deja"]

    @pytest.mark.parametrize("numero", [AUTRE, None])
    def test_personne_d_autre_ne_l_apprend(self, pizzeria, numero):
        _table(pizzeria)
        rendu = _outil(pizzeria, "check_availability", numero=numero, date=SAMEDI, time="21:00", party_size=2)
        assert rendu["available"] and "deja_a_ce_numero" not in rendu


class TestTropTard:
    @pytest.mark.parametrize("heure", [None, "22:20", "22:40"])
    def test_ouvert_mais_plus_le_temps(self, pizzeria, horloge_fixe, heure):  # noqa: F811
        """Fermeture à 22 h 30, vingt minutes de cuisine : à 22 h 17, ni « fermé », ni une heure
        proposée que la vérification suivante refuserait."""
        horloge_fixe(22, 17)
        motif = _outil(pizzeria, "check_order", items=DEUX, **({"time": heure} if heure else {}))["error"]
        assert "Trop tard" in motif and "ne dis pas qu'il est fermé" in motif and "Propose-la" not in motif

    def test_une_heure_acceptee_au_recapitulatif_tient_encore(self, pizzeria, horloge_fixe):  # noqa: F811
        horloge_fixe(22, 13)
        assert _creer(pizzeria, time="22:30")["status"] == "confirmed"


class TestDejaEnregistree:
    """« Votre commande est bien enregistrée » est vrai quand elle vient d'être relue."""

    def test_le_serveur_ne_dement_pas(self, pizzeria):
        _table(pizzeria)
        _creer(pizzeria)
        for nom, args in (("find_order", {}), ("create_order", {"items": DEUX, "customer_name": "Durand", "time": "19:35"}),
                          ("check_availability", {"date": SAMEDI, "time": "21:00", "party_size": 5})):
            assert annonce.expliquee([{"nom": nom, "resultat": json.dumps(_outil(pizzeria, nom, **args))}]), nom

    def test_une_recherche_vide_n_explique_rien(self, pizzeria):
        rendu = json.dumps(_outil(pizzeria, "find_order"))
        assert not annonce.expliquee([{"nom": "find_order", "resultat": rendu}])


class TestLeMotifEstGarde:
    def test_au_journal_du_conteneur_sans_le_nom(self, pizzeria):
        from loguru import logger

        lignes: list = []
        puits = logger.add(lignes.append, format="{message}")
        try:
            _creer(pizzeria, customer_name="Durand")
            _creer(pizzeria, customer_name="Durand")
        finally:
            logger.remove(puits)
        (ligne,) = [x for x in map(str, lignes) if "create_order refusé" in x]
        assert "déjà enregistrée" in ligne and "Durand" not in ligne

    def test_un_outil_qui_reussit_n_a_pas_de_motif(self):
        assert llm.motif_de_refus('{"status": "ok"}') is None and llm.motif_de_refus("Erreur outil") is None
        assert llm.motif_de_refus('{"error": "non"}') == "non"


def test_demain_reste_a_venir():
    """Les tables de ces tests sont en 2030 : elles restent à venir pour `find_by_phone`."""
    assert SAMEDI > (date.today() + timedelta(days=1)).isoformat()
