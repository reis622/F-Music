# F-Music

Android music player (Kivy / python-for-android) — Android müzik oynatıcı.

- Search and play music from YouTube (via yt-dlp), synced lyrics from LRCLIB, queue, radio mode, equalizer, sleep timer, local files, downloads, many themes.
- Package: `org.muzik.oynatici` · Version 1.5.15 (versionCode 41)
- Language: Turkish UI with English translations.

## Build

Linux, Python 3, JDK 17 and the Android SDK/NDK are required.

```bash
pip install buildozer cython
cd app && buildozer android debug     # or: ./build.sh
```

`build.sh` patches the p4a manifest template (mediaPlayback foreground service type, optional microphone feature) before calling buildozer.

## Anti-features

Uses YouTube through yt-dlp and lrclib.net: F-Droid anti-feature `NonFreeNet`. No ads, no analytics, no tracking SDKs.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE). Third-party fonts (SIL OFL 1.1), Phosphor icons (MIT) and other credits are in [CREDITS.md](CREDITS.md).
