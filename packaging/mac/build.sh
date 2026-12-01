#!/bin/bash
# Builds Wrenchlight.app on a Mac (used by CI on GitHub's Mac machines). Needs python3 and pip.
# The app bundles its own Python, so users don't need anything installed.
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 -m pip install --quiet pyinstaller==6.11.1
VERSION=$(python3 -c "import wrenchlight; print(wrenchlight.__version__)")
rm -rf build/mac dist/mac
python3 -m PyInstaller --noconfirm --windowed --name Wrenchlight \
  --distpath dist/mac --workpath build/mac --specpath build/mac \
  --add-data "$PWD/wrenchlight/web:wrenchlight/web" \
  --icon "$PWD/packaging/mac/Wrenchlight.icns" \
  --osx-bundle-identifier app.wrenchlight \
  packaging/mac/launcher.py
# No Dock icon: Wrenchlight lives in the browser.
/usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" dist/mac/Wrenchlight.app/Contents/Info.plist
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" dist/mac/Wrenchlight.app/Contents/Info.plist
codesign --force --deep --sign - dist/mac/Wrenchlight.app
ARCH=$(uname -m)
(cd dist/mac && ditto -c -k --keepParent Wrenchlight.app "Wrenchlight-$VERSION-mac-$ARCH.zip")
ls -la dist/mac
