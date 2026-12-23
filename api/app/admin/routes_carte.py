"""« Carte à emporter » : les plats que l'assistante peut prendre en commande (ASSISTANTE-208).

Un plat se modifie sur sa ligne, comme une réservation. Après chaque écriture, la carte
ENTIÈRE est rendue de nouveau : changer une catégorie déplace un plat, et une ligne rendue
seule resterait au mauvais endroit.

Chaque écriture passe par `carte.py` avec l'établissement résolu par `deps.resolve_tenant` :
l'identifiant d'un plat du voisin ne trouve rien.
"""
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse

from .. import carte
from ..users import User
from . import deps

router = APIRouter()

deps.templates.env.filters["centimes"] = carte.euros

_DISPARU = "Ce plat n'est plus sur la carte : rien n'a été écrit. La voici à jour."


def _rendre(request: Request, tenant, gabarit: str = "carte/_carte.html",
            status_code: int = 200, **contexte):
    articles = carte.lister(tenant.id)
    return deps.templates.TemplateResponse(
        request, gabarit,
        {"tenant": tenant, "categories": carte.par_categorie(articles), "nombre": len(articles),
         "maximum": carte.ARTICLES_MAX, **contexte},
        status_code=status_code)


def _formulaire(request: Request, tenant, article: Optional[dict], saisie: Optional[dict] = None,
                erreur: Optional[str] = None, status_code: int = 200):
    """Le formulaire d'un plat, avec ce qui vient d'être tapé quand la saisie est refusée."""
    valeurs = saisie or {
        "nom": article["nom"] if article else "",
        "categorie": article["categorie"] if article else "",
        "prix": carte.euros(article["prix"]) if article else "",
        "options": carte.options_en_texte(article)}
    connues = [c["nom"] for c in carte.par_categorie(carte.lister(tenant.id))]
    return deps.templates.TemplateResponse(
        request, "carte/_article_edition.html",
        {"tenant": tenant, "a": article, "v": valeurs, "categories": connues, "erreur": erreur,
         "NOM_MAX": carte.NOM_MAX, "CATEGORIE_MAX": carte.CATEGORIE_MAX},
        status_code=status_code)


@router.get("/admin/tenants/{tenant_id}/carte")
def page_carte(request: Request, tenant_id: int, user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    deps.ensure_csrf(request)
    return _rendre(request, tenant, "carte/page.html")


@router.get("/admin/tenants/{tenant_id}/carte/nouveau")
def article_nouveau(request: Request, tenant_id: int, user: User = Depends(deps.current_user)):
    return _formulaire(request, deps.resolve_tenant(tenant_id, user), None)


@router.get("/admin/tenants/{tenant_id}/carte/annuler")
def article_nouveau_annule(tenant_id: int, user: User = Depends(deps.current_user)):
    """« Annuler » sur un plat pas encore créé : le formulaire disparaît."""
    deps.resolve_tenant(tenant_id, user)
    return HTMLResponse("")


@router.get("/admin/tenants/{tenant_id}/carte/{article_id}")
def article_vue(request: Request, tenant_id: int, article_id: int,
                user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    article = carte.lire(tenant.id, article_id)
    if article is None:
        return HTMLResponse("")
    return deps.templates.TemplateResponse(
        request, "carte/_article.html", {"tenant": tenant, "a": article})


@router.get("/admin/tenants/{tenant_id}/carte/{article_id}/modifier")
def article_edition(request: Request, tenant_id: int, article_id: int,
                    user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    article = carte.lire(tenant.id, article_id)
    return _formulaire(request, tenant, article) if article else HTMLResponse("")


def _enregistrer(request: Request, tenant, article: Optional[dict], saisie: dict):
    try:
        ecrit = carte.enregistrer(tenant.id, article["id"] if article else None, **saisie)
    except carte.Refus as exc:
        reponse = _formulaire(request, tenant, article, saisie, str(exc), status_code=422)
        # Le formulaire vise toute la carte : refusé, il ne doit remplacer que lui-même,
        # avec ce qui a été tapé.
        reponse.headers["HX-Retarget"] = f"#plat-{article['id']}" if article else "#nouveau-plat"
        reponse.headers["HX-Reswap"] = "outerHTML" if article else "innerHTML"
        return reponse
    if ecrit is None:
        return _rendre(request, tenant, status_code=409, erreur=_DISPARU)
    return _rendre(request, tenant, message=f"« {carte.lire(tenant.id, ecrit)['nom']} » est enregistré.")


@router.post("/admin/tenants/{tenant_id}/carte", dependencies=[Depends(deps.verify_csrf)])
def article_ajouter(request: Request, tenant_id: int, user: User = Depends(deps.current_user),
                    nom: str = Form(""), categorie: str = Form(""), prix: str = Form(""),
                    options: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    return _enregistrer(request, tenant, None, {"nom": nom, "categorie": categorie,
                                                "prix": prix, "options": options})


@router.post("/admin/tenants/{tenant_id}/carte/{article_id}",
             dependencies=[Depends(deps.verify_csrf)])
def article_modifier(request: Request, tenant_id: int, article_id: int,
                     user: User = Depends(deps.current_user),
                     nom: str = Form(""), categorie: str = Form(""), prix: str = Form(""),
                     options: str = Form("")):
    tenant = deps.resolve_tenant(tenant_id, user)
    article = carte.lire(tenant.id, article_id)
    if article is None:
        return _rendre(request, tenant, status_code=409, erreur=_DISPARU)
    return _enregistrer(request, tenant, article, {"nom": nom, "categorie": categorie,
                                                   "prix": prix, "options": options})


@router.post("/admin/tenants/{tenant_id}/carte/{article_id}/disponible",
             dependencies=[Depends(deps.verify_csrf)])
def article_disponible(request: Request, tenant_id: int, article_id: int,
                       user: User = Depends(deps.current_user), disponible: str = Form("")):
    """L'état voulu est dans la demande : « basculer » deux fois depuis deux téléphones
    remettrait en vente un plat épuisé."""
    tenant = deps.resolve_tenant(tenant_id, user)
    if not carte.rendre_disponible(tenant.id, article_id, disponible == "1"):
        return _rendre(request, tenant, status_code=409, erreur=_DISPARU)
    return _rendre(request, tenant)


@router.post("/admin/tenants/{tenant_id}/carte/{article_id}/supprimer",
             dependencies=[Depends(deps.verify_csrf)])
def article_supprimer(request: Request, tenant_id: int, article_id: int,
                      user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    if not carte.supprimer(tenant.id, article_id):
        return _rendre(request, tenant, status_code=409, erreur=_DISPARU)
    return _rendre(request, tenant, message="Plat retiré de la carte.")
