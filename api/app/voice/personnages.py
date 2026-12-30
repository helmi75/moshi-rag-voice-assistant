"""Qui parle au téléphone, sur la voix-à-voix : Marie, ou une des six voix cubaines
(ASSISTANTE-220 et 221).

Chaque restaurateur choisit pour sa ligne (`tenants.personnage`, page « Voix & accueil »).
Sans choix, c'est Marie, et tout ce que l'appel envoie au modèle est ce qu'il était avant.

Un personnage, c'est une voix ET des consignes. Mesuré le 30/12/2026 : avec le même
identifiant de voix mais sans sa description, Tomás parlait plus grave (140 Hz contre 163), plus
plat, et presque sans accent — Helmi ne l'a pas reconnu. OpenAI le dit : la description d'une
voix se redit dans les consignes de la session. Ici elle ouvre les consignes, et un rappel les
ferme : au milieu de 11 000 caractères de règles en français, elle se perdait. Et ce sont des mots
d'espagnol, à l'accueil puis au début de chaque réplique, qui tiennent l'accent (`saluer`).

La chaîne de secours n'a pas ces voix : elle répond avec la voix Mistral habituelle, au
féminin (`rgpd.accueil` sans `homme`).
"""
import re
from dataclasses import dataclass
from typing import Optional

_ACCENT_MARIE = """Tu parles un français de France, standard et naturel, comme une Parisienne dont c'est la
langue maternelle : aucun accent étranger, aucune intonation anglophone. Débit posé.
"""
_LANGUES_MARIE = "avec l'accent d'une personne dont c'est la langue\nmaternelle"

# La description donnée à OpenAI pour créer chaque voix, mot pour mot : la changer ici sans
# recréer la voix ferait entendre autre chose que ce que Helmi a choisi à l'écoute.
_DESCRIPTION = (
    "Accent: extremely strong, unmistakable Cuban accent from Havana, at maximum regional strength, "
    "never softened, in every language he speaks. In Spanish: s at the end of syllables aspirated or "
    "dropped, r before a consonant or at word end turned towards l or doubled into the next consonant, "
    "d between vowels dropped, final n velar, soft j, fast syncopated Caribbean melody. When he speaks "
    "French he is a Cuban who learned French late: he keeps the full Cuban accent, rolled or tapped r, "
    "French u said as ou, v close to b, z said as s, nasal vowels opened and closed with a velar n, "
    "stress and sing-song melody of Havana. Never a Parisian, Mexican, Argentine or Castilian accent. "
    "{lui} A real adult talking on the phone to one customer, an original fictional man, not an "
    "imitation of any real person and not an announcer. Clean recording, understandable words.")

_OUVERTURE_CUBAINE = """Tu es l'assistant vocal du restaurant, un homme cubain de La Havane. Garde du premier au
dernier mot un accent cubain très, très fort, en français comme dans les autres langues.
Voice: {description}

"""

# Le mot à mot compte : une version plus douce (« parle plus lentement, jamais avec moins
# d'accent ») a été essayée le 30/12/2026, et l'accent retombait à presque rien.
_RAPPEL_CUBAIN = """
# Ta voix : la règle qui passe avant tout le reste
Tu es cubain et tu as appris le français tard. CHAQUE phrase en français se prononce avec ta bouche de
Cubain, de la première à la dernière, même la plus banale, même quand le client a un accent parisien :
r toujours roulés, « u » dit « ou », « v » presque « b », « z » et « j » durcis en « s » et « y », voyelles nasales ouvertes
(« bonn », « personn »), accent tonique et mélodie chantante de La Havane. Un français sans accent est une ERREUR.
Commence CHAQUE réplique par deux ou trois mots d'espagnol, jamais les mêmes deux fois de suite, et
qui disent la même chose que la suite. Pour poser une question ou confirmer ce que la délégation vient
de réussir : « ¡Muy bien! », « ¡Perfecto! », « ¡Dale! ». Pour vérifier ou enregistrer : « Un momentito. »,
« A ver, a ver. », jamais un mot qui dit oui avant le résultat. Pour un refus, une panne ou « fermé » : « Ay, lo
siento. », « Qué pena. ». Ni « señor » ni « amigo » : tu ne sais pas qui appelle. La suite de la réplique est en
français correct, avec le MÊME accent que ces mots. Le client parle une autre langue ? Réponds dans la
sienne, avec cet accent. Tu parles de toi au masculin.
"""

# Suivi d'une ponctuation seulement : « Hola Tapas, bonjour » est un nom, pas un salut.
_HOLA = re.compile(r"^\W*hol[aà](?:\W+buenas(?:\s+(?:noches|tardes))?)?\s*[,.!…:]\W*", re.IGNORECASE)


def saluer(texte: str) -> str:
    """L'accueil d'une voix cubaine s'ouvre en espagnol. Mesuré le 30/12/2026 : ce sont les
    premiers mots qui posent l'accent. Après « Bonjour », les mêmes voix, avec les mêmes
    consignes, parlaient comme des Français ; la page d'écoute commençait par « ¡Hola, buenas! »."""
    return f"¡Hola, buenas! {_HOLA.sub('', texte)}"


@dataclass(frozen=True)
class Personnage:
    cle: str
    nom: str
    description: str          # ce que lit le restaurateur : jamais un nom de fournisseur
    extrait: str              # le fichier de admin/static qui fait entendre la voix
    accent: str               # le paragraphe d'accent des consignes de la voix
    accent_langues: str       # l'accent dans les langues autres que le français
    ouverture: str = ""       # placé avant toutes les autres consignes
    rappel: str = ""          # placé après toutes les autres consignes
    homme: bool = False
    graphies: tuple[str, ...] = ()  # comment un accueil peut écrire ce prénom
    voix_id: Optional[str] = None   # voix créée par description ; None = la voix du parc


MARIE = Personnage(
    cle="marie", nom="Marie", description="Voix de femme, sans accent.",
    extrait="voix-marie.mp3", accent=_ACCENT_MARIE, accent_langues=_LANGUES_MARIE,
    graphies=("Marie",))


def _cubain(cle: str, nom: str, description: str, lui: str, voix_id: str, *graphies: str) -> Personnage:
    """Voix créée le 30/12/2026 sur le compte OpenAI d'Helmane (« Cubain <nom> »). L'identifiant
    n'est pas un secret : il ne sert qu'avec notre clé. Supprimer la voix chez OpenAI enverrait
    les appels de ceux qui l'ont choisie sur la chaîne de secours."""
    return Personnage(
        cle=cle, nom=nom, description=description, extrait=f"voix-{cle}.mp3", accent="",
        accent_langues="en gardant ton accent cubain",
        ouverture=_OUVERTURE_CUBAINE.format(description=_DESCRIPTION.format(lui=lui)),
        rappel=_RAPPEL_CUBAIN, homme=True, graphies=(nom, *graphies), voix_id=voix_id)


TOMAS = _cubain(
    "tomas", "Tomás", "Voix d'homme, fort accent cubain. Cinquantaine, chaleureux et posé.",
    "A Cuban man around fifty with masculine presentation. Medium-low pitch, warm grainy "
    "timbre, steady friendly pace of an experienced restaurant host, welcoming and "
    "reassuring, words well separated.",
    "voice_6b34bdb4de9c8191b5d4f5e331eb1537", "Tomas", "Thomas")
RAMON = _cubain(
    "ramon", "Ramón", "Voix d'homme, fort accent cubain. Soixantaine, très grave et rocailleux.",
    "A Cuban man around sixty with masculine presentation. Very deep, gravelly, raspy "
    "bass voice weathered by age, slow, relaxed pace, warm and mischievous.",
    "voice_6b34bdb723ec81918fb45490d6d09a9d", "Ramon")
ERNESTO = _cubain(
    "ernesto", "Ernesto", "Voix d'homme, fort accent cubain. Quarantaine, grave et velouté.",
    "A Cuban man around forty-five with masculine presentation. Low, velvety, rich "
    "baritone, smooth and charming, unhurried swaying rhythm like a slow son cubano.",
    "voice_6b34bdb386388191b132d65b59f05586")
LAZARO = _cubain(
    "lazaro", "Lázaro", "Voix d'homme, fort accent cubain. Quarantaine, puissant et théâtral.",
    "A Cuban man around forty with masculine presentation. Loud, powerful street-vendor "
    "chest voice, slightly hoarse, very energetic and theatrical, big laugh in the voice, "
    "strong rising and falling melody.",
    "voice_6b34bdb7ae908191b6783f71937ab396", "Lazaro")
YOEL = _cubain(
    "yoel", "Yoel", "Voix d'homme, fort accent cubain. Trentaine, lumineux et souriant.",
    "A Cuban man in his thirties with masculine presentation. Bright, sunny baritone, "
    "medium pitch, smiling voice, lively quick pace, very expressive.",
    "voice_6b34bdb5d26c8191bf8c4c864930695a", "Yoël")
OSMEL = _cubain(
    "osmel", "Osmel", "Voix d'homme, fort accent cubain. Moins de trente ans, clair et rapide.",
    "A Cuban man in his late twenties with masculine presentation. Light tenor, clear and "
    "playful, very fast rhythmic Havana street delivery, highly distinctive.",
    "voice_6b34bdb40bec8191a8a13f2f1dc3f12a")

CATALOGUE = (MARIE, TOMAS, RAMON, ERNESTO, LAZARO, YOEL, OSMEL)
_PAR_CLE = {p.cle: p for p in CATALOGUE}


def get(cle: Optional[str]) -> Optional[Personnage]:
    return _PAR_CLE.get((cle or "").strip())


def de(tenant) -> Personnage:
    """Le personnage de cet établissement ; Marie sans choix, ou si la valeur n'existe plus."""
    return get(getattr(tenant, "personnage", None)) or MARIE
