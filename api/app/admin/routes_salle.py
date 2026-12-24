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

from .. import placement, salle, tenants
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
    a_venir = placement.a_venir_par_table(tenant.id)
    return deps.templates.TemplateResponse(
        request, gabarit,
        {"tenant": tenant, "espaces": espaces, "espace": courant, "salle": salle, "a_venir": a_venir,
         "perdues": sum(a_venir.get(t["id"], 0) for t in courant["tables"]) if courant else 0,
         "duree_min": placement.DUREE_MIN, "duree_max": placement.DUREE_MAX, **contexte},
        status_code=status_code)


def _espace_de(tenant_id: int, sorte: str, objet_id: int) -> Optional[int]:
    """L'espace qui porte cette table ou ce décor : celui à montrer après l'écriture."""
    if sorte not in ("tables", "decors"):
        raise HTTPException(status_code=404)
    return next((e["id"] for e in salle.plan(tenant_id)
                 if any(o["id"] == objet_id for o in e[sorte])), None)


def _refuser(request: Request, erreur: str):
    """Le message seul : rendre tout le plan effacerait la saisie à corriger."""
    return deps.templates.TemplateResponse(
        request, "salle/_refus.html", {"erreur": erreur}, status_code=422,
        headers={"HX-Retarget": "#salle-refus", "HX-Reswap": "innerHTML"})


def _ecrire(request: Request, tenant, espace_id: Optional[int], action, *args, **kwargs):
    """Joue l'écriture. Rend ce qu'elle a rendu, ou le refus, ou « a changé »."""
    try:
        fait = action(tenant.id, *args, **kwargs)
    except salle.Refus as exc:
        return _refuser(request, str(exc))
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
                   profondeur: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    fait = _ecrire(request, tenant, None, salle.creer_espace, nom=nom, genre=genre,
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


@router.post(_BASE + "/duree", dependencies=_ECRITURE)
def regler_la_duree(request: Request, tenant_id: int, user: User = Depends(deps.current_user),
                    minutes: str = Form(""), espace: str = Form("")):
    """Combien de temps une réservation tient sa table. Celles déjà placées ne bougent pas."""
    tenant = deps.resolve_tenant(tenant_id, user)
    lisible = minutes.isascii() and minutes.isdigit() and len(minutes) < 5
    if not lisible or not placement.DUREE_MIN <= int(minutes) <= placement.DUREE_MAX:
        return _refuser(request, f"La durée va de {placement.DUREE_MIN} à {placement.DUREE_MAX} minutes.")
    tenant = tenants.update_tenant(tenant.id, duree_table_min=int(minutes))
    return _rendre(request, tenant, int(espace) if espace.isascii() and espace.isdigit() and len(espace) < 16 else None)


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
                   places=places, x=x, y=y, rotation=rotation)
    return _rendre(request, tenant, espace_id, ouvert=f"tables-{table_id}") if fait is True else fait


@router.post(_BASE + "/decors/{decor_id}", dependencies=_ECRITURE)
def decor_modifier(request: Request, tenant_id: int, decor_id: Identifiant,
                   user: User = Depends(deps.current_user), x: str = Form(""), y: str = Form(""),
                   largeur: str = Form(""), profondeur: str = Form(""), rotation: str = Form("0")):
    tenant = deps.resolve_tenant(tenant_id, user)
    espace_id = _espace_de(tenant.id, "decors", decor_id)
    fait = _ecrire(request, tenant, espace_id, salle.modifier_decor, decor_id, x=x, y=y,
                   largeur=largeur, profondeur=profondeur, rotation=rotation)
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
