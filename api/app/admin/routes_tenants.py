"""CRUD des établissements (tenants) + comptes restaurateurs. Super-admin, sauf
l'édition de SA fiche par le restaurateur."""
import asyncio
import re
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from loguru import logger
from starlette.background import BackgroundTask

from .. import carte, commandes, db, export, horloge, plans, sms, taches, tenants, users
from ..users import User
from ..voice import live
from . import deps, throttle

router = APIRouter()

# Accès SQLite : les pages sans `await` sont des `def`, que FastAPI exécute dans son
# pool de fils ; celles qui restent `async` (formulaire lu, tâche de fond lancée)
# passent par db.hors_boucle. Dans les deux cas, la boucle d'événements — celle qui
# porte l'audio des appels en cours — n'attend jamais le disque.

# Le format exact que Twilio transmet dans `To` (E.164) : « +33 1 23… » ou « 0123… »
# enregistrés tels quels ne correspondent à AUCUN appel, et l'établissement reste muet
# sans que rien ne le signale. Les séparateurs usuels sont retirés avant de vérifier.
_E164 = re.compile(r"^\+[1-9]\d{6,14}$")
_SEPARATEURS = re.compile(r"[\s.\-()]")

# La base de connaissances part dans le prompt À CHAQUE tour de parole : au-delà, le
# modèle répond plus lentement (blanc ressenti) et plus cher, pour un texte qu'il suit
# de moins en moins bien. 12 000 caractères ≈ 3 000 tokens ; la base démo en fait 600.
KB_MAX = 12_000
deps.templates.env.globals["KB_MAX"] = KB_MAX


def _essai_secours(tenant_id: int) -> bool:
    from .. import renvoi

    return renvoi.essai_en_cours(tenant_id)


deps.templates.env.globals["essai_secours"] = _essai_secours

LIBELLES_MOTEUR = {live.GPT_LIVE: "GPT-Live", live.CLASSIQUE: "chaîne classique"}


def _moteur_appel(tenant) -> dict:
    """Le moteur de l'appel tel que la fiche et la liste l'affichent : celui qui vaut
    AUJOURD'HUI pour cet établissement (choix enregistré, sinon GPT-Live depuis le
    28/11/2026), et si la clé d'OpenAI est posée — jamais sa valeur. Pour un établissement à
    créer, GPT-Live est proposé d'emblée quand la clé existe : c'est le réglage que
    Helmi donne en général (05/10/2026), et il reste un choix affiché, pas un défaut
    caché — rien n'est écrit tant que le formulaire n'envoie pas le champ."""
    cle = bool(live.cle())
    if tenant is None:
        choisi = live.GPT_LIVE if cle else live.CLASSIQUE
    else:
        choisi = live.moteur(tenant)
    return {"choisi": choisi, "libelle": LIBELLES_MOTEUR[choisi], "cle": cle,
            "gpt_live": live.GPT_LIVE, "classique": live.CLASSIQUE}


deps.templates.env.globals["moteur_appel"] = _moteur_appel


def _apercu_sms(tenant) -> dict:
    """Ce que la fiche montre du SMS de confirmation : le nom qui partira (None = rien ne
    part, le nom ne donne aucune lettre) et si l'envoi est allumé."""
    return {"actif": bool(tenant and tenant.sms_actif),
            "plafond": tenant.sms_plafond if tenant else None,
            "prix": plans.SMS_PRIX_EUR,
            "pose": (tenant.sms_expediteur or "") if tenant else "",
            "nom": sms.expediteur(tenant) if tenant else None}


deps.templates.env.globals["apercu_sms"] = _apercu_sms


# Un plafond se tape à la main : au-delà, c'est une faute de frappe, pas un choix.
PLAFOND_SMS_MAX = 100_000


def _plafond_sms(saisie: str) -> tuple[Optional[int], Optional[str]]:
    """(plafond, message d'erreur ou None). Vide = aucun plafond."""
    saisie = saisie.strip()
    if not saisie:
        return None, None
    # `isdigit` accepte « ² » : un plafond est fait de chiffres ASCII.
    if saisie.isascii() and saisie.isdigit() and 1 <= int(saisie) <= PLAFOND_SMS_MAX:
        return int(saisie), None
    return None, (f"Plafond de SMS refusé : un nombre entier entre 1 et "
                  f"{PLAFOND_SMS_MAX:_}".replace("_", " ") + ", ou vide pour aucun plafond. "
                  "Pour n'en envoyer aucun, décochez la case.")


async def _reglage_des_commandes(formulaire, tenant, user: User) -> tuple[dict, Optional[str]]:
    """(champs à écrire, message d'erreur ou None). Allumer est au super-admin : c'est une
    fonction de l'offre. Le délai est au restaurateur, il connaît sa cuisine."""
    if "commandes_present" not in formulaire:
        return {}, None
    champs: dict = {}
    if user.is_superadmin:
        champs["commandes_actives"] = 1 if formulaire.get("commandes_actives") else 0
        # Déjà allumées : la carte a pu se vider depuis, et cela bloquerait toute la fiche.
        if (champs["commandes_actives"] and not tenant.commandes_actives
                and not await db.hors_boucle(carte.compter, tenant.id)):
            return {}, ("Commandes non allumées : la carte à emporter est vide, l'assistante "
                        "refuserait tous les plats.")
    saisie = str(formulaire.get("commandes_delai_min") or "").strip()
    if saisie:
        # `isdigit` accepte « ² » : un délai est fait de chiffres ASCII.
        if not (saisie.isascii() and saisie.isdigit() and len(saisie) < 5
                and commandes.DELAI_MIN <= int(saisie) <= commandes.DELAI_MAX):
            return {}, (f"Délai de préparation refusé : entre {commandes.DELAI_MIN} et "
                        f"{commandes.DELAI_MAX} minutes.")
        champs["commandes_delai_min"] = int(saisie)
    return champs, None


def _numero(saisie: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """(numéro normalisé, message d'erreur ou None)."""
    numero = _SEPARATEURS.sub("", saisie or "")
    if _E164.match(numero):
        return numero, None
    return None, (f"Le numéro « {saisie} » doit être au format international, par exemple "
                  "+33612345678 : c'est la forme exacte que Twilio transmet, sinon aucun "
                  "appel n'arriverait à cet établissement.")


def _numero_de_secours(saisie: Optional[str], ligne: Optional[str]
                       ) -> tuple[Optional[str], Optional[str]]:
    """(numéro normalisé ou None, message d'erreur ou None). Vide = pas de renvoi.

    `ligne` est le numéro Twilio de l'établissement : y renvoyer l'appel le ramènerait
    chez nous, en boucle, au moment même où l'assistante est en panne."""
    numero = _SEPARATEURS.sub("", saisie or "")
    if not numero:
        return None, None
    if not _E164.match(numero):
        return None, (f"Le numéro de secours « {saisie} » doit être au format international, "
                      "par exemple +33142000000 : c'est lui que Twilio compose en cas de "
                      "panne.")
    if ligne and numero == ligne:
        return None, ("Le numéro de secours ne peut pas être la ligne de l'assistante : "
                      "l'appel renvoyé reviendrait ici. Indiquez le fixe du restaurant ou le "
                      "portable du gérant.")
    return numero, None


def _milliers(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _base_trop_longue(texte: str) -> Optional[str]:
    if len(texte) <= KB_MAX:
        return None
    return (f"La base de connaissances fait {_milliers(len(texte))} caractères, pour "
            f"{_milliers(KB_MAX)} au plus : elle est relue à chaque phrase de l'appel, et "
            "au-delà l'assistante répond plus lentement. Raccourcir les fiches les moins "
            "utiles.")


def _email_de_notification(saisie: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """(adresse normalisée ou None, message d'erreur ou None). Vérification minimale : une
    adresse fausse ne casse rien côté appel, mais le restaurateur croirait être prévenu."""
    adresse = (saisie or "").strip().lower()
    if not adresse:
        return None, None
    domaine = adresse.rpartition("@")[2]
    if "@" not in adresse or "." not in domaine or " " in adresse:
        return None, f"L'e-mail de notification « {saisie} » n'est pas une adresse valide."
    return adresse, None


@router.post("/admin/tenants/{tenant_id}/secours/essai",
             dependencies=[Depends(deps.verify_csrf), Depends(deps.require_superadmin)])
async def secours_essai(tenant_id: int, arreter: str = Form(""),
                        user: User = Depends(deps.current_user)):
    """Essayer le renvoi sans attendre une panne (ASSISTANTE-118) : pendant trois minutes,
    les appels de CET établissement sont renvoyés comme si l'assistante était en panne.
    Réservé au super-admin : pendant l'essai, l'assistante ne prend aucun appel."""
    from .. import renvoi

    tenant = await db.hors_boucle(deps.resolve_tenant, tenant_id, user)
    if arreter:
        renvoi.arreter_essai(tenant.id)
    else:
        renvoi.signaler_panne(renvoi.ESSAI, tenant.id)
    return RedirectResponse(f"/admin/tenants/{tenant.id}/edit#secours", status_code=303)


@router.get("/admin/tenants")
def tenants_list(request: Request, user: User = Depends(deps.require_superadmin)):
    deps.ensure_csrf(request)
    return deps.templates.TemplateResponse(
        request, "tenants/list.html", {"tenants": tenants.list_all()}
    )


@router.get("/admin/tenants/new")
def tenant_new(request: Request, user: User = Depends(deps.require_superadmin)):
    deps.ensure_csrf(request)
    return deps.templates.TemplateResponse(
        request, "tenants/form.html",
        {"tenant": None, "error": None, "formules": plans.catalogue()},
    )


@router.post("/admin/tenants", dependencies=[Depends(deps.verify_csrf)])
async def tenant_create(
    request: Request,
    user: User = Depends(deps.require_superadmin),
    name: str = Form(...),
    phone_number: str = Form(...),
    business_type: str = Form("restaurant"),
    language: str = Form("fr-FR"),
    greeting: str = Form(""),
    knowledge_base: str = Form(""),
    plan: Optional[str] = Form(None),
    notify_email: Optional[str] = Form(None),
    numero_secours: Optional[str] = Form(None),
    moteur_voix: Optional[str] = Form(None),
):
    adresse, erreur = _email_de_notification(notify_email)
    numero, erreur_numero = _numero(phone_number)
    secours, erreur_secours = _numero_de_secours(numero_secours, numero)
    erreur = erreur_numero or erreur or erreur_secours or _base_trop_longue(knowledge_base)
    if erreur:
        return deps.templates.TemplateResponse(
            request, "tenants/form.html",
            {"tenant": None, "error": erreur, "formules": plans.catalogue()}, status_code=422,
        )
    try:
        tenant = await db.hors_boucle(
            tenants.create_tenant,
            name.strip(), numero, business_type.strip(),
            language.strip(), greeting.strip() or None, knowledge_base,
        )
    except sqlite3.IntegrityError:
        return deps.templates.TemplateResponse(
            request, "tenants/form.html",
            {"tenant": None, "error": f"Le numéro {phone_number} est déjà utilisé.",
             "formules": plans.catalogue()},
            status_code=409,
        )
    # `create_tenant` ne prend pas la formule (signature historique) : on la pose juste
    # après, et seulement si elle appartient au catalogue. Sans ça, l'établissement
    # naîtrait sur la formule par défaut sans que personne ne l'ait décidé.
    if plans.get(plan) is not None:
        await db.hors_boucle(tenants.update_tenant, tenant.id, plan=plan)
    if moteur_voix in live.MOTEURS:
        await db.hors_boucle(tenants.update_tenant, tenant.id, moteur_voix=moteur_voix)
    if adresse:
        await db.hors_boucle(tenants.update_tenant, tenant.id, notify_email=adresse)
    if secours:
        await db.hors_boucle(tenants.update_tenant, tenant.id, numero_secours=secours)
    await _prerender_greeting(tenant.id)
    return RedirectResponse("/admin/tenants", status_code=303)


@router.get("/admin/tenants/{tenant_id}/edit")
def tenant_edit(request: Request, tenant_id: int,
                      user: User = Depends(deps.current_user)):
    tenant = deps.resolve_tenant(tenant_id, user)
    deps.ensure_csrf(request)
    return deps.templates.TemplateResponse(
        request, "tenants/form.html",
        {"tenant": tenant, "error": None, "formules": plans.catalogue()},
    )


@router.get("/admin/tenants/{tenant_id}/export.zip")
def tenant_export(tenant_id: int, user: User = Depends(deps.current_user)):
    """Toutes les données de l'établissement, en un ZIP (portabilité, départ d'un client).

    `def` : FastAPI l'exécute dans son pool de fils, la construction (SQLite, décodage
    audio) ne touche donc jamais la boucle des appels. Le fichier temporaire est supprimé
    une fois la réponse envoyée."""
    tenant = deps.resolve_tenant(tenant_id, user)
    try:
        chemin = export.construire(tenant.id)
    except export.DisquePlein as exc:
        logger.warning("export refusé, établissement {} : {}", tenant.id, exc)
        raise HTTPException(status_code=507, detail="Pas assez de place sur le serveur pour "
                            "préparer l'archive. Prévenez l'exploitant.") from exc
    # Ni nom ni e-mail : seulement qui a demandé l'export de quel établissement.
    logger.info("export des données : établissement {} par l'utilisateur {}", tenant.id, user.id)
    jour = horloge.maintenant().strftime("%Y%m%d")
    return FileResponse(chemin, media_type="application/zip",
                        filename=f"helmane-export-{tenant.id}-{jour}.zip",
                        background=BackgroundTask(chemin.unlink, missing_ok=True))


@router.post("/admin/tenants/{tenant_id}", dependencies=[Depends(deps.verify_csrf)])
async def tenant_update(
    request: Request,
    tenant_id: int,
    user: User = Depends(deps.current_user),
    name: str = Form(...),
    phone_number: Optional[str] = Form(None),
    business_type: str = Form("restaurant"),
    language: str = Form("fr-FR"),
    greeting: Optional[str] = Form(None),
    knowledge_base: Optional[str] = Form(None),
    plan: Optional[str] = Form(None),
    notify_email: Optional[str] = Form(None),
    numero_secours: Optional[str] = Form(None),
    moteur_voix: Optional[str] = Form(None),
):
    tenant = await db.hors_boucle(deps.resolve_tenant, tenant_id, user)
    adresse, erreur = _email_de_notification(notify_email)
    # Le numéro n'est vérifié que s'il sera écrit : un restaurateur ne le modifie pas, et
    # un champ ignoré ne doit pas pouvoir faire échouer son enregistrement.
    demo = tenants.est_demo(tenant)   # ASSISTANTE-139 : son « numéro » est sa marque, intouchable
    numero, erreur_numero = (_numero(phone_number)
                             if user.is_superadmin and phone_number is not None and not demo
                             else (None, None))
    # L'accueil et la base ne passent plus par cette fiche (SCRUM-111) : ils se règlent
    # dans « Voix & accueil » et « Ce que l'IA sait ». Ignorés s'ils arrivent quand même —
    # un formulaire qui ne les envoie pas ne doit surtout pas les effacer.
    del greeting, knowledge_base
    # FastAPI rend None pour un champ VIDE comme pour un champ absent : or vider le numéro
    # de secours doit le retirer, et un formulaire qui ne l'envoie pas ne doit pas y
    # toucher. On lit donc le formulaire lui-même.
    formulaire = await request.form()
    secours_envoye = "numero_secours" in formulaire
    # Comparé à la ligne telle qu'elle SERA après cet enregistrement.
    secours, erreur_secours = _numero_de_secours(
        str(formulaire.get("numero_secours") or ""), numero or tenant.phone_number)
    del numero_secours
    # SMS de confirmation : le restaurateur les allume et fixe son plafond lui-même, il les
    # paie (ASSISTANTE-198, décision du 23/11). Une case décochée n'envoie rien : le
    # marqueur `sms_present` dit que la case était dans le formulaire, sans quoi un
    # enregistrement qui ne la porte pas l'éteindrait.
    sms_fields: dict = {}
    erreur_sms = None
    if "sms_present" in formulaire:
        sms_fields["sms_actif"] = 1 if formulaire.get("sms_actif") else 0
        sms_fields["sms_plafond"], erreur_sms = _plafond_sms(
            str(formulaire.get("sms_plafond") or ""))
    # Le NOM sous lequel le SMS part reste au super-admin (ASSISTANTE-154) : un expéditeur
    # alphanumérique n'est vérifié par personne, et « MaBanque » écrirait à un client.
    if user.is_superadmin and "sms_present" in formulaire:
        saisi = str(formulaire.get("sms_expediteur") or "").strip()
        if saisi:
            valide = sms.nom_expediteur(saisi)
            if valide is None:
                erreur_sms = ("Nom d'expéditeur SMS refusé : il faut au moins une lettre "
                              "(lettres et chiffres seulement, 11 caractères au plus).")
            sms_fields["sms_expediteur"] = valide
        else:
            sms_fields["sms_expediteur"] = None
    commandes_fields, erreur_commandes = await _reglage_des_commandes(formulaire, tenant, user)
    erreur = erreur_numero or erreur or erreur_secours or erreur_sms or erreur_commandes
    if erreur:
        return deps.templates.TemplateResponse(
            request, "tenants/form.html",
            {"tenant": tenant, "error": erreur, "formules": plans.catalogue()}, status_code=422,
        )
    fields = {
        "name": name.strip(),
        "business_type": business_type.strip(),
        "language": language.strip(),
        "notify_email": adresse,
    }
    if demo:
        # Une démonstration ne prévient personne : aucune adresse n'y est enregistrée.
        del fields["notify_email"]
    # Le numéro de secours est celui du restaurant : le restaurateur le règle lui-même.
    # Un formulaire qui ne l'envoie pas ne l'efface pas ; vide, il est retiré.
    if secours_envoye:
        fields["numero_secours"] = secours
    # Le numéro de téléphone (routage Twilio) est réservé au super-admin.
    if numero is not None:
        fields["phone_number"] = numero
    # La formule aussi : elle décide du plafond et de ce qui sera facturé. Un
    # restaurateur qui pourrait se l'attribuer choisirait son propre tarif.
    # `plans.get` rejette toute valeur hors catalogue — un formulaire forgé ne peut
    # donc pas inscrire un plafond que personne n'a vendu.
    if user.is_superadmin and plans.get(plan) is not None:
        fields["plan"] = plan
    # Le moteur de l'appel aussi : GPT-Live coûte le double à la minute et envoie la voix
    # des clients chez OpenAI. C'est une décision de l'exploitant, pas du restaurateur.
    if user.is_superadmin and moteur_voix in live.MOTEURS:
        fields["moteur_voix"] = moteur_voix
    fields.update(sms_fields)
    fields.update(commandes_fields)
    try:
        await db.hors_boucle(tenants.update_tenant, tenant.id, **fields)
    except sqlite3.IntegrityError:
        return deps.templates.TemplateResponse(
            request, "tenants/form.html",
            {"tenant": tenant, "error": f"Le numéro {phone_number} est déjà utilisé.",
             "formules": plans.catalogue()},
            status_code=409,
        )
    back = "/admin/tenants" if user.is_superadmin else f"/admin/tenants/{tenant.id}/edit"
    return RedirectResponse(back, status_code=303)


@router.post("/admin/tenants/{tenant_id}/delete", dependencies=[Depends(deps.verify_csrf)])
def tenant_delete(tenant_id: int, user: User = Depends(deps.require_superadmin)):
    if tenants.get_by_id(tenant_id) is None:
        raise HTTPException(status_code=404)
    tenants.delete_tenant(tenant_id)
    return RedirectResponse("/admin/tenants", status_code=303)


# ---------------------------------------------------------------------------
# Comptes restaurateurs (super-admin)
# ---------------------------------------------------------------------------
@router.get("/admin/tenants/{tenant_id}/users")
def tenant_users(request: Request, tenant_id: int,
                       user: User = Depends(deps.require_superadmin)):
    tenant = deps.resolve_tenant(tenant_id, user)
    deps.ensure_csrf(request)
    return deps.templates.TemplateResponse(
        request, "tenants/users.html",
        {"tenant": tenant, "accounts": users.list_users(tenant.id), "error": None},
    )


@router.post("/admin/tenants/{tenant_id}/users", dependencies=[Depends(deps.verify_csrf)])
async def tenant_user_create(
    request: Request,
    tenant_id: int,
    user: User = Depends(deps.require_superadmin),
    email: str = Form(...),
    password: str = Form(...),
):
    tenant = await db.hors_boucle(deps.resolve_tenant, tenant_id, user)
    if users.trop_court(password):
        return deps.templates.TemplateResponse(
            request, "tenants/users.html",
            {"tenant": tenant, "accounts": await db.hors_boucle(users.list_users, tenant.id),
             "error": f"Mot de passe trop court : {users.MIN_MOT_DE_PASSE} "
                      f"caractères minimum."},
            status_code=400,
        )
    try:
        # bcrypt en thread : ne pas geler l'event loop (appels vocaux en parallèle).
        await asyncio.to_thread(
            users.create_user, email, password, users.ROLE_RESTAURATEUR, tenant.id
        )
    except sqlite3.IntegrityError:
        return deps.templates.TemplateResponse(
            request, "tenants/users.html",
            {"tenant": tenant, "accounts": await db.hors_boucle(users.list_users, tenant.id),
             "error": f"L'email {email} est déjà utilisé."},
            status_code=409,
        )
    return RedirectResponse(f"/admin/tenants/{tenant.id}/users", status_code=303)


@router.post("/admin/users/{user_id}/delete", dependencies=[Depends(deps.verify_csrf)])
def user_delete(user_id: int, user: User = Depends(deps.require_superadmin)):
    target = users.get_by_id(user_id)
    if target is None:
        raise HTTPException(status_code=404)
    if target.id == user.id:
        raise HTTPException(status_code=400, detail="Impossible de supprimer son propre compte.")
    users.delete_user(user_id)
    back = f"/admin/tenants/{target.tenant_id}/users" if target.tenant_id else "/admin/tenants"
    return RedirectResponse(back, status_code=303)


def _page_compte(request: Request, erreur: str = "", fait: bool = False, status: int = 200):
    deps.ensure_csrf(request)
    return deps.templates.TemplateResponse(request, "compte.html", {
        "erreur": erreur, "fait": fait, "minimum": users.MIN_MOT_DE_PASSE}, status_code=status)


@router.get("/admin/compte")
def compte(request: Request, fait: bool = False, user: User = Depends(deps.current_user)):
    return _page_compte(request, fait=fait)


@router.post("/admin/users/{user_id}/password", dependencies=[Depends(deps.verify_csrf)])
async def user_password(
    request: Request,
    user_id: int,
    user: User = Depends(deps.current_user),
    password: str = Form(...),
    actuel: str = Form(""),
):
    target = await db.hors_boucle(users.get_by_id, user_id)
    if target is None:
        raise HTTPException(status_code=404)
    # Un restaurateur ne change que SON mot de passe ; le super-admin, tous.
    if not user.is_superadmin and target.id != user.id:
        raise HTTPException(status_code=403)
    le_sien = target.id == user.id
    if le_sien:
        # Qui tient un téléphone volé, session ouverte, enfermerait dehors son propriétaire :
        # le mot de passe actuel est exigé, avec le même frein que la connexion.
        if throttle.bloque(request):
            return _page_compte(request, "Trop de tentatives. Réessayez dans quelques minutes.", status=429)
        if not await asyncio.to_thread(users.verify_password, actuel, target.password_hash):
            throttle.enregistrer_echec(request)
            return _page_compte(request, "Le mot de passe actuel n'est pas le bon.", status=403)
        if users.trop_court(password):
            return _page_compte(request, f"Nouveau mot de passe trop court : {users.MIN_MOT_DE_PASSE} "
                                         "caractères au moins.", status=400)
    if users.trop_court(password):
        raise HTTPException(
            status_code=400,
            detail=f"Mot de passe trop court : {users.MIN_MOT_DE_PASSE} caractères minimum.",
        )
    await asyncio.to_thread(users.update_password, user_id, password)
    if le_sien:
        # Ses autres appareils sont déconnectés, pas celui où il vient de le changer.
        a_jour = await db.hors_boucle(users.get_by_id, user_id)
        request.session["version"] = a_jour.session_version
        return RedirectResponse("/admin/compte?fait=1", status_code=303)
    back = (
        f"/admin/tenants/{target.tenant_id}/users"
        if user.is_superadmin and target.tenant_id
        else "/admin/"
    )
    return RedirectResponse(back, status_code=303)


async def _prerender_greeting(tenant_id: int) -> None:
    """Re-rend le WAV d'accueil en tâche de fond (60-90 s si GPU froid) — jamais
    bloquant depuis une route. Best-effort : l'échec laisse le repli TTS live."""
    from ..voice import greeting as greeting_mod

    tenant = await db.hors_boucle(tenants.get_by_id, tenant_id)
    if tenant is not None and greeting_mod.pre_rendu_possible(tenant):
        taches.lancer(greeting_mod.ensure_greeting_wav(tenant),
                      nom=f"accueil de l'établissement {tenant.id}")
