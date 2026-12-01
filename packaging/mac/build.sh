#!/bin/bash
# Builds Wrenchlight.app on a Mac (used by CI on GitHub's Mac machines). Needs python3, pip and Xcode.
# The app is a native Swift menu bar app (packaging/mac/native) with the car engine, a bundled
# Python program, inside it. Users don't need anything installed.
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 -m pip install --quiet pyinstaller==6.11.1
VERSION=$(python3 -c "import wrenchlight; print(wrenchlight.__version__)")
ARCH=$(uname -m)
rm -rf build/mac dist/mac
mkdir -p dist/mac

# 1. The engine (no window of its own).
python3 -m PyInstaller --noconfirm --onedir --name wrenchlight-engine \
  --distpath build/mac/engine --workpath build/mac/work --specpath build/mac \
  --add-data "$PWD/wrenchlight/web:wrenchlight/web" \
  packaging/mac/launcher.py

# 2. The native shell.
(cd packaging/mac/native && swift build -c release --arch "$ARCH")
BIN=$(cd packaging/mac/native && swift build -c release --arch "$ARCH" --show-bin-path)/Wrenchlight

# 3. Put the bundle together.
APP=dist/mac/Wrenchlight.app
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN" "$APP/Contents/MacOS/Wrenchlight"
cp -R build/mac/engine/wrenchlight-engine "$APP/Contents/MacOS/engine"
cp packaging/mac/Wrenchlight.icns "$APP/Contents/Resources/Wrenchlight.icns"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Wrenchlight</string>
  <key>CFBundleDisplayName</key><string>Wrenchlight</string>
  <key>CFBundleIdentifier</key><string>app.wrenchlight</string>
  <key>CFBundleExecutable</key><string>Wrenchlight</string>
  <key>CFBundleIconFile</key><string>Wrenchlight</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSLocalNetworkUsageDescription</key><string>Wrenchlight talks to the THOR adapter on its WiFi network.</string>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
PLIST
codesign --force --deep --sign - "$APP"
(cd dist/mac && ditto -c -k --keepParent Wrenchlight.app "Wrenchlight-$VERSION-mac-$ARCH.zip")
ls -la dist/mac
