#!/usr/bin/env python3
"""Patch a python-for-android AndroidManifest template for F-Music.

Usage: patch_p4a_manifest.py <AndroidManifest.tmpl.xml> <app/extra_manifest.xml>

Does what build.sh does for the template: inlines extra_manifest.xml (a <queries> block),
gives the native service android:foregroundServiceType="mediaPlayback" and
android:exported="false", and makes the microphone feature optional.
"""
import sys

tmpl, extra = sys.argv[1], sys.argv[2]
s = open(tmpl, encoding='utf-8').read()
q = open(extra, encoding='utf-8').read().strip()
s = s.replace('{{ args.extra_manifest_xml }}', q)
s = s.replace('<service android:name="{{ name }}" />',
              '<service android:name="{{ name }}" android:exported="false" android:foregroundServiceType="mediaPlayback" />')
feat = '    <uses-feature android:name="android.hardware.microphone" android:required="false" />'
needle = '<uses-feature android:glEsVersion="0x00020000" />'
if 'android.hardware.microphone' not in s and needle in s:
    s = s.replace(needle, needle + "\n" + feat, 1)
open(tmpl, 'w', encoding='utf-8').write(s)
print('patched', tmpl)
