"""L'espagnol et l'italien, ramenés aux mots que les contrôles du serveur savent lire
(ASSISTANTE-215).

Le serveur refuse une table dont l'heure ou le nombre n'ont jamais été dits (`llm._non_dit`),
et une table ou une commande sans récapitulatif (`accord.py`, `dits.py`). Ces contrôles
lisaient le français et l'anglais : « a las ocho, cuatro personas » était refusé (constaté le
25/12/2026). Plutôt que d'enseigner deux langues à chacun, on réécrit ici les nombres, les
heures et les montants avec des chiffres et des mots français.

Un texte sans mot propre à l'une des deux langues ressort INTACT : « once » en anglais, « dos »
en français, une « quattro formaggi » sur une carte ne deviennent pas des nombres. Ce n'est pas
une traduction. Pur : aucune lecture, aucune écriture.
"""
import re

_ES = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
       "dieciséis diecisiete dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro "
       "veinticinco veintiséis veintisiete veintiocho veintinueve").split()
_ES_DIZAINES = "treinta cuarenta cincuenta sesenta setenta ochenta noventa".split()
_ES_CENTAINES = ("ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos "
                 "ochocientos novecientos").split()
_IT = ("zero uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici "
       "quindici sedici diciassette diciotto diciannove").split()
_IT_DIZAINES = "venti trenta quaranta cinquanta sessanta settanta ottanta novanta".split()


def _espagnol(n: int) -> str:
    if n < 30:
        return _ES[n]
    if n < 100:
        return _ES_DIZAINES[n // 10 - 3] + (f" y {_ES[n % 10]}" if n % 10 else "")
    return "cien" if n == 100 else _ES_CENTAINES[n // 100 - 1] + (f" {_espagnol(n % 100)}" if n % 100 else "")


def _italien(n: int) -> str:
    if n < 20:
        return _IT[n]
    if n < 100:
        dizaine, unite = _IT_DIZAINES[n // 10 - 2], n % 10
        if unite in (1, 8):
            dizaine = dizaine[:-1]
        return dizaine + ("" if not unite else "tré" if unite == 3 else _IT[unite])
    cent = ("" if n < 200 else _IT[n // 100]) + "cento"
    return cent + (_italien(n % 100) if n % 100 else "")


def _table(nommer) -> dict[str, int]:
    """Chaque nombre de 0 à 999, avec les variantes qu'une transcription rend : sans accent,
    et au féminin ou abrégé devant un nom (« veintiún euros », « ventun euro »)."""
    table = {}
    for n in range(1000):
        nom = nommer(n)
        formes = {nom}
        if n > 1 and nom.endswith("uno"):
            formes |= {nom[:-3] + "un", nom[:-3] + "ún", nom[:-3] + "una"}
        if "cientos" in nom or "quinientos" in nom:
            formes |= {f.replace("ientos", "ientas") for f in formes}
        for forme in formes:
            table[forme] = n
            table[forme.translate(str.maketrans("áéíóú", "aeiou"))] = n
    return table


_NOMBRES = {"es": _table(_espagnol), "it": _table(_italien)}

# Ce qui dit que la phrase EST de l'espagnol ou de l'italien. Rien qui soit aussi un mot
# français ou anglais (« nombre », « tarde », « sono »), ni un mot de carte (« quattro stagioni »).
_INDICES = {
    "es": set("""personas persona las para mesa reserva reservar quisiera quiero queremos somos gracias
        buenas buenos usted señor sí está correcto acuerdo noche mañana mediodía medianoche
        céntimos cuatro cinco siete ocho nueve diez doce trece catorce quince veinte treinta
        martes miércoles jueves viernes sábado domingo""".split()),
    "it": set("""persone persona alle tavolo prenotare prenotazione vorrei vorremmo siamo grazie buonasera
        buongiorno può è corretto bene mezzogiorno mezzanotte stasera domani centesimi cinque
        dieci undici dodici tredici quattordici quindici sedici trenta quaranta lunedì martedì
        mercoledì giovedì venerdì sabato domenica""".split()),
}

_APRES_UNE_HEURE = (r"(?=\s*(?:$|[.,;?!…]|(?:y|e|ed|menos|meno|de la|del|di|della|en punto|in punto|a nombre|a nome|"
                    r"para \d|por|per \d|hoy|oggi|mañana|domani)\b))")
_DES_GENS = r"(?!\s*(?:personas?|persone|euros?|pizz|cent|cént|\d))"

# Dans l'ordre : les nombres sont déjà en chiffres.
_REECRITURES = {
    "es": (
        (r"\b(?:mi (?:mujer|marido|esposa|esposo|pareja|novia|novio) y yo|una pareja)\b", "2 personnes"),
        (r"\b(?:una (?:sola )?persona|uno solo|una sola|s[oó]lo yo|yo sol[oa]|para m[ií](?: sol[oa])?)\b", "une personne"),
        (r"\bmediod[ií]a\b", "midi"), (r"\bmedianoche\b", "minuit"),
        (r"\b(?:a|sobre|hacia|desde) las (\d{1,2})\b(?![:.h]\d)", r"à \1 heures"),
        (r"\blas (\d{1,2})\b(?![:.h]\d)" + _APRES_UNE_HEURE, r"\1 heures"),
        (r"\ba la una\b", "à 1 heures"),
        (r"\b(heures|midi|minuit) y media\b", r"\1 et demie"), (r"\b(heures|midi|minuit) y cuarto\b", r"\1 et quart"),
        (r"\bheures menos cuarto\b", "heures moins le quart"), (r"\bheures menos (\d+)\b", r"heures moins \1"),
        (r"\b(heures|midi|minuit) y (\d{1,2})\b" + _DES_GENS, r"\1 \2"),
        (r"\beuros? (?:con|y) (\d+)\b", r"euros et \1"), (r"\bc[eé]ntimos?\b", "centimes"),
        (r"\b(\d+) (?:con|y) (\d\d)\b", r"\1 \2"),
    ),
    "it": (
        (r"\b(?:(?:mia moglie|mio marito|la mia compagna|il mio compagno) ed? io|io e (?:mia moglie|mio marito)|una coppia)\b",
         "2 personnes"),
        (r"\b(?:una (?:sola )?persona(?: sola)?|sol[oa] io|sono (?:da )?sol[oa]|per me)\b", "une personne"),
        (r"\bmezzogiorno\b", "midi"), (r"\bmezzanotte\b", "minuit"),
        (r"\b(?:alle|dalle|verso le) (?:ore )?(\d{1,2})[.](\d\d)\b", r"à \1:\2"),
        (r"\b(?:alle|dalle|verso le) (?:ore )?(\d{1,2})\b(?![:h]\d)", r"à \1 heures"),
        (r"\b(?:le|ore) (\d{1,2})\b(?![:.h]\d)" + _APRES_UNE_HEURE, r"\1 heures"),
        (r"\ball['’ ]una\b", "à 1 heures"),
        (r"\b(heures|midi|minuit) e (?:mezzo|mezza)\b", r"\1 et demie"),
        (r"\b(heures|midi|minuit) e un quarto\b", r"\1 et quart"),
        (r"\bheures meno un quarto\b", "heures moins le quart"), (r"\bheures meno (\d+)\b", r"heures moins \1"),
        (r"\b(heures|midi|minuit) e (\d{1,2})\b" + _DES_GENS, r"\1 \2"),
        (r"\beuro e (\d+)\b", r"euros et \1"), (r"\bcentesim[oi]\b", "centimes"),
        (r"\b(\d+) e (\d\d)\b", r"\1 \2"),
    ),
}
_REECRITURES = {langue: tuple((re.compile(motif), par) for motif, par in regles)
                for langue, regles in _REECRITURES.items()}
# Au-delà de vingt, un nombre en un mot ne se confond avec rien : « ventitré euro » suffit.
for _langue, _dits in _NOMBRES.items():
    _INDICES[_langue] |= {mot for mot, n in _dits.items() if n > 20 and " " not in mot}
_LES_NOMBRES = {langue: re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, table), key=len, reverse=True)) + r")\b")
                for langue, table in _NOMBRES.items()}


def langue(texte: str) -> str | None:
    """« es », « it », ou None : la langue qui a le plus d'indices dans la phrase."""
    mots = set(re.findall(r"\w+", texte.casefold()))
    indices = {l: len(mots & propres) for l, propres in _INDICES.items()}
    gagnante = max(indices, key=lambda l: indices[l])
    return gagnante if indices[gagnante] else None


def lisible(texte: str | None) -> str:
    """Le texte, avec ses nombres, heures et montants espagnols ou italiens réécrits pour les
    contrôles. Dans toute autre langue, le texte lui-même."""
    texte = str(texte or "")
    trouvee = langue(texte)
    if trouvee is None:
        return texte
    reecrit = _LES_NOMBRES[trouvee].sub(lambda m: str(_NOMBRES[trouvee][m.group()]), texte.casefold())
    for motif, par in _REECRITURES[trouvee]:
        reecrit = motif.sub(par, reecrit)
    # Des minutes seules sont lues avec leur zéro : « 8 heures 05 » (`dits._deux_chiffres`).
    return re.sub(r"\b(heures|midi|minuit) (\d)\b(?!\s*(?:person|heure|:))", r"\1 0\2", reecrit)
