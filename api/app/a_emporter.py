"""La commande à emporter prise par l'assistante (ASSISTANTE-210) : ses outils, ce que le
prompt en dit, et ce que le serveur vérifie.

`llm.run_tool` reste la seule porte : il appelle `executer`. Le modèle propose des plats ; le
serveur décide de tout ce qui engage le restaurant : le plat existe, il n'est pas épuisé, le
prix est celui de la carte, l'heure est tenable, le client a répondu à un récapitulatif.

Rien de ce module ne sert un établissement dont l'option est éteinte : ses outils et son
prompt restent, au caractère près, ceux d'avant.
"""
import json
import re
from datetime import datetime, timedelta
from typing import Optional

from loguru import logger

from . import accord, carte, commandes, db, notifications, tenants as fiches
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

OUTILS = [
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
                "callback_number": {"type": "string", "description": (
                    "Numéro DICTÉ par un appelant masqué : les chiffres. Jamais inventé.")},
            },
            "required": ["items", "customer_name", "time"],
        },
    },
    {
        "name": "cancel_order",
        "description": (
            "Annule la commande à emporter de la personne qui appelle, tant que la cuisine ne l'a "
            "pas commencée. Fais confirmer à l'oral avant d'appeler."),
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
    masque = "\n   Numéro masqué : demande un numéro où le joindre, pour callback_number." if numero_masque else ""
    return f"""# Commande à emporter — dans l'ordre
Tu prends AUSSI les commandes à emporter, à retirer AUJOURD'HUI, payées sur place. Aucun
nombre de personnes à demander.
1. Note les plats de la carte ci-dessous, leur nombre et leurs options. Un choix
   OBLIGATOIRE manque : demande-le. Quand il a fini : « Et avec ça ? », une seule fois.
2. Le NOM, comme pour une réservation.{masque}
3. Appelle check_order (« Je vérifie tout de suite. »). Dès que possible, sauf s'il veut
   plus tard. Ne calcule JAMAIS un prix ni un total toi-même.
4. Dis le récapitulatif que l'outil rend, en question : plats, total, nom, heure.
   Il change quelque chose : check_order de nouveau, puis un nouveau récapitulatif.
5. Il confirme : appelle create_order. Après son retour SEULEMENT : « C'est enregistré,
   à tout à l'heure. Vous réglez sur place. »
- Changer une commande enregistrée : cancel_order, puis une nouvelle commande.
- Autre jour, livraison, paiement au téléphone : tu ne fais pas, prends un message.
Plat absent de la carte ou ÉPUISÉ : dis-le, propose un plat proche de la carte.
Carte à emporter, prix en euros :
{lignes}

"""


# --- Dire un total et une heure -----------------------------------------------------------

_UNITES = ("zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze "
           "quinze seize dix-sept dix-huit dix-neuf").split()
_DIZAINES = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante", 7: "soixante",
             8: "quatre-vingt", 9: "quatre-vingt"}
_UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
          "fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def en_lettres(n: int) -> str:
    """31 → « trente et un ». Au-delà de 999, les chiffres."""
    if n < 20:
        return _UNITES[n]
    if n < 100:
        dizaine, unite = divmod(n, 10)
        if dizaine in (7, 9):
            unite += 10
        if not unite:
            return _DIZAINES[dizaine] + ("s" if dizaine == 8 else "")
        lien = " et " if unite in (1, 11) and dizaine < 8 else "-"
        return f"{_DIZAINES[dizaine]}{lien}{_UNITES[unite]}"
    if n < 1000:
        centaine, reste = divmod(n, 100)
        tete = "cent" if centaine == 1 else f"{_UNITES[centaine]} cent" + ("" if reste else "s")
        return f"{tete} {en_lettres(reste)}" if reste else tete
    return str(n)


def _en_anglais(n: int) -> str:
    if n < 20:
        return _UNITS[n]
    if n < 100:
        return _TENS[n // 10] + (f" {_UNITS[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{_UNITS[n // 100]} hundred" + (f" and {_en_anglais(n % 100)}" if n % 100 else "")
    return str(n)


def total_en_clair(total: int) -> str:
    """3150 → « trente et un euros cinquante »."""
    euros, reste = divmod(total, 100)
    return f"{en_lettres(euros)} euro{'s' if euros > 1 else ''}" + (f" {en_lettres(reste)}" if reste else "")


def _heure_en_clair(heure: str) -> str:
    h, m = (int(x) for x in heure.split(":"))
    if m == 0 and h in (0, 12):
        return "minuit" if h == 0 else "midi"
    tete = "minuit" if h == 0 else "midi" if h == 12 else ("une heure" if h == 1 else
           "vingt et une heures" if h == 21 else f"{en_lettres(h)} heures")
    return tete + (f" {en_lettres(m)}" if m else "")


def total_dit(texte: str, total: int) -> bool:
    """Ce total a-t-il été prononcé ? En lettres ou en chiffres (GPT-Live transcrit « 31,50 € »),
    en français ou en anglais. « Vingt heures » n'est pas « vingt euros »."""
    from .llm import _mots

    def simple(mots) -> str:
        return " ".join(_mots(mots).replace(" and ", " ").replace(" et ", " ").split())

    # « 31.50 » et « 31,50 » deviennent « 31 50 » ; le signe, lui, doit rester un mot.
    dit = f" {simple(texte.replace('€', ' euros '))} "
    euros, reste = divmod(total, 100)
    centimes = "|".join(sorted({simple(f(reste)) for f in (en_lettres, _en_anglais)} | {f"{reste:02d}"}
                               | ({f"zéro {en_lettres(reste)}"} if reste < 10 else set())))
    for forme in {simple(f(euros)) for f in (en_lettres, _en_anglais, str)}:
        # Pas « trente et un » au bout de « cent trente et un ».
        debut = rf"(?<! cent)(?<! cents)(?<! hundred) {forme}"
        if reste:
            motif = rf"{debut} (?:euros? (?:{centimes}) |(?:{centimes}) euro)"
        else:
            motif = rf"{debut}(?: 00)? euros? (?!(?:{_CENTIMES_DITS}) )"
        if re.search(motif, dit):
            return True
    return False


def heure_dite(texte: str, heure: str) -> bool:
    """Cette heure de retrait a-t-elle été prononcée ? L'heure ronde suffit, les minutes se
    transcrivent mal. Cherchée AVEC le mot « heure » en français : « vingt-trois euros » n'est
    pas vingt heures, et le total est dans la même phrase."""
    from .llm import _mots

    mots = _mots(texte).replace(" et ", " ")
    h, m = (int(x) for x in heure.split(":"))
    if (h == 12 and re.search(" (?:midi|noon) ", mots)) or (h == 0 and re.search(" (?:minuit|midnight) ", mots)):
        return True
    possibles = {h, h - 12 if h > 12 else h}
    if m >= 30 and re.search(" (?:moins|to) ", mots):      # « huit heures moins le quart »
        possibles |= {(p + 1) % 24 for p in possibles}
    for p in possibles:
        lettres = " ".join(_mots(en_lettres(p)).replace(" et ", " ").split())
        # Pas la fin d'un autre nombre : « vingt-DEUX heures ».
        if re.search(rf"(?<! vingt) (?:{lettres}|{lettres}e|{p}) heures? | 0?{p} ?(?:h|:) ?[0-9]{{0,2}} ", mots):
            return True
        if re.search(rf" {_en_anglais(p)} (?!euro)", mots) and re.search(
                " (?:ready|pick|right|correct|at|around|for|p m|pm) ", mots):
            return True
    return False


# « Trente et un euros CINQUANTE » n'est pas trente et un euros.
_CENTIMES_DITS = r"[1-9]\d|" + "|".join(
    f(n) for n in range(10, 100, 5) for f in (en_lettres, _en_anglais)).replace("-", " ").replace(" et ", " ")


def recapitulatif(lignes: list[dict], total: int, heure: str, nom: Optional[str]) -> str:
    plats = []
    for ligne in lignes:
        details = ", ".join(x for x in (ligne["options"], ligne["note"]) if x)
        plats.append((f"{en_lettres(ligne['quantite'])} " if ligne["quantite"] > 1 else "")
                     + ligne["nom"] + (f" ({details})" if details else ""))
    return (f"Je récapitule : {', '.join(plats)}, {total_en_clair(total)}, au nom de "
            f"{nom or '[nom]'}, prêt vers {_heure_en_clair(heure)}, c'est bien ça ?")


# --- L'heure de retrait -------------------------------------------------------------------

def _heure_de_retrait(tenant: Tenant, demandee, tolerance: int) -> tuple[str, str, Optional[str]]:
    """(jour, heure, motif de refus). Sans heure demandée : la première tenable, à cinq
    minutes rondes. Le retrait est pour le service en cours : après minuit, une
    cuisine ouverte tard sert encore « ce soir »."""
    from .llm import _creneau_refuse, _hhmm, maintenant

    instant = maintenant()
    au_plus_tot = instant + timedelta(minutes=tenant.commandes_delai_min)
    au_plus_tot += timedelta(minutes=-au_plus_tot.minute % 5)
    creneau = au_plus_tot
    if str(demandee or "").strip():
        try:
            heure = datetime.strptime(_hhmm(demandee), "%H:%M")
        except ValueError:
            return "", "", "Heure de retrait illisible : format HH:MM."
        creneau = instant.replace(hour=heure.hour, minute=heure.minute, second=0, microsecond=0)
        if creneau < instant - timedelta(hours=12) and creneau.hour < 5:
            creneau += timedelta(days=1)
        limite = instant.replace(second=0, microsecond=0) + timedelta(
            minutes=tenant.commandes_delai_min - tolerance)
        if creneau < limite:
            return "", "", (f"Trop tôt : il est {instant:%H:%M} et la cuisine a besoin de "
                            f"{tenant.commandes_delai_min} minutes. Première heure possible : "
                            f"{au_plus_tot:%H:%M}. Propose-la.")
    jour, texte = creneau.date().isoformat(), f"{creneau:%H:%M}"
    refus = _creneau_refuse(tenant, jour, texte)
    if refus:
        return "", "", (f"Retrait impossible à {texte}. {refus} Une commande se retire "
                        "aujourd'hui seulement : pour un autre jour, prends un message.")
    return jour, texte, None


# --- Les trois outils ---------------------------------------------------------------------

def _refus(message: str, **suite) -> str:
    return json.dumps({"error": message, **suite}, ensure_ascii=False)


def _demandes(articles) -> list[dict]:
    """Les plats du modèle, au format de `carte.chiffrer`. Un prix qu'il glisserait se perd ici."""
    if not isinstance(articles, list):
        return []
    return [{"plat": a.get("dish"), "quantite": a.get("quantity", 1), "options": a.get("options"),
             "note": a.get("note")} if isinstance(a, dict) else a for a in articles]


async def executer(tenant: Tenant, name: str, tool_input: dict, caller_number: Optional[str],
                   call_id: Optional[int], echanges: Optional[list[dict]]) -> str:
    # Relu à chaque fois : « Suspendre les commandes » doit valoir pour l'appel en cours.
    tenant = await db.hors_boucle(fiches.get_by_id, tenant.id) or tenant
    if not tenant.commandes_actives:
        return _refus("Ce restaurant ne prend pas de commande au téléphone : prends un message.")
    if name == "cancel_order":
        return await _annuler(tenant, tool_input, caller_number, call_id)
    if tenant.commandes_pause:
        return _refus("Les commandes sont suspendues en ce moment. Dis-le simplement, sans inventer "
                      "de raison, et propose un message (take_message).")
    try:
        if name == "check_order":
            return await _verifier(tenant, tool_input)
        return await _creer(tenant, tool_input, caller_number, call_id, echanges)
    except carte.Refus as exc:
        return _refus(f"{exc} Rien n'est enregistré : corrige avec le client.")


async def _verifier(tenant: Tenant, tool_input: dict) -> str:
    from .llm import _sur_une_ligne

    lignes, total = carte.chiffrer(await db.hors_boucle(carte.lister, tenant.id),
                                   _demandes(tool_input.get("items")))
    _, heure, refus = _heure_de_retrait(tenant, tool_input.get("time"), _TOLERANCE_VERIFIER)
    if refus:
        return _refus(refus)
    nom = _sur_une_ligne(tool_input.get("customer_name"))
    return json.dumps(
        {"status": "ok", "total_euros": carte.euros(total), "time": heure,
         "recapitulatif": recapitulatif(lignes, total, heure, nom),
         "consigne": ("Rien n'est enregistré. " + ("" if nom else "Demande d'abord le nom. ")
                      + "Dis ce récapitulatif au client, avec ce total et cette heure, attends son "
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
    lignes, total = carte.chiffrer(await db.hors_boucle(carte.lister, tenant.id), demandes)
    jour, heure, refus = _heure_de_retrait(tenant, tool_input.get("time"), _TOLERANCE_CREER)
    if refus:
        return _refus(refus)
    # Le total vaut pour toute la commande : un plat ajouté ou oublié depuis le récapitulatif
    # le change, et le client n'a pas dit oui à celui-là.
    demande = {"customer_name": nom, "time": heure, "total": total}
    if not accord.donne(echanges, demande):
        return _refus(accord.refus(demande), recapitulatif=recapitulatif(lignes, total, heure, nom))
    rappel, refus = _numero_de_rappel(tool_input, caller_number)
    if refus:
        return _refus(refus)
    telephone = (caller_number or "").strip() or None
    try:
        commande = await db.hors_boucle(
            commandes.creer, tenant.id, nom=nom[:80], jour=jour, heure=heure, demandes=demandes,
            telephone=telephone, numero_rappel=rappel, call_id=call_id, total_annonce=total,
            notes=_sur_une_ligne(tool_input.get("notes"))[:300] or None, sans_doublon=True)
    except commandes.Doublon as exc:
        return _refus(
            f"Une commande est déjà enregistrée pour ce client (n° {exc.numero}). N'en crée pas une "
            "seconde. S'il veut la changer : cancel_order, puis une nouvelle commande.")
    except commandes.PrixChange:
        return _refus("La carte vient de changer : appelle check_order et refais le récapitulatif.")
    notifications.planifier(tenant, "commande_creee", {"commande": commande, "appel_id": call_id})
    logger.info(f"commande n° {commande['numero']} enregistrée pour l'établissement {tenant.id}")
    return json.dumps(
        {"status": "confirmed", "order_number": commande["numero"], "time": heure,
         "consigne": f"Dis : « C'est enregistré, au nom de {commande['customer_name']}, prêt vers "
                     f"{_heure_en_clair(heure)}. Vous réglez sur place. »"}, ensure_ascii=False)


async def _annuler(tenant: Tenant, tool_input: dict, caller_number: Optional[str],
                   call_id: Optional[int]) -> str:
    """Seulement les commandes de CE numéro, ou de cet appel : un numéro de commande dicté
    n'ouvre rien."""
    siennes = await db.hors_boucle(commandes.de_l_appelant, tenant.id,
                                   (caller_number or "").strip() or None, call_id)
    voulu = str(tool_input.get("order_number") or "").strip()
    if voulu and len(siennes) > 1:
        siennes = [c for c in siennes if str(c["numero"]) == voulu]
    if not siennes:
        return _refus("Aucune commande en cours à ce numéro. Ne prétends pas l'avoir trouvée ; "
                      "propose un message.")
    if len(siennes) > 1:
        return _refus("Plusieurs commandes à ce numéro : demande laquelle, puis rappelle cet outil "
                      "avec order_number.",
                      commandes=[{"order_number": c["numero"], "time": c["heure"],
                                  "plats": ", ".join(x["nom"] for x in c["lignes"])} for c in siennes])
    commande = siennes[0]
    if not await db.hors_boucle(commandes.annuler, tenant.id, commande["id"], commandes.NOUVELLE):
        return _refus("La cuisine a déjà commencé cette commande : elle ne s'annule plus par "
                      "téléphone. Prends un message (take_message) pour l'équipe.")
    notifications.planifier(tenant, "commande_annulee", {"commande": commande, "appel_id": call_id})
    return json.dumps({"status": "cancelled", "order_number": commande["numero"]}, ensure_ascii=False)
