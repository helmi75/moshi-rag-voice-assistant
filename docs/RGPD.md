# Données personnelles — registre et obligations (#22)

> **Base de travail, pas un avis juridique.** Ce document décrit exactement ce que le
> logiciel fait des données ; les qualifications (rôles, bases légales, durées) sont des
> propositions à faire valider avant de signer un premier restaurant.
>
> Dernière vérification technique : **30/08/2026**.

## 1. Qui fait quoi

| Rôle | Qui | Sur quoi |
|---|---|---|
| **Responsable de traitement** | Le restaurant client | Les données de SES clients : appelants, réservations |
| **Sous-traitant** | Helmane | Traite ces données pour le compte du restaurant, sur ses instructions |
| **Responsable de traitement** | Helmane | Les comptes de l'admin (`users`) : ses propres clients |

➡️ **Conséquence directe** : un **contrat de sous-traitance** (article 28) doit être signé
avec chaque restaurant **avant** le premier appel. Sans lui, le restaurateur est en
infraction et Helmane aussi. C'est le seul point de ce document qui bloque une signature.

## 2. Registre des traitements

| Traitement | Données | Base légale proposée | Durée |
|---|---|---|---|
| Prise de réservation par téléphone | Nom, téléphone, date, heure, couverts, demandes particulières | Exécution du contrat entre le restaurant et son client | **365 j** après la date de réservation |
| Journal des appels (qualité, facturation) | Numéro appelant, horodatage, durée, coût | Intérêt légitime du restaurant (preuve, qualité de service) | Numéro : **90 j** · ligne anonymisée : conservée |
| Transcription de conversation | Contenu intégral de ce que dit l'appelant | Intérêt légitime (diagnostic technique) | **30 j** |
| **Enregistrement audio** (#88) | **La voix** de l'appelant et celle de l'assistante, deux pistes séparées. **L'appelant peut s'y opposer en cours d'appel** (ASSISTANTE-202) : il le dit, l'audio cesse d'être écrit aussitôt, ce qui précède est gardé (il avait entendu la mention), l'instant du refus est noté au journal de l'appel et sur sa fiche. La transcription et le journal de bord continuent | Intérêt légitime : diagnostiquer et corriger la qualité de l'interaction | **30 j, et jamais plus que la transcription** |
| **Message vocal laissé pendant une panne** (ASSISTANTE-118) | La voix de l'appelant, qui dicte lui-même son message après l'annonce « laissez votre nom, votre numéro et votre demande » | Intérêt légitime du restaurant : rappeler le client que l'assistante n'a pas pu servir | Comme un enregistrement d'appel : **30 j**. Enregistré par Twilio, **rapatrié chez nous puis effacé de chez Twilio** dès qu'il est prêt (`app/repondeur.py`) |
| **Demande de rappel laissée sur le site** (ASSISTANTE-119) | Le numéro saisi par le visiteur, l'heure, ce que l'appel est devenu. Hors de la plage de rappel (ASSISTANTE-125), personne n'est appelé : le numéro est envoyé par e-mail à Helmane, qui rappelle lui-même. **Responsable : Helmane** (ce n'est pas la donnée d'un restaurant client) | Consentement : le visiteur saisit lui-même son numéro pour être rappelé | **30 j** (`RETENTION_RAPPEL_JOURS`) ; l'appel lui-même suit les lignes ci-dessus |
| **Démonstration personnalisée** (ASSISTANTE-139) | Le nom et la ville d'un restaurant démarché, l'adresse de son site et ce que ce site public dit de lui (adresse, téléphone du restaurant, carte, horaires…), avec la phrase-source de chaque information. Aucune donnée d'un client final ; le téléphone relevé est celui de l'établissement, publié par lui. **Démo 5 (ASSISTANTE-145)** : le portable du gérant rappelé en rendez-vous, saisi par Helmi devant lui, et son appel d'essai (journal, transcription, enregistrement annoncé au décroché, réservation d'essai) restent dans l'établissement d'essai et s'effacent avec lui ; le numéro n'est gardé nulle part ailleurs (ni journal applicatif complet : deux chiffres seulement). **Responsable : Helmane**. Sources : le site du restaurant et, en préproduction, sa **fiche Google Maps** (ASSISTANTE-189, `app/fiche_maps.py` ; gosom). De la fiche, **seuls** le nom, la catégorie, l'adresse, le téléphone, le site, les horaires, la description et l'accessibilité de l'établissement sont lus ; **aucune donnée de personne n'est gardée** : ni avis, ni nom ou photo de leurs auteurs, ni propriétaire, ni e-mail (les colonnes du CSV de gosom qui les portent ne sont jamais copiées, ni journalisées, ni mises en base). gosom n'écrit rien sur disque (`tmpfs`) et la recherche y est effacée juste après la lecture, même en cas d'échec | Intérêt légitime : préparer un rendez-vous commercial avec une information que l'établissement a lui-même publiée | **30 j** (`RETENTION_DEMO_JOURS`), puis effacement automatique de la ligne et de l'établissement d'essai (`app/demos.py`, appelée par la purge) ; effacement manuel possible à tout moment depuis l'admin |
| **Traces de la recette d'appels** (ASSISTANTE-192) | La liste des scénarios joués par la recette automatique, la conversation complète de chacun et, pour les vrais appels, l'audio de l'établissement d'essai. Le client est **simulé** et sa voix de **synthèse** : aucune donnée personnelle. **Responsable : Helmane**. Fichiers audio sous `RECETTE_ARCHIVE_DIR`, sous un nom aléatoire | Intérêt légitime : relire ce que la recette a vérifié après le déploiement | **30 j** (`RETENTION_RECETTE_JOURS`), puis effacement automatique des lignes et des fichiers (`app/recettes_archive.py`, appelée par la purge) | 
| **Message écrit depuis le site** (ASSISTANTE-185) | Nom, e-mail, téléphone et établissement (facultatifs pour les deux derniers), texte libre, heure. Aucune adresse IP n'est stockée. Lu dans l'admin par le super-admin ; une alerte e-mail à Helmane ne porte aucune donnée du visiteur dans son sujet. **Responsable : Helmane** | Consentement : le visiteur écrit lui-même pour qu'on lui réponde | **365 j** (`RETENTION_CONTACT_JOURS`) |
| **Commande à emporter** (ASSISTANTE-208) | Nom, numéro de l'appelant (ou numéro dicté si l'appel est masqué), plats, notes, heure de retrait, montant. Aucune donnée de paiement : le client règle sur place. Éteint par défaut, allumé établissement par établissement | Exécution du contrat entre le restaurant et son client | Comme une réservation (`RETENTION_RESERVATION_JOURS`), comptée depuis le jour du retrait |
| **Table d'une réservation** (ASSISTANTE-214) | La ou les tables d'une réservation, l'heure d'arrivée et de départ notées par le restaurant. Des clients sans réservation ne laissent qu'une heure de fin sur la table, sans nom | Exécution du contrat entre le restaurant et son client | Celle de la réservation (`RETENTION_RESERVATION_JOURS`) : effacé avec elle, par la purge comme par l'effacement d'un numéro |
| **SMS de confirmation de réservation** (ASSISTANTE-154) | Le numéro de l'appelant (celui que le réseau a présenté, mobile français seulement), nom, date, heure et couverts de la réservation, envoyés dans le texte du SMS. **Rien de nouveau n'est conservé** chez nous : le numéro et la réservation le sont déjà (lignes ci-dessus) ; seul le coût de l'envoi (`calls.cout_sms`) s'ajoute à la fiche de l'appel. Le journal de l'application n'en garde que les deux derniers chiffres du numéro, jamais le texte. **Sous-traitant : Twilio** (traité aux États-Unis, § 5). Éteint par défaut, allumé par l'exploitant établissement par établissement | Exécution du contrat entre le restaurant et son client : confirmer la réservation qu'il vient de demander | Aucune conservation propre ; Twilio garde ses journaux de messages selon sa propre durée (à relever avant l'allumage en production) |
| **Journaux du conteneur, sauvegardés avant un déploiement** (ASSISTANTE-176) | Ce que l'application écrit dans ses journaux, numéros d'appelants et extraits compris | Intérêt légitime : comprendre une panne après le remplacement du conteneur | **14 j**, sur le serveur, lisibles par root seul (`/opt/journaux`, `scripts/deploy.sh`) ; purgés chaque nuit (`scripts/backup-db.sh`) |
| **Notifications sur le téléphone du restaurateur** (ASSISTANTE-219) | L'adresse d'envoi donnée par son navigateur, deux clés de chiffrement, le type d'appareil (« Android, Chrome »), la date du dernier envoi. Le message dit le jour, l'heure et le nombre de couverts ou d'articles, **jamais le nom, le numéro ni les propos d'un client** (`test_application.py`) ; il passe **chiffré** par le service du navigateur (Google pour Chrome). **Responsable : Helmane** | Consentement : l'utilisateur active lui-même, appareil par appareil | Jusqu'au retrait, à la déconnexion depuis l'appareil, au changement de mot de passe ou à la suppression du compte |
| Comptes de l'admin | E-mail, empreinte du mot de passe | Exécution du contrat Helmane ↔ restaurant | Durée du contrat |

Durées réglables : `RETENTION_TRANSCRIPT_JOURS`, `RETENTION_NUMERO_JOURS`,
`RETENTION_RESERVATION_JOURS`, `RETENTION_ENREGISTREMENT_JOURS`.

⚠️ **La voix ne survit jamais à sa transcription.** `jours_enregistrement()` applique un
`min()` avec la durée du transcript : un réglage distrait ne peut pas garder l'audio plus
longtemps que le texte qu'il a produit. C'est un invariant vérifié par un garde-fou de
mutation, pas une intention.

**Telegram** (alertes d'exploitation, ASSISTANTE-161) reçoit le nom de l'établissement et
le motif d'une panne, aucune donnée d'appelant : ni numéro, ni transcription, ni voix.
Le destinataire est l'exploitant seul.

**Réplique de la base** (Litestream, ASSISTANTE-158) : si Helmi l'active, une copie
continue de la base, donc de **tout** son contenu (réservations, noms et numéros des
appelants, transcriptions), vit sur un stockage objet que Helmi choisit ; la région UE
est exigée, et le fournisseur est à nommer ici à l'ouverture. Une donnée purgée de la base
(`rgpd.py`) reste dans l'historique de la réplique tant que dure sa rétention
(`retention: 168h`, soit sept jours). Chiffrement côté fournisseur : à vérifier à l'ouverture,
Litestream ne chiffre pas lui-même. Sans stockage configuré, aucune copie ne quitte le
serveur.

**Sentry** (erreurs de l'application, ASSISTANTE-163) reçoit l'établissement, l'identifiant
d'appel Twilio (`CA…`) et la pile d'erreur ; ni numéro (remplacé par `[numéro]` dans tout
message), ni transcription, ni voix, ni corps de requête, ni cookie, ni variable locale.
Les secrets présents dans l'environnement sont masqués. Sans `SENTRY_DSN`, rien ne part.
Durée de conservation chez Sentry : à relever par Helmi à l'ouverture du compte, avec la
date ; la région UE se choisit à la création du compte (Helmi).

## 3. La purge est appliquée, pas seulement écrite

Une durée de conservation qu'aucun code n'applique est **pire** que pas de durée : elle
donne une réponse fausse à qui la demande.

- `api/app/rgpd.py` purge automatiquement, **toutes les 24 h**, dès le démarrage ;
- les appels sont **anonymisés**, pas supprimés : le numéro et la transcription partent,
  la date, la durée et le coût restent. L'appel reste comptable — le compteur de forfait
  (#31) compte des lignes dans `calls` — mais l'appelant redevient inconnu ;
- les réservations sont supprimées, sur la **date** de la table et non sa création : une
  réservation prise six mois à l'avance ne disparaît pas avant d'avoir eu lieu ;
- **les enregistrements audio sont effacés du disque**, pas seulement oubliés en base. La
  purge est pilotée par la base — on demande à SQLite quels appels ont expiré, puis on
  reconstruit les chemins côté serveur. Balayer le dossier serait plus court et plus
  dangereux : on effacerait ce qui s'y trouve, y compris ce qu'on n'y a pas mis. Un
  balayage complémentaire ramasse les **orphelins**, ces fichiers dont plus aucune ligne
  ne parle — ce qui arrive après une restauration de sauvegarde ;
- **le journal de bord tombe avec le transcript** : il en cite des extraits, il ne doit
  pas lui survivre sous une autre forme ;
- **la supervision vérifie que la purge tourne** (`/supervision`, contrôle « Purge des
  données personnelles »). Deux cycles manqués = `panne`, donc alerte.

## 4. ⚠️ Des données sensibles transitent

**Une allergie alimentaire est une donnée de santé** (article 9). Ce n'est pas une
hypothèse :

- le champ « demandes particulières » d'une réservation est un texte libre ;
- le mot « allergie » est explicitement **renforcé** dans le vocabulaire Deepgram
  (`voice/bot.py`) — le produit est conçu pour l'entendre ;
- depuis #88, **l'enregistrement audio conserve en outre la voix elle-même**, qui est une
  donnée biométrique potentielle. C'est la raison de la durée courte et du plafonnement
  par la transcription ;
- la transcription conserve tout ce que l'appelant a dit.

Le prompt système interdit déjà à l'assistante de **garantir** quoi que ce soit sur les
allergènes, ce qui limite le risque sanitaire — mais pas la collecte. À arbitrer avec le
conseil juridique : consentement explicite, ou durée de conservation raccourcie pour ce
champ, ou refus de collecter.

## 5. ⚠️ Le traitement n'est pas européen, contrairement à ce qu'on croyait

Le ticket #22 indiquait « hébergement en Europe (déjà le cas) ». **C'est vrai du stockage,
faux du traitement.** Vérifié dans le code le 30/08/2026 :

| Fournisseur | Rôle | Où |
|---|---|---|
| Hostinger | VPS, base de données **et enregistrements audio** | 🇫🇷 Paris — vérifié |
| **Mistral (Voxtral)** | **Synthèse vocale depuis le 28/09/2026 : reçoit le texte que dit l'assistante** — qui peut contenir le nom du client, sa date, son numéro relu | 🇫🇷 société française ; lieu de traitement **non écrit dans le DPA**, à lire sur la liste de ses sous-traitants (`trust.mistral.ai/subprocessors`, page non lisible sans navigateur) — voir § 5 bis |
| **Deepgram** | **Transcription : reçoit l'audio de la conversation** | 🇺🇸 endpoint par défaut, **aucune région EU configurée** |
| **OpenRouter → Google** | **LLM : reçoit le texte de la conversation** | 🇺🇸 |
| **Twilio** | **Téléphonie : transporte l'appel** | 🇺🇸 au 04/10/2026 (`voice_region: us1`, relevé par l'API) ; 🇮🇪 Irlande pour les appels une fois le numéro basculé (ASSISTANTE-123, `docs/TWILIO_SETUP.md` § 8) — les SMS restent aux États-Unis |
| **OpenAI (GPT-Live)** | **Depuis le 04/10/2026, pour les établissements dont c'est le moteur ; depuis le 28/11/2026, c'est le moteur de tout établissement (démonstrations comprises) que l'exploitant n'a pas mis sur « Chaîne classique seule » dans la fiche (jamais le restaurateur) : reçoit TOUTE la voix du client et de l'assistante, et la conversation en texte** | 🇺🇸 ; résidence des données non vérifiée |
| Google (FCM), ou Apple, Mozilla, Microsoft selon le navigateur | Achemine les notifications du restaurateur (ASSISTANTE-219), **chiffrées de bout en bout** : il sait qu'un message part vers cet appareil et quand, pas ce qu'il dit | 🇺🇸 ; lieu de traitement non vérifié |
| Grafana Labs (Grafana Cloud) | Métriques d'exploitation (ASSISTANTE-156) : compteurs d'appels par établissement, noms des établissements, blancs, erreurs. **Aucune donnée d'appelant** — ni numéro, ni propos, ni identifiant d'appel, exigé par `tests/test_metriques.py` | Pile à créer **en région européenne** ; à vérifier à la création |


### 5 bis. Mistral, sous-traitant de la voix (ASSISTANTE-104, relevé le 27/10/2026)

Relevé sur les pages publiques de Mistral le 27/10/2026, pas sur notre compte :

| Question | Ce que dit Mistral | Source |
|---|---|---|
| Contrat de sous-traitance (DPA) | Un « Data Processing Addendum » en vigueur depuis le 27/07/2026, **incorporé par référence** au contrat : accepter les conditions de l'API l'accepte, sans signature à part | `legal.mistral.ai/terms/data-processing-addendum`, § 1(a) et 11.1 |
| Lieu de traitement | **Non écrit dans le DPA**. Il renvoie à la liste des sous-traitants ultérieurs du Trust Center | DPA, § 7.1 et annexe 1 |
| Transferts hors UE | Permis vers un pays adéquat, ou sous garanties appropriées (clauses contractuelles types) | DPA, § 8.1 |
| Conservation | « La durée du contrat » ; plus accessibles 30 jours après la fin de l'accès. Une rétention zéro existe, sur demande | DPA, annexe 1 et § 10.1, 2.3 |
| **Entraînement** | Mistral peut entraîner ses modèles sur les données **sauf si le client s'y est opposé** (« opted-out ») | DPA, § 2.3 |
| Comment s'y opposer | `admin.mistral.ai` → **Privacy** → « Anonymous improvement data » : désactiver. Réglage propre à l'API (celui de Vibe est séparé) | Centre d'aide Mistral, article du 03/09/2026 |

**Ce qu'il reste à faire, par Helmi** (son compte, sa décision) :
1. **Désactiver « Anonymous improvement data »** dans la console Mistral : le texte que dit
   l'assistante contient le nom du client et sa date. Tant que ce n'est pas fait, ce texte
   peut servir à entraîner les modèles de Mistral — à dire aux restaurateurs, ou à corriger.
2. Lire le lieu de traitement sur `trust.mistral.ai/subprocessors` et le reporter dans le
   tableau ci-dessus.
3. Ajouter Mistral à la liste des sous-traitants ultérieurs donnée aux restaurateurs (contrat
   Helmane ↔ restaurant).

Autrement dit : **le contenu des conversations quitte l'Union européenne.** Ce n'est pas
nécessairement interdit — cadres de transfert, clauses contractuelles types, Data Privacy
Framework — mais cela doit être **documenté dans le contrat de sous-traitance**, et le
restaurateur doit le savoir.

➡️ **À vérifier avant de signer** : Deepgram propose-t-il un point d'entrée européen sur
le plan payant ? Si oui, le configurer coûterait une variable d'environnement et
supprimerait le transfert le plus volumineux (tout l'audio).

## 6. Droits des personnes

| Droit | Ce qui existe aujourd'hui |
|---|---|
| Accès / portabilité | ✅ Fiche de l'établissement → « Exporter toutes les données » (`/admin/tenants/{id}/export.zip`, ASSISTANTE-155) : ZIP avec fiche, réservations (annulées comprises), appels et transcriptions, messages, comptes sans mot de passe, enregistrements. Pour la demande d'un *appelant* (et non du restaurateur), la requête SQL manuelle reste nécessaire |
| **Effacement** (art. 17) | ✅ `rgpd.effacer_appelant("+336…")` — anonymise les appels, supprime les réservations, les commandes et les messages |
| Effacement d'une demande de rappel | ✅ même fonction : `rgpd.effacer_appelant` efface aussi les lignes de `rappels` |
| Rectification | ✅ Édition d'une réservation dans l'admin |
| Opposition | ⚠️ À traiter au cas par cas avec le restaurateur |

⚠️ **Limite à annoncer honnêtement lors d'une demande d'effacement** : la fonction ne
touche ni aux journaux du conteneur (ni à leur copie d'avant déploiement, 14 jours), ni aux **sauvegardes quotidiennes**, ni au journal
d'appels de Twilio. Les sauvegardes conservent la donnée jusqu'à leur propre expiration —
**14 jours**. Une réponse qui affirmerait l'effacement immédiat et total serait fausse.

✅ **Sauf pour l'audio.** Les enregistrements ne sont **pas** sauvegardés (choix
délibéré, cf. `scripts/backup-db.sh`) : sur eux, l'effacement est donc **complet et
immédiat**. C'est la donnée la plus sensible du produit, et c'est la seule sur laquelle
on peut répondre sans réserve.

## 7. Information de l'appelant

L'appelant entend, au décroché, après l'accueil du restaurant :

> *« Je suis l'assistante vocale, cet appel est enregistré. »*

(Sans enregistrement : *« Je suis l'assistante vocale du restaurant. »*)

**Raccourcie le 28/09/2026 (SCRUM-107)** : l'ancienne mention, « Cet accueil est assuré
par un assistant vocal ; votre appel est enregistré et traité pour votre réservation »,
occupait 6 des 9 secondes de l'accueil. La nouvelle ne nomme plus de finalité : elle
renvoie de fait à l'information de second niveau (site). **À valider par Helmi, et par
un juriste avant le premier client payant.**

Le mot « enregistré » n'apparaît **que si l'enregistrement a réellement lieu** : le même
interrupteur pilote les deux (`enregistrement.actif()` exige `mention_active()`). On
n'enregistre donc jamais sans l'avoir dit — et on ne prétend jamais enregistrer sans le
faire.

**Droit d'opposition, au téléphone (ASSISTANTE-202).** L'appelant qui dit, en français ou
en anglais, qu'il ne veut pas être enregistré est entendu sur-le-champ : l'outil
`stop_recording` passe par `llm.run_tool`, et c'est le serveur (`enregistrement.refuser`)
qui arrête l'écriture de l'audio de CET appel. L'assistante ne dit « la suite de l'appel
n'est plus enregistrée » que si l'arrêt a eu lieu ; sinon elle ne prétend rien et propose
un message. Ce qui a été enregistré avant le refus est gardé, sous la durée ordinaire :
l'appelant avait entendu la mention. La transcription écrite continue, sous sa propre
durée : seul l'audio s'arrête. S'il ne veut rien laisser du tout, elle propose de laisser
un message pour être rappelé par le restaurant. Garde-fous de mutation :
`scripts/mutation_check.py`, « Refus de l'enregistrement par l'appelant ».

Deux informations, les seules qui tiennent au téléphone : il parle à une machine, et ce
qu'il dit est traité. Le détail (durées, droits, contact) relève d'une information de
second niveau, à publier sur le site.

Aucun chemin de décroché ne peut sauter cette mention : elle est composée dans
`rgpd.accueil()`, seul texte d'accueil de `voice/greeting.py` (pré-rendu comme en direct), et
**un test échoue si un nouveau chemin prononce l'accueil sans elle**.

Désactivable par `RGPD_MENTION=0` — c'est une décision juridique, pas un réglage de
confort : couper la mention sans informer autrement expose le restaurateur.

## 8. Ce qui reste à faire

| # | Action | Qui |
|---|---|---|
| 1 | **Rédiger et faire signer le contrat de sous-traitance** (art. 28) | Helmi + conseil |
| 2 | Vérifier si Deepgram offre un point d'entrée européen | Helmi |
| 3 | Trancher le sort des données de santé (allergies) | Helmi + conseil |
| 4 | Publier l'information de second niveau sur le site | Helmi |
| 5 | Outiller le droit d'accès (aujourd'hui manuel) | code |
| 6 | ⚠️ **Faire valider la formulation de la mention** | Helmi + conseil |

**Réserve sur le point 6.** La mention annonce que l'appel est enregistré « pour votre
réservation ». Or la finalité réelle de l'audio est le **diagnostic de la qualité de
l'interaction**. Nommer une finalité incomplète est un défaut de transparence au sens de
l'article 13. Formulation retenue par Helmi le 31/08/2026 pour sa brièveté — une variante
plus exacte serait « enregistré pour améliorer la qualité du service et traiter votre
réservation », au prix d'environ une seconde de plus au décroché.
