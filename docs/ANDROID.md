# L'application Android (ASSISTANTE-219)

Pour les **restaurateurs** : leurs réservations, commandes, appels et messages, et une
notification sur le téléphone à chaque nouveauté.

## Comment c'est fait

L'application (`android/`) ouvre l'admin en plein écran dans le moteur de Chrome (« Trusted Web
Activity »). Elle ne contient aucun code à nous : une page corrigée arrive au déploiement, sans
mise à jour de l'application. Conséquences : il faut Chrome (ou un navigateur équivalent) sur le
téléphone, et **sans réseau elle n'affiche rien** ; aucune donnée de client n'est gardée dessus.

| Variante | Nom | Paquet | Serveur |
|---|---|---|---|
| `production` | Helmane | `fr.helmane.app` | app.helmane.fr |
| `preproduction` | Helmane préprod | `fr.helmane.app.preprod` | preprod.helmane.fr |

Les notifications partent de `api/app/pousser.py`, au standard Web Push : elles marchent aussi
dans Chrome sans l'application. Elles ne portent **ni nom, ni numéro, ni propos d'un client**.

## Régler un serveur

1. **La clé des notifications**, une par serveur. Sans elle la page « Notifications » n'existe pas.
   Dans le dossier du serveur, ajouter au `.env` la ligne que rend cette commande, sans l'afficher :
   ```bash
   { echo; docker compose exec -T api python -m app.pousser; } >> .env
   ```
   (en préproduction : `docker compose -f docker-compose.preprod.yml exec -T api_preprod …`), puis
   relancer par le script de déploiement. Changer cette clé coupe tous les téléphones : chacun
   devra réactiver.
2. `ANDROID_EMPREINTES` : l'empreinte de la clé de signature (étape suivante). Sans elle,
   l'application marche mais garde la barre d'adresse. En préproduction, poser aussi
   `ANDROID_PAQUET=fr.helmane.app.preprod`.

## Construire

Le workflow `Android` construit à chaque changement de `android/` une version **d'essai** des deux
variantes (`helmane-android-essai`). Elle s'installe à la main sur un téléphone ; signée d'une clé
jetable, elle garde la barre d'adresse, et il faut la désinstaller avant d'en mettre une autre.

La version **signée** (`helmane-android-signee`) se lance à la main : GitHub → Actions → Android →
« Run workflow ». Il lui faut deux secrets du dépôt :

- `bash scripts/cle_android.sh`, une seule fois, par Helmi : fabrique la clé et donne l'empreinte ;
- `ANDROID_CLE` (le contenu du fichier `.base64`) et `ANDROID_CLE_MOT_DE_PASSE`.

**Perdre cette clé ou son mot de passe**, c'est ne plus pouvoir mettre à jour les applications
installées à la main. Elle se sauvegarde hors de l'ordinateur, jamais dans le dépôt, qui est public.

## Play Store

Reste à faire, par Helmi : ouvrir le compte développeur Google (payant), accepter ses conditions,
remplir la fiche (textes, captures d'un établissement d'essai, déclaration des données, compte
d'essai pour la validation) et donner l'adresse d'une politique de confidentialité, qui n'existe
pas encore. Envoyer le fichier `.aab` signé, en augmentant `versionCode` dans
`android/app/build.gradle` à chaque envoi.

Google signe lui-même les applications du Play Store avec **une autre clé** : ajouter son
empreinte (Play Console → Intégrité de l'application) à `ANDROID_EMPREINTES`, à la suite de la
nôtre, séparée par une virgule. Oubliée, la barre d'adresse réapparaît.

## Téléphone perdu

Dans l'admin, toucher son adresse en bas du menu, puis « Changer de mot de passe » : toutes les sessions se ferment et plus aucun appareil de ce
compte ne reçoit de notification.
