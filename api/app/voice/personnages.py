"""Qui parle au téléphone, sur la voix-à-voix : Marie, ou Tomás (ASSISTANTE-220).

Chaque restaurateur choisit pour sa ligne (`tenants.personnage`, page « Voix & accueil »).
Sans choix, c'est Marie, et tout ce que l'appel envoie au modèle est ce qu'il était avant.

Un personnage, c'est une voix ET des consignes : la même voix, avec les consignes de Marie
(« un français de France, aucun accent étranger »), perdrait l'accent qu'on lui demande.
OpenAI recommande de redire la description d'une voix dans les consignes de la session.

La chaîne de secours n'a pas ces voix : elle répond avec la voix Mistral habituelle, au
féminin (`rgpd.accueil` sans `homme`).
"""
from dataclasses import dataclass
from typing import Optional

_ACCENT_MARIE = """Tu parles un français de France, standard et naturel, comme une Parisienne dont c'est la
langue maternelle : aucun accent étranger, aucune intonation anglophone. Débit posé.
"""
_LANGUES_MARIE = "avec l'accent d'une personne dont c'est la langue\nmaternelle"

_ACCENT_TOMAS = """Tu es un HOMME, Tomás, un Cubain de La Havane d'une cinquantaine d'années : parle de toi au
masculin (« l'assistant vocal », « je suis désolé »), jamais au féminin. Garde du premier au
dernier mot un accent cubain très, très fort, en français comme dans les autres langues : r
roulés, mélodie chantante de La Havane. Voix chaude et un peu grave, débit posé d'un patron qui
accueille, mots bien détachés : l'accent est fort, mais un nom, une date, une heure, un nombre
ou un prix se comprend du premier coup. L'accent s'entend dans la VOIX, pas dans les mots :
français correct, sans faute imitée, et pas de mot espagnol glissé dans une phrase française.
"""


@dataclass(frozen=True)
class Personnage:
    cle: str
    nom: str
    description: str          # ce que lit le restaurateur : jamais un nom de fournisseur
    extrait: str              # le fichier de admin/static qui fait entendre la voix
    accent: str               # le paragraphe d'accent des consignes de la voix
    accent_langues: str       # l'accent dans les langues autres que le français
    homme: bool = False
    graphies: tuple[str, ...] = ()  # comment un accueil peut écrire ce prénom
    voix_id: Optional[str] = None   # voix créée par description ; None = la voix du parc


MARIE = Personnage(
    cle="marie", nom="Marie", description="Voix de femme, sans accent.",
    extrait="voix-marie.mp3", accent=_ACCENT_MARIE, accent_langues=_LANGUES_MARIE,
    graphies=("Marie",))

# Voix créée le 30/12/2026 sur le compte OpenAI d'Helmane (« Cubain Tomás ») et choisie par
# Helmi à l'écoute de six. L'identifiant n'est pas un secret : il ne sert qu'avec notre clé.
# Supprimer cette voix chez OpenAI enverrait les appels de Tomás sur la chaîne de secours.
TOMAS = Personnage(
    cle="tomas", nom="Tomás", description="Voix d'homme, avec un fort accent cubain.",
    extrait="voix-tomas.mp3", accent=_ACCENT_TOMAS, accent_langues="en gardant ton accent cubain",
    homme=True, graphies=("Tomás", "Tomas", "Thomas"), voix_id="voice_6b34bdb4de9c8191b5d4f5e331eb1537")

CATALOGUE = (MARIE, TOMAS)
_PAR_CLE = {p.cle: p for p in CATALOGUE}


def get(cle: Optional[str]) -> Optional[Personnage]:
    return _PAR_CLE.get((cle or "").strip())


def de(tenant) -> Personnage:
    """Le personnage de cet établissement ; Marie sans choix, ou si la valeur n'existe plus."""
    return get(getattr(tenant, "personnage", None)) or MARIE
