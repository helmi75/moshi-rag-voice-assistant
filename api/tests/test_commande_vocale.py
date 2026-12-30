"""Marie prend une commande à emporter (ASSISTANTE-210).

Ce qui compte : rien ne change pour un restaurant dont l'option est éteinte, le serveur
décide du plat, du prix et de l'heure, et rien ne part en cuisine sans que le client ait
répondu à un récapitulatif qui porte le total."""
import asyncio
import json
from dataclasses import replace
from datetime import datetime

import pytest

from app import (a_emporter, accord, annonce, calls, carte, commandes, db, dits, horloge, llm, messages,
                 notifications, tenants)
from app.voice import bot, live
from test_carte import MDP, OPTIONS, _client, _plat, resto, voisin  # noqa: F401 — fixtures

CLIENT, AUTRE = "+33645750588", "+33645750599"
MIDI = json.dumps({"semaine": {j: [["12:00", "14:30"], ["19:00", "22:30"]] for j in horloge.JOURS},
                   "fermetures": []})


@pytest.fixture()
def horloge_fixe(monkeypatch):
    """Mardi 5 mars 2030, 19 h 12."""
    def regler(heure=19, minute=12, jour=5):
        monkeypatch.setattr(horloge, "maintenant",
                            lambda: datetime(2030, 3, jour, heure, minute, tzinfo=horloge.FUSEAU))
    regler()
    return regler


@pytest.fixture()
def pizzeria(resto, horloge_fixe, monkeypatch):  # noqa: F811
    tenant = resto[0]
    _plat(tenant, "Margherita", "11,50")
    _plat(tenant, "Burger", "14", "Plats", OPTIONS)
    carte.rendre_disponible(tenant.id, _plat(tenant, "Tiramisu", "6", "Desserts"), False)
    envois = []
    monkeypatch.setattr(notifications, "planifier", lambda t, e, d: envois.append((e, d)))
    tenant = tenants.update_tenant(tenant.id, commandes_actives=1, opening_hours=MIDI)
    tenant_envois[tenant.id] = envois
    return tenant


tenant_envois: dict = {}
DEUX = [{"dish": "Margherita", "quantity": 2}]


def _outil(tenant, nom, *, numero=CLIENT, call_id=None, echanges=None, **arguments) -> dict:
    return json.loads(asyncio.run(llm.run_tool(tenant, nom, arguments, numero, call_id, None, echanges)))


def _creer(tenant, **suite) -> dict:
    return _outil(tenant, "create_order",
                  **({"items": DEUX, "customer_name": "Durand", "time": "19:35"} | suite))


def _dit(*paires):
    return [{"role": {"A": "assistant", "C": "user", "O": "tool"}[q], "content": t} for q, t in paires]


class TestOptionEteinte:
    def test_les_outils_et_le_prompt_sont_ceux_d_avant(self, resto):  # noqa: F811
        tenant = resto[0]
        assert llm.outils_pour(tenant) is llm.TOOLS and llm.outils_pour(None) is llm.TOOLS
        assert a_emporter.carte_du_prompt(tenant) is None
        assert "emporter" not in llm.build_system_prompt(tenant, carte=a_emporter.carte_du_prompt(tenant))
        assert "emporter" not in json.dumps(live.configuration(tenant, "PROMPT"), ensure_ascii=False)
        assert "emporter" not in live.consignes_du_cerveau("PROMPT", True, tenant)

    def test_le_serveur_refuse_quand_meme(self, resto):  # noqa: F811
        _plat(resto[0])
        assert "ne prend pas de commande" in _creer(resto[0])["error"]
        assert commandes.a_l_ecran(resto[0].id) == []

    def test_le_canal_sms_n_en_a_jamais(self, pizzeria):
        assert not {o["function"]["name"] for o in llm.outils_sms()} & set(a_emporter.NOMS)


class TestOptionAllumee:
    def test_les_deux_moteurs_ont_les_outils(self, pizzeria, monkeypatch):
        attendus = {t["name"] for t in llm.TOOLS} | set(a_emporter.NOMS)
        assert {s.name for s in bot.build_function_schemas(pizzeria)} == attendus
        assert {o["function"]["name"] for o in llm._openai_tools(pizzeria)} == attendus
        assert {o["name"] for o in live.outils(True, pizzeria)} == attendus
        monkeypatch.setenv("GPT_LIVE_MODELE", "gpt-6-luna")
        assert "create_order" in json.dumps(live.configuration(pizzeria, "PROMPT"))

    def test_le_prompt_porte_la_carte(self, pizzeria):
        prompt = llm.build_system_prompt(pizzeria, carte=a_emporter.carte_du_prompt(pizzeria))
        for attendu in ("Pizzas : Margherita 11,50\n", "Burger 14,00 [Cuisson OBLIGATOIRE : saignant, à point]",
                        "[Suppléments : fromage +1,50, bacon +2,00]", "Tiramisu 6,00 (ÉPUISÉ)"):
            assert attendu in prompt, attendu

    def test_la_section_reste_compacte(self, pizzeria):
        """Hors carte. Elle s'ajoute au prompt, relu à chaque phrase."""
        section = a_emporter.section_prompt(pizzeria, a_emporter.carte_du_prompt(pizzeria), True)
        assert len(section.split("prix en euros :")[0]) < 1800

    @pytest.mark.parametrize("champs", [{"commandes_pause": 1}, {}])
    def test_suspendue_ou_carte_vide_le_prompt_n_en_propose_pas(self, pizzeria, champs):
        articles = a_emporter.carte_du_prompt(pizzeria) if champs else []
        section = a_emporter.section_prompt(tenants.update_tenant(pizzeria.id, **champs), articles)
        assert "Aucune commande n'est prise" in section and "Margherita" not in section

    def test_numero_masque_le_prompt_demande_un_numero(self, pizzeria):
        assert "callback_number" in a_emporter.section_prompt(pizzeria, carte.lister(pizzeria.id), True)
        assert "callback_number" not in a_emporter.section_prompt(pizzeria, carte.lister(pizzeria.id))


class TestEtCommeBoisson:
    """ASSISTANTE-217 : une question, seulement s'il y a de quoi y répondre."""

    def _section(self, tenant):
        return a_emporter.section_prompt(tenant, a_emporter.carte_du_prompt(tenant), True)

    def test_sans_boisson_a_la_carte_rien_ne_change(self, pizzeria):
        section = self._section(pizzeria)
        assert "« Et avec ça ? », une seule fois." in section and "boisson" not in section

    def test_avec_une_boisson_elle_la_propose_une_seule_fois(self, pizzeria):
        _plat(pizzeria, "Limonade", "3,50", "Boissons")
        section = self._section(pizzeria)
        assert "Et comme boisson ?" in section and "une seule fois dans l'appel" in section
        assert "Limonade 3,50" in section
        assert len(section.split("prix en euros :")[0]) < 2000

    def test_toutes_epuisees_elle_n_en_parle_pas(self, pizzeria):
        carte.rendre_disponible(pizzeria.id, _plat(pizzeria, "Limonade", "3,50", "Boissons"), False)
        assert "Et comme boisson" not in self._section(pizzeria)

    @pytest.mark.parametrize("categorie,oui", [
        ("Boissons", True), ("BOISSONS FRAÎCHES", True), ("Nos softs", True), ("Rafraîchissements", True),
        ("Boissons sans alcool", True), ("Drinks", True), ("Boissons alcoolisées", False), ("Vins", False),
        ("Bières", False), ("Cocktails", False), ("Pizzas", False), ("", False), ("À boire", True),
        ("Canettes", True), ("Boissons fortes", False), ("Alcoholic drinks", False), ("Vini e bevande", False),
        ("Bebidas alcohólicas", False), ("Menus avec boisson", False), ("Plats au jus", False)])
    def test_la_categorie_dit_si_c_est_une_boisson_sans_alcool(self, categorie, oui):
        assert carte.a_des_boissons([{"nom": "Maison", "categorie": categorie, "disponible": True}]) is oui

    @pytest.mark.parametrize("noms,oui", [
        (["Bière pression"], False), (["Verre de vin rouge", "Heineken 33 cl"], False),
        (["Bière sans alcool"], True), (["Verre de vin", "Coca 33 cl"], True), (["Orangina"], True)])
    def test_dans_boissons_le_nom_du_plat_compte_aussi(self, noms, oui):
        assert carte.a_des_boissons([{"nom": n, "categorie": "Boissons", "disponible": True} for n in noms]) is oui


class TestFermeAvantDeNoter:
    """Appel 343, dimanche 27/12/2026 : burger, cuisson, boisson et nom notés, puis « fermé »."""

    DIMANCHE_FERME = {"semaine": {j: [] if j == "dimanche" else [["12:00", "14:30"], ["19:00", "22:30"]]
                                  for j in horloge.JOURS}, "fermetures": []}

    def _section(self, tenant, horaires=None):
        if horaires is not None:
            tenant = tenants.update_tenant(tenant.id, opening_hours=json.dumps(horaires))
        return a_emporter.section_prompt(tenant, a_emporter.carte_du_prompt(tenant))

    def test_jour_ferme_elle_le_dit_avant_tout_et_ne_note_rien(self, pizzeria, horloge_fixe):
        horloge_fixe(17, 7, jour=3)                     # dimanche 3 mars 2030
        section = self._section(pizzeria, self.DIMANCHE_FERME)
        assert "FERMÉ aujourd'hui" in section and "lundi 4 mars 2030 à midi" in section
        assert "Ne demande ni plat" in section and "Note les plats" not in section
        assert "Margherita 11,50" in section            # « vous avez quoi ? » garde sa réponse

    def test_une_fermeture_exceptionnelle_aussi(self, pizzeria, horloge_fixe):
        horloge_fixe(10, 0, jour=5)
        section = self._section(pizzeria, self.DIMANCHE_FERME | {"fermetures": ["2030-03-05/2030-03-10"]})
        assert "FERMÉ aujourd'hui" in section and "lundi 11 mars 2030 à midi" in section

    @pytest.mark.parametrize("heure,minute,dit", [
        (22, 20, "trop tard pour préparer"), (23, 30, "Plus aucun retrait")])
    def test_apres_le_dernier_retrait_elle_donne_le_prochain(self, pizzeria, horloge_fixe, heure, minute, dit):
        horloge_fixe(heure, minute)
        section = self._section(pizzeria)
        assert dit in section and "mercredi 6 mars 2030 à midi" in section and "Note les plats" not in section
        assert "FERMÉ" not in section

    @pytest.mark.parametrize("heure,minute", [(16, 0), (14, 20)])
    def test_ouvert_plus_tard_elle_annonce_l_heure_puis_commande(self, pizzeria, horloge_fixe, heure, minute):
        horloge_fixe(heure, minute)
        section = self._section(pizzeria)
        assert "AUCUN retrait avant dix-neuf heures aujourd'hui" in section and "1. Note les plats" in section

    def test_avant_l_ouverture_un_delai_trop_long_n_est_pas_un_service_termine(self, pizzeria, horloge_fixe):
        horloge_fixe(11, 30)
        tenant = tenants.update_tenant(pizzeria.id, commandes_delai_min=180)
        section = self._section(tenant, {"semaine": {j: [["12:00", "14:00"]] for j in horloge.JOURS}, "fermetures": []})
        assert "Plus aucun retrait n'est possible aujourd'hui" in section and "terminé" not in section

    def test_la_voix_a_le_droit_de_dire_l_heure_sans_deleguer(self, pizzeria):
        """Ses consignes lui interdisaient une heure que la délégation n'avait pas rendue."""
        voix = live.configuration(pizzeria, "PROMPT")["instructions"]
        assert "dis-le aussitôt, sans déléguer" in voix

    def test_service_en_cours_ou_horaires_inconnus_rien_ne_change(self, pizzeria, horloge_fixe):
        ouvert = self._section(pizzeria)
        assert "AUCUN" not in ouvert and "1. Note les plats" in ouvert
        horloge_fixe(4, 0)
        assert self._section(tenants.update_tenant(pizzeria.id, opening_hours=None)) == ouvert

    @pytest.mark.parametrize("nuit", [False, True])
    def test_le_prompt_et_l_outil_disent_la_meme_chose(self, pizzeria, horloge_fixe, nuit):
        """Un prompt plus strict que le serveur refuserait des ventes ; plus souple, il
        ramènerait l'appel 343. Toutes les vingt minutes, du samedi au lundi."""
        horaires = json.loads(json.dumps(self.DIMANCHE_FERME))
        if nuit:
            horaires["semaine"]["samedi"] = [["19:00", "01:00"]]
        tenant = tenants.update_tenant(pizzeria.id, opening_hours=json.dumps(horaires))
        for jour in (2, 3, 4):
            for n in range(72):
                horloge_fixe(n // 3, n % 3 * 20, jour=jour)
                essais = [_outil(tenant, "check_order", items=DEUX, customer_name="Durand", **t)
                          for t in ({}, {"time": "12:00"}, {"time": "19:00"})]
                assert a_emporter._retrait_possible(tenant)[1] is any("error" not in e for e in essais), (jour, n)

    def test_le_restaurant_d_essai_ferme_l_est_vraiment(self, resto):  # noqa: F811
        from app.recette import etage1

        etage1._regler_les_commandes(resto[0].id, True, False, True)
        assert "FERMÉ aujourd'hui" in self._section(tenants.get_by_id(resto[0].id))


class TestVerifier:
    def test_total_heure_et_recapitulatif(self, pizzeria):
        rendu = _outil(pizzeria, "check_order", customer_name="Durand", items=DEUX + [
            {"dish": "burger", "quantity": 1, "options": ["Saignant", "bacon"], "note": "sans oignon", "price": 1}])
        assert (rendu["total_euros"], rendu["time"]) == ("39,00", "19:35")
        assert rendu["recapitulatif"] == (
            "Je récapitule : deux Margherita, Burger (saignant, bacon, sans oignon), trente-neuf euros, "
            "au nom de Durand, prêt vers dix-neuf heures trente-cinq, c'est bien ça ?")
        assert commandes.a_l_ecran(pizzeria.id) == []

    @pytest.mark.parametrize("plats,motif", [
        ([{"dish": "Sushi", "quantity": 1}], "n'est pas sur la carte"),
        ([{"dish": "Tiramisu", "quantity": 1}], "épuisé"),
        ([{"dish": "Burger", "quantity": 1}], "il faut un choix de Cuisson"),
        ([{"dish": "Margherita", "quantity": 99}], "Quantité"),
        ("Margherita", "vide"), (None, "vide"), (["Margherita"], "illisible")])
    @pytest.mark.parametrize("outil", ["check_order", "create_order"])
    def test_ce_que_le_serveur_refuse(self, pizzeria, outil, plats, motif):
        rendu = _outil(pizzeria, outil, items=plats, customer_name="Durand", time="19:35")
        assert motif in rendu["error"] and commandes.a_l_ecran(pizzeria.id) == []

    @pytest.mark.parametrize("maintenant,demandee,attendu", [
        ((19, 12), None, "19:35"), ((19, 10), None, "19:30"), ((19, 12), "21:00", "21:00"),
        ((19, 12), "19:20", "Trop tôt"), ((19, 12), "18:00", "Trop tôt"), ((19, 12), "7h", "illisible"),
        ((17, 0), None, "Retrait impossible"), ((22, 25), None, "Trop tard"),
        # Un dessert ajouté trois minutes plus tard : l'heure déjà annoncée tient encore.
        ((19, 18), "19:35", "19:35")])
    def test_l_heure_de_retrait(self, pizzeria, horloge_fixe, maintenant, demandee, attendu):
        horloge_fixe(*maintenant)
        rendu = _outil(pizzeria, "check_order", items=DEUX, **({"time": demandee} if demandee else {}))
        assert attendu in (rendu.get("time") or rendu["error"])

    def test_apres_minuit_le_service_continue(self, pizzeria, horloge_fixe):
        tenant = tenants.update_tenant(pizzeria.id, opening_hours=None)
        horloge_fixe(23, 50)
        assert _creer(tenant, time="00:20")["status"] == "confirmed"
        (c,) = commandes.a_l_ecran(tenant.id)       # la cuisine la prépare maintenant
        assert c["jour"] == "2030-03-06"
        horloge_fixe(0, 5, jour=6)
        assert _creer(tenant, time="00:30", numero=AUTRE)["order_number"] == 2
        horloge_fixe(11, 0)
        assert _outil(tenant, "check_order", items=DEUX, time="00:30")["time"] == "00:30"

    def test_un_nombre_a_virgule_du_modele_passe(self, pizzeria):
        assert _outil(pizzeria, "check_order", items=[{"dish": "Margherita", "quantity": 2.0}])["total_euros"] == "23,00"


class TestCreer:
    def test_une_commande_part_en_cuisine(self, pizzeria):
        rendu = _creer(pizzeria, notes="Sonner")
        assert rendu["status"] == "confirmed" and rendu["order_number"] == 1
        (c,) = commandes.a_l_ecran(pizzeria.id)
        assert (c["customer_name"], c["customer_phone"], c["heure"], c["total"], c["statut"], c["notes"]) == (
            "Durand", CLIENT, "19:35", 2300, "nouvelle", "Sonner")
        ((evenement, donnees),) = tenant_envois[pizzeria.id]
        sujet, corps = notifications.sujet_et_corps(evenement, pizzeria, donnees)
        assert "Nouvelle commande n° 1" in sujet and "2 × Margherita" in corps and "23,00 €" in corps

    @pytest.mark.parametrize("champs,motif", [
        ({"customer_name": "  "}, "Nom manquant"), ({"time": ""}, "check_order"),
        ({"numero": None}, "Appel masqué"), ({"numero": None, "callback_number": "06 12"}, "fais-le redire")])
    def test_ce_qui_manque_est_demande(self, pizzeria, champs, motif):
        assert motif in _creer(pizzeria, **champs)["error"] and commandes.a_l_ecran(pizzeria.id) == []

    def test_un_numero_masque_dicte_le_sien(self, pizzeria):
        assert _creer(pizzeria, numero=None, callback_number="0645750588")["status"] == "confirmed"
        assert commandes.a_l_ecran(pizzeria.id)[0]["numero_rappel"] == "06 45 75 05 88"

    def test_suspendre_vaut_pour_l_appel_en_cours(self, pizzeria):
        tenants.update_tenant(pizzeria.id, commandes_pause=1)
        assert "suspendues" in _creer(pizzeria)["error"] and "suspendues" in _outil(
            pizzeria, "check_order", items=DEUX)["error"]

    def test_un_plat_epuise_pendant_l_appel_est_refuse(self, pizzeria):
        carte.rendre_disponible(pizzeria.id, carte.lister(pizzeria.id)[0]["id"], False)
        assert "épuisé" in _creer(pizzeria)["error"]

    def test_pas_deux_fois_la_meme_commande(self, pizzeria):
        appel = calls.start_call("CA-double", pizzeria.id, CLIENT)
        _creer(pizzeria, call_id=appel)
        assert "déjà enregistrée" in _creer(pizzeria)["error"]
        # Dans le même appel, même une autre : le client a changé d'avis, on la remplace.
        une = [{"dish": "Margherita", "quantity": 1}]
        assert "replaces_order 1" in _creer(pizzeria, call_id=appel, items=une)["error"]
        assert _creer(pizzeria, items=une)["status"] == "confirmed"
        assert _creer(pizzeria, numero=AUTRE)["status"] == "confirmed"


class TestAccord:
    RECAP = ("A", "Je récapitule : deux Margherita, vingt-trois euros, au nom de Durand, prêt vers "
                  "dix-neuf heures trente-cinq, c'est bien ça ?")

    def test_sans_recapitulatif_rien_ne_part(self, pizzeria):
        rendu = _creer(pizzeria, echanges=_dit(("C", "Deux margheritas"), ("A", "À quel nom ?"), ("C", "Durand")))
        assert accord.est_un_refus(rendu["error"]) and "vingt-trois euros" in rendu["recapitulatif"]
        assert commandes.a_l_ecran(pizzeria.id) == []

    @pytest.mark.parametrize("echanges,passe", [
        (_dit(RECAP, ("C", "Oui")), True),
        (_dit(RECAP), False),
        (_dit(("A", RECAP[1].replace("vingt-trois", "vingt")), ("C", "Oui")), False),
        (_dit(("A", RECAP[1].replace("dix-neuf heures trente-cinq", "vingt et une heures")), ("C", "Oui")), False),
        (_dit(("A", "Je récapitule : 2 Margherita, 23,00 €, au nom de Durand, prêt vers 19h35, c'est bien ça ?"),
              ("C", "Ouais")), True),
        (_dit(("A", "So that's two Margheritas, twenty-three euros, for Durand, ready around seven "
                    "thirty-five p.m., is that right?"), ("C", "Yes")), True)])
    def test_le_recapitulatif_porte_le_total_et_l_heure(self, pizzeria, echanges, passe):
        assert (_creer(pizzeria, echanges=echanges).get("status") == "confirmed") is passe

    def test_apres_un_refus_une_question_suffit_pour_ce_total_la(self, pizzeria):
        refus = json.dumps(_creer(pizzeria, echanges=[]))
        suite = _dit(("O", refus), ("A", "Vingt-trois, pour Durand, d'accord ?"), ("C", "Oui"))
        autre = _dit(("O", refus), ("A", "Souhaitez-vous autre chose ?"), ("C", "Non merci"))
        assert "error" in _creer(pizzeria, echanges=autre)
        assert "error" in _creer(pizzeria, echanges=suite, items=DEUX + [{"dish": "Burger", "quantity": 1,
                                                                         "options": ["saignant"]}])
        assert _creer(pizzeria, echanges=suite)["status"] == "confirmed"

    def test_un_autre_plat_au_meme_prix_se_recapitule(self, pizzeria):
        _plat(pizzeria, "Pizza Reine", "11,50")
        reine = [{"dish": "Pizza Reine", "quantity": 2}]
        suite = _dit(self.RECAP, ("C", "Non, plutôt deux reines"))
        assert "error" in _creer(pizzeria, echanges=suite, items=reine)
        assert _creer(pizzeria, items=reine, echanges=suite + _dit(
            ("A", self.RECAP[1].replace("Margherita", "Reine")), ("C", "Oui")))["status"] == "confirmed"

    def test_l_ancien_total_ne_vaut_plus_apres_une_correction(self, pizzeria):
        carte.rendre_disponible(pizzeria.id, next(
            p["id"] for p in carte.lister(pizzeria.id) if p["nom"] == "Tiramisu"), True)
        suite = _dit(self.RECAP, ("C", "Avec un tiramisu"), ("A", "Avec un tiramisu, vingt-neuf euros, "
                                                                 "c'est bien ça ?"), ("C", "Oui"))
        # Le premier « Avec un tiramisu » répond au récapitulatif : c'est le nouveau qui compte.
        assert _creer(pizzeria, echanges=suite, items=DEUX + [{"dish": "Tiramisu", "quantity": 1}])["status"] == "confirmed"

    COCA = [{"dish": "Soda 33 cl", "quantity": 1, "options": ["Coca cola"]}]
    SODAS = "Soda : Coca cola ; Fanta"

    @pytest.mark.parametrize("dit,passe", [
        ("un Coca", True), ("un Coca-Cola de trente-trois centilitres", True), ("un soda", True),
        ("un Fanta", False), ("une limonade", False)])
    def test_un_article_se_nomme_aussi_par_le_choix_du_client(self, pizzeria, dit, passe):
        """Appels 349 et 350, le 30/12/2026 : l'article s'appelle « Soda 33 cl », choix « Coca
        cola ». Personne ne dit « un soda » : la commande était refusée malgré le oui du client."""
        _plat(pizzeria, "Soda 33 cl", "3,50", "Boissons", self.SODAS)
        recap = (f"Perfecto, je récapitule : deux Margherita et {dit}, vingt-six euros cinquante, au nom de "
                 "Durand, prêt vers dix-neuf heures trente-cinq, c'est bien ça ?")
        rendu = _creer(pizzeria, items=DEUX + self.COCA, echanges=_dit(
            ("A", recap), ("C", "C'est bien ça, oui"), ("A", "Un momentito. J'enregistre ça maintenant.")))
        assert (rendu.get("status") == "confirmed") is passe

    @pytest.mark.parametrize("nom, categorie, groupe, choix, compte", [
        ("Soda 33 cl", "Desserts", "Soda", "Coca cola", True),
        ("Canette", "Boissons", "Boisson", "Coca cola", True),
        ("Soda 33 cl", "Boissons", "Taille du soda", "Grande", False),
        ("Soda 33 cl", "Boissons", "Soda", "S", False),
        ("Pavé de bœuf", "Viandes", "Choix de cuisson", "saignant", False),
        ("Pizza du chef", "Pizzas", "Taille de la pizza", "grande", False),
        ("Menu boisson", "Boissons", "Boisson", "Coca cola", False),
        ("Burger du chef", "Menus avec boisson", "Boisson", "Coca cola", False)])
    def test_ni_une_cuisson_ni_la_boisson_d_un_menu_ne_nomment_le_plat(self, pizzeria, nom, categorie, groupe,
                                                                      choix, compte):
        _plat(pizzeria, nom, "9", categorie, f"{groupe} : {choix} ; Autre")
        dits_ = carte.noms_dits(carte.lister(pizzeria.id), {"nom": nom, "options": choix})
        assert dits_ == ((nom, choix) if compte else (nom,))

    def test_l_appel_351_en_espagnol(self, pizzeria, horloge_fixe):
        """Le récapitulatif de l'appel, avec les plats de la carte d'ici : « sobre la una y veinte »."""
        horloge_fixe(12, 55)
        _plat(pizzeria, "Soda 33 cl", "3,50", "Boissons", self.SODAS)
        echanges = _dit(("A", "Repaso: dos margheritas"), ("C", "Vale"), (
            "A", ", y una Coca-Cola de treinta y tres centilitros, veintiséis euros con cincuenta, a nombre de "
            "Durand, listo sobre la una y veinte, ¿está bien así?"), ("C", "Muy bien"))
        assert _creer(pizzeria, items=DEUX + self.COCA, time="13:20", echanges=echanges)["status"] == "confirmed"

    @pytest.mark.parametrize("mot", ["Comment", "Comment ?", "Pardon, j'ai pas compris", "Allô ?", "Euh… quoi ?",
                                     "Vous pouvez répéter s'il vous plaît ?", "Sorry, what?",
                                     "Est-ce que vous pouvez répéter ?", "Vous pouvez redire ?", "Comment ça ?",
                                     "Je comprends pas", "J'ai pas compris le prix", "Can you repeat the total?"])
    def test_faire_repeter_n_est_pas_repondre(self, pizzeria, mot):
        """Appel 311 : « Comment », puis « tout est bon ? » sans total ni heure, puis « ouais »."""
        suite = _dit(self.RECAP, ("C", mot))
        assert "vingt-trois euros" in _creer(pizzeria, echanges=suite)["recapitulatif"]
        resume = suite + _dit(("A", "Je vous demande simplement si tout est bon."), ("C", "Allô"),
                              ("A", "Vous confirmez les deux Margherita ?"), ("C", "Ouais ouais"))
        assert "error" in _creer(pizzeria, echanges=resume)
        assert commandes.a_l_ecran(pizzeria.id) == []
        assert _creer(pizzeria, echanges=resume + _dit(self.RECAP, ("C", "Oui")))["status"] == "confirmed"

    def test_apres_un_comment_le_total_seul_ne_suffit_plus(self, pizzeria):
        """Le refus du serveur assouplit la suite ; pas quand le client a dit ne pas comprendre."""
        suite = _dit(self.RECAP, ("C", "Comment ?"))
        suite += _dit(("O", json.dumps(_creer(pizzeria, echanges=suite))),
                      ("A", "Vingt-trois euros, tout est bon ?"), ("C", "Ouais"))
        assert "error" in _creer(pizzeria, echanges=suite)
        assert _creer(pizzeria, echanges=suite + _dit(self.RECAP, ("C", "Oui")))["status"] == "confirmed"

    def test_allo_puis_oui_dans_la_foulee_est_une_reponse(self, pizzeria):
        """GPT-Live coupe la parole du client en deux tours au-delà de 0,8 s."""
        assert _creer(pizzeria, echanges=_dit(self.RECAP, ("C", "Allô"), ("C", "Oui, c'est ça")))["status"] == "confirmed"

    def test_une_question_avant_le_recapitulatif_ne_le_clot_pas(self, pizzeria):
        debut, fin = self.RECAP[1].split("au nom de")
        suite = _dit(("A", "Vous m'entendez ? " + debut), ("C", "Allô"), ("A", "au nom de" + fin), ("C", "Oui"))
        assert _creer(pizzeria, echanges=suite)["status"] == "confirmed"

    @pytest.mark.parametrize("mot", ["Pardon, oui", "Oui, bien entendu", "J'ai compris, c'est bon", "Hein oui"])
    def test_une_vraie_reponse_reste_une_reponse(self, pizzeria, mot):
        assert _creer(pizzeria, echanges=_dit(self.RECAP, ("C", mot)))["status"] == "confirmed"

    def test_un_pardon_au_milieu_du_recapitulatif_ne_le_coupe_pas(self, pizzeria):
        debut, fin = self.RECAP[1].split("au nom de")
        suite = _dit(("A", debut), ("C", "Pardon"), ("A", "au nom de" + fin), ("C", "Oui"))
        assert _creer(pizzeria, echanges=suite)["status"] == "confirmed"

    def test_l_accord_d_une_table_ne_vaut_pas_pour_une_commande(self, pizzeria):
        table = {"customer_name": "Durand", "date": "2030-03-05", "time": "19:35", "party_size": 2}
        echanges = _dit(("O", accord.refus(table)), ("A", "On y va ?"), ("C", "Oui"))
        assert accord.donne(echanges, table) and "error" in _creer(pizzeria, echanges=echanges)


class TestAvantLOuverture:
    def test_prete_a_l_ouverture_si_le_restaurant_est_ferme(self, pizzeria, horloge_fixe):
        horloge_fixe(18, 23)
        recap = _outil(pizzeria, "check_order", items=DEUX, customer_name="Durand", time="19:00")["recapitulatif"]
        assert "prêt à l'ouverture, à dix-neuf heures, c'est bien ça ?" in recap
        # Le serveur reconnaît sa propre phrase, et la redit pareil une fois enregistrée.
        rendu = _creer(pizzeria, time="19:00", echanges=_dit(("A", recap), ("C", "Oui")))
        assert "prêt à l'ouverture, à dix-neuf heures." in rendu["consigne"]

    @pytest.mark.parametrize("maintenant,heure", [((18, 23), "19:30"), ((14, 0), "19:00"), ((19, 0), "19:30")])
    def test_sinon_vers_telle_heure(self, pizzeria, horloge_fixe, maintenant, heure):
        horloge_fixe(*maintenant)
        recap = _outil(pizzeria, "check_order", items=DEUX, customer_name="Durand", time=heure)["recapitulatif"]
        assert "prêt vers dix-neuf heures" in recap and "ouverture" not in recap

    def test_sans_horaires_rien_n_est_suppose(self, pizzeria, horloge_fixe):
        tenant = tenants.update_tenant(pizzeria.id, opening_hours=None)
        horloge_fixe(18, 23)
        assert "prêt vers" in _outil(tenant, "check_order", items=DEUX, time="19:00")["recapitulatif"]


class TestAnnuler:
    def test_la_sienne_tant_qu_elle_est_nouvelle(self, pizzeria):
        _creer(pizzeria)
        assert "Aucune commande" in _outil(pizzeria, "cancel_order", numero=AUTRE, order_number=1)["error"]
        assert "Aucune commande" in _outil(pizzeria, "cancel_order", numero=None, order_number=1)["error"]
        assert _outil(pizzeria, "cancel_order")["status"] == "cancelled"
        assert tenant_envois[pizzeria.id][-1][0] == "commande_annulee"
        assert "Aucune commande" in _outil(pizzeria, "cancel_order")["error"]

    def test_un_autre_numero_dicte_se_confirme_d_abord(self, pizzeria):
        _creer(pizzeria)
        assert "n° 1" in _outil(pizzeria, "cancel_order", order_number=7)["error"]
        assert commandes.a_l_ecran(pizzeria.id)[0]["cancelled_at"] is None

    def test_celle_d_hier_n_est_plus_en_cours(self, pizzeria, horloge_fixe):
        _creer(pizzeria)
        with db.get_conn() as conn:
            conn.execute("UPDATE commandes SET created_at = '2030-03-05T18:00:00Z'")
        horloge_fixe(12, 0, jour=6)
        assert commandes.de_l_appelant(pizzeria.id, CLIENT, None) == []
        horloge_fixe(0, 10, jour=6)          # minuit passé, prise dans la soirée : elle l'est encore
        assert len(commandes.de_l_appelant(pizzeria.id, CLIENT, None)) == 1

    def test_une_commande_commencee_ne_s_annule_plus(self, pizzeria):
        _creer(pizzeria)
        c = commandes.a_l_ecran(pizzeria.id)[0]
        commandes.changer_d_etape(pizzeria.id, c["id"], "nouvelle", "en_preparation")
        assert "déjà commencé" in _outil(pizzeria, "cancel_order")["error"]
        assert commandes.lire(pizzeria.id, c["id"])["cancelled_at"] is None

    def test_plusieurs_on_demande_laquelle(self, pizzeria):
        _creer(pizzeria)
        _creer(pizzeria, time="20:30")
        _creer(pizzeria, items=[{"dish": "Margherita", "quantity": 1}])
        rendu = _outil(pizzeria, "cancel_order")
        assert [c["order_number"] for c in rendu["commandes"]] == [1, 2]
        assert _outil(pizzeria, "cancel_order", order_number=2)["order_number"] == 2

    def test_un_appel_masque_annule_celle_de_cet_appel(self, pizzeria):
        appel = calls.start_call("CA-masque", pizzeria.id, None)
        _creer(pizzeria, numero=None, callback_number="0645750588", call_id=appel)
        assert _outil(pizzeria, "cancel_order", numero=None, call_id=appel)["status"] == "cancelled"

    def test_la_commande_du_voisin_reste(self, pizzeria, voisin):  # noqa: F811
        _creer(pizzeria)
        chez_lui = tenants.update_tenant(voisin[0].id, commandes_actives=1)
        assert "Aucune commande" in _outil(chez_lui, "cancel_order", order_number=1)["error"]


class TestAnnonce:
    def test_une_commande_annoncee_sans_trace_se_voit(self):
        dit = _dit(("A", "Votre commande est bien enregistrée."))
        assert annonce.sans_trace(dit, [])
        assert not annonce.sans_trace(dit, [{"nom": "create_order", "resultat": '{"status": "confirmed"}'}])
        assert annonce.sans_trace(dit, [{"nom": "create_order", "resultat": '{"error": "x"}'}])
        assert annonce.sans_trace(dit, [{"nom": "check_order", "resultat": '{"status": "ok"}'}])


    def test_une_reservation_passee_n_est_pas_une_annonce(self):
        assert not annonce.phrase_d_annonce("Votre réservation est passée, elle était pour hier.")
        assert annonce.phrase_d_annonce("Votre commande est bien passée.")

    def test_une_commande_changee_puis_refusee_ne_s_explique_plus(self):
        bien, refus = '{"status": "confirmed"}', '{"error": "x"}'
        faits = [{"nom": "create_order", "resultat": bien, "tour": 0}, {"nom": "cancel_order", "resultat": bien, "tour": 2},
                 {"nom": "create_order", "resultat": refus, "tour": 2}]
        dit = _dit(("A", "C'est enregistré."), ("C", "Changez-la"), ("A", "Je vérifie."))
        assert not annonce.expliquee(faits)
        assert not annonce.sans_trace(dit, faits)            # l'annonce d'avant était vraie
        assert annonce.sans_trace(dit + _dit(("A", "C'est enregistré.")), faits)
        assert annonce.expliquee(faits + [{"nom": "take_message", "resultat": '{"status": "recorded"}'}])
        # Un refus sans annulation avant (un doublon) : la première commande tient toujours.
        assert annonce.expliquee([faits[0], faits[2]])


class TestGptLive:
    REPOSE = ("Rien n'est enregistré. Ne dis surtout pas que c'est fait. Pose cette seule question au client, "
              f"dans sa langue : « {TestAccord.RECAP[1]} » Quand il aura répondu oui, confie de nouveau ce travail.")

    def _appel(self, tenant, envoyes):
        class Session:
            async def send(self, message):
                envoyes.append(json.loads(message)["content"])

        return live.Appel(None, Session(), "MZ", "CA", tenant, CLIENT, None, "PROMPT")

    def test_apres_une_annonce_a_tort_la_voix_pose_le_recapitulatif(self, pizzeria):
        envoyes: list = []
        appel = self._appel(pizzeria, envoyes)

        async def raisonner():
            await appel._executer("create_order", {"items": DEUX, "customer_name": "Durand", "time": "19:35"}, "")
            return "Il me manque son accord."

        appel._raisonner = raisonner
        asyncio.run(appel._enregistrer_apres_reprise({"outils": []}))
        assert envoyes == [TestAccord.RECAP[1]]
        assert appel._refus_d_accord is not None

    def test_un_refus_annonce_comme_fait_repose_la_question(self, pizzeria):
        """Appel 351, le 30/12/2026, en espagnol : la soupe avait été traduite, le serveur a refusé, le
        cerveau a rendu « C'est enregistré », et la voix a fait rappeler le client. Elle redit le
        récapitulatif, et la réponse suffit alors, dans toutes les langues."""
        envoyes: list = []
        appel = self._appel(pizzeria, envoyes)
        commande = {"items": DEUX, "customer_name": "Durand", "time": "19:35"}

        async def raisonner(durees=None):
            await appel._executer("create_order", commande, "")
            return "C'est enregistré, à tout à l'heure. Vous réglez sur place."

        appel._raisonner = raisonner
        asyncio.run(appel._travail_delegue("d1"))
        assert envoyes == [self.REPOSE] and appel.delegations[0]["dementi"] is True
        for role, texte in (("assistant", "Repaso: dos pizzas, veintitrés euros, a nombre de Durand, ¿está bien?"),
                            ("user", "Sí, muy bien")):
            appel._noter_fragment(role, {"delta": texte})
        asyncio.run(appel._travail_delegue("d2"))
        assert [c["customer_name"] for c in commandes.a_l_ecran(pizzeria.id)] == ["Durand"]
        assert "C'est enregistré" in envoyes[1]

    @pytest.mark.parametrize("rendu", ["C'est enregistré.", ""])
    def test_une_table_refusee_se_repose_aussi(self, pizzeria, rendu):
        """Y compris quand le cerveau ne rend rien après le refus : ce n'est pas une panne."""
        envoyes: list = []
        appel = self._appel(pizzeria, envoyes)
        table = {"customer_name": "Durand", "date": "2030-03-06", "time": "20:00", "party_size": 2}

        async def raisonner(durees=None):
            appel.outils_appeles.append({"nom": "create_reservation", "arguments": table, "tour": 0,
                                         "resultat": json.dumps({"error": accord.refus(table)})})
            return rendu

        appel._raisonner = raisonner
        asyncio.run(appel._travail_delegue("d1"))
        assert envoyes == [live.Appel._a_reposer(accord.question(table))]

    def test_la_question_n_est_reposee_qu_une_fois(self, pizzeria):
        envoyes: list = []
        appel = self._appel(pizzeria, envoyes)

        async def raisonner(durees=None):
            await appel._executer("create_order", {"items": DEUX, "customer_name": "Durand", "time": "19:35"}, "")
            return "C'est enregistré."

        appel._raisonner = raisonner
        for travail in ("d1", "d2"):
            asyncio.run(appel._travail_delegue(travail))
        assert envoyes[0] == self.REPOSE and "n'a pas pu être enregistrée" in envoyes[1]
        assert commandes.a_l_ecran(pizzeria.id) == []

    def test_les_constats_parlent_de_commande(self, pizzeria):
        appel = self._appel(pizzeria, [])
        assert "la réservation ou la commande n'existe pas encore" in appel._dementi("C'est enregistré.")
        appel.reprises.append({"tour": 0})
        assert "create_order" in appel._demande_au_cerveau()
        sans = self._appel(replace(pizzeria, commandes_actives=False), [])
        sans.reprises.append({"tour": 0})
        assert "create_order" not in sans._demande_au_cerveau()

    def test_chaque_ecriture_a_sa_phrase(self):
        assert set(annonce._ECRIVENT) <= set(live._FAIT)


class TestDansLAdmin:
    def test_la_fiche_de_l_appel_mene_a_la_commande(self, pizzeria, resto):  # noqa: F811
        appel = calls.start_call("CA-fiche", pizzeria.id, CLIENT)
        _creer(pizzeria, call_id=appel)
        client = _client(resto[1].email, MDP)
        page = client.get(f"/admin/calls/{appel}").text
        assert "Commande à emporter n° 1" in page and "23,00 €" in page and "chip-good\">Commande<" in page
        assert "Commande<" in client.get("/admin/calls").text
        assert [c["id"] for c in calls.list_calls(pizzeria.id, outcome="commande")] == [appel]
        assert calls.list_calls(pizzeria.id, outcome="info") == []


class TestLeCalcul:
    @pytest.mark.parametrize("texte, plat, dit", [
        ("una sopa de cebolla y una Coca-Cola", "Soupe à l'oignon", True),
        ("dos sopas", "Soupe à l'oignon", True), ("un boeuf bourguignon", "Bœuf bourguignon", True),
        ("a roast chicken", "Poulet rôti", True), ("un'insalata", "Salade", True),
        ("una ensalada", "Soupe à l'oignon", False), ("a roast chicken", "Canard rôti", False),
        ("un pollo", "Bœuf bourguignon", False)])
    def test_un_plat_traduit_reste_ce_plat(self, texte, plat, dit):
        assert dits.plats_dits(texte, [plat]) is dit

    @pytest.mark.parametrize("n,mots", [(0, "zéro"), (21, "vingt et un"), (71, "soixante et onze"),
                                        (80, "quatre-vingts"), (91, "quatre-vingt-onze"), (100, "cent"),
                                        (200, "deux cents"), (215, "deux cent quinze"), (1000, "1000")])
    def test_en_lettres(self, n, mots):
        assert a_emporter.en_lettres(n) == mots

    @pytest.mark.parametrize("texte,total,dit", [
        ("trente et un euros cinquante", 3150, True), ("31,50 €", 3150, True), ("31€50", 3150, True),
        ("thirty-one euros and fifty cents", 3150, True), ("neuf euros zéro cinq", 905, True),
        ("trente et un euros", 3150, False), ("trente et un euros cinquante", 3100, False),
        ("31,00 €", 3100, True), ("cent trente et un euros", 3100, False), ("vingt heures", 2000, False),
        ("trente et un euros, deux tiramisu", 3100, True),
        # Relecture du 23/12/2026 : la fin d'un nombre, des centimes qui sont une heure…
        ("vingt-cinq euros", 500, False), ("soixante-douze euros", 1200, False), ("twenty-five euros", 500, False),
        ("vingt-trois euros, dix-neuf heures trente-cinq", 2300, True), ("23 €, 19 h 35", 2300, True),
        ("€23, ready at 7:35 p.m.", 2300, True), ("€31.50 for Smith", 3150, True), ("thirty-one fifty, for Smith", 3150, True),
        ("vingt-trois euros dix-neuf heures", 2300, True), ("one hundred and five euros", 10500, True),
        ("total twenty-three euros, for Smith, ready around three fifty p.m.", 2300, True),
        ("deux Margherita à onze euros cinquante", 2300, False)])
    def test_total_dit(self, texte, total, dit):
        assert dits.total_dit(texte, total) is dit

    @pytest.mark.parametrize("texte,heure,dit", [
        ("prêt vers dix-neuf heures trente-cinq", "19:35", True), ("prêt à 19h35", "19:35", True),
        ("prêt à 19:35", "19:35", True), ("pour vingt et une heures", "21:00", True),
        ("ready at seven thirty-five", "19:35", True), ("huit heures moins vingt-cinq", "19:35", True),
        ("à midi et quart", "12:15", True), ("à sept heures et demie", "19:30", True),
        ("vingt-trois euros, vers vingt et une heures", "19:35", False),
        ("vingt-deux heures", "14:00", False), ("vingt euros", "20:00", False),
        ("dix-neuf euros", "19:00", False),
        ("two margheritas, twenty-three euros, for Smith, is that right?", "14:00", False),
        ("six Margherita, c'est correct ?", "18:30", False), ("vingt heures quinze", "20:45", False),
        ("vers vingt heures", "20:05", True), ("ready at 7 PM", "19:00", True), ("at 7 a.m.", "19:00", False),
        ("ready around three fifty p.m.", "15:50", True), ("ready around fifteen fifty", "15:50", True),
        ("half past seven", "19:30", True), ("at a quarter to eight", "19:45", True), ("7:35 PM", "19:35", True),
        ("ready around seven oh five", "19:05", True), ("minuit vingt", "00:20", True), ("minuit moins dix", "00:20", False),
        ("twenty-three euros, ready by eight", "20:00", True), ("prêt vers 15 h", "15:00", True)])
    def test_heure_dite(self, texte, heure, dit):
        assert dits.heure_dite(texte, heure) is dit

    def test_chaque_heure_se_reconnait_dans_son_propre_recapitulatif(self):
        for minute in range(0, 24 * 60, 5):
            heure = f"{minute // 60:02d}:{minute % 60:02d}"
            assert dits.heure_dite(a_emporter.recapitulatif([], 1200, heure, "Durand"), heure), heure

    def test_les_totaux_et_les_heures_en_anglais(self):
        for total in range(100, 40000, 35):
            e, c = divmod(total, 100)
            phrase = (f"Two pizzas, {dits._en_anglais(e)} euros" + (f" and {dits._en_anglais(c)} cents" if c else "")
                      + ", for Smith, ready around seven thirty-five p.m., is that right?")
            assert dits.montants(phrase) == {total} and dits.heures(phrase) == {19 * 60 + 35}, phrase
        for minute in range(0, 24 * 60, 5):
            h, m = divmod(minute, 60)
            phrase = f"ready around {h % 12 or 12}:{m:02d} {'p.m.' if h > 11 else 'a.m.'}, is that right?"
            assert dits.heures(phrase) == {minute}, phrase

    def test_chaque_total_se_reconnait_dans_son_propre_recapitulatif(self):
        for total in range(100, 40000, 35):
            phrase = a_emporter.recapitulatif([], total, "20:00", "Durand")
            assert dits.total_dit(phrase, total), phrase


def test_un_message_reste_possible_quand_les_commandes_sont_allumees(pizzeria):
    assert _outil(pizzeria, "take_message", subject="Livraison")["status"] == "recorded"
    assert messages.count_pending(pizzeria.id) == 1


class TestLaRecetteAutomatique:
    def test_la_carte_d_essai_donne_les_totaux_attendus(self, resto):  # noqa: F811
        from app.recette import etage1, scenarios

        etage1._regler_les_commandes(resto[0].id, True)
        etage1._regler_les_commandes(resto[0].id, True)   # deux scénarios de suite, une carte
        for s in scenarios.COMMANDES:
            if s.commande:
                etage1._regler_les_commandes(resto[0].id, True, s.boissons)
                _, total = carte.chiffrer(carte.lister(resto[0].id), [
                    {"plat": p, "quantite": q} for p, q in s.commande["plats"].items()])
                assert total == s.commande["total"], s.cle
        for boissons in (True, False):         # en vente pour K19 et K20, jamais pour les autres
            etage1._regler_les_commandes(resto[0].id, True, boissons)
            assert carte.a_des_boissons(carte.lister(resto[0].id)) is boissons
        etage1._regler_les_commandes(resto[0].id, False)
        tenant = tenants.get_by_id(resto[0].id)
        assert not tenant.commandes_actives and tenant.opening_hours

    def test_le_verdict_lit_la_commande_en_base(self):
        from app.recette import scenarios, verdicts

        s = scenarios.par_cle("k6")
        appel = {"id": 1, "status": "completed", "ended_at": "x", "journal": "{}", "transcript": json.dumps(
            [{"role": "assistant", "content": "C'est enregistré, au nom de Durand."}])}
        bonne = {"numero": 1, "customer_name": "Durand", "total": 2900, "cancelled_at": None,
                 "lignes": [{"nom": "Margherita", "quantite": 2}, {"nom": "Tiramisu", "quantite": 1}]}
        assert verdicts.juger(s, appel, [], [bonne])[0] == verdicts.OK
        for fausse in ([], [bonne, bonne], [{**bonne, "total": 2300}], [{**bonne, "cancelled_at": "x"}],
                       [{**bonne, "customer_name": "Petit"}], [{**bonne, "lignes": bonne["lignes"][:1]}]):
            assert verdicts.juger(s, appel, [], fausse)[0] == verdicts.ECHEC
        assert verdicts.juger(s, {**appel, "transcript": "[]"}, [], [bonne])[0] == verdicts.ECHEC
        assert verdicts.juger(scenarios.par_cle("k8"), appel, [], [bonne])[0] == verdicts.ECHEC
