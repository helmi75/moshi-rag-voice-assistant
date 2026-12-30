"""L'admin installée sur un téléphone (ASSISTANTE-219) : fichiers de l'application et
notifications. Le projet Android est dans `android/`, sa notice dans docs/ANDROID.md."""
import os
import re

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from .. import appareils, pousser
from ..users import User
from . import deps

# Lus par le navigateur ou par Android SANS session ; aucun ne contient de donnée.
public = APIRouter()
router = APIRouter()

deps.templates.env.globals["notifications_actives"] = pousser.actif

_EMPREINTE = re.compile(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}")


@public.get("/admin/manifest.webmanifest", include_in_schema=False)
def manifeste():
    def icone(nom: str, taille: int, usage: str) -> dict:
        return {"src": deps.statique(nom), "sizes": f"{taille}x{taille}", "type": "image/png",
                "purpose": usage}

    return JSONResponse({
        "id": "/admin/", "name": "Helmane", "short_name": "Helmane", "lang": "fr",
        "description": "Réservations, commandes et appels de votre restaurant.",
        "start_url": "/admin/", "scope": "/admin/", "display": "standalone",
        "background_color": "#22130A", "theme_color": "#22130A",
        "icons": [icone("icone-192.png", 192, "any"), icone("icone-512.png", 512, "any"),
                  icone("icone-pleine-512.png", 512, "maskable")],
        "shortcuts": [{"name": "Réservations", "url": "/admin/reservations"},
                      {"name": "Appels", "url": "/admin/calls"}],
    }, media_type="application/manifest+json")


@public.get("/admin/sw.js", include_in_schema=False)
def travailleur():
    """Servi ici et pas sous /admin/static/ : un service worker ne commande que son dossier.
    `no-cache` : un correctif doit atteindre les téléphones à la visite suivante."""
    return FileResponse(deps.STATIC_DIR / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache"})


@public.get("/.well-known/assetlinks.json", include_in_schema=False)
def lien_android():
    """Dit à Android que l'application et ce site sont à la même personne ; sans lui, la barre
    d'adresse reste affichée. Pas réglé = pas de route."""
    empreintes = [e for e in (x.strip().upper() for x in os.getenv("ANDROID_EMPREINTES", "").split(","))
                  if _EMPREINTE.fullmatch(e)]
    if not empreintes:
        raise HTTPException(status_code=404)
    return JSONResponse([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {"namespace": "android_app",
                   "package_name": os.getenv("ANDROID_PAQUET", "").strip() or "fr.helmane.app",
                   "sha256_cert_fingerprints": empreintes}}])


def _compte_restaurant(user: User = Depends(deps.current_user)) -> User:
    if not pousser.actif():
        raise HTTPException(status_code=404)
    if user.tenant_id is None:
        raise HTTPException(status_code=403, detail="Les notifications vont aux comptes d'un établissement.")
    return user


def _nom(agent: str) -> str:
    systeme = next((n for cle, n in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                     ("Windows", "Windows"), ("Mac OS", "Mac"), ("Linux", "Linux"))
                    if cle in agent), "Appareil")
    navigateur = next((n for cle, n in (("Edg", "Edge"), ("SamsungBrowser", "Samsung Internet"),
                                        ("Firefox", "Firefox"), ("Chrome", "Chrome"), ("Safari", "Safari"))
                       if cle in agent), "")
    return f"{systeme}, {navigateur}" if navigateur else systeme


def _page(request: Request, user: User, message: str = "", erreur: str = "", status: int = 200):
    return deps.templates.TemplateResponse(request, "notifications.html", {
        "appareils": appareils.lister(user.id), "cle": pousser.cle_publique(),
        "message": message, "erreur": erreur}, status_code=status)


@router.get("/admin/notifications")
def notifications_page(request: Request, user: User = Depends(_compte_restaurant)):
    deps.ensure_csrf(request)
    return _page(request, user)


@router.post("/admin/notifications", dependencies=[Depends(deps.verify_csrf)])
def activer(request: Request, user: User = Depends(_compte_restaurant), adresse: str = Form(""),
            cle: str = Form(""), secret: str = Form("")):
    if not pousser.adresse_admise(adresse) or not pousser.cles_valides(cle, secret):
        return _page(request, user, status=400,
                     erreur="Ce navigateur n'est pas reconnu. Ouvrez l'application avec Chrome.")
    appareils.enregistrer(user.id, adresse, cle, secret, _nom(request.headers.get("user-agent", "")))
    return RedirectResponse("/admin/notifications", status_code=303)


def _le_sien(user: User, appareil_id: int) -> dict:
    appareil = appareils.trouver(user.id, appareil_id)
    if appareil is None:
        # Le même refus qu'il soit inconnu ou à quelqu'un d'autre : ne pas dire lequel existe.
        raise HTTPException(status_code=403, detail="Cet appareil n'est pas rattaché à votre compte.")
    return appareil


@router.post("/admin/notifications/{appareil_id}/essai", dependencies=[Depends(deps.verify_csrf)])
def essayer(request: Request, appareil_id: int, user: User = Depends(_compte_restaurant)):
    appareil = _le_sien(user, appareil_id)
    if pousser.envoyer(appareil, "Essai réussi", "Les notifications de Helmane arrivent ici",
                       "/admin/notifications"):
        return _page(request, user, message=f"Essai envoyé à « {appareil['nom']} ».")
    return _page(request, user, status=502,
                 erreur="L'essai n'est pas parti. Retirez l'appareil, puis activez-le de nouveau.")


@router.post("/admin/notifications/{appareil_id}/retirer", dependencies=[Depends(deps.verify_csrf)])
def retirer(appareil_id: int, user: User = Depends(_compte_restaurant)):
    appareils.retirer(_le_sien(user, appareil_id)["id"])
    return RedirectResponse("/admin/notifications", status_code=303)
