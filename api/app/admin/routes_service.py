"""« Plan de salle », mode Service : qui est à quelle table (ASSISTANTE-214).

Même dessin que le mode Aménager (`routes_salle.py`), mais une table y porte son état : libre,
réservée ou occupée. L'écran se recharge tout seul ; deux écrans peuvent donc agir sur la même
table, et le second reçoit un 409 avec le plan à jour.
"""
from datetime import date, datetime, time
from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from .. import db, horloge, placement, salle
from ..users import User
from . import deps
from .routes_salle import Identifiant, _refuser

router = APIRouter()

_BASE = "/admin/tenants/{tenant_id}/salle/service"
_ECRITURE = [Depends(deps.verify_csrf)]
_DISPARU = "Cet élément n'existe plus. Voici le plan à jour."


def _instant(jour: str, heure: str) -> tuple[datetime, bool]:
    """L'instant montré, et s'il s'agit de maintenant. Sans heure, un autre jour s'ouvre à
    20 h : un service qu'on prépare."""
    maintenant = horloge.maintenant().replace(tzinfo=None, second=0, microsecond=0)
    try:
        le = date.fromisoformat(jour) if jour else maintenant.date()
    except ValueError:
        le = maintenant.date()
    # Aux bornes du calendrier, « deux jours avant » déborderait.
    if not 2000 <= le.year <= 2100:
        le = maintenant.date()
    try:
        a = datetime.strptime(heure, "%H:%M").time() if heure else None
    except ValueError:
        a = None
    if a is None and le == maintenant.date():
        return maintenant, True
    return datetime.combine(le, a or time(20)), False


def _rendre(request: Request, tenant, espace: Optional[int], jour: str, heure: str, *,
            gabarit: str = "salle/_service.html", status_code: int = 200, erreur: str = "", ouvert: str = ""):
    instant, en_direct = _instant(jour, heure)
    etat = placement.service(tenant.id, instant)
    espaces = etat["espaces"]
    courant = next((e for e in espaces if e["id"] == espace), espaces[0] if espaces else None)
    # Ce que l'écran redemande : « maintenant » reste maintenant, l'heure n'y est pas figée.
    vu = {} if en_direct else {"jour": instant.date().isoformat(), "heure": f"{instant:%H:%M}"}
    adresse = f"/admin/tenants/{tenant.id}/salle/service"

    def vers(**changes) -> str:
        """Les paramètres d'un lien : le début de l'adresse est écrit en clair dans le gabarit."""
        params = {"espace": courant["id"] if courant else None, **vu, **changes}
        return urlencode({k: v for k, v in params.items() if v})

    return deps.templates.TemplateResponse(request, gabarit, {
        **etat, "tenant": tenant, "espace": courant, "instant": instant, "en_direct": en_direct,
        "quand": horloge.en_toutes_lettres(instant.date()), "base": adresse, "vers": vers, "salle": salle,
        "contexte": {"espace": courant["id"] if courant else "", "jour": vu.get("jour", ""),
                     "heure": vu.get("heure", "")},
        "erreur": erreur, "ouvert": ouvert}, status_code=status_code)


@router.get(_BASE)
def page_service(request: Request, tenant_id: int, espace: Optional[int] = None, jour: str = "",
                 heure: str = "", user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    deps.ensure_csrf(request)
    if not any(e["tables"] for e in salle.plan(tenant.id)):
        return RedirectResponse(f"/admin/tenants/{tenant.id}/salle", status_code=303)
    return _rendre(request, tenant, espace, jour, heure, gabarit="salle/service.html")


@router.get(_BASE + "/_plan")
def fragment_service(request: Request, tenant_id: int, espace: Optional[int] = None, jour: str = "",
                     heure: str = "", ouvert: str = "", user: User = Depends(deps.current_user)):
    return _rendre(request, deps.resolve_tenant(tenant_id, user), espace, jour, heure, ouvert=ouvert)


@router.get(_BASE + "/reservations/{reservation_id}/choix")
def fragment_choix(request: Request, tenant_id: int, reservation_id: Identifiant,
                   user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    choix = placement.choix(tenant.id, reservation_id)
    if choix is None:
        return _refuser(request, "Cette réservation est annulée ou déjà terminée.")
    return deps.templates.TemplateResponse(request, "salle/_choix.html", {
        **choix, "base": f"/admin/tenants/{tenant.id}/salle/service"})


class _Vue:
    """Le jour, l'heure et l'étage que la personne regardait : on lui rend les mêmes."""

    def __init__(self, espace: str = Form(""), jour: str = Form(""), heure: str = Form("")):
        lisible = espace.isascii() and espace.isdigit() and len(espace) < 16
        self.espace, self.jour, self.heure = int(espace) if lisible else None, jour, heure


def _agir(request: Request, tenant, vue: _Vue, geste, objet_id: int, *args, ouvert: str = ""):
    try:
        fait = geste(tenant.id, objet_id, *args)
    except salle.Refus as exc:
        return _refuser(request, str(exc))
    except placement.Conflit as exc:
        return _rendre(request, tenant, vue.espace, vue.jour, vue.heure, status_code=409, erreur=str(exc))
    if not fait:
        return _rendre(request, tenant, vue.espace, vue.jour, vue.heure, status_code=409, erreur=_DISPARU)
    return _rendre(request, tenant, vue.espace, vue.jour, vue.heure, ouvert=ouvert)


@router.post(_BASE + "/reservations/{reservation_id}/tables", dependencies=_ECRITURE)
async def reservation_tables(request: Request, tenant_id: int, reservation_id: Identifiant,
                             user: User = Depends(deps.current_user), vue: _Vue = Depends()):
    tenant = await db.hors_boucle(deps.resolve_tenant, tenant_id, user)
    tables = [int(t) for t in (await request.form()).getlist("table")
              if isinstance(t, str) and t.isascii() and t.isdigit() and len(t) < 16]
    return await db.hors_boucle(_agir, request, tenant, vue, placement.choisir, reservation_id, tables,
                                ouvert=f"tables-{tables[0]}" if tables else "")


@router.post(_BASE + "/reservations/{reservation_id}/installer", dependencies=_ECRITURE)
def reservation_installer(request: Request, tenant_id: int, reservation_id: Identifiant,
                          user: User = Depends(deps.current_user), vue: _Vue = Depends(),
                          ouvert: str = Form("")):
    return _agir(request, deps.resolve_tenant(tenant_id, user), vue, placement.installer, reservation_id,
                 ouvert=ouvert)


@router.post(_BASE + "/reservations/{reservation_id}/liberer", dependencies=_ECRITURE)
def reservation_liberer(request: Request, tenant_id: int, reservation_id: Identifiant,
                        user: User = Depends(deps.current_user), vue: _Vue = Depends(),
                        ouvert: str = Form(""), partis: str = Form("")):
    return _agir(request, deps.resolve_tenant(tenant_id, user), vue, placement.liberer, reservation_id,
                 partis == "1", ouvert=ouvert)


@router.post(_BASE + "/tables/{table_id}/occuper", dependencies=_ECRITURE)
def table_occuper(request: Request, tenant_id: int, table_id: Identifiant,
                  user: User = Depends(deps.current_user), vue: _Vue = Depends()):
    return _agir(request, deps.resolve_tenant(tenant_id, user), vue, placement.occuper, table_id,
                 ouvert=f"tables-{table_id}")


@router.post(_BASE + "/tables/{table_id}/rendre", dependencies=_ECRITURE)
def table_rendre(request: Request, tenant_id: int, table_id: Identifiant,
                 user: User = Depends(deps.current_user), vue: _Vue = Depends()):
    return _agir(request, deps.resolve_tenant(tenant_id, user), vue, placement.rendre, table_id,
                 ouvert=f"tables-{table_id}")


@router.post(_BASE + "/placer", dependencies=_ECRITURE)
def placer_le_jour(request: Request, tenant_id: int, user: User = Depends(deps.current_user),
                   vue: _Vue = Depends()):
    tenant = deps.resolve_tenant(tenant_id, user)
    placement.placer_le_jour(tenant.id, _instant(vue.jour, vue.heure)[0].date())
    return _rendre(request, tenant, vue.espace, vue.jour, vue.heure)
