"""« Plan de salle » : dessiner ses étages, sa terrasse et ses tables (ASSISTANTE-213).

Le serveur rend le plan en LISTE (`salle/_plan.html`) : chaque table y porte sa position et
son formulaire. `static/salle.js` en fait le dessin et n'en sait pas davantage ; sans 3D, ou
avec un lecteur d'écran, la liste permet donc les mêmes gestes. Après chaque écriture, le plan
ENTIER est rendu de nouveau, et le dessin suit.

Chaque écriture passe par `salle.py` avec l'établissement résolu par `deps.resolve_tenant` :
l'identifiant d'une table du voisin ne trouve rien.
"""
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request

from .. import salle
from ..users import User
from . import deps

router = APIRouter()

deps.templates.env.filters["metres"] = salle.metres

_DISPARU = "Le plan a changé entre-temps : cet élément n'existe plus. Le voici à jour."
_BASE = "/admin/tenants/{tenant_id}/salle"
_ECRITURE = [Depends(deps.verify_csrf)]
# Au-delà, SQLite déborde et répond par une erreur 500.
Identifiant = Annotated[int, Path(ge=1, le=10**15)]


def _rendre(request: Request, tenant, espace_id: Optional[int] = None,
            gabarit: str = "salle/_plan.html", status_code: int = 200, **contexte):
    espaces = salle.plan(tenant.id)
    courant = next((e for e in espaces if e["id"] == espace_id), espaces[0] if espaces else None)
    return deps.templates.TemplateResponse(
        request, gabarit,
        {"tenant": tenant, "espaces": espaces, "espace": courant, "salle": salle, **contexte},
        status_code=status_code)


def _espace_de(tenant_id: int, sorte: str, objet_id: int) -> Optional[int]:
    """L'espace qui porte cette table ou ce décor : celui à montrer après l'écriture."""
    if sorte not in ("tables", "decors"):
        raise HTTPException(status_code=404)
    return next((e["id"] for e in salle.plan(tenant_id)
                 if any(o["id"] == objet_id for o in e[sorte])), None)


def _ecrire(request: Request, tenant, espace_id: Optional[int], action, *args,
            ouvert: Optional[str] = None, **kwargs):
    """Joue l'écriture. Rend ce qu'elle a rendu, ou la page du refus, ou « a changé »."""
    try:
        fait = action(tenant.id, *args, **kwargs)
    except salle.Refus as exc:
        return _rendre(request, tenant, espace_id, status_code=422, erreur=str(exc), ouvert=ouvert)
    if not fait:
        return _rendre(request, tenant, espace_id, status_code=409, erreur=_DISPARU)
    return fait


@router.get(_BASE)
def page_salle(request: Request, tenant_id: int, espace: Optional[int] = None,
               user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    deps.ensure_csrf(request)
    return _rendre(request, tenant, espace, "salle/page.html")


@router.get(_BASE + "/_plan")
def fragment_plan(request: Request, tenant_id: int, espace: Optional[int] = None,
                  user: User = Depends(deps.current_user)):
    return _rendre(request, deps.resolve_tenant(tenant_id, user), espace)


@router.post(_BASE + "/espaces", dependencies=_ECRITURE)
def espace_ajouter(request: Request, tenant_id: int, user: User = Depends(deps.current_user),
                   nom: str = Form(""), genre: str = Form("salle"), largeur: str = Form(""),
                   profondeur: str = Form(""), courant: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    # L'espace montré si la saisie est refusée. Borné : int() échoue sur des milliers de chiffres.
    lisible = courant.isascii() and courant.isdigit() and len(courant) < 16
    vu = int(courant) if lisible else None
    fait = _ecrire(request, tenant, vu, salle.creer_espace, nom=nom, genre=genre,
                   largeur=largeur, profondeur=profondeur)
    return _rendre(request, tenant, fait) if isinstance(fait, int) else fait


@router.post(_BASE + "/espaces/{espace_id}", dependencies=_ECRITURE)
def espace_modifier(request: Request, tenant_id: int, espace_id: Identifiant,
                    user: User = Depends(deps.current_user), nom: str = Form(""),
                    genre: str = Form(""), largeur: str = Form(""), profondeur: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    fait = _ecrire(request, tenant, espace_id, salle.modifier_espace, espace_id, nom=nom,
                   genre=genre, largeur=largeur, profondeur=profondeur)
    return _rendre(request, tenant, espace_id) if fait is True else fait


@router.post(_BASE + "/espaces/{espace_id}/ordre", dependencies=_ECRITURE)
def espace_ordre(request: Request, tenant_id: int, espace_id: Identifiant,
                 user: User = Depends(deps.current_user), sens: str = Form("1")):
    tenant = deps.resolve_tenant(tenant_id, user)
    fait = _ecrire(request, tenant, espace_id, salle.deplacer_espace, espace_id, -1 if sens == "-1" else 1)
    return _rendre(request, tenant, espace_id) if fait is True else fait


@router.post(_BASE + "/espaces/{espace_id}/supprimer", dependencies=_ECRITURE)
def espace_supprimer(request: Request, tenant_id: int, espace_id: Identifiant,
                     user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    fait = _ecrire(request, tenant, None, salle.supprimer_espace, espace_id)
    return _rendre(request, tenant) if fait is True else fait


@router.post(_BASE + "/espaces/{espace_id}/tables", dependencies=_ECRITURE)
def table_ajouter(request: Request, tenant_id: int, espace_id: Identifiant,
                  user: User = Depends(deps.current_user), forme: str = Form(""),
                  places: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    fait = _ecrire(request, tenant, espace_id, salle.ajouter_table, espace_id, forme=forme, places=places)
    return _rendre(request, tenant, espace_id, ouvert=f"tables-{fait}") if isinstance(fait, int) else fait


@router.post(_BASE + "/espaces/{espace_id}/decors", dependencies=_ECRITURE)
def decor_ajouter(request: Request, tenant_id: int, espace_id: Identifiant,
                  user: User = Depends(deps.current_user), genre: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    fait = _ecrire(request, tenant, espace_id, salle.ajouter_decor, espace_id, genre=genre)
    return _rendre(request, tenant, espace_id, ouvert=f"decors-{fait}") if isinstance(fait, int) else fait


@router.post(_BASE + "/tables/{table_id}", dependencies=_ECRITURE)
def table_modifier(request: Request, tenant_id: int, table_id: Identifiant,
                   user: User = Depends(deps.current_user), nom: str = Form(""),
                   forme: str = Form(""), places: str = Form(""), x: str = Form(""),
                   y: str = Form(""), rotation: str = Form("0")):
    tenant = deps.resolve_tenant(tenant_id, user)
    espace_id = _espace_de(tenant.id, "tables", table_id)
    fait = _ecrire(request, tenant, espace_id, salle.modifier_table, table_id, nom=nom, forme=forme,
                   places=places, x=x, y=y, rotation=rotation, ouvert=f"tables-{table_id}")
    return _rendre(request, tenant, espace_id, ouvert=f"tables-{table_id}") if fait is True else fait


@router.post(_BASE + "/decors/{decor_id}", dependencies=_ECRITURE)
def decor_modifier(request: Request, tenant_id: int, decor_id: Identifiant,
                   user: User = Depends(deps.current_user), x: str = Form(""), y: str = Form(""),
                   largeur: str = Form(""), profondeur: str = Form(""), rotation: str = Form("0")):
    tenant = deps.resolve_tenant(tenant_id, user)
    espace_id = _espace_de(tenant.id, "decors", decor_id)
    fait = _ecrire(request, tenant, espace_id, salle.modifier_decor, decor_id, x=x, y=y,
                   largeur=largeur, profondeur=profondeur, rotation=rotation, ouvert=f"decors-{decor_id}")
    return _rendre(request, tenant, espace_id, ouvert=f"decors-{decor_id}") if fait is True else fait


@router.post(_BASE + "/{sorte}/{objet_id}/position", dependencies=_ECRITURE)
def objet_position(request: Request, tenant_id: int, sorte: str, objet_id: Identifiant,
                   user: User = Depends(deps.current_user),
                   x: int = Form(..., ge=-10**6, le=10**6), y: int = Form(..., ge=-10**6, le=10**6)):
    """La fin d'un glisser sur le dessin, en centimètres."""
    tenant = deps.resolve_tenant(tenant_id, user)
    espace_id = _espace_de(tenant.id, sorte, objet_id)
    fait = _ecrire(request, tenant, espace_id, salle.deplacer, sorte, objet_id, x, y)
    return _rendre(request, tenant, espace_id, ouvert=f"{sorte}-{objet_id}") if fait is True else fait


@router.post(_BASE + "/{sorte}/{objet_id}/supprimer", dependencies=_ECRITURE)
def objet_supprimer(request: Request, tenant_id: int, sorte: str, objet_id: Identifiant,
                    user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    espace_id = _espace_de(tenant.id, sorte, objet_id)
    fait = _ecrire(request, tenant, espace_id, salle.supprimer, sorte, objet_id)
    return _rendre(request, tenant, espace_id) if fait is True else fait
