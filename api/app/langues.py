"""L'espagnol et l'italien, ramenés aux mots que les contrôles du serveur savent lire
(ASSISTANTE-215).

Le serveur refuse une table dont l'heure ou le nombre n'ont jamais été dits (`llm._non_dit`),
et une table ou une commande sans récapitulatif (`accord.py`, `dits.py`). Ces contrôles
lisaient le français et l'anglais : « a las ocho, cuatro personas » était refusé (constaté le
25/12/2026). Plutôt que d'enseigner deux langues à chacun, on réécrit ici les nombres, les
heures et les montants avec des chiffres et des mots français.

Une phrase qui n'est pas dans l'une des deux langues ressort INTACTE : « once » en anglais, « dos »
en français, une « quattro formaggi » sur une carte ne deviennent pas des nombres. Ce n'est pas
une traduction. Pur : aucune lecture, aucune écriture.
"""
import re

_IT = ("zero uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici "
       "quindici sedici diciassette diciotto diciannove").split()
_IT_DIZAINES = "venti trenta quaranta cinquanta sessanta settanta ottanta novanta".split()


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


def _sans_accent(mot: str) -> str:
    return mot.translate(str.maketrans("áéíóúàèìòù", "aeiouaeiou"))


def _table(nombres: dict[str, int]) -> dict[str, int]:
    """Mot → nombre, avec les formes qu'une transcription rend : sans accent, abrégée ou au
    féminin (« veintiún euros », « doscientas »). « Uno » n'y est pas : il est partout (« uno
    spazio »), et une table pour une heure du matin passerait ; ni « sei », qui veut aussi
    dire « tu es » : ses emplois comme nombre sont dans `_REECRITURES`."""
    table = {}
    for nom, n in nombres.items():
        if n == 1 or nom == "sei":
            continue
        formes = {nom}
        if nom.endswith("uno"):
            formes |= {nom[:-3] + fin for fin in ("un", "ún", "una")}
        if nom.endswith("ientos"):
            formes.add(nom[:-2] + "as")
        for forme in formes:
            table[forme] = table[_sans_accent(forme)] = n
    return table


_NOMBRES = {
    # L'espagnol compose ses nombres en plusieurs mots : assemblés par `_REECRITURES`.
    "es": _table({nom: n for n, nom in enumerate(
        ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
         "dieciséis diecisiete dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro "
         "veinticinco veintiséis veintisiete veintiocho veintinueve").split())}
        | {nom: 10 * n for n, nom in enumerate(
            "treinta cuarenta cincuenta sesenta setenta ochenta noventa".split(), 3)}
        | {nom: 100 * n for n, nom in enumerate(
            ("ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos "
             "ochocientos novecientos").split(), 1)} | {"cien": 100}),
    "it": _table({_italien(n): n for n in range(1000)}),
}

# Ce qui dit dans quelle langue est une PHRASE. Un mot d'emprunt ne suffit pas à la faire
# changer (« une table, spaghetti alle vongole et quattro formaggi ») : la langue qui a le plus
# d'indices l'emporte, le français et l'anglais à égalité.
_INDICES = {
    "es": set("""personas para mesa reserva reservar quisiera quiero queremos somos gracias
        buenas buenos usted señor sí está correcto acuerdo noche mañana mediodía medianoche las el
        céntimos cuatro cinco siete ocho nueve diez doce trece catorce quince veinte treinta
        martes miércoles jueves viernes sábado domingo y con""".split()),
    "it": set("""persone alle tavolo prenotare prenotazione vorrei vorremmo siamo grazie buonasera
        buongiorno può è corretto bene mezzogiorno mezzanotte stasera domani centesimi cinque
        dieci undici dodici tredici quattordici quindici sedici trenta quaranta lunedì martedì
        mercoledì giovedì venerdì sabato domenica di della il per""".split()),
    "autre": set("""et je une pour est vous nous au aux du des avec sur ça oui merci bonjour à quel
        personnes heures heure table samedi dimanche lundi mardi mercredi jeudi vendredi midi deux
        trois quatre cinq six sept huit neuf dix vingt trente nom ce cette sera voilà
        the for and at is we you of to people please it that my name""".split()),
}
# Au-delà de vingt, un nombre en un mot ne se confond avec rien : « ventitré euro » suffit.
for _langue, _dits in _NOMBRES.items():
    _INDICES[_langue] |= {mot for mot, n in _dits.items() if n > 20}

_APRES_UNE_HEURE = (r"(?=\s*(?:$|[.,;?!…]|(?:y|e|ed|menos|meno|de la|del|di|della|en punto|in punto|a nombre|a nome|"
                    r"para \d|por|per \d|hoy|oggi|mañana|domani)\b))")
_DES_GENS = r"(?!\s*(?:personas?|persone|euros?|pizz|cent|cént|\d))"

# Dans l'ordre : les nombres sont déjà en chiffres.
_REECRITURES = {
    "es": (
        (r"\b([3-9])0 y (?:una?|uno|ún)\b", r"\g<1>1"), (r"\b([3-9])0 y ([1-9])\b", r"\1\2"),
        (r"\b([1-9])00 (\d\d)\b", r"\1\2"), (r"\b([1-9])00 (\d)\b", r"\g<1>0\2"),
        (r"\b([1-9])00 (?:una?|uno|ún)\b", r"\g<1>01"),
        (r"\blas (\d{1,2})[.](\d\d)\b", r"las \1:\2"),
        (r"\b(?:mi (?:mujer|marido|esposa|esposo|pareja|novia|novio) y yo|una pareja)\b", "2 personnes"),
        (r"\b(?:una (?:sola )?persona|s[oó]lo yo|yo sol[oa]|s[oó]lo para m[ií]|para m[ií] sol[oa])\b", "une personne"),
        (r"\bmediod[ií]a\b", "midi"), (r"\bmedianoche\b", "minuit"),
        (r"\b(?:a|sobre|hacia|desde) las (\d{1,2})\b(?![:.h]\d)", r"à \1 heures"),
        (r"\blas (\d{1,2})\b(?![:.h]\d)" + _APRES_UNE_HEURE, r"\1 heures"),
        (r"\b(?:a|sobre|hacia|desde|para) la una\b(?! persona)", "à 1 heures"),
        (r"\b(heures|midi|minuit) y media\b", r"\1 et demie"), (r"\b(heures|midi|minuit) y cuarto\b", r"\1 et quart"),
        (r"\bheures menos cuarto\b", "heures moins le quart"), (r"\bheures menos (\d+)\b", r"heures moins \1"),
        (r"\b(heures|midi|minuit) y (\d{1,2})\b" + _DES_GENS, r"\1 \2"),
        (r"\beuros? (?:con|y) (\d+)\b", r"euros et \1"), (r"\bc[eé]ntimos?\b", "centimes"),
        (r"\b(\d+) (?:con|y) (\d\d)\b", r"\1 \2"),
    ),
    "it": (
        (r"(?<=\balle )sei\b|(?<=\bdalle )sei\b|(?<=\bore )sei\b|(?<=\bin )sei\b|(?<=\bsiamo )sei\b"
         r"|\bsei(?= (?:persone|euro|pizz\w*|margherit\w*|coperti)\b)|^\W*sei(?=\W*$)", "6"),
        (r"\b(?:(?:mia moglie|mio marito|la mia compagna|il mio compagno) ed? io|io e (?:mia moglie|mio marito)|una coppia)\b",
         "2 personnes"),
        (r"\b(?:una (?:sola )?persona(?: sola)?|sol[oa] io|sono (?:da )?sol[oa]|sol[oa] per me)\b", "une personne"),
        (r"\bmezzogiorno\b", "midi"), (r"\bmezzanotte\b", "minuit"),
        (r"\b(?:alle|dalle|le|ore) (\d{1,2})[.](\d\d)\b", r"à \1:\2"),
        (r"\b(?:alle|dalle|verso le) (?:ore )?(\d{1,2})\b(?![:h]\d)", r"à \1 heures"),
        (r"\b(?:le|ore) (\d{1,2})\b(?![:.h]\d)" + _APRES_UNE_HEURE, r"\1 heures"),
        (r"\b(?:all|dall|verso l|per l)['’ ]una\b", "à 1 heures"),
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
_PHRASES = re.compile(r"(?<=[.!?…])\s+|\n+|(?=[¿¡])")


def _langue_de_la_phrase(mots: list[str]) -> str | None:
    """« es », « it », « autre », ou None quand rien ne le dit (« Due. »)."""
    vus = set(mots)
    indices = {nom: len(vus & propres) for nom, propres in _INDICES.items()}
    gagnante = max(("autre", "es", "it"), key=lambda nom: indices[nom])
    return gagnante if indices[gagnante] else None


def _reecrire(phrase: str, langue: str) -> str:
    nombres = _NOMBRES[langue]
    phrase = re.sub(r"\w+", lambda m: str(nombres.get(m.group(), m.group())), phrase.casefold())
    for motif, par in _REECRITURES[langue]:
        phrase = motif.sub(par, phrase)
    # Des minutes seules sont lues avec leur zéro : « 8 heures 05 » (`dits._deux_chiffres`).
    return re.sub(r"\b(heures|midi|minuit) (\d)\b(?!\s*(?:person|heure|:))", r"\1 0\2", phrase)


def lisible(texte: str | None) -> str:
    """Le texte, où les nombres, heures et montants des phrases espagnoles ou italiennes sont
    réécrits pour les contrôles. Une phrase d'une autre langue ressort telle quelle ; une
    phrase que rien ne situe (« Due. ») suit la langue de la précédente."""
    texte = str(texte or "")
    phrases, courante, touche = [], None, False
    for phrase in _PHRASES.split(texte):
        courante = _langue_de_la_phrase(re.findall(r"\w+", phrase.casefold())) or courante
        if courante in _NOMBRES:
            phrase, touche = _reecrire(phrase, courante), True
        phrases.append(phrase)
    return " ".join(phrases) if touche else texte
