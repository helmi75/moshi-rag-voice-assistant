"""Plateforme admin (dashboard server-rendered Jinja2 + htmx).

Deux routers :
- public_router : /admin/login et les fichiers de l'application installée (sans auth).
- admin_router  : tout le reste, protégé par Depends(current_user) — l'auth est portée
  par les DÉPENDANCES, pas par un middleware : les webhooks Twilio et /ws/voice ne
  traversent aucune logique d'auth.
"""
from pathlib import Path

from fastapi import APIRouter, Depends

from . import deps, routes_application, routes_auth

STATIC_DIR = Path(__file__).resolve().parent / "static"

public_router = APIRouter()
public_router.include_router(routes_auth.router)
public_router.include_router(routes_application.public)

admin_router = APIRouter(dependencies=[Depends(deps.current_user)])


def _include_protected_routes() -> None:
    """Importe les modules de routes protégées (imports locaux : le paquet reste
    importable même si un module optionnel manque pendant le développement)."""
    from . import routes_dashboard

    admin_router.include_router(routes_dashboard.router)
    from . import routes_connaissances

    admin_router.include_router(routes_connaissances.router)
    from . import routes_tenants

    admin_router.include_router(routes_tenants.router)
    from . import routes_reservations

    admin_router.include_router(routes_reservations.router)
    from . import routes_calls

    admin_router.include_router(routes_calls.router)
    from . import routes_voice

    admin_router.include_router(routes_voice.router)
    from . import routes_horaires

    admin_router.include_router(routes_horaires.router)
    from . import routes_preferences

    admin_router.include_router(routes_preferences.router)
    from . import routes_contacts

    admin_router.include_router(routes_contacts.router)
    from . import routes_demos

    admin_router.include_router(routes_demos.router)
    from . import routes_recettes

    admin_router.include_router(routes_recettes.router)
    from . import routes_carte

    admin_router.include_router(routes_carte.router)
    from . import routes_commandes

    admin_router.include_router(routes_commandes.router)
    from . import routes_salle
    from . import routes_service

    admin_router.include_router(routes_salle.router)
    admin_router.include_router(routes_service.router)
    admin_router.include_router(routes_application.router)


_include_protected_routes()
