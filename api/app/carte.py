"""La carte à emporter d'un établissement : plats, prix, options, « épuisé » (ASSISTANTE-208).

La base de connaissances (« Ce que l'IA sait ») est un texte : l'assistante peut le citer,
mais le serveur ne peut ni y vérifier un plat, ni y calculer un total. Une commande, elle,
engage un prix. Il se lit donc ICI, et nulle part ailleurs : `chiffrer` est le seul calcul,
et il ne reçoit jamais de prix de l'extérieur.

Les prix sont des CENTIMES entiers : additionner des flottants finit par afficher 30,99 €.
Toute lecture et toute écriture portent `tenant_id` : l'identifiant d'un plat vient d'une
adresse ou du modèle, il n'ouvre rien à lui seul.
"""
import re
import unicodedata
from typing import Optional

from . import db

NOM_MAX = 60
CATEGORIE_MAX = 40
ARTICLES_MAX = 150        # la carte part dans le prompt, relu à chaque phrase de l'appel
OPTIONS_MAX = 30          # par plat
PRIX_MAX = 100_000        # 1 000 € : au-delà, une faute de frappe
QUANTITE_MAX = 30         # par ligne ; au-delà, c'est au restaurant de voir
COMMANDE_MAX = 50         # plats en tout : sinon, répéter le plat contournait la limite

# « 8 50 » et « 8€50 » sont refusés : en ôtant l'espace ou le signe, ils valaient 850 €.
_PRIX = re.compile(r"([0-9]{1,5})(?:[.,]([0-9]{1,2}))?\s*€?")
# « fromage 1,50 € », « + » oublié : le supplément entrait dans le nom, et valait 0 €.
_PRIX_DANS_LE_NOM = re.compile(r"€|[0-9][.,][0-9]{2}$")
# « fromage +1,50 » : le supplément est à la fin, précédé d'un « + ».
_CHOIX = re.compile(r"(.*?)(?:\s*\+\s*([\d.,\s]+)€?)?")


class Refus(Exception):
    """La saisie ou la commande ne tient pas. Le message se lit tel quel."""


def _ligne(texte) -> str:
    """Sur une seule ligne, sans caractère de contrôle : ce texte part dans le prompt."""
    propre = "".join(c if c.isprintable() else " " for c in str(texte or ""))
    return " ".join(propre.split())


def cle(nom) -> str:
    """La forme comparable d'un nom : « Crème Brûlée » et « creme brulee » sont le même plat."""
    plat = unicodedata.normalize("NFD", _ligne(nom).casefold().replace("œ", "oe"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in plat if not unicodedata.combining(c))))


def centimes(saisie) -> Optional[int]:
    """« 12 », « 12,5 », « 12.50 € » → centimes. None si ce n'est pas un prix."""
    trouve = _PRIX.fullmatch(str(saisie or "").strip())
    if not trouve:
        return None
    total = int(trouve[1]) * 100 + int((trouve[2] or "0").ljust(2, "0"))
    return total if total <= PRIX_MAX else None


def euros(montant: int) -> str:
    """1250 → « 12,50 »."""
    return f"{int(montant) // 100},{int(montant) % 100:02d}"


# --- Les options, saisies en texte -------------------------------------------------------

def options_depuis_texte(texte: Optional[str]) -> list[dict]:
    """Une ligne par groupe : « Cuisson (obligatoire) : saignant ; à point » ou
    « Suppléments : fromage +1,50 ; bacon +2 ». Lève `Refus` sur une ligne illisible :
    une option ignorée en silence serait une option jamais proposée."""
    options: list[dict] = []
    vus: dict[str, str] = {}
    groupes: set[str] = set()
    for brute in str(texte or "").splitlines():
        if not brute.strip():
            continue
        groupe, deux_points, suite = brute.partition(":")
        obligatoire = bool(re.search(r"\(\s*obligatoire\s*\)", groupe, re.IGNORECASE))
        groupe = _ligne(re.sub(r"\(\s*obligatoire\s*\)", "", groupe, flags=re.IGNORECASE))
        if not deux_points or not cle(groupe) or len(groupe) > CATEGORIE_MAX:
            raise Refus(f"Option illisible : « {_ligne(brute)[:60]} ». Écrivez par exemple "
                        "« Suppléments : fromage +1,50 ; bacon +2 ».")
        if cle(groupe) in groupes:
            raise Refus(f"Le groupe d'options « {groupe} » est écrit deux fois.")
        groupes.add(cle(groupe))
        choix = [_ligne(c) for c in suite.split(";") if c.strip()]
        if not choix:
            raise Refus(f"Le groupe d'options « {groupe} » n'a aucun choix.")
        for un in choix:
            nom, supplement = _CHOIX.fullmatch(un).groups()
            nom = _ligne(nom)
            prix = centimes(supplement) if supplement else 0
            if not cle(nom) or "+" in nom or len(nom) > NOM_MAX or prix is None:
                raise Refus(f"Choix illisible dans « {groupe} » : « {un[:60]} ».")
            if _PRIX_DANS_LE_NOM.search(nom):
                raise Refus(f"« {un[:60]} » : un supplément s'écrit avec un « + », par exemple "
                            "« fromage +1,50 ».")
            if re.search(r",(?![0-9])", nom):
                raise Refus(f"« {un[:60]} » : séparez les choix par un point-virgule.")
            # L'assistante désigne un choix par son seul nom : le même dans deux groupes, et le
            # second serait impossible à choisir, ou jamais facturé.
            if cle(nom) in vus:
                raise Refus(f"« {nom} » est écrit deux fois (« {vus[cle(nom)]} » et « {groupe} ») : "
                            "donnez deux noms différents.")
            vus[cle(nom)] = groupe
            options.append({"groupe": groupe, "nom": nom, "supplement": prix,
                            "obligatoire": obligatoire})
    if len(options) > OPTIONS_MAX:
        raise Refus(f"{OPTIONS_MAX} choix au plus par plat.")
    return options


def options_en_texte(article: Optional[dict]) -> str:
    """L'inverse de `options_depuis_texte`, pour remplir le formulaire."""
    lignes = []
    for groupe in (article or {}).get("groupes", []):
        marque = " (obligatoire)" if groupe["obligatoire"] else ""
        choix = " ; ".join(c["nom"] + (f" +{euros(c['supplement'])}" if c["supplement"] else "")
                           for c in groupe["choix"])
        lignes.append(f"{groupe['nom']}{marque} : {choix}")
    return "\n".join(lignes)


# --- Lecture -----------------------------------------------------------------------------

def _articles(conn, tenant_id: int) -> list[dict]:
    articles = [dict(r) for r in conn.execute(
        "SELECT * FROM carte_articles WHERE tenant_id = ? ORDER BY position, id", (tenant_id,))]
    par_id = {a["id"]: a for a in articles}
    for a in articles:
        a["disponible"], a["groupes"] = bool(a["disponible"]), []
    for o in conn.execute(
            """SELECT o.* FROM carte_options o JOIN carte_articles a ON a.id = o.article_id
               WHERE a.tenant_id = ? ORDER BY o.id""", (tenant_id,)):
        groupes = par_id[o["article_id"]]["groupes"]
        if not groupes or groupes[-1]["nom"] != o["groupe"]:
            groupes.append({"nom": o["groupe"], "obligatoire": bool(o["obligatoire"]), "choix": []})
        groupes[-1]["choix"].append({"nom": o["nom"], "supplement": o["supplement"]})
    return articles


def lister(tenant_id: int) -> list[dict]:
    """Tous les plats, dans l'ordre de la carte, leurs options groupées."""
    with db.get_conn() as conn:
        return _articles(conn, tenant_id)


def par_categorie(articles: list[dict]) -> list[dict]:
    """Les plats regroupés, les catégories dans l'ordre où elles apparaissent."""
    groupes: dict[str, dict] = {}
    for a in articles:
        groupes.setdefault(cle(a["categorie"]), {"nom": a["categorie"], "articles": []})[
            "articles"].append(a)
    return list(groupes.values())


# Une boisson se reconnaît au nom que le restaurateur a donné à sa catégorie. L'alcool est écarté,
# dans ce nom comme dans celui du plat : Marie n'y pousse pas, rien ne vérifie l'âge. Un alcool
# sous un nom inconnu d'ici (« Côtes du Rhône » rangé dans « Boissons ») passe donc encore.
_BOISSONS = {"boisson", "boissons", "boire", "soft", "softs", "soda", "sodas", "jus", "eau", "eaux", "limonade",
             "limonades", "canette", "canettes", "rafraichissement", "rafraichissements", "drink", "drinks",
             "bebida", "bebidas", "bevande", "bibite"}
_ALCOOL = re.compile(
    r"\b(?:al[ck]o+h?ol\w*|vins?|vini|vino|wines?|bieres?|beers?|birr[ae]|cervezas?|cocktails?|aperitifs?|digestifs?|fortes?"
    r"|spiritueu\w+|spirits?|liqueurs?|champagnes?|prosecco|cidres?|roses?|pression|pintes?|spritz|mojitos?|kirs?"
    r"|whisk\w+|rhums?|vodka|gin|pastis|ricard|heineken|leffe|peroni|moretti|1664)\b")
_COMPOSE = {"menu", "menus", "formule", "formules", "plat", "plats"}      # « Menus avec boisson »


def _alcool(nom) -> bool:
    texte = cle(nom)
    return bool(_ALCOOL.search(texte)) and "sans alcool" not in texte


def a_des_boissons(articles: list[dict]) -> bool:
    """Y a-t-il de quoi répondre à « Et comme boisson ? » : une boisson en vente, sans alcool reconnu."""
    for a in articles:
        mots = set(cle(a["categorie"]).split())
        if (a["disponible"] and mots & _BOISSONS and not mots & _COMPOSE
                and not _alcool(a["categorie"]) and not _alcool(a["nom"])):
            return True
    return False


def noms_dits(articles: list[dict], ligne: dict) -> tuple[str, ...]:
    """Les noms sous lesquels cette ligne de commande se dit : celui de la carte, et le choix du
    client quand c'est lui qui nomme l'article. « Soda 33 cl », choix « Coca cola » : tout le monde
    dit « un Coca » (appels 349 à 351, 30/12/2026).

    Le groupe doit donc s'appeler comme l'article (« Soda »), ou « Boisson » pour une boisson,
    sans rien d'autre : ni « Choix de cuisson » ni « Taille du soda » ne nomment quoi que ce
    soit. Et la boisson d'un menu ne nomme pas le menu."""
    article = next((a for a in articles if a["nom"] == ligne["nom"]), None)
    nom = set(cle(ligne["nom"]).split())
    categorie = set(cle(article["categorie"]).split()) if article else set()
    if article is None or (nom | categorie) & _COMPOSE:
        return (ligne["nom"],)
    boisson = _BOISSONS if categorie & _BOISSONS else set()
    pris = ligne["options"].split(", ")
    choix = [c["nom"] for g in article["groupes"] if any(set(cle(g["nom"]).split()) <= noms for noms in (nom, boisson))
             for c in g["choix"] if c["nom"] in pris and any(len(mot) > 1 for mot in cle(c["nom"]).split())]
    return (ligne["nom"], *choix)


def lire(tenant_id: int, article_id: int) -> Optional[dict]:
    return next((a for a in lister(tenant_id) if a["id"] == article_id), None)


def compter(tenant_id: int) -> int:
    with db.get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM carte_articles WHERE tenant_id = ?",
                            (tenant_id,)).fetchone()[0]


# --- Écriture ----------------------------------------------------------------------------

def enregistrer(tenant_id: int, article_id: Optional[int], *, nom, categorie, prix,
                options: Optional[str] = "") -> Optional[int]:
    """Crée le plat (`article_id` None) ou le modifie. Rend son identifiant, ou None si ce
    plat n'est pas (ou plus) à cet établissement. Lève `Refus` sur une saisie invalide."""
    nom, categorie = _ligne(nom), _ligne(categorie) or "Plats"
    if not cle(nom):
        raise Refus("Le nom du plat est vide.")
    if len(nom) > NOM_MAX or len(categorie) > CATEGORIE_MAX:
        raise Refus(f"Nom trop long : {NOM_MAX} caractères au plus, {CATEGORIE_MAX} pour la catégorie.")
    montant = centimes(prix)
    if not montant:
        raise Refus(f"Prix refusé : « {_ligne(prix)[:20]} ». Écrivez par exemple 12,50.")
    choix = options_depuis_texte(options)
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existants = _articles(conn, tenant_id)
        if article_id is not None and all(a["id"] != article_id for a in existants):
            return None
        # L'assistante désigne un plat par son nom : deux plats du même nom, et le client
        # recevrait l'un au prix de l'autre.
        if any(a["id"] != article_id and cle(a["nom"]) == cle(nom) for a in existants):
            raise Refus(f"« {nom} » est déjà sur la carte.")
        if article_id is None:
            if len(existants) >= ARTICLES_MAX:
                raise Refus(f"{ARTICLES_MAX} plats au plus : la carte est relue à chaque phrase "
                            "de l'appel.")
            article_id = conn.execute(
                """INSERT INTO carte_articles (tenant_id, categorie, nom, prix, position)
                   VALUES (?, ?, ?, ?, ?)""",
                (tenant_id, categorie, nom, montant,
                 max((a["position"] for a in existants), default=0) + 1)).lastrowid
        else:
            conn.execute("UPDATE carte_articles SET categorie = ?, nom = ?, prix = ? "
                         "WHERE id = ? AND tenant_id = ?",
                         (categorie, nom, montant, article_id, tenant_id))
            conn.execute("DELETE FROM carte_options WHERE article_id = ?", (article_id,))
        conn.executemany(
            """INSERT INTO carte_options (article_id, groupe, nom, supplement, obligatoire)
               VALUES (?, ?, ?, ?, ?)""",
            [(article_id, o["groupe"], o["nom"], o["supplement"], int(o["obligatoire"]))
             for o in choix])
    return article_id


def rendre_disponible(tenant_id: int, article_id: int, disponible: bool) -> bool:
    """« Épuisé » ou de nouveau servi. Faux si le plat n'est pas à cet établissement."""
    with db.get_conn() as conn:
        return conn.execute(
            "UPDATE carte_articles SET disponible = ? WHERE id = ? AND tenant_id = ?",
            (int(disponible), article_id, tenant_id)).rowcount == 1


def supprimer(tenant_id: int, article_id: int) -> bool:
    """Les commandes déjà passées gardent leur nom et leur prix : elles les ont copiés."""
    with db.get_conn() as conn:
        return conn.execute("DELETE FROM carte_articles WHERE id = ? AND tenant_id = ?",
                            (article_id, tenant_id)).rowcount == 1


# --- Le prix d'une commande --------------------------------------------------------------

def _quantite(brute) -> int:
    texte = str(brute).strip()
    valeur = (int(texte) if not isinstance(brute, bool) and texte.isascii()
              and texte.isdigit() and len(texte) < 6 else 0)
    if not 1 <= valeur <= QUANTITE_MAX:
        raise Refus(f"Quantité refusée : entre 1 et {QUANTITE_MAX} par plat. Au-delà, il faut "
                    "voir avec le restaurant.")
    return valeur


def _choisir(article: dict, demandes) -> list[dict]:
    """Les options demandées, retrouvées sur la carte de CE plat."""
    if isinstance(demandes, str):
        demandes = [demandes]
    if demandes is not None and not isinstance(demandes, list):
        raise Refus("Commande illisible.")
    retenus: list[dict] = []
    for demande in demandes or []:
        if demande is None or not str(demande).strip():   # le modèle remplit parfois à vide
            continue
        trouves = [{"groupe": g["nom"], **c} for g in article["groupes"] for c in g["choix"]
                   if cle(c["nom"]) == cle(demande)]
        if not trouves:
            raise Refus(f"« {_ligne(demande)[:NOM_MAX]} » n'existe pas pour « {article['nom']} ».")
        if trouves[0] in retenus:
            raise Refus(f"« {trouves[0]['nom']} » ne se prend qu'une fois par plat.")
        retenus.append(trouves[0])
    for groupe in article["groupes"]:
        nombre = sum(r["groupe"] == groupe["nom"] for r in retenus)
        proposes = ", ".join(c["nom"] for c in groupe["choix"])
        if groupe["obligatoire"] and nombre != 1:
            raise Refus(f"Pour « {article['nom']} », il faut un choix de {groupe['nom']} : {proposes}.")
    return retenus


def chiffrer(articles: list[dict], demandes) -> tuple[list[dict], int]:
    """(lignes chiffrées, total en centimes) d'une commande `[{"plat", "quantite",
    "options", "note"}]`. Le prix vient de la CARTE : un prix glissé dans la demande est
    ignoré. Lève `Refus` : plat inconnu, épuisé, option inconnue ou manquante, quantité."""
    connus = {cle(a["nom"]): a for a in articles}
    lignes: list[dict] = []
    for demande in demandes if isinstance(demandes, list) else []:
        if not isinstance(demande, dict):
            raise Refus("Commande illisible.")
        article = connus.get(cle(demande.get("plat")))
        if article is None:
            raise Refus(f"« {_ligne(demande.get('plat'))[:NOM_MAX]} » n'est pas sur la carte.")
        if not article["disponible"]:
            raise Refus(f"« {article['nom']} » est épuisé.")
        options = _choisir(article, demande.get("options"))
        lignes.append({
            "nom": article["nom"], "quantite": _quantite(demande.get("quantite", 1)),
            "prix": article["prix"] + sum(o["supplement"] for o in options),
            "options": ", ".join(o["nom"] for o in options),
            "note": _ligne(demande.get("note"))[:200]})
    if not lignes:
        raise Refus("La commande est vide.")
    if sum(ligne["quantite"] for ligne in lignes) > COMMANDE_MAX:
        raise Refus("Commande trop longue : il faut voir avec le restaurant.")
    return lignes, sum(ligne["prix"] * ligne["quantite"] for ligne in lignes)
