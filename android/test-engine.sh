#!/bin/bash
# Runs the Android engine on a desktop JVM against the Python simulated car (both adapter styles).
set -euo pipefail
cd "$(dirname "$0")"
./fetch-tools.sh >/dev/null
export JAVA_TOOL_OPTIONS= _JAVA_OPTIONS=
rm -rf build/jvm build/test && mkdir -p build/jvm build/test
javac --release 8 -Xlint:-options -cp tools/json-20240303.jar -d build/jvm $(find java/app/wrenchlight/core -name "*.java")
javac --release 8 -Xlint:-options -cp build/jvm:tools/json-20240303.jar -d build/test test/JvmTest.java
(cd .. && python3 -m wrenchlight.simulator --mode bmw-fast --port 36100 >/dev/null 2>&1 & echo $! > /tmp/wl-sim1)
(cd .. && python3 -m wrenchlight.simulator --mode elm327 --port 36101 >/dev/null 2>&1 & echo $! > /tmp/wl-sim2)
# wait until both simulated adapters are listening (a fixed sleep was flaky on CI)
python3 -c "
import socket, time
for port in (36100, 36101):
    for _ in range(100):
        try: socket.create_connection(('127.0.0.1', port), 0.2).close(); break
        except OSError: time.sleep(0.1)
    else: raise SystemExit('simulator on %d did not start' % port)
"
trap 'kill $(cat /tmp/wl-sim1) $(cat /tmp/wl-sim2) 2>/dev/null || true' EXIT
java -cp build/jvm:build/test:tools/json-20240303.jar JvmTest 36100 36101 ../wrenchlight/web/index.html 0
