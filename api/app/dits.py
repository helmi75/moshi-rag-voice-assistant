"""Les montants et les heures DITS dans une phrase, en lettres ou en chiffres, en français
ou en anglais (l'espagnol et l'italien passent par `langues.py`) : de quoi vérifier qu'un récapitulatif portait bien ce total et cette heure
(`accord.py`, ASSISTANTE-210).

Les nombres sont d'abord lus en entier, puis interprétés par ce qui les entoure. Chercher un
nombre attendu dans le texte se trompait : « vingt-cinq euros » contient « cinq euros », et
« two margheritas » passait pour deux heures. Pur : aucune lecture, aucune écriture.
"""
import re
import unicodedata

from . import langues

_UNITES = ("zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix",
           "onze", "douze", "treize", "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf")
_DIZAINES = ("", "", "vingt", "trente", "quarante", "cinquante", "soixante", "soixante",
             "quatre-vingt", "quatre-vingt")
_UNITS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
          "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
          "eighteen", "nineteen")
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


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
    return f"{_UNITS[n // 100]} hundred" + (f" {_en_anglais(n % 100)}" if n % 100 else "")


def sans_accent(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte) if not unicodedata.combining(c))


def _mots(texte: str) -> list[str]:
    """Mots sans accent, nombres, et la ponctuation qui sépare. Le trait d'union et
    l'apostrophe s'effacent : « dix-neuf » = « dix neuf »."""
    return re.findall(r"[0-9]+|[a-z]+|[€:,.;?!]", sans_accent(str(texte or "").casefold().replace("œ", "oe")))


_NOMBRES: dict[tuple, int] = {}
for _n in range(1000):
    for _forme in {en_lettres(_n), _en_anglais(_n), _en_anglais(_n).replace("hundred ", "hundred and ")}:
        _NOMBRES[tuple(_mots(_forme))] = _n
        if _forme.endswith(" un"):
            _NOMBRES[(*_mots(_forme)[:-1], "une")] = _n
_NOMBRES[("une",)] = 1
_LE_PLUS_LONG = max(map(len, _NOMBRES))


def _lire(texte: str) -> list:
    """La phrase, ses nombres lus en entier : « vingt-trois euros » → [23, "euros"]. « 05 » et
    « zéro cinq » restent distincts de « 5 » : ils valent (5,), des minutes ou des centimes."""
    mots, lus, i = _mots(langues.lisible(texte)), [], 0
    while i < len(mots):
        if mots[i].isdigit():
            lus.append((int(mots[i]),) if len(mots[i]) == 2 and mots[i][0] == "0" else int(mots[i][:9]))
            i += 1
            continue
        if mots[i] in ("zero", "oh", "o") and tuple(mots[i + 1:i + 2]) in _NOMBRES:
            unite = _NOMBRES[tuple(mots[i + 1:i + 2])]
            if unite < 10:
                lus.append((unite,))
                i += 2
                continue
        for taille in range(min(_LE_PLUS_LONG, len(mots) - i), 0, -1):
            valeur = _NOMBRES.get(tuple(mots[i:i + taille]))
            if valeur is not None:
                lus.append(valeur)
                i += taille
                break
        else:
            lus.append(mots[i])
            i += 1
    return lus


_EURO = ("euro", "euros", "€")
_HEURE = ("h", "heure", "heures")
_A = ("at", "around", "about", "by", "for", "until")


def _deux_chiffres(x):
    """Des centimes ou des minutes : 10 à 99, ou un zéro devant. « deux » n'en est pas."""
    if isinstance(x, tuple):
        return x[0]
    return x if isinstance(x, int) and 10 <= x <= 99 else None


def _prix_et_heures(texte: str) -> tuple[set[int], set[int]]:
    """(montants en centimes, heures en minutes depuis minuit)."""
    lus = _lire(texte)
    montants, heures = set(), set()

    def en(i):
        return lus[i] if 0 <= i < len(lus) else None

    def heure(h, m, i):
        """`i` : ce qui suit. « p.m. » décide ; sinon les deux moitiés du jour sont possibles."""
        suite = "".join(str(en(k)) for k in range(i, i + 3) if en(k) is not None and en(k) != ".")
        if h > 24 or m > 59:
            return
        if suite.startswith("pm"):
            heures.add((h % 12 + 12) * 60 + m)
        elif suite.startswith("am"):
            heures.add(h % 12 * 60 + m)
        else:
            heures.update({h % 24 * 60 + m, (h + 12) * 60 + m} if h < 12 else {h % 24 * 60 + m})

    for i, x in enumerate(lus):
        if x in ("midi", "noon", "minuit", "midnight"):
            base = 12 * 60 if x in ("midi", "noon") else 0
            j = i + 2 if en(i + 1) == "et" else i + 1
            plus = {"quart": 15, "demi": 30, "demie": 30}.get(en(j)) or _deux_chiffres(en(j)) or 0
            heures.add(base + (plus if plus < 60 else 0))
            continue
        if x in ("quarter", "half") or (isinstance(x, int) and en(i + 1) in ("to", "past")):
            # « half past seven », « quarter to eight », « twenty to eight »
            minutes = {"quarter": 15, "half": 30}.get(x, x)
            if en(i + 1) in ("to", "past") and isinstance(en(i + 2), int) and minutes < 60 and 0 < en(i + 2) < 24:
                signe = -1 if en(i + 1) == "to" else 1
                total = en(i + 2) * 60 + signe * minutes
                heure(total // 60, total % 60, i + 3)
                continue
        if isinstance(x, tuple):
            x = x[0] if en(i + 1) in (*_HEURE, ":") else None      # « 07:35 »
        if not isinstance(x, int):
            continue

        # -- une heure, en français ou en chiffres : le mot (ou « : ») la désigne
        if en(i + 1) in _HEURE or (en(i + 1) == ":" and _deux_chiffres(en(i + 2)) is not None):
            j = i + 3 if en(i + 2) == "et" else i + 2
            if en(j) == "moins":
                k = j + 2 if en(j + 1) == "le" else j + 1
                moins = {"quart": 15}.get(en(k)) or (en(k) if isinstance(en(k), int) else 0)
                heure((x * 60 - moins) // 60, (x * 60 - moins) % 60, k + 1)
                continue
            plus = {"quart": 15, "demi": 30, "demie": 30}.get(en(j))
            if plus is None:
                # « 0 » et « 00 » sont des minutes, mais « dix-neuf heures, deux… » non.
                plus = _deux_chiffres(en(j))
                if plus is None or en(j + 1) in _EURO or en(j + 1) in _HEURE:
                    plus, j = 0, j - 1
            heure(x, plus, j + 1)
            continue

        # -- un montant : « € » devant ou « euros » derrière
        avant = en(i - 1) == "€" and not isinstance(en(i - 2), (int, tuple))
        centimes = None
        if en(i + 1) in (",", "."):
            centimes = _deux_chiffres(en(i + 2)) if en(i + 3) in _EURO or avant else None
            apres_les_centimes = en(i + 3)
        else:
            centimes, apres_les_centimes = _deux_chiffres(en(i + 1)), en(i + 2)
        if centimes is not None and (avant or apres_les_centimes in _EURO):
            montants.add(x * 100 + centimes)
            continue
        if en(i + 1) in _EURO or avant:
            j = i + 2 if en(i + 1) in _EURO else i + 1
            if en(j) in ("et", "and"):
                j += 1
            reste = _deux_chiffres(en(j))
            if reste is None and en(j + 1) in ("centimes", "cents", "cent") and isinstance(en(j), int):
                reste = en(j)
            # « vingt-trois euros dix-neuf heures » : dix-neuf est une heure, pas des centimes.
            suivi = en(j + 1)
            if reste is None or suivi in _HEURE or suivi in (":", "p", "pm") or suivi in _EURO:
                reste = 0
            montants.add(x * 100 + reste)
            continue
        if isinstance(en(i - 1), (int, tuple)) or en(i - 1) in (*_EURO, ":"):
            continue                       # des centimes ou des minutes, déjà lus

        # -- l'anglais dit l'heure sans mot : « seven thirty-five p.m. », « around fifteen fifty »
        minutes = _deux_chiffres(en(i + 1))
        apres = en(i + 1) if minutes is None else en(i + 2)
        du_soir = apres in ("pm", "am") or (apres in ("p", "a") and "m" in (
            en(i + (2 if minutes is None else 3)), en(i + (3 if minutes is None else 4))))
        a_l_heure = en(i - 1) in _A
        if 0 < x < 24 and (du_soir or en(i + 1) == "o" or (a_l_heure and apres not in _EURO and (
                minutes is not None or apres in (None, ".", ",", "?", "!", ";", "is", "tonight")))):
            heure(x, minutes or 0, i + (1 if minutes is None else 2))
        elif minutes is not None and apres not in _HEURE:
            montants.add(x * 100 + minutes)       # « thirty-one fifty »
            if 0 < x < 24:
                heure(x, minutes, i + 2)          # « ready seven thirty-five »
    return montants, heures


def montants(texte: str) -> set[int]:
    return _prix_et_heures(texte)[0]


def heures(texte: str) -> set[int]:
    return _prix_et_heures(texte)[1]


def total_dit(texte: str, total: int) -> bool:
    return total in montants(texte)


# « Vers vingt heures » vaut pour 20:05 : le retrait est une estimation.
_A_PEU_PRES = 10


def heure_dite(texte: str, heure: str) -> bool:
    h, m = (int(x) for x in heure.split(":"))
    voulue = h * 60 + m
    return any(min((voulue - dite) % 1440, (dite - voulue) % 1440) <= _A_PEU_PRES for dite in heures(texte))


def nombre_dit(texte: str, total: int) -> bool:
    """Le total, même sans « euros » : « vingt-trois, d'accord ? »"""
    return total_dit(texte, total) or (total % 100 == 0 and total // 100 in _lire(texte))


# Trop communs pour distinguer un plat d'un autre.
_COMMUNS = {"pizza", "menu", "plat", "maison", "avec", "sauce"}


# Un mot de la carte, tel que la voix le dit en espagnol, en italien ou en anglais. Elle traduit même
# quand on lui demande l'inverse : « una sopa de cebolla » faisait refuser la commande (appel 351,
# 30/12/2026). Un mot absent d'ici ne bloque pas : le serveur fait redire le récapitulatif.
_TRADUITS = {mots[0]: frozenset(mots[1:]) for mots in (ligne.split() for ligne in """
soupe sopa zuppa soup
oignon cebolla cipolla onion
poulet pollo chicken
boeuf buey vacuno manzo beef
agneau cordero agnello lamb
porc cerdo puerco maiale pork
canard pato anatra duck
jambon jamon prosciutto ham
poisson pescado pesce fish
saumon salmon salmone
crevette gamba camaron gambero shrimp prawn
moule mejillon mejillones cozze mussel
escargot caracol caracoles lumache snail
salade ensalada insalata salad
fromage queso formaggio cheese
oeuf huevo uovo uova egg
champignon seta funghi mushroom
legume verdura verdure vegetable
frites fritas papas patatas patatine fries chips
riz arroz riso rice
glace helado gelato ice
gateau pastel tarta torta cake
tarte tarta torta pie tart
chocolat chocolate cioccolato
creme crema cream
eau agua acqua water
biere cerveza birra beer
vin vino wine
jus zumo jugo succo juice
""".strip().splitlines())}


def plats_dits(texte: str, plats: list) -> bool:
    """Chaque plat a-t-il été nommé ? Au début du mot près : « margheritas », « Marguerita ».
    Un plat qui a plusieurs noms (« Soda 33 cl », ou « Coca cola ») est un tuple : un seul suffit."""
    dits = _mots(texte)

    def nomme(plat: str) -> bool:
        mots = [m for m in _mots(plat) if len(m) > 1]
        distinctifs = [m for m in mots if len(m) >= 4 and m not in _COMMUNS] or mots
        traduits = {t for m in distinctifs for t in _TRADUITS.get(m, _TRADUITS.get(m.removesuffix("s"), ()))}
        return not distinctifs or any(d.startswith(m[:4]) for m in distinctifs for d in dits) or any(
            d in traduits or d.removesuffix("s") in traduits for d in dits)

    return all(any(map(nomme, (plat,) if isinstance(plat, str) else plat)) for plat in plats)
