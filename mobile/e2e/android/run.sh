#!/usr/bin/env bash
# Uses the real app on an Android phone: signs in, loses the connection, takes an item with a
# photo, gets closed, and comes back online. Then the server has to know about it.
#
# Needs a phone or an emulator, the system from docker-compose.yml, and Maestro.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$PATH:$HOME/.maestro/bin"

APP=io.github.yashchandak101.kitroom
APK=../../android/app/build/outputs/apk/release/app-release.apk
mkdir -p results

flow() {
  maestro test --test-output-dir results --env "CODE=$CODE" "$1"
}
# On the phone, "localhost" is this computer. Taking that away is like losing the connection.
online() {
  adb reverse tcp:8000 tcp:8000
  adb reverse tcp:8333 tcp:8333
}
offline() {
  adb reverse --remove-all
}
# Only what's about our app. The phone itself writes hundreds of lines a second.
keep_log() {
  adb logcat -d -b main,system,crash ReactNativeJS:V ReactNative:V SoLoader:W AndroidRuntime:E \
    ActivityManager:W ActivityTaskManager:W "*:S" > results/logcat.txt
}
trap 'keep_log || true' EXIT

# On a slow computer, "System UI isn't responding" can cover the app.
adb shell settings put global hide_error_dialogs 1
adb install -r "$APK"
read -r ID CODE < <(python3 server.py new-item)

online
flow sign-in.yaml
offline
flow take-offline.yaml
python3 server.py expect "$ID" AVAILABLE
adb shell am force-stop "$APP"
online
flow back-online.yaml
python3 server.py expect "$ID" CHECKED_OUT --photos 1
