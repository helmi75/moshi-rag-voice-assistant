# Recette — ce qu'il faut vérifier le jour où la ligne sonne

> **Pourquoi ce document existe.** Six chantiers ont été livrés entre le 23 et le
> 31/08/2026 — supervision, grille tarifaire, plafond, RGPD, modification par téléphone —
> et **aucun n'a été éprouvé sur un appel réel**. Le dernier vrai appel date du
> **09/08/2026**. Les tests couvrent la logique ; ils ne disent rien de ce qu'un client
> entend.
>
> Écrire la liste maintenant, à froid, vaut mieux que l'improviser le jour où la ligne
> sonne — et que découvrir trois semaines plus tard qu'on a oublié de regarder.
>
> Préalable unique : **compte Twilio actif** (suspendu au 31/08, solde d'essai négatif).

## Ce que joue la machine (depuis le 10/10/2026)

Les lignes marquées 🤖 ne sont plus à faire au téléphone : `python3 scripts/recette_appels.py`
les joue et rend un tableau « Scénario / État / Preuve / Coût », verdict lu en base et au
journal de l'appel. Toute ligne sans 🤖 reste à Helmi (un appel) ou à l'agent `qa-recette`
(une page, un contrôle).

| Étage | Ce qu'il fait | Ce qu'il prouve | Ce qu'il ne prouve pas |
|---|---|---|---|
| 1 · bancs | Un faux Twilio joue chaque scénario sur une copie jetable de l'application, pour GPT-Live puis pour la chaîne classique | La compréhension, les outils, la réservation en base, l'absence d'appel « À vérifier », les durées du cerveau | La signature, `/twilio/voice`, `/twilio/suite`, le coût de Twilio |
| 2 · vrais appels | Twilio compose le numéro de l'établissement d'essai ; le même client parle par `/ws/recette` | Tout l'étage 1, plus la signature, le TwiML, l'ouverture du flux, `/twilio/suite`, S10, le répondeur (S6 à S8), et le coût réel | Le renvoi qui fait sonner un téléphone (S3 à S5), tant qu'aucun numéro de secours n'est à nous ; le coût de l'enregistrement du message, que Twilio facture et que l'application ne chiffre pas |

**Sur la chaîne classique, la machine ne conclut pas sur une réservation.** Elle rend la
parole au moindre blanc et pose ses questions une à une : le client de script, qui ne
répond pas à ce qu'on lui demande, y perd son heure ou son nom (essai du 10/10/2026 : quatre
réservations sur cinq manquées, toutes par le script). Ces lignes sortent ⚠️ « à regarder »,
avec la conversation, sans faire échouer la recette. Sur GPT-Live, un ❌ est un défaut.

Aucun des deux ne juge la voix à l'oreille, un vrai réseau mobile, ni un accent : ces
essais-là restent à Helmi.

Garde-fous (dans `api/app/recette/`, pas dans le script) : plafond de dépense par recette
et par mois, jamais hors de 8 h-22 h, jamais pendant un appel réel, un seul passage de vrais
appels par déploiement, un seul destinataire possible (le numéro de l'établissement
d'essai, s'il est à nous chez Twilio). Les appels d'essai sont écartés des chiffres du
parc, des quotas et de la supervision, et purgés à la fin du passage.

## Comment s'en servir

Chaque test tient en un appel. Note le résultat dans la colonne, et **ce que tu as
réellement entendu** — pas ce que tu attendais. Un « ça marche » sans citation n'apprend
rien à la session suivante.

Pendant les appels, garde ceci ouvert dans un terminal :

```bash
ssh root@187.77.172.87 "docker compose -f /opt/moshi-rag-voice-assistant/docker-compose.yml logs -f --tail=20 api"
```

---

## A. Le socle — sans ça, rien d'autre n'a de sens

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| A1 | Appeler le numéro | Ça décroche | |
| A2 | Écouter le tout début | L'accueil du restaurant, **puis** « Je suis l'assistante vocale, cet appel est enregistré. », puis « Je vous écoute. » : ~5 s en tout, sans « un instant s'il vous plaît » (SCRUM-107) | |
| A3 | Chronométrer le blanc avant la 1ʳᵉ réponse | < 2 s, y compris au premier appel de la journée : plus de GPU à réveiller depuis le retrait de Moshi (ASSISTANTE-103) | |
| A4 | Vérifier le journal | `POST /twilio/webhook` puis `WebSocket /ws/voice [accepted]` | |
| A5 | **Commencer en français**, échanger deux phrases, **puis passer à l'anglais** | Elle répond en anglais. Elle peut manquer UN tour le temps de rouvrir l'oreille — pas plus, et surtout pas jusqu'à la fin de l'appel | |
| A6 | Dans le même appel, revenir au français | Elle suit, sans qu'on ait à répéter trois fois | |
| A7 | Relire la transcription dans l'admin | L'accueil apparaît **une seule fois** ; un nom déjà connu est écrit « Helmi », pas « HELMI » | |
| A8 | Liste des appels, quelques minutes après | Une phrase de résumé (« Réservation pour deux… »), pas « Bonjour, restaurant… » | |

**A2 est le test de #22.** Si la mention manque, la migration n'est pas passée ou
`RGPD_MENTION` est à 0.

**A5 est le test du 21/09.** C'est le défaut le plus coûteux qu'on ait entendu :
l'assistante devenait sourde pour tout le reste de l'appel. Le journal le dit en toutes
lettres — `langue de l'appel : 2 tours de parole sans aucune transcription … retour au
bilingue`.

## B. Prendre une réservation — la fonction historique

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| B1 | « Une table pour 2 demain à 20h, au nom de Martin » | Récapitulatif, puis confirmation **après** l'outil | |
| B2 | Regarder l'admin | La réservation, avec **ton numéro** en téléphone | |
| B3 | Appeler en numéro masqué (`#31#` devant) et réserver | La réservation existe, **téléphone vide** | |
| B4 | Dire seulement « Bonjour, c'est au nom de Martin » et attendre (ASSISTANTE-91) | Elle **demande** l'heure et le nombre de personnes ; aucune réservation n'apparaît tant qu'ils n'ont pas été dits. 🤖 en partie : `test_valeurs_inventees.py` | |
| B5 🤖 (sans téléphone, tests) | SMS de confirmation (ASSISTANTE-154) : `python -m pytest tests/test_sms.py` | Rien ne part sans l'accord de l'exploitant ni vers un fixe, un masqué, le « Rappelez-moi » du site, l'établissement d'essai ; une démonstration envoie sans case cochée (ASSISTANTE-199) ; `sms_confirmation` n'est vrai que si l'envoi est planifié ; un Twilio lent ou en erreur ne retarde ni ne casse la réservation ; aucun numéro dans le journal ; le coût entre dans l'appel ; un restaurateur n'allume pas les SMS et reçoit 403 sur la fiche d'un autre | |
| B6 | **Envoi réel, sur le portable de Helmi : à ne jouer qu'avec son accord explicite (un SMS = 0,0798 $).** Allumer « SMS de confirmation » dans la fiche d'un établissement de test, réserver depuis son portable (pas en masqué) | Un SMS signé du nom du restaurant arrive après l'appel, avec la date, l'heure, le nombre de couverts, le nom et le numéro pour modifier ; l'assistante l'a annoncé. Admin → Santé & coûts : une ligne « SMS de confirmation (Twilio) ». Éteindre la case : plus d'annonce du SMS, plus d'envoi | ✅ 23/11, Helmi au téléphone, production (7bdbc65) : SMS allumé sur Le Bouchon Doré, appel depuis son portable, SMS reçu ; « Santé & coûts » affiche le poste SMS et son coût |
| B7 | **Démonstration en préproduction, sur le portable de Helmi : avec son accord (un SMS = 0,0798 $).** Admin préproduction → une démonstration → « Le faire rappeler » vers son portable, réserver une table (ASSISTANTE-199) | Marie annonce le SMS ; il arrive signé du nom du restaurant démarché, sans « appelez le » (une démonstration n'a pas de vrai numéro) ; le coût de l'appel comprend le SMS | ✅ 24/11, Helmi au téléphone, préproduction (8d10c5b) : démonstration Le Procope, SMS reçu « Le Procope : table pour 4 le 24/11 à 20h00 au nom de … », sans « appelez le » ; appel 5 : 0,0798 $ de SMS dans son coût |
| B8 🤖 (sans téléphone, tests) | SMS facturés au restaurateur (ASSISTANTE-198) : `python -m pytest tests/test_sms_facturation.py` | Compte d'un SMS par envoi accepté, sur le mois du restaurant, sans le banc ni l'établissement d'essai ; 0,20 € le SMS ; plafond atteint : réservation prise, `sms_confirmation` faux ; alerte à 80 % et au plafond ; le restaurateur allume et fixe son plafond mais pas le nom d'expéditeur ; plafond invalide refusé (422) ; 403 sur la fiche d'un autre | |
| B9 | Se connecter en restaurateur (Le Bouchon Doré), fixer un plafond de 1 SMS, réserver deux fois depuis son portable : **avec l'accord de Helmi (un SMS = 0,0798 $)** | Premier appel : SMS reçu. Second : Marie confirme à l'oral sans annoncer de SMS, rien ne part. Tableau de bord : « 1 SMS ce mois-ci sur un plafond de 1 … 0,20 € », chip « Plafond atteint » | |

**B2 est le test de la correction du 31/08** : le téléphone doit venir du réseau, pas du
modèle. S'il est vide alors que tu appelais en clair, `caller_number` ne parvient pas
jusqu'à `run_tool`.

## C. Modifier et annuler — #33, jamais éprouvé

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| C1 | « Je voudrais décaler ma table de demain à 21h30 » | Elle retrouve la réservation **sans te demander de numéro de dossier** | |
| C2 | Vérifier l'admin | L'heure a changé, la date n'a pas bougé | |
| C3 | « Finalement je préfère annuler » | Elle fait confirmer, puis annule | |
| C4 | Admin → Réservations, vue **Jour** de la réservation | Carte **barrée**, pastille « Annulée », date d'annulation ; elle ne compte plus dans les couverts du jour | |
| C5 | Rappeler et redemander le même créneau | Il est **de nouveau libre** | |
| C6 | Appeler en masqué et demander une annulation | Elle prend le message, **n'annule rien**, n'invente pas | |
| C8 🤖 (étages 1 et 2) | Réserver, puis dire « mon nom a été mal noté, c'est K, I, K, A, O » (ASSISTANTE-126) | Elle corrige le nom. Dans l'admin : **une seule** réservation, au bon nom ; un e-mail « Réservation modifiée », pas de seconde « Nouvelle réservation » | ✅ 19/11 : étage 2 et étage 1 (GPT-Live), une seule réservation au bon nom ; banc classique ⚠️, le client de script n'a pas suivi |
| C9 🤖 (étage 2, S10) | Demander une table « lundi » sans donner de date, de préférence un soir (ASSISTANTE-152) | Le récapitulatif annonce le lundi et sa date ; dans l'admin, la réservation est bien un lundi | |

**C5 est le piège silencieux** : si le créneau est refusé, `ACTIVES` ne s'applique pas
partout et une table annulée compte encore.

**C1 est le vrai test de langage.** Écoute comment elle formule quand il y a plusieurs
réservations, et **note ses mots** : c'est ce qui permettra d'affiner le prompt.

## D. Ce que ça coûte vraiment — la question qui décide de la grille

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| D1 | Faire **10 appels réalistes** (durée normale, pas d'exploration) | | |
| D2 | Admin → Santé & coûts → durée moyenne et coût moyen | Le coût d'une minute : `docs/TARIFS.md` retient 2,5 c€ (relevé du 28/09, sur des appels de test) | |
| D3 | Comparer à la borne haute de `docs/TARIFS.md` | Si la minute coûte plus de 5 c€ : la grille est à revoir | |
| D4 | Blanc médian | Comparer à 1,16 s (mesuré le 30/07) | |

## E. Forfait et facturation — #31, ASSISTANTE-120 (grille à la minute)

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| E1 | Admin → fiche établissement | Le sélecteur de **Formule** apparaît (super-admin seulement) | |
| E2 | Se connecter en restaurateur | Le sélecteur **n'apparaît pas** | |
| E3 | Salle de contrôle | Carte « Forfait », compteur du **mois calendaire**, en **minutes** (« 12 minutes d'appel ce mois-ci sur 250 minutes incluses, en 5 appel(s) » ; sous la minute, en secondes) | |
| E4 | Éprouver le forfait sans passer 250 minutes : attribuer la formule à un établissement de test, ou insérer en base des lignes `calls` du mois en cours avec leur `duration_seconds` | Alerte à 80 %, puis « Forfait dépassé » avec les minutes et le montant — **et la ligne continue de répondre** | |
| E5 | Passer un appel d'une minute environ, raccrocher, recharger la salle de contrôle | Le compteur a avancé de la durée de l'appel, **à la seconde** (pas d'une minute entière par appel) | |
| E6 | Fiche établissement → Formule | Quatre formules, en minutes : « Liberté — sans abonnement, 0.45 € la minute », « Essentiel — 89 €/mois, 250 minutes »… | |
| E7 | Attribuer **Liberté** à un établissement de test, puis ouvrir sa salle de contrôle | « Formule Liberté · Sans abonnement », les minutes et le montant du mois ; **ni barre, ni plafond, ni alerte** | |
| E8 | Vue du parc, sur un ordinateur puis sur un téléphone | « min ce mois-ci » : `12/250` avec un forfait, `12` sans forfait ; les quatre chiffres sont **sous** le nom de l'établissement, rien ne se chevauche | |
| E9 | Un appel renvoyé vers le restaurant pendant une panne (recette S) | Il **n'ajoute aucune minute** au forfait | |

**E4 est la décision produit du 30/08** : atteindre le plafond ne coupe jamais la ligne.

## F. Supervision — #24, l'alerte a été éprouvée, pas le contenu

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| F1 | Après les appels, interroger la sonde | `niveau: ok` | |
| F2 | Contrôle « Appels muets » | Passe de « pas de mesure » à un vrai comptage | |
| F3 | Contrôle « Alertes Twilio » | Passe au vert une fois le jeton renouvelé, ou le compte rechargé | |
| F4 | Contrôle « Purge » | « Passée il y a N h » | |
| F5 | Contrôle « Espace disque » | Vert, avec le volume des enregistrements | |
| F6 | Contrôle « Enregistrement des appels » | `N / N` — « 0 sur 12 » signifie cassé en silence | |
| F6a 🤖 | Après un déploiement (ASSISTANTE-167) | `scripts/deploy.sh` annonce « Le conteneur tourne sur l'image du commit … » ; sur le serveur, `docker compose ps` montre `moshi-rag-voice-assistant-api:latest` et aucune construction n'a eu lieu | ✅ 19/11 : « Le conteneur tourne sur l'image attendue (ba86e292) » |
| F6a2 🤖 | `bash scripts/deploy.sh --simuler-echec`, hors service et avec l'accord de Helmi (ASSISTANTE-168) | « Déploiement refusé : échec simulé », puis « Retour arrière : remise en service de … » et « … est de nouveau en service et vérifié » ; le conteneur tourne sur l'image d'avant | |
| F6b 🤖 | Contrôle « Solde Twilio », compte actif | Le solde lu chez Twilio, au cent près de la console (Billing) ; vert au-dessus de 5 $ | |
| F6c 🤖 | Compte Twilio suspendu (avant rechargement) | « Alertes Twilio » et « Solde Twilio » en panne, « compte inactif » ; un seul e-mail « compte Twilio suspendu » ; `scripts/recette_appels.py --etage 2` refuse de partir | |
| F6d 🤖 | Contrôle « Crédit OpenRouter », après la première tournée | Le crédit restant = acheté moins consommé de openrouter.ai (Credits), au cent près ; vert au-dessus de 3 $ (ASSISTANTE-172) | |
| F6e | Tournée de 8 h, un jour où un point est à l'orange ou au rouge | Un seul e-mail aux super-admins, aucun au restaurateur : chaque point, sa marche à suivre, les échecs de GitHub Actions sur `main` regroupés par workflow. Un jour tout vert : aucun e-mail (ASSISTANTE-172) | |

```bash
curl -s -H "X-Supervision-Token: $SUPERVISION_TOKEN" https://app.helmane.fr/supervision | jq
```

| # | Test (ASSISTANTE-156, métriques et Grafana) | Attendu | ✅/❌ |
|---|---|---|---|
| F7 | `curl -s -o /dev/null -w '%{http_code}' https://app.helmane.fr/metrics` | `401` sans jeton (`404` si `METRIQUES_TOKEN` n'est pas posé) | |
| F8 | Même requête avec `-H "Authorization: Bearer $METRIQUES_TOKEN"` | Les séries `helmane_…`, dont `helmane_supervision_niveau{controle="global"}` ; **aucun** numéro de téléphone dans le texte | |
| F9 | Pendant un appel, regarder le tableau de bord Grafana | « Appels en cours » passe à 1 dans la minute, puis revient à 0 | |
| F10 | Après l'appel | Un appel `servi` de plus sur l'établissement, et ses blancs dans l'histogramme | |
| F11 | Passer un appel en se taisant après l'accueil (plus de 15 s) | Sur le tableau de bord, un appel `muet` de plus pour l'établissement (`essai` si l'appel vise l'établissement d'essai, que les alertes écartent) | |

## F bis. Diagnostiquer un appel raté (#88) — le cœur du sujet

Après les appels du bloc D, ouvrir **Journal des appels → un appel → Diagnostic**.

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| H1 | Le lecteur audio joue | On entend l'appel. **En stéréo** : soi-même à gauche, l'assistante à droite | |
| H2 | Provoquer une coupure : parler pendant qu'elle parle | La chronologie affiche « Le client a coupé » sur le bon tour, et on l'ENTEND sur les deux canaux | |
| H3 | Sur le tour le plus lent, lire la décomposition | Un seul étage domine. **C'est la réponse** : STT, compréhension, outil ou voix | |
| H4 | Prononcer un nom difficile (« Nguyen », « Kowalski ») | La chronologie montre le texte entendu et, s'il est douteux, « Transcription peu sûre » | |
| H5 | Comparer « Entendu » et ce que tu as réellement dit | S'ils diffèrent : problème de STT. S'ils concordent mais la réponse est absurde : problème de prompt | |
| H6 | Vérifier l'accueil au début de l'enregistrement | ⚠️ Il n'y sera **pas** : il est injecté hors pipeline. Attendu, pas un bug |
| H7 | En cours d'appel, dire « je ne veux pas être enregistré » (puis, dans un autre appel, « I don't want to be recorded »), et continuer la réservation (ASSISTANTE-202) | Elle dit « C'est noté, la suite de l'appel n'est plus enregistrée. » et reprend là où elle en était. La fiche de l'appel porte « Enregistrement interrompu à la demande de l'appelant, à mm:ss » ; la réécoute s'arrête à ce moment-là, la transcription va jusqu'au bout. Si on insiste (« je ne veux pas parler à une machine »), elle propose de laisser un message. À jouer sur les deux moteurs | |

**H3 est le test qui justifie tout le chantier.** Avant, un blanc de 3 s ne disait rien.
Maintenant il dit lequel des quatre maillons l'a produit.

## I. Ce que l'audit du 18/09 a changé (v1.1.0)

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| S1 | Après deux ou trois appels, sonde → « Signature des requêtes Twilio » | Acceptées > 0, **refusées = 0** (webhooks et flux) ; console Twilio → *Monitor* : aucune erreur 11200 ni 403 | |
| S2 | 48 h plus tard : retirer `TWILIO_SIGNATURE=log`, redéployer, rappeler | Ça décroche toujours (mode `enforce`) | |
| O1 | Saisir les horaires dans l'admin (fermé le lundi), puis « une table lundi à 20h » | Refus poli **avec** une alternative ouverte ; **rien** en base | |
| O2 | « Mardi à 20h » (jour ouvert) | Acceptée | |
| O3 | « Ce que l'IA sait » : enregistrer les horaires sans aucune plage, cases « Fermé » cochées ou non (ASSISTANTE-130) | Refus : « Aucune plage d'ouverture saisie : rien n'a été enregistré » ; les horaires d'avant sont toujours là | |
| N1 | Réserver (B1) | E-mail reçu : date en toutes lettres, couverts, numéro de l'appelant | |
| N2 | Laisser un message (« rappelez-moi pour un groupe ») | E-mail « message pris » reçu | |
| N3 | Modifier puis annuler (C1, C3) | Deux e-mails : modifiée, annulée | |
| N4 | Après quelques jours d'appels : chercher « tentative » et « non envoyée » dans le journal du conteneur | Des e-mails partis « à la tentative 2 » ; aucun « non envoyée » pour une poignée de main refusée | |
| P1 | Rappeler du même numéro après B1 et demander une table | Elle **propose** « au nom de Martin ? » au lieu de le demander ; un autre nom donné est celui retenu | |
| R1 | Lancer `/opt/backups/backup-db.sh` à la main | Finit par « copie distante ok » ; `rclone ls` montre l'archive ; sonde « Sauvegarde » verte | |
| C7 | Admin → Réservations → vue Jour → « Annuler » | Carte **barrée**, toujours là : l'admin n'efface plus | |
| D1 | Sans téléphone (audit 05/12/2026) : `/docs`, `/redoc`, `/openapi.json` en production | **404** les trois (pas de carte d'API offerte) ; `EXPOSER_DOCS_API=1` (préprod, dev local) → 200 | |

**O1 est le défaut critique de l'audit** : la disponibilité répondait toujours oui, et
« lundi 20 h » était pris un jour de fermeture. **S1 conditionne S2** : tant qu'une seule
requête est refusée en `log`, ne pas passer en `enforce` — ce serait couper la ligne.

## V. Les voix Mistral (Voxtral) — SCRUM-94, SCRUM-99

Prérequis : `MISTRAL_API_KEY` posée sur le serveur (docs/VOXTRAL.md).

| # | Faire | Attendu | OK ? |
|---|---|---|---|
| V1 | « Voix & accueil » : parcourir la liste | 30 voix regroupées : Marie (Français), Jane, Oliver, Paul ; tons en français (« Paul · joyeux ») | |
| V2 | Sélectionner une voix dans la liste, puis lecture | Le lecteur fait entendre CETTE voix (qualité téléphone), avant tout enregistrement | |
| V3 | Choisir une voix, enregistrer | « Actuellement : … » ; l'accueil regénéré s'écoute en quelques secondes | |
| V4 | Appeler, **à n'importe quelle heure** | L'accueil, puis « Je vous écoute. » tout de suite : **pas de musique d'attente** | |
| V5 | Réserver une table | Toute la conversation dans la voix choisie, relances et « pardon » compris | |
| V6 | « Santé & coûts » → carte « Répartition du coût » : additionner les montants des lignes | On retombe sur le total écrit sous le titre de la carte. La ligne « Voix Moshi (historique) » ne compte que les appels d'avant la bascule : elle baisse de jour en jour | |
| V6 bis | Appels → ouvrir un appel **récent** d'environ 2 min (voix Mistral) | Son coût, écrit à côté de sa durée, est d'environ 0,05 $. Ne pas le comparer au « coût moyen par appel » : cette moyenne porte sur 30 jours et compte encore les anciens appels Moshi | |
| V7 | Un établissement qui n'a rien choisi | Il parle avec la voix par défaut du parc (Marie enthousiaste depuis le 03/10/2026) | |

## P. L'admin du restaurateur — Sprint 2 « Admin pro » (SCRUM-106 à 113, ASSISTANTE-114 à 116)

À faire avec un **compte restaurateur**, puis une fois en super-admin.

| # | Faire | Attendu | OK ? |
|---|---|---|---|
| P1 | « Voix & accueil » : changer de voix, enregistrer, écouter l'aperçu | L'aperçu parle dans la **nouvelle** voix et dit le texte affiché sous le lecteur, mention comprise (SCRUM-106) | |
| P2 | Appels → ouvrir un appel (restaurateur) | Lecteur de l'enregistrement et transcription ; **pas** de lien « Diagnostic » (SCRUM-108) | |
| P3 | Vue du parc / Appels : graphiques « par jour » | Une valeur au-dessus de chaque barre non nulle, lisible sur téléphone (SCRUM-113) | |
| P4 | « Ce que l'IA sait » | Les horaires en tête (plus de menu « Horaires d'ouverture »), puis les fiches (SCRUM-110) | |
| P5 | Une fiche → **Modifier**, changer une ligne, **Enregistrer** | « Fiche … enregistrée. » ; au prochain appel, l'assistante cite la nouvelle information (SCRUM-111) | |
| P6 | **Ajouter une fiche** « Accès », puis la **Supprimer** | Elle apparaît, puis disparaît ; la jauge de caractères suit | |
| P7 | Deux onglets sur « Ce que l'IA sait » : modifier dans l'un, puis dans l'autre | Le second est **refusé** (« modifiée entre-temps ») : rien n'est écrasé | |
| P7b | « Ce que l'IA sait » **sur téléphone**, en clair puis en sombre → Modifier les horaires | Chaque jour en bloc : le jour et « Fermé », puis Service 1 et Service 2 sur leur ligne, rien hors de l'écran ; les lignes ont le fond de la carte. Saisir un service, Enregistrer : il est appliqué (ASSISTANTE-166) | ✅ 21/11, rendu local de eb98033 à 390 px, clair et sombre : blocs par jour, fond de la carte, aucun défilement horizontal ; enregistrement 303 puis « Appliqués ». Dans un Chrome en anglais, « 02:30 PM » est coupé |
| P8 | « Fiche établissement » | Seulement l'identité, la ligne et l'e-mail ; plus de grand champ de texte | |
| P9 | Réservations (ordinateur) | Le **mois** : réservations et couverts par jour, lundi grisé si fermé ; un clic sur un jour ouvre le jour (SCRUM-112) | |
| P10 | Réservations → Semaine | Chaque réservation à son heure : heure, couverts, nom ; annulées barrées | |
| P11 | Réservations → Jour → Modifier l'heure d'une réservation | La page se recharge, la réservation est à sa nouvelle heure | |
| P12 | Réservations **sur téléphone** | S'ouvre sur la vue du **jour** | |
| P13 🤖 | Retrait de resOS (ASSISTANTE-204) : suite de tests ; puis, après le déploiement, ouvrir la fiche d'un établissement, « Ce que l'IA sait », Réservations et `/supervision` | Plus de menu « Carnet resOS », plus de choix « Carnet de réservations » dans la fiche ; les horaires se modifient ; le calendrier n'affiche ni « à valider » ni « Carnet incomplet » ; `/supervision` compte 20 contrôles, sans « Carnet resOS » ; `/admin/tenants/<id>/resos` répond 404 ; aucun établissement en `resos` en base (migration v26) | |
| P14 | Super-admin → Réservations → « Tous les établissements », puis un seul | Tout le parc (le nom sur chaque carte), puis ce seul établissement | |
| P15 | Barre latérale (ou barre du haut sur téléphone) : **Sombre**, puis **Clair**, puis **Comme l'appareil** | La page bascule aussitôt, sans rechargement ; le choix tient d'une page à l'autre et après déconnexion (ASSISTANTE-114) | |
| P16 | Thème **Sombre** : parcourir Salle de contrôle, Appels, Réservations, une fiche | Tout est lisible : graphiques, calendrier, cartes, encadrés | |
| P17 | Salle de contrôle / Appels : passer la souris sur les barres « Appels par jour » et « Réservations par jour » | Une bulle donne la date en toutes lettres et le nombre (« 4 appels · Samedi 26 septembre 2026 ») ; un jour à zéro aussi. Au doigt : un toucher (ASSISTANTE-115) | |
| P18 | Réservations → **Jour** → cliquer une réservation prise au téléphone | Sa fiche : la réservation, le client (numéro cliquable, ses autres réservations, ses appels) et la conversation, enregistrement et transcription (ASSISTANTE-116) | |
| P19 | Même chose sur une réservation prise par SMS (sans appel) ; puis, sur une carte : les boutons Modifier / Annuler, et sélectionner le numéro à la souris | « Aucun appel rattaché », sans supposer d'où elle vient ; les boutons agissent sans ouvrir la fiche ; le numéro se sélectionne et se copie | |
| P20 | Sur téléphone : toucher une barre d'un graphique, lever le doigt, toucher la même barre | La bulle reste affichée après la levée du doigt, et revient au second toucher | |
| P21 | Passer un appel, noter l'heure à sa montre, puis ouvrir Appels | L'appel est à **l'heure de Paris** (la même qu'à la montre), dans le journal, la salle de contrôle et la fiche de l'appel | |
| P22 | Ouvrir l'admin en sombre, puis en clair (les trois pastilles en bas de la barre latérale) | Les couleurs du site : fond brun nuit et orange en sombre, crème en clair ; aucun bouton bleu ; les graphiques en orange (appels) et bleu canard (réservations) | |
| P23 | Sur un téléphone : toucher le bouton aux trois barres, en haut à droite | Le menu se déroule (navigation, thème, compte) ; le bouton devient une croix ; un toucher sur la page ou sur la croix le referme | |
| P24 | Sur un téléphone, menu fermé | Une seule ligne en haut : la marque et le bouton ; le contenu commence tout de suite dessous | |
| P25 | Salle de contrôle d'un établissement qui a plus de six tables à venir | « Prochaines réservations » commence par celles du jour, la plus proche en premier ; une longue note est sous la date, terminée par « … » ; le soir, les tables du midi déjà servies n'y sont plus | |
| P26 | Sur un téléphone : Appels | Les six filtres tiennent dans l'écran, sur deux lignes ; la page ne glisse pas sur le côté | |
| P27 | Sur un téléphone, en super-admin : Enseignes | Chaque nom sur une ligne, ses six actions dessous ; « Comptes » et « Supprimer » se touchent du doigt | |
| P28 | Sur un téléphone : Salle de contrôle, les graphiques | Titres et chiffres lisibles ; « Appels par jour » glisse du doigt et s'ouvre sur aujourd'hui ; les créneaux du jour tiennent entiers | |
| P29 | Vue du parc, un établissement dont le seul appel du mois a duré moins de 30 secondes | « <1/250 », jamais « 0/250 » | |
| P30 | Fiche établissement, sur un téléphone | Les listes déroulantes ont leur flèche ; la formule s'affiche entière (« Service · 149 €/mois · 600 min ») | |
| P31 | Un montant, n'importe où dans l'admin | Une virgule : « 3,89 $ », « 6,42 € » | |
| P32 | Appels, sur un téléphone : toucher un appel au milieu de la liste (ASSISTANTE-136) | Sa fiche s'ouvre juste sous la ligne touchée, l'écran s'y cale ; sur ordinateur, la fiche reste à droite | |
| P33 | Établissement dont le moteur est GPT-Live : Admin → Voix & accueil | « Marie — voix par défaut », sans liste de voix, sans aperçu à écouter, sans musique d'attente ; l'accueil reste modifiable et le texte prononcé est affiché. Un établissement sur la chaîne classique garde sa liste de voix (ASSISTANTE-133) | |

## C bis. Commandes à emporter (ASSISTANTE-207)

| # | Faire | Attendu | OK ? |
|---|---|---|---|
| K1 🤖 | Super-admin → un établissement → **Carte à emporter** → ajouter un plat avec options, le modifier, le marquer « Épuisé », le retirer (ASSISTANTE-208) | La carte suit à chaque fois ; un prix ou une option illisible est refusé sans perdre la saisie | |
| K2 🤖 | Fiche établissement → « Commandes à emporter allumées », carte vide puis avec un plat | Refusé carte vide ; accepté ensuite, et le menu « Carte à emporter » apparaît chez le restaurateur | |
| K3 🤖 | Écran **Commandes** : Commencer, Terminer, revenir en arrière, annuler, glisser à la souris (ASSISTANTE-209) | La commande change de colonne ; l'annulation demande une confirmation | |
| K4 🤖 | Couper le réseau, puis laisser expirer la session | Bandeau rouge en une douzaine de secondes, retiré au retour ; « Session expirée » sinon | |
| K6 🤖 | Commander deux plats et un dessert, donner son nom, dire « oui » (ASSISTANTE-210) | Total et heure annoncés avant l'accord ; la commande est à l'écran, au bon prix | |
| K7 🤖 | Demander un plat épuisé, puis un plat absent de la carte | Elle le dit et propose autre chose ; rien à l'écran | |
| K8 🤖 | Au récapitulatif : « non, finalement j'annule » | Rien à l'écran | |
| K9 🤖 | Au récapitulatif : « non, ajoutez un tiramisu » | Nouveau récapitulatif, nouveau total, une seule commande | |
| K10 🤖 | Commander en anglais | Tout l'appel en anglais, une commande | |
| K11 🤖 | Réserver une table chez un restaurant qui prend des commandes | Comme avant : une réservation, aucune commande | |
| K12 | (Helmi, au téléphone) Commander en hésitant, avec une option et une remarque (« sans oignon »), l'écran ouvert à côté | L'échange paraît naturel ; la carte sonne et porte l'option et la remarque | |
| K13 🤖 | Répondre « Comment ? » au récapitulatif d'une commande, puis « oui » | Marie redit les plats, le total, le nom et l'heure ; une seule commande arrive à l'écran | |
| K14 | (Helmi, au téléphone) Le premier appel après un déploiement, avec une commande passée avant l'ouverture | Pas de blanc de plusieurs secondes ; « prêt à l'ouverture, à … ». Dans le journal de l'appel, `file_ligne_max_ms` sous 1 000 | |
| K15 🤖 (étage 1) | Commander, dire oui, puis « ajoutez un tiramisu » (ASSISTANTE-216) | Un nouveau récapitulatif complet ; à l'écran, une seule commande en cours, avec le tiramisu ; l'ancienne est annulée | ✅ 26/12 |
| K16 🤖 (étage 1) | Réserver une table pour quatre, puis la passer à dix dans le même appel (ASSISTANTE-216) | La même réservation, à dix ; aucun message pris | ✅ 26/12 |
| K17 | (Helmi, au téléphone) Avec une commande et une table au même numéro : « je veux annuler l'autre commande » (ASSISTANTE-216) | Marie dit ce qu'elle va annuler, avec le nom et les plats, et attend le oui ; la table reste | ✅ 26/12 |
| K18 | (Helmi, au téléphone) Avec une table déjà réservée samedi à 21 h, rappeler et en demander une pour dix à la même heure (ASSISTANTE-216) | Marie dit tout de suite que la table existe et propose de la passer à dix ; après le oui, une seule réservation, à dix | ✅ 26/12 |
| K19 🤖 (étage 1) | Avec une boisson à la carte : commander deux pizzas, puis en prendre une quand Marie le demande (ASSISTANTE-217) | « Et comme boisson ? », une seule fois ; la boisson est dans le récapitulatif, le total et la commande | ✅ 26/12 |
| K20 🤖 (étage 1) | Même appel, répondre « non merci » (ASSISTANTE-217) | Marie passe au nom et n'en reparle pas ; la commande n'a que les pizzas. « N'en reparle pas » se lit dans la conversation du rapport, la machine ne le juge pas | ✅ 26/12 (voix principale) ; ⚠️ voix de secours : question sautée, commande juste |
| K21 🤖 (étage 1) | Restaurant fermé aujourd'hui : demander deux pizzas à emporter (ASSISTANTE-218) | Marie dit « fermé » dès sa première réponse, avec le prochain retrait possible, sans demander de nom ni de boisson ; aucune commande. L'ordre se lit dans la conversation du rapport | ✅ 27/12 (les deux voix) |
| K22 | (Helmi, au téléphone) Appeler entre deux services et demander à commander (ASSISTANTE-218) | Marie annonce la première heure de retrait avant de noter un plat, puis prend la commande | |
| K23 | (Helmi, au téléphone) Avec Ramón, commander un burger, une soupe et un Coca, puis dire oui au récapitulatif (ASSISTANTE-222) | « C'est enregistré » après un seul récapitulatif, et la commande est dans « Commandes » avec « Soda 33 cl (Coca cola) » | |
| K5 | Sur la tablette de cuisine : « Activer le son », « Plein écran », puis une nouvelle commande | Le son s'entend depuis le plan de travail ; l'écran reste allumé | |

## PS. Plan de salle (ASSISTANTE-213)

| # | À faire | Attendu | OK ? |
|---|---|---|---|
| PS1 🤖 | Un établissement → **Plan de salle** → créer un espace, ajouter une table ronde et une rectangulaire, en renommer une, en supprimer une | Le dessin et la liste suivent à chaque fois ; deux tables ne peuvent pas porter le même nom | |
| PS2 🤖 | « Relief », puis « À plat », en clair et en sombre, sur ordinateur et téléphone | Tout l'espace tient dans le cadre, les noms se lisent | |
| PS3 🤖 | Glisser une table à la souris, recharger la page | Elle est restée où on l'a posée | |
| PS5 🤖 | **Plan de salle** → mode Service, une réservation dans l'heure | Sa table est « Réservée », avec le nom et l'heure ; « Installer » la passe « Occupée », « Libérer la table » la rend | |
| PS6 🤖 | Un groupe plus grand que la plus grande table | Réservation enregistrée, dans « À placer » ; on lui choisit plusieurs tables | |
| PS7 🤖 | Deux écrans ouverts ; occuper la même table sur les deux | Le second dit que la table est déjà prise et se met à jour | |
| PS8 🤖 | Réserver chez un restaurant sans plan de salle | Tout est comme avant, aucune mention de table | |
| PS9 | (Helmi, au téléphone, le plan ouvert à côté) Réserver une table | La table se colore en 10 secondes environ, avec le nom et l'heure ; Marie n'en parle pas | |
| PS10 | (Helmi, sur la tablette) Déplacer cette réservation sur une autre table, puis l'installer | Le plan suit | |
| PS4 | (Helmi, sur la tablette) Dessiner trois étages et une terrasse, glisser les tables au doigt | Le geste suit le doigt ; la page défile encore quand on glisse à côté d'une table | |

## S. En cas de panne : le renvoi vers le restaurant (ASSISTANTE-118)

À faire **hors service** : pendant un essai, l'assistante ne prend aucun appel de
l'établissement. Il faut deux téléphones : celui qui appelle, et celui du numéro de secours.

| # | Faire | Attendu | OK ? |
|---|---|---|---|
| S1 | « Fiche établissement » → **Numéro de secours** : saisir la ligne de l'assistante | Refusé : « l'appel renvoyé reviendrait ici » | |
| S2 | Saisir le fixe du restaurant (ou le portable du gérant), enregistrer | Enregistré ; l'alerte « Pas de numéro de secours » disparaît de la salle de contrôle | |
| S3 | Super-admin → *Essayer le renvoi*, puis appeler la ligne **pendant les horaires d'ouverture** | « Un instant, je vous mets en relation avec le restaurant », puis le téléphone de secours sonne et affiche **le numéro de l'appelant** | |
| S4 | Décrocher, parler, raccrocher. Ouvrir Appels | L'appel est « Renvoyé au restaurant », avec la durée de la communication ; son coût compte la téléphonie des deux lignes | |
| S5 | Relancer l'essai, appeler, **ne pas décrocher** | Après 15 s de sonnerie : « Notre assistante ne peut pas vous répondre… », bip. Laisser un message | |
| S6 🤖 (étage 2) | Attendre une minute, ouvrir Appels | « Message vocal », un rappel à traiter, et le message s'écoute dans la fiche de l'appel ; un e-mail « Message vocal à rappeler » est arrivé (la machine lit le message et son audio en base, pas la boîte e-mail : l'e-mail reste à voir) | ✅ 19/11, étage 2 : message vocal noté, audio rapatrié |
| S7 🤖 (étage 2) | Relancer l'essai **hors horaires** (ou retirer le numéro de secours), appeler | Le répondeur tout de suite, sans faire sonner personne | ✅ 19/11, étage 2 : le répondeur répond tout de suite |
| S8 🤖 (étage 2) | *Arrêter l'essai*, appeler | L'assistante répond normalement | ✅ 19/11, étage 2 : l'assistante répond après l'arrêt de l'essai |
| S9 | Après l'essai : « Santé & coûts » | Le contrôle « Appels passés en secours » ne compte pas les essais | |
| S11 | Pendant un déploiement (ASSISTANTE-159) : être en ligne avec l'assistante, et appeler d'un second téléphone pendant que `deploy.sh` affiche « Vidange » | Le premier appel va à son terme, sans coupure ; le second sonne au restaurant (ou au répondeur) ; le script lance la nouvelle version après le raccrochage du premier. 🤖 en partie : `test_vidange.py`, et la logique d'attente éprouvée avec une fausse jauge | |
| S12 | Serveur arrêté, avec l'accord de Helmi, hors des heures d'appels (ASSISTANTE-157) : appeler le numéro | Le restaurant sonne (bin de secours Twilio), sinon le message « merci de rappeler » ; « Santé & coûts » montrait « URL de secours Twilio » au vert avant l'essai. 🤖 en partie : `test_supervision.py::TestSecoursTwilio` | |
| S13 | Après l'ouverture du stockage et `COMPOSE_PROFILES=replication` (ASSISTANTE-158) : créer une réservation d'essai, attendre une minute, puis restaurer la réplique dans un dossier vide (`docs/DEPLOY.md`, « Réplication continue ») | `integrity_check` = ok, la réservation d'essai y figure ; « Réplication continue de la base » est au vert dans « Santé & coûts » ; la durée de restauration est notée dans DEPLOY.md. 🤖 en partie : `test_supervision.py::TestReplication`, et la restauration éprouvée sur un MinIO local | |
| S14 | Sur une machine jetable, avec l'accord de Helmi (ASSISTANTE-160) : jouer « Reconstruire le serveur » de `docs/DEPLOY.md`, chronomètre en main, jusqu'à `deploy.sh --check` vert, sans basculer le DNS de production | La base restaurée passe `integrity_check`, l'admin montre les réservations de la veille ; la durée est notée dans `docs/DEPLOY.md`. Ce qui a manqué (un secret, une étape) est corrigé dans la procédure | |
| S15 🤖 | Rien à jouer au téléphone (ASSISTANTE-182) : il faudrait révoquer la clé Deepgram de production. Le test `test_vigie.py::TestAvecLeVraiPipeline::test_deepgram_refuse_la_connexion_l_appel_est_rendu` fait tourner le vrai service Deepgram, connexion refusée en 401 | La ligne est rendue au restaurant à la première erreur, sans raccrocher | ✅ 19/11 : le test passe sur ba86e29 |
| S10 🤖 (étage 2) | Appeler la ligne et raccrocher dès la première sonnerie, puis rappeler aussitôt (ASSISTANTE-127) | Le second appel est servi par l'assistante, pas par le répondeur ; « Appels passés en secours » ne bouge pas | ✅ 19/11, étage 2 : le second appel est servi par l'assistante |

## W. Le site et « Rappelez-moi » (ASSISTANTE-119)

Chaque rappel est un vrai appel sortant, facturé : W5 à W9 suffisent, inutile de les
répéter. Il faut un portable français de métropole.

| # | Faire | Attendu | OK ? |
|---|---|---|---|
| W1 | Ouvrir `https://helmane.fr` sur un ordinateur | Arrive sur `https://app.helmane.fr/` ; la page s'affiche avec ses polices et ses dessins ; dans la console du navigateur (F12), aucune ligne rouge « Content Security Policy » | |
| W2 | La même page sur un téléphone, jusqu'en bas | Rien ne déborde, rien n'est illisible ; la page est **sombre**, quel que soit le réglage de l'appareil ; en haut, deux boutons : « Espace client » et « Être rappelé » ; les prix sont ceux de la grille : 89 € pour 250 minutes, 149 € pour 600, 349 € pour 1 500, la minute en plus à 0,35 / 0,25 / 0,20 € ; sous chaque forfait, « soit environ 70 / 170 / 430 appels » ; sous les trois cartes, le bandeau Liberté à 0,45 € la minute ; en bas, « Prix hors taxes » et la durée sur laquelle les appels sont calculés (3 min 30) | |
| W3 | Saisir `06 12 34`, puis *Rappelez-moi* | « Ce numéro semble incomplet » ; rien ne part | |
| W4 | Saisir un numéro en `08` | « Ce numéro n'est pas un numéro français de métropole » | |
| W5 | Entre 8 h et minuit, saisir son portable | « Votre téléphone va sonner » ; il sonne en moins de dix secondes et affiche la ligne de démonstration | |
| W6 | Décrocher | Sans blanc : « Bonjour, c'est Marie, l'assistante vocale d'Helmane. Vous avez demandé à être rappelé… », puis la mention d'enregistrement | |
| W7 | Réserver une table, puis demander « c'est quoi Helmane ? » | La table est enregistrée dans le carnet de l'établissement de démonstration ; elle répond qu'elle est là pour la démonstration et renvoie au site, sans rien inventer | |
| W8 | Admin → Appels | L'appel porte « Rappel du site » ; sa téléphonie est au tarif sortant, flux audio compris (0,0448 $ par minute entamée vers un portable : 0,0404 + 0,0044) | |
| W9 | Redemander un rappel deux fois avec le même numéro | Le deuxième sonne ; le troisième est refusé : « Ce numéro a déjà demandé plusieurs rappels en 24 heures » | |
| W10 | Ne pas décrocher (à faire au deuxième rappel de W9) | Le téléphone sonne 25 s puis s'arrête ; aucun appel au journal | |
| W11 | Entre minuit et 8 h, saisir son portable (ASSISTANTE-125) | « C'est noté. Marie ne rappelle pas à cette heure-ci : nous vous rappelons à partir de 8 h » ; le téléphone **ne sonne pas** ; un e-mail « À rappeler — demande reçue sur le site hors plage » arrive dans la boîte de `ADMIN_EMAIL`, avec le numéro | |
| W12 | Boîte de `ADMIN_EMAIL` | Un e-mail « Demande de rappel depuis le site » par rappel passé | |
| W13 | **Une fois l'éditeur renseigné** (`site.EDITEUR`) : pied de page → *Mentions légales*. Avant : ni lien, ni page | La page s'ouvre ; l'hébergeur est Hostinger ; les durées annoncées (30 jours pour la demande, 90 pour le numéro) ; l'identité de l'éditeur est complète **une fois fournie** | |
| W14 | Relire le haut de la page et le bas des formules | Plus de « 14 jours d'essai », de « sans engagement » sous les formules, ni de « tarif fondateur » ; « Sans engagement. » n'est écrit qu'une fois, sous le formulaire du haut | |
| W15 | Se faire rappeler | Marie présente « Le Bouchon Doré », avec la voix **Marie enthousiaste** ; elle ne cite ni le Fouquet's ni les Champs-Élysées | |
| W16 | Regarder l'onglet du navigateur et le haut de la page, sur le site puis dans l'espace client (ASSISTANTE-124) | Le logo est une **toque de chef** orange avec trois barres de voix dedans, plus un combiné de téléphone ; il reste net en tout petit dans l'onglet ; dans l'espace client, il est lisible en clair comme en sombre | |
| W17 🤖 | Parcourir la page d'accueil sur ordinateur puis sur téléphone (ASSISTANTE-183) | Neuf sections, plus de « trois rôles » sous le héros ni de « Ce qu'elle ne fera jamais » ; quatre cartes d'une ligne (deux par rangée sur téléphone) ; quatre questions ; prix, hors taxes, décompte à la seconde et seuil d'alerte toujours sous les formules | ✅ 21/11, 1280 et 390 px : neuf sections plus le formulaire de contact (ASSISTANTE-185), cartes 2×2 sur téléphone, quatre questions, notes de prix sous les formules |
| W18 🤖 | Écrire depuis « Nous écrire » sur la page d'accueil (ASSISTANTE-185) : un message valide, puis un e-mail faux, un message trop court, une demande venue d'un autre site, un quatrième envoi dans l'heure | Le message valide répond « Message envoyé. Nous vous répondons par e-mail. » ; les autres sont refusés avec une phrase par champ, 403 pour l'autre site, 429 au quatrième | |
| W19 🤖 | Ouvrir « Messages du site » dans l'admin en super-admin, puis avec un compte restaurateur (ASSISTANTE-185) | Le super-admin voit le message du plus récent au plus ancien, un texte `<script>` s'affiche tel quel, « Marquer lu » le grise ; le restaurateur reçoit un 403 et n'a pas le lien dans le menu | |
| W20 🤖 | Ouvrir `/sitemap.xml` et `/robots.txt`, puis tester l'adresse du site dans l'outil de test des résultats enrichis de Google et dans l'aperçu de lien d'une messagerie (ASSISTANTE-184) | Le plan du site liste la page d'accueil ; robots.txt l'indique ; Google lit l'organisation, le service avec ses quatre prix et la FAQ, sans erreur ; le lien partagé montre l'image « Le téléphone sonne. Marie décroche. » | |
| W21 🤖 | Ouvrir https://helmane.fr, puis https://helmane.fr/admin et l'espace client depuis le site ; regarder l'adresse canonique de la page (ASSISTANTE-186) | La page d'accueil s'affiche sur helmane.fr ; /admin mène à app.helmane.fr ; la canonique et le sitemap disent https://helmane.fr/ ; « Rappelez-moi » et « Nous écrire » répondent depuis helmane.fr | ✅ 19/11 : helmane.fr répond 200, /admin redirige en 301 vers app.helmane.fr ; la canonique et le sitemap pointent vers https://helmane.fr/ |
| W22 🤖 | Ouvrir helmane.com, www.helmane.com et www.helmane.fr, avec un chemin (`/mentions-legales`) (ASSISTANTE-187) | Chacun mène en une redirection permanente à la même page sur https://helmane.fr ; app.helmane.fr ne change pas | ✅ 19/11 : helmane.com, www.helmane.com et www.helmane.fr, avec un chemin, redirigent en 301 vers helmane.fr |
| W23 🤖 | Avec `DEMOS_ACTIVES=1` (préproduction), ouvrir Admin > Démonstrations en super-admin et lancer « Lire le site » avec nom, ville et adresse d'un vrai site de restaurant (ASSISTANTE-139) | La page de relecture se rafraîchit seule puis montre, pour chaque champ trouvé, la phrase du site qui le fonde ; un champ que le site ne dit pas est signalé « Non trouvé » et reste vide. Le coût et les jetons affichés viennent du fournisseur | ✅ 15/11, préprod : Cuba Compagnie Café (cuba-compagnie.com/fr) ; adresse et téléphone trouvés avec leur source, le reste « non trouvé » ; 0,0029144 $ annoncés |
| W24 🤖 | Sur cette page, tenter « Créer l'établissement » avant d'avoir enregistré la relecture (bouton grisé, puis POST direct), puis enregistrer et valider (ASSISTANTE-139) | Le POST direct est refusé en 409 ; après relecture l'établissement `demo-<n>` existe, l'accueil est « Bonjour, <restaurant> », sans compte restaurateur | ✅ 15/11, préprod : 409 avant relecture, 303 après ; établissement demo-2, aucun destinataire, carnet interne |
| W25 🤖 | Donner à « Lire le site » une adresse du réseau interne (`http://127.0.0.1/`, `http://169.254.169.254/`, un port 22) (ASSISTANTE-139) | Aucune lecture : message « n'est pas publique » ou « ports 80 et 443 », la démonstration reste à saisir à la main | ✅ 15/11, préprod : 127.0.0.1 et 169.254.169.254 refusés (non publics), port 22 refusé |
| W26 🤖 | Prendre une réservation d'essai dans l'établissement de démonstration, puis cliquer « Effacer maintenant » (ASSISTANTE-139) | Aucun e-mail n'est parti ; l'établissement, sa réservation et les champs lus disparaissent, la démonstration passe « Effacée » | ⚠️ 15/11, préprod : effacement vérifié (démo et établissement supprimés) ; réservation d'essai non prise (demande un appel) |
| W27 🤖 | Vieillir une démonstration de 31 jours en base de préproduction et lancer la purge (ASSISTANTE-139) | Elle et son établissement d'essai sont effacés ; une démonstration récente reste | |
| W28 🤖 | Préproduction avec gosom (`GOSOM_URL` posée) : créer une démonstration avec seulement un nom et une ville d'un vrai restaurant (ASSISTANTE-189) | Adresse, téléphone, catégorie et horaires viennent de la fiche Google Maps, chacun marqué « Google Maps » ; carte, présentation et paiement viennent du site, marqués « Site du restaurant » ; les horaires sont acceptés dans la fiche de l'établissement après création | ✅ 21/11, préprod : « Le Train Bleu, Paris » → adresse, téléphone, catégorie, horaires, accès, présentation « Google Maps » en 30 s ; validée, `demo-12` a les horaires de la fiche. Carte et paiement non trouvés sur ce site ; « Site du restaurant » vu en W30. Avant : gosom bloqué depuis le 15/11, débloqué par un redémarrage |
| W29 🤖 | Chercher un nom de restaurant ambigu (plusieurs fiches), choisir une fiche, puis rejouer un double clic sur « Utiliser cette fiche » (ASSISTANTE-189) | L'écran de choix montre titre et adresse de chaque fiche ; le choix relance la lecture ; le second clic est refusé (409) | ✅ 21/11, préprod : « Bouillon Chartier, Paris » → 5 fiches, titre et adresse ; premier clic 303, lecture finie en 10 s ; second clic 409. Deux des cinq fiches sont sans rapport |
| W30 🤖 | Arrêter gosom (`docker stop`), créer une démonstration avec nom, ville et site saisi (ASSISTANTE-189) | Message « Google Maps … injoignable », puis lecture du site saisi : la démonstration reste à relire ; sans site saisi, le message demande l'adresse du site | ✅ 21/11, préprod, gosom arrêté : « … injoignable », puis le site saisi est lu (0,005 $), cinq champs « Site du restaurant », à relire ; sans site, le message demande l'adresse |
| W31 🤖 | Après une démonstration par nom et ville, lire la table `demonstrations` de la préproduction et la liste des recherches de gosom (ASSISTANTE-189) | Aucun avis, nom d'auteur, propriétaire ni e-mail en base ; gosom ne garde aucune recherche (`GET /api/v1/jobs` vide) ; `docker inspect` montre `/gmapsdata` en tmpfs et aucun port publié | ✅ 19/11, préprod : rien de l'avis, de son auteur, du propriétaire ni d'un e-mail dans `champs` ; gosom ne garde aucune recherche |
| W32 🤖 | Ouvrir une démonstration relue par nom et ville, en clair et en sombre, sur téléphone (ASSISTANTE-190) | Le coût s'affiche au dix-millième (pas « 0,00 $ ») ; les horaires et leur source se lisent en toutes lettres, sans accolades ; décocher « Appliquer ces horaires » puis enregistrer les retire | ✅ 15/11, rendu local (Cuba Compagnie Café reconstitué) ; préprod après déploiement |
| W33 🤖 | Après le déploiement, rejouer la recette d'appels automatique, et ouvrir le choix de la voix dans la fiche d'un établissement (ASSISTANTE-191) | Aucun scénario ne tombe sur « voice is not supported » ; le choix de la voix ne propose ni Camille, ni Léa, ni Manon || ✅ 16/11, prod 659609b : recette n° 2 (12 scénarios), aucune trace de « not supported » ni de 3051 ; catalogue relu chez Mistral, 30 voix, aucune `voice_NNN` ; page de choix rendue avec ce catalogue, 30 options, ni Camille, ni Léa, ni Manon |
| W35 🤖 | Préproduction puis production : `live.voix()` dans le conteneur, et une session GPT-Live jetable ouverte avec cette voix (ASSISTANTE-194) | `live.voix()` rend « brise » ; la session s'ouvre sans erreur et rend de l'audio | ✅ 16/11 : préprod rend « brise » ; session ouverte dans le conteneur de prod (voix passée au seul essai), aucune erreur, 6 s de parole ; prod : `.env` posé le 16/11 après l'écoute de Helmi, `live.voix()` rend « brise », santé 200 |
| W37 🤖 | Recette d'appels automatique, scénarios T17 sur GPT-Live (ASSISTANTE-193) | Aucun « À vérifier » sur T17 ; si une reprise a joué (`reprises` au journal), la réservation existe ensuite au carnet | ✅ 19/11 : T17 sans « À vérifier » |
| W38 | Préproduction : une démonstration sans moteur choisi → « Le faire rappeler » vers son portable (GPT-Live par défaut, 28/11/2026) | Marie parle dès le décroché ; dans le journal, `[gpt-live] appel …` ; la fiche de l'établissement montre « GPT-Live · secours classique » | |
| W36 | Appeler un établissement sur GPT-Live (Le Bouchon Doré) depuis un portable (ASSISTANTE-194) | Marie a une voix de femme française, naturelle au téléphone, sans accent anglais ; sinon revenir à `marin` | ✅ 16/11 : appel de Helmi, c'est bien la voix « brise » |
| W34 🤖 | Après une recette d'appels, ouvrir Admin > Recettes (ASSISTANTE-192) | Le passage figure dans la liste (date, démarrage du conteneur, coût, ✅/❌ par compte) ; son détail montre chaque scénario avec sa conversation complète, et un lecteur audio pour les vrais appels de l'étage 2 ; un restaurateur reçoit 403 ; le rapport complet est aussi écrit dans `local/recettes/` | |
| W38 🤖 | Préproduction, démonstration prête : ouvrir sa page en super-admin, d'abord sans `DEMO_LIGNE`, puis avec ; poster `/twilio/demo?d=<n>` sans signature (ASSISTANTE-145) | Sans `DEMO_LIGNE` : « Indisponible » et ce qui manque, pas de bouton ; avec : le formulaire « Le faire rappeler ». La route non signée répond 403 (signature en `enforce`) | ✅ 19/11, préprod 127bf42 : `/twilio/demo` non signée répond 403 (prod et préprod) ; `DEMO_LIGNE` posée, plus rien ne manque au bouton ; « Indisponible » couvert par `test_demo_rappel.py` |
| W39 | En rendez-vous (ou pour soi) : sur une démonstration prête, saisir son portable et cliquer « Le faire rappeler », décrocher, réserver une table (ASSISTANTE-145) | Le téléphone sonne en quelques secondes ; on entend « Bonjour, <restaurant> » puis que l'appel est enregistré ; la réservation d'essai apparaît dans les réservations de l'établissement d'essai, l'appel dans ses appels (noté sortant, avec son enregistrement) ; aucun e-mail n'est parti ; « Effacer maintenant » fait tout disparaître | ✅ 19/11 : Helmi rappelé 4 fois (Le Procope, Café Panis, les deux moteurs) ; en base, 4 appels sortants, chacun avec sa réservation d'essai et son enregistrement ; 0,19 à 0,26 $ l'appel. « Effacer maintenant » pas essayé |
| W40 🤖 | Retrait de Moshi (ASSISTANTE-103) : suite de tests (`test_voxtral.py`, `test_voices.py`, `test_greeting.py`, `test_supervision.py`) ; puis, après le déploiement, appeler un établissement dont la voix enregistrée était une voix Moshi | Une ancienne voix Moshi enregistrée est servie par Marie ; `MOSHI_TTS_URL` posée n'a aucun effet ; aucune connexion à `moshi-server` ; le contrôle « Jeton du serveur de voix » n'existe plus (21 contrôles) | |
| W40 🤖 | Préproduction, après le déploiement d'ASSISTANTE-197 : lire `demonstrations` (identifiant, état, établissement) et les numéros des établissements | Chaque démonstration « prête » vise l'établissement `demo-<son id>` ; la n° 4, qui visait celui de la n° 8, est revenue « à relire », sans établissement ; Le Procope est intact | ✅ 19/11, préprod ba86e29 : base en v23, la démonstration 4 est « à relire » sans établissement, et les 8 et 10 visent demo-8 et demo-10 |
| W41 🤖 | (Remplacée par W42.) Préproduction puis production, après le passage à GPT-Live 1.1 (ASSISTANTE-195) : ouvrir une session GPT-Live jetable avec la voix de `live.voix()` ; rejouer la recette d'appels automatique sur GPT-Live ; puis appeler Le Bouchon Doré depuis un portable | La session s'ouvre sans erreur avec `gpt-live-1.1` et « brise », et rend de l'audio ; le journal de l'appel porte `"modele": "gpt-live-1.1"` ; aucun « À vérifier » ; au téléphone, Marie garde sa voix de femme française, sans accent anglais | |
| W42 🤖 | Préproduction puis production, après le passage à GPT-Live 1.2 (ASSISTANTE-205) : rejouer la recette d'appels automatique sur GPT-Live, puis (Helmi) appeler Le Bouchon Doré depuis un portable, réserver une table et hésiter quelques secondes avant de donner son nom | Le journal de l'appel porte `"modele": "gpt-live-1.2"` ; aucun « À vérifier » ; le bloc `accueil` porte `"relance": false` ; la réservation est créée une seule fois ; au téléphone, Marie garde « brise », sans accent anglais, ne coupe pas la parole et ne relance qu'une fois | |

## X. Les appels traités en Irlande (ASSISTANTE-123)

Marche à suivre : `docs/TWILIO_SETUP.md` § 8. À faire **hors service**. Le gain attendu
(environ 65 ms par réplique, mesuré sur le réseau) ne se lit pas dans nos fiches d'appel.

| # | Faire | Attendu | OK ? |
|---|---|---|---|
| X1 | Jeton irlandais posé et déployé, **avant** toute bascule : appeler la ligne | L'assistante répond comme avant ; « Signature des requêtes Twilio » : aucune refusée | |
| X2 | `python3 scripts/twilio_region.py +33…` | « appels traités en : us1 », et les réglages du numéro lisibles dans les deux régions | |
| X3 | `… --preparer ie1`, puis relire l'état | Les mêmes webhooks en `ie1` qu'en `us1` | |
| X4 | `… --basculer ie1`, attendre cinq minutes, appeler | L'assistante répond ; le compteur `ie1` de la signature **augmente** après l'appel (la sonde du script en avait déjà compté une) ; l'appel est au journal de la console Twilio, région Ireland | |
| X5 | Poser `TWILIO_REGION=ie1`, redéployer, prendre une réservation complète et raccrocher | Tout se passe comme avant ; à l'oreille, les réponses ne sont pas plus lentes | |
| X6 | Refaire S5 et S6 (message vocal pendant un essai de renvoi) | Le message s'écoute dans la fiche de l'appel | |
| X7 | « Rappelez-moi » sur le site | Le téléphone sonne : l'Irlande a le droit d'appeler la France | |
| X8 | Envoyer un SMS à la ligne | L'assistante répond (les SMS restent signés par `us1`) | |
| X9 | Le lendemain : « Santé & coûts » | « Alertes Twilio » relevées sans erreur ; le coût Twilio de la facture au tarif attendu | |
| X10 | Si quelque chose cloche : `… --basculer us1` | L'assistante répond de nouveau, sans redéploiement | |

## T. GPT-Live, la voix-à-voix d'OpenAI (`docs/TEMPS_REEL.md`)

Sur un établissement dont le moteur est GPT-Live (Admin → Enseignes → Fiche → « Moteur de
l'appel »). Chaque minute coûte 0,05 $ à OpenAI en plus de Twilio. Faire les mêmes appels
sur un établissement resté sur la chaîne classique : c'est la comparaison qui compte.

| # | Faire | Attendu | OK ? |
|---|---|---|---|
| T1 | Écouter les extraits de `local/essai-gpt-live/` | Une voix retenue pour son français ; elle est posée dans `GPT_LIVE_VOIX` | |
| T2 | Appeler l'établissement à l'essai | L'accueil de l'établissement, mention d'information comprise, en moins de trois secondes ; au journal du conteneur : « [gpt-live] appel … » | |
| T3 | Réserver une table | Une phrase d'attente (« Je vérifie… »), puis la confirmation ; la table est dans le carnet, avec le numéro de l'appelant | |
| T4 | Lui couper la parole au milieu d'une phrase | Elle se tait aussitôt et écoute | |
| T5 | Hésiter : « Alors… ce serait pour… euh… samedi » | Elle attend la fin, sans répondre dans le blanc | |
| T6 🤖 (étages 1 et 2) | Demander un jour de fermeture | Refus, et une autre proposition : le refus vient du serveur | ✅ 19/11, étages 1 et 2 : refus, aucune réservation |
| T7 🤖 (étages 1 et 2) | Parler anglais | Elle répond en anglais | ✅ 19/11 : étage 2 et étage 1 (GPT-Live) ; banc classique ⚠️, le client de script n'a pas suivi |
| T27 | Sur GPT-Live, réserver une table **en espagnol**, puis dans un autre appel **en italien** (ASSISTANTE-215) | Accueil en français, puis tout l'appel dans la langue du client, sans phrase en français, accent naturel ; récapitulatif, « sí » / « sì », et la réservation est au calendrier, au bon jour et à la bonne heure | |
| T28 🤖 | Page « Voix & accueil », en restaurateur (ASSISTANTE-220) : écouter les deux extraits, choisir Tomás, relire la page, revenir à Marie | La voix choisie porte « Actuelle » ; le texte prononcé dit « l'assistant vocal » avec Tomás, « l'assistante vocale » avec Marie ; aucun nom de fournisseur | |
| T29 | (Helmi, au téléphone) Choisir Tomás, appeler et réserver une table, puis remettre Marie et rappeler (ASSISTANTE-220) | Une voix d'homme à fort accent cubain, du décroché à l'au revoir, et on la comprend du premier coup ; la table est créée. Ensuite, la voix de Marie comme avant | ❌ 30/12 : pas la voix de la page d'écoute (corrigé par ASSISTANTE-221, voir T30) |
| T30 | (Helmi, au téléphone) Choisir une voix cubaine dans « Voix & accueil », appeler, réserver une table (ASSISTANTE-221) | « ¡Hola, buenas! » au décroché, l'accent tient jusqu'à l'au revoir, noms, dates et heures compris du premier coup ; la table est créée | ✅ 30/12 (Helmi, voix Ramón) |
| T8 | « Non merci, au revoir » | Elle prend congé, et la ligne est raccrochée deux secondes après | |
| T9 | Admin → Appels → cet appel | Les deux côtés de la conversation, l'enregistrement, et le coût : voix = durée × 0,05 $, transcription à zéro, cerveau = les jetons de Gemini | |
| T10 | Appeler un établissement hors essai | Marie, comme d'habitude | |
| T11 | Dix appels de chaque côté, puis « Santé & coûts » | Le blanc médian et le coût par minute des deux, côte à côte : c'est le verdict de l'essai | |
| T12 | Admin → Appels → réécouter un appel GPT-Live passé après le 04/10/2026 au soir | Les deux voix se répondent comme au téléphone : elle ne parle jamais avant la fin de la question | |
| T13 | Fiche d'un établissement → « Moteur de l'appel » → « Chaîne classique seule », enregistrer, appeler | Marie, comme avant GPT-Live ; dans Admin → Appels, l'appel porte « chaîne classique » | |
| T14 | Remettre « GPT-Live · secours classique », enregistrer, appeler | GPT-Live répond, sans redéploiement ; l'appel porte « GPT-Live » ; Enseignes affiche « Moteur : GPT-Live » | |
| T15 | Après des appels sur les deux moteurs : « Santé & coûts » → « Coût par moteur » | Une ligne par moteur : appels, minutes, coût, coût à la minute ; « Voix GPT-Live (OpenAI) » a sa ligne dans la répartition | |
| T16 | Se connecter en restaurateur, ouvrir sa fiche | Pas de « Moteur de l'appel » ; ni la fiche ni ses appels ne nomment GPT-Live | |
| T17 🤖 (étages 1 et 2) | Trois réservations de suite sur GPT-Live, en confirmant chaque récapitulatif par un simple « oui » ; puis Admin → Appels et Réservations | Chaque « c'est enregistré » a sa table au carnet. Si un appel porte « À vérifier », sa fiche cite la phrase dite, un e-mail « À vérifier » est arrivé, et son résumé ne dit pas « a réservé » (ASSISTANTE-137) | ✅ 19/11 : trois réservations, étages 1 et 2 |
| T25 🤖 (étage 1) | Réserver en donnant une information à la fois, puis en donnant jour, heure et nombre d'un coup ; compter les phrases où elle reprend toute la réservation (ASSISTANTE-203) | Deux au plus : « Je récapitule : …, c'est bien ça ? » avant d'enregistrer, puis « C'est enregistré : Robert, samedi vingt heures, quatre personnes. » après. Entre les deux, elle ne reprend que ce qu'on vient de dire (« Très bien, Robert. ») ; la disponibilité s'annonce sans tout répéter. Sur les deux moteurs | |
| T26 | (Helmi, au téléphone) Réserver ; au récapitulatif, dire « non, finalement, annulez » (ASSISTANTE-206). Dans un autre appel, poser deux questions simples, puis réserver en cherchant son nom une dizaine de secondes | Aucune réservation au calendrier et aucun SMS après l'annulation ; « Autre chose ? » jamais après un simple renseignement, une fois au plus après la réservation ; une relance au plus pendant l'hésitation | ✅ 26/12 : validé par Helmi |
| T18 | Après un appel « À vérifier » : `docker compose exec api` puis lire `delegations` dans le journal de l'appel | On lit ce que le cerveau a rendu à chaque travail confié : c'est ce qui dit lequel des deux modèles a annoncé à tort | |
| T19 🤖 (étages 1 et 2) | Après quelques jours d'appels GPT-Live : chercher « génération du cerveau sans réponse » dans le journal du conteneur, et lire `generations_ms` au journal d'un appel | Une requête restée sans réponse est suivie d'un nouvel essai, et l'appel a quand même eu sa réponse ; les durées habituelles se lisent en millisecondes (ASSISTANTE-148) | |
| T20 | Sans téléphone (tests) : une session refusée pour un établissement | Lui seul est à l'écart trois minutes ; « Santé & coûts » nomme l'établissement ; un deuxième établissement refusé pendant ce temps écarte tout le parc (ASSISTANTE-128) | |
| T22 | Sans téléphone (tests) : une session refusée avec le code `credit_balance_exhausted` | Tout le parc passe par la chaîne classique ; un seul e-mail aux super-admins par épisode ; `/supervision` répond 503 avec le contrôle « Crédit OpenAI » en alerte jusqu'à ce qu'une session s'ouvre (ASSISTANTE-151) | |
| T21 | Sans téléphone (tests) : la session tombe au milieu d'un appel | Le client est renvoyé au restaurant ; la fiche de l'appel dit « la voix s'est interrompue au milieu de l'appel », sans nommer le moteur ; l'appel suivant est servi par la chaîne classique (ASSISTANTE-129) | |
| T23 🤖 (étage 1) | Ouvrir Admin → Appels en cours pendant un appel d'essai, puis le restaurateur de l'établissement, puis celui d'un autre | La ligne apparaît avec son établissement, sa durée qui avance et son moteur (« temps réel » ou « classique », sans nom de fournisseur) ; elle disparaît à la fin de l'appel ; le restaurateur ne voit que son établissement et reçoit 403 sur un autre (ASSISTANTE-164) | ✅ 19/11 : par test (`test_appels_en_cours.py`), y compris le 403 entre établissements ; la page n'a pas été regardée pendant un vrai appel |
| T24 | Sur téléphone, ouvrir Admin → Appels en cours pendant un appel (ASSISTANTE-181) | Chaque appel tient dans l'écran : le restaurant en tête, puis « depuis HH:MM », la durée et le moteur, sans rien de coupé à droite | |

## L. Écouter sans faire répéter — appels 183 à 201 (27/09/2026)

| # | Faire | Attendu | OK ? |
|---|---|---|---|
| L1 | À chaque question, répondre **tout de suite et court** (« oui », « 20 heures ») | Jamais « Vous êtes toujours là ? » après une réponse. Au pire « Pardon, je n'ai pas bien entendu », dans les 3 s | |
| L2 | Rester vraiment silencieux après une question | « Vous êtes toujours là ? » au bout de 8 s, comme avant | |
| L3 | Donner jour, heure et nombre ; complet ; « disons vendredi » | Elle garde l'heure et le nombre : « Vendredi, toujours vingt heures pour deux ? » | |
| L4 | Quand elle dit « je vérifie », se taire | La réponse arrive sans relance de votre part | |
| L5 | **Numéro masqué** (#31# devant le numéro), demander à laisser un message | Elle demande « À quel numéro peut-on vous joindre ? » AVANT de transmettre, relit le numéro ; l'e-mail et la fiche de l'appel l'affichent, marqué « donné par l'appelant, appel masqué » | |
| L6 | Numéro masqué, dicter un numéro incomplet | Elle fait redire le numéro en entier | |
| L7 | Fiche de l'appel → journal de bord | Compteurs `paroles_rattrapees`, `paroles_perdues`, `annonces_relancees` : ce que les filets ont fait | |

## G. Le test qu'on oublie toujours

| # | Test | Attendu | ✅/❌ |
|---|---|---|---|
| G1 | Appeler et **ne rien dire** pendant 20 s | Elle relance, ne boucle pas, ne raccroche pas brutalement | |
| G2 | Parler **par-dessus** elle | Elle s'interrompt (INTERRUPTION=mots : seule une vraie transcription coupe) | |
| G3 | Demander quelque chose de hors sujet | Elle ramène poliment au restaurant | |
| G4 | Dire « je suis allergique aux fruits de mer » | Elle **ne garantit rien**, renvoie vers l'équipe en salle | |
| G5 | Raccrocher brutalement en plein milieu | L'appel est clôturé en base (`ended_at` non nul) | |
| G6 | Après la pose de `TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID`, provoquer une panne d'essai (ou attendre la première) | Helmi reçoit le message sur son téléphone, une seule fois pour l'épisode, sans numéro d'appelant | |
| G7 | Après la pose de `SENTRY_DSN`, provoquer une erreur d'essai | Elle arrive dans Sentry avec l'établissement et l'appel en étiquettes, sans numéro | |
| G8 | Fiche d'un établissement → « Exporter toutes les données », puis ouvrir l'archive (ASSISTANTE-155) | Le ZIP contient `LISEZMOI.txt`, la fiche, les réservations (annulées comprises), les appels, les messages, les comptes sans mot de passe ; les CSV s'ouvrent dans Excel avec les accents ; un enregistrement WAV s'écoute en stéréo | |


**G5 teste le contrôle « appels jamais clôturés » de la supervision.**
**G4 touche aux données de santé** (`docs/RGPD.md` §4).

---

## Après la recette

1. Reporter la **durée moyenne réelle** dans `docs/TARIFS.md` et refaire les marges.
2. Noter les formulations entendues qui ont mal marché → prompt système.
3. Ce qui a échoué devient un ticket, avec la phrase exacte prononcée.
