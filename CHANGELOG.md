# Changelog

> **Sur la numérotation.** Les tags `v0.1.0` à `v0.6.0` ont été posés pendant la phase
> d'expérimentation, par deux personnes suivant deux logiques différentes : `v0.1.0`
> (19/07) est ainsi postérieur à `v0.5.0` (17/07), et la release GitHub `v0.2.0` décrit
> un contenu qui n'est pas celui de son tag. Ces tags sont publics, donc **ils ne sont
> pas réécrits** : les déplacer casserait toute référence existante pour un gain
> cosmétique. `v1.0.0` marque la reprise sur une numérotation cohérente.

## Non publiée — Commandes à emporter refusées malgré le oui du client (30/12/2026, ASSISTANTE-222)

### Corrigé
- Un article qui se dit par son choix (« Soda 33 cl », choix « Coca cola ») faisait refuser toute la
  commande : le serveur attendait le mot « soda », la voix disait « un Coca ». Le choix compte
  maintenant comme un nom de l'article ; une cuisson, un supplément ou la boisson d'un menu, non.
- « Sobre la una y veinte », « verso l'una » : l'heure d'une heure de l'après-midi est reconnue.
- Quand le serveur refuse faute d'accord reconnu, l'assistante repose le récapitulatif au lieu de
  dire que la commande n'a pas pu être enregistrée. Même chose pour une table, et quand le modèle
  ne rend rien après ce refus.
- Un plat courant dit en espagnol, en italien ou en anglais (« una sopa de cebolla ») est reconnu.

## Non publiée — Six voix cubaines au choix, plus proches de la page d'écoute (30/12/2026, ASSISTANTE-221)

### Ajouté
- « Voix & accueil » propose Marie et les six voix cubaines de la page d'écoute : Tomás, Ramón,
  Ernesto, Lázaro, Yoel et Osmel. Chaque extrait cubain vient d'une vraie conversation d'essai.

### Corrigé
- Tomás ne ressemblait pas à la page d'écoute : même voix, mais sa description manquait aux
  consignes, et l'accueil commençait en français. La description est rétablie, et une voix cubaine
  ouvre par « ¡Hola, buenas! » puis commence ses phrases par un mot d'espagnol.

### Limites
- L'accent varie d'un appel à l'autre et faiblit sur les phrases de réservation en français.

## Non publiée — Marie ou Tomás : le restaurateur choisit sa voix (30/12/2026, ASSISTANTE-220)

### Ajouté
- Page « Voix & accueil » : chaque restaurateur choisit qui répond à ses clients, Marie (la voix
  habituelle) ou Tomás, un homme à fort accent cubain. Un extrait en qualité téléphone pour chacun ;
  le changement vaut dès le prochain appel. Sans choix, c'est Marie, comme avant.
- Tomás se présente au masculin (« l'assistant vocal »). La page signale un message d'accueil qui
  dit le prénom de l'autre voix.
- Le rappel du site (« Bonjour, c'est Marie ») garde toujours la voix de Marie.

### Limites
- En panne, la voix de secours habituelle prend l'appel, sans accent cubain.

## Non publiée — Fermé : le dire avant de noter la commande (27/12/2026, ASSISTANTE-218)

### Corrigé
- Un jour de fermeture, ou quand il est trop tard, Marie le dit dès que le client parle de
  commander, avec le prochain retrait possible. Avant, elle notait les plats, la boisson et le nom,
  puis annonçait que c'était fermé (appel 343).
- Entre deux services, elle annonce la première heure de retrait avant de noter les plats.

## Non publiée — « Et comme boisson ? » (26/12/2026, ASSISTANTE-217)

### Ajouté
- Commande à emporter : quand la carte a une boisson sans alcool en vente et que le client n'en a
  pas pris, Marie demande « Et comme boisson ? » à la place de « Et avec ça ? ». Une seule fois, et
  pas s'il a déjà dit « c'est tout ». Une boisson se reconnaît à sa catégorie (« Boissons »,
  « Softs », « Jus »…). L'alcool reconnu à son nom (vin, bière, cocktail…) ne
  déclenche pas la question.

## Non publiée — Annuler et changer sans se tromper (26/12/2026, ASSISTANTE-216)

Neuf appels d'essai du 25/12/2026 : une commande, puis une table, annulées à tort.

### Corrigé
- **Aucune annulation sans accord** : le serveur refuse d'annuler une table ou une commande tant
  que le client n'a pas répondu à une question qui la nomme. « Annulez l'autre commande » n'annule
  plus une table. S'il y en a plusieurs, la question doit dire laquelle.
- Deux noms différents sur le même téléphone sont deux commandes, plus un doublon.
- Un client qui a déjà une table à cette heure l'apprend dès la vérification, et Marie lui propose
  de la modifier (de quatre à dix, par exemple) au lieu de prendre un message.
- À la fin d'un service, Marie dit qu'il est trop tard pour préparer, plus que le restaurant est
  fermé ; et on ne lui propose plus une heure que la vérification suivante refuserait.

### Ajouté
- Marie relit une commande en cours (`find_order` : plats, cuissons, prix, heure).
- Changer une commande la remplace d'un coup (`replaces_order`) : si la nouvelle est refusée,
  l'ancienne reste. L'e-mail d'annulation dit par quelle commande elle est remplacée.
- Le motif de chaque refus d'outil est gardé au journal de l'appel (`refus`), et son début, sans
  nom, dans les journaux du conteneur.

## Non publiée — Marie parle aussi espagnol et italien (25/12/2026, ASSISTANTE-215)

### Ajouté
- Un client qui parle espagnol ou italien est servi dans sa langue, comme en anglais, du premier mot
  à l'au revoir. L'accueil reste en français. La voix de secours reste en français et en anglais.
- Le serveur reconnaît les heures, les nombres, les jours et les montants dits dans ces deux langues
  (`langues.py`). Avant, « una mesa para cuatro personas a las ocho » était refusé.
- Une réservation annoncée au client sans être enregistrée est repérée aussi en espagnol et en
  italien (`annonce.py`) ; pas encore en anglais.

Les e-mails au restaurant et le SMS de confirmation restent en français.

## Non publiée — Plan de salle : les réservations sur les tables (24/12/2026, ASSISTANTE-214)

### Ajouté
- **Plan de salle, mode Service** : chaque table est libre, réservée ou occupée (une couleur et un
  mot), avec le nom et l'heure, maintenant ou au jour et à l'heure choisis. L'écran se tient à jour
  toutes les 10 secondes, et prévient s'il ne reçoit plus rien.
- Une réservation reçoit toute seule la plus petite table libre qui convient, pour la durée réglée
  par le restaurant (2 heures au départ). Le restaurateur peut la changer, ou donner plusieurs
  tables à un grand groupe.
- « Installer », « Libérer la table », « Pas venu », et « Occuper sans réservation ».
- Sans table qui convient, la réservation est enregistrée quand même et marquée « à placer ».
- La table s'affiche dans la vue jour du calendrier, la fiche de réservation et l'e-mail au
  restaurant ; elle est dans l'export des données.

Marie ne change pas : mêmes outils, mêmes réponses, aucune table annoncée au client. Un restaurant
qui n'a pas dessiné de table ne voit aucune différence.

## Non publiée — Plan de salle : dessiner ses étages et ses tables (24/12/2026, ASSISTANTE-213)

### Ajouté
- Entrée **« Plan de salle »** dans la barre de gauche : étages, salles et terrasses en onglets,
  tables rondes ou rectangulaires dont les chaises suivent le nombre de places, murs, bar et plantes.
- Vue en relief, ou à plat. Une table se glisse à la souris ou au doigt, et sa position est
  enregistrée aussitôt. Sans 3D, la liste des tables permet les mêmes réglages.
- La 3D est calculée par l'appareil du restaurant (three.js 0.188.0, servi d'ici, chargé sur cette
  page seulement). Le serveur ne tient que des positions.
- Le plan est dans l'export des données, et part avec l'établissement.

## Non publiée — Le premier appel ne se fige plus, le récapitulatif se redit (23/12/2026, ASSISTANTE-211)

### Corrigé
- **Voix figée au premier appel après un démarrage** : 3,4 à 3,8 s sur les appels 306, 310 et 311.
  Le premier travail confié au modèle chargeait des centaines de modules pendant que le son
  passait. Ils se chargent maintenant au démarrage, avant de servir le premier appel.
- Commande à emporter : à « Comment ? », « Vous pouvez répéter ? », « Allô ? » après le récapitulatif, Marie le
  redit en entier. Le serveur n'enregistre rien tant qu'il n'a pas été redit et suivi d'une réponse.

### Modifié
- Commande passée avant l'ouverture, retirée à l'ouverture : « prêt à l'ouverture, à dix-neuf
  heures » au lieu de « prêt vers dix-neuf heures ».
- Recette automatique : scénario K13 (« Comment ? » au récapitulatif).

## Non publiée — Marie prend les commandes à emporter (23/12/2026, ASSISTANTE-210)

### Ajouté
- Sur le même numéro, avec les deux moteurs de voix : Marie prend une commande à emporter,
  annonce le total et l'heure de retrait, et l'enregistre après la réponse du client. Trois
  outils (`check_order`, `create_order`, `cancel_order`), **présents seulement si l'option est
  allumée** : ailleurs, le prompt et les outils n'ont pas changé d'un caractère.
- Le serveur décide : plat absent ou épuisé, option obligatoire manquante, heure trop tôt ou
  hors horaires, commandes suspendues (même en cours d'appel), doublon. Le prix vient de la carte.
- Pas de commande sans un récapitulatif qui porte **les plats, le total et l'heure**, suivi d'une
  réponse. Les nombres dits sont lus en entier (`dits.py`), en français et en anglais.
- Une commande prise ce soir pour après minuit s'affiche tout de suite en cuisine.
- « Commandes à emporter » parmi les filtres des appels.
- Annulation par le client depuis le même numéro, tant que la cuisine n'a pas commencé.
- E-mails « Nouvelle commande » et « Commande annulée », commande affichée dans la fiche d'appel.
- Recette automatique : six scénarios (K6 à K11), à l'étage 1 seulement.

### Mesuré
- 23/12/2026, sur le modèle de production, huit réponses par taille : premier mot à 0,72 s sans
  carte et 0,74 s (1,21 s au pire) avec 150 plats ; 0,0009 $ contre 0,0019 $ par réponse.

### Limites
- Changer seulement une option sans changer le prix (« à point » au lieu de « saignant ») n'exige
  pas un nouveau récapitulatif : le serveur contrôle les plats, le total et l'heure.
- Pas de commande par SMS, ni pour un autre jour : Marie prend un message.

## Non publiée — L'écran des commandes (23/12/2026, ASSISTANTE-209)

### Ajouté
- Page **« Commandes »**, pour une tablette en cuisine : Nouvelles, En préparation, Terminées.
  Un gros bouton fait avancer une commande, on peut aussi la glisser à la souris, revenir en
  arrière ou l'annuler. L'urgence est écrite : « À lancer maintenant », « En retard de 5 min ».
- Son à chaque nouvelle commande, plein écran, écran gardé allumé.
- **Bandeau quand l'écran n'est plus à jour** (connexion perdue ou session expirée) : figé sans
  le dire, il ferait rater des commandes.
- « Suspendre les commandes » pour un coup de feu.
- Deux tablettes à la fois : une commande déjà déplacée ailleurs n'avance pas deux fois.

## Non publiée — La carte à emporter (23/12/2026, ASSISTANTE-208)

Premier de trois lots « Commandes à emporter » (ASSISTANTE-207) : la carte et les réglages.
L'écran de cuisine (209) et la prise de commande au téléphone (210) suivent.

### Ajouté
- Page **« Carte à emporter »** : plats, catégories, prix, options (obligatoires ou en
  supplément), bouton « Épuisé ». Deux plats du même nom sont refusés ; 150 plats au plus.
- Fiche de l'établissement : le super-admin allume les commandes (refusé si la carte est
  vide), le restaurateur règle son délai de préparation. **Éteint partout par défaut.**
- `carte.chiffrer` et `commandes.creer` : le serveur calcule le total depuis la carte et
  refuse un plat inconnu ou épuisé. Une commande passée garde ses prix.
- Migration v27 : `carte_articles`, `carte_options`, `commandes`, `commande_lignes`, et trois
  réglages sur `tenants`. Purge, effacement d'un appelant, export et suppression couverts.

### Corrigé
- Le numéro dicté par un appelant masqué (`messages.numero_rappel`) n'était ni purgé ni effacé
  à la demande.
- Le droit à l'effacement atteint aussi l'appel d'un numéro masqué, par le message ou la
  commande où la personne a dicté son numéro : sa transcription restait en base.

## Non publiée — Aucune table sans l'accord du client, moins de relances (22/12/2026, ASSISTANTE-206)

### Corrigé
- Le serveur refuse `create_reservation` tant qu'un récapitulatif (ce jour, cette heure, ce
  nombre de personnes) n'a pas été dit puis suivi d'une réponse du client (`accord.py`). Appel 305 :
  table créée et SMS parti avant le récapitulatif, client qui annule, et l'assistante qui
  répond « aucune table n'a été réservée ». Après un refus et une nouvelle question, on n'insiste
  pas : un récapitulatif mal reconnu ne fait pas tourner le client en rond. Les deux moteurs
  sont couverts ; le SMS ne l'est pas. Un garde-fou de mutation.

### Modifié
- « Autre chose ? » une seule fois, après une réservation ou un message, jamais après un
  renseignement (2,5 fois par appel relevées en GPT-Live 1.2, sur quatre appels).
- GPT-Live : silence pendant une hésitation, un nom qui se cherche, ou quand l'entourage parle.

## Non publiée — GPT-Live passe en 1.2 (22/12/2026, ASSISTANTE-205)

### Modifié
- Les appels servis par GPT-Live ouvrent leur session avec `gpt-live-1.2` au lieu de
  `gpt-live-1.1`. Même route, même format du téléphone, même prix à la minute (0,05 $), même
  voix « brise ». Choix de Helmi après une écoute à l'aveugle de 11 voix françaises. Le
  journal de chaque appel porte le nouveau nom de modèle. Les scripts d'essai suivent.
- Marie laisse le client répondre : la 1.2 reposait sa question deux ou trois fois pendant un
  silence. Une consigne lui demande de ne relancer qu'une fois par question.

## Non publiée — Documentation d'API fermée par défaut (05/12/2026)

### Sécurité
- Swagger (`/docs`), ReDoc (`/redoc`) et le schéma `/openapi.json` ne sont plus servis par
  défaut : un audit de sécurité de la préproduction (05/12/2026) a montré qu'ils exposaient
  sans authentification la carte complète de l'API — 80 routes, dont la structure
  multi-établissement (`/admin/tenants/{tenant_id}/…`) et les webhooks Twilio. Les routes
  restaient protégées, mais ce plan fait gagner du temps à qui prépare une attaque. Comme
  `/metrics` et `/supervision` : pas de réglage = pas de route. Les rouvrir (dev local,
  préproduction) demande `EXPOSER_DOCS_API=1` (`docker-compose.yml`, `env.example`).

## Non publiée — Retrait de resOS (05/12/2026, ASSISTANTE-204)

### Retiré
- Décision de Helmi : aucun restaurant n'utilise resOS. Vérifié en lecture seule le
  05/12/2026 : aucun établissement en `resos` ni en `resos_demo`, en production (3, tous
  `interne`) comme en préproduction (6, carnet par défaut).
- Le connecteur resOS, le faux resOS de démonstration (`bac_a_sable.py`), son coupe-circuit
  (`sante.py`), la page « Carnet resOS » et ses gabarits, le choix du carnet dans la fiche,
  les horaires lus dans resOS, les demandes « à valider » du calendrier et de la fiche, l'e-mail
  « resOS ne répond pas », le contrôle de supervision « Carnet resOS » (20 contrôles au lieu
  de 21), la variable `RESOS_API_KEYS` (et `RESOS_API_URL`), `docs/RESOS.md`, la ligne
  « Déjà sur resOS ? » du site, et les garde-fous de mutation propres à resOS.

### Modifié
- `connecteurs.pour` rend toujours notre carnet. L'interface `Connecteur` et ses trois
  exceptions restent : c'est le contrat d'un prochain carnet externe, et `run_tool` garde sa
  réponse prudente (« n'annonce rien comme enregistré »).
- Migration v26 : un établissement resté sur `resos` ou `resos_demo` repasse sur `interne`.
  La colonne `booking_provider` reste en base, comme `calls.reservation_externe` pour
  l'historique.
- Deux tests de la feuille de style de l'admin, qui vivaient dans les tests resOS, passent
  dans `test_theme.py` avec leurs garde-fous.

## Non publiée — Moins de récapitulatifs, plus naturels (05/12/2026, ASSISTANTE-203)

### Modifié
- L'assistante collecte nom, jour, heure et nombre sans récapituler entre deux, accuse
  réception en reprenant la seule information reçue (« Très bien, Robert. »), annonce
  une disponibilité sans tout répéter, et fait deux récapitulatifs complets au plus : la
  question avant `create_reservation`, puis la confirmation complète après son retour
  (« C'est enregistré : Robert, samedi vingt heures, quatre personnes. »). Même règle dans
  les consignes de GPT-Live : la voix ne dit « c'est enregistré » qu'au retour du travail
  confié, et le cerveau rend alors la confirmation complète. La correction d'un nom mal
  compris est inchangée.
- Le prompt reste sous son plafond (7 744 caractères) : la règle se paie par des
  formulations resserrées, aucune règle retirée.

### Ajouté
- `scripts/banc_recapitulatifs.py` : un client écrit et le modèle de production, outils
  simulés, compte des récapitulatifs complets par appel, prompt de main contre prompt de la
  branche.

## Non publiée — L'appelant peut refuser l'enregistrement (05/12/2026, ASSISTANTE-202)

### Ajouté
- L'appelant qui dit, en français ou en anglais, qu'il ne veut pas être enregistré est
  entendu : un septième outil, `stop_recording`, passe par `llm.run_tool`, et c'est le
  serveur qui arrête l'écriture de l'audio de cet appel (`enregistrement.refuser`). Le
  tampon du moteur (jusqu'à dix secondes dans Pipecat, un cinquième de seconde dans
  GPT-Live) est écrit d'abord : ce qui a été dit avant le refus est gardé, plus un octet
  après. La transcription et le journal de bord continuent.
- L'assistante dit « C'est noté, la suite de l'appel n'est plus enregistrée. » et reprend
  là où elle en était, seulement si l'arrêt a eu lieu ; s'il insiste, elle propose de
  laisser un message. Les deux moteurs (pipeline et GPT-Live) sont concernés.
- Le journal de l'appel note `refus_appelant` (« mm:ss ») ; la fiche de l'appel dit
  « Enregistrement interrompu à la demande de l'appelant ».
- Quatre garde-fous de mutation ; registre de `docs/RGPD.md` mis à jour.

## Non publiée — GPT-Live passe en 1.1 (03/12/2026, ASSISTANTE-195)

### Modifié
- Les appels servis par GPT-Live ouvrent leur session avec `gpt-live-1.1` au lieu de
  `gpt-live-1`, que OpenAI a déprécié (arrêt le 01/06/2027). Même route, même prix à la
  minute ; la fiche du modèle annonce une transcription plus juste et un accent plus stable.
  Le journal de chaque appel porte le nouveau nom de modèle. Les scripts d'essai suivent.

## Non publiée — Retrait de Moshi (28/11/2026, ASSISTANTE-103)

### Retiré
- Le client `moshi_server_tts.py`, le serveur `deploy/modal_moshi_server.py` (GPU Modal), ses
  scripts d'essai, la musique d'attente (fichier, envoi par établissement dans l'admin), le
  réveil du GPU, le keep-warm, le message pré-rendu « rappelez dans quelques minutes » et le
  catalogue des voix Moshi.
- Le contrôle de supervision « Jeton du serveur de voix » (21 contrôles au lieu de 22).
- Les variables `MOSHI_*`, `MODAL_*`, `HOLD_MUSIC_DIR` et `COST_MODAL_PER_MIN` (`docker-compose.yml`,
  `env.example`) ; la dépendance `msgpack` (`requirements.txt`, `.lock`).

### Modifié
- Une voix enregistrée qui n'est plus au catalogue (ancienne voix Moshi, voix inconnue) est
  servie par la voix par défaut, Marie : résolu à la lecture (`voices.resolve_id`), la base
  n'est pas réécrite. `MOSHI_TTS_URL` posée n'a plus aucun effet.
- **Sans clé Mistral**, il n'y a plus de voix de secours : `build_tts` refuse de monter le
  pipeline, l'appel est rendu au restaurant (renvoi) et la supervision est en panne (« Voix Mistral »,
  « Configuration »). Rien de nouveau n'a été inventé : c'est le chemin de panne existant.
- Les appels d'avant (voix Moshi) gardent leur étiquette, leur coût et leur transcription ;
  « Merci d'avoir patienté, je vous écoute. » reste reconnue comme du décor.
- `docs/MODAL.md` est archivé.

### À faire à la main (pas dans ce lot)
- `modal app stop moshi-server` : c'est ce qui arrête la facture du GPU.

## Non publiée — GPT-Live par défaut (28/11/2026)

### Modifié
- Un établissement sans moteur choisi dans sa fiche, et donc toute démonstration, passe par
  GPT-Live, la chaîne classique en secours. Celui qu'on a mis sur « Chaîne classique seule »
  y reste. Cause : le 25/11, Mistral a refusé la voix de la chaîne classique (HTTP 402,
  compte sans budget) et les rappels de démonstration restaient muets puis raccrochaient.
- `GPT_LIVE_ETABLISSEMENTS` n'est plus lue.

## Non publiée — SMS de confirmation facturés au restaurateur (24/11/2026, ASSISTANTE-198)

### Ajouté
- Le restaurateur allume lui-même les SMS de confirmation dans sa fiche, **0,20 € HT le
  SMS** (`plans.SMS_PRIX_EUR`), le même prix pour toutes les formules, en plus des minutes.
- Un **plafond mensuel facultatif**, fixé par lui : atteint, plus de SMS jusqu'au mois
  suivant, mais la réservation est prise et l'assistante confirme à l'oral. Alerte du parc
  à 80 % et au plafond, comme pour les minutes.
- Son tableau de bord montre les SMS du mois et leur montant (mois du restaurant).
- Migration v25 : `calls.sms_envoyes` (un par SMS accepté par Twilio, quel que soit le
  nombre de segments) et `tenants.sms_plafond`. Les SMS déjà envoyés sont repris au compte.

### Modifié
- Le nom d'expéditeur reste réglé par le super-admin seulement.

## Non publiée — SMS de confirmation pendant les démonstrations (23/11/2026, ASSISTANTE-199)

### Modifié
- Une démonstration personnalisée envoie le SMS de confirmation **sans case cochée** : le
  gérant rappelé en rendez-vous reçoit ce que recevront ses clients, signé du nom de son
  restaurant. Une démonstration n'a pas de vrai numéro : on la joint par le rappel de
  l'admin (`/twilio/demo`, signée). Le « Rappelez-moi » du site (`rappel_du_site`, même si
  `RAPPEL_ETABLISSEMENT` désignait une démonstration) et l'établissement d'essai restent
  sans SMS. Le SMS d'une démonstration n'invite pas à rappeler (elle n'a pas de vrai numéro).

## Non publiée — SMS de confirmation au client après sa réservation (22/11/2026, ASSISTANTE-154)

### Ajouté
- Après une table **confirmée**, le client qui appelle d'un portable français (`+336`/`+337`)
  reçoit un SMS : nombre de couverts, jour, heure, nom, et le numéro de l'établissement pour
  modifier ou annuler. Il est signé du nom du restaurant (expéditeur alphanumérique, 11
  caractères au plus) ; le 05 ne peut pas envoyer de SMS. Texte en GSM-7, 160 caractères au
  plus : un seul segment, 0,0798 $ (API de tarifs Twilio, 22/11/2026, `COST_SMS_PAR_SEGMENT`).
- **Éteint par défaut** : `tenants.sms_actif` vaut 0 (migration v24), rien ne change en
  production tant que le super-admin n'a pas coché « SMS de confirmation au client » dans la
  fiche de l'établissement (avec, au choix, un « Nom d'expéditeur SMS » et l'aperçu du nom qui
  partira). Jamais pour une démonstration, l'établissement d'essai, une demande resOS à valider,
  un fixe, un numéro masqué ou étranger.
- Le coût est noté dans `calls.cout_sms`, compris dans le coût de l'appel ; « Santé & coûts »
  affiche un poste « SMS de confirmation (Twilio) » quand il y en a.

### Modifié
- Le prompt ne promet un SMS que si l'outil répond `sms_confirmation: true` ; sinon la
  confirmation reste orale. L'envoi passe par une tâche de fond : il ne retarde pas l'appel et
  une erreur de Twilio ne fait pas échouer la réservation.
- Pas de SMS pour la modification ni l'annulation (lot suivant). Quatre garde-fous du contrôle
  par mutation (SMS éteint, démonstration, essai, réglage réservé au super-admin).

## Non publiée — Démonstration : effacer une démonstration ne touche plus l'établissement d'une autre (19/11/2026, ASSISTANTE-197)

### Corrigé
- Un établissement supprimé depuis le parc rendait son identifiant au suivant créé, et la
  démonstration qui le visait le gardait : en préproduction, la démonstration n° 4 visait
  l'établissement de la n° 8. « Effacer » l'aurait supprimé avec ses réservations, ses appels et
  ses enregistrements, et la purge RGPD aurait pu emporter un vrai restaurant. Une démonstration
  n'agit plus que sur l'établissement qui porte son numéro `demo-<id>` ; supprimer un
  établissement depuis le parc renvoie sa démonstration « à relire », relecture gardée, et une
  migration fait de même pour celles qui visent déjà un autre établissement.

## Non publiée — Démonstration : le gérant rappelé sur son propre restaurant (18/11/2026, ASSISTANTE-145)

### Ajouté
- En rendez-vous, sur la page d'une démonstration prête (préproduction), « Faire essayer le
  gérant » : Helmi saisit son portable, le téléphone sonne en quelques secondes et l'assistante
  décroche au nom de son restaurant, avec la mention que l'appel est enregistré. Il joue un client
  et réserve ; la réservation d'essai et l'appel (noté sortant, chiffré comme tel) se montrent dans
  l'admin de l'établissement d'essai, puis disparaissent avec la démonstration. Twilio lit la
  nouvelle route signée `/twilio/demo?d=<démonstration>`, qui ne sert qu'un établissement d'essai
  d'une démonstration prête et raccroche pour tout le reste. Plafond : `DEMO_RAPPELS_PAR_JOUR`
  (20 appels sur 24 h). Le numéro présenté est `DEMO_LIGNE` ; sans lui, ni identifiants Twilio,
  la page dit ce qui manque au lieu d'un bouton. Un double clic ne fait pas sonner deux fois
  (20 s entre deux appels d'une même démonstration), et un appel que Twilio refuse ne compte pas
  dans le plafond. Comme le « Rappelez-moi » du site, l'appel est coupé au bout de
  `RAPPEL_DUREE_MAX_SECONDES` (4 minutes par défaut).

## Non publiée — GPT-Live : « c'est enregistré » sans réservation, repris sur-le-champ (16/11/2026, ASSISTANTE-193)

### Corrigé
- La voix GPT-Live disait parfois d'elle-même « C'est enregistré, on vous attend jeudi » après le
  « oui » du récapitulatif, sans avoir confié l'enregistrement : aucune table au carnet, et un
  client qui raccrochait content (recette du 16/11, T17 1 fois sur 3). L'appel était bien marqué
  « À vérifier », mais seulement après coup. Désormais le serveur la reprend dès que sa phrase
  est finie : elle dit « Pardon, un instant, je vérifie que c'est bien noté. », le serveur fait
  enregistrer la table par le cerveau, puis elle dit « Voilà, c'est bien noté. », ou, si rien n'a
  pu s'écrire, propose de rappeler. Ce qu'elle dit est décidé par ce que les outils ont fait. Deux
  reprises au plus par appel, aucune pendant un travail en cours. Le journal les garde (`reprises`).

## Non publiée — GPT-Live : la voix française « brise » (16/11/2026, ASSISTANTE-194)

### Modifié
- Marie peut parler avec `brise`, l'une des deux voix françaises de gpt-live-1 (l'autre, `sillage`,
  est masculine), au lieu de `marin`. C'est un réglage du `.env` (`GPT_LIVE_VOIX`), sans code : il
  vaut pour tous les établissements sur GPT-Live. Essayé le 16/11 dans une session jetable :
  OpenAI l'accepte. Posé en préproduction, puis en production le 16/11 après l'écoute de Helmi.

## Non publiée — Recette automatique : des traces lisibles (15/11/2026, ASSISTANTE-192)

### Ajouté
- **La page Admin > Recettes** (super-admin seulement) garde chaque passage de la recette d'appels
  automatique : le tableau des scénarios, la conversation complète de chacun, vert ou non, et
  l'audio des vrais appels de l'étage 2. L'établissement d'essai est purgé après chaque scénario
  (sans quoi le client suivant serait reconnu) : jusqu'ici, il ne restait rien à relire.
- Migration v22 (`recettes`, `recette_scenarios`), module `recettes_archive.py`. Conservé 30 jours
  (`RETENTION_RECETTE_JOURS`), puis effacé avec les fichiers audio (`RECETTE_ARCHIVE_DIR`).
- `scripts/recette_appels.py` écrit aussi le rapport complet, conversations comprises, dans
  `local/recettes/`, et passe le résultat de l'étage 1 par l'entrée standard (`--etage1 -`) : avec
  les conversations complètes, il dépasserait la limite d'un argument de commande (128 Ko).

## Non publiée — Voix : les voix de Voxtral 3 écartées (15/11/2026, ASSISTANTE-191)

### Corrigé
- **Le catalogue ne propose plus de voix muettes.** Depuis Voxtral 3 (20/10), Mistral liste 36
  voix « pvc » (Camille, Léa, Manon…) que notre modèle refuse (HTTP 400, code 3051). Relu chaque
  heure, le catalogue les avait reprises : le client d'essai de la recette d'appels prenait
  Camille et restait muet (19 scénarios rouges sur 22 le 15/11), et l'admin les proposait aux
  restaurateurs. Marie n'était pas touchée (vérifié en production), et aucun établissement
  n'avait choisi une de ces voix.

## Non publiée — Démonstration personnalisée : une relecture lisible (15/11/2026, ASSISTANTE-190)

### Corrigé
- **Le coût d'une lecture ne s'affiche plus « 0,00 $ »** : une lecture coûte quelques dixièmes
  de centime (0,0039 $ relevé à la recette du 15/11 sur Cuba Compagnie Café), affiché désormais
  au dix-millième, et « moins de 0,0001 $ » en deçà.
- **Les horaires structurés s'écrivent en toutes lettres** (« Du lundi au dimanche : 7h00-2h00. »),
  comme l'assistante les dira, au lieu du JSON brut ; leur source Google Maps aussi, jour par
  jour. Une case « Appliquer ces horaires », cochée par défaut, remplace la case de texte qu'il
  fallait vider pour les retirer.

## Non publiée — Démonstration personnalisée, lot 2 : la fiche Google Maps (15/11/2026, ASSISTANTE-189 et 188)

### Ajouté
- **Nom et ville suffisent** (le site devient facultatif). En préproduction, Helmane cherche la
  fiche Google Maps du restaurant avec gosom (service à part, épinglé, sans port ni disque,
  jamais en production) : adresse, téléphone, catégorie, horaires (convertis au format des
  horaires structurés, ou laissés vides s'ils ne le permettent pas), description,
  accessibilité. Plusieurs fiches : un écran de choix. Chaque champ montre sa source
  (« Google Maps » ou « Site du restaurant ») ; un champ de Maps n'est jamais écrasé par le
  site, que le modèle lit toujours (garde de citation inchangée) pour la carte, la
  présentation et le paiement. gosom injoignable : repli sur le site saisi, avec un message.
- **Aucune donnée de personne gardée** : avis, auteurs, propriétaire, e-mails ne sont jamais
  lus (liste blanche de colonnes). La recherche est effacée chez gosom après lecture, même en
  cas d'échec. Trois garde-fous du contrôle par mutation.

### Corrigé
- **Une réponse vide du modèle disait « n'a pas pu lire ce site »** (ASSISTANTE-188) : le
  raisonnement consommait les jetons. Il est borné à 512 jetons, la limite de la réponse
  passe à 3000, et le message dit la cause (réponse coupée, sans JSON) ; jetons et coût
  facturés sont enregistrés même quand la réponse est inexploitable.

## Non publiée — Démonstration personnalisée, premier lot (14/11/2026, ASSISTANTE-139)

### Ajouté
- **Préparer une démonstration au nom du restaurant démarché** (admin, super-admin,
  « Démonstrations »). Helmi donne nom, ville et site web ; Helmane lit ce site (lui seul,
  pas Google), le modèle en extrait adresse, téléphone, cuisine, horaires, carte, paiement,
  accès et présentation, chacune avec la phrase du site qui la fonde. Une information dont la
  citation n'est pas retrouvée mot pour mot dans le texte lu est écartée (« non trouvé »,
  rien n'est inventé). Helmi relit et corrige ; la validation est refusée par le serveur tant
  que la relecture n'a pas été enregistrée ; elle crée un établissement d'essai (« Bonjour,
  <restaurant> »), sans numéro réel ni compte restaurateur. Table `demonstrations`
  (migration v21).
- **La lecture du site refuse tout ce qui n'est pas Internet** : http et https, ports 80 et
  443, chaque adresse résolue doit être publique (ni privée, ni boucle locale, ni
  lien-local), chaque redirection (trois au plus) est revérifiée, page limitée à 2 Mo et au
  type HTML.
- **Aucun essai ne prévient un vrai restaurateur** : un établissement de démonstration n'a
  aucun destinataire d'e-mail et son carnet est toujours le nôtre, même si sa fiche
  désignait resOS.
- **Conservation 30 jours** (`RETENTION_DEMO_JOURS`) puis effacement automatique par la
  purge ; effacement manuel à tout moment (efface l'établissement d'essai et ses données).
- **Interrupteur `DEMOS_ACTIVES`** : vide par défaut, les routes répondent 404 et le lien de
  menu n'existe pas. Pour la préproduction ; jamais en production.

## Non publiée — Les autres noms de la marque mènent au site (14/11/2026, ASSISTANTE-187)

### Modifié
- **helmane.com, www.helmane.com et www.helmane.fr redirigent vers https://helmane.fr.**
  helmane.com menait à l'application, et www.helmane.fr servait une copie du site : une
  seule adresse pour la marque. Nouveau bloc de Caddy, inerte tant que le `.env` ne le pose
  pas.

## Non publiée — Le site sur helmane.fr (10/11/2026, ASSISTANTE-186)

### Modifié
- **Le site vitrine est servi sur helmane.fr** (et www) au lieu d'y rediriger vers
  app.helmane.fr. Google indexait l'adresse de l'application, pas la marque. Le nouveau bloc
  de Caddy ne laisse passer que les pages publiques ; l'admin, Twilio et la supervision
  restent sur app.helmane.fr, et tout autre chemin y est redirigé. `SITE_URL` donne
  l'adresse canonique, le sitemap et robots.txt ; `PUBLIC_URL`, que Twilio signe, ne change
  pas. Inerte tant que le `.env` ne le pose pas (docs/DEPLOY.md, « Le site sur helmane.fr »).

## Non publiée — Référencement naturel du site (06/11/2026, ASSISTANTE-184)

### Ajouté
- **Plan du site** (`/sitemap.xml`), annoncé dans `robots.txt`, et **adresse canonique** de
  la page. Les deux viennent de `PUBLIC_URL`, jamais de l'en-tête Host : sinon, n'importe quel
  domaine pointé sur le serveur pourrait se déclarer la bonne adresse.
- **Image d'aperçu** (1200 × 630, servie par le site) : un lien partagé sur WhatsApp ou
  LinkedIn s'affiche avec « Le téléphone sonne. Marie décroche. ».
- **Données structurées** pour Google : l'entreprise, le service et ses prix hors taxes, tirés
  de `plans.py`, et la FAQ, la même que celle de la page. C'est un bloc de données que le
  navigateur n'exécute pas, et aucune valeur ne peut en fermer la balise.

### Modifié
- **Titre, description et intertitres** portent les mots que tapent les restaurateurs,
  « standard téléphonique » et « restaurant » : la page ne parlait que de Marie, que personne
  ne cherche.
## Non publiée — Formulaire de contact (06/11/2026, ASSISTANTE-185)

### Ajouté
- **Une section « Nous écrire » sur la page d'accueil** (nom, e-mail, téléphone et
  établissement facultatifs, message). Le message est gardé en base (table `contacts`,
  migration v20) et se lit dans l'admin, page « Messages du site » réservée au super-admin,
  avec « Marquer lu » : l'e-mail n'est qu'une alerte (sujet fixe, rien du visiteur dans
  les en-têtes) et son absence ne fait rien perdre. La route `POST /contact` suit celle de
  « Rappelez-moi » : JSON seulement, notre page seulement, corps borné, champ piège.
  Plafonds : 3 messages par adresse et par heure, 50 par jour pour tout le site. Aucune
  adresse IP n'est stockée. Conservation : 365 jours (`RETENTION_CONTACT_JOURS`).

## Non publiée — Une page d'accueil moins bavarde (06/11/2026, ASSISTANTE-183)

### Modifié
- **La page d'accueil passe de 1 382 à 809 mots et de 11 à 9 sections** (mesuré sur le
  rendu, texte visible seulement) : Helmi la trouvait trop verbeuse. Les « trois rôles »
  redisaient les bulles du héros, « Ce qu'elle ne fera jamais » redisait la liste de « Un
  appel » : les deux sections partent, leurs garanties tiennent en trois lignes sous « Un
  appel ». Six cartes deviennent quatre, d'une ligne chacune (deux par rangée sur
  téléphone) ; les deux qui redisaient l'espace client y deviennent des lignes. La FAQ
  garde quatre questions, en une ou deux phrases. Rien ne change aux prix, à la démo de
  conversation, au calcul ni aux formulaires de rappel. La page est plus courte d'un quart
  sur ordinateur et sur téléphone.

## Non publiée — Export de toutes les données d'un établissement (02/11/2026, ASSISTANTE-155)

### Ajouté
- **Bouton « Exporter toutes les données »** sur la fiche établissement : un ZIP avec la
  fiche (JSON), les réservations annulées comprises, les appels avec leur transcription,
  les messages, les comptes (jamais les mots de passe) en CSV pour Excel, et un WAV stéréo
  par appel enregistré. Pour le départ d'un client et la portabilité RGPD. Un restaurateur
  n'exporte que le sien (403 sinon) ; l'export est journalisé (identifiants seulement).
- **L'archive ne montre pas plus que l'admin** : ni le journal technique, ni le détail des
  coûts par poste, ni le moteur ou le fournisseur de la voix. Une cellule qui commence par
  `=`, `@`, ou `+`/`-` suivi d'autre chose qu'un nombre est préfixée d'une apostrophe : un
  nom dicté au téléphone ou par SMS ne devient pas une formule dans Excel.
- **Le disque de la base est protégé** : l'export est refusé (507) si l'archive ferait
  passer l'espace libre sous le plancher de l'enregistreur. Une archive restée orpheline,
  quand le client coupe pendant le téléchargement, est supprimée par l'export suivant au
  bout d'une heure.

## Non publiée — « Appels en cours » lisible sur téléphone (02/11/2026, ASSISTANTE-181)

### Corrigé
- **La colonne « Moteur » sortait de l'écran d'un téléphone** (« classiq », « temps »), sans
  que rien n'indique que le tableau défilait. Sous 640 px, chaque appel devient un bloc : le
  restaurant en tête, puis « depuis HH:MM », la durée et le moteur sur une ligne. Regardé en
  clair et en sombre, à 390 et 1280 px ; l'ordinateur garde son tableau.

## Non publiée — une clé refusée rend la ligne tout de suite (02/11/2026, ASSISTANTE-182)

### Corrigé
- **Une transcription refusée par Deepgram laissait l'appelant parler dans le vide.** Depuis
  Pipecat 1.14, un refus à la connexion (clé révoquée, crédit épuisé) arrive en une seule
  erreur : le service se déclare hors d'usage et n'essaie plus. La vigie attendait une
  seconde erreur qui ne venait jamais, donc l'appel n'était pas renvoyé au restaurant. Une
  erreur après laquelle la transcription ou la voix se dit hors d'usage rend désormais la
  ligne tout de suite. Pas le modèle : Pipecat le dit hors d'usage sur un simple refus
  d'une requête, mais lui redonne le tour suivant ; il attend toujours deux erreurs. Prouvé sur un vrai pipeline
  avec le vrai service Deepgram, dont la connexion est refusée ; un garde-fou du contrôle
  par mutation le tient.

## Non publiée — reconstruire le serveur, procédure écrite (27/10/2026, ASSISTANTE-160)

### Documentation
- **`docs/DEPLOY.md`, « Reconstruire le serveur »** : d'un VPS vide à la ligne qui répond,
  en dix étapes, chacune renvoyant à sa section. La base est restaurée **avant** le premier
  démarrage de l'API : sur un volume vide, elle répondrait sans aucune réservation. On y
  trouve aussi ce qui doit déjà exister hors de la machine (la base, le `.env`, la
  configuration des sauvegardes, les secrets de GitHub), et où régénérer chaque secret.
  Un test exige que chaque variable secrète de `docker-compose.yml` y figure.
- **Jamais jouée, donc ni éprouvée ni chronométrée** : il faut une machine jetable, une
  dépense (ligne S14 de `docs/RECETTE.md`).

## Non publiée — la base se réplique en continu (27/10/2026, ASSISTANTE-158)

### Ajouté
- **Réplication continue de la base** (Litestream 0.3.13, `deploy/litestream.yml`) : le
  journal de la base part chaque seconde vers un stockage objet UE, au lieu d'une seule
  sauvegarde à 4 h sur le serveur lui-même. Service Compose du profil `replication` :
  **éteint tant que Helmi ne pose pas `COMPOSE_PROFILES=replication`**, donc aucun effet en
  production à ce stade. Aucun port publié ; le service lit la base sans jamais l'écrire.
- **Contrôle « Réplication continue de la base »** (le 22ᵉ) : une tâche de fond lit les
  métriques de Litestream chaque minute et compare la position de la réplique à celle du WAL
  local (relevé réel, stockage arrêté : 4 152 octets contre 1,5 Mo). Attention si les
  métriques sont injoignables, la relève vieille, ou la réplique en retard depuis 10 min ;
  jamais en panne. Sans stockage configuré : OK, « Non configurée ».
- Restauration éprouvée sur un MinIO jetable : 800 lignes sur 800, `integrity_check` ok,
  6,4 s (petite base, réseau local). `docs/DEPLOY.md` donne les commandes ; `docs/RGPD.md`
  dit où vivent les copies.

## Non publiée — les erreurs remontent à Sentry (27/10/2026, ASSISTANTE-163)

### Ajouté
- **Sentry, sans donnée personnelle** (`erreurs.py`) : une erreur du flux vocal ou d'une
  tâche de fond arrive avec son établissement et son identifiant d'appel, au lieu d'une
  ligne dans des journaux effacés au redéploiement. Ni numéro, ni corps de requête, ni
  cookie, ni variable locale, ni secret ; un filtre qui échoue jette l'événement.
  Sans `SENTRY_DSN`, rien ne s'initialise et rien ne part. `sentry-sdk` 2.73.0 (et
  `urllib3`) ajoutés au verrou, aucune autre version ne bouge.

## Non publiée — chaque numéro sans URL de secours se voit (27/10/2026, ASSISTANTE-157)

### Ajouté
- **Contrôle « URL de secours Twilio »** (le 21ᵉ) : quand notre serveur ne répond plus, la
  seule chose que Twilio peut encore jouer est l'URL de secours du numéro, et
  `renvoi.py` comme la vigie tournent dans l'application. La relève Twilio, en tâche de
  fond, lit désormais aussi les numéros du compte. Un numéro sans URL de secours, ou avec
  une URL sur notre propre domaine (elle tomberait avec lui), met le contrôle en
  attention ; il est nommé par ses quatre derniers chiffres. Jamais en panne : les appels
  passent, c'est le filet qui manque.
- `docs/TWILIO_SETUP.md` § 6 : ce que vérifie le contrôle, le cas d'un établissement sans
  numéro de secours, la boucle possible, et l'essai serveur arrêté (S12).

## Non publiée — une sonde externe chaque minute : étude (27/10/2026, ASSISTANTE-162)

### Documentation
- **`docs/SUPERVISION.md`, « Sonde externe chaque minute »** : la relève de Grafana Cloud
  prévue pour `/metrics` (ASSISTANTE-156) fait déjà la sonde demandée, de l'extérieur et
  chaque minute (alertes « ne répond plus » et « supervision en panne »). Aucun service de
  plus n'est recommandé. UptimeRobot Solo reste le recours si Grafana Cloud n'est pas monté.
  Tarifs relevés le 27/10/2026. Rien n'est ouvert ni payé.

## Non publiée — Pipecat 1.14, plus aucune faille acceptée (27/10/2026, ASSISTANTE-179)

### Sécurité
- **pipecat-ai 1.5.0 → 1.14.0, Pillow 12.3.0 → 13.0.0, nltk retiré** : `pip-audit` ne trouve
  plus rien, et `.github/pip-audit-exceptions.txt` est vide (38 avis Pillow, celui du runner
  de Pipecat, celui de nltk).

### Corrigé
- **« Une seule réponse par tour »** : Pipecat 1.14 passe un troisième argument
  (`speculation`) au gestionnaire qu'on remplace ; le nôtre n'en prenait que deux — une
  TypeError à chaque fin de tour, journalisée par Pipecat. Corrigé, et éprouvé par la vraie
  distribution d'événements de Pipecat.
- **Une phrase perdue ne rend plus la ligne** : Pipecat 1.14 ajoute sa propre erreur pour
  chaque phrase restée muette ; la vigie la comptait en plus de la nôtre, et un seul
  accroc de la voix aurait renvoyé l'appel au restaurant. Filtré, prouvé sur un vrai
  pipeline. Son erreur « plusieurs phrases muettes de suite » compte toujours.
- **Pas de relance après un tour vide** (`empty_user_turn=None`) : nouveauté de Pipecat
  1.14, active par défaut, qui relance le modèle avec une consigne en anglais ; on garde le
  comportement mesuré jusqu'ici.

## Non publiée — pas de réservation avec un couvert ou une heure inventés (27/10/2026, ASSISTANTE-91)

### Corrigé
- **Le serveur refuse une réservation dont le nombre de personnes ou l'heure n'a été dit par
  personne dans la conversation.** Appel 163 (25/09) : l'appelant n'avait donné que son
  nom, et le modèle a envoyé 1 personne à l'heure qu'il était ; seule l'heure déjà passée
  avait empêché la table. Une valeur dite par l'assistante compte (« vingt heures, ça vous
  va ? » — « oui ») ; pour une personne, « un » ne suffit pas (« un instant ») : il faut
  « seul », « une personne »… Le refus dit au modèle ce qui manque, il le demande.
  Chaîne classique et cerveau de la voix temps réel ; pas l'appel direct d'un outil par la
  voix temps réel, dont la transcription peut arriver après lui. Rien ne change par SMS.
## Non publiée — la page « Appels en cours » (27/10/2026, ASSISTANTE-164)

### Ajouté
- **Admin → Appels en cours** : les appels qui se déroulent, avec leur établissement,
  leur heure de début, leur durée, leur moteur (« temps réel » ou « classique », sans nom de
  fournisseur). Pas encore d'incident par appel (non mesuré, voir `app/en_cours.py`). Jusqu'ici, seul un compteur Prometheus le disait.
  La liste se rafraîchit toute seule toutes les 3 s. Le restaurateur ne voit que son
  établissement (403 sur un autre) ; le super-admin voit tout le parc.
- **`app/en_cours.py`** : registre en mémoire du processus, alimenté par le flux média. Il ne
  garde ni le numéro de l'appelant ni la transcription, et ne lève jamais d'exception.
## Non publiée — un déploiement ne coupe plus les appels en cours (27/10/2026, ASSISTANTE-159)

### Ajouté
- **La vidange** : juste avant le lancement, `scripts/deploy.sh` pose un drapeau dans le
  volume de données ; chaque nouvel appel est alors servi comme pendant une panne (renvoi
  au restaurant, ou répondeur), et le script attend que les appels en cours finissent
  (jusqu'à 10 min, `VIDANGE_ATTENTE`) avant de lancer la nouvelle version, qui efface le
  drapeau en démarrant. Jusqu'ici, un appel en cours faisait refuser le déploiement, et
  « déployer hors service » ne tenait qu'à celui qui lançait le script.
- Ces renvois comptent dans « Appels passés en secours », en attention et jamais en
  panne : sinon la vérification d'après lancement défaisait le déploiement.

## Non publiée — Mistral, sous-traitant de la voix : ce que dit son contrat (27/10/2026, ASSISTANTE-104)

### Documentation
- **`docs/RGPD.md` § 5 bis** : le DPA de Mistral (en vigueur le 27/07/2026, accepté avec les
  conditions de l'API), ce qu'il ne dit pas (le lieu de traitement), et ce qu'il permet :
  **l'entraînement sur nos données tant qu'on ne s'y est pas opposé** dans la console Mistral.
  Trois gestes restent à Helmi, listés au même endroit.
## Non publiée — alertes poussées sur Telegram (27/10/2026, ASSISTANTE-161)

### Ajouté
- **`app/telegram.py`** : l'application écrit à Helmi sur Telegram à la seconde où elle
  constate une panne (l'e-mail du workflow GitHub arrive jusqu'à 15 minutes après). Un
  message par épisode : panne du renvoi (`renvoi.signaler_panne`), appel passé en secours
  (un par établissement et par motif, 30 minutes), contrôle de supervision qui passe en
  panne puis qui revient, crédit OpenAI épuisé, solde Twilio bas ou compte suspendu.
  L'envoi tourne dans un fil daemon et ne lève jamais ; le jeton, qui est dans l'URL de
  l'API, n'est jamais journalisé. Sans `TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID`, rien ne part.
- Les messages portent le nom de l'établissement et le motif, jamais un numéro d'appelant.
## Non publiée — les actions de la CI épinglées par empreinte (27/10/2026, ASSISTANTE-178)

### Sécurité
- **Chaque action des workflows est désignée par l'empreinte de son commit** (version écrite
  à côté), plus par une étiquette que son auteur peut déplacer : le déploiement, qui tient
  une clé du serveur, n'exécute que du code relu. Dependabot propose les montées en PR ;
  `test_workflows.py` refuse une action non épinglée.
- **La CI n'a plus de droits par défaut** (`permissions: {}`) : `tests` lit le dépôt, et
  seul `image` peut publier sur GHCR.

## Non publiée — l'audit des dépendances bloque la CI (27/10/2026, ASSISTANTE-177)

### Sécurité
- **aiohttp 3.14.5, certifi 2026.10.23, multidict 6.9.1 (et yarl 1.25.1)** dans le verrou :
  ils corrigent dix avis relevés par `pip-audit` le 27/10 (dont un contournement de
  `Secure` sur les cookies et un défaut de lecture des requêtes HTTP dans aiohttp).
- **`pip-audit` bloque la CI** : un avis sur une version verrouillée se corrige, ou
  s'accepte par écrit dans `.github/pip-audit-exceptions.txt` (raison, version visée). Trois
  exceptions : nltk (aucun correctif publié), le runner de développement de Pipecat (non
  importé) et Pillow 12.3 (13 est refusé par Pipecat 1.5 ; aucune image dans un appel). Les
  exceptions de Pipecat et de Pillow partiront avec Pipecat 1.14, qui accepte Pillow 13 ; à
  partir de 1.12, Pipecat ne demande plus nltk (ASSISTANTE-179). La 1.6 ne retire que celle
  de Pipecat.

## Non publiée — déployer depuis GitHub, jamais pendant un appel (26/10/2026, ASSISTANTE-176)

### Ajouté
- **Workflow « Déploiement »** : la production depuis GitHub, après approbation de Helmi
  dans l'environnement `production` ; la préproduction à la main ou après chaque CI verte de
  `main`. Mêmes scripts que depuis le poste, un seul déploiement à la fois. **Pas encore
  branché** : clé SSH dédiée et secrets à poser (`docs/DEPLOY.md`, « Depuis GitHub »).
- **`scripts/deploy.sh` refuse de déployer pendant un appel** (jauge des appels en cours
  lue sur le serveur, au début puis juste avant le lancement) : le redémarrage du conteneur
  le couperait. Une mesure impossible refuse aussi ; `DEPLOY_MALGRE_APPEL=1` passe outre.
- **Les journaux du conteneur sont sauvegardés sur le serveur** avant chaque lancement
  (`/opt/journaux`, root seul) : ils s'effaçaient avec le conteneur. Purgés à 14 jours par
  la sauvegarde de chaque nuit.

## Non publiée — des versions numérotées (26/10/2026, ASSISTANTE-175)

### Ajouté
- **Un tag `vX.Y.Z` sur `main` publie une version** : la release GitHub, avec les notes du
  CHANGELOG, et l'image de la CI étiquetée `vX.Y.Z` sur GHCR, sans rien reconstruire.
  `scripts/notes_de_version.py preparer` regroupe d'abord les sections « Non publiée ».
  Poser le tag vaut accord de Helmi (décision du 24/10) ; la production ne se déploie
  toujours que par `scripts/deploy.sh`.

## Non publiée — une préproduction (26/10/2026, ASSISTANTE-174)

### Ajouté
- **Préproduction sur `preprod.helmane.fr`**, sur le même serveur : la même image que la
  production, sa propre base, aucun numéro ni clé de fournisseur, donc aucune dépense
  (décision du 26/10). Une version s'y voit démarrer, migrer sa base et servir ses pages
  avant la production. `scripts/deploy_preprod.sh` la déploie depuis un commit de `main`
  dont la CI est verte, puis la vérifie ; mise en place décrite dans `docs/DEPLOY.md`.

## Non publiée — la tournée dit son heure (26/10/2026, ASSISTANTE-173)

### Corrigé
- **L'e-mail de la tournée dit le jour et l'heure réels.** Le 24/10, faite vers 20 h après
  un déploiement, elle écrivait « La tournée de ce matin ».

### Ajouté
- **Les e-mails des fournisseurs sont lus chaque jour à 8 h 10** par une routine cloud, hors
  de l'application (`docs/SUPERVISION.md`) ; Helmi n'est prévenu que si un fournisseur
  demande une action.

## Non publiée — la tournée quotidienne (24/10/2026, ASSISTANTE-172)

### Ajouté
- **Chaque jour à 8 h, une tournée d'exploitation** (`app/tournee.py`), en lecture seule :
  tous les contrôles de la supervision, le crédit OpenRouter, et les exécutions de GitHub
  Actions en échec sur `main` depuis vingt-quatre heures. Elle n'écrit aux super-admins que
  si un point est à l'orange ou au rouge, une fois par jour. Les alertes par épisode
  existaient ; rien ne repassait sur l'ensemble, et un échec de la CI ou de la sonde ne
  prévenait que la personne qui avait modifié le workflow.
- **Contrôle « Crédit OpenRouter »** : le cerveau de la chaîne classique, et le secours de
  GPT-Live, s'arrête à crédit vide. Le crédit se lit par l'API (vérifié le 24/10 : 6,99 $
  restants). Seuil de 3 $ (`SUPERVISION_CREDIT_OPENROUTER_MIN`), décision du 24/10.
- Pas lisibles par API, vérifié le 24/10 : le solde Mistral et le solde Deepgram (la clé de
  production n'a pas le droit de le lire).

## Non publiée — un second regard sur le code (24/10/2026, ASSISTANTE-171)

### Ajouté
- **ruff lit aussi les règles de Bandit (S) et de bugbear (B)**, et **Semgrep** (1.180.0,
  règles `p/python` et `p/security-audit`) passe sur l'application, les scripts et les
  gabarits Jinja. Les deux bloquent la CI. Le relecteur est de la même famille de modèle
  que le concepteur : ces outils sont l'autre regard.
- `CLAUDE.md` : `/security-review` en plus du relecteur sur les lots sensibles.

### Corrigé ou justifié (le stock du 24/10/2026 : 94 alertes de ruff, 31 de Semgrep)
- 50 alertes B008 : `Depends(...)` en valeur par défaut, l'idiome de FastAPI, déclaré
  dans `ruff.toml`.
- 23 requêtes SQL construites par morceaux : relues une à une, toutes faites de fragments
  du code ou de colonnes d'une liste fermée, valeurs liées par `?`. Justifiées ligne à
  ligne ; une nouvelle requête sera relevée.
- 9 attributs `selected` des gabarits écrits en `{% if %}` plutôt qu'en `{{ }}` hors
  guillemets : même rendu.
- Les empreintes sha1 (cache de l'accueil, version des fichiers statiques et des
  connaissances) se déclarent non cryptographiques : même valeur, donc aucun accueil à
  refaire.
- `raise … from`, `itertools.pairwise`, et une justification pour chaque `except: pass`
  (fermetures au mieux ; l'enregistrement ne doit jamais faire échouer un appel).
- Aucune vraie faille trouvée.

## Non publiée — les outils GitHub dans le dépôt (24/10/2026, ASSISTANTE-170)

### Ajouté
- **`scripts/depot_github.py`** : l'état de la CI d'un commit (`ci`, avec `--attendre`),
  l'ouverture d'une PR (`pr`) et sa fusion (`fusionner`). Ces outils vivaient dans un
  dossier temporaire, effacé plusieurs fois.
- La fusion refuse tant que **toutes** les exécutions du commit de tête ne sont pas
  terminées et vertes, et se fait sur ce commit-là (GitHub refuse si la branche a bougé).
  Le 24/10, la PR 150 avait été fusionnée pendant qu'une exécution tournait encore : un job
  qui en attend un autre n'apparaît qu'une fois lancé, donc l'outil lit aussi les
  exécutions des workflows. Aucune exécution n'est pas un feu vert.

## Non publiée — la mémoire des décisions (24/10/2026, ASSISTANTE-169)

### Ajouté
- `docs/DECISIONS.md` : les décisions de Helmi (datées, avec leur source), les questions qui
  attendent sa réponse, les remarques qui attendent un ticket. Des questions étaient restées
  sans suite et des remarques dix jours sans ticket ; les décisions prises dans ses
  conversations parallèles n'arrivaient pas jusqu'à la session principale.
- `CLAUDE.md` : la session principale le lit au démarrage et le tient à jour à la fin de
  chaque lot ; une conversation parallèle finit par un bloc « À reporter dans DECISIONS.md ».

## Non publiée — retour arrière automatique (24/10/2026, ASSISTANTE-168)

### Ajouté
- **Un déploiement qui échoue se défait seul.** Si, après le lancement, la santé ne répond
  pas, le conteneur ne tourne pas sur l'image demandée, le port 8000 est ouvert, la sonde
  de supervision est muette, ou un contrôle **passe** en panne, `scripts/deploy.sh` remet
  en service le commit et l'image d'avant, les revérifie, et le dit. Une panne déjà
  présente avant le déploiement ne l'annule pas.
- **`scripts/deploy.sh --version <commit>`** remet en service un commit déjà passé par
  `main`, avec les mêmes vérifications.
- **`--simuler-echec`** éprouve le retour arrière sur la vraie production.

### Corrigé
- `scripts/deploy.sh` ne lit plus que les tâches `tests` et `image` de la CI. La sonde de
  supervision rattache ses exécutions au dernier commit de `main` : avec la production en
  panne (Twilio suspendu), elle y laissait une marque rouge qui faisait refuser le
  déploiement pour « CI en échec ».

## Non publiée — l'image de production est construite par la CI (24/10/2026, ASSISTANTE-167)

Premier lot du chantier « livraison » : jusqu'ici, chaque déploiement reconstruisait
l'image sur le serveur (`docker compose up --build`), dans un environnement que la CI
n'avait jamais vu. Ce qui tournait en production n'était pas ce qui avait été testé.

### Changé
- Sur `main`, la CI construit l'image après les tests, vérifie qu'elle démarre et répond
  sur `/health`, et la publie sur GHCR (privé), marquée par l'empreinte du commit.
- `scripts/deploy.sh` télécharge cette image **avant** de toucher au serveur, vérifie sa
  révision, la lance sans rien construire, contrôle que le conteneur qui tourne porte le
  bon commit, et ne garde que les cinq dernières images.

### À faire au déploiement
- Connecter le serveur à GHCR une fois (jeton `read:packages`) : `docs/DEPLOY.md`, « Image ».

## Non publiée — « Ce que l'IA sait » sur téléphone (24/10/2026, ASSISTANTE-166)

### Corrigé
- **La grille des horaires tient dans l'écran d'un téléphone.** À 390 px, la colonne
  « Service 2 » en sortait sans rien qui dise qu'elle défilait. Sous 640 px, chaque jour
  devient un bloc : le jour et sa case « Fermé » (libellée), puis un service par ligne.
- En sombre, les lignes de la grille ne sont plus plus claires que la carte.
- Le texte « même un jour de fermeture » ne se coupe plus en deux lignes.

## Non publiée — le solde Twilio surveillé (24/10/2026, ASSISTANTE-165)

Le 12/10/2026, le solde du compte Twilio s'est épuisé : le compte a été suspendu, et la
ligne n'a plus pris un appel. Rien ne l'a dit, et la supervision envoyait sur une fausse
piste : « jeton renouvelé, à reporter dans le `.env` ». Twilio répondait pourtant en
toutes lettres que le compte n'était plus actif (401, code 20003, relevé le 23/10).

### Ajouté
- **Contrôle « Solde Twilio »** (le 19ᵉ) : le solde, relevé avec les alertes. Attention
  sous 5 $ (`SUPERVISION_SOLDE_TWILIO_MIN`, décision de Helmi du 23/10), panne à zéro ou
  compte suspendu.
- **Un e-mail aux super-admins**, une fois par épisode, quand le solde passe sous le seuil
  ou que le compte est suspendu.
- **La recette automatique ne compose plus** sous le seuil, ni quand le solde est inconnu
  ou relevé il y a plus d'une heure.

### Corrigé
- « Alertes Twilio » nomme un compte suspendu pour ce qu'il est (panne), au lieu d'un
  jeton à renouveler.

## Non publiée — métriques Prometheus pour Grafana (14/10/2026, ASSISTANTE-156)

`/supervision` rendait un verdict global relevé toutes les quinze minutes, sans
historique ni vue par établissement : la panne d'**un** restaurant, ou une dérive lente,
ne se voyait pas. Avec beaucoup de clients, il faut des mesures dans le temps et des
alertes par client.

### Ajouté
- **`/metrics`**, au format Prometheus, protégée par un jeton porteur (`METRIQUES_TOKEN`,
  404 sans lui) : appels en cours, appels clos par issue (`servi`, `muet`, `echec`,
  `secours`) et par moteur, secours par motif, erreurs par maillon, blancs ressentis et
  durées en histogramme, niveau de chacun des 18 contrôles de supervision, mémoire et
  processeur du worker. Tout est découpé par établissement ; l'établissement d'essai
  porte `essai`, le banc d'appels `banc`. Les séries de chaque établissement existent à
  zéro dès le démarrage, pour que l'alerte voie le premier secours.
- Les mesures sont prises là où l'appel passe déjà (ouverture du flux, clôture en base,
  secours, vigie) : rien sur le chemin de l'audio, et une mesure qui échoue ne fait
  jamais échouer un appel. Aucune donnée personnelle ne sort.
- **Un tableau de bord à importer** (`docs/grafana/helmane.json`) et des alertes
  proposées, dans `docs/SUPERVISION.md`.
- Dépendance `prometheus-client`.

### À faire au déploiement
- Poser `METRIQUES_TOKEN`, créer la pile Grafana Cloud (région européenne), déclarer la
  relève, importer le tableau de bord, poser les alertes : `docs/SUPERVISION.md`,
  « Mise en place ».

## Non publiée — la téléphonie d'un appel compte son flux audio (13/10/2026)

La facture Twilio de septembre 2026 (7,83 $ hors taxe) a été comparée à la base. Les
minutes collent : 387 facturées, 390 comptées chez nous. Mais elle porte une ligne que le
chiffrage ignorait : le flux audio vers notre serveur (Media Streams), 387 minutes pour
1,70 $.

### Corrigé
- **Le flux audio est compté** : 0,0044 $ par minute entamée (`COST_TWILIO_FLUX_PER_MIN`),
  en plus de la minute d'appel, pour tout appel que l'assistante sert — reçu, ou rappel
  demandé sur le site. Un appel parti au répondeur ou au restaurant n'en a pas. La
  téléphonie d'un appel reçu était sous-estimée de 44 %.
- **La recette d'appels compte aussi le flux de sa jambe appelante**, que le prix publié
  par Twilio pour l'appel ne contient pas, et sa borne haute en tient compte.

### Inchangé, et dit dans `docs/TARIFS.md`
- Les appels déjà clos gardent leur ancien chiffre : « Santé & coûts » reste sous-estimée
  pour le passé.
- La location des numéros et la TVA de Twilio ne sont pas des coûts d'appel : elles ne
  sont pas affichées dans l'admin.
- Un appel qui tombe en panne en cours de route a eu un flux, que son chiffrage de
  secours ne compte pas (0,0044 $ par minute, sur des appels rares) : non traité.
- Les prix de vente ne changent pas.

## Non publiée — la recette d'appels joue le répondeur (ASSISTANTE-150, 12/10/2026)

S6, S7 et S8 attendaient Helmi faute de numéro de secours à nous. Le répondeur n'en a pas
besoin : l'établissement d'essai n'a pas de numéro de secours, donc « Essayer le renvoi »
l'envoie droit au répondeur. Restent à Helmi S3 à S5, le renvoi qui fait sonner un téléphone.

### Ajouté
- **Une porte `POST /recette/secours`** (`recette/secours.py`) : « Essayer le renvoi » vit
  dans la mémoire du processus de production, que la recette (un autre processus) ne peut
  pas écrire. La porte ne s'ouvre que de l'intérieur du conteneur (rien n'est exposé à
  Internet), est fermée sans `RECETTE_JETON`, n'agit que sur l'établissement d'essai (dont
  le nom contient « essai »), refuse de le mettre en essai s'il a un numéro de secours
  (ce numéro sonnerait), et exige un jeton à usage unique, propre à l'action (`essayer`
  ou `arreter`). Deux garde-fous de mutation ajoutés.
- **Un scénario « répondeur »** (étage 2 seulement) : le client entend l'annonce et le bip,
  dicte un message dans les cinq secondes (réglage de client propre au scénario), et se tait.
  Le verdict lit la base : appel conclu en message vocal, motif d'essai, « Message vocal à
  rappeler » rattaché, audio rapatrié (attendu jusqu'à 90 s), aucune réservation.
- **S8** : l'essai est arrêté dans un `finally` (un passage qui casse ne laisse jamais
  l'établissement d'essai sur répondeur), puis l'appel joué juste après doit être servi
  par l'assistante et non passé en secours.
- **Le client d'essai patiente après une phrase courte** (ASSISTANTE-149) : douze secondes
  au lieu de six après moins de 2,5 s de parole, pour ne plus dire « oui » dans le blanc
  qui suit « Je vérifie tout de suite. » ; et « c'est bien noté » compte comme l'annonce
  d'une table. Sur la chaîne classique, qui relance après huit secondes de silence, une
  question courte recevra d'abord « Vous êtes toujours là ? » : effet non mesuré.

### Non chiffré
- Le coût de l'enregistrement du message, facturé par Twilio, n'est pas chiffré par
  l'application : il n'est pas compté dans le coût du scénario.
- Si l'audio du message arrive plus de 90 s après l'appel, la purge est déjà passée : le
  message resterait chez Twilio. Non observé, non traité.

## Non publiée — une table ne se note plus un autre jour que celui demandé (ASSISTANTE-152, 12/10/2026)

Vrai appel d'essai du 11/10/2026, un dimanche à 20 h 56 : « lundi à dix-neuf heures » a
donné une table le mardi. Enquête au banc, cerveau seul et horloge fixée : le modèle
calcule mal les dates (le mardi six fois sur six ce soir-là), pas la voix.

### Corrigé
- **Le prompt donne les dates des sept jours qui viennent** au lieu de demander au modèle
  de les calculer.
- **Le serveur tranche.** Les outils reçoivent le jour de la semaine que le client a dit
  (`weekday`). La vérification de disponibilité regarde ce jour-là et le dit ; une
  réservation ou une modification dont la date ne tombe pas ce jour-là est refusée, avec
  la bonne date. Sans jour dit (« demain », « le quatorze »), rien ne change.
- **L'outil redit le jour en toutes lettres** (« lundi 19 octobre 2026 ») dans ce qu'il
  rend, pour que le récapitulatif annonce le jour réellement noté.

Mesuré le 12/10/2026 sur le modèle de production, dans un conteneur jetable : 60
réservations sur 60 notées le bon jour (dimanche 20 h 56 et samedi 23 h 10 pour
« lundi », lundi matin pour « samedi »), dont 12 où le modèle avait d'abord envoyé le
lendemain et où le serveur a rectifié. Non mesuré : un vrai appel, et l'anglais.

## Non publiée — être prévenu avant le client quand le crédit OpenAI s'épuise (ASSISTANTE-151, 12/10/2026)

Le 10/10/2026 le crédit OpenAI s'est épuisé sans prévenir : les sessions GPT-Live ont été
refusées (`credit_balance_exhausted`), la chaîne classique a servi les appels et personne ne
l'a su. OpenAI ne donne pas le solde par son API : pas de seuil ni de solde estimé, une
alerte au premier refus (décision de Helmi, 12/10).

### Ajouté
- **Un refus pour crédit épuisé met tout le parc à l'écart** (il tient au compte, pas à
  l'établissement) et pose une mémoire du processus, `live.credit_epuise()`, effacée dès
  qu'une session s'ouvre.
- **Un contrôle de supervision « Crédit OpenAI »** (alerte tant que la mémoire est posée,
  avec l'heure du premier refus, le nombre de refus et la marche à suivre). Au vert, il dit
  qu'il n'a vu aucun refus, pas que le solde est bon. Réservé à la supervision du super-admin.
- **Un e-mail aux super-admins au premier refus de l'épisode**, hors du chemin de l'appel ;
  sans SMTP, rien. Un garde-fou dans `scripts/mutation_check.py`.

### Après relecture
- L'alerte descend à « attention » après deux heures sans nouveau refus : un crédit rechargé
  la nuit, sans appel ensuite, laissait la sonde en panne sans fin et masquait les autres.
- Le crédit qui s'épuise en pleine conversation pose la même alerte ; le motif est reconnu
  qu'OpenAI le porte dans `code` ou dans `type` ; un test tient les restaurateurs hors des
  destinataires.

## Non publiée — la recette des appels se joue sans téléphone (10/10/2026)

Le 09/10/2026, trois déploiements dans la journée, et chaque essai d'appel attendait Helmi.
Demande du 10/10 : que la recette des appels se fasse toute seule, même si elle coûte un peu.

### Ajouté
- **`scripts/recette_appels.py`** : une commande joue les scénarios T17 (trois réservations
  confirmées par « oui »), C8 (nom corrigé), T6 (jour fermé), T7 (anglais), S10 (raccrocher
  puis rappeler) et relève T19 (durées du cerveau). Elle rend un tableau « Scénario / État /
  Preuve / Coût » et sort en erreur si un scénario échoue. Le verdict se lit en base et au
  journal de l'appel.
- **Deux étages.** Sans Twilio : un faux Twilio sur une copie jetable de l'application,
  pour GPT-Live et pour la chaîne classique. Avec Twilio : de vrais appels vers
  l'établissement d'essai, la jambe qui appelle branchée sur `/ws/recette`.
- **Un client qui n'entend que du son** (`recette/client.py`) : il parle quand l'assistante
  s'est tue, comme au téléphone, et sert aux deux étages. Ses répliques sont rendues une
  fois par une voix Mistral qui n'est pas Marie.
- **Un plafond de dépense** : 3 $ par recette, 30 $ par mois (décision de Helmi), tenu dans
  un carnet ; un appel qui pourrait le dépasser ne part pas. Le coût rendu est celui que
  l'application a chiffré à la clôture de chaque appel et que Twilio a facturé.
- **Un établissement d'essai** (`RECETTE_ETABLISSEMENT`) : ses appels sont écartés des
  chiffres du parc, des quotas et de la supervision, et purgés à la fin du passage.

### Garde-fous
- Aucun appel d'essai hors de 8 h-22 h, pendant un appel réel, ni deux fois pour un même
  déploiement. Un seul destinataire possible : le numéro de l'établissement d'essai, s'il
  est à nous chez Twilio.
- `/ws/recette` est fermée tant que `RECETTE_JETON` et `RECETTE_ETABLISSEMENT` ne sont pas
  posés ; ouverte, elle exige la signature de Twilio et un jeton à usage unique.

### Corrigé après le premier passage en production
- **Un appel « GPT-Live » servi par la chaîne classique sort en échec, avec le motif.** Le
  10/10/2026, OpenAI refusait les sessions (`credit_balance_exhausted`) : le secours a pris les
  six appels, quatre réservations ont manqué, une ligne sortait en ✅ et le relevé du cerveau
  était vide sans dire pourquoi. La recette lit maintenant la voix qui a servi l'appel.

- **S10 se joue vraiment, et un appel raté garde sa conversation.** Au premier passage de vrais
  appels (11/10/2026, cinq scénarios verts sur sept), le client d'essai ne connaissait pas S10 et
  son flux était refusé ; et la purge effaçait ce qui s'était dit dans l'appel raté. La commande
  affiche maintenant la conversation de chaque ligne qui n'est pas verte.

- **La recette vérifie aussi le jour de la réservation.** Au passage de vrais appels du
  11/10/2026, « lundi à dix-neuf heures » a donné une table le mardi 13 et la ligne sortait
  verte : seuls l'heure, les couverts et le nom étaient comparés.

- **Le client d'essai attend six secondes, et chaque vrai appel repart d'un carnet vide.** Au
  passage du 12/10/2026 (quatre verts sur sept), le client a dit deux fois son « Oui » dans le
  blanc d'un outil, puis « Non merci » au récapitulatif ; il était aussi reconnu d'un scénario à
  l'autre (« au nom de Bernard, comme la dernière fois ? »). Et « C'est enregistré, autre
  chose ? » compte désormais comme une table annoncée.

### Ce que ça ne fait pas
- Le renvoi et le répondeur (S3 à S8) : il faut un numéro de secours à nous, second lot.
- **Sur la chaîne classique, une réservation manquée n'est pas un verdict** : le client de
  script ne répond pas aux questions qu'on lui pose, et la chaîne classique en pose. Ces
  lignes sortent « à regarder », avec la conversation. Essai du 10/10/2026 : GPT-Live six
  scénarios sur six, chaîne classique deux sur six.
- La voix à l'oreille, un vrai réseau mobile, un accent : ils restent à Helmi.
- L'étage 2 n'a jamais tourné avant ce déploiement : il a besoin du numéro d'essai et de la
  route `/ws/recette` en production. Son premier passage est sa première preuve.

## Non publiée — le secours de GPT-Live, plus juste et dit clairement (ASSISTANTE-128 et 129, 09/10/2026)

Deux constats de la relecture du 06/10/2026, restés ouverts.

### Corrigé
- **Une session refusée pour un restaurant n'écarte plus tous les autres** (128). Un seul
  échec, gardé pour tout le processus, envoyait tout le parc sur la chaîne classique trois
  minutes. Seul l'établissement refusé est maintenant mis à l'écart ; si un deuxième est
  refusé pendant ce temps, le défaut est tenu pour commun. Une ouverture trop longue ou
  impossible, et une session tombée en cours d'appel, restent communes dès la première fois.
  « Santé & coûts » dit quel établissement est concerné.

### Modifié
- **Quand la voix-à-voix tombe au milieu d'un appel, la fiche de l'appel le dit** (129) :
  « la voix s'est interrompue au milieu de l'appel », au lieu de « le pipeline vocal s'est
  arrêté sur une erreur ». Le comportement ne change pas, par décision de Helmi du
  09/10/2026 : le client en ligne est renvoyé au restaurant ou au répondeur, on ne reprend
  pas un appel en route avec une autre voix ; les appels suivants passent par la chaîne
  classique.

### Ce que ça ne fait pas
- Aucun des deux cas n'a été vu en production : ils sont tenus par des tests, pas par un
  appel. Un seul établissement est sur GPT-Live aujourd'hui : pour lui, le 128 ne change rien.

## Non publiée — le cerveau qui ne répond pas est redemandé (ASSISTANTE-148, 09/10/2026)

Le 09/10/2026 à 10 h 02 et 10 h 04 (appels 268 et 269, GPT-Live), l'assistante a dit deux
fois « je ne peux pas vérifier, rappelez dans quelques minutes » : le modèle qui raisonne
n'avait pas rendu son travail en vingt secondes (`TimeoutError` au journal du conteneur).
Le même modèle a résumé l'appel 269 en une seconde environ, trente secondes plus tard : ce
sont des requêtes isolées qui ne sont pas revenues, et aucune n'avait son propre délai.

### Corrigé
- **Une requête au cerveau qui ne revient pas en six secondes est abandonnée et
  redemandée**, trois essais au plus (`GPT_LIVE_DELAI_GENERATION`), de même après une
  erreur du fournisseur. Un outil ne s'exécute qu'une fois la réponse reçue : rien n'est
  enregistré deux fois. Le délai de vingt secondes pour l'ensemble du travail reste.

- **Une réservation faite est dite, même si le modèle ne rend pas sa phrase** : quand un
  outil a écrit puis que le cerveau se tait, l'assistante annonce ce qui est fait au lieu
  de demander de rappeler (le client aurait réservé une seconde fois). Un outil en train
  d'écrire quand le délai tombe finit son travail, et l'appel en garde la trace.

### Ajouté
- Le journal de l'appel garde, pour chaque travail confié, sa durée et celle de chaque
  requête au modèle ; le journal du conteneur nomme chaque requête restée sans réponse.

### Ce que ça ne fait pas
- On ne sait toujours pas pourquoi ces requêtes ne sont pas revenues. Les six secondes sont
  un choix, pas une mesure : les durées maintenant journalisées permettront de le régler.
- Pendant qu'on redemande, le client attend en silence, jusqu'à vingt secondes au pire.
- Les jetons d'une requête abandonnée ne sont pas comptés dans le coût de l'appel, alors
  que le fournisseur les facture peut-être.

## Non publiée — sur GPT-Live, la page « Voix » ne propose que la voix par défaut (ASSISTANTE-133, 09/10/2026)

### Modifié
- **Voix & accueil, pour un établissement servi par GPT-Live** : la page affiche « Marie —
  voix par défaut », sans liste de voix, sans aperçu de l'accueil et sans musique
  d'attente. Elle proposait jusque-là le catalogue des voix Mistral et faisait écouter un
  accueil pré-rendu avec l'une d'elles : ni l'un ni l'autre n'est ce que le client entend.
  Décision de Helmi du 09/10/2026 : le choix reviendra quand GPT-Live proposera d'autres
  voix. Le texte de l'accueil reste modifiable. Un formulaire bricolé ne change pas la
  voix non plus. Rien ne change pour un établissement sur la chaîne classique.
  Limite : quand la chaîne classique prend le relais d'un appel (GPT-Live en panne ou mis à
  l'écart trois minutes), le client entend la voix Mistral enregistrée pour l'établissement ;
  elle n'est plus réglable depuis cette page tant que son moteur est GPT-Live.

## Non publiée — « c'est réservé » sans réservation : on le voit, et on prévient (ASSISTANTE-137, 09/10/2026)

Le 08/10/2026 (appel 265, GPT-Live), l'assistante a dit « Très bien, j'enregistre ça. C'est
réservé. » alors que l'outil de création n'avait pas tourné : aucune table en base, et un
résumé d'appel qui disait lui aussi « a réservé ». La consigne qui l'interdit existait déjà.
On ne sait pas lequel des deux modèles a fauté : rien ne notait ce que le cerveau rendait à
la voix.

### Corrigé
- **Un appel où l'assistante annonce un enregistrement que rien n'explique est marqué « À
  vérifier »** dans Admin → Appels (filtre « À vérifier »), avec la phrase dite ; le restaurant reçoit un e-mail
  avec le numéro à rappeler ; le résumé de l'appel dit que la réservation n'est pas
  enregistrée. Le constat compare ce qui s'est dit à ce que les outils ont fait
  (`annonce.py`) : il ne dépend d'aucun modèle.
- **Le cerveau qui rend « c'est enregistré » sans avoir rien enregistré n'est pas répété**
  au client : la voix reçoit à la place la consigne de l'enregistrer maintenant, une fois,
  puis celle de dire que ça n'a pas pu se faire.

### Ajouté
- Le journal d'un appel GPT-Live garde ce que le cerveau a rendu à chaque travail confié
  (`delegations` : outils appelés, texte rendu) : la prochaine fois, on saura qui a fauté.

### Ce que ça ne fait pas
- **La voix qui annonce d'elle-même, sans attendre, n'est pas empêchée de le dire** : elle
  est détectée après coup, à la clôture de l'appel. La corriger pendant l'appel demande un
  essai contre le vrai service, non fait.
- Seul le moteur GPT-Live est couvert. La chaîne classique n'a pas ce filet.
- Le texte du cerveau n'est contrôlé que quand le cerveau est le nôtre : confié à un modèle
  d'OpenAI (`GPT_LIVE_MODELE`), seul le constat de clôture s'applique.
- Une annonce faite dans une autre langue que le français n'est pas reconnue.
- Les appels passés avant ce lot ne sont pas réexaminés : l'appel 265 reste « Renseignement ».

## Non publiée — sur téléphone, la fiche d'un appel s'ouvre sous sa ligne (ASSISTANTE-136, 07/10/2026)

### Modifié
- **Page Appels, sur téléphone** : la fiche de l'appel touché se place juste sous sa ligne,
  et l'écran s'y cale. Elle tombait jusque-là sous les vingt-cinq lignes de la liste.
  Demande de Helmi du 06/10/2026. Sur ordinateur, rien ne change ; sans script, le lien
  saute à la fiche.

## Non publiée — un appel raccroché au décroché n'est plus une panne (ASSISTANTE-127, 07/10/2026)

Le 05/10/2026 à 12 h 42, un appel noté « sans réponse, 0 s » par Twilio a été pris pour
une panne du flux audio : les trois appels suivants, sur les deux numéros, sont partis au
répondeur. Twilio avait lu `/twilio/suite` 53 ms après avoir joint notre flux, avant que
l'appel s'y soit inscrit.

### Corrigé
- **Un appel que Twilio dit terminé** (`CallStatus` : raccroché, sans réponse, occupé,
  échoué) est simplement raccroché à `/twilio/suite` : rien n'est renvoyé, aucune panne
  n'est signalée au parc.
- **Un flux joint à l'instant a deux secondes pour s'inscrire** avant d'être tenu pour
  jamais ouvert. Un appel encore en ligne dont le flux ne s'ouvre vraiment pas reste une
  panne, renvoyée au restaurant — deux secondes plus tard qu'avant.
- **Un flux fermé avant son message de départ** ne met plus le parc en panne : l'appel
  concerné est renvoyé s'il est encore en ligne, les autres sont servis.

### Non vérifié
- Ce que vaut `CallStatus` quand Twilio lit `/twilio/suite` pour un appel raccroché au
  décroché : il n'a pas été relevé le 05/10, et rien dans le dépôt ne le dit. Seule la
  recette S10, sur un vrai appel, dira si le cas du 05/10 est couvert.

## Non publiée — des horaires vides ne ferment plus le restaurant (ASSISTANTE-130, 06/10/2026)

Le 06/10/2026, Le Bouchon Doré avait en base « fermé du lundi au dimanche » sans que
personne l'ait saisi : l'assistante a refusé deux réservations (appels 249 et 252) et le
renvoi en cas de panne partait au répondeur. Le formulaire « Horaires », envoyé sans aucune
plage, enregistrait sept jours fermés sans avertir.

### Corrigé
- **Un formulaire d'horaires sans aucune plage n'est plus enregistré** : la page répond
  « Aucune plage d'ouverture saisie : rien n'a été enregistré », et les horaires d'avant
  restent. Pour des congés, les fermetures exceptionnelles.
- **Le parc alerte « fermé sept jours sur sept »** quand des horaires déjà en base n'ont
  aucune plage.

### Non prouvé
- L'envoi du formulaire vide lui-même : il n'est pas dans les journaux sauvegardés.

## Non publiée — le travail en agents (05/10/2026)

### Modifié
- **Trois agents, un orchestrateur** : `.claude/agents/developpeur.md` code un ticket dans
  son propre arbre de travail, `.claude/agents/relecteur.md` relit un diff en lecture seule,
  `qa-recette` garde son rôle avec un modèle moins cher. Les règles d'économie et la
  répartition des décisions sont dans `CLAUDE.md` (« Qui décide quoi », « Travail en
  agents »).
- **Ouvrir une PR ne demande plus l'accord de Helmi** ; fusionner, déployer, écrire en
  production, dépenser, supprimer des données et clore un ticket le demandent toujours.

## Non publiée — deux défauts trouvés à la revue du lot (06/10/2026)

La revue du diff avant fusion a rendu un constat et signalé une course ; les deux ont été
vérifiés dans le code, reproduits par un test, puis corrigés.

### Corrigé
- **« Prochaines réservations » part de maintenant, plus de ce matin.** La carte triait
  bien de la plus proche à la plus lointaine, mais depuis le début du jour : avec six
  déjeuners, la salle de contrôle de 19 h ne montrait que des tables déjà servies, aucune
  du soir. L'heure ne borne que le jour même.
- **Un client qui raccroche pendant que GPT-Live parle n'est plus une panne.** L'envoi du
  son vers une ligne déjà fermée levait une erreur : l'appel était marqué à renvoyer vers
  le restaurant et, depuis le choix du moteur, GPT-Live mis de côté trois minutes pour
  tous les établissements. L'écoute de la session finit simplement, comme le fait déjà
  l'écoute de la ligne.

Les tests de la salle de contrôle qui posent une table « ce soir à 20 h » fixent
désormais l'heure : ils auraient échoué une fois 20 h passées. La suite a été rejouée
avec l'horloge réglée à 23 h 35 et à 0 h 20.

## Non publiée — le moteur de l'appel se choisit dans l'admin (05/10/2026)

Après dix vrais appels sur GPT-Live, Helmi veut choisir le moteur restaurant par
restaurant, « en général GPT-Live par défaut et l'ancienne version en secours », et savoir
comment le coût de GPT-Live arrive dans l'admin. Jusque-là, seul le `.env` du serveur
disait qui passait par GPT-Live : il fallait redéployer.

### Ajouté
- **Fiche de l'établissement → « Moteur de l'appel »** (super-admin seulement) : « GPT-Live ·
  secours classique » ou « Chaîne classique seule ». Le prochain appel suit le réglage,
  sans redéploiement. Un restaurateur ne voit pas le menu et la route ignore le champ s'il
  l'envoie. Migration v19 (`tenants.moteur_voix`) : sans choix enregistré l'ancien réglage
  vaut encore, donc **le moteur d'aucun établissement ne change au déploiement**.
- **« Santé & coûts » → « Coût par moteur »** : pour chaque moteur, appels, minutes, coût et
  coût à la minute, mesurés sur les appels qu'il a servis ; dessous, comment un appel
  GPT-Live est chiffré, avec les tarifs réellement appliqués. La pile vocale dit combien
  d'établissements sont sur GPT-Live et s'il est prêt, sans clé ou à l'écart.
- Enseignes affiche le moteur de chaque établissement ; la fiche d'un appel dit, à
  l'exploitant seulement, quel moteur l'a servi ; la vue du parc prévient si GPT-Live est
  choisi sans clé OpenAI.

### Corrigé
- **La voix de GPT-Live était comptée sous « Voix Mistral (Voxtral) »** dans la répartition
  du coût. Elle a sa ligne. Le coût de chaque appel, lui, était juste.
- **Le secours de GPT-Live tient ses promesses.** Après un échec (session refusée, trop
  lente, OpenAI injoignable), les appels suivants passent d'emblée par la chaîne classique
  pendant trois minutes, au lieu d'attendre chacun à leur tour. Et une session tombée en
  cours d'appel ne renvoie plus tous les appels suivants de l'établissement vers le
  restaurant : seul le client en ligne est renvoyé, les suivants ont la chaîne classique.
- Site : « Sans engagement. » n'est plus écrit qu'une fois, sous le formulaire du haut.
- « Pile vocale » : les détails coupés par des points de suspension s'écrivent en entier.

### Non fait
- Aucun contrôle de supervision ne surveille les replis de GPT-Live : un crédit épuisé se
  lit dans « Santé & coûts » et au journal du conteneur, pas dans une alerte.
- La chaîne classique n'a pas GPT-Live pour secours : quand elle tombe, c'est toujours le
  renvoi vers le restaurant (ASSISTANTE-118).

## Non publiée — après la recette sans appel : ce qui sortait de l'écran ou se lisait mal (05/10/2026)

L'agent `qa-recette` a regardé chaque page de l'admin et du site à 1280 et 390 px, en clair
et en sombre (80 vues), sur la version en production. Trois défauts, onze remarques. Tout
est corrigé sauf une décision qui revient à Helmi ; les mêmes 80 vues ont été reprises
après correction : aucune page plus large que l'écran, aucun élément rogné, aucun texte de
l'admin sous 4,5:1.

### Corrigé
- **« Prochaines réservations » montre les prochaines.** Avec plus de six tables à venir,
  la salle de contrôle affichait les six plus lointaines et aucune du jour : le tri allait
  de la plus tardive à la plus proche. La note d'une réservation passe sous la date, au
  lieu de sortir de la carte quand elle est longue.
- **Liste des appels sur téléphone** : les six filtres passent à la ligne. « Échecs » était
  coupé, « Pannes » invisible, et toute la page défilait en largeur.
- **Page « Enseignes » sur téléphone** : les six actions descendent sous le nom. Le nom
  s'écrivait un mot par ligne, et « Comptes » et « Supprimer » étaient hors d'atteinte.
- **Graphiques** : le titre est sorti du dessin (la valeur de la plus haute barre s'écrivait
  dessus). Sur téléphone, où les textes faisaient 5 à 6 px, un graphique de trente jours
  garde une largeur lisible et défile dans sa carte, ouvert sur le dernier jour ; celui des
  créneaux du jour reste entier, avec des textes plus grands.
- **Contrastes** : les encres de statut du thème clair (vert, or, rouge) et l'encre pâle
  sont assombries, l'orange posé sur une teinte prend un pas plus sombre, le titre d'un
  encart d'alerte n'est plus vert, un lien dans un encart prend l'encre du texte. Sur une
  ligne sélectionnée, l'heure et la pastille restent lisibles en sombre. Sur le site,
  l'aide sous le champ du rappel passe de 4,27 à 4,94:1.
- **Vue du parc** : un appel de 23 secondes s'affichait « 0/250 » ; il s'écrit « <1/250 ».
  « min ce mois-ci » ne se coupe plus en « mois- / ci ».
- **Listes déroulantes** : elles retrouvent leur flèche, et les champs de date leur icône
  (un `background` imposé les effaçait). Les libellés des formules sont raccourcis :
  « 600 minutes » était coupé sur téléphone.
- **Quatre indicateurs** tiennent de front ou deux par deux, jamais trois et un orphelin.
- **« Rendu de la voix en cours… »** passe à la ligne au lieu d'élargir la page sur
  téléphone ; « Écouter la voix sélectionnée (qualité téléphone) » n'est plus tronqué.
- **Les montants de l'admin s'écrivent avec une virgule**, comme sur le site
  (« 21,15 € », « 0,072 $ »), y compris dans les alertes de forfait.
- **`/admin` sans barre finale** redirigeait vers une adresse en `http://`.
- **Site** : dans le combiné, le nom passe au-dessus de l'état de l'appel (trois lignes
  chacun sur téléphone, l'heure coupée en deux). Les deux polices sont servies en
  `font/woff2` et non plus en `application/octet-stream`.

### Ajouté
- La page de connexion porte la marque (elle n'avait que l'icône de l'onglet).

Laissé à Helmi : « Sans engagement. » reste écrit deux fois sous les champs du rappel.
Non fait : les réservations de la carte s'affichent encore à la date AAAA-MM-JJ.

## Non publiée — la réécoute calée, et un e-mail qui ne se perd plus (04/10/2026)

Après les dix premiers vrais appels de l'essai GPT-Live, Helmi a relevé deux défauts : à
la réécoute, sa voix et celle de l'assistante étaient décalées ; et un e-mail
« réservation modifiée » n'est jamais arrivé.

### Corrigé
- **À la réécoute d'un appel GPT-Live, l'assistante ne répond plus avant la question.**
  Sa piste ne contenait que ses sons mis bout à bout, sans le silence du décroché ni celui
  des pauses : elle était en avance de 2,4 s au premier mot et jusqu'à 4,1 s en fin
  d'appel (trois conversations jouées contre le vrai GPT-Live). Elle est maintenant calée
  sur l'heure du décroché : 20 ms d'écart, du premier mot au dernier. Les appels déjà
  enregistrés restent décalés.
- **Une connexion refusée par le serveur de messagerie se retente.** `ssl0.ovh.net`
  refuse au hasard la poignée de main TLS (2 fois sur 60, mesuré depuis le serveur le
  04/10/2026) et l'on n'essayait qu'une fois : un e-mail sur trente était perdu. Trois
  tentatives, sur la connexion seulement — un message en cours de remise n'est jamais
  rejoué, il arriverait en double ; un mot de passe refusé non plus.

### Ajouté
- Chaque appel GPT-Live note à son journal la file d'attente de la ligne
  (`file_ligne_max_ms`, `file_ligne_fin_ms`) : le retard pris quand le son arrive par
  à-coups. Relevé au banc : 343 ms au pire, résorbé en fin d'appel.
- Le banc `scripts/essai_conversation_gpt_live.py` enregistre comme la production, compare
  le fichier à l'instant où chaque son a été reçu, et signale ce qui tient la boucle
  d'événements plus de 100 ms.
- Un e-mail parti après un refus le dit au journal du conteneur (« à la tentative 2 »).

Non fait : la mise en route du client du modèle fige la boucle 0,5 s au premier
raisonnement d'un processus (`docs/TEMPS_REEL.md`). Le domaine d'expédition a un SPF mais
ni DMARC, ni DKIM aux sélecteurs d'OVH (relevé le 04/10/2026) : à poser chez OVH, c'est
une cause possible d'e-mails reçus en retard — non vérifiée.

## Non publiée — une table, une réservation (ASSISTANTE-126, 05/10/2026)

Appel 240 : l'assistante entend « Kikato », enregistre la table ; le client épelle
« Kikao » ; faute de pouvoir corriger un nom, une seconde réservation est créée au même
créneau. Deux tables pour un client, deux e-mails « nouvelle réservation » à 46 secondes
d'écart.

### Corrigé
- **Même numéro, même jour, même heure : le serveur refuse une seconde réservation**, et
  son refus dit au modèle de corriger la première. Un autre client, une autre heure, un
  autre jour, un appel masqué ou une table annulée ne sont pas concernés.
- **`modify_reservation` corrige un nom.** Carnet interne : le nom change. resOS, où le
  nom ne se change pas par l'API utilisée : une note « Nom corrigé par le client » part
  au restaurant.
- Une « modification » qui ne change rien n'écrit rien et ne prévient personne (relevé le
  04/10 : trois e-mails « réservation modifiée » identiques pour un même appel).

### Non corrigé
- Sur le chemin GPT-Live, la première réservation a été créée au récapitulatif, avant la
  confirmation du client. Signalé à la session qui tient `voice/live.py`.
- Les deux réservations de l'appel 240 sont toujours en base : à annuler dans l'admin.

## Non publiée — « Rappelez-moi » jusqu'à minuit, et plus de prospect perdu la nuit (ASSISTANTE-125, 05/10/2026)

### Modifié
- **Marie rappelle de 8 h à minuit** (22 h auparavant), décision de Helmi : un
  restaurateur regarde le site après son service. `RAPPEL_HEURES` vaut `8-24` par défaut.
- **Hors plage, la demande n'est plus refusée et perdue.** Personne n'est appelé, la page
  répond « C'est noté : nous vous rappelons à partir de 8 h », et le numéro part par
  e-mail à `RAPPEL_NOTIFIER` (« À rappeler — demande reçue sur le site hors plage ») pour
  que Helmi rappelle lui-même. Les plafonds par numéro, par connexion et par jour valent
  comme pour un appel. Sans messagerie, ou si l'e-mail ne part pas, la page dit « revenez
  entre 8 h et minuit » : elle ne promet rien que personne ne lira.

### Relevé le 05/10/2026 sur le journal de Twilio
- Le premier rappel créé en Irlande (`ie1`) est passé : 137 s, terminé normalement.
- **Un rappel coûte 0,1603 $ la minute entamée, pas 0,0404 $** : la ligne présentée est le
  numéro américain (`TWILIO_NUMBER`), et Twilio facture alors l'appel vers un portable
  français au tarif d'une origine hors d'Europe (111 s → 0,3206 $ le 04/10 en `us1` ;
  137 s → 0,4809 $ le 05/10 en `ie1`). Le coût affiché dans l'admin pour ces appels est
  donc sous-estimé. Non corrigé : présenter le numéro français diviserait ce prix par quatre.

## Non publiée — le logo : la toque (ASSISTANTE-124, 04/10/2026)

### Modifié
- **Le logo d'Helmane est une toque de chef, avec la voix dessinée dedans** (trois barres).
  Il remplace le combiné de téléphone, un pictogramme libre que l'on retrouve sur beaucoup
  de sites et qui ne pouvait pas servir de marque. Choisi par Helmi le 04/10/2026 parmi
  onze pistes. Il est dans l'onglet du navigateur, dans l'en-tête de la page d'accueil et
  dans la barre latérale de l'admin ; un test tient les trois dessins identiques.
- L'admin affiche lui aussi l'icône dans l'onglet du navigateur (il n'en avait aucune).

Non fait : la recherche d'antériorité à l'INPI, et les fichiers pour l'impression.

## Non publiée — les appels peuvent être traités en Irlande (ASSISTANTE-123, 04/10/2026)

Le numéro français est traité par Twilio aux États-Unis (`voice_region: us1`, relevé le
04/10/2026) : la voix traverse l'Atlantique à chaque réplique. Depuis le serveur de
Paris, 83 ms d'aller-retour vers la Virginie contre 19 ms vers l'Irlande. Ce lot rend la
bascule possible ; **il ne bascule rien** — elle se décide et se fait chez Twilio.

### Ajouté
- **`twilio_region.py`** : chaque région de Twilio a son jeton et son API.
  `TWILIO_AUTH_TOKEN_IE1` porte le jeton irlandais, `TWILIO_REGION` dit à quelle région
  l'application s'adresse (défaut `us1`). Une région demandée sans son jeton se replie
  sur `us1`, et la supervision le signale.
- La signature accepte le jeton de chaque région posée : un appel traité en Irlande est
  signé par le jeton irlandais, un SMS par l'américain. La supervision compte par région.
- Raccrochage, rappel du site et relève des alertes s'adressent à la bonne région ; un
  message vocal est cherché dans la région choisie, puis dans l'autre.
- **`scripts/twilio_region.py`** : lit la région d'un numéro, recopie ses webhooks dans
  l'autre région, bascule et revient. Il refuse de basculer tant que l'application
  n'accepte pas une requête signée par le jeton de la région visée.
- `docs/TWILIO_SETUP.md` § 8 (marche à suivre et retour arrière), recette X.
- La relève des alertes Twilio se fait région par région : une région qui refuse son
  jeton est nommée (« relève impossible en ie1 (HTTP 401) ») sans faire taire l'autre.
  Vécu le jour même : le secret d'une clé d'API posé à la place du jeton irlandais.

### Vérifié, et pas vérifié
- Essayé en lecture seule sur le vrai numéro ; le jeton américain est bien refusé par
  l'API irlandaise (401).
- **Pas essayé** : tout ce qui demande le jeton irlandais (préparation, sonde, bascule),
  un appel réellement traité en Irlande, le tarif et les permissions de sortie en `ie1`.

## Non publiée — essai de GPT-Live, la voix-à-voix d'OpenAI (04/10/2026)

### Ajouté
- **`voice/live.py`** : pour les établissements nommés dans `GPT_LIVE_ETABLISSEMENTS`, et
  eux seuls, l'appel est relayé à GPT-Live au format du téléphone (µ-law 8 kHz), sans
  Pipecat. Elle écoute pendant qu'elle parle. GPT-Live n'est que la voix : le cerveau
  reste `google/gemini-2.5-flash` (décision de Helmi), qui raisonne sur la conversation
  entendue et appelle nos outils, toujours par `llm.run_tool` avec tous leurs refus.
- Si la session ne s'ouvre pas (clé, crédit, réseau, plus de quatre secondes), l'appel est
  servi par le pipeline habituel. Si elle tombe en cours d'appel, le renvoi vers le
  restaurant joue comme pour toute panne.
- L'appel est au journal : transcription des deux côtés, blanc ressenti tour par tour
  (comparable à celui du pipeline), enregistrement deux pistes, coût réel : 0,05 $ la
  minute de voix (tarif d'OpenAI du 04/10/2026) et les jetons du cerveau à leur tarif.
- `scripts/essai_conversation_gpt_live.py` : une réservation complète jouée contre le vrai
  GPT-Live, sans téléphone. Trois essais : réservation créée à chaque fois, 0,062 à
  0,065 $ la minute, réponses 0,2 à 0,4 s après la fin de la phrase du client.
- `scripts/essai_voix_gpt_live.py` : un extrait en français par voix, pour choisir à
  l'oreille.
- `docs/TEMPS_REEL.md` : l'étude des huit technologies et le compte rendu de l'essai.

### Ce que l'essai a déjà appris
- 22 voix sont ouvertes au compte ; « brise » et « sillage », citées dans la référence
  d'OpenAI, sont refusées. Aucune voix n'est annoncée comme française.
- La consigne d'accueil ne fait pas toujours parler le modèle : l'accueil lui est redonné
  au bout de 2,5 s de silence.

## Non publiée — l'admin aux couleurs du site, menu du téléphone (04/10/2026)

### Modifié
- **L'admin porte le thème du site** : fond brun nuit et orange en sombre, crème en clair,
  polices Inter et Inter Tight. Le choix clair / sombre / comme l'appareil reste. Les
  graphiques passent à l'orange (appels) et au bleu canard (réservations), validés sur les
  deux surfaces.
- **Sur téléphone, la navigation de l'admin se range derrière un bouton aux trois barres** :
  elle occupait jusque-là trois ou quatre lignes en haut de chaque page.
- **La page d'accueil n'a plus qu'un thème, le sombre** (décision de Helmi).
- Sur téléphone, l'en-tête du site garde un bouton « Espace client » à côté d'« Être
  rappelé » : les liens s'y effaçaient tous, et un client n'avait plus de chemin vers sa
  connexion.
- La page ne dit plus « sans engagement » ni « tarif fondateur » sous les formules.
- **Les mentions légales ne sont pas publiées** tant que l'éditeur n'est pas renseigné
  (`site.EDITEUR`) : ni lien, ni page (404). Le texte est prêt.

### Corrigé
- En thème clair, les boutons-liens (« Nouvel établissement ») restaient au bleu de Pico :
  ses variables l'emportaient sur les nôtres. On ne le voyait pas tant que l'accent était
  bleu lui aussi.

### Ajouté
- **Agent `qa-recette`** (`.claude/agents/qa-recette.md`) : la part de la recette qui ne
  demande aucun appel — suite de tests, production en lecture seule, rendu des pages.

## Non publiée — mentions légales, démonstration fictive, voix par défaut (03/10/2026)

### Ajouté
- **Page « Mentions légales »** (`/mentions-legales`, lien en pied de page) : hébergeur
  (Hostinger, relevé le 03/10/2026), données personnelles du rappel et de l'appel de
  démonstration, durées lues dans `rgpd.py`, prestataires, droits, cookies. L'identité de
  l'éditeur (`site.EDITEUR`) reste à fournir : la page n'affiche que les champs remplis.

### Modifié
- **Le restaurant de démonstration est fictif : « Le Bouchon Doré »**, bistrot du 11e.
  C'était le Fouquet's, avec sa vraie adresse et son vrai standard, que l'assistante
  donnait à qui l'essayait. Renommé en production le 03/10/2026 ; le semis d'une base
  neuve suit.
- **Voix par défaut : Marie enthousiaste** (c'était Marie neutre), pour tout établissement
  qui n'a pas choisi de voix — dont celui du rappel du site.
- La page d'accueil ne promet plus 14 jours d'essai.

## Non publiée — la grille à la minute (ASSISTANTE-120, 02/10/2026)

### Modifié
- **Les formules se vendent en minutes, plus en appels** (grille validée par Helmi le
  02/10/2026, prix hors taxes) : Essentiel 89 € pour 250 minutes, Service 149 € pour 600,
  Maison 349 € pour 1 500. Les concurrents comptent tous en minutes, et le forfait en
  appels nous faisait porter la durée de chaque appel. Raisonnement, marges et relevé des
  concurrents dans `docs/TARIFS.md`.
- **La minute en plus est propre à chaque formule** : 0,35 €, 0,25 € et 0,20 €, à la place
  de 0,30 € par appel pour tout le monde.
- **Le forfait se décompte à la seconde**, sur la durée des appels clos du mois.
- La salle de contrôle, la vue du parc, la fiche établissement et la page d'accueil
  affichent des minutes. La page annonce « Prix hors taxes ».
- La page d'accueil traduit chaque forfait en appels (« soit environ 70 appels »), sur la
  base de 3 min 30 par appel — la durée moyenne de nos 24 appels d'essai, ce que la page
  dit. `plans.DUREE_APPEL_MIN` est à remplacer par la durée mesurée chez le premier client.

### Corrigé
- **Vue du parc sur un écran étroit** : les quatre chiffres d'un établissement s'écrasaient
  sur son nom et ses étiquettes (un mot par ligne sur un téléphone, la dernière colonne
  hors de l'écran). Ils forment maintenant un bloc qui passe sous le nom.

### Ajouté
- **Formule Liberté**, sans abonnement : 0,45 € la minute, 10 € de mise en service par
  numéro. Elle n'a ni plafond ni alerte : l'admin écrit les minutes et le montant du mois.
- **Un appel rendu pendant une panne n'est pas décompté** : sa durée est celle que le
  restaurant a passée à son propre téléphone (garde-fou de mutation).
- **Un appel du banc d'essai n'est pas décompté** non plus : sa durée en base est celle de
  la connexion, parfois sept heures pour 80 secondes de conversation (garde-fou de mutation).

### Limites connues
- Rien n'est facturé par le code : le forfait compte et prévient, la facture reste à faire
  à la main.
- La mise en service de Liberté et la suspension d'une ligne inactive ne sont pas codées.
- La formule Maison reste inapplicable tant que rien ne regroupe plusieurs établissements.
- Un établissement déjà sur Essentiel, Service ou Maison garde sa formule ; son forfait se
  lit désormais en minutes (250, 600, 1 500 au lieu de 150, 400, 750 appels).

## Non publiée — le site, et Marie qui rappelle (ASSISTANTE-119, 02/10/2026)

### Ajouté
- **La page d'accueil du site**, servie à la racine (`/`) : `helmane.fr` y redirige déjà.
  Les prix viennent de `app/plans.py` — l'ancienne page annonçait encore la formule Maison
  à 249 € pour 1 200 appels. Polices, styles et script sont servis d'ici : la politique de
  sécurité n'autorise aucune origine tierce.
- **« Rappelez-moi »** : le visiteur laisse son numéro, Marie l'appelle dans la minute et
  répond pour l'établissement de démonstration (`app/rappel.py`, décision de Helmi le
  02/10). C'est la seule route qui fait composer un numéro à un inconnu, donc surtout des
  refus : numéros de métropole seulement (ni 08, ni outre-mer, ni étranger), deux rappels
  par numéro et par jour, trois demandes par adresse et par heure, **quinze appels par
  jour pour tout le site**, rien entre 22 h et 8 h, quatre minutes au plus par appel.
- Si l'assistante vient de tomber en panne, aucun rappel ne part : on ne fait pas
  entendre un silence à un restaurateur qui l'essaie.
- `/twilio/rappel`, signée : ce que Twilio lit quand la personne décroche. L'appel n'est
  pas renvoyé vers le restaurant s'il s'interrompt.
- Un appel passé par Marie est chiffré au **tarif sortant** (0,0404 $/min vers un portable,
  0,0187 vers un fixe, grille Twilio du 01/10/2026) et étiqueté « Rappel du site » au
  journal. Au plafond, la dépense reste sous 4 $ par jour (quinze appels de quatre
  minutes vers un portable, autres postes à environ 0,02 $/min).
- Un e-mail « Demande de rappel depuis le site » à `RAPPEL_NOTIFIER` (sinon `ADMIN_EMAIL`).
- Migration v18 : table `rappels`, colonne `calls.sortant`. Les demandes sont effacées au
  bout de 30 jours (`RETENTION_RAPPEL_JOURS`) et par l'effacement à la demande.

### Corrigé à la revue (03/10/2026)
- Le compteur de demandes par adresse a son propre verrou : il partageait celui de
  l'inscription en base, et une base occupée aurait figé la boucle qui porte l'audio.
- « +33 (0)6 12 34 56 78 » est accepté : le zéro entre parenthèses n'est plus compté.
- Une demande de rappel trop grosse est refusée sur sa taille annoncée, sans être lue.

### Limites connues
- Aucun vrai rappel n'a encore été passé : le chemin Twilio est testé avec un bouchon.
- La page n'a pas de mentions légales (éditeur, hébergeur) : elles sont à fournir.
- Répondeur : si la personne ne décroche pas et que sa messagerie prend l'appel, Marie
  parle à la messagerie jusqu'à ce que le silence la fasse raccrocher.

## Non publiée — les consignes du dépôt, tenues par un test (02/10/2026)

### Ajouté
- **`CLAUDE.md`** : les commandes, le cycle de travail (branche, tests, revue, fusion,
  déploiement, recette), l'architecture, les règles que les tests imposent, les pièges du
  moteur d'appel, et quels documents croire.
- **`test_documentation.py`** : `CLAUDE.md` et le guide de l'admin ne peuvent plus citer un
  fichier, une fonction ou un test qui n'existe pas ; le nombre de contrôles de
  supervision annoncé dans la documentation doit être le vrai.

### Corrigé
- Le guide de l'admin (`.claude/skills/admin-ui`) demandait `asyncio.create_task`,
  annonçait des graphiques sans script et donnait une commande de test qui ne pouvait pas
  tourner. Il gagne l'heure de Paris, le thème sombre, les pièges rencontrés et la façon
  de vérifier un rendu.
- `README.md` et `ARCHITECTURE.md` présentaient encore Moshi comme la voix : c'est
  Mistral depuis le 28/09. Ajout du renvoi en cas de panne et du carnet resOS ;
  « 14 contrôles » devient 17. Les documents historiques sont signalés comme tels.

## Non publiée — en cas de panne, l'appel est renvoyé vers le restaurant (ASSISTANTE-118, 01/10/2026)

Demande de Helmi : un client ne doit plus rester sans personne quand l'assistante tombe.

### Ajouté
- **Numéro de secours** par établissement (« Fiche établissement ») : le fixe du
  restaurant, sinon le portable du gérant. Réglé par le restaurateur lui-même.
- **Renvoi en cas de panne.** Quand la voix, le modèle ou la transcription échoue deux
  fois de suite pendant un appel, ou que le pipeline s'arrête sur une erreur, l'assistante
  rend la ligne sans raccrocher : le restaurant sonne 15 s pendant ses horaires
  d'ouverture (une heure d'avance comprise). Pendant trois minutes, les appels suivants
  sont renvoyés dès le décroché, puis un appel retente l'assistante.
- **Répondeur** hors horaires, sans numéro de secours, ou si personne ne décroche : le
  client laisse un message. Le restaurant reçoit un e-mail tout de suite ; le message
  s'écoute dans la fiche de l'appel. Enregistré par Twilio, il est rapatrié chez nous puis
  effacé de chez Twilio.
- **Journal des appels** : « Renvoyé au restaurant », « Message vocal », « Panne · client
  non servi », avec la raison ; filtre « Pannes ». Le coût compte la communication
  renvoyée (0,0187 $/min vers un fixe, 0,0404 $/min vers un portable).
- **Supervision** : contrôle « Appels passés en secours » (panne si un appel y est passé
  dans les 20 dernières minutes) ; alerte quand un établissement n'a pas de numéro.
- **Essayer le renvoi** (super-admin) : pendant trois minutes, les appels d'un
  établissement sont traités comme une panne.

### À faire à la main
- Le cas « notre serveur ne répond plus du tout » se règle dans la console Twilio
  (adresse de secours du numéro) : procédure dans docs/TWILIO_SETUP.md §6.

## Non publiée — thème sombre au choix, graphiques au survol, fiche d'une réservation (ASSISTANTE-114 à 116, 29/09/2026)

Retours de Helmi après la recette du sprint 2.

### Ajouté
- **Thème clair ou sombre au choix** (ASSISTANTE-114) : trois pastilles dans la barre
  latérale — comme l'appareil (par défaut), clair, sombre. La page bascule aussitôt ; le
  choix est retenu sur l'appareil et posé par le serveur, sans flash du mauvais thème.
- **Graphiques interactifs** (ASSISTANTE-115) : au survol, au toucher ou au clavier (les
  flèches parcourent les jours), une bulle donne la date en toutes lettres et le nombre ;
  la barre visée reste pleine, les autres s'effacent. Un jour à zéro se survole aussi.
- **Fiche d'une réservation** (ASSISTANTE-116) : dans la vue du jour, un clic sur une
  réservation ouvre la réservation, son client (numéro cliquable, ses autres réservations,
  ses appels) et la conversation qui l'a prise (enregistrement, transcription). Marche
  aussi pour resOS ; sans appel rattaché, la fiche le dit sans supposer d'où elle vient.

### Changé
- **Tout l'admin est à l'heure de Paris** (01/10). Les appels (journal, salle de contrôle,
  fiche d'un appel, diagnostic), la date d'annulation d'une réservation, la date de
  création d'un compte et l'heure du relevé de « Santé & coûts » s'affichaient en UTC :
  deux heures trop tôt l'été, une l'hiver, et la veille pour ce qui se passe après
  minuit. La base reste en UTC ; seul l'affichage change.

### Corrigé
- Le bouton « Quitter » reprend son apparence discrète (il prenait le bleu des boutons
  principaux).
- **Après la revue de code du 01/10** (fiche d'une réservation, graphiques, thème) :
  - une adresse de fiche mal formée (« ² », vingt-cinq chiffres) donnait une erreur 500 :
    c'est une réservation introuvable ;
  - la fiche ne dit plus « saisie à la main » ni « première réservation » sans le savoir,
    et date l'appel à l'heure du restaurant (un appel de 00 h 30 passait à la veille) ;
  - un identifiant refusé par resOS est « introuvable », pas une panne à réessayer ;
  - le super-admin revient au jour de l'établissement d'où il venait ; « Marquer
    traité » depuis la fiche y revient ;
  - au doigt, la bulle des graphiques ne se referme plus à la levée du doigt ; sans
    script, chaque jour garde l'infobulle du navigateur ;
  - un choix de thème qui n'a pas pu être enregistré ne reste pas affiché ;
  - le numéro et les notes d'une carte du jour se sélectionnent de nouveau.

## Non publiée — Sprint 2 « Admin pro » : une interface restaurateur plus simple (SCRUM-106 à 113, 28/09/2026)

Retours de Helmi sur l'admin, traités dans le sprint 2.

### Ajouté
- **Réservations en calendrier** (SCRUM-112), dans les deux interfaces : vue **mois**
  (réservations et couverts par jour, un clic ouvre le jour), **semaine** (chaque
  réservation à son heure) et **jour** (cartes à modifier ou annuler sur place). Jours
  fermés grisés d'après les horaires ; statut écrit sur chaque réservation (confirmée,
  à valider, annulée…). Sur téléphone, la vue du jour s'ouvre d'elle-même. Filtre par
  établissement pour le super-admin. Pour un établissement sur resOS, le calendrier lit
  **le carnet resOS** (paginé) ; un resOS injoignable est signalé, jamais montré comme
  une journée vide. La liste d'avant reste disponible (vue « Liste »).
- **« Ce que l'IA sait » se modifie sur place** (SCRUM-111) : chaque fiche s'édite dans
  sa carte, s'ajoute, se supprime ; confirmation visible ; jauge de 12 000 caractères
  conservée. Même texte `## Titre` dans le prompt qu'avant. Un enregistrement fait sur
  une base modifiée entre-temps est refusé au lieu d'écraser.

### Changé
- **Les horaires d'ouverture vivent dans « Ce que l'IA sait »** (SCRUM-110) : plus de
  menu à part ; l'ancienne adresse y redirige.
- **La fiche « Établissement » ne garde que l'identité** (SCRUM-111), en rubriques ; elle
  n'écrit plus ni la base ni l'accueil.
- **Accueil de ~5 s au lieu de ~9** (SCRUM-107) : « Bonjour, <restaurant>. Je suis
  l'assistante vocale, cet appel est enregistré. » — sans « un instant s'il vous plaît »
  quand la voix n'a pas de GPU à réveiller. Formulation à valider (docs/RGPD.md §7).
- **L'aperçu de l'accueil suit la voix choisie** et affiche le texte prononcé (SCRUM-106) :
  le navigateur ne rejoue plus une ancienne copie.
- **Fiche d'un appel côté restaurateur** (SCRUM-108) : l'enregistrement (les deux voix
  mêlées) et la transcription ; le diagnostic technique est réservé au super-admin.
- **Graphiques « par jour »** (SCRUM-113) : la valeur au-dessus de chaque barre.

## Non publiée — bascule sur Mistral, toutes ses voix, et le vrai coût des appels (SCRUM-94, SCRUM-99, 28/09/2026)

Décision de Helmi après trois appels en voix Marie (« c'est hyper fluide ») : on bascule
sur Mistral et on abandonne Moshi.

### Changé
- **Toutes les voix viennent de Mistral** : les 30 voix du catalogue (Marie, Jane,
  Oliver, Paul, chacune en plusieurs tons), relues chez Mistral toutes les heures. Un
  lecteur fait entendre la voix sélectionnée avant de l'enregistrer. Voix par défaut du
  parc : Marie neutre. Les voix Moshi ne se choisissent plus ; Moshi reste le secours
  si la clé Mistral manque. La clé Mistral devient une variable obligatoire.
- **Le coût des appels est chiffré sur ce qu'ils consomment**, poste par poste :
  Twilio à la minute entamée (0,01 $, facture du numéro français, au lieu de
  0,0085 $/min), Deepgram, Gemini aux jetons (au lieu d'un forfait), la voix aux
  caractères (au lieu de 2 c/min de GPU). La répartition de « Santé & coûts » est la
  somme exacte des postes. Appel 204 : 9 c au lieu de 13 c.
- **Le banc d'essai ne gonfle plus les coûts** : huit de ses appels (10/09), restés
  connectés sept heures pour ~80 s de conversation, comptaient 80 $ fictifs sur les
  97 $ affichés. Ils sont chiffrés sur leur durée active, sans téléphone : l'historique
  passe à 17,65 $.

## Non publiée — la voix « Marie » de Mistral, au choix, avec son ton (SCRUM-94, 28/09/2026)

### Ajouté
- **Marie (Voxtral, Mistral)** rejoint le catalogue des voix, en quatre tons : neutre,
  joyeuse, curieuse, enthousiaste. Chaque ton s'écoute sur la page « Voix & accueil ».
  Retenue par Helmi au test d'écoute à l'aveugle du 28/09 (dix phrases d'appels réels).
- **Pas de GPU derrière** : ni réveil de 46 s ni musique d'attente au décroché, premier
  son d'une réponse en ~0,5 s. La voix coûte ~0,8 centime par appel, contre 8,5 pour le
  GPU sur les 201 appels enregistrés.
- Contrôle de supervision **« Voix Voxtral »**, le seizième : clé absente (panne),
  synthèses échouées dans l'heure (attention).
- La liaison Twilio ne change pas : seule la voix passe par l'API de Mistral, en flux.
  Mise en service : `docs/VOXTRAL.md` (une clé `MISTRAL_API_KEY` dans le `.env`).

## Non publiée — elle écoute mieux, redemande moins, rappelle les numéros masqués (27/09/2026)

Tiré de 19 appels de test (183 à 201) : 27 « Vous êtes toujours là ? », des questions déjà
répondues posées deux fois, et un appel masqué que personne ne pouvait rappeler.

### Corrigé
- **La voix entendue sans mots est rattrapée.** 17 relances sur 27 tombaient sur quelqu'un
  qui venait de répondre : le VAD l'entendait, la transcription en direct ne rendait rien
  (« 20 heures, 20 heures », « Ouais ouais »). Le segment est désormais retranscrit à part ;
  si rien ne revient, l'assistante dit tout de suite « Pardon, je n'ai pas bien entendu »,
  et plus jamais « Vous êtes toujours là ? » à quelqu'un qui vient de parler.
  `RATTRAPAGE_PAROLE=off` le retire.
- **« Je vérifie tout de suite. » est suivi d'une vérification.** 8 relances venaient d'une
  annonce restée sans outil. Le modèle est relancé 1,5 s après, au lieu de laisser
  l'appelant huit secondes dans le silence.
- **Ce qui a été dit une fois est acquis** : changer de jour ne fait plus redemander l'heure
  ni le nombre de personnes. Au banc, sur le modèle de production : de 4/10 à 8/10 sur le
  pire cas, 10/10 sur les trois autres.
- **Appel masqué** : l'assistante demande un numéro de rappel avant de transmettre un
  message, le relit, et il figure dans l'e-mail et sur la fiche de l'appel. Pour une
  réservation, il est ajouté aux notes.
- **Les correctifs de l'admin atteignent le navigateur** : les feuilles de style portent
  l'empreinte de leur contenu. La correction des cases à cocher était en ligne, mais le
  navigateur gardait l'ancienne page.

## Non publiée — la page Carnet resOS disait faux (27/09/2026)

Deux jours de tests en échec (appels 179 et 180 compris) sans que rien ne le montre : la case
« resOS lent » et quatre jours fermés étaient cochés, mais **affichés vides**.

### Corrigé
- **Les cases à cocher de tout l'admin** perdaient leur coche : une règle CSS imposait un fond
  à tous les champs, cases comprises. Touchait aussi la case « Fermé » de la page Horaires.
- **La panne simulée ne se mêle plus aux réglages** : trois boutons toujours visibles
  (« resOS fonctionne », « en panne », « lent »), l'actif en bleu, l'état écrit en toutes
  lettres, un bandeau rouge tant qu'elle dure, et **arrêt automatique au bout de 30 min**.
- **Chaque enregistrement est confirmé** en tête de page, relu dans l'état.
- Pendant une panne simulée, la page lit le carnet fictif directement au lieu d'attendre 4 s
  à chaque rafraîchissement. Dates courtes (« ven. 2 oct. »), sources en français.

## Non publiée — resOS : bac à sable, horaires, panne (SCRUM-86, 87, 93, 25/09/2026)

### Ajouté
- **resOS en bac à sable** : un troisième carnet, « resOS — bac à sable ». On appelle le vrai
  numéro et la réservation arrive dans un faux resOS propre à l'établissement, conservé d'un
  déploiement à l'autre, sans clé ni abonnement. Tout le client resOS s'exécute.
- **Page « Carnet resOS »** dans l'admin : état de resOS, réservations à venir rafraîchies
  toutes les 5 s, journal de ce que l'assistante a demandé. En bac à sable, le super-admin
  joue le restaurant : valider ou refuser, capacité, services, jours fermés, panne ou
  lenteur simulées. Recette pas à pas : section R de `docs/RECETTE.md`.
- **Les horaires viennent de resOS** (SCRUM-86) : lus en tâche de fond, gardés 10 minutes,
  servis au prompt et au refus des créneaux fermés comme ceux saisis chez nous. Aucune
  attente pour l'appelant. La page Horaires passe en lecture seule pour ces établissements.
- **Panne de resOS** (SCRUM-87) : coupe-circuit de 60 s (pas de second blanc de 4 s dans le
  même appel), e-mail immédiat au restaurateur (un par demi-heure), et un contrôle de
  supervision « Carnet resOS », le quinzième.

## Non publiée — le carnet resOS (SCRUM-82 à 85, 25/09/2026)

Un établissement peut écrire ses réservations dans **resOS**, le logiciel de réservation du
restaurant, au lieu de notre base. resOS n'ayant ni bac à sable ni compte de test, tout est
développé contre un faux resOS calqué sur sa documentation publique (`docs/RESOS.md`).

### Ajouté
- **Un carnet par établissement** (`app/connecteurs/`) : `run_tool` parle à une interface
  commune, et le choix se fait dans la fiche de l'établissement (super-admin). Par défaut,
  et pour tout le parc existant : notre carnet, sans aucun changement.
- **resOS** : vérifier un créneau, créer, retrouver par numéro, modifier, annuler. Les
  réservations arrivent en **demandes à valider par le restaurant** (`request`, source
  `phone`), et l'assistante ne dit jamais « confirmé ».
- Tout ce qui n'est pas une réponse sûre de resOS (plus de 4 s, panne, clé absente ou
  refusée) devient un refus que le modèle relit : il **n'annonce rien** et prend un
  message. Le créneau est revérifié juste avant d'écrire, et le numéro de l'appelant est
  revérifié sur chaque réservation rendue par resOS.
- Un appel qui a réservé dans resOS garde la référence resOS (`calls.reservation_externe`)
  et compte parmi les appels avec réservation.

### À poser au déploiement
Rien pour le parc existant (migration v14 automatique). Pour un restaurant sous resOS :
`RESOS_API_KEYS=<id>=<clé>` dans le `.env`, puis « resOS » dans sa fiche.

## Non publiée — quand le GPU ne vient pas (25/09/2026)

Trois pannes de capacité chez Modal en deux jours (plus de GPU L4 en Europe : 23/09, 24/09 à
23 h 15, 25/09 à 8 h 48). Après 90 s de musique d'attente, la reprise partait vers un serveur
absent : l'appelant n'entendait plus **rien** et finissait par raccrocher (appels 158 et 159).

### Ajouté
- **Message « rappelez dans quelques minutes »** : si le GPU n'a pas répondu à la fin de
  l'attente (`MOSHI_HOLD_MAX_SECONDS`, 90 s), l'assistante s'excuse, demande de rappeler et
  raccroche. Le message est pré-rendu dans la voix de l'établissement, au même moment que
  l'accueil — c'est le seul moment où le serveur de voix est sûr de répondre. Il figure dans
  la transcription, et l'appel reste compté parmi les « Appels muets » : le filet amortit la
  panne, il ne la cache pas. `MOSHI_INDISPONIBLE_TEXT` remplace le texte.
- Le contrôle « Voix d'accueil » signale un message d'indisponibilité manquant.

### À poser au déploiement
Rien. Le message est rendu au démarrage, dès que le GPU répond (quelques secondes).

## Non publiée — ce que quatre vrais appels ont montré (20/09/2026)

Quatre appels passés le 20/09 au soir, réécoutés et relus en base (appels 138 à 141).
Rien ici ne vient d'une revue de code : ce sont quatre défauts qu'on entend.

### Corrigé
- **L'appelant qui changeait de langue n'était plus entendu du tout.** Une conversation
  commencée en français puis basculée en anglais rendait l'assistante sourde : la langue
  était tranchée une fois pour toutes et le STT verrouillé sur `fr`, où l'anglais ne
  produit rien. La langue se re-décide désormais en continu, et deux tours de parole sans
  la moindre transcription font revenir au bilingue — c'est le seul symptôme qui survive
  au verrou, puisque Deepgram verrouillé n'étiquette plus les langues.
- **L'accueil figurait deux fois** dans le contexte du modèle et dans la transcription
  rendue au restaurateur : la phrase de reprise était à la fois pré-inscrite et inscrite
  par l'agrégateur. Règle posée : on ne pré-inscrit que ce qui ne traverse pas le pipeline.
- **Un nom connu était épelé** au lieu d'être prononcé (« Is it H E L M I, like last
  time? ») : les noms tout en capitales sont remis en casse de titre, à l'écriture comme
  à la lecture, et le prompt le dit.
- **Résumé d'appel** : la colonne `calls.summary` n'avait jamais été écrite. Une phrase
  est produite après le raccroché, en tâche de fond, et remplace l'extrait brut dans la
  liste des appels et le tableau de bord. `RESUME_APPELS=0` coupe la fonction.

### À poser au déploiement
Rien d'obligatoire. `RESUME_APPELS` et `RESUME_MODEL` sont facultatifs (défauts : actif,
modèle de la conversation).

## v1.1.0 — déployée le 19/09/2026 — l'audit du 18/09/2026

Fusionnée dans `main` par la PR #96 et déployée sur le VPS le 19/09 (`scripts/deploy.sh`,
base migrée en v13).

### Pourquoi cette version
L'audit du 18/09 a relevé cinq défauts critiques : webhooks Twilio non authentifiés,
une route publique qui listait les réservations, un GPU ouvert avec la clé de
démonstration, des sauvegardes restées sur la machine, et une disponibilité toujours
« oui ». Cette version les ferme, et fait du produit un seul chemin d'appel.

### Sécurité
- **Signature Twilio** (`X-Twilio-Signature`) vérifiée sur les webhooks et la poignée de
  main du flux ; `PUBLIC_URL` ; mode `log` pour observer avant `enforce`.
- **Route publique `/tenants/{id}/reservations` supprimée.**
- **Clé privée du serveur de voix** posée au démarrage du conteneur Modal ; `modal
  deploy` refuse `public_token` ; contrôle de supervision.
- **Appels masqués** : les numéros de substitution de Twilio (`+266696687`…) ne sont plus
  pris pour un vrai numéro — tous les appels masqués partageaient leurs réservations.
- Jeton de supervision en en-tête seulement ; numéro de l'appelant tronqué dans les
  journaux ; saisies de l'admin vérifiées côté serveur (numéro E.164, dates, couverts).

### Ajouté
- **Horaires d'ouverture** par établissement, appliqués par le serveur : un créneau fermé
  est refusé avec les plages ouvertes du jour (écran « Horaires d'ouverture »).
- **E-mail au restaurateur** à chaque réservation, modification, annulation et message
  pris (SMTP générique, `SMTP_*`).
- **Nom du dernier passage** proposé au lieu d'être redemandé.
- **Copie des sauvegardes hors du serveur** (rclone), surveillée.
- Sonde de vie Docker (`HEALTHCHECK`), index SQLite v13, `ruff` et `pip-audit` en CI.
- **GPU chaud aux heures de service seulement** (`MOSHI_KEEPWARM_HEURES`), désactivé par défaut.

### Modifié
- **Un seul chemin d'appel** : Media Streams + Pipecat + Deepgram + moshi-server. Retirés :
  la boucle Gather/Say, Pocket TTS, Kyutai en PyTorch, Cartesia, l'ancienne app Modal
  (lisibles au tag `archive/moteurs-locaux`). Image 5,67 Go → 845 Mo.
- **Dépendances verrouillées** (`requirements.lock`), installées telles quelles par l'image
  et la CI.
- **Les fenêtres du tableau de bord commencent à minuit, heure de Paris** (et non plus
  UTC) : les totaux « aujourd'hui », « ce mois-ci » et les stats par jour peuvent bouger
  légèrement par rapport à v1.0.
- Coût Deepgram estimé au tarif `multi` (0,0092 $/min, borne haute) ; `docs/TARIFS.md`
  recalculé.
- « Annuler » dans l'admin annule la réservation (ligne barrée) au lieu de l'effacer.
- Supprimer un établissement supprime aussi ses messages et ses enregistrements.
- Le restaurant de démonstration n'est plus réaligné à chaque démarrage : l'admin fait
  foi (`SEED_DEMO`).
- **23 réglages atteignent enfin le conteneur** (GPU chaud, coûts, fuseau, délais…) :
  absents de `docker-compose.yml`, ils étaient sans effet même posés dans le `.env`.
- Accès SQLite hors de la boucle d'événements (appel et admin) ; tâches de fond
  retenues ; `lifespan` ; journaux loguru partout.

### À poser au déploiement
- `.env` du VPS : `PUBLIC_URL=https://app.helmane.fr`, `TWILIO_SIGNATURE=log` (48 h, puis
  retirer), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` ; le jeton
  Twilio **courant**.
- Clé du serveur de voix : `MOSHI_TTS_API_KEY` dans le `.env` local et celui du VPS,
  puis `modal deploy` (ordre dans `docs/MODAL.md`).
- `/opt/backups/backup.env` avec `RCLONE_REMOTE`, et le script de sauvegarde réinstallé.
- Dans l'admin : les horaires de chaque établissement.

## v1.0.x — août et septembre 2026 — déployé depuis `main`, sans tag

- Supervision extérieure : sonde `/supervision`, alerte GitHub Actions, relève des
  alertes Twilio (#24).
- Sauvegarde quotidienne vérifiée ; API publiée sur `127.0.0.1` seulement ; audit de
  sécurité de l'admin (#21).
- Grille tarifaire (#29), plafond mensuel qui ne coupe jamais la ligne (#31).
- RGPD : durées de conservation appliquées, droit à l'effacement (#22).
- Modification et annulation de réservation par téléphone (#33).
- Enregistrement des appels et journal de bord de l'interaction (#88).
- Messages pris pour l'équipe : la promesse de rappel laisse une trace (#32).
- Banc d'essai d'appels simultanés ; modèle de fin de tour partagé (#40).

## v1.0.0 — 2026-07-31 — Première version en production

### Pourquoi cette version
Premier jalon où le service tourne **en production, sur son propre domaine, validé par
des appels réels** : `https://app.helmane.fr`, sur un VPS parisien qui survit au reboot,
avec la marque Helmane. Les versions précédentes étaient des étapes techniques.

### Ajouté
- **Plateforme admin v3** : coquille à barre latérale, vue du parc et écran « Santé &
  coûts » pour le super-admin, salle de contrôle par établissement. Tout ce qui est
  affiché est mesuré — aucune métrique inventée.
- **Voix par établissement** (migration v5) : catalogue fermé de 7 voix françaises
  choisies à l'écoute, servies par le serveur Modal. La liste est fermée parce qu'une
  voix inconnue n'est PAS refusée par moshi-server : elle est remplacée en silence.
- **Mesure du blanc ressenti** tour par tour (migration v4), stockée en base — les
  journaux de conteneur, eux, repartent de zéro à chaque déploiement.
- **Numéro de l'appelant** enregistré (migration v3).
- **Domaine et HTTPS** : Caddy accepte plusieurs noms d'hôte, ce qui permet de basculer
  de domaine sans fenêtre de coupure sur le webhook Twilio.

### Corrigé
- **Panne de production** : un `reasoning` passé en mot-clé nu levait un `TypeError`
  dans le SDK OpenAI et rendait TOUS les appels muets. Le bon passage est `extra_body`.
- **Blanc de 6 s** avant chaque appel d'outil : le raisonnement de Gemini 2.5, actif par
  défaut. Coupé (`LLM_REASONING=off`) — 6,16 s → 0,59 s mesurés.
- **Coupures sur bruit** : Pipecat ouvrait un tour sur VAD *ou* transcription ; un souffle
  tranchait la phrase et rien ne repartait, d'où les « allô » du client
  (`INTERRUPTION=mots`).
- **Fuite entre établissements** : le nom des autres enseignes apparaissait dans les
  lignes de réservation d'un restaurateur après une édition.
- Relance incongrue après un « au revoir » : l'assistante raccroche désormais.

### Réglages figés après validation à l'oreille
`DEEPGRAM_MODEL=nova-3` (noms propres), `VAD_STOP_SECS=0.5`, `INTERRUPTION=mots`,
`LLM_REASONING=off`. Blanc médian mesuré : **1,16 s** (p90 1,58 s).

### Mesuré
Coût par appel : **11,4 ¢** en conditions réelles. 209 tests, aucun appel réseau.

---

## Archive — branche `claude/moshi-gpu-980ti-0w8lsv` (abandonnée) — Pocket TTS sur GPU

### Pourquoi
Sur CPU, `french_24l` met 5-10 s à produire son premier morceau → voix saccadée. Un
GPU (même une GTX 980 Ti / Maxwell) rend la génération temps réel (< 1 s).

### Ajouté
- `_select_device()` dans `pocket_tts.py` : `POCKET_TTS_DEVICE=auto` (défaut : GPU si
  dispo, sinon CPU) / `cuda` / `cpu`. Le modèle (`nn.Module`) est déplacé sur le GPU
  via `.to(device)` avant la préparation de l'état de voix.
- `api/Dockerfile.gpu` : PyTorch **2.5.1 + CUDA 12.1** épinglé — dernière lignée
  compatible Maxwell (sm_52) satisfaisant pocket-tts (>=2.5).
- `docker-compose.gpu.yml` : surcouche réservant un GPU NVIDIA + `POCKET_TTS_DEVICE=cuda`.
  Lancement : `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build`.
- `POCKET_TTS_DEVICE` dans le compose de base et `env.example` ; `docs/GPU.md`
  (prérequis nvidia-container-toolkit, lancement, vérification, note sur le 1.6B).
- 4 tests de sélection de device. 53 tests au total, toujours zéro appel réseau.

---

## v0.2.0 — 2026-07-14 — Pipeline vocal temps réel + voix française fiable

Point stable pour un premier client. Ce qui marche de bout en bout :

- **Routage multi-tenant** par numéro Twilio appelé, avec réalignement automatique du
  tenant de démo sur `TWILIO_NUMBER` au démarrage (fin du « ce numéro n'est pas encore
  configuré » quand un mauvais numéro s'était figé dans le volume Docker).
- **Mode `gather` (défaut, recommandé sur CPU)** : voix **neuronale** Amazon Polly
  française (Léa) via `<Say voice="Polly.Lea-Neural">` — naturelle, incluse dans Twilio,
  zéro latence, zéro clé. Surchargeable par `TWILIO_VOICE`.
- **Mode `stream`** : pipeline Pipecat temps réel (Deepgram STT + LLM OpenRouter +
  Pocket TTS / Cartesia). Voix Kyutai « Pocket TTS » branchée.
- **LLM** OpenRouter avec function calling (`check_availability`, `create_reservation`).

**Limite connue, cause de la voix saccadée en `stream` :** Pocket TTS français
(`french_24l`) sur **CPU** met 5–10 s à produire son premier morceau, au-delà du seuil
de Pipecat → l'audio est haché ou perdu. Sur CPU, utiliser `VOICE_MODE=gather` (Polly)
ou `TTS_PROVIDER=cartesia`. Le support **GPU** (qui rend Pocket TTS temps réel) est la
suite, sur une branche dédiée.

---

## 2026-07 — Voix Kyutai (Pocket TTS) dans le pipeline streaming

### Pourquoi
La voix du mode `gather` est le TTS robotique de Twilio. L'utilisateur veut la voix
de la famille Unmute (Kyutai). Kyutai TTS 1.6B (la voix exacte d'unmute.sh) exige un
GPU ; **Pocket TTS** (kyutai-labs, MIT, 100 M params) offre la même famille de voix
en tournant sur **CPU** — dont la voix `estelle`, littéralement un échantillon du
site Unmute.

### Ajouté
- `api/app/voice/pocket_tts.py` : `PocketTTSService(TTSService)` — service TTS Pipecat
  basé sur Pocket TTS. Chargement du modèle + voix en singleton (une fois par process),
  génération streaming (`generate_audio_stream`) offloadée en thread, resample vers le
  8 kHz Twilio, sérialisée par un lock (modèle non thread-safe). Voix préréglée
  (`estelle`, défaut) ou clonage depuis un extrait audio (`POCKET_TTS_VOICE=chemin/url`).
- `bot.build_tts()` : sélecteur `TTS_PROVIDER` — **`pocket` par défaut** (voix Kyutai,
  CPU, sans clé), `cartesia` en alternative API.
- `pocket-tts[audio]` dans requirements ; `libsndfile1` dans le Dockerfile (soundfile) ;
  `TTS_PROVIDER`/`POCKET_TTS_VOICE`/`POCKET_TTS_LANGUAGE`/`HF_HOME` dans compose et env.
- 9 nouveaux tests (`api/tests/test_pocket_tts.py`, modèle mocké) : résolution de voix,
  frames audio produites, gestion d'erreur, singleton, sélecteur `build_tts`. 45 tests
  au total, toujours zéro appel réseau.

### Notes
- Le français impose la variante `french_24l` (bug attrapé en test réel : `french`
  seul lève une ValueError côté pocket-tts).
- Limite assumée phase A : génération TTS sérialisée (faible simultanéité). Le 1.6B GPU
  reste la cible phase B pour la qualité maximale et la concurrence.

---

## 2026-07 — Bascule du LLM vers OpenRouter (choix libre du modèle)

### Pourquoi
Blocage de facturation côté compte Anthropic (compte classé « Team », questionnaire
Trust & Safety requis avant tout achat de crédits). OpenRouter donne accès à
n'importe quel modèle (Claude, GPT, Gemini, Llama, Mistral, DeepSeek...) avec une
seule clé, un onboarding paiement plus simple, et surtout des **modèles gratuits
avec function calling** (`openrouter/free`) — débloque les tests immédiatement sans
dépenser, tout en donnant la liberté de choix de modèle.

### Modifié
- `api/app/llm.py` : `anthropic` → `openai` (`AsyncOpenAI` pointé sur
  `https://openrouter.ai/api/v1`), boucle d'outils réécrite au format Chat
  Completions (function calling OpenAI : `tool_calls`, arguments JSON en chaîne).
  `MODEL` par défaut : `openrouter/free`. Invariant conservé : l'historique retourné
  ne contient jamais le message système (ré-injecté à chaque appel) — **aucun
  changement dans `main.py`**
- `api/app/voice/bot.py` : `AnthropicLLMService` → `OpenAILLMService` (pipecat,
  pointé sur OpenRouter) — seul le bloc de construction du service change, le reste
  du pipeline (contexte, VAD, function calling) était déjà écrit de façon neutre
- `api/app/requirements.txt` : `anthropic` → `openai`, extra pipecat
  `[anthropic,...]` → `[openai,...]`
- `env.example`, `docker-compose.yml`, `api/tests/conftest.py` : `ANTHROPIC_API_KEY`
  → `OPENROUTER_API_KEY` (+ `OPENROUTER_BASE_URL`, `OPENROUTER_SITE_URL`,
  `OPENROUTER_APP_NAME` optionnels)
- Tests : `TestLLMToolLoop` réécrite au format OpenAI (2 nouveaux tests : schéma
  d'outils, robustesse aux arguments JSON malformés du modèle) — 36 tests au total,
  toujours zéro appel réseau. `test_voice_stream.py` inchangé (déjà neutre vis-à-vis
  du fournisseur LLM)

---

## 2026-07 — Phase 2A : voix temps réel (Twilio Media Streams + Pipecat)

### Ajouté
- **Mode `VOICE_MODE=stream`** : pipeline audio streaming, latence ~1 s, barge-in
  - `api/app/voice/bot.py` : pipeline Pipecat 1.5 (Deepgram STT fr → Claude + outils
    → Cartesia TTS fr), VAD Silero + smart-turn v3, raccrochage auto si identifiants
    Twilio présents
  - `POST /twilio/voice` renvoie `<Connect><Stream>` en mode stream (tenant transmis
    via `<Parameter To>`)
  - `WS /ws/voice` : poignée de main Media Streams, résolution du tenant, garde-fous
    (tenant inconnu → 1008, protocole invalide → 1002, crash pipeline → 1011)
- Cerveau partagé entre les deux modes : `llm.run_tool` (ex-`_run_tool`), mêmes
  `TOOLS` et prompt système
- 17 nouveaux tests (`api/tests/test_voice_stream.py`) : TwiML stream, WebSocket,
  outils partagés, pont Pipecat — LLM et bot mockés, zéro réseau
- `/health` expose `voice_mode` ; `tests/test_e2e.sh` s'adapte au mode du serveur
- Docker : `pipecat-ai[anthropic,cartesia,deepgram,silero]~=1.5.0`, `libgomp1`,
  variables `VOICE_MODE`/`PUBLIC_WS_URL`/`DEEPGRAM_*`/`CARTESIA_*` dans compose et env

### Inchangé
- Mode `gather` par défaut : fonctionne sans clés Deepgram/Cartesia, aucun test cassé

---

## 2026-07 — Pivot SaaS : cerveau multi-tenant, abandon de Moshi (phase 1)

Refonte complète orientée produit SaaS (voir ROADMAP.md et ARCHITECTURE.md).

### Ajouté
- **Multi-tenant** : `api/app/tenants.py` — routage par numéro Twilio appelé (`To`),
  base de connaissances, langue et message d'accueil par commerce (SQLite)
- **LLM Claude** : `api/app/llm.py` — API Anthropic avec function calling
  (`check_availability`, `create_reservation`), KB du tenant en prompt système,
  mémoire de conversation par appel (`CallSid`)
- **Réservations SQLite** : `api/app/reservations.py` réécrit (fichier JSON → SQLite,
  rattachement au tenant), endpoint `GET /tenants/{id}/reservations`
- `ROADMAP.md` (phases 1 → 4) et `ARCHITECTURE.md`
- Suite de tests réécrite : 17 tests, LLM mocké (`api/tests/`)

### Supprimé
- Service **Moshi** (`moshi/`, `MOSHI_INTEGRATION.md`) et la réservation GPU du
  docker-compose : modèle speech-to-speech incontrôlable pour un assistant métier et
  coût GPU fixe — remplacé par des APIs cloud (justification dans ARCHITECTURE.md)
- `api/app/rag.py` (stub) : la KB tenant tient dans le prompt système ; un vrai RAG
  vectoriel est planifié en phase 4 quand les KB grossiront

### Modifié
- `api/app/main.py` : webhooks Twilio branchés sur le LLM (l'appel placeholder Moshi
  qui ne fonctionnait pas est supprimé), gestion d'erreur polie, échappement XML
- `docker-compose.yml` : 2 services (api + caddy), plus de GPU, volume de données
- `env.example` : `ANTHROPIC_API_KEY` + `LLM_MODEL` remplacent les variables Moshi
- `README.md` : pitch SaaS, quickstart sans GPU
- `tests/test_e2e.sh` : adapté au routage multi-tenant

---

## Historique — Nettoyage et optimisation (prototype Moshi)

- Suppression de `README.txt` obsolète, imports inutilisés nettoyés
- Refactorisation de `main.py` (fonctions `_call_moshi_api`, `_process_user_message`)
- Voir `git log` pour le détail du prototype initial basé sur Moshi/Vast.ai
