#!/usr/bin/env bash
# Fabrique la clé de signature de l'application Android (docs/ANDROID.md). À lancer par Helmi,
# une seule fois : keytool demande un mot de passe, que ce script ne voit pas et n'écrit pas.
set -euo pipefail

fichier="${1:-$HOME/helmane-android/helmane.keystore}"
if [ -e "$fichier" ]; then
  echo "La clé existe déjà : $fichier. La remplacer rendrait l'application impossible à mettre à jour." >&2
  exit 1
fi
(umask 077; mkdir -p "$(dirname "$fichier")"
 keytool -genkeypair -keystore "$fichier" -alias helmane -keyalg RSA -keysize 4096 \
   -validity 10000 -dname "CN=Helmane"
 base64 -w0 "$fichier" > "$fichier.base64")
echo
echo "Clé écrite : $fichier — à sauvegarder ailleurs que sur cet ordinateur, avec son mot de passe."
echo "Secret GitHub ANDROID_CLE : le contenu de $fichier.base64 (à effacer ensuite)."
echo "Empreinte à poser dans ANDROID_EMPREINTES (publique) :"
keytool -list -v -keystore "$fichier" -alias helmane | sed -n 's/.*SHA256: //p' | head -1
