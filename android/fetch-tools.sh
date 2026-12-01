#!/bin/bash
# Downloads the build tools from Maven Central (no Android SDK needed).
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p tools; cd tools
M=https://repo1.maven.org/maven2
for a in io/github/reandroid/ARSCLib/1.4.0/ARSCLib-1.4.0.jar \
         com/jakewharton/android/repackaged/dalvik-dx/16.0.1/dalvik-dx-16.0.1.jar \
         com/android/tools/build/apksig/2.3.0/apksig-2.3.0.jar \
         com/google/android/android/4.1.1.4/android-4.1.1.4.jar \
         org/json/json/20240303/json-20240303.jar; do
  [ -f "$(basename $a)" ] || curl -sSfO "$M/$a"
done
echo "tools ready"
