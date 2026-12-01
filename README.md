# Wrenchlight 0.1 (read-only diagnostics for the E70 X5 4.8i)

Wrenchlight runs on your Mac (it opens in your browser) or as an Android app, for example on the XTRONS head unit. Both versions have the same screens. It talks to the car through the THOR WiFi adapter.

## What it does
- **Module scan:** finds which control modules answer (DME, EGS, DSC, CAS, KOMBI, FRM, IHKA and others) and shows their identification.
- **Fault codes:** reads each module's fault memory (BMW 4-digit codes, with "present now" or "stored" status), plus generic OBD-II P-codes.
- **Clear faults:** only after you type CLEAR to confirm. This is the only thing it can write to the car.
- **Live data:** RPM, coolant, intake temperature, speed, load, throttle, MAF, timing, fuel trims for both banks, and voltage.
- **Adapter probe:** works out how the adapter talks and saves a report.
- **Log:** every byte sent and received.

A built-in **read-only guard** blocks every module service except identify, read faults, read data, and tester present. It also blocks clearing faults unless you confirm. Coding, adaptations, and programming are not possible in this version.

## First run (no car needed)
1. Unzip, then double-click **Start Wrenchlight.command**. If macOS warns about an unidentified developer, right-click the file, choose Open, then Open again.
   If Python is missing, the file offers to install Apple's command line tools. Run it again when that finishes.
2. In the app, choose **Simulator (no car)** and click Connect. Then try Modules, Fault codes, and Live data.

## With the car and the THOR adapter
1. Plug the adapter into the OBD port (driver's footwell) and turn the ignition on. The engine can be off.
2. On the Mac, join the adapter's WiFi network.
3. If the connection doesn't work, set a manual IP. xHP's guide says this is needed on Apple devices. Go to System Settings, then Wi-Fi, then Details next to the adapter's network, then TCP/IP. Set "Configure IPv4: Manually", IP **192.168.4.100**, subnet mask **255.255.255.0**, and leave Router empty.
4. In Wrenchlight, open **Connect** and click **Run probe**. If it recognizes the adapter, it fills in the settings. Then click Connect.
5. If the probe doesn't recognize the adapter, send the report file from the Wrenchlight folder in your home folder to Claude.

Only one device can use the adapter at a time, so close xHP, BimmerLink, and similar apps first.

## Android (XTRONS head unit)
1. Copy **Wrenchlight-0.1.apk** to a USB stick, or download it on the unit. Open it with the file manager and allow "install unknown apps" for the file manager when Android asks.
2. Open **Wrenchlight** from the app list. Try **Simulator** first.
3. With the car: join the adapter's WiFi in Android settings. If Android warns that the network has no internet, choose to stay connected. Then run the probe as above.
4. Probe reports and `notes.json` live in `Android/data/app.wrenchlight/files/`.

The app needs Android 7 or newer. The Android version hasn't been run on a real device yet, so if it won't install or open, tell Claude what the screen says.

## Known unknowns (please read)
- THOR doesn't publish its WiFi protocol. Wrenchlight supports both likely styles: raw BMW messages over TCP, and ELM327-style commands. The probe picks between them. The default address 192.168.4.1 and the port list are educated guesses.
- Module addresses come from the usual E-series map, and the scan shows what actually answers. Descriptions for BMW-specific codes aren't included because BMW's text lives in its own data files. You can add your own notes in `~/Wrenchlight/notes.json`, for example `{"2A82": "VANOS inlet"}`.
- BMW-specific live values (oil temperature, VANOS, misfire counters per cylinder) are planned for the next version.

## For developers
Online demo: `python3 demo/make_demo.py` rebuilds `demo/wrenchlight-demo.html`, which runs the real screens against a simulated car in the browser.

Android: `android/build-apk.sh` builds the APK without the Android SDK, and `android/test-engine.sh` runs the Android engine on a desktop Java against the simulated car. Set `KEYSTORE` to the same signing key each time, so updates install over the old app.

`python3 -m unittest tests.test_all` runs the tests against a simulated car using both adapter styles. To run a fake adapter on a TCP port, use **Start Simulated Car.command** or `python3 -m wrenchlight.simulator --mode elm327 --port 35001`.
