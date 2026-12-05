"""Le carnet de réservations d'un établissement (SCRUM-83).

`llm.run_tool` reste le SEUL endroit où un outil touche aux réservations
(ARCHITECTURE.md). Il ne sait pas où elles partent : il demande `pour(tenant)` et parle à
l'interface `Connecteur`. Un seul carnet aujourd'hui, le nôtre (`interne.py`) : resOS, le
seul carnet externe branché, a été retiré le 05/12/2026 (ASSISTANTE-204), aucun
restaurant ne s'en servait. L'interface et ses trois exceptions restent : c'est le
contrat qu'un prochain carnet (Zenchef, TheFork…) devra tenir, et `run_tool` sait déjà
quoi dire au client dans chacun de ces cas.

Une réservation circule sous la forme de la ligne de `reservations.py` — `id`,
`customer_name`, `customer_phone`, `date`, `time`, `party_size`, `notes`. C'est cette
forme que lisent les notifications et le modèle.
"""
from typing import Optional, Protocol


class Injoignable(Exception):
    """Le carnet n'a pas répondu de façon exploitable : réseau, délai, erreur serveur,
    clé refusée ou absente. Rien n'est sûr — ni écrit, ni lu. L'assistante ne doit
    surtout pas annoncer une réservation enregistrée."""


class Refus(Exception):
    """Le carnet a lu la demande et l'a rejetée (requête invalide, opération interdite).
    Contrairement à `Injoignable`, on sait que rien n'a été écrit."""


class Complet(Exception):
    """Le créneau demandé n'est pas libre. `autres_horaires` : les plus proches qui le
    sont, le même jour, pour que l'assistante propose au lieu de refuser sèchement."""

    def __init__(self, autres_horaires: list[str]):
        super().__init__("créneau complet")
        self.autres_horaires = autres_horaires


class Connecteur(Protocol):
    async def disponibilite(self, date: str, heure: str, couverts: int) -> dict:
        """{"available": bool, …} — le contrat que lit le modèle."""

    async def creer(self, *, nom: str, date: str, heure: str, couverts: int,
                    telephone: Optional[str], notes: Optional[str]) -> dict: ...

    async def retrouver(self, telephone: str,
                        a_partir_de: Optional[str] = None) -> list[dict]: ...

    async def pour_appelant(self, reservation_id, telephone: str) -> Optional[dict]:
        """La réservation SI elle appartient à ce numéro et reste à venir, sinon None."""

    async def modifier(self, reservation_id, champs: dict) -> dict: ...

    async def annuler(self, reservation_id) -> None: ...

    async def dernier_nom(self, telephone: str) -> Optional[str]: ...


def pour(tenant) -> Connecteur:
    from .interne import ConnecteurInterne

    return ConnecteurInterne(tenant)
