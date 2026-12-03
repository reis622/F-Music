# F-Music

Android müzik oynatıcı (Kivy / python-for-android). YouTube araması ve LRCLIB sözleri içerir.

Paket adı: `org.muzik.oynatici` (cihazdaki kurulumlarla uyum için değiştirilmedi).
Sürüm: 1.5.14 (versionCode 40).

## Derleme

Linux'ta Buildozer, Python 3, JDK 17 ve Android SDK gerekir.

```bash
# örnek ortam
# export JAVA_HOME=/path/to/jdk17
# export PATH="$JAVA_HOME/bin:$PATH"
# pip install buildozer
cd app
# veya repo kökünden:
../build.sh
```

`build.sh` p4a bildirim şablonuna `mediaPlayback` servis tipini ekler, ardından `buildozer android debug` çalıştırır.
