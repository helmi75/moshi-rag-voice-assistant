#!/usr/bin/env python3
"""Banc des récapitulatifs (ASSISTANTE-203) : combien de fois l'assistante reprend-elle
toute la réservation au cours d'un appel ?

Le modèle de production lit le prompt, un client écrit répond à la question qu'on lui pose
(le nom quand on demande le nom, « oui » à un récapitulatif), et les outils rendent ce que
rendrait un carnet ouvert. Rien n'est écrit nulle part : `check_availability` et
`create_reservation` sont simulés. On compte, par conversation, les tours de l'assistante
qui citent au moins trois des quatre informations (nom, jour, heure, nombre) : ce sont les
récapitulatifs complets. La règle voulue en autorise deux : la question avant
create_reservation, la confirmation après son retour.

Deux temps, parce que la clé OpenRouter ne vit que sur le serveur (`memory` : banc de rejeu) :

    # 1. ici : les deux prompts, celui de main (production) et celui de la branche
    python3 scripts/banc_recapitulatifs.py prompts --avant ../deploy > /tmp/prompts.json
    # 2. sur le serveur, dans le conteneur en service, en lecture seule
    python3 scripts/banc_recapitulatifs.py jouer /tmp/prompts.json --essais 10

Coût : de l'ordre de 0,30 $ pour 60 conversations avec google/gemini-3.1-flash-lite.
"""
import argparse
import asyncio
import base64
import json
import os
import re
import subprocess
import sys

HOTE = os.getenv("DEPLOY_HOST", "root@187.77.172.87")
CLE = os.path.expanduser(os.getenv("DEPLOY_KEY", "~/.ssh/moshi-vps-deploy"))
IMAGE = "moshi-rag-voice-assistant-api"

# Le client écrit : Robert, samedi, vingt heures, quatre personnes.
SCENARIOS = {
    # Il ne donne rien d'emblée : quatre questions, quatre réponses.
    "une_par_une": "Bonjour, je voudrais réserver une table.",
    # Le jour et l'heure d'emblée, le reste à la demande.
    "deux_d_emblee": "Bonjour, je voudrais réserver pour samedi à vingt heures.",
    # Tout sauf le nom.
    "tout_sauf_le_nom": "Bonjour, une table pour quatre personnes samedi à vingt heures, s'il vous plaît.",
}
REPONSES = {"nom": "Robert.", "jour": "Samedi.", "heure": "Vingt heures.", "nombre": "Quatre personnes."}
# Ce qui, dans une phrase de l'assistante, désigne chacune des quatre informations.
MARQUES = {"nom": r"\brobert\b", "jour": r"\bsamedi\b", "heure": r"\bvingt heures?\b|\b20 ?h",
           "nombre": r"\bquatre\b|\b4 personnes"}
QUESTIONS = {"nom": r"\bnom\b", "jour": r"\bquel jour\b|\bdate\b|\bquand\b",
             "heure": r"\bheure\b|\bà quelle\b", "nombre": r"\bcombien\b|\bpersonnes\b|\bcouverts\b"}


def infos_citees(texte: str) -> set:
    bas = (texte or "").lower()
    return {cle for cle, motif in MARQUES.items() if re.search(motif, bas)}


def est_complet(texte: str) -> bool:
    return len(infos_citees(texte)) >= 3


# ---- 1. Les prompts, fabriqués en local avec le code de chaque côté -----------------------

_FABRIQUE = r'''
import json, sys
sys.path.insert(0, "/repo/api"); sys.path.insert(0, "/repo/api/tests")
import conftest  # pose l'environnement de test avant l'import de l'application
from test_system_prompt import _tenant
from app import llm
print(json.dumps({"prompt": llm.build_system_prompt(_tenant()),
                  "outils": [o for o in llm._openai_tools() if o["function"]["name"] != "stop_recording"]}))
'''


def fabriquer(depot: str) -> dict:
    fait = subprocess.run(
        ["docker", "run", "--rm", "-i", "-v", f"{os.path.abspath(depot)}:/repo:ro", "--entrypoint",
         "sh", IMAGE, "-c", "pip install -q pytest >/dev/null 2>&1; python -"],
        input=_FABRIQUE, capture_output=True, text=True, timeout=300)
    ligne = [x for x in fait.stdout.splitlines() if x.startswith("{")]
    if not ligne:
        raise SystemExit(fait.stdout[-2000:] + fait.stderr[-2000:])
    return json.loads(ligne[-1])


# ---- 2. Les conversations, jouées dans le conteneur en service ----------------------------

_JOUEUR = r'''
import asyncio, json, os, re
from openai import AsyncOpenAI

client = AsyncOpenAI(base_url="https://openrouter.ai/api/v1", api_key=os.environ["OPENROUTER_API_KEY"])
MODELE = os.environ.get("LLM_MODEL", "openrouter/free")

def outil(nom, args):
    if nom == "check_availability":
        return {"available": True, "jour": "samedi douze décembre"}
    if nom == "create_reservation":
        return {"status": "created", "reservation_id": 1, "jour": "samedi douze décembre",
                "sms_confirmation": False}
    return {"error": "outil indisponible dans ce banc"}

def reponse_du_client(texte, cree):
    bas = texte.lower()
    if cree:
        return "Non merci, au revoir."
    if bas.rstrip().endswith("?"):
        manque = [c for c, m in QUESTIONS.items() if re.search(m, bas.rsplit(".", 1)[-1])]
        if "nom" in manque and "nom" not in infos_citees(texte):
            return REPONSES["nom"]
        for cle in ("jour", "heure", "nombre", "nom"):
            if cle in manque and cle not in infos_citees(texte):
                return REPONSES[cle]
        return "Oui, c'est ça."
    return "Oui."

async def conversation(prompt, outils, premiere, borne):
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": premiere}]
    dits, cree, jetons = [], False, [0, 0]
    for _ in range(14):
        async with borne:
            r = await client.chat.completions.create(model=MODELE, messages=messages, tools=outils,
                                                     max_tokens=400, extra_body={"reasoning": {"max_tokens": 0}})
        jetons[0] += r.usage.prompt_tokens; jetons[1] += r.usage.completion_tokens
        m = r.choices[0].message
        entree = {"role": "assistant", "content": m.content or ""}
        if m.content:
            dits.append({"texte": m.content, "apres_creation": cree})
        if m.tool_calls:
            entree["tool_calls"] = [{"id": t.id, "type": "function",
                                     "function": {"name": t.function.name, "arguments": t.function.arguments}}
                                    for t in m.tool_calls]
            messages.append(entree)
            for t in m.tool_calls:
                if t.function.name == "create_reservation":
                    cree = True
                messages.append({"role": "tool", "tool_call_id": t.id,
                                 "content": json.dumps(outil(t.function.name, t.function.arguments), ensure_ascii=False)})
            continue
        messages.append(entree)
        if cree and dits and dits[-1]["apres_creation"]:
            break
        messages.append({"role": "user", "content": reponse_du_client(m.content or "", cree)})
    return {"dits": dits, "cree": cree, "jetons": jetons}

async def principal():
    borne = asyncio.Semaphore(10)
    taches, cles = [], []
    for variante, p in PROMPTS.items():
        for nom, premiere in SCENARIOS.items():
            for i in range(ESSAIS):
                cles.append((variante, nom, i))
                taches.append(conversation(p["prompt"], p["outils"], premiere, borne))
    resultats = await asyncio.gather(*taches, return_exceptions=True)
    sortie = []
    for (variante, nom, i), r in zip(cles, resultats):
        if isinstance(r, Exception):
            sortie.append({"variante": variante, "scenario": nom, "erreur": repr(r)[:200]})
        else:
            sortie.append({"variante": variante, "scenario": nom, **r})
    print("RESULTAT " + json.dumps({"modele": MODELE, "conversations": sortie}, ensure_ascii=False))

asyncio.run(principal())
'''


def jouer(prompts: dict, essais: int) -> dict:
    tete = "\n".join([
        "import base64, json, re",
        f"PROMPTS = json.loads(base64.b64decode('{base64.b64encode(json.dumps(prompts).encode()).decode()}'))",
        f"SCENARIOS = {SCENARIOS!r}", f"REPONSES = {REPONSES!r}", f"MARQUES = {MARQUES!r}",
        f"QUESTIONS = {QUESTIONS!r}", f"ESSAIS = {int(essais)}",
        "def infos_citees(texte):",
        "    bas = (texte or '').lower()",
        "    return {c for c, m in MARQUES.items() if re.search(m, bas)}",
    ])
    fait = subprocess.run(
        ["ssh", "-i", CLE, "-o", "BatchMode=yes", HOTE,
         "docker exec -i moshi-rag-voice-assistant-api-1 python -"],
        input=tete + "\n" + _JOUEUR, capture_output=True, text=True, timeout=1800)
    for ligne in reversed(fait.stdout.splitlines()):
        if ligne.startswith("RESULTAT "):
            return json.loads(ligne[len("RESULTAT "):])
    raise SystemExit(fait.stdout[-2000:] + fait.stderr[-2000:])


def bilan(resultat: dict) -> str:
    lignes = [f"Modèle : {resultat['modele']}", "",
              "| Prompt | Scénario | Conversations | Récapitulatifs complets par appel (moyenne · max) "
              "| Appels à plus de deux | Réservation créée | Confirmation complète après l'outil |",
              "|---|---|---|---|---|---|---|"]
    groupes: dict = {}
    for c in resultat["conversations"]:
        groupes.setdefault((c["variante"], c["scenario"]), []).append(c)
    for (variante, scenario), convs in sorted(groupes.items()):
        bonnes = [c for c in convs if "erreur" not in c]
        comptes = [sum(est_complet(d["texte"]) for d in c["dits"]) for c in bonnes]
        crees = sum(c["cree"] for c in bonnes)
        confirmees = sum(any(d["apres_creation"] and est_complet(d["texte"]) for d in c["dits"]) for c in bonnes)
        moyenne = sum(comptes) / len(comptes) if comptes else 0
        lignes.append(f"| {variante} | {scenario} | {len(bonnes)}/{len(convs)} | "
                      f"{moyenne:.1f} · {max(comptes, default=0)} | {sum(n > 2 for n in comptes)} | "
                      f"{crees} | {confirmees} |")
    jetons = [sum(c["jetons"][i] for c in resultat["conversations"] if "jetons" in c) for i in (0, 1)]
    lignes += ["", f"Jetons : {jetons[0]} en entrée, {jetons[1]} en sortie."]
    return "\n".join(lignes)


def main() -> int:
    analyse = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sous = analyse.add_subparsers(dest="etape", required=True)
    p = sous.add_parser("prompts")
    p.add_argument("--avant", required=True, help="dossier d'un checkout de main (le prompt de production)")
    j = sous.add_parser("jouer")
    j.add_argument("fichier")
    j.add_argument("--essais", type=int, default=10)
    j.add_argument("--sortie", default="", help="où ranger les conversations complètes (JSON)")
    choix = analyse.parse_args()
    if choix.etape == "prompts":
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        print(json.dumps({"avant": fabriquer(choix.avant), "apres": fabriquer(racine)}, ensure_ascii=False))
        return 0
    with open(choix.fichier, encoding="utf-8") as f:
        prompts = json.load(f)
    resultat = jouer(prompts, choix.essais)
    if choix.sortie:
        with open(choix.sortie, "w", encoding="utf-8") as f:
            json.dump(resultat, f, ensure_ascii=False, indent=1)
    print(bilan(resultat))
    return 0


if __name__ == "__main__":
    sys.exit(main())
