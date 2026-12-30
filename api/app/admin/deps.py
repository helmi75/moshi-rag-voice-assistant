"""Dépendances FastAPI de la plateforme admin : auth, rôles, scoping tenant, CSRF.

L'auth se fait par DÉPENDANCES (pas de middleware global) : les webhooks Twilio,
/ws/voice et /health ne traversent aucune logique d'auth.
"""
import functools
import hashlib
import hmac
import secrets
import time
from pathlib import Path
from typing import Optional

from fastapi import Depends, Form, HTTPException, Request
from fastapi.templating import Jinja2Templates

from .. import horloge, tenants, users
from ..tenants import Tenant
from ..users import User

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
STATIC_DIR = Path(__file__).resolve().parent / "static"


@functools.lru_cache(maxsize=None)
def _empreinte(nom: str) -> str:
    try:
        return hashlib.sha256((STATIC_DIR / nom).read_bytes()).hexdigest()[:10]
    except OSError:
        return "0"


def statique(nom: str) -> str:
    """L'adresse d'un fichier de /admin/static, suivie de l'empreinte de son contenu.

    Sans elle, un correctif de feuille de style n'atteint pas le navigateur : le fichier
    est servi sans en-tête de cache, et le navigateur garde sa copie tant qu'il l'estime
    fraîche. Constaté le 27/09/2026 : la correction des cases à cocher était en ligne,
    Helmi voyait encore l'ancienne page. L'empreinte change avec le contenu, donc à
    chaque déploiement qui le modifie — et seulement alors. Calculée une fois par
    processus : un déploiement redémarre le conteneur."""
    return f"/admin/static/{nom}?v={_empreinte(nom)}"


templates.env.globals["statique"] = statique


def _au_restaurant(brut, forme: str) -> str:
    local = horloge.au_restaurant(brut)
    return local.strftime(forme) if local else str(brut or "")


# Les horodatages de la base sont en UTC : dans une page, ils passent par l'un de ces
# filtres. Découper la chaîne (`[:10]`, `[11:16]`) affichait l'heure UTC, donc une date
# d'annulation de la veille pour une annulation faite après minuit.
templates.env.filters["date_paris"] = lambda brut: _au_restaurant(brut, "%Y-%m-%d")
templates.env.filters["jour_paris"] = lambda brut: _au_restaurant(brut, "%d/%m/%Y")
templates.env.filters["heure_paris"] = lambda brut: _au_restaurant(brut, "%H:%M")


def nombre(valeur, decimales: int = 2) -> str:
    """Un nombre comme on l'écrit en français : « 21,15 », pas « 21.15 ». L'admin écrivait
    ses montants avec un point, le site avec une virgule (recette du 05/10/2026)."""
    return f"{float(valeur or 0):.{decimales}f}".replace(".", ",")


templates.env.filters["nombre"] = nombre


def ensure_csrf(request: Request) -> str:
    """Garantit un token CSRF en session et le retourne (posé au login/premier GET)."""
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_hex(16)
        request.session["csrf"] = token
    return token


def ouvrir_session(request: Request, user: User) -> None:
    """Session neuve pour ce compte, liée à la version de son mot de passe."""
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["version"] = user.session_version
    ensure_csrf(request)


def compte_de_session(request: Request) -> Optional[User]:
    """Le compte de cette session, ou None : compte supprimé, ou mot de passe changé depuis.
    Une session d'avant ASSISTANTE-219 n'a pas de version : elle vaut la première."""
    user_id = request.session.get("user_id")
    user = users.get_by_id(user_id) if user_id else None
    if user is None or request.session.get("version", 1) != user.session_version:
        return None
    return user


def current_user(request: Request) -> User:
    """Utilisateur connecté, sinon redirection vers /admin/login.

    htmx ne suit pas les redirects de fragments : on renvoie un 401 avec HX-Redirect
    pour que le navigateur bascule en pleine page."""
    user = compte_de_session(request)
    if user is None:
        if request.headers.get("HX-Request"):
            raise HTTPException(status_code=401, headers={"HX-Redirect": "/admin/login"})
        raise HTTPException(status_code=303, headers={"Location": "/admin/login"})
    # Starlette ne renvoie le cookie (14 jours) que si la session change : sans cette ligne,
    # l'application redemandait le mot de passe toutes les deux semaines même à qui l'ouvre
    # chaque jour. Une écriture par jour d'usage suffit.
    aujourdhui = int(time.time() // 86400)
    if request.session.get("vu") != aujourdhui:
        request.session["vu"] = aujourdhui
    request.state.user = user  # accessible dans les templates via request.state
    # La barre latérale affiche en permanence le contexte d'établissement : on le
    # résout ici une fois pour toutes plutôt que dans chaque route (SELECT par id sur
    # une table minuscule, en WAL — coût négligeable devant le rendu du template).
    request.state.tenant = tenants.get_by_id(user.tenant_id) if user.tenant_id else None
    return user


def require_superadmin(user: User = Depends(current_user)) -> User:
    if not user.is_superadmin:
        raise HTTPException(status_code=403, detail="Réservé au super-admin.")
    return user


def resolve_tenant(tenant_id: Optional[int], user: User) -> Tenant:
    """Résout le tenant sur lequel agir, en imposant le scoping restaurateur :
    un restaurateur ne peut agir QUE sur son tenant (403 sinon)."""
    if not user.is_superadmin:
        if tenant_id is not None and tenant_id != user.tenant_id:
            raise HTTPException(status_code=403, detail="Accès limité à votre établissement.")
        tenant_id = user.tenant_id
    if tenant_id is None:
        raise HTTPException(status_code=400, detail="tenant_id requis.")
    tenant = tenants.get_by_id(tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Établissement inconnu.")
    return tenant


def check_tenant_access(user: User, tenant_id: int) -> None:
    """403 si un restaurateur touche un objet (résa, appel) d'un autre tenant."""
    if not user.is_superadmin and tenant_id != user.tenant_id:
        raise HTTPException(status_code=403, detail="Accès limité à votre établissement.")


async def verify_csrf(request: Request, csrf_token: Optional[str] = Form(None)) -> None:
    """Protège tous les POST : token en champ de formulaire OU en-tête X-CSRF-Token
    (posé par hx-headers sur <body> pour les appels htmx)."""
    expected = request.session.get("csrf", "")
    provided = csrf_token or request.headers.get("X-CSRF-Token", "")
    if not expected or not hmac.compare_digest(expected, provided):
        raise HTTPException(status_code=403, detail="CSRF token invalide.")
