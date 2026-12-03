#!/bin/bash
# F-Music debug APK. Patches the p4a manifest template, then runs buildozer.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
APP="$ROOT/app"
cd "$APP"

# Prefer a local JDK/venv if the caller already set PATH; otherwise leave PATH as-is.
yama() {
  extra="$APP/extra_manifest.xml"
  for t in \
    .buildozer/android/platform/python-for-android/pythonforandroid/bootstraps/sdl2/build/templates/AndroidManifest.tmpl.xml \
    .buildozer/android/platform/build-arm64-v8a/dists/oynatici/templates/AndroidManifest.tmpl.xml \
    .buildozer/android/platform/build-x86_64/dists/oynatici/templates/AndroidManifest.tmpl.xml; do
    if [ -f "$t" ] && grep -q 'args.extra_manifest_xml' "$t"; then
      python3 - "$t" "$extra" <<'PY'
import sys
p, extra = sys.argv[1], sys.argv[2]
s = open(p).read()
q = open(extra).read().strip()
s = s.replace('{{ args.extra_manifest_xml }}', q)
open(p, 'w').write(s)
PY
    fi
    [ -f "$t" ] && sed -i 's#<service android:name="{{ name }}" />#<service android:name="{{ name }}" android:exported="false" android:foregroundServiceType="mediaPlayback" />#' "$t"
    if [ -f "$t" ] && ! grep -q 'android.hardware.microphone' "$t"; then
      python3 - "$t" <<'PY'
import sys
p=sys.argv[1]; s=open(p).read()
feat='    <uses-feature android:name="android.hardware.microphone" android:required="false" />'
needle='<uses-feature android:glEsVersion="0x00020000" />'
if 'android.hardware.microphone' not in s and needle in s:
    open(p,'w').write(s.replace(needle, needle + "\n" + feat, 1))
PY
    fi
  done
}
yama
yes | buildozer android debug
