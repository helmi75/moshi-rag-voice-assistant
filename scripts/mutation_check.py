#!/usr/bin/env python3
"""Vérifie que les garde-fous critiques sont RÉELLEMENT tenus par un test.

Une suite verte ne prouve rien : elle resterait verte si la protection disparaissait,
tant qu'aucun test ne la vise. Ce script retire volontairement chaque garde-fou, relance
les tests concernés, et exige qu'ils passent au ROUGE. Un garde-fou qui survit à sa
mutation est protégé par un test décoratif — c'est le résultat utile de ce script.

Les cinq mutations ci-dessous ne sont pas choisies au hasard : chacune reproduit une
panne réellement survenue, ou qui serait passée inaperçue parce qu'elle est SILENCIEUSE
(aucune exception, aucun journal — seul l'appelant l'entend).

    python3 scripts/mutation_check.py                # docker en local, natif en CI
    python3 scripts/mutation_check.py --runner native

⚠️ Le script modifie des fichiers source puis les restaure. Il refuse donc de démarrer
si des fichiers SUIVIS sont modifiés, et vérifie l'arbre après restauration.
"""
import argparse
import os
import signal
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


@dataclass
class GardeFou:
    nom: str
    fichier: str
    avant: str  # doit apparaître EXACTEMENT une fois
    apres: str
    tests: list[str]
    k: str
    panne: str
    mordu: bool | None = field(default=None)


GARDE_FOUS = [
    GardeFou(
        nom="Réservations sur les tables : une table prise n'est pas redonnée",
        fichier="api/app/placement.py",
        avant='libres = [t for t in tables if t["id"] not in prises and t["places"] >= resa["party_size"]]',
        apres='libres = [t for t in tables if t["places"] >= resa["party_size"]]',
        tests=["test_placement.py"],
        k="meme_seconde",
        panne="deux réservations recevraient la même table à la même heure",
    ),
    GardeFou(
        nom="Réservations sur les tables : une panne du plan ne perd pas la réservation",
        fichier="api/app/placement.py",
        avant="    except Exception as exc:",
        apres="    except ZeroDivisionError as exc:",
        tests=["test_placement.py"],
        k="panne_du_plan",
        panne="un défaut du plan ferait échouer une réservation en plein appel",
    ),
    GardeFou(
        nom="Réservations sur les tables : « Pas venu » sur des clients déjà installés",
        fichier="api/app/placement.py",
        avant='if resa["installee_at"] and not resa["liberee_at"] and not partis:',
        apres="if False:",
        tests=["test_placement.py"],
        k="installes_entre_temps",
        panne="la table de clients assis serait redonnée à d'autres",
    ),
    GardeFou(
        nom="Réservations sur les tables : la réservation d'un autre établissement",
        fichier="api/app/placement.py",
        avant='conn.execute("SELECT * FROM reservations WHERE id = ? AND tenant_id = ?",',
        apres='conn.execute("SELECT * FROM reservations WHERE id = ? AND ? IS NOT NULL",',
        tests=["test_placement.py"],
        k="voisin",
        panne="un restaurateur libérerait ou déplacerait les clients d'un autre",
    ),
    GardeFou(
        nom="Réservations sur les tables : la table d'un autre établissement",
        fichier="api/app/placement.py",
        avant="if not set(voulues) <= siennes.keys():",
        apres="if False and not set(voulues) <= siennes.keys():",
        tests=["test_placement.py"],
        k="voisin",
        panne="une réservation tiendrait une table chez un autre restaurant",
    ),
    GardeFou(
        nom="Plan de salle : une table ne se lit que par son établissement",
        fichier="api/app/salle.py",
        avant='"JOIN salle_espaces e ON e.id = o.espace_id WHERE o.id = ? AND e.tenant_id = ?",',
        apres='"JOIN salle_espaces e ON e.id = o.espace_id WHERE o.id = ? AND ? IS NOT NULL",',
        tests=["test_salle.py"],
        k="voisin",
        panne="un restaurateur déplacerait ou supprimerait les tables d'un autre",
    ),
    GardeFou(
        nom="Plan de salle : un espace ne se lit que par son établissement",
        fichier="api/app/salle.py",
        avant='conn.execute("SELECT * FROM salle_espaces WHERE id = ? AND tenant_id = ?",',
        apres='conn.execute("SELECT * FROM salle_espaces WHERE id = ? AND ? IS NOT NULL",',
        tests=["test_salle.py"],
        k="voisin",
        panne="un restaurateur ajouterait des tables chez un autre",
    ),
    GardeFou(
        nom="Annuler une table : pas sans la réponse du client",
        fichier="api/app/llm.py",
        avant='            if not accord.annulation_donnee(echanges, chose, autres):',
        apres='            if False:  # mutation',
        tests=["test_annulation_confirmee.py"],
        k="appel_331_ne_l_annule_plus",
        panne="appel 331 : « annulez l'autre commande » annule la table d'une autre personne",
    ),
    GardeFou(
        nom="Annuler une commande : pas sans la réponse du client",
        fichier="api/app/a_emporter.py",
        avant='    if not accord.annulation_donnee(echanges, chose, [',
        apres='    if False and not accord.annulation_donnee(echanges, chose, [',
        tests=["test_annulation_confirmee.py"],
        k="sans_question_rien",
        panne="une commande en cuisine serait annulée sans que le client l'ait confirmé",
    ),
    GardeFou(
        nom="Annuler : la question doit désigner celle-là, pas une autre",
        fichier="api/app/accord.py",
        avant='reperes > rival or (reperes == rival and (refuse or not autres))',
        apres='reperes >= 0 or (reperes == rival and (refuse or not autres))',
        tests=["test_annulation_confirmee.py"],
        k="laquelle or qu_on_a_nommee",
        panne="entre deux commandes du même numéro, la mauvaise serait annulée",
    ),
    GardeFou(
        nom="Annuler : un non garde la table",
        fichier="api/app/accord.py",
        avant='accorde = _accepte(texte, chose["nature"])',
        apres='accorde = True',
        tests=["test_annulation_confirmee.py"],
        k="question_qui_la_nomme",
        panne="« Non, gardez-la » annulerait la table",
    ),
    GardeFou(
        nom="Annuler : un même « oui » ne sert qu'une fois",
        fichier="api/app/voice/live.py",
        avant='                self._annulations.append((len(self.fragments), str(resultat)))',
        apres='                pass  # mutation',
        tests=["test_annulation_confirmee.py"],
        k="un_oui_ne_sert",
        panne="« oui » à l'annulation de samedi annulerait aussi la table de dimanche",
    ),
    GardeFou(
        nom="Remplacer une commande : seulement la sienne",
        fichier="api/app/commandes.py",
        avant='"AND cancelled_at IS NULL AND (customer_phone = ? OR call_id = ?)",',
        apres='"AND cancelled_at IS NULL AND (? IS NOT NULL OR ? IS NULL)",',
        tests=["test_annulation_confirmee.py"],
        k="base_refuse_celle",
        panne="changer sa commande annulerait celle d'un autre client",
    ),
    GardeFou(
        nom="Remplacer une commande : jamais celle d'un autre nom",
        fichier="api/app/a_emporter.py",
        avant='    if nom and not (call_id is not None and trouvee["call_id"] == call_id)',
        apres='    if False and not (call_id is not None and trouvee["call_id"] == call_id)',
        tests=["test_annulation_confirmee.py"],
        k="autre_personne",
        panne="appel 330 : la commande d'un proche, passée du même téléphone, disparaîtrait",
    ),
    GardeFou(
        nom="Commande au téléphone : « Comment ? » n'est pas un accord",
        fichier="api/app/accord.py",
        avant='if "total" in demande and _question_posee(propos) and _fait_repeter(texte):',
        apres='if False and "total" in demande and _question_posee(propos) and _fait_repeter(texte):',
        tests=["test_commande_vocale.py"],
        k="faire_repeter",
        panne="une commande partirait en cuisine alors que le client n'a pas compris le total",
    ),
    GardeFou(
        nom="Commande au téléphone : après un refus, la question doit redire le total",
        fichier="api/app/accord.py",
        avant='or dits.nombre_dit(propos, demande["total"])):',
        apres='or True):',
        tests=["test_commande_vocale.py"],
        k="une_question_suffit",
        panne="« Autre chose ? », « Non merci » enverrait une commande en cuisine",
    ),
    GardeFou(
        nom="Commande au téléphone : pas sans l'accord du client",
        fichier="api/app/a_emporter.py",
        avant='    if not accord.donne(echanges, demande):',
        apres='    if False and not accord.donne(echanges, demande):',
        tests=["test_commande_vocale.py"],
        k="sans_recapitulatif",
        panne="une commande partirait en cuisine sans que le client l'ait confirmée",
    ),
    GardeFou(
        nom="Commande au téléphone : l'accord porte sur le total ET l'heure",
        fichier="api/app/accord.py",
        avant='    return (dits.total_dit(total, demande["total"]) and dits.heure_dite(heure, demande["time"])',
        apres='    return ((dits.total_dit(total, demande["total"]) or dits.heure_dite(heure, demande["time"]))',
        tests=["test_commande_vocale.py"],
        k="porte_le_total",
        panne="le client dirait oui à un autre montant que celui enregistré",
    ),
    GardeFou(
        nom="Commande au téléphone : refusée si l'option est éteinte",
        fichier="api/app/a_emporter.py",
        avant='    if not tenant.commandes_actives:\n        return _refus(',
        apres='    if False and not tenant.commandes_actives:\n        return _refus(',
        tests=["test_commande_vocale.py"],
        k="refuse_quand_meme",
        panne="une commande arriverait chez un restaurant qui n'a pas d'écran",
    ),
    GardeFou(
        nom="Commande au téléphone : la fermeture se dit avant de noter un plat",
        fichier="api/app/a_emporter.py",
        avant='    if not possible:\n',
        apres='    if False and not possible:\n',
        tests=["test_commande_vocale.py"],
        k="jour_ferme_elle_le_dit",
        panne="appel 343 : le client dicte toute sa commande, puis apprend que c'est fermé",
    ),
    GardeFou(
        nom="Commande au téléphone : la suspension vaut pour l'appel en cours",
        fichier="api/app/a_emporter.py",
        avant='    tenant = await db.hors_boucle(fiches.get_by_id, tenant.id) or tenant\n',
        apres='',
        tests=["test_commande_vocale.py"],
        k="suspendre_vaut",
        panne="la cuisine recevrait encore des commandes après les avoir suspendues",
    ),
    GardeFou(
        nom="Écran des commandes : deux tablettes ne font avancer qu'une fois",
        fichier="api/app/commandes.py",
        avant='               WHERE id = ? AND tenant_id = ? AND statut = ? AND cancelled_at IS NULL""",',
        apres='               WHERE id = ? AND tenant_id = ? AND ? != \'\' AND cancelled_at IS NULL""",',
        tests=["test_ecran_commandes.py"],
        k="seconde_tablette",
        panne="une commande encore au four passerait en « Terminée »",
    ),
    GardeFou(
        nom="Écran des commandes : une étape ne change que dans son établissement",
        fichier="api/app/commandes.py",
        avant='               WHERE id = ? AND tenant_id = ? AND statut = ? AND cancelled_at IS NULL""",',
        apres='               WHERE id = ? AND ? > 0 AND statut = ? AND cancelled_at IS NULL""",',
        tests=["test_ecran_commandes.py"],
        k="voisin",
        panne="un restaurateur ferait avancer la commande d'un autre par son numéro",
    ),
    GardeFou(
        nom="Écran des commandes : une commande ne s'annule que dans son établissement",
        fichier="api/app/commandes.py",
        avant='            "UPDATE commandes SET cancelled_at = ? WHERE id = ? AND tenant_id = ? "',
        apres='            "UPDATE commandes SET cancelled_at = ? WHERE id = ? AND ? > 0 "',
        tests=["test_ecran_commandes.py"],
        k="voisin",
        panne="un restaurateur annulerait la commande d'un autre par son numéro",
    ),
    GardeFou(
        nom="Commandes : le prix vient de la carte",
        fichier="api/app/carte.py",
        avant='            "prix": article["prix"] + sum(o["supplement"] for o in options),',
        apres='            "prix": demande.get("prix", article["prix"]),',
        tests=["test_carte.py"],
        k="total_vient_de_la_carte",
        panne="le modèle, donc l'appelant, fixerait le prix de sa commande",
    ),
    GardeFou(
        nom="Commandes : un plat hors carte est refusé",
        fichier="api/app/carte.py",
        avant="        article = connus.get(cle(demande.get(\"plat\")))",
        apres="        article = connus.get(cle(demande.get(\"plat\"))) or articles[0]",
        tests=["test_carte.py"],
        k="ce_que_le_serveur_refuse",
        panne="un plat inventé partirait en cuisine",
    ),
    GardeFou(
        nom="Carte : un plat ne se modifie que dans son établissement",
        fichier="api/app/carte.py",
        avant="        if article_id is not None and all(a[\"id\"] != article_id for a in existants):",
        apres="        if False:  # mutation",
        tests=["test_carte.py"],
        k="voisin",
        panne="l'identifiant d'un plat du voisin effacerait ses options",
    ),
    GardeFou(
        nom="Commandes : allumées par le super-admin seulement",
        fichier="api/app/admin/routes_tenants.py",
        avant="        champs[\"commandes_actives\"] = 1 if formulaire.get(\"commandes_actives\") else 0",
        apres="        pass\n    if True:  # mutation\n        champs[\"commandes_actives\"] = 1 if formulaire.get(\"commandes_actives\") else 0",
        tests=["test_carte.py"],
        k="n_allume_pas",
        panne="un restaurateur s'attribuerait une fonction qu'il n'a pas",
    ),
    GardeFou(
        nom="Voix hors catalogue → voix par défaut",
        fichier="api/app/voice/voices.py",
        avant="    return voix.id if voix is not None else default_id()",
        apres="    return (voix.id if voix is not None else voice_id) or default_id()  # mutation",
        tests=["test_voices.py", "test_greeting.py", "test_admin_voice.py"],
        k="hors_catalogue or outside_catalogue or ancienne_voix",
        panne="une voix inconnue ou une ancienne voix Moshi partirait chez Mistral, qui la refuse : phrases muettes",
    ),
    GardeFou(
        nom="`reasoning` emballé dans extra_body",
        fichier="api/app/voice/bot.py",
        avant='    return {"extra_body": {"reasoning": {"max_tokens": 0}}}',
        apres='    return {"reasoning": {"max_tokens": 0}}',
        tests=["test_voice_stream.py"],
        k="reasoning or Reasoning",
        panne="TypeError dans le SDK OpenAI → TOUS les appels muets (vécu le 30/07/2026)",
    ),
    GardeFou(
        nom="Fail-safe de l'interruption (seul « voix » désactive)",
        fichier="api/app/voice/bot.py",
        avant='    if os.getenv("INTERRUPTION", "mots").strip().lower() == "voix":',
        apres='    if os.getenv("INTERRUPTION", "mots").strip().lower() != "mots":',
        tests=["test_voice_stream.py"],
        k="interruption or valeur_inconnue or mode_mots or mode_voix",
        panne="une faute de frappe ramènerait les coupures sur bruit sans le dire",
    ),
    GardeFou(
        nom="`keyterm` (et non `keywords`) pour nova-3",
        fichier="api/app/voice/bot.py",
        avant='    if model.startswith("nova-3"):',
        apres='    if False:  # mutation',
        tests=["test_deepgram_stt.py"],
        k="nova3 or nova2 or default_model or keyword",
        panne="HTTP 400 de Deepgram → le STT ne démarre pas, tous les appels muets",
    ),
    GardeFou(
        nom="Scoping tenant (resolve_tenant)",
        fichier="api/app/admin/deps.py",
        avant="        if tenant_id is not None and tenant_id != user.tenant_id:",
        apres="        if False:  # mutation",
        tests=["test_admin_security.py"],
        k="cloisonnement or atteint",
        panne="un restaurateur agirait sur les réglages d'un autre établissement",
    ),
    GardeFou(
        nom="Scoping des objets (check_tenant_access)",
        fichier="api/app/admin/deps.py",
        avant="    if not user.is_superadmin and tenant_id != user.tenant_id:",
        apres="    if False:  # mutation",
        tests=["test_admin_security.py", "test_admin_v3.py"],
        k="cloisonnement or atteint or leak",
        panne="un restaurateur lirait les réservations et appels d'un autre",
    ),
    GardeFou(
        nom="Vérification du jeton CSRF",
        fichier="api/app/admin/deps.py",
        avant="    if not expected or not hmac.compare_digest(expected, provided):",
        apres="    if False:  # mutation",
        tests=["test_admin_security.py"],
        k="csrf",
        panne="un site tiers ferait agir un restaurateur connecté à son insu",
    ),
    GardeFou(
        nom="Limitation des tentatives de connexion",
        fichier="api/app/admin/routes_auth.py",
        avant="    attente = throttle.bloque(request)",
        apres="    attente = 0  # mutation",
        tests=["test_admin_security.py"],
        k="force_brute or tentatives or reessayer or adresse",
        panne="grignotage illimité du mot de passe admin depuis Internet",
    ),
    GardeFou(
        nom="Cloisonnement des établissements",
        fichier="api/app/admin/routes_reservations.py",
        avant="    return {t.id: t.name for t in tenants.list_all()} if user.is_superadmin else {}",
        apres="    return {t.id: t.name for t in tenants.list_all()}",
        tests=["test_admin_v3.py"],
        k="leak or scoping",
        panne="un restaurateur verrait le nom des autres établissements",
    ),
    # --- Supervision (#24) ----------------------------------------------------
    # Une supervision est le garde-fou le plus facile à rendre décoratif : elle a
    # l'air de fonctionner tant qu'on ne provoque pas la panne. Les trois mutations
    # suivantes coupent le fil de l'alarme à trois endroits différents.
    GardeFou(
        nom="La sonde renvoie 503 en panne (sinon l'alerte ne part jamais)",
        fichier="api/app/main.py",
        avant='    code = 503 if etat["niveau"] == supervision.PANNE else 200',
        apres="    code = 200  # mutation",
        tests=["test_supervision.py"],
        k="503 or sonde",
        panne="la sonde répondrait 200 en pleine panne : surveillance parfaitement muette",
    ),
    GardeFou(
        nom="/metrics exige son jeton (ASSISTANTE-156)",
        fichier="api/app/main.py",
        avant='    if not hmac.compare_digest(f"Bearer {attendu}".encode(), fourni.encode()):',
        apres="    if False:  # mutation",
        tests=["test_metriques.py"],
        k="jeton or session",
        panne="n'importe qui lirait le trafic de chaque client et le nom de tous les établissements",
    ),
    GardeFou(
        nom="Le verdict global est le PIRE des contrôles",
        fichier="api/app/supervision.py",
        avant='    return max(niveaux, key=lambda n: _RANG.get(n, 0)) if niveaux else OK',
        apres="    return OK  # mutation",
        tests=["test_supervision.py"],
        k="pire or verdict or sonde or ecran",
        panne="un contrôle rouge noyé dans huit verts : tout resterait au vert",
    ),
    GardeFou(
        nom="Détection des appels muets",
        fichier="api/app/supervision.py",
        avant='    return any(t.get("role") == "assistant" and _sans_decor(t.get("content"), decor)',
        apres='    return True or any(t.get("role") == "assistant" and _sans_decor(t.get("content"), decor)',
        tests=["test_supervision.py"],
        k="muet",
        panne="la panne du 30/07 (appels sans un mot, tout en HTTP 200) redeviendrait invisible",
    ),
    # --- Facturation (#31) ----------------------------------------------------
    GardeFou(
        nom="La formule ne se choisit pas soi-même",
        fichier="api/app/admin/routes_tenants.py",
        avant="    if user.is_superadmin and plans.get(plan) is not None:",
        apres="    if plans.get(plan) is not None:  # mutation",
        tests=["test_quotas.py"],
        k="formule or choisit",
        panne="un restaurateur s'attribuerait la formule à 1 500 minutes : élévation de "
              "privilège qui ne ressemble pas à une faille, et qui coûte de l'argent",
    ),
    GardeFou(
        nom="Un plafond vient d'une formule réellement vendue",
        fichier="api/app/plans.py",
        avant="    choisie = getattr(tenant, \"plan\", None)\n    return get(choisie) or defaut()",
        apres="    return get(getattr(tenant, \"plan\", None)) or CATALOGUE[-1]  # mutation",
        tests=["test_quotas.py", "test_plans.py"],
        k="catalogue or inventee or defaut",
        panne="une valeur hors catalogue en base donnerait le plafond le plus généreux",
    ),
    # --- Données personnelles (#22) -------------------------------------------
    GardeFou(
        nom="La purge efface vraiment les transcriptions",
        fichier="api/app/rgpd.py",
        avant="                 AND (transcript IS NOT NULL OR summary IS NOT NULL\n"
              "                      OR journal IS NOT NULL)\"\"\",",
        apres="                 AND 1 = 0\"\"\",  # mutation",
        tests=["test_rgpd.py"],
        k="transcript or purge",
        panne="la durée de conservation annoncée deviendrait un mensonge : le registre "
              "dirait 30 jours et la base garderait tout",
    ),
    GardeFou(
        nom="L'accueil ne se prononce jamais sans la mention d'information",
        fichier="api/app/rgpd.py",
        avant="    return f\"{texte} {mention()}\".strip()",
        apres="    return texte  # mutation",
        tests=["test_rgpd.py"],
        k="mention",
        panne="l'appelant ignorerait qu'il parle à une machine et que ce qu'il dit est traité",
    ),
    # --- Modification par téléphone (#33) -------------------------------------
    GardeFou(
        nom="Une réservation n'est rendue qu'à son propriétaire",
        fichier="api/app/reservations.py",
        avant="                WHERE id = ? AND tenant_id = ? AND customer_phone = ? AND {ACTIVES}\"\"\",  # noqa: S608 — fragments du code, valeurs liées par ?\n            (reservation_id, tenant_id, phone),",
        apres="                WHERE id = ?\"\"\",  # mutation\n            (reservation_id,),",
        tests=["test_reservation_modification.py"],
        k="autre or masque or impossible",
        panne="l'assistante annulerait la réservation de quelqu'un d'autre sur un simple "
              "identifiant — incident qu'aucun journal ne rattrape",
    ),
    GardeFou(
        nom="Une annulation libère vraiment la table",
        fichier="api/app/reservations.py",
        avant='ACTIVES = "cancelled_at IS NULL"',
        apres='ACTIVES = "1 = 1"  # mutation',
        tests=["test_reservation_modification.py"],
        k="annul or libere or couverts",
        panne="une table annulée compterait encore : l'assistante refuserait un créneau "
              "pourtant libre, sans qu'aucune erreur n'apparaisse",
    ),
    GardeFou(
        nom="Le téléphone d'une réservation vient du réseau, pas du modèle",
        fichier="api/app/llm.py",
        avant='        couverts=tool_input["party_size"], telephone=(caller_number or "").strip() or None,',
        apres='        couverts=tool_input["party_size"], telephone=tool_input.get("customer_phone"),  # mutation',
        tests=["test_reservation_modification.py"],
        k="reseau or telephone",
        panne="l'appelant déciderait de qui il est, donc à quelles réservations il accède",
    ),
    GardeFou(
        nom="La recette automatique ne compose pas sous le seuil du solde Twilio",
        fichier="api/app/supervision.py",
        avant='    if valeur["solde"] < solde_twilio_seuil():',
        apres="    if False:  # mutation",
        tests=["test_recette.py"],
        k="sous_le_seuil",
        panne="les appels d'essai finissent de vider le compte : Twilio le suspend, et la "
              "ligne des restaurants ne prend plus un appel (12/10/2026)",
    ),
    GardeFou(
        nom="Un compte Twilio suspendu est une panne, pas un jeton à renouveler",
        fichier="api/app/supervision.py",
        avant="        if _MOTIF_INACTIF in message:",
        apres="        if False:  # mutation",
        tests=["test_supervision.py"],
        k="compte_suspendu",
        panne="ligne morte onze jours, et la supervision envoie chercher la panne dans le "
              "`.env` (12 au 23/10/2026)",
    ),
    GardeFou(
        nom="Une date qui ne tombe pas le jour dit par le client est refusée",
        fichier="api/app/llm.py",
        avant="    mauvais_jour = _pas_le_jour_dit(date_iso, jour_dit)",
        apres="    mauvais_jour = None  # mutation",
        tests=["test_jour_dit.py"],
        k="mardi_calcule or autre_jour",
        panne="« lundi » demandé, table notée le mardi : le client vient un jour où "
              "personne ne l'attend (vrai appel d'essai du 11/10/2026)",
    ),
    # --- Messages pris au téléphone (#32) -------------------------------------
    GardeFou(
        nom="Une promesse de rappel laisse toujours une trace",
        fichier="api/app/llm.py",
        avant="            messages.create_message,",
        apres="            (lambda **champs: 1),  # mutation",
        tests=["test_messages.py"],
        k="enregistre or masque or trace",
        panne="l'assistante annoncerait un rappel que personne n'aurait noté — le "
              "défaut relevé dans 5 vrais appels sur 10 avant que cet outil n'existe",
    ),
    GardeFou(
        nom="Les messages tombent sous la purge comme le reste",
        fichier="api/app/rgpd.py",
        avant="               WHERE created_at < ? AND details IS NOT NULL\"\"\",",
        apres="               WHERE 0 AND created_at < ? AND details IS NOT NULL\"\"\",",
        tests=["test_messages.py"],
        k="purge",
        panne="le nom et la demande d'un appelant resteraient en base sans limite de "
              "durée, hors de tout ce que le registre annonce",
    ),
    # --- Enregistrement et journal de bord (#88) ------------------------------
    GardeFou(
        nom="On n'enregistre jamais sans l'avoir annoncé",
        fichier="api/app/voice/enregistrement.py",
        avant="    return demande and rgpd.mention_active()",
        apres="    return demande  # mutation",
        tests=["test_enregistrement.py", "test_rgpd.py"],
        k="mention or annonce",
        panne="on enregistrerait la voix d'appelants qui n'en ont pas été informés — "
              "la faute qu'aucun journal ne rattrape et qu'aucun client ne pardonne",
    ),
    # --- Refus de l'enregistrement par l'appelant (ASSISTANTE-202) ----------------
    GardeFou(
        nom="Après le refus de l'appelant, plus un octet d'audio",
        fichier="api/app/voice/enregistrement.py",
        avant="        if not self._demarre or self._refus is not None or not pcm16 or self._file is None:",
        apres="        if not self._demarre or not pcm16 or self._file is None:  # mutation",
        tests=["test_refus_enregistrement.py"],
        k="refus or arrete or pipecat or vide",
        panne="l'assistante dirait « la suite n'est plus enregistrée » et l'audio continuerait "
              "d'être écrit : une voix gardée contre la volonté exprimée de l'appelant",
    ),
    GardeFou(
        nom="Le refus est appliqué par le serveur, pas seulement annoncé",
        fichier="api/app/llm.py",
        avant="        return await _refuser_l_enregistrement(call_id)",
        apres="        return json.dumps({\"status\": \"recording_stopped\", \"consigne\": PHRASE_REFUS})  # mutation",
        tests=["test_refus_enregistrement.py"],
        k="run_tool or serveur",
        panne="le modèle dirait que l'enregistrement est arrêté sans que rien ne l'arrête",
    ),
    GardeFou(
        nom="Un arrêt qui n'a pas eu lieu n'est jamais annoncé",
        fichier="api/app/llm.py",
        avant='    if arret["statut"] == "arrete":',
        apres="    if True:  # mutation",
        tests=["test_refus_enregistrement.py"],
        k="pas_enregistre or impossible",
        panne="un appel qui n'était pas enregistré ferait dire « la suite n'est plus "
              "enregistrée » : l'appelant croirait que le début l'a été",
    ),
    GardeFou(
        nom="Le tampon d'avant le refus est écrit avant l'arrêt (Pipecat)",
        fichier="api/app/voice/enregistrement.py",
        avant="                for _ in range(3):",
        apres="                for _ in range(0):  # mutation",
        tests=["test_refus_enregistrement.py"],
        k="pipecat or tache",
        panne="la phrase du refus et les secondes qui la précèdent, entendues avec la "
              "mention, disparaîtraient de l'enregistrement",
    ),
    GardeFou(
        nom="La voix ne survit jamais à sa transcription",
        fichier="api/app/rgpd.py",
        avant='    return min(_jours("RETENTION_ENREGISTREMENT_JOURS", 30), jours_transcript())',
        apres='    return _jours("RETENTION_ENREGISTREMENT_JOURS", 30)  # mutation',
        tests=["test_rgpd.py"],
        k="survit or transcription or duree",
        panne="un réglage distrait garderait la voix des mois après le texte qu'elle a "
              "produit, en contradiction avec le registre",
    ),
    GardeFou(
        nom="La purge efface les fichiers, pas seulement les lignes",
        fichier="api/app/rgpd.py",
        avant="        enregistrements=_purger_enregistrements(),",
        apres="        enregistrements=0,  # mutation",
        tests=["test_rgpd.py"],
        k="fichiers or orphelin or efface",
        panne="la durée du registre deviendrait un mensonge sur la donnée la plus "
              "sensible du produit : la voix resterait sur le disque indéfiniment",
    ),
    GardeFou(
        nom="Le journal de bord tombe avec le transcript",
        fichier="api/app/rgpd.py",
        avant='            """UPDATE calls SET transcript = NULL, summary = NULL, journal = NULL',
        apres='            """UPDATE calls SET transcript = NULL, summary = NULL  -- mutation',
        tests=["test_rgpd.py"],
        k="journal",
        panne="des extraits de conversation survivraient au transcript qu'ils citent",
    ),
    GardeFou(
        nom="Une piste audio ne se choisit pas librement",
        fichier="api/app/admin/routes_calls.py",
        avant="    if piste not in _PISTES_SERVIES:",
        apres="    if False:  # mutation",
        tests=["test_admin_diagnostic.py"],
        k="piste",
        panne="un chemin arbitraire servi depuis l'admin, sur la donnée la plus sensible",
    ),
    GardeFou(
        nom="Les métriques restent activées (sans elles, le blanc est indécomposable)",
        fichier="api/app/voice/bot.py",
        avant="            enable_metrics=True,\n            enable_usage_metrics=True,",
        apres="            enable_metrics=False,  # mutation",
        tests=["test_voice_stream.py"],
        k="metriques or enregistrement",
        panne="les services publieraient leur temps jusqu'au premier octet dans le vide : "
              "on retomberait sur un blanc global impossible à attribuer, la panne d'origine",
    ),
    # --- Qualité de l'interaction : appels 100 à 106 (10/09/2026) ---------------
    GardeFou(
        nom="Un créneau déjà passé ne se réserve pas",
        fichier="api/app/llm.py",
        avant="    if creneau < instant:",
        apres="    if False:  # mutation",
        tests=["test_creneau.py"],
        k="passe or quinze or treize",
        panne="l'assistante enregistrerait une table à treize heures à quinze heures — "
              "vécu sur l'appel 104, le client a dû le lui faire remarquer",
    ),
    GardeFou(
        nom="Une table ne s'enregistre pas sans nom",
        fichier="api/app/llm.py",
        avant='    if not str(tool_input.get("customer_name") or "").strip():',
        apres="    if False:  # mutation",
        tests=["test_creneau.py"],
        k="sans_nom",
        panne="une réservation « au nom de. » entrerait en base — vécu au banc : "
              "introuvable pour l'équipe en salle le soir venu",
    ),
    GardeFou(
        nom="Le modèle ne répond qu'une fois par fin de tour",
        fichier="api/app/voice/bot.py",
        avant="        une_seule_reponse_par_tour(_user_agg)",
        apres="        pass  # mutation",
        tests=["test_voice_stream.py"],
        k="pipeline_applique",
        panne="un bout de phrase partirait au modèle : une réponse dite par-dessus le "
              "client, puis une seconde — 1,27 génération par fin de tour",
    ),
    GardeFou(
        nom="Un appel français quitte le bilingue",
        fichier="api/app/voice/langue.py",
        avant="        cible = langue if langue == self._lieu and not self._sourd_une_fois else None",
        apres="        cible = None  # mutation",
        tests=["test_langue.py"],
        k="francais or cumul or redecide",
        panne="un Français resterait en `multi` : « C'est ça » transcrit « Yes, sir. », "
              "et le modèle lui répondrait en anglais",
    ),
    GardeFou(
        nom="On ne reste pas sourd quand l'appelant change de langue",
        fichier="api/app/voice/langue.py",
        avant="        await self._regler(None)",
        apres="        return  # mutation",
        tests=["test_langue.py"],
        k="bilingue or surdite",
        panne="fixé sur `fr`, Deepgram ne rend RIEN sur de l'anglais : l'appelant qui "
              "change de langue n'est plus transcrit du tout jusqu'à la fin de l'appel, "
              "et l'assistante relance « Vous êtes toujours là ? » dans le vide",
    ),
    GardeFou(
        nom="Un anglophone est compris dès le décroché",
        fichier="api/app/voice/bot.py",
        avant='    return "multi" if detection_de_langue() else language',
        apres="    return language  # mutation",
        tests=["test_voice_stream.py", "test_deepgram_stt.py"],
        k="bilingue",
        panne="Deepgram en `fr` perd l'anglais : « Yes, hello, my name is Helmi… » n'a "
              "rien produit du tout sur l'appel 101",
    ),
    GardeFou(
        nom="Le chemin d'appel ne touche pas SQLite depuis la boucle d'événements",
        fichier="api/app/db.py",
        avant="    return await asyncio.to_thread(fn, *args, **kwargs)",
        apres="    return fn(*args, **kwargs)  # mutation",
        tests=["test_db_hors_boucle.py"],
        k="fil or boucle",
        panne="un verrou SQLite attendu depuis la boucle ferait bégayer la voix de TOUS les appels en cours",
    ),
    GardeFou(
        nom="Une tâche de fond qui meurt est journalisée, et retenue jusque-là",
        fichier="api/app/taches.py",
        avant="    tache.add_done_callback(_terminee)",
        apres="    pass  # mutation",
        tests=["test_taches.py"],
        k="journalisee or liberee",
        panne="un rendu d'accueil échouerait en silence, sans une ligne de journal — comme avant",
    ),
    GardeFou(
        nom="Une signature Twilio forgée est refusée",
        fichier="api/app/twilio_signature.py",
        avant="        if hmac.compare_digest(signature_attendue(jeton, candidate, params), fournie):",
        apres="        if True:  # mutation",
        tests=["test_twilio_signature.py"],
        k="forgee",
        panne="n'importe qui ferait parler l'assistante, payer la voix et le LLM",
    ),
    GardeFou(
        nom="Avec un jeton par région, une signature forgée reste refusée",
        fichier="api/app/twilio_signature.py",
        avant="        if valide(jeton, url, params, fournie):",
        apres="        if True:  # mutation",
        tests=["test_twilio_signature.py"],
        k="forgee",
        panne="accepter le jeton irlandais aurait ouvert la porte à n'importe quelle signature",
    ),
    GardeFou(
        nom="La vérification est exigée par défaut dès qu'un jeton existe",
        fichier="api/app/twilio_signature.py",
        avant='    return "enforce" if jeton else "log"',
        apres='    return "log"  # mutation',
        tests=["test_twilio_signature.py"],
        k="defaut",
        panne="la vérification serait décorative par défaut : tout passerait, compté mais accepté",
    ),
    GardeFou(
        nom="Un créneau hors des horaires d'ouverture est refusé",
        fichier="api/app/llm.py",
        avant="    fermeture = disponibilite.motif_de_fermeture(horaires, creneau)",
        apres="    fermeture = None  # mutation",
        tests=["test_horaires.py"],
        k="ferme",
        panne="l'assistante enregistrerait une table un lundi de fermeture, et le client se présenterait devant une porte close",
    ),
    GardeFou(
        nom="Une réservation prise prévient le restaurateur",
        fichier="api/app/llm.py",
        avant=('    notifications.planifier(tenant, "reservation_creee",\n'
               '                            {"reservation": reservation, "appel_id": call_id})'),
        apres="    pass  # mutation",
        tests=["test_notifications.py"],
        k="creee",
        panne="une table prise au téléphone ne serait vue par personne en salle avant l'heure du service",
    ),
    GardeFou(
        nom="Un SMTP en panne ne remonte jamais jusqu'à l'appel",
        fichier="api/app/notifications.py",
        avant="    except Exception as exc:\n        logger.warning(f\"notification {evenement} non envoyée",
        apres="    except ZeroDivisionError as exc:  # mutation\n        logger.warning(f\"notification {evenement} non envoyée",
        tests=["test_notifications.py"],
        k="casse or leve",
        panne="un SMTP en panne ferait échouer l'outil : l'assistante s'excuserait d'un problème technique et la réservation ne serait pas prise",
    ),
    GardeFou(
        nom="Le forfait compte le mois du restaurant, pas celui d'UTC",
        fichier="api/app/quotas.py",
        avant="            (tenant_id, horloge.debut_du_mois()),",
        apres='            (tenant_id, "1970-01-01"),  # mutation',
        tests=["test_horloge.py"],
        k="mois",
        panne="le compteur de forfait additionnerait tous les mois : plafond atteint le 3, facture fausse",
    ),
    GardeFou(
        nom="Un appel rendu pendant une panne n'est pas décompté du forfait",
        fichier="api/app/quotas.py",
        avant='_DECOMPTES = "started_at >= ? AND secours_motif IS NULL"',
        apres='_DECOMPTES = "started_at >= ?"  # mutation',
        tests=["test_quotas.py"],
        k="panne",
        panne="le restaurant paierait à la minute le temps passé à son propre téléphone pendant NOTRE panne",
    ),
    GardeFou(
        nom="Un appel du banc d'essai n'est pas décompté du forfait",
        fichier="api/app/quotas.py",
        avant='_DECOMPTES += f" AND COALESCE(call_sid, \'\') NOT LIKE \'{calls.PREFIXE_BANC}%\'"',
        apres="_DECOMPTES += ''  # mutation",
        tests=["test_quotas.py"],
        k="banc",
        panne="un seul essai du banc, connexion restée ouverte sept heures, ajouterait 420 minutes au forfait d'un client",
    ),
    GardeFou(
        nom="Une sauvegarde restée sur la machine n'est pas verte",
        fichier="api/app/supervision.py",
        avant='        resume_distant = "aucune copie hors du serveur"\n        niveau = pire(niveau, ATTENTION)',
        apres='        resume_distant = "aucune copie hors du serveur"\n        pass  # mutation',
        tests=["test_supervision.py"],
        k="sans_copie_distante",
        panne="un incident disque emporterait la base et toutes ses copies, supervision au vert",
    ),
    GardeFou(
        nom="Un appel masqué n'a pas de numéro",
        fichier="api/app/calls.py",
        avant="    if not _E164.fullmatch(numero) or numero in _NUMEROS_MASQUES:",
        apres="    if not numero:  # mutation",
        tests=["test_voice_stream.py"],
        k="masque",
        panne="tous les appels masqués partageraient un numéro : chacun verrait les réservations des autres",
    ),
    GardeFou(
        nom="Seul un nom plausible entre dans le prompt",
        fichier="api/app/reservations.py",
        avant="    if not nom or len(nom) > 40 or not _NOM_PLAUSIBLE.fullmatch(nom):",
        apres="    if not nom:  # mutation",
        tests=["test_caller_phone.py"],
        k="ressemble",
        panne="une phrase dictée comme nom deviendrait du texte libre dans les consignes de l'appel suivant",
    ),
    GardeFou(
        nom="L'accueil pré-rendu ne passe pas pour une réponse",
        fichier="api/app/supervision.py",
        avant="        tours = tours[1:]  # l'accueil d'ouverture : il part même serveur de voix mort",
        apres="        pass  # mutation",
        tests=["test_supervision.py"],
        k="accueil_seul",
        panne="le 23/09 : plus de GPU en Europe, cinq appels perdus sur la musique "
              "d'attente, et le contrôle « Appels muets » au vert parce que l'accueil — "
              "joué SANS GPU — comptait comme une réponse",
    ),
    GardeFou(
        nom="Carnet injoignable : rien n'est annoncé comme enregistré",
        fichier="api/app/llm.py",
        avant="    except connecteurs.Injoignable as exc:",
        apres="    except ZeroDivisionError as exc:  # mutation",
        tests=["test_connecteurs.py"],
        k="rien_n_est_annonce",
        panne="la panne d'un carnet externe remonterait en « Erreur outil » : le modèle improvise, "
              "et peut dire « c'est noté » pour une réservation que personne ne verra",
    ),
    GardeFou(
        nom="Une case cochée garde sa coche dans l'admin",
        fichier="api/app/admin/static/admin.css",
        avant='input:not([type="checkbox"]):not([type="radio"]), select, textarea {',
        apres="input, select, textarea {",
        tests=["test_theme.py"],
        k="coche",
        panne="25-27/09 : quatre jours fermés cochés mais affichés vides — "
              "deux jours de tests en échec sans que rien ne le montre",
    ),
    GardeFou(
        nom="Une ligne muette en ce moment est une panne, pas une moyenne",
        fichier="api/app/supervision.py",
        avant="    if d_affilee:",
        apres="    if False:  # mutation",
        tests=["test_supervision.py"],
        k="d_affilee",
        panne="cinq appels perdus d'affilée pèsent 5 sur 20 dans la semaine : la "
              "proportion dirait « attention » pendant que la ligne est muette",
    ),
    GardeFou(
        nom="Le journal garde ce que le modèle a réellement lu",
        fichier="api/app/voice/journal.py",
        avant="        if isinstance(frame, LLMContextFrame):",
        apres="        if False:  # mutation",
        tests=["test_journal.py"],
        k="modele_lit",
        panne="appel 152 : le modèle a refusé l'anglais, le contexte enregistré ne le "
              "reproduisait pas, et les journaux du conteneur qui montraient ce qu'il avait "
              "lu ont été effacés au déploiement suivant — plus aucun moyen de savoir",
    ),
    GardeFou(
        nom="Les appels d'outils figurent dans la transcription",
        fichier="api/app/voice/bot.py",
        avant='                        transcript.append({"role": "outil", "content": description})',
        apres="                        pass  # mutation",
        tests=["test_transcription.py"],
        k="outil or equipe",
        panne="l'assistante prend un message pour l'équipe au lieu d'une réservation, et "
              "ni le restaurateur ni un rejeu ne peuvent le voir",
    ),
    GardeFou(
        nom="Des mots fantômes ne masquent pas la surdité",
        fichier="api/app/voice/langue.py",
        avant="                and confiance < CONFIANCE_MIN):",
        apres="                and False):  # mutation",
        tests=["test_langue.py"],
        k="156 or fantome or sourd",
        panne="appel 156 : fixé sur `fr`, l'anglais produisait « alors », « allô » — un mot "
              "pour sept secondes, à faible confiance — et la garde, qui ne cherchait que "
              "l'absence de texte, n'a jamais mordu : l'appelant anglophone a renoncé",
    ),
    GardeFou(
        nom="Une voix entendue sans mots est rattrapée",
        fichier="api/app/voice/rattrapage.py",
        avant="            await self.push_frame(TranscriptionFrame(texte, \"\", time_now_iso8601()))",
        apres="            pass  # mutation",
        tests=["test_rattrapage.py"],
        k="retranscrit",
        panne="27/09 : « 20 heures, 20 heures » entendu par le VAD, jamais transcrit — huit "
              "secondes de silence, « Vous êtes toujours là ? », et l'appelant doit tout redire",
    ),
    GardeFou(
        nom="Pas de « Vous êtes toujours là ? » à quelqu'un qui vient de parler",
        fichier="api/app/voice/rattrapage.py",
        avant="            await self._pardonner()",
        apres="            pass  # mutation",
        tests=["test_rattrapage.py"],
        k="pardon",
        panne="17 relances sur 27 le 27/09 : l'appelant avait répondu, on lui demandait s'il "
              "était toujours là",
    ),
    GardeFou(
        nom="Une annonce sans outil est reconnue",
        fichier="api/app/voice/bot.py",
        avant="            return not texte.endswith(\"?\") and bool(_ANNONCES.search(texte))",
        apres="            return False  # mutation",
        tests=["test_rattrapage.py"],
        k="promesse or annonce",
        panne="« Je vérifie tout de suite. » puis rien : l'appelant attend une vérification "
              "que personne ne fait, huit secondes, puis « Vous êtes toujours là ? »",
    ),
    GardeFou(
        nom="Un message d'appel masqué exige un numéro de rappel",
        fichier="api/app/llm.py",
        avant="        return None, (CONSIGNE_NUMERO_MASQUE if masque and exiger else None)",
        apres="        return None, None  # mutation",
        tests=["test_messages.py"],
        k="masque",
        panne="appel 192 : message transmis sans numéro, numéro dicté trop tard — rappel "
              "promis, impossible à tenir",
    ),
    GardeFou(
        nom="Un correctif de l'admin atteint le navigateur",
        fichier="api/app/admin/templates/base.html",
        avant="""  <link rel="stylesheet" href="{{ statique('admin.css') }}">""",
        apres="""  <link rel="stylesheet" href="/admin/static/admin.css">""",
        tests=["test_theme.py"],
        k="empreinte",
        panne="27/09 : la correction des cases à cocher était en ligne, le navigateur "
              "montrait encore l'ancienne page",
    ),
    GardeFou(
        nom="Une voix perdue ne se rattrape jamais en bilingue",
        fichier="api/app/voice/bot.py",
        avant="    return depart if depart != \"multi\" else langue_du_lieu",
        apres="    return depart  # mutation",
        tests=["test_rattrapage.py"],
        k="bilingue",
        panne="appel 204 : « All I have taken… » inventé en bilingue, l'assistante passe à "
              "l'anglais avec un Français",
    ),
    GardeFou(
        nom="La voix Mistral se paie aux caractères dits",
        fichier="api/app/calls.py",
        avant="    voix = int(conso.get(\"caracteres_voix\") or 0) * _COST_VOIX_PAR_CARACTERE",
        apres="    voix = 0.0  # mutation",
        tests=["test_admin_core.py"],
        k="caracteres or postes",
        panne="la voix disparaîtrait du coût des appels : une grille tarifaire arrêtée sur "
              "des chiffres faux",
    ),
    GardeFou(
        nom="Un appel du banc ne paie ni téléphone ni sept heures de connexion",
        fichier="api/app/calls.py",
        avant="            secondes = min(secondes, activite + 5.0)",
        apres="            pass  # mutation",
        tests=["test_admin_core.py"],
        k="banc",
        panne="10/09 : huit appels du banc restés connectés sept heures — 80 $ fictifs sur "
              "les 97 $ affichés dans l'admin",
    ),
    GardeFou(
        nom="Sans clé Mistral, le pipeline refuse au lieu de démarrer muet",
        fichier="api/app/voice/bot.py",
        avant="    if not voices.voxtral_disponible():\n        raise ValueError(",
        apres="    if False:  # mutation\n        raise ValueError(",
        tests=["test_voices.py", "test_voxtral.py"],
        k="refuse or ancienne_voix_moshi_rend_marie or url_moshi",
        panne="clé retirée : chaque phrase échouerait chez Mistral, l'appel se déroulerait "
              "sans voix au lieu d'être rendu au restaurant (main.py)",
    ),
    GardeFou(
        nom="La fin de chaque phrase de Marie est dite",
        fichier="api/app/voice/voxtral_tts.py",
        avant="                reste = flux.resample_chunk(np.zeros(0, dtype=np.int16), last=True).tobytes()",
        apres="                reste = b\"\"  # mutation",
        tests=["test_voxtral.py"],
        k="pipeline",
        panne="~60 ms coupés à la fin de chaque phrase : la dernière syllabe avalée",
    ),
    GardeFou(
        nom="Une clé Mistral absente sonne l'alerte",
        fichier="api/app/supervision.py",
        avant="    if not voices.voxtral_disponible():\n        return Controle(\n            \"voxtral\"",
        apres="    if False:  # mutation\n        return Controle(\n            \"voxtral\"",
        tests=["test_voxtral.py"],
        k="cle_retiree",
        panne="des établissements en Marie sans voix, chaque phrase échouant chez Mistral, "
              "sans que personne le sache",
    ),
    GardeFou(
        nom="Fiches : une base modifiée entre-temps n'est pas écrasée",
        fichier="api/app/admin/routes_connaissances.py",
        avant="    if version != _version(tenant.knowledge_base):",
        apres="    if False:  # mutation",
        tests=["test_connaissances.py"],
        k="entre_temps or sans_version",
        panne="deux onglets ouverts : le second enregistrement efface en silence ce que le premier a écrit",
    ),
    GardeFou(
        nom="Calendrier : une annulée ne compte pas",
        fichier="api/app/admin/calendrier.py",
        avant='    actives = [r for r in resas if r["etat"] != "annulee"]',
        apres="    actives = list(resas)  # mutation",
        tests=["test_calendrier.py"],
        k="annulee or compte",
        panne="la journée paraît pleine : le restaurateur prépare des couverts pour des clients qui ne viendront pas",
    ),
    GardeFou(
        nom="Fiche d'une réservation : seulement celles de l'établissement",
        fichier="api/app/admin/routes_reservations.py",
        avant='            if ligne and ligne["tenant_id"] == tenant.id else None)',
        apres="            if ligne else None)  # mutation",
        tests=["test_fiche_reservation.py"],
        k="autre",
        panne="un restaurateur lit la réservation, le numéro et la conversation d'un client "
              "d'un autre établissement en changeant un chiffre dans l'adresse",
    ),
    GardeFou(
        nom="Thème : le formulaire ne renvoie jamais hors de l'admin",
        fichier="api/app/admin/routes_preferences.py",
        avant='        reponse = RedirectResponse(retour if retour.startswith("/admin") else "/admin/",',
        apres="        reponse = RedirectResponse(retour,  # mutation",
        tests=["test_theme.py"],
        k="retour",
        panne="un lien piégé fait passer un restaurateur connecté vers un faux écran de connexion",
    ),
    GardeFou(
        nom="Thème : seule une valeur connue atteint la page",
        fichier="api/app/admin/routes_preferences.py",
        avant="    return choix if choix in THEMES else None",
        apres="    return choix  # mutation",
        tests=["test_theme.py"],
        k="inconnue",
        panne="un cookie forgé écrit ce qu'il veut dans la balise <html> de chaque page",
    ),
    GardeFou(
        nom="Admin : les appels s'affichent à l'heure de Paris",
        fichier="api/app/admin/presenters.py",
        avant="    local = horloge.au_restaurant(started)",
        apres="    local = None  # mutation",
        tests=["test_heure_de_paris.py"],
        k="ligne_d_appel or journal or diagnostic",
        panne="le journal des appels est décalé de deux heures : le restaurateur cherche "
              "l'appel de 20 h, il est rangé à 18 h — et à la veille après minuit",
    ),    GardeFou(
        nom="Renvoi : un appel terminé normalement n'est jamais renvoyé",
        fichier="api/app/main.py",
        avant=('    motif = await renvoi.motif_apres_grace(CallSid)\n'
               '    if motif is None:'),
        apres=('    motif = await renvoi.motif_apres_grace(CallSid) or renvoi.VOIX  # mutation\n'
               '    if motif is None:'),
        tests=["test_renvoi.py"],
        k="termine_normalement",
        panne="à la fin de CHAQUE conversation réussie, le téléphone du restaurant sonne",
    ),
    GardeFou(
        nom="Renvoi : l'appel ne tourne pas en rond avec la ligne du restaurant",
        fichier="api/app/renvoi.py",
        avant='    if secours in ((appelant or "").strip(), (transfere_depuis or "").strip()):',
        apres="    if False:  # mutation",
        tests=["test_renvoi.py"],
        k="tourne_pas_en_rond or renvoye_par_le_fixe",
        panne="le fixe du restaurant renvoie vers nous, nous le rappelons : l'appel boucle, "
              "et chaque tour est facturé",
    ),
    GardeFou(
        nom="Renvoi : fermé, on ne fait sonner personne",
        fichier="api/app/renvoi.py",
        avant="    if not on_decroche(tenant, instant):",
        apres="    if False:  # mutation",
        tests=["test_renvoi.py"],
        k="ferme_on_prend or hors_horaires or reveille",
        panne="le portable du gérant sonne à 3 h du matin à chaque panne",
    ),
    GardeFou(
        nom="Renvoi : la ligne n'est pas raccrochée quand l'assistante passe la main",
        fichier="api/app/voice/bot.py",
        avant="            if self.garder_la_ligne and isinstance(frame, (EndFrame, CancelFrame)):",
        apres="            if False:  # mutation",
        tests=["test_vigie.py"],
        k="garde_la_ligne",
        panne="le client est coupé à l'instant où on allait lui passer le restaurant",
    ),
    GardeFou(
        nom="Renvoi : la clôture de l'appel n'efface pas le secours",
        fichier="api/app/calls.py",
        avant="                   status = CASE WHEN secours_motif IS NOT NULL THEN status ELSE ? END,",
        apres="                   status = CASE WHEN 0 THEN status ELSE ? END,",
        tests=["test_renvoi.py"],
        k="cloture",
        panne="un appel renvoyé pour cause de panne s'affiche « terminé normalement » : la "
              "panne disparaît du journal et de la supervision",
    ),
    GardeFou(
        nom="Renvoi : les adresses de secours exigent la signature de Twilio",
        fichier="api/app/main.py",
        avant='@app.post("/twilio/suite", dependencies=[Depends(twilio_signature.exiger)])',
        apres='@app.post("/twilio/suite")',
        tests=["test_renvoi.py"],
        k="signature",
        panne="n'importe qui fait sonner le restaurant à volonté, à ses frais",
    ),
    GardeFou(
        nom="Répondeur : seul un identifiant d'enregistrement entre dans l'adresse Twilio",
        fichier="api/app/repondeur.py",
        avant='        if not _SID.fullmatch(recording_sid or ""):',
        apres="        if False:  # mutation",
        tests=["test_repondeur.py"],
        k="identifiant",
        panne="une valeur forgée fait appeler une autre ressource de l'API Twilio avec nos "
              "identifiants — et la fait EFFACER",
    ),
    # ---- ASSISTANTE-119 : « Rappelez-moi », la seule route qui compose un numéro ---------
    GardeFou(
        nom="Un appel déjà raccroché n'est pas une panne du flux (ASSISTANTE-127)",
        fichier="api/app/main.py",
        avant="    if renvoi.appel_fini(CallStatus):",
        apres="    if False:  # mutation",
        tests=["test_renvoi.py"],
        k="deja_raccroche",
        panne="un appelant qui raccroche au décroché enverrait trois minutes tous les appels du parc au répondeur",
    ),
    GardeFou(
        nom="Un flux joint à l'instant a le temps de s'inscrire avant d'être une panne (ASSISTANTE-127)",
        fichier="api/app/renvoi.py",
        avant="    while call_sid and call_sid not in _appels and _temps.monotonic() < echeance:",
        apres="    while False:  # mutation",
        tests=["test_renvoi.py"],
        k="juste_apres",
        panne="Twilio lit la suite avant l'inscription du flux : fausse panne, tout le parc au répondeur trois minutes",
    ),
    GardeFou(
        nom="Un flux coupé avant son message de départ ne met pas le parc en panne (ASSISTANTE-127)",
        fichier="api/app/main.py",
        avant="    if motif == renvoi.FLUX and not renvoi.flux_coupe_a_l_instant():",
        apres="    if motif == renvoi.FLUX:  # mutation",
        tests=["test_renvoi.py"],
        k="coupe_avant_le_depart",
        panne="un appelant qui raccroche pendant la poignée de main enverrait tout le parc au répondeur",
    ),
    GardeFou(
        nom="Des horaires sans aucune plage ne s'enregistrent pas (ASSISTANTE-130)",
        fichier="api/app/disponibilite.py",
        avant="    if not erreurs and not any(semaine.values()):",
        apres="    if False:  # mutation",
        tests=["test_horaires.py"],
        k="sans_aucune_plage or formulaire_vide",
        panne="un formulaire envoyé vide fermerait le restaurant sept jours sur sept : toute réservation refusée",
    ),
    GardeFou(
        nom="Une seconde réservation au même créneau, pour le même numéro, est refusée",
        fichier="api/app/llm.py",
        avant='            if _jour(deja["date"]) == jour and _hhmm(deja["time"]) == heure:',
        apres="            if False:  # mutation",
        tests=["test_reservation_doublon.py"],
        k="seconde_creation or autre_nombre",
        panne="corriger un nom créerait une deuxième table : deux réservations et deux e-mails pour un client",
    ),
    GardeFou(
        nom="Vigie : l'écho de Pipecat ne double pas une phrase perdue",
        fichier="api/app/voice/vigie.py",
        avant='        if _ECHO_DE_PIPECAT.fullmatch(str(getattr(frame, "error", "") or "")):',
        apres="        if False:  # mutation",
        tests=["test_vigie.py"],
        k="echo_de_pipecat or une_seule_phrase_perdue",
        panne="une seule phrase de la voix perdue renvoie l'appel au restaurant",
    ),
    GardeFou(
        nom="Vigie : un service hors d'usage rend la ligne sans attendre",
        fichier="api/app/voice/vigie.py",
        avant="        if hors_d_usage and maillon != renvoi.MODELE:",
        apres="        if False:  # mutation",
        tests=["test_vigie.py"],
        k="HorsDUsage or deepgram_refuse",
        panne="une clé Deepgram refusée laisse l'appelant parler dans le vide, sans renvoi au restaurant",
    ),
    GardeFou(
        nom="Réservation : aucune table sans réponse du client à un récapitulatif",
        fichier="api/app/llm.py",
        avant="    if not accord.donne(echanges, tool_input):",
        apres="    if False:  # mutation",
        tests=["test_accord_du_client.py"],
        k="refuse_et_n_ecrit_rien or gpt_live_transmet",
        panne="appel 305 : la table est créée avant le récapitulatif, le client annule, et on lui dit que rien n'est réservé",
    ),
    GardeFou(
        nom="Langues : le français et l'anglais ne sont jamais lus comme de l'espagnol ou de l'italien",
        fichier="api/app/langues.py",
        avant="        if courante in _NOMBRES:",
        apres="        if (courante := courante if courante in _NOMBRES else 'es'):  # mutation",
        tests=["test_espagnol_italien.py"],
        k="ressort_intact",
        panne="« une tre formaggi », « Dos Santos » deviennent des nombres dits : une table ou une heure jamais demandée passe le contrôle",
    ),
    GardeFou(
        nom="Réservation : un couvert ou une heure jamais dits sont refusés",
        fichier="api/app/llm.py",
        avant="    non_dit = _non_dit(tool_input, conversation)\n    if non_dit:",
        apres="    non_dit = None  # mutation\n    if non_dit:",
        tests=["test_valeurs_inventees.py"],
        k="Appel163 or un_ne_vaut_pas",
        panne="appel 163 : le modèle enregistre une table à l'heure qu'il est, pour une personne, sans rien avoir demandé",
    ),
    GardeFou(
        nom="Vidange : un nouvel appel pendant un déploiement va au restaurant",
        fichier="api/app/main.py",
        avant="    if not panne and renvoi.vidange_en_cours():",
        apres="    if False:  # mutation",
        tests=["test_vidange.py"],
        k="pendant_la_vidange",
        panne="un appel qui commence pendant le déploiement est coupé net au redémarrage du conteneur",
    ),
    GardeFou(
        nom="Vidange : ses renvois ne font pas défaire le déploiement",
        fichier="api/app/supervision.py",
        avant='        pannes = [a for a in recents if a["secours_motif"] != renvoi.VIDANGE]',
        apres="        pannes = recents  # mutation",
        tests=["test_vidange.py"],
        k="n_est_pas_une_panne",
        panne="la vérification d'après lancement voit « secours » en panne et remet l'ancienne version",
    ),
    GardeFou(
        nom="Rappel : hors plage, la demande compte dans les plafonds",
        fichier="api/app/rappel.py",
        avant="    if refus is not None:\n        return refus\n    debut, _ = heures()",
        apres="    debut, _ = heures()  # mutation",
        tests=["test_rappel.py"],
        k="plafonds_comme_un_appel",
        panne="la nuit, n'importe qui remplirait la boîte de Helmane sans limite",
    ),
    GardeFou(
        nom="Rappel : seuls les numéros de métropole sont composés",
        fichier="api/app/rappel.py",
        avant="    if not _METROPOLE.fullmatch(numero) or numero[1:].startswith(_OUTRE_MER):",
        apres='    if not re.fullmatch(r"0\\d{9}", numero):  # mutation',
        tests=["test_rappel.py"],
        k="autre_numero_est_refuse or refuse_ne_declenche",
        panne="un visiteur ferait composer un numéro surtaxé (08) ou d'outre-mer, à nos frais",
    ),
    GardeFou(
        nom="Rappel : un numéro n'est pas rappelé plus de deux fois par jour",
        fichier="api/app/rappel.py",
        avant="        if du_numero >= par_numero():",
        apres="        if False:  # mutation",
        tests=["test_rappel.py"],
        k="deux_fois_par_jour",
        panne="n'importe qui ferait sonner le téléphone d'un tiers autant de fois qu'il veut",
    ),
    GardeFou(
        nom="Rappel : le plafond du jour borne la facture",
        fichier="api/app/rappel.py",
        avant="        if total >= max_par_jour():",
        apres="        if False:  # mutation",
        tests=["test_rappel.py"],
        k="borne_la_facture",
        panne="un script qui change de numéro à chaque demande ferait passer des appels sans limite",
    ),
    GardeFou(
        nom="Rappel : une adresse ne demande pas plus de trois rappels par heure",
        fichier="api/app/rappel.py",
        avant="        if len(file) >= par_adresse():",
        apres="        if False:  # mutation",
        tests=["test_rappel.py"],
        k="adresse",
        panne="une seule machine épuiserait le plafond du jour en quelques secondes",
    ),
    GardeFou(
        nom="Rappel : Marie n'appelle personne la nuit",
        fichier="api/app/rappel.py",
        avant="    if debut <= heure < fin:",
        apres="    if True:  # mutation",
        tests=["test_rappel.py"],
        k="personne_la_nuit",
        panne="le numéro d'un tiers, saisi par malveillance, sonnerait à trois heures du matin",
    ),
    GardeFou(
        nom="Rappel : /twilio/rappel exige la signature de Twilio",
        fichier="api/app/main.py",
        avant='@app.post("/twilio/rappel", dependencies=[Depends(twilio_signature.exiger)])',
        apres='@app.post("/twilio/rappel")  # mutation',
        tests=["test_rappel.py"],
        k="sans_signature",
        panne="n'importe qui obtiendrait un flux marqué « démonstration » et ferait payer le modèle",
    ),
    GardeFou(
        nom="Rappel : une demande venue d'un autre site est refusée",
        fichier="api/app/site/__init__.py",
        avant="    if not _meme_origine(request):",
        apres="    if False:  # mutation",
        tests=["test_rappel.py"],
        k="autre_site",
        panne="une page tierce ferait appeler ses propres visiteurs par Marie, à leur insu",
    ),
    GardeFou(
        nom="Rappel : la route n'accepte que du JSON",
        fichier="api/app/site/__init__.py",
        avant='    if type_envoye != "application/json":',
        apres="    if False:  # mutation",
        tests=["test_rappel.py"],
        k="formulaire_classique",
        panne="un formulaire caché sur un autre site déclencherait des rappels sans permission",
    ),
    GardeFou(
        nom="Contact : un message venu d'un autre site est refusé",
        fichier="api/app/site/__init__.py",
        avant="    provenance_ok = _meme_origine(request)",
        apres="    provenance_ok = True  # mutation",
        tests=["test_contact.py"],
        k="autre_site",
        panne="une page tierce ferait écrire ses visiteurs à Helmane à leur insu et remplirait la boîte",
    ),
    GardeFou(
        nom="Contact : la page des messages est réservée au super-admin",
        fichier="api/app/admin/routes_contacts.py",
        avant='@router.get("/admin/contacts", dependencies=[Depends(deps.require_superadmin)])',
        apres='@router.get("/admin/contacts")  # mutation',
        tests=["test_contact.py"],
        k="restaurateur",
        panne="un restaurateur lirait les noms, e-mails et messages des visiteurs du site",
    ),
    GardeFou(
        nom="Contact : « Marquer lu » est réservé au super-admin",
        fichier="api/app/admin/routes_contacts.py",
        avant="             dependencies=[Depends(deps.verify_csrf), Depends(deps.require_superadmin)])",
        apres="             dependencies=[Depends(deps.verify_csrf)])  # mutation",
        tests=["test_contact.py"],
        k="ne_peut_pas_marquer_lu",
        panne="un restaurateur effacerait la marque « à lire » des messages adressés à Helmane",
    ),
    GardeFou(
        nom="Contact : du JSON seulement, qu'un formulaire d'un autre site ne peut pas envoyer",
        fichier="api/app/site/__init__.py",
        avant='    en_json = type_envoye == "application/json"',
        apres="    en_json = True  # mutation",
        tests=["test_contact.py"],
        k="formulaire_classique",
        panne="un formulaire posé sur un autre site ferait écrire ses visiteurs à Helmane sans contrôle préalable du navigateur",
    ),
    # ---- ASSISTANTE-139 : la démonstration personnalisée ------------------------------------
    GardeFou(
        nom="Démonstration : un site dont l'adresse n'est pas publique n'est jamais lu",
        fichier='api/app/demos.py',
        avant='    if not all(_adresse_publique(a) for a in adresses):',
        apres='    if False:  # mutation',
        tests=['test_demos.py'],
        k='non_publique',
        panne="le formulaire de l'admin deviendrait un moyen de sonder le serveur et son réseau interne (métadonnées du fournisseur, API locale)",
    ),
    GardeFou(
        nom="Démonstration : une information dont la citation n'est pas dans le site est écartée",
        fichier='api/app/demos.py',
        avant='    if not valeur or not citation_trouvee(citation, texte_normalise) \\',
        apres='    if not valeur or False \\',
        tests=['test_demos.py'],
        k='citation_absente',
        panne="le modèle pourrait inventer l'adresse ou la carte d'un restaurant, que l'assistante énoncerait ensuite devant lui",
    ),
    GardeFou(
        nom='Démonstration : des horaires sans citation retrouvée ne sont pas appliqués',
        fichier='api/app/demos.py',
        avant='    if not citation_trouvee(brut.get("citation"), texte_normalise):',
        apres='    if False:  # mutation',
        tests=['test_demos.py'],
        k='horaires_structures',
        panne='des horaires inventés feraient refuser de vraies réservations devant le restaurateur',
    ),
    GardeFou(
        nom='Démonstration : la validation exige que la relecture ait été enregistrée',
        fichier='api/app/demos.py',
        avant='    if not demo["relu"]:\n        raise PasRelue(demo_id)',
        apres='    if False:  # mutation\n        raise PasRelue(demo_id)',
        tests=['test_demos.py'],
        k='sans_relecture',
        panne="un clic créerait un établissement à partir d'informations jamais relues par Helmi",
    ),
    GardeFou(
        nom='Démonstration : elle n\'agit que sur l\'établissement qui porte son numéro demo-<id>',
        fichier='api/app/demos.py',
        avant="    if tenant is None or tenant.phone_number != f\"{tenants.PREFIXE_DEMO}{demo['id']}\":",
        apres='    if tenant is None:  # mutation',
        tests=['test_demo_rappel.py', 'test_demos.py'],
        k='vrai_etablissement_n_est_jamais_servi or ne_supprime_pas_l_etablissement_d_une_autre',
        panne="effacer une démonstration supprimerait l'établissement d'une autre, voire un vrai "
              "restaurant ; un appel de démonstration écrirait dans un vrai carnet",
    ),
    GardeFou(
        nom='Démo 5 : la route lue par Twilio raccroche quand les démonstrations sont éteintes',
        fichier='api/app/demos.py',
        avant='    if not actives():\n        return None\n    demo = obtenir(demo_id)',
        apres='    if False:  # mutation\n        return None\n    demo = obtenir(demo_id)',
        tests=['test_demo_rappel.py'],
        k='sans_l_interrupteur_la_route_raccroche',
        panne="en production, où les démonstrations sont éteintes, /twilio/demo ouvrirait quand même un flux",
    ),
    GardeFou(
        nom='Démo 5 : le plafond du jour borne les appels de démonstration',
        fichier='api/app/demos.py',
        avant='        if len(_rappels_lances) >= rappels_par_jour():',
        apres='        if False:  # mutation',
        tests=['test_demo_rappel.py'],
        k='plafond_du_jour',
        panne="un bouton cliqué en boucle ferait composer des appels payants sans limite",
    ),
    GardeFou(
        nom='Démonstration : une démonstration ne prévient aucun destinataire',
        fichier='api/app/notifications.py',
        avant='    if tenants.est_demo(tenant):\n        return []\n',
        apres='    if False:  # mutation\n        return []\n',
        tests=['test_demos.py'],
        k='destinataires_d_une_demo',
        panne="une réservation d'essai ferait envoyer un e-mail au vrai restaurateur démarché",
    ),
    GardeFou(
        nom="Démonstration : sans DEMOS_ACTIVES, les routes n'existent pas",
        fichier='api/app/admin/routes_demos.py',
        avant='    if not demos.actives():\n        raise HTTPException(status_code=404)',
        apres='    if False:  # mutation\n        raise HTTPException(status_code=404)',
        tests=['test_demos.py'],
        k='sans_l_interrupteur',
        panne='la fonction, qui lit des sites et paie le modèle, serait ouverte en production',
    ),
    GardeFou(
        nom='Démonstration : une valeur sans rapport avec sa citation est écartée',
        fichier='api/app/demos.py',
        avant='    return sum(1 for m in pleins if m in c) * 2 >= len(pleins)',
        apres='    return True  # mutation',
        tests=["test_demos.py"],
        k='sans_rapport_avec_sa_citation',
        panne='une phrase vraie du site cautionnerait une valeur inventée (« Cuisine japonaise » sous « Lyon »)',
    ),
    GardeFou(
        nom='Démonstration : un jour ouvert que la citation ne nomme pas fait écarter les horaires',
        fichier='api/app/demos.py',
        avant='        if plages and jour not in cites:',
        apres='        if False:  # mutation',
        tests=["test_demos.py"],
        k='jour_ou_une_heure',
        panne="l'assistante refuserait ou accepterait des réservations un jour où le site ne dit rien",
    ),
    # ---- GPT-Live : il ne sert que les établissements dont c'est le moteur ----------------
    GardeFou(
        nom="GPT-Live : sans clé OpenAI, aucun appel ne lui est confié",
        fichier="api/app/voice/live.py",
        avant="    return bool(tenant is not None and cle() and moteur(tenant) == GPT_LIVE)",
        apres="    return bool(tenant is not None and moteur(tenant) == GPT_LIVE)  # mutation",
        tests=["test_live.py"],
        k="jamais_sans_cle",
        panne="sans clé, chaque appel attendrait une session qui ne s'ouvre pas avant de "
              "retomber sur la chaîne classique",
    ),
    GardeFou(
        nom="GPT-Live : la chaîne classique choisie dans l'admin l'emporte sur le défaut",
        fichier="api/app/voice/live.py",
        avant="    if choix in MOTEURS:",
        apres="    if choix == GPT_LIVE:  # mutation",
        tests=["test_live.py"],
        k="l_emporte or regle_sur_la_chaine_classique",
        panne="un restaurant que l'exploitant a mis sur la chaîne classique continuerait de "
              "partir chez OpenAI : le réglage de l'admin mentirait",
    ),
    # ---- ASSISTANTE-137 : une réservation annoncée et rien d'enregistré ---------------------
    GardeFou(
        nom="GPT-Live : le cerveau qui annonce un enregistrement sans l'avoir fait n'est pas répété",
        fichier="api/app/voice/live.py",
        avant="        if not annonce.phrase_d_annonce(texte) or annonce.expliquee(self.outils_appeles):",
        apres="        if True:  # mutation",
        tests=["test_live.py"],
        k="n_est_pas_repete or tourne_pas_en_rond",
        panne="l'assistante dirait « c'est enregistré » au client sur la seule parole du modèle, "
              "sans qu'aucune table soit au carnet (appel 265 du 08/10/2026)",
    ),
    GardeFou(
        nom="GPT-Live : la voix qui annonce d'elle-même un enregistrement est reprise sur-le-champ",
        fichier="api/app/voice/live.py",
        avant="                    await self._reprendre_une_annonce_sans_trace()",
        apres="                    pass  # mutation",
        tests=["test_live.py"],
        k="est_reprise or reprise_et_jamais_suivie",
        panne="le client raccrocherait en croyant sa table réservée alors que rien n'est au carnet "
              "(recette du 16/11/2026, ASSISTANTE-193)",
    ),
    GardeFou(
        nom="GPT-Live : pas de reprise pendant un travail en cours, et deux au plus par appel",
        fichier="api/app/voice/live.py",
        avant="        if self._outils_en_cours or len(self.reprises) >= 2:",
        apres="        if False:  # mutation",
        tests=["test_live.py"],
        k="pendant_un_travail_en_cours or reprise_et_jamais_suivie",
        panne="la voix serait interrompue pendant qu'une vraie réservation s'écrit, et une voix qui "
              "s'obstine ferait tourner le client en rond",
    ),
    GardeFou(
        nom="Une réservation réellement créée n'est jamais signalée comme annoncée à tort",
        fichier="api/app/annonce.py",
        avant='            faite, annulee = True, nom == "cancel_order"',
        apres='            faite, annulee = False, nom == "cancel_order"',
        tests=["test_annonce.py", "test_live.py"],
        k="explique_l_annonce or reellement_creee",
        panne="chaque réservation prise par GPT-Live serait marquée « À vérifier » et vaudrait un "
              "e-mail d'alerte au restaurant, et le cerveau serait démenti après une vraie création",
    ),
    GardeFou(
        nom="GPT-Live : une génération du cerveau restée sans réponse est redemandée",
        fichier="api/app/voice/live.py",
        avant="                if essai == _ESSAIS_PAR_GENERATION:",
        apres="                if True:  # mutation",
        tests=["test_live.py"],
        k="redemandee or en_panne",
        panne="une seule requête au modèle restée sans réponse ferait dire au client de rappeler, "
              "sans réservation (appels 268 et 269 du 09/10/2026)",
    ),
    GardeFou(
        nom="GPT-Live : un refus chez un restaurant n'écarte pas les autres",
        fichier="api/app/voice/live.py",
        avant="        if not ailleurs:",
        apres="        if False:  # mutation",
        tests=["test_live.py"],
        k="n_ecarte_pas_les_autres or ne_l_etendent_pas or vieux_refus",
        panne="le défaut d'un seul restaurant (ses consignes refusées par OpenAI) enverrait de "
              "nouveau tout le parc sur la chaîne classique",
    ),
    GardeFou(
        nom="Recette automatique : un établissement qui ne s'appelle pas « essai » n'est ni appelé ni purgé",
        fichier="api/app/essai.py",
        avant="    if \"essai\" not in (ligne[\"name\"] or \"\").lower():",
        apres="    if False:  # mutation",
        tests=["test_recette.py"],
        k="ne_s_appelle_pas_essai or prealables",
        panne="une faute de frappe dans RECETTE_ETABLISSEMENT ferait appeler un vrai restaurant "
              "par la machine, puis effacer ses appels, ses réservations et ses messages",
    ),
    GardeFou(
        nom="Recette automatique : /ws/recette n'obéit qu'à un jeton valable",
        fichier="api/app/recette/appelant.py",
        avant="    if not valable:",
        apres="    if False:  # mutation",
        tests=["test_recette.py"],
        k="jeton_forge",
        panne="n'importe qui pourrait faire parler le client d'essai sur une connexion ouverte",
    ),
    GardeFou(
        nom="Recette automatique : la porte du répondeur d'essai n'obéit qu'à un jeton valable",
        fichier="api/app/recette/secours.py",
        avant='    if not gardes.jeton_valide("secours-" + action, nonce, jeton):',
        apres="    if False:  # mutation",
        tests=["test_recette.py"],
        k="porte_du_repondeur",
        panne="n'importe qui, en visant /recette/secours, mettrait l'établissement d'essai "
              "(donc sa ligne) sur répondeur, sans secret",
    ),
    GardeFou(
        nom="La porte du répondeur d'essai ne s'ouvre que de l'intérieur du conteneur",
        fichier="api/app/main.py",
        avant='    if (request.client.host if request.client else "") not in secours.LOCALES:',
        apres="    if False:  # mutation",
        tests=["test_recette.py"],
        k="vient_d_internet",
        panne="n'importe qui, sur Internet, pourrait tenter la porte qui met "
              "l'établissement d'essai sur répondeur",
    ),
    GardeFou(
        nom="Le moteur de l'appel ne se choisit pas soi-même",
        fichier="api/app/admin/routes_tenants.py",
        avant="    if user.is_superadmin and moteur_voix in live.MOTEURS:",
        apres="    if moteur_voix in live.MOTEURS:  # mutation",
        tests=["test_moteur.py"],
        k="restaurateur",
        panne="un restaurateur se mettrait sur GPT-Live, qui coûte le double à la minute et "
              "envoie la voix de ses clients chez OpenAI, sans que l'exploitant l'ait décidé",
    ),
    GardeFou(
        nom="La purge de la recette ne sort pas de l'établissement d'essai",
        fichier="api/app/essai.py",
        avant='            "DELETE FROM calls WHERE tenant_id = ?", (tenant_id,)).rowcount',
        apres='            "DELETE FROM calls WHERE ? IS NOT NULL", (tenant_id,)).rowcount  # mutation',
        tests=["test_essai.py"],
        k="purge",
        panne="la purge d'après-recette effacerait les appels des vrais restaurants, en production",
    ),
    GardeFou(
        nom="Un refus pour crédit épuisé pose l'alerte",
        fichier="api/app/voice/live.py",
        avant='                    _credit_refuse(motif)',
        apres='                    mettre_a_l_ecart(motif, tenant.id)  # mutation',
        tests=["test_live.py"],
        k="credit_epuise or credit_openai or credit",
        panne="le crédit OpenAI s'épuiserait de nouveau sans que personne le sache (10/10/2026)",
    ),
    GardeFou(
        nom="L'export d'un établissement n'emporte que ses appels",
        fichier="api/app/export.py",
        avant='"SELECT * FROM calls WHERE tenant_id = ? ORDER BY id", tenant_id)',
        apres='"SELECT * FROM calls WHERE ? IS NOT NULL ORDER BY id", tenant_id)  # mutation',
        tests=["test_export.py"],
        k="rien_d_un_autre_etablissement",
        panne="l'archive remise à un restaurateur contiendrait les appels, transcriptions et "
              "enregistrements des autres établissements",
    ),
    # ---- ASSISTANTE-189 : la fiche Google Maps de la démonstration -------------------------
    GardeFou(
        nom="Fiche Maps : seules les colonnes de la liste blanche sont lues (pas d'avis, de propriétaire)",
        fichier="api/app/fiche_maps.py",
        avant='COLONNES = ("title", "category", "address",',
        apres='COLONNES = ("user_reviews", "owner", "emails", "title", "category", "address",  # mutation\n       ',
        tests=["test_fiche_maps.py"],
        k="donnee_de_personne",
        panne="les avis, le nom de leurs auteurs, le propriétaire et les e-mails d'un restaurant démarché "
              "seraient copiés puis gardés en base",
    ),
    GardeFou(
        nom="Fiche Maps : la recherche est effacée chez gosom quoi qu'il arrive (finally)",
        fichier="api/app/fiche_maps.py",
        avant='                if suivi.get("id"):\n                    await _effacer(client, suivi["id"])',
        apres='                if False:  # mutation\n                    await _effacer(client, suivi["id"])',
        tests=["test_fiche_maps.py"],
        k="effacee",
        panne="chaque recherche d'un restaurant démarché resterait dans gosom, avec ses avis et ses e-mails",
    ),
    GardeFou(
        nom="Fiche Maps : la production n'a ni gosom ni son adresse",
        fichier="docker-compose.yml",
        avant='      GOSOM_URL: "${GOSOM_URL:-}"',
        apres='      GOSOM_URL: "${GOSOM_URL:-http://gosom:8080}"  # mutation',
        tests=["test_preprod.py"],
        k="absent_de_la_production",
        panne="la production interrogerait Google Maps par un outil contraire à ses conditions, sur de vrais appels",
    ),
    GardeFou(
        nom="Recettes : les traces de la recette sont réservées au super-admin",
        fichier="api/app/admin/routes_recettes.py",
        avant="router = APIRouter(dependencies=[Depends(deps.require_superadmin)])",
        apres="router = APIRouter()  # mutation",
        tests=["test_recettes_archive.py"],
        k="restaurateur_recoit_403",
        panne="un restaurateur lirait les passages de recette et écouterait leurs enregistrements",
    ),
    GardeFou(
        nom="Recettes : le nom d'une archive audio ne sort pas du dossier",
        fichier="api/app/recettes_archive.py",
        avant="    if not isinstance(nom, str) or not _NOM.fullmatch(nom):",
        apres="    if not isinstance(nom, str):  # mutation",
        tests=["test_recettes_archive.py"],
        k="pas_hexadecimal",
        panne="un nom d'archive lu en base pourrait désigner un fichier hors du dossier des archives",
    ),
    # --- SMS de confirmation au client (ASSISTANTE-154) -------------------------------
    GardeFou(
        nom="SMS : éteint tant que l'établissement n'est pas allumé",
        fichier="api/app/llm.py",
        avant="    envoi = bool((tenant.sms_actif or fiches.est_demo(tenant))",
        apres="    envoi = bool((True or fiches.est_demo(tenant))  # mutation",
        tests=["test_sms.py"],
        k="etablissement_eteint",
        panne="chaque réservation de chaque établissement enverrait un SMS payant, sans que personne l'ait décidé",
    ),
    GardeFou(
        nom="SMS : jamais au « Rappelez-moi » du site, même sur une démonstration",
        fichier="api/app/llm.py",
        avant='                 and not getattr(tenant, "rappel_du_site", False)\n',
        apres="\n",
        tests=["test_sms.py"],
        k="rappel_du_site_sur_une_demonstration",
        panne="un inconnu qui essaie « Rappelez-moi » recevrait un SMS payé, signé du restaurant démarché",
    ),
    GardeFou(
        nom="SMS : jamais pour l'établissement d'essai",
        fichier="api/app/llm.py",
        avant="                 and not essai.est_d_essai(tenant.id) and numero_sms and nom_sms\n",
        apres="                 and numero_sms and nom_sms  # mutation\n",
        tests=["test_sms.py"],
        k="etablissement_d_essai",
        panne="la recette automatique enverrait de vrais SMS, payés à chaque passage",
    ),
    GardeFou(
        nom="SMS : jamais pendant un rappel de démonstration",
        fichier="api/app/rappel.py",
        avant="sms_actif=0,\n                   rappel_du_site=True)",
        apres=")  # mutation",
        tests=["test_sms.py"],
        k="rappel_de_demonstration",
        panne="un visiteur du site qui essaie « Rappelez-moi » recevrait un vrai SMS payé, signé d'un restaurant",
    ),
    GardeFou(
        nom="SMS : le nom d'expéditeur est réservé au super-admin",
        fichier="api/app/admin/routes_tenants.py",
        avant='    if user.is_superadmin and "sms_present" in formulaire:',
        apres='    if "sms_present" in formulaire:  # mutation',
        tests=["test_sms.py"],
        k="restaurateur_ne_peut_pas",
        panne="un restaurateur ferait partir des SMS sous le nom de son choix (« MaBanque »), sans que personne l'ait vérifié",
    ),
    GardeFou(
        nom="SMS : plus de SMS au-delà du plafond que le restaurateur s'est fixé",
        fichier="api/app/llm.py",
        avant="        envoi = not await db.hors_boucle(quotas.sms_plafond_atteint, tenant)",
        apres="        pass  # mutation",
        tests=["test_sms_facturation.py"],
        k="plafond_atteint",
        panne="le restaurateur paierait des SMS au-delà du plafond qu'il a choisi",
    ),
    GardeFou(
        nom="SMS : chaque SMS accepté est compté pour la facture",
        fichier="api/app/sms.py",
        avant='                     "sms_envoyes = COALESCE(sms_envoyes, 0) + 1, "',
        apres='                     "sms_envoyes = COALESCE(sms_envoyes, 0), "  # mutation',
        tests=["test_sms_facturation.py"],
        k="compte",
        panne="des SMS partiraient sans être facturés, et aucun plafond ne s'atteindrait jamais",
    ),
    GardeFou(
        nom="Session : un mot de passe changé ferme les sessions ouvertes",
        fichier="api/app/admin/deps.py",
        avant='if user is None or request.session.get("version", 1) != user.session_version:',
        apres='if user is None:',
        tests=["test_application.py"],
        k="ferme_les_autres_telephones",
        panne="un téléphone perdu garderait l'accès aux données après le changement de mot de passe",
    ),
    GardeFou(
        nom="Session : un compte neuf n'hérite pas de celle d'un compte supprimé",
        fichier="api/app/users.py",
        avant="secrets.randbelow(2**40) + 2)",
        apres="1)",
        tests=["test_application.py"],
        k="n_herite_pas",
        panne="le cookie d'un restaurant supprimé ouvrirait le compte du restaurant suivant",
    ),
    GardeFou(
        nom="Mon compte : le mot de passe actuel est exigé",
        fichier="api/app/admin/routes_tenants.py",
        avant="if not await asyncio.to_thread(users.verify_password, actuel, target.password_hash):",
        apres="if False:",
        tests=["test_application.py"],
        k="exige_l_actuel",
        panne="un téléphone volé, session ouverte, suffirait à enfermer dehors son propriétaire",
    ),
    GardeFou(
        nom="Notifications : seulement vers les services d'envoi connus",
        fichier="api/app/pousser.py",
        avant='and (hote in _HOTES or hote.endswith(_DOMAINES)))',
        apres='and bool(hote))',
        tests=["test_application.py"],
        k="adresse_inconnue",
        panne="un compte ferait appeler l'adresse de son choix par notre serveur",
    ),
    GardeFou(
        nom="Notifications : seulement les téléphones de l'établissement",
        fichier="api/app/appareils.py",
        avant='"WHERE u.tenant_id = ? ORDER BY a.id"',
        apres='"WHERE ? IS NOT NULL ORDER BY a.id"',
        tests=["test_application.py"],
        k="seul_l_etablissement",
        panne="un restaurant recevrait les réservations d'un autre",
    ),
    GardeFou(
        nom="Notifications : on n'agit que sur son propre appareil",
        fichier="api/app/appareils.py",
        avant='WHERE id = ? AND user_id = ?",',
        apres='WHERE id = ? AND ? IS NOT NULL",',
        tests=["test_application.py"],
        k="autre_etablissement",
        panne="un compte retirerait ou ferait sonner le téléphone d'un autre",
    ),
]


def arbre_propre() -> bool | None:
    """Fichiers SUIVIS uniquement : les fichiers non suivis ne risquent rien.

    None si git est indisponible : sans lui on ne peut ni garantir qu'on n'écrase pas du
    travail, ni vérifier la restauration. Ce script édite des sources — il vaut mieux
    refuser de tourner que de le faire à l'aveugle."""
    try:
        return all(
            subprocess.run(["git", "diff", "--quiet"] + extra, cwd=RACINE).returncode == 0
            for extra in ([], ["--cached"])
        )
    except FileNotFoundError:
        return None


def lancer_tests(garde: GardeFou, runner: str) -> int:
    """Renvoie le code de sortie de pytest. Non nul = les tests ont mordu."""
    if runner == "native":
        cible = [f"tests/{t}" for t in garde.tests]
        cmd = [sys.executable, "-m", "pytest", *cible, "-k", garde.k, "-q",
               "--no-header", "-p", "no:cacheprovider"]
        return subprocess.run(cmd, cwd=RACINE / "api",
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode

    cible = " ".join(f"/app/tests/{t}" for t in garde.tests)
    interne = (
        "pip install -q -r /app/tests/requirements-test.txt >/dev/null 2>&1; "
        f"python -m pytest {cible} -k \"{garde.k}\" -q --no-header -p no:cacheprovider"
    )
    cmd = ["docker", "compose", "run", "--rm",
           "-v", f"{RACINE}/api/tests:/app/tests", "-v", f"{RACINE}/api/app:/app/app",
           "api", "sh", "-c", interne]
    return subprocess.run(cmd, cwd=RACINE,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--runner", choices=["auto", "docker", "native"], default="auto")
    args = p.parse_args()
    runner = args.runner
    if runner == "auto":
        runner = "native" if os.getenv("CI") else "docker"

    etat = arbre_propre()
    if etat is None:
        print("✗ git est introuvable. Ce script édite des sources et a besoin de git "
              "pour garantir qu'il ne détruit rien.")
        return 2
    if not etat:
        print("✗ Des fichiers suivis sont modifiés. Ce script édite les sources : "
              "commite ou remise ton travail d'abord.")
        return 2

    originaux: dict[str, str] = {}

    def restaurer(*_):
        for chemin, contenu in originaux.items():
            (RACINE / chemin).write_text(contenu, encoding="utf-8")
        originaux.clear()

    signal.signal(signal.SIGINT, lambda *a: (restaurer(), sys.exit(130)))
    signal.signal(signal.SIGTERM, lambda *a: (restaurer(), sys.exit(143)))

    print(f"Vérification de {len(GARDE_FOUS)} garde-fous (runner : {runner}).\n")
    try:
        for garde in GARDE_FOUS:
            chemin = RACINE / garde.fichier
            contenu = chemin.read_text(encoding="utf-8")
            occurrences = contenu.count(garde.avant)
            if occurrences != 1:
                # Le garde-fou a bougé : échouer FORT plutôt que sauter en silence,
                # sinon ce script devient à son tour décoratif.
                print(f"✗ {garde.nom}\n    ancre introuvable ou ambiguë dans "
                      f"{garde.fichier} ({occurrences} occurrence(s)) — script à mettre à jour")
                garde.mordu = False
                continue

            originaux[garde.fichier] = contenu
            chemin.write_text(contenu.replace(garde.avant, garde.apres), encoding="utf-8")
            code = lancer_tests(garde, runner)
            chemin.write_text(contenu, encoding="utf-8")
            originaux.pop(garde.fichier, None)

            garde.mordu = code != 0
            print(f"{'✓' if garde.mordu else '✗'} {garde.nom}")
            print(f"    {'les tests mordent' if garde.mordu else 'AUCUN TEST NE ROUGIT'}"
                  f" — sans lui : {garde.panne}")
    finally:
        restaurer()

    if arbre_propre() is not True:
        print("\n✗ L'arbre n'a PAS été restauré correctement — vérifie `git diff`.")
        return 2

    survivants = [g for g in GARDE_FOUS if not g.mordu]
    print(f"\n{len(GARDE_FOUS) - len(survivants)}/{len(GARDE_FOUS)} garde-fous "
          f"réellement testés.")
    if survivants:
        print("Survivants (protégés par un test décoratif) :")
        for g in survivants:
            print(f"  - {g.nom}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
