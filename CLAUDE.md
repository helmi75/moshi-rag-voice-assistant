# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Helmane : une assistante téléphonique pour restaurants (FastAPI + Pipecat + Twilio). Un
déploiement sert plusieurs établissements ; `main` tourne en production et prend de vrais
appels. Le code, les commentaires, les tests, les commits et la documentation sont **en
français** ; un commentaire dit le *pourquoi* (la panne vécue, la mesure), pas le quoi.

## Commandes

L'image `moshi-rag-voice-assistant-api` (`docker compose build`) contient les dépendances
verrouillées, mais ni les tests ni git : on monte le dépôt.

```bash
# Lancer l'application en local
cp env.example .env && docker compose up -d --build && curl -s localhost:8000/health

# Analyse statique + toute la suite (aucun réseau, environ 3 minutes)
docker run --rm --tmpfs /tmp:exec -v "$PWD:/repo" -w /repo/api moshi-rag-voice-assistant-api \
  sh -c "pip install -q pytest ruff >/dev/null 2>&1; ruff check --config ../ruff.toml app; \
         python -m pytest tests -q -p no:cacheprovider -W ignore"

# Analyse de sécurité (environ 2 minutes, lit le registre de Semgrep) : code, scripts, gabarits
docker run --rm -v "$PWD:/repo:ro" -w /repo python:3.12-slim sh -c "pip install -q semgrep==1.180.0 \
  >/dev/null 2>&1; semgrep scan --metrics=off --error --config p/python --config p/security-audit api/app scripts"

# Un fichier, un test : même commande, en finissant par
#   python -m pytest tests/test_renvoi.py -q -k tourne_pas_en_rond

# Contrôle par mutation (environ 8 minutes) : retire chaque garde-fou, exige qu'un test rougisse.
# Il modifie puis restaure les sources : il refuse un arbre non committé.
docker run --rm --tmpfs /tmp:exec -v "$PWD:/repo" -w /repo moshi-rag-voice-assistant-api sh -c \
  "apt-get update -qq >/dev/null 2>&1 && apt-get install -y -qq git >/dev/null 2>&1; \
   pip install -q pytest >/dev/null 2>&1; git config --global --add safe.directory /repo; \
   python -u scripts/mutation_check.py --runner native"

# Déploiement : seulement depuis `main`, CI verte, arbre propre — le script refuse sinon.
# Une vérification qui échoue après le lancement remet la version précédente en service.
bash scripts/deploy.sh --check && bash scripts/deploy.sh
# Revenir à un commit déjà passé par `main` (docs/DEPLOY.md, « Retour arrière »)
bash scripts/deploy.sh --version <commit>
# Préproduction (preprod.helmane.fr, même serveur, sans numéro) : un commit de `main`, CI verte
bash scripts/deploy_preprod.sh
# Version groupée (docs/DEPLOY.md, « Versions ») : préparer le CHANGELOG ; le tag est à Helmi
python3 scripts/notes_de_version.py preparer vX.Y.Z

# GitHub sans quitter le terminal (jeton de ~/.git-credentials, jamais affiché)
python3 scripts/depot_github.py ci HEAD --attendre        # toutes les exécutions, workflows compris
python3 scripts/depot_github.py pr --titre "CLÉ · …" --corps-fichier corps.md
python3 scripts/depot_github.py fusionner <n> --attendre  # refuse tant que la CI du commit testé n'est pas verte
```

La CI (`.github/workflows/ci.yml`, sur `main`, `claude/**` et chaque PR) installe
`api/app/requirements.lock`, puis joue `ruff check api/app` (règles E9, F, S et B),
Semgrep, `pip-audit`, la suite et `scripts/mutation_check.py`. Une alerte de ruff ou de
Semgrep bloque : elle se corrige, ou se justifie sur sa ligne (`# noqa: S608 — pourquoi`,
`nosemgrep: règle — pourquoi`), jamais par une exclusion globale. `requirements.txt` est l'intention,
le `.lock` ce qui est installé (régénération : `docs/DEPLOY.md`).

## Cycle de travail

1. **Branche.** Jamais de commit sur `main`. Travailler sur une branche `claude/…` à jour
   de `main`. Avant chaque commit : `git branch --show-current` et `git status` —
   plusieurs sessions peuvent partager ce dossier.
2. **Test avec le code.** Une correction commence par le test qui reproduit le défaut ;
   une fonction arrive avec ses tests, dont un test de cloisonnement (403 entre deux
   établissements) pour toute ressource d'un établissement.
3. **Avant de committer** : analyse statique et suite complète vertes. Une page modifiée
   se regarde (skill `admin-ui`, « Vérifier un rendu »), en clair et en sombre, sur
   ordinateur et téléphone. Un comportement du chemin d'appel se prouve sur un vrai
   pipeline quand c'est possible, pas seulement sur des doublures.
4. **Protection critique** ajoutée ou déplacée (cloisonnement, signature, refus côté
   serveur, garde anti-boucle) : un garde-fou dans `scripts/mutation_check.py`, et le
   contrôle par mutation relancé après le commit.
5. **Commit** : un sujet par commit. Message en français, `CLÉ-JIRA · ce qui change`,
   corps = pourquoi et ce qui a été vérifié. Jamais de nom de modèle.
6. **Pousser, puis attendre la CI** de la branche (`depot_github.py ci`). Rouge : corriger avant toute suite.
7. **Revue** avant de fusionner un lot : l'agent relecteur sur le diff final (« Travail en
   agents »), ou `/code-review` et `/security-review`. Vérifier chaque constat dans le code avant d'y toucher ; ne corriger que ceux
   qui sont confirmés, par groupes, tests après chaque groupe ; dire ce qui est laissé de
   côté et pourquoi.
8. **PR vers `main`** : sections *Pourquoi*, *Ce qui change*, *Vérifié*, *Après le
   déploiement*. Fusion par commit de fusion, sur le commit que la CI a testé
   (`depot_github.py fusionner`, jamais à la main).
9. **Déploiement** : attendre la CI de `main` (tests, puis l'image publiée sur GHCR par le
   job `image`), lancer `scripts/deploy.sh`, qui télécharge l'image du commit (le serveur
   ne construit rien), laisse finir les appels en cours (vidange : les nouveaux vont au restaurant) et sauvegarde les journaux du
   conteneur sur le serveur (`/opt/journaux`, 14 jours) ; vérifier dans le conteneur,
   recaler la branche de travail sur `main`.
10. **Recette** sur un vrai appel (`docs/RECETTE.md`), puis ticket Jira à « Terminé ».
    Tant que la recette n'est pas faite, le ticket reste « En cours de revue ». Tout ce
    qui se vérifie sans téléphone passe d'abord par l'agent `qa-recette`
    (`.claude/agents/qa-recette.md`) : Helmi ne garde que les essais d'appel.

Livrer, c'est aussi : une ligne dans `docs/RECETTE.md`, une entrée dans `CHANGELOG.md`,
la documentation concernée (`docs/SUPERVISION.md`, `docs/RGPD.md`…), et toute nouvelle
variable d'environnement dans `docker-compose.yml` et `env.example`.

## Qui décide quoi

**Mémoire des décisions** : `docs/DECISIONS.md` (décisions datées, questions en attente de
Helmi, remarques sans ticket). La session principale le **lit au démarrage** et le **met à
jour à la fin de chaque lot** ; une question posée sans réponse y entre, une remarque vue en
passant aussi, jusqu'à son ticket. Une décision durable va aussi dans la mémoire de la
session. Les conversations parallèles de Helmi sont en lecture seule : quand une décision y
est prise, elles finissent par un bloc « À reporter dans DECISIONS.md » (date, décision,
pourquoi), que Helmi colle dans la session principale.

**Sans demander à Helmi** : prendre un ticket « À faire » qu'il a priorisé, créer la
branche, coder, tester, pousser, attendre la CI, faire relire, corriger les constats
confirmés, lancer `qa-recette`, ouvrir la PR, tenir Jira à jour jusqu'à « En cours de
revue », mettre à jour `CHANGELOG.md`, `docs/RECETTE.md` et la documentation ; après un
déploiement, faire jouer par `qa-recette` la recette d'appels automatique
(`scripts/recette_appels.py`), dans le plafond que l'application fait respecter (3 $ par
recette, 30 $ par mois, décision du 10/10/2026).

**Avec son accord explicite, à chaque fois** : fusionner, déployer, toute écriture en
production (base, `.env` du serveur, console Twilio, `modal deploy`), toute dépense (appel
sortant, achat, nouveau service payant), tout changement de prix ou de promesse faite au
client, toute suppression de données, clore un ticket. Relever un plafond de la recette
automatique, ou lui donner un autre destinataire que l'établissement d'essai, en fait
partie. Restent à lui au téléphone : ce que la machine ne juge pas (la voix à l'oreille, un
vrai réseau mobile) et les lignes de `docs/RECETTE.md` sans 🤖.

Un agent ne donne jamais un accord à sa place. Lui rendre compte en français, **un seul
message par lot, quand il est prêt à fusionner** : le verdict en titre, un tableau
« Élément / État », ce qui n'a **pas** été vérifié, les essais au téléphone qui lui
restent, et la question « fusionne et déploie ? ». Entre-temps, ne le solliciter que pour
une décision de la liste ci-dessus.

## Travail en agents

La session principale est l'orchestrateur : elle découpe, rédige les briefs, relit et rend
compte. Trois agents, pas davantage (chacun démarre à froid, donc chacun coûte) :
`.claude/agents/developpeur.md` code un ticket, `.claude/agents/relecteur.md` relit un
diff en lecture seule, `.claude/agents/qa-recette.md` fait la recette sans téléphone.

- **Un ticket = un agent = un worktree = une branche.** Jamais deux agents sur les mêmes
  fichiers. Pas de travail en parallèle, sauf entre tickets sans aucun fichier commun.
- **Pas d'agent pour un petit changement** (un fichier, quelques dizaines de lignes, de la
  documentation) : l'orchestrateur le fait lui-même.
- **Le brief tient en une page** : le ticket, le pourquoi, les fichiers et les lignes à
  lire, le test attendu, ce qu'il ne faut pas toucher, la définition de « fini ». L'agent
  ne doit pas avoir à explorer le dépôt.
- **Pendant le travail, tests ciblés.** La suite complète une seule fois, avant le commit.
  Le contrôle par mutation est laissé à la CI, sauf si une protection critique a bougé.
- **Le relecteur passe une fois par lot**, sur le diff final. Un lot qui ne touche que de
  la documentation : pas de relecteur.
- Un agent qui échoue deux fois sur le même obstacle s'arrête et rend compte.
- **Un compte rendu d'agent fait quinze lignes au plus** : ce qui a changé, les commandes
  jouées et leur résultat, ce qui n'est pas vérifié. Aucun fichier recopié.
- **Chemin d'appel, signature Twilio, cloisonnement, migrations, `llm.run_tool`** :
  l'orchestrateur conçoit (ou code), et le relecteur passe toujours.
- **Lot sensible** (ceux de la ligne précédente, plus l'authentification, les sessions, une
  route publique, un secret, un script qui touche la production) : `/security-review` en
  plus du relecteur, sur le diff final. Le relecteur est de la même famille de modèle que
  le concepteur ; ruff et Semgrep en CI sont l'autre regard. CodeQL n'est gratuit que tant
  que le dépôt est public.
- **Le compte rendu d'un agent n'est pas une preuve.** Avant d'annoncer qu'un lot est
  prêt, l'orchestrateur relit le diff et vérifie la CI lui-même.

## Architecture

### Le chemin d'un appel (il n'y en a qu'un)

```
Twilio ─▶ POST /twilio/voice (signé) ─▶ TwiML <Connect><Stream>, puis <Redirect>/twilio/suite
       ─▶ WS /ws/voice ─▶ voice/bot.py:run_bot (Pipecat, μ-law 8 kHz)
            Deepgram nova-3 ─▶ LLM via OpenRouter (outils de llm.py) ─▶ voix Mistral Voxtral
```

- `main.py` : webhooks Twilio (tous derrière `twilio_signature.exiger`), flux média,
  `/health` (sonde de vie, sans auth) et `/supervision` (sonde d'état, 503 = alerte).
- `llm.py` : prompt système + sept outils (`check_availability`, `create_reservation`,
  `find_reservation`, `modify_reservation`, `cancel_reservation`, `take_message`,
  `stop_recording` quand l'appelant refuse l'enregistrement),
  partagés par la voix et le SMS (sauf `stop_recording`). `llm.run_tool` est le **seul** endroit où un outil
  écrit ; les refus (créneau fermé, nom manquant) sont décidés par le serveur, pas par le
  modèle. Rien ne s'enregistre ni ne s'annule sans une réponse du client (`accord.py`). La fiche de l'établissement est injectée entière dans le prompt (pas de RAG).
- `a_emporter.py` : les commandes à emporter, au téléphone seulement (`find_order`,
  `check_order`, `create_order`, `cancel_order`). `llm.outils_pour(tenant)` ne les ajoute que si l'option est
  allumée ; `carte.chiffrer` est le seul calcul du prix, `commandes.py` tient l'écran de cuisine.
- `voice/` : `bot.py` assemble le pipeline. L'accueil est **pré-rendu** en WAV
  (`greeting.py`) pour un décroché sans blanc. `langue.py` décroche en multilingue puis
  se fixe ; `rattrapage.py` récupère une parole entendue mais non transcrite ;
  `enregistrement.py` ne doit jamais faire échouer un appel. `journal.py`, `latency.py`
  et `vigie.py` sont des **observateurs** : rien n'est inséré sur le chemin de l'audio.
- Deux moteurs : `voice/live.py` relaie l'appel à GPT-Live d'OpenAI, **sans Pipecat**, pour
  les établissements dont c'est le moteur (`tenants.moteur_voix`, réglé dans la fiche par
  le super-admin ; `live.moteur` tranche). Les outils passent toujours par `llm.run_tool`.
  Le pipeline ci-dessus est son secours : une session qui ne s'ouvre pas lui rend l'appel,
  et `live.mettre_a_l_ecart` lui confie les suivants trois minutes. Voir `docs/TEMPS_REEL.md`.
- Voix : `voxtral_tts.py` (Mistral, catalogue dans `voices.py`), seule voix depuis le
  retrait de Moshi et de son GPU Modal (ASSISTANTE-103) : une voix enregistrée qui n'est
  plus au catalogue est servie par la voix par défaut, sans clé Mistral la vigie rend la ligne.
- Région : Twilio traite un appel aux États-Unis (`us1`) ou en Irlande (`ie1`), et chaque
  région a son jeton et son API. Tout appel à l'API Twilio passe par `twilio_region.py`
  (`hote`, `identifiants`), jamais par `api.twilio.com` écrit en dur ; la signature
  accepte le jeton de chaque région. Basculer un numéro : `scripts/twilio_region.py`.
- Recette automatique : `recette/` joue les scénarios de `docs/RECETTE.md` sans téléphone
  (un client qui n'entend que du son, des verdicts lus en base). `/ws/recette` est la jambe
  qui appelle pendant un vrai appel d'essai ; `essai.py` désigne l'établissement d'essai
  (`RECETTE_ETABLISSEMENT`), écarté des comptes et purgé.
- Panne : `renvoi.py` (décision, TwiML, mémoire des pannes), `voice/vigie.py` (deux
  erreurs de suite sur la voix, le modèle ou la transcription), `repondeur.py` (message
  vocal rapatrié de chez Twilio). L'assistante rend la ligne **sans raccrocher** et
  Twilio lit `/twilio/suite`. On n'envoie jamais de commande à Twilio pendant une panne.

### Établissements et données

- Le numéro appelé (`To`) désigne l'établissement : `tenants.get_by_phone`.
- SQLite, un fichier, sur le volume `api_data` avec les enregistrements et le cache
  d'accueil. Pas de SQL dans les routes : passer par `tenants.py`, `reservations.py`,
  `calls.py`, `messages.py`, `users.py`.
- Migrations : `db.py:_MIGRATIONS`, **en ajout seulement**, jouées au démarrage. Ne
  jamais éditer un script livré.
- `db.hors_boucle` pour tout accès SQLite depuis une fonction `async` : la boucle
  d'événements porte l'audio des appels en cours.
- `taches.lancer` pour toute tâche de fond, jamais `asyncio.create_task` nu.
- **Un seul worker uvicorn** : l'état vivant (pannes récentes, enregistrements
  en cours, caches) est en mémoire du processus.
- Une réservation annulée reste en base (`cancelled_at`). Le plafond d'une formule
  (`quotas.py`, `plans.py`) compte et prévient, mais ne coupe jamais la ligne.

### L'heure

La base stocke en UTC. Le fuseau du restaurant vit dans `horloge.py` : les bornes
(« aujourd'hui », « ce mois-ci ») se calculent avec `horloge.il_y_a_jours` et
`horloge.debut_du_mois`, jamais avec `date('now')` en SQL. Tout ce qui s'affiche passe
par `horloge.au_restaurant` ou les filtres Jinja `date_paris`, `jour_paris`, `heure_paris`.

### Carnets de réservations

`connecteurs.pour` rend le carnet de l'établissement : aujourd'hui toujours le nôtre
(`connecteurs/interne.py`). resOS a été retiré le 05/12/2026 (ASSISTANTE-204) ; l'interface
`Connecteur` et ses exceptions restent le contrat d'un prochain carnet externe.

### Site et rappel (`api/app/site/`, `rappel.py`)

La racine `/` sert la page d'accueil publique, sans session ni accès à la base ; ses prix
viennent de `plans.py`. « Rappelez-moi » fait composer un numéro par Twilio à la demande
d'un inconnu : tout ce qui décide si l'appel part est dans `rappel.demander` (numéros de
métropole seulement, plafonds par numéro, par adresse et par jour, pas d'appel la nuit).
Quand la personne décroche, Twilio lit `/twilio/rappel` (signée) ; `run_bot` reçoit
`demonstration=True` et l'appel est noté `sortant`, chiffré au tarif sortant.

### Admin (`api/app/admin/`)

FastAPI + Jinja2 + htmx + Pico, rendu côté serveur. **Charger le skill `admin-ui` avant
toute page, route, gabarit, style ou script** : il porte les règles de sécurité, les
motifs d'interface, les pièges connus et la façon de vérifier un rendu. Le skill
`dataviz` avant un graphique.

### Application Android (`android/`, `docs/ANDROID.md`)

Une coque sans code qui ouvre l'admin (« Trusted Web Activity »), construite par
`.github/workflows/android.yml`. `pousser.py` envoie les notifications (Web Push) depuis
`notifications.planifier`, à côté de l'e-mail : jamais un nom, un numéro ni un propos de client,
elles s'affichent sur un écran verrouillé. `static/sw.js` ne garde aucune page.

### Coûts, supervision, RGPD

- `calls.py` chiffre chaque appel à sa clôture, poste par poste (tarifs `COST_*`) ; la
  répartition de « Santé & coûts » est la somme de ces colonnes, pas une estimation.
- `supervision.py` : une liste ordonnée de contrôles, même source pour l'admin et la
  sonde. « Pas de mesure » n'est jamais un feu vert.
- `rgpd.py` : purges par durée de conservation. Toute nouvelle donnée personnelle a sa
  ligne au registre de `docs/RGPD.md`.

## Ce que les tests imposent

Ces règles ne sont pas des conventions : un test échoue si on les oublie.

| Règle | Test |
|---|---|
| Toute variable d'environnement lue par `api/app` est déclarée dans `docker-compose.yml` | `test_supervision.py::TestCablage` |
| Aucune page d'admin n'ouvre la base depuis la boucle d'événements (ajouter toute nouvelle page à la liste) | `test_db_hors_boucle.py` |
| Aucun gabarit ne découpe un horodatage de la base | `test_heure_de_paris.py` |
| Le thème sombre choisi est identique au sombre automatique | `test_theme.py` |
| Un nouveau contrôle de supervision est déclaré dans `ATTENDUS`, dans `docs/SUPERVISION.md` et dans le compte du `README.md` | `test_supervision.py`, `test_documentation.py` |
| La page d'accueil n'a ni script en ligne ni ressource d'un autre site, et ses prix sont ceux de `plans.py` | `test_site.py` |
| Ce fichier et le skill `admin-ui` ne citent que des fichiers et des noms qui existent | `test_documentation.py` |
| Chaque protection critique fait rougir un test quand on la retire | `scripts/mutation_check.py` |

L'ancre `avant` d'un garde-fou de `GARDE_FOUS` doit apparaître **exactement une fois**
dans son fichier : déplacer ou reformuler cette ligne casse le contrôle, il faut alors
mettre l'ancre à jour.

Les tests ne touchent jamais le réseau (`conftest.py` pose l'environnement avant l'import
de l'application et remet à zéro la mémoire des pannes). Leurs noms disent le
comportement attendu, en français. `test_vigie.py::TestAvecLeVraiPipeline` est le modèle
d'un test qui fait tourner un vrai pipeline Pipecat.

## Pièges connus (Pipecat 1.14)

- Le sérialiseur Twilio **raccroche l'appel** (API REST) quand le pipeline s'arrête.
  Pour rendre la ligne sans raccrocher : `bot.serialiseur_twilio` et `garder_la_ligne`.
- Une erreur rendue par une synthèse n'atteint les observateurs que ~3 s plus tard.
- Ne pas arrêter le pipeline depuis un observateur (il s'attendrait lui-même) : passer
  par `taches.lancer`, comme `bot.passer_la_main`.
- L'audio émis avant le démarrage du pipeline est jeté : attendre `on_pipeline_started`.
- Un gestionnaire d'événement remplacé reçoit les arguments de Pipecat, qui changent d'une
  version à l'autre (1.14 ajoute `speculation`) : l'éprouver par `_call_event_handler`.

## Règles permanentes

- **`main` est la production.** `scripts/deploy.sh` vérifie la CI du commit exact, lance
  l'image que la CI a construite depuis ce commit, contrôle la santé, que l'API n'est pas
  joignable hors Caddy, et que la supervision répond ; on ne déploie jamais par un `ssh` +
  `git checkout`, ni par un `docker compose up --build` sur le serveur.
- **Secrets** : dans `.env` seulement. `env.example` ne porte que des noms et des valeurs
  par défaut. Ne jamais afficher la valeur d'un secret (journal, commit, PR, réponse) :
  vérifier une présence, comparer des empreintes.
- **Aucun chiffre inventé** : ce qui est affiché ou écrit dans la documentation se lit
  en base, se mesure, ou se relève chez le fournisseur — avec sa date.
- **Ne jamais affirmer ce qu'on ne sait pas**, dans une page comme dans un compte rendu.
- Le suivi du travail est dans Jira (projet `ASSISTANTE`, anciennes clés `SCRUM-n`) :
  « À faire », « En cours », « En cours de revue », « Terminé ». Les `#nn` du code
  renvoient aux anciennes issues GitHub.

## Quels documents croire

| À jour | Sujet |
|---|---|
| `README.md`, `ARCHITECTURE.md` | le produit ; les choix techniques et leurs raisons |
| `CHANGELOG.md` | ce qui a été livré, et pourquoi |
| `docs/DECISIONS.md` | ce que Helmi a décidé, ce qui attend sa réponse, ce qui attend un ticket |
| `docs/RECETTE.md` | ce qui se vérifie à la main, par fonction |
| `docs/DEPLOY.md`, `docs/TWILIO_SETUP.md`, `docs/SUPERVISION.md`, `docs/RGPD.md` | exploitation |
| `docs/VOXTRAL.md`, `docs/TARIFS.md` | voix Mistral, grille tarifaire |

Historiques, à ne pas suivre : `ROADMAP.md` (état du 19/09/2026), `docs/PASSATION.md`
(août 2026), `docs/VOICE_STACK.md` (étude de juillet 2026), `docs/MODAL.md` (la voix Moshi,
archivée), `docs/GITHUB_SETUP.md`.
