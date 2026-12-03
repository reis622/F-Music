[app]
title = F-Music
package.name = oynatici
package.domain = org.muzik
source.dir = .
source.include_exts = py,png,jpg,kv,json,ttf,txt
source.exclude_dirs = bin,.buildozer,tests,java,res,__pycache__
source.exclude_patterns = main_v1_yedek.py.txt,presplash.png,icon.png
version = 1.5.15
android.numeric_version = 41
icon.filename = %(source.dir)s/icon.png
presplash.filename = %(source.dir)s/presplash.png
android.presplash_color = #0C0C10
requirements = python3,kivy==2.3.0,pyjnius,android,openssl,certifi,yt-dlp
orientation = portrait
fullscreen = 0
android.permissions = INTERNET,READ_MEDIA_AUDIO,READ_EXTERNAL_STORAGE,(name=android.permission.WRITE_EXTERNAL_STORAGE;maxSdkVersion=28),FOREGROUND_SERVICE,FOREGROUND_SERVICE_MEDIA_PLAYBACK,POST_NOTIFICATIONS,MODIFY_AUDIO_SETTINGS,RECORD_AUDIO,WAKE_LOCK
android.api = 36
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True
android.enable_androidx = False
p4a.branch = v2024.01.21
p4a.extra_args = --native-service=org.muzik.oynatici.MuzikServis
android.add_src = java
# medya bildirimi simgeleri (res/drawable/*.xml) -> APK res/drawable; MuzikMotor.ik() getIdentifier ile bulur
android.add_resources = res/drawable:drawable
# android.extra_manifest_xml: build.sh şablona doğrudan yazar (D-2)
# extra_manifest.xml includes <uses-feature microphone required=false> (Play filter)
# For Play upload: uncomment android.release_artifact = aab and run buildozer android release with P4A_RELEASE_* env (see bottom).
android.allow_backup = False

[buildozer]
log_level = 2
warn_on_root = 0

# Debug APK: from the app/ directory, run ../build.sh or `buildozer android debug`.
# Release AAB: uncomment the next line, then export P4A_RELEASE_KEYSTORE and
# P4A_RELEASE_*_PASSWD / P4A_RELEASE_KEYALIAS in the environment (never commit them)
# and run `buildozer android release`.
# android.release_artifact = aab
# After raising android.api, if an old dist keeps the previous targetSdk, clean dists and rebuild.
