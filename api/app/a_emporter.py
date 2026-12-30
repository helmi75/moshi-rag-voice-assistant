"""La commande à emporter prise par l'assistante (ASSISTANTE-210) : ses outils, ce que le
prompt en dit, et ce que le serveur vérifie.

`llm.run_tool` reste la seule porte : il appelle `executer`. Le modèle propose des plats ; le
serveur décide de tout ce qui engage le restaurant : le plat existe, il n'est pas épuisé, le
prix est celui de la carte, l'heure est tenable, le client a répondu à un récapitulatif.

Rien de ce module ne sert un établissement dont l'option est éteinte : ses outils et son
prompt restent, au caractère près, ceux d'avant.
"""
import json
from datetime import datetime, timedelta
from typing import Optional

from loguru import logger

from . import accord, carte, commandes, db, disponibilite, horloge, notifications, tenants as fiches
from .dits import en_lettres
from .tenants import Tenant

_ARTICLES = {
    "type": "array",
    "description": "Les plats commandés, TOUS, à chaque appel de l'outil.",
    "items": {
        "type": "object",
        "properties": {
            "dish": {"type": "string", "description": "Nom du plat, recopié de la carte"},
            "quantity": {"type": "integer", "description": "Nombre de ce plat, avec ces options"},
            "options": {"type": "array", "items": {"type": "string"},
                        "description": "Choix et suppléments, recopiés de la carte"},
            "note": {"type": "string", "description": "Demande sur ce plat (« sans oignon »)"},
        },
        "required": ["dish", "quantity"],
    },
}
_HEURE = ("Heure de retrait au format HH:MM. À omettre pour « dès que possible » : l'outil rend "
          "la première heure tenable.")

_REMPLACE = ("Seulement pour CHANGER une commande déjà enregistrée : son order_number, rendu par "
             "find_order. Les plats envoyés la remplacent en entier.")

OUTILS = [
    {
        "name": "find_order",
        "description": (
            "Retrouve les commandes à emporter en cours de la personne qui appelle : plats, "
            "options, total, nom, heure. À appeler AVANT de parler d'une commande déjà "
            "enregistrée, de la changer ou de l'annuler. Les tables n'y sont pas : "
            "find_reservation."),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "check_order",
        "description": (
            "Vérifie une commande à emporter sans rien enregistrer : plats, options, prix, heure "
            "de retrait. Rend le total et la phrase de récapitulatif. À appeler avant chaque "
            "récapitulatif, et de nouveau dès que la commande change."),
        "input_schema": {
            "type": "object",
            "properties": {
                "items": _ARTICLES,
                "customer_name": {"type": "string", "description": "Nom du client"},
                "time": {"type": "string", "description": _HEURE},
                "replaces_order": {"type": "integer", "description": _REMPLACE},
            },
            "required": ["items"],
        },
    },
    {
        "name": "create_order",
        "description": (
            "Enregistre la commande à emporter et l'envoie en cuisine. Seulement après que le "
            "client a dit oui au récapitulatif rendu par check_order."),
        "input_schema": {
            "type": "object",
            "properties": {
                "items": _ARTICLES,
                "customer_name": {"type": "string", "description": "Nom du client"},
                "time": {"type": "string", "description": "Heure de retrait rendue par check_order, HH:MM"},
                "notes": {"type": "string", "description": "Demande sur toute la commande"},
                "in_addition": {"type": "boolean", "description": (
                    "Vrai seulement si le client a dit que c'est la commande d'une AUTRE personne, "
                    "en plus de celle déjà enregistrée pendant cet appel.")},
                "replaces_order": {"type": "integer", "description": _REMPLACE},
                "callback_number": {"type": "string", "description": (
                    "Numéro DICTÉ par un appelant masqué : les chiffres. Jamais inventé.")},
            },
            "required": ["items", "customer_name", "time"],
        },
    },
    {
        "name": "cancel_order",
        "description": (
            "Annule une commande à emporter de la personne qui appelle, tant que la cuisine ne l'a "
            "pas commencée. JAMAIS pour la changer (create_order avec replaces_order), ni pour une "
            "table (cancel_reservation). Demande d'abord : « Vous voulez annuler la commande de "
            "[nom], [total], prête à [heure] ? »"),
        "input_schema": {
            "type": "object",
            "properties": {
                "order_number": {"type": "integer", "description": (
                    "Numéro de la commande, seulement si l'outil en a trouvé plusieurs")},
            },
            "required": [],
        },
    },
]
NOMS = tuple(o["name"] for o in OUTILS)

# Entre la vérification et le « oui », le client parle : l'heure annoncée doit tenir encore,
# et une seconde vérification (un dessert ajouté) aussi. Minutes prises sur le délai réglé.
_TOLERANCE_VERIFIER, _TOLERANCE_CREER = 5, 10


# --- Ce que le prompt en dit --------------------------------------------------------------

def carte_du_prompt(tenant: Tenant) -> Optional[list[dict]]:
    """La carte à mettre dans le prompt, ou None quand l'option est éteinte. Lit la base :
    à appeler hors de la boucle, une fois, au décroché."""
    return carte.lister(tenant.id) if tenant.commandes_actives else None


def _plat_en_texte(article: dict) -> str:
    texte = f"{article['nom']} {carte.euros(article['prix'])}"
    for g in article["groupes"]:
        choix = ", ".join(c["nom"] + (f" +{carte.euros(c['supplement'])}" if c["supplement"] else "")
                          for c in g["choix"])
        texte += f" [{g['nom']}{' OBLIGATOIRE' if g['obligatoire'] else ''} : {choix}]"
    return texte + ("" if article["disponible"] else " (ÉPUISÉ)")


def _au_plus_tot(tenant: Tenant, instant: datetime) -> datetime:
    """La première heure que la cuisine peut tenir, à cinq minutes rondes."""
    pret = instant + timedelta(minutes=tenant.commandes_delai_min)
    return pret + timedelta(minutes=-pret.minute % 5)


def _retrait_possible(tenant: Tenant) -> tuple[str, bool]:
    """(ce que le prompt dit de l'heure, vrai si un retrait est possible aujourd'hui).

    Appel 343, dimanche 27/12/2026 : le plat, la cuisson, la boisson et le nom notés, puis « le
    restaurant est fermé aujourd'hui ». Les horaires étaient pourtant dans le prompt : ce qui se
    déduit s'oublie. Le serveur le calcule donc au décroché, et l'écrit en tête."""
    from .llm import maintenant

    horaires, instant = disponibilite.charger(tenant.opening_hours), maintenant()
    if not disponibilite.est_configure(horaires):
        return "", True
    au_plus_tot = _au_plus_tot(tenant, instant)
    premier = disponibilite.prochaine_ouverture(horaires, au_plus_tot)
    if premier == au_plus_tot:
        return "", True
    if premier and premier.date() == instant.date():
        return (f"""AUCUN retrait avant {_heure_en_clair(f"{premier:%H:%M}")} aujourd'hui. Dès qu'il parle de commander, dis-le et
demande si cela lui va, AVANT de noter un plat.
""", True)
    if disponibilite.ouvert_a(horaires, instant):
        raison = "Il est trop tard pour préparer une commande avant la fermeture (ne dis pas « fermé »)"
    elif disponibilite.ferme_le(horaires, instant.date()):
        raison = "Le restaurant est FERMÉ aujourd'hui"
    else:
        raison = "Plus aucun retrait n'est possible aujourd'hui"
    suite = (f"Prochain retrait possible : {horloge.en_toutes_lettres(premier.date())} à "
             f"{_heure_en_clair(f'{premier:%H:%M}')}, en rappelant ce jour-là." if premier
             else "Aucune date de réouverture connue : ne l'invente pas.")
    return f"{raison}. {suite}", False


def section_prompt(tenant: Tenant, articles: Optional[list[dict]], numero_masque: bool = False) -> str:
    if articles is None:
        return ""
    if tenant.commandes_pause or not articles:
        return """# Commande à emporter
Aucune commande n'est prise en ce moment. Dis-le simplement et propose un message
(take_message). N'invente aucune raison.

"""
    lignes = "\n".join(f"{c['nom']} : " + " ; ".join(_plat_en_texte(a) for a in c["articles"])
                       for c in carte.par_categorie(articles))
    quand, possible = _retrait_possible(tenant)
    if not possible:
        return f"""# Commande à emporter — AUCUNE aujourd'hui
{quand}
Dès qu'il parle de commander, ta PREMIÈRE phrase le dit, avec le prochain retrait possible.
Ne demande ni plat, ni cuisson, ni boisson, ni nom, et n'appelle pas check_order. Il veut
qu'on le rappelle : take_message.
Commande déjà enregistrée (relire, annuler) : find_order d'abord, et ne redis QUE ce qu'il rend.
La changer, une livraison, un paiement au téléphone : tu ne fais pas, prends un message.
Carte, seulement pour répondre à une question, prix en euros :
{lignes}

"""
    masque = "\n   Numéro masqué : demande un numéro où le joindre, pour callback_number." if numero_masque else ""
    # Une question à la place de l'autre, pas en plus : l'appel ne s'allonge pas (ASSISTANTE-217).
    relance = "« Et avec ça ? », une seule fois."
    if carte.a_des_boissons(articles):
        relance = """« Et comme boisson ? » s'il n'a rien pris à boire,
   sinon « Et avec ça ? ». UNE seule de ces questions, une seule fois dans l'appel, et
   aucune s'il a dit « c'est tout ». Il n'en veut pas : passe au nom, n'en reparle plus."""
    return f"""# Commande à emporter — dans l'ordre
{quand}Tu prends AUSSI les commandes à emporter, à retirer AUJOURD'HUI, payées sur place. Aucun
nombre de personnes à demander.
1. Note les plats de la carte ci-dessous, leur nombre et leurs options. Un choix
   OBLIGATOIRE manque : demande-le. Quand il a fini : {relance}
2. Le NOM, comme pour une réservation.{masque}
3. Appelle check_order (« Je vérifie tout de suite. »). Dès que possible, sauf s'il veut
   plus tard. Ne calcule JAMAIS un prix ni un total toi-même.
4. Dis le récapitulatif que l'outil rend, en question : plats, total, nom, heure.
   Il change quelque chose : check_order de nouveau, puis un nouveau récapitulatif.
   Il n'a pas compris (« comment ? », « allô ? ») : redis-le EN ENTIER, plus lentement.
   C'est la seule phrase à redire telle quelle.
5. Il confirme : appelle create_order. Après son retour SEULEMENT : « C'est enregistré,
   à tout à l'heure. Vous réglez sur place. »
- Commande déjà enregistrée (relire, changer, annuler) : find_order d'abord, et ne redis QUE
  ce qu'il rend. Changer : étapes 3 à 5 avec TOUS ses plats, les anciens gardés compris, et
  replaces_order. « Commande » veut dire à emporter, « réservation » une table : dans le
  doute, demande laquelle. Un autre nom est une autre commande, ne touche pas à la première.
- Autre jour, livraison, paiement au téléphone : tu ne fais pas, prends un message.
Plat absent de la carte ou ÉPUISÉ : dis-le, propose un plat proche de la carte.
Carte à emporter, prix en euros :
{lignes}

"""


# --- Dire un total et une heure -----------------------------------------------------------


def total_en_clair(total: int) -> str:
    """3150 → « trente et un euros cinquante », 905 → « neuf euros zéro cinq »."""
    euros, reste = divmod(total, 100)
    zero = "zéro " if 0 < reste < 10 else ""
    return f"{en_lettres(euros)} euro{'s' if euros > 1 else ''}" + (f" {zero}{en_lettres(reste)}" if reste else "")


def _heure_en_clair(heure: str) -> str:
    h, m = (int(x) for x in heure.split(":"))
    if m == 0 and h in (0, 12):
        return "minuit" if h == 0 else "midi"
    tete = "minuit" if h == 0 else "midi" if h == 12 else ("une heure" if h == 1 else
           "vingt et une heures" if h == 21 else f"{en_lettres(h)} heures")
    return tete + (f" {en_lettres(m)}" if m else "")


def _pret(tenant: Tenant, jour: str, heure: str) -> str:
    """« vers dix-neuf heures quarante », ou « à l'ouverture, à dix-neuf heures » quand le
    restaurant est encore fermé : à 18 h 23, « prêt vers dix-neuf heures » sans raison a fait
    demander au client de quoi on lui parlait (appel 311, 23/12/2026)."""
    from .llm import maintenant

    horaires = disponibilite.charger(tenant.opening_hours)
    creneau = datetime.strptime(f"{jour} {heure}", "%Y-%m-%d %H:%M")
    if disponibilite.est_configure(horaires) and not disponibilite.ouvert_a(horaires, maintenant()) \
            and disponibilite.debut_de_service(horaires, creneau):
        return f"à l'ouverture, à {_heure_en_clair(heure)}"
    return f"vers {_heure_en_clair(heure)}"


def _plats_en_clair(lignes: list[dict]) -> str:
    plats = []
    for ligne in lignes:
        details = ", ".join(x for x in (ligne["options"], ligne["note"]) if x)
        plats.append((f"{en_lettres(ligne['quantite'])} " if ligne["quantite"] > 1 else "")
                     + ligne["nom"] + (f" ({details})" if details else ""))
    return ", ".join(plats)


def recapitulatif(lignes: list[dict], total: int, pret: str, nom: Optional[str],
                  remplace: bool = False) -> str:
    return (f"Je récapitule{', à la place de la précédente' if remplace else ''} : "
            f"{_plats_en_clair(lignes)}, {total_en_clair(total)}, au nom de "
            f"{nom or '[nom]'}, prêt {pret}, c'est bien ça ?")


def _en_cours(commande: dict) -> dict:
    """Une commande enregistrée, telle que le modèle la lit : tout ce qu'il inventait sinon
    (« tous les deux à point », appel 331)."""
    return {"order_number": commande["numero"], "customer_name": commande["customer_name"],
            "time": commande["heure"], "total_euros": carte.euros(commande["total"]),
            "items": [{"dish": x["nom"], "quantity": x["quantite"], "options": x["options"] or "",
                       "note": x["note"] or ""} for x in commande["lignes"]],
            "notes": commande["notes"] or "",
            "modifiable": commande["statut"] == commandes.NOUVELLE}


# --- L'heure de retrait -------------------------------------------------------------------

def _heure_de_retrait(tenant: Tenant, demandee, tolerance: int) -> tuple[str, str, Optional[str]]:
    """(jour, heure, motif de refus). Sans heure demandée : la première tenable, à cinq
    minutes rondes. Le retrait est pour le service en cours : après minuit, une
    cuisine ouverte tard sert encore « ce soir »."""
    from .llm import _creneau_refuse, _hhmm, maintenant

    instant = maintenant()
    au_plus_tot = _au_plus_tot(tenant, instant)
    creneau = au_plus_tot
    if str(demandee or "").strip():
        try:
            heure = datetime.strptime(_hhmm(demandee), "%H:%M")
        except ValueError:
            return "", "", "Heure de retrait illisible : format HH:MM."
        creneau = instant.replace(hour=heure.hour, minute=heure.minute, second=0, microsecond=0)
        if creneau < instant and creneau.hour < 5 <= instant.hour:   # « minuit et demi », ce soir
            creneau += timedelta(days=1)
    limite = instant.replace(second=0, microsecond=0) + timedelta(
        minutes=tenant.commandes_delai_min - tolerance)
    jour, texte = creneau.date().isoformat(), f"{creneau:%H:%M}"
    refus = _creneau_refuse(tenant, jour, texte)
    if refus or creneau < limite:
        ferme_trop_tot = _creneau_refuse(tenant, au_plus_tot.date().isoformat(), f"{au_plus_tot:%H:%M}")
        if creneau <= au_plus_tot and ferme_trop_tot and disponibilite.ouvert_a(
                disponibilite.charger(tenant.opening_hours), instant):
            # Encore ouvert, mais plus le temps de préparer : le 25/12/2026 à 21 h 47, Marie a dit
            # fermé un restaurant qui fermait à 22 h. Et « trop tôt, propose 22:10 » suivi de
            # « 22:10, c'est fermé » l'aurait fait tourner en rond.
            return "", "", (f"Trop tard pour ce service : il est {instant:%H:%M}, la cuisine a besoin de "
                            f"{tenant.commandes_delai_min} minutes, et le retrait tomberait après la fermeture. "
                            "Le restaurant est encore ouvert : ne dis pas qu'il est fermé. Explique-le en une "
                            f"phrase. {ferme_trop_tot} S'il n'y a plus de service aujourd'hui : propose un message.")
        if creneau < limite and not ferme_trop_tot:
            return "", "", (f"Trop tôt : il est {instant:%H:%M} et la cuisine a besoin de "
                            f"{tenant.commandes_delai_min} minutes. Première heure possible : "
                            f"{au_plus_tot:%H:%M}. Propose-la.")
        return "", "", (f"Retrait impossible à {texte}. {refus or ferme_trop_tot} Une commande se retire "
                        "aujourd'hui seulement : pour un autre jour, prends un message.")
    return jour, texte, None


# --- Les quatre outils ---------------------------------------------------------------------

def _refus(message: str, **suite) -> str:
    return json.dumps({"error": message, **suite}, ensure_ascii=False)


def _entier(n):
    """2.0 vaut 2 : certains modèles écrivent leurs nombres ainsi."""
    return int(n) if isinstance(n, float) and n.is_integer() else n


def _demandes(articles) -> list[dict]:
    """Les plats du modèle, au format de `carte.chiffrer`. Un prix qu'il glisserait se perd ici."""
    if not isinstance(articles, list):
        return []
    return [{"plat": a.get("dish"), "quantite": _entier(a.get("quantity", 1)), "options": a.get("options"),
             "note": a.get("note")} if isinstance(a, dict) else a for a in articles]


async def executer(tenant: Tenant, name: str, tool_input: dict, caller_number: Optional[str],
                   call_id: Optional[int], echanges: Optional[list[dict]]) -> str:
    # Relu à chaque fois : « Suspendre les commandes » doit valoir pour l'appel en cours.
    tenant = await db.hors_boucle(fiches.get_by_id, tenant.id) or tenant
    if not tenant.commandes_actives:
        return _refus("Ce restaurant ne prend pas de commande au téléphone : prends un message.")
    if name == "find_order":
        return await _retrouver(tenant, caller_number, call_id)
    if name == "cancel_order":
        return await _annuler(tenant, tool_input, caller_number, call_id, echanges)
    if tenant.commandes_pause:
        return _refus("Les commandes sont suspendues en ce moment. Dis-le simplement, sans inventer "
                      "de raison, et propose un message (take_message).")
    try:
        if name == "check_order":
            return await _verifier(tenant, tool_input, caller_number, call_id)
        return await _creer(tenant, tool_input, caller_number, call_id, echanges)
    except carte.Refus as exc:
        return _refus(f"{exc} Rien n'est enregistré : corrige avec le client.")


async def _siennes(tenant: Tenant, caller_number: Optional[str], call_id: Optional[int]) -> list[dict]:
    """Seulement les commandes de CE numéro, ou de cet appel : un numéro de commande dicté
    n'ouvre rien."""
    return await db.hors_boucle(commandes.de_l_appelant, tenant.id, (caller_number or "").strip() or None, call_id)


async def _retrouver(tenant: Tenant, caller_number: Optional[str], call_id: Optional[int]) -> str:
    siennes = await _siennes(tenant, caller_number, call_id)
    if not siennes:
        return json.dumps({"commandes": [], "consigne": (
            "Aucune commande à emporter en cours à ce numéro. Dis-le. Il parle peut-être d'une table : "
            "find_reservation.")}, ensure_ascii=False)
    return json.dumps({"commandes": [_en_cours(c) for c in siennes], "consigne": (
        "Ne dis que ce qui est écrit ici. `modifiable` faux : la cuisine a commencé, elle ne se change ni "
        "ne s'annule plus par téléphone (take_message).")}, ensure_ascii=False)


async def _a_remplacer(tenant: Tenant, tool_input: dict, nom: str, caller_number: Optional[str],
                       call_id: Optional[int]) -> tuple[Optional[dict], Optional[str]]:
    """(la commande que celle-ci remplace, motif de refus). Un autre nom ne remplace rien, sauf
    pendant l'appel qui l'a prise : c'est alors un nom mal entendu qu'on corrige."""
    voulu = str(_entier(tool_input.get("replaces_order")) or "").strip()
    if not voulu:
        return None, None
    trouvee = next((c for c in await _siennes(tenant, caller_number, call_id) if str(c["numero"]) == voulu), None)
    if trouvee is None:
        return None, (f"Aucune commande n° {voulu} en cours à ce numéro : appelle find_order.")
    if trouvee["statut"] != commandes.NOUVELLE:
        return None, _COMMENCEE
    if nom and not (call_id is not None and trouvee["call_id"] == call_id) and not commandes.meme_client(
            trouvee["customer_name"], nom):
        return None, (f"Une autre personne a passé cette commande : la n° {voulu} est au nom de {trouvee['customer_name']}, "
                      f"pas de {nom}. Ne la remplace pas : rappelle cet outil sans replaces_order.")
    return trouvee, None


_COMMENCEE = ("La cuisine a déjà commencé cette commande : elle ne se change ni ne s'annule plus par "
              "téléphone. Prends un message (take_message) pour l'équipe.")


async def _verifier(tenant: Tenant, tool_input: dict, caller_number: Optional[str],
                    call_id: Optional[int]) -> str:
    from .llm import _sur_une_ligne

    lignes, total = carte.chiffrer(await db.hors_boucle(carte.lister, tenant.id),
                                   _demandes(tool_input.get("items")))
    jour, heure, refus = _heure_de_retrait(tenant, tool_input.get("time"), _TOLERANCE_VERIFIER)
    if refus:
        return _refus(refus)
    nom = _sur_une_ligne(tool_input.get("customer_name"))
    ancienne, refus = await _a_remplacer(tenant, tool_input, nom, caller_number, call_id)
    if refus:
        return _refus(refus)
    nom = nom or (ancienne["customer_name"] if ancienne else "")
    return json.dumps(
        {"status": "ok", "total_euros": carte.euros(total), "time": heure,
         "recapitulatif": recapitulatif(lignes, total, _pret(tenant, jour, heure), nom, bool(ancienne)),
         "consigne": ("Rien n'est enregistré. " + ("" if nom else "Demande d'abord le nom. ")
                      + "Dis ce récapitulatif au client, DANS SA LANGUE mais avec les noms de plats de la carte, sans les "
                      "traduire, avec ce total et cette heure, attends son "
                      "oui, puis appelle create_order avec les mêmes plats et cette heure.")},
        ensure_ascii=False)


async def _creer(tenant: Tenant, tool_input: dict, caller_number: Optional[str],
                 call_id: Optional[int], echanges: Optional[list[dict]]) -> str:
    from .llm import _numero_de_rappel, _sur_une_ligne

    nom = _sur_une_ligne(tool_input.get("customer_name"))
    if not nom:
        return _refus("Nom manquant : demande le nom du client avant d'enregistrer.")
    if not str(tool_input.get("time") or "").strip():
        return _refus("Heure de retrait manquante : appelle d'abord check_order.")
    demandes = _demandes(tool_input.get("items"))
    articles = await db.hors_boucle(carte.lister, tenant.id)
    lignes, total = carte.chiffrer(articles, demandes)
    jour, heure, refus = _heure_de_retrait(tenant, tool_input.get("time"), _TOLERANCE_CREER)
    if refus:
        return _refus(refus)
    ancienne, refus = await _a_remplacer(tenant, tool_input, nom, caller_number, call_id)
    if refus:
        return _refus(refus)
    # Le total vaut pour toute la commande : un plat ajouté ou oublié depuis le récapitulatif
    # le change, et le client n'a pas dit oui à celui-là.
    demande = {"customer_name": nom, "time": heure, "total": total,
               "plats": [carte.noms_dits(articles, ligne) for ligne in lignes]}
    if not accord.donne(echanges, demande):
        return _refus(accord.refus(demande),
                      recapitulatif=recapitulatif(lignes, total, _pret(tenant, jour, heure), nom, bool(ancienne)))
    rappel, refus = _numero_de_rappel(tool_input, caller_number)
    if refus:
        return _refus(refus)
    telephone = (caller_number or "").strip() or None
    try:
        commande = await db.hors_boucle(
            commandes.creer, tenant.id, nom=nom[:80], jour=jour, heure=heure, demandes=demandes,
            telephone=telephone, numero_rappel=rappel, call_id=call_id, total_annonce=total,
            notes=_sur_une_ligne(tool_input.get("notes"))[:300] or None, sans_doublon=True,
            remplace=ancienne["id"] if ancienne else None, en_plus=tool_input.get("in_addition") is True)
    except commandes.Doublon as exc:
        c = exc.commande
        if not commandes.meme_client(c["customer_name"], nom):
            return _refus(
                f"La même commande vient d'être enregistrée pendant cet appel : n° {c['numero']}, au nom de "
                f"{c['customer_name']}. N'annule rien. Demande : « Je corrige le nom, ou c'est une deuxième "
                f"commande, pour {nom} ? » Un nom à corriger : rappelle cet outil avec replaces_order "
                f"{c['numero']}. Une deuxième : avec in_addition.", deja_enregistree=True)
        return _refus(
            f"Une commande est déjà enregistrée pour ce client : n° {c['numero']}, au nom de {c['customer_name']}, "
            f"{_plats_en_clair(c['lignes'])}, {total_en_clair(c['total'])}, prête {_pret(tenant, c['jour'], c['heure'])}. "
            "N'en crée pas une seconde et n'annule rien : dis-lui qu'elle est bien prise. S'il veut la "
            f"changer : rappelle cet outil avec replaces_order {c['numero']}. S'il en veut une en plus : "
            "prends un message.", deja_enregistree=True)
    except commandes.NonRemplacable:
        return _refus(_COMMENCEE)
    except commandes.PrixChange:
        return _refus("La carte vient de changer : appelle check_order et refais le récapitulatif.")
    if ancienne:
        notifications.planifier(tenant, "commande_annulee", {
            "commande": ancienne, "appel_id": call_id, "remplacee_par": commande["numero"]})
    notifications.planifier(tenant, "commande_creee", {"commande": commande, "appel_id": call_id})
    logger.info(f"commande n° {commande['numero']} enregistrée pour l'établissement {tenant.id}")
    return json.dumps(
        {"status": "confirmed", "order_number": commande["numero"], "time": heure,
         "consigne": f"Dis, dans la langue du client : « C'est enregistré, au nom de {commande['customer_name']}, prêt "
                     f"{_pret(tenant, jour, heure)}. Vous réglez sur place. »"
                     + (" Elle remplace la précédente, qui n'existe plus : dis-le aussi." if ancienne else "")},
        ensure_ascii=False)


async def _annuler(tenant: Tenant, tool_input: dict, caller_number: Optional[str],
                   call_id: Optional[int], echanges: Optional[list[dict]]) -> str:
    """Seulement une commande de cette personne, et seulement après qu'elle a répondu à une
    question qui nomme CELLE-LÀ (`accord.annulation_donnee`)."""
    toutes = siennes = await _siennes(tenant, caller_number, call_id)
    voulu = str(tool_input.get("order_number") or "").strip()
    if voulu and siennes:
        nommees = [c for c in siennes if str(c["numero"]) == voulu]
        if not nommees and len(siennes) == 1:
            return _refus(f"Ce numéro n'a pas de commande n° {voulu}. La seule en cours est la n° "
                          f"{siennes[0]['numero']}, pour {siennes[0]['heure']} : demande si c'est bien "
                          "celle-là avant de l'annuler.")
        siennes = nommees or siennes
    if not siennes:
        return _refus("Aucune commande en cours à ce numéro. Ne prétends pas l'avoir trouvée ; "
                      "propose un message. N'annule pas une table à la place.")
    if len(siennes) > 1:
        return _refus("Plusieurs commandes à ce numéro : demande laquelle, puis rappelle cet outil "
                      "avec order_number.",
                      commandes=[_en_cours(c) for c in siennes])
    commande = siennes[0]
    if commande["statut"] != commandes.NOUVELLE:
        return _refus(_COMMENCEE)
    chose = _a_annuler(commande)
    if not accord.annulation_donnee(echanges, chose, [_a_annuler(c) for c in toutes if c["id"] != commande["id"]]):
        return _refus(accord.refus_annulation(chose, (
            f"Vous voulez annuler la commande de {commande['customer_name']}, {_plats_en_clair(commande['lignes'])}, "
            f"{total_en_clair(commande['total'])}, prête {_pret(tenant, commande['jour'], commande['heure'])} ?")))
    if not await db.hors_boucle(commandes.annuler, tenant.id, commande["id"], commandes.NOUVELLE):
        return _refus(_COMMENCEE)
    notifications.planifier(tenant, "commande_annulee", {"commande": commande, "appel_id": call_id})
    restent = [_en_cours(c) for c in toutes if c["id"] != commande["id"]]
    return json.dumps(
        {"status": "cancelled", **_en_cours(commande) | {"modifiable": False}, "restent": restent,
         "consigne": "Dis laquelle est annulée : le nom et les plats. " + (
             "Les commandes de `restent` tiennent toujours." if restent else "Il ne reste aucune commande à emporter.")},
        ensure_ascii=False)


def _a_annuler(commande: dict) -> dict:
    return {"nature": "commande", "ref": commande["id"], "nom": commande["customer_name"], "heure": commande["heure"],
            "total": commande["total"], "plats": [x["nom"] for x in commande["lignes"]]}
