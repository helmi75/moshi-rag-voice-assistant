#!/usr/bin/env bash
# Installe et ouvre les deux variantes de l'application sur un téléphone simulé, et photographie
# l'écran. Joué par .github/workflows/android.yml ; demande un SDK Android et KVM.
#   essai_android.sh <dossier des apk> <dossier des captures>
set -euo pipefail
apks=$1; captures=$2; mkdir -p "$captures"
sdk="$ANDROID_HOME/cmdline-tools/latest/bin"
image="system-images;android-34;google_apis;x86_64"   # cette image contient Chrome
# Sans cela, avdmanager range l'appareil sous ~/.config et l'émulateur le cherche ailleurs.
export ANDROID_AVD_HOME="$HOME/.android/avd"; mkdir -p "$ANDROID_AVD_HOME"
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"

# Aucune licence n'est acceptée ici : si l'une manque sur la machine, on échoue.
"$sdk/sdkmanager" --install emulator "$image" < /dev/null > /dev/null
echo no | "$sdk/avdmanager" create avd -n essai -k "$image" -d pixel_6 --force > /dev/null
emulator -avd essai -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect > "$captures/emulateur.log" 2>&1 &
emulateur=$!
trap 'adb emu kill >/dev/null 2>&1 || true' EXIT
sleep 15
kill -0 "$emulateur" || { cat "$captures/emulateur.log"; exit 1; }
timeout 300 adb wait-for-device shell 'while [ -z "$(getprop sys.boot_completed)" ]; do sleep 2; done'
# Sans cela, Chrome s'ouvre sur son écran de bienvenue, qui cache le nôtre.
adb shell 'echo "chrome --disable-fre --no-default-browser-check --no-first-run" > /data/local/tmp/chrome-command-line'
adb shell am set-debug-app --persistent com.android.chrome

for variante in production:fr.helmane.app preproduction:fr.helmane.app.preprod; do
  nom=${variante%%:*}; paquet=${variante#*:}
  adb install -r "$(find "$apks" -name "app-$nom-debug.apk")"
  adb logcat -c
  adb shell am start -W -n "$paquet/com.google.androidbrowserhelper.trusted.LauncherActivity"
  sleep 25
  adb exec-out screencap -p > "$captures/$nom.png"
  adb logcat -d > "$captures/$nom.log"
  if grep -A3 "FATAL EXCEPTION" "$captures/$nom.log" | grep -q "$paquet"; then
    echo "$nom : l'application a planté à l'ouverture"; exit 1
  fi
  adb shell dumpsys activity activities | grep -m1 "ResumedActivity" | tee "$captures/$nom.txt"
  grep -q "$paquet\|com.android.chrome" "$captures/$nom.txt"
  adb shell am force-stop "$paquet"; adb shell am force-stop com.android.chrome
done
