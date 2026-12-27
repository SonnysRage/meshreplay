#!/bin/bash
# Builds MeshReplay.apk on Ubuntu 24.04.
# Needs: apt install aapt apksigner zipalign dalvik-exchange libandroid-23-java default-jdk
# Makes its own signing key (meshreplay.keystore) the first time. Keep it private and keep it safe:
# Android only accepts an update signed with the same key, so uninstall the ready-made app before using your own build.
set -e; cd "$(dirname "$0")"
JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
[ -f meshreplay.keystore ] || keytool -genkeypair -keystore meshreplay.keystore -storepass meshreplay -keypass meshreplay -alias app -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=MeshReplay"
rm -rf build; mkdir -p build/gen build/classes
aapt package -f -m -J build/gen -M AndroidManifest.xml -S res -I $JAR
javac -nowarn -Xlint:-options -source 8 -target 8 -bootclasspath $JAR -d build/classes $(find src build/gen -name '*.java')
dalvik-exchange --dex --min-sdk-version=24 --output=build/classes.dex build/classes
aapt package -f -0 arsc -M AndroidManifest.xml -S res -I $JAR -F build/raw.apk
(cd build && aapt add raw.apk classes.dex >/dev/null)
zipalign -f -p 4 build/raw.apk build/aligned.apk
apksigner sign --ks meshreplay.keystore --ks-pass pass:meshreplay --min-sdk-version 24 --out MeshReplay.apk build/aligned.apk
apksigner verify -v --min-sdk-version 24 MeshReplay.apk | head -6
