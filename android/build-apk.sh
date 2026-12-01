#!/bin/bash
# Builds Wrenchlight.apk without the Android SDK: javac + dx + ARSCLib + apksig.
# Signing key: set KEYSTORE (PKCS12) and KEYSTORE_PASS. Keep the same key so updates install over the old app.
set -euo pipefail
cd "$(dirname "$0")"
./fetch-tools.sh >/dev/null
T=tools
KEYSTORE=${KEYSTORE:-keystore.p12}
KEYSTORE_PASS=${KEYSTORE_PASS:-wrenchlight}
if [ ! -f "$KEYSTORE" ]; then
  echo "No signing key at $KEYSTORE; creating a new one."
  keytool -genkeypair -keystore "$KEYSTORE" -storetype PKCS12 -storepass "$KEYSTORE_PASS" -keypass "$KEYSTORE_PASS" \
    -alias wl -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Wrenchlight" >/dev/null
fi
export JAVA_TOOL_OPTIONS= _JAVA_OPTIONS=
J="java --add-exports java.base/sun.security.x509=ALL-UNNAMED --add-exports java.base/sun.security.pkcs=ALL-UNNAMED --add-exports java.base/sun.security.util=ALL-UNNAMED"
rm -rf build && mkdir -p build/classes build/buildtool
javac -cp $T/ARSCLib-1.4.0.jar:$T/apksig-2.3.0.jar -d build/buildtool buildtool/*.java
javac --release 8 -Xlint:-options -cp $T/android-4.1.1.4.jar:$T/json-20240303.jar -d build/classes $(find java -name "*.java")
cp -r apk-src build/apk-src
mkdir -p build/apk-src/root/assets
cp ../wrenchlight/web/index.html build/apk-src/root/assets/index.html
cp ../wrenchlight/web/pin.html build/apk-src/root/assets/pin.html
java -cp $T/dalvik-dx-16.0.1.jar com.android.dx.command.Main --dex --min-sdk-version=24 --output=build/apk-src/root/classes.dex build/classes
CP=build/buildtool:$T/ARSCLib-1.4.0.jar:$T/apksig-2.3.0.jar
$J -cp $CP Build build/apk-src build/unsigned.apk build/Wrenchlight.apk "$KEYSTORE" "$KEYSTORE_PASS"
$J -cp $CP Verify build/Wrenchlight.apk
