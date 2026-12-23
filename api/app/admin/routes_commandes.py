"""« Commandes » : l'écran de cuisine en trois colonnes (ASSISTANTE-209).

Le tableau se recharge toutes les 3 secondes, et chaque action le rend en entier. Une action
porte l'étape que la personne VOYAIT (`de`) : avec deux tablettes, la seconde qui touche la
même commande reçoit un 409 et le tableau à jour, au lieu de la faire avancer deux fois.
"""
from fastapi import APIRouter, Depends, Form, Request

from .. import commandes, tenants
from ..users import User
from . import deps

router = APIRouter()

# étape, titre de la colonne, (étape suivante, bouton), (étape précédente, son nom)
COLONNES = (
    (commandes.NOUVELLE, "Nouvelles", (commandes.EN_PREPARATION, "Commencer"), None),
    (commandes.EN_PREPARATION, "En préparation", (commandes.TERMINEE, "Terminer"),
     (commandes.NOUVELLE, "Nouvelles")),
    (commandes.TERMINEE, "Terminées", None, (commandes.EN_PREPARATION, "En préparation")),
)


def _contexte(tenant, erreur: str = "") -> dict:
    toutes = commandes.a_l_ecran(tenant.id)
    for c in toutes:
        c["urgence"] = commandes.urgence(c, tenant.commandes_delai_min)
        c["recue"] = commandes.recue_il_y_a(c)
    actives = [c for c in toutes if not c["cancelled_at"]]
    colonnes = []
    for etape, titre, suivante, precedente in COLONNES:
        siennes = [c for c in actives if c["statut"] == etape]
        if etape == commandes.TERMINEE:   # la dernière finie en haut : celle qu'on vient chercher
            siennes.sort(key=lambda c: c["terminee_at"] or "", reverse=True)
        colonnes.append({"etape": etape, "titre": titre, "suivante": suivante,
                         "precedente": precedente, "commandes": siennes})
    return {"tenant": tenant, "colonnes": colonnes, "erreur": erreur,
            "annulees": [c for c in toutes if c["cancelled_at"]]}


def _tableau(request: Request, tenant, erreur: str = "", status_code: int = 200):
    return deps.templates.TemplateResponse(
        request, "commandes/_tableau.html", _contexte(tenant, erreur), status_code=status_code)


_DEPLACEE = "Cette commande a déjà changé d'étape sur un autre écran. Voici le tableau à jour."


@router.get("/admin/tenants/{tenant_id}/commandes")
def page_commandes(request: Request, tenant_id: int, user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    deps.ensure_csrf(request)
    return deps.templates.TemplateResponse(request, "commandes/page.html", _contexte(tenant))


@router.get("/admin/tenants/{tenant_id}/commandes/_tableau")
def tableau(request: Request, tenant_id: int, user: User = Depends(deps.current_user)):
    return _tableau(request, deps.resolve_tenant(tenant_id, user))


# Déclarée AVANT les routes à identifiant : « pause » n'est pas un numéro de commande.
@router.post("/admin/tenants/{tenant_id}/commandes/pause",
             dependencies=[Depends(deps.verify_csrf)])
def suspendre(request: Request, tenant_id: int, user: User = Depends(deps.current_user),
              pause: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    return _tableau(request, tenants.update_tenant(tenant.id, commandes_pause=int(pause == "1")))


@router.post("/admin/tenants/{tenant_id}/commandes/{commande_id}/etape",
             dependencies=[Depends(deps.verify_csrf)])
def changer_d_etape(request: Request, tenant_id: int, commande_id: int,
                    user: User = Depends(deps.current_user),
                    de: str = Form(""), vers: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    if not commandes.changer_d_etape(tenant.id, commande_id, de, vers):
        # Bouton touché deux fois : elle est déjà où on la voulait, rien à signaler.
        deja = commandes.lire(tenant.id, commande_id)
        if deja and deja["statut"] == vers and not deja["cancelled_at"]:
            return _tableau(request, tenant)
        return _tableau(request, tenant, _DEPLACEE, status_code=409)
    return _tableau(request, tenant)


@router.post("/admin/tenants/{tenant_id}/commandes/{commande_id}/annuler",
             dependencies=[Depends(deps.verify_csrf)])
def annuler(request: Request, tenant_id: int, commande_id: int,
            user: User = Depends(deps.current_user), de: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    if not commandes.annuler(tenant.id, commande_id, de):
        return _tableau(request, tenant, _DEPLACEE, status_code=409)
    return _tableau(request, tenant)
