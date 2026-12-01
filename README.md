# Wrenchlight 0.3 (read-only diagnostics for the E70 X5 4.8i)

Wrenchlight runs on your Mac (it opens in your browser) or as an Android app, for example on the XTRONS head unit. Both versions have the same screens. It talks to the car through the THOR WiFi adapter.

## What it does
- **Module scan:** finds which control modules answer (DME, EGS, DSC, CAS, KOMBI, FRM, IHKA and others) and shows their identification.
- **Fault codes:** reads each module's fault memory (BMW 4-digit codes, with "present now" or "stored" status), plus generic OBD-II P-codes.
- **Clear faults:** only after you type CLEAR to confirm. This is the only thing it can write to the car.
- **Live data:** RPM, coolant, oil temperature, intake air, speed, load, throttle, MAF, timing, fuel trims and lambda for both banks, catalyst and O2 values, fuel level and more. Only the values your engine computer reports are shown; tick **More values** for the full list.
- **Misfires per cylinder:** counts from the engine computer's own misfire monitor, for the last drive and averaged over the last 10.
- **Fault descriptions:** plain-English text for 150+ standard engine codes, and a **Look up** link for BMW's own codes.
- **Adapter probe:** works out how the adapter talks and saves a report.
- **Log:** every byte sent and received.

A built-in **read-only guard** blocks every module service except identify, read faults, read data, and tester present. It also blocks clearing faults unless you confirm. Coding, adaptations, and programming are not possible in this version.

## Licence key
Wrenchlight needs a licence key, bought at https://wrenchlight.tekwagon.com. Polar emails the key after payment.
- The first time you open the app, paste the key and press **Activate**. This needs the internet once, so do it at home, not on the adapter's WiFi.
- After that it works offline. When the device is online, the app quietly re-checks the key about once a week. If it has been offline for 90 days, it asks for a quick online check.
- One key works on **3 devices** registered to your email, such as the Mac and the head unit. To move it, open **Licence** at the top of the app and deactivate it on the old device.

## First run (no car needed)
The easiest way is the setup page, https://wrenchlight.tekwagon.com/setup/, which checks the key, picks the right download and hands the key to the app.
1. Open the Mac download and double-click **Wrenchlight**. The first time, macOS says it can't verify the app: click Done, open System Settings → Privacy & Security, scroll down, click **Open Anyway**, and confirm. It opens in your browser and quits by itself after 15 idle minutes.
2. Enter your licence key. Then click **Try with a simulated car** and look at Modules, Fault codes, and Live data.

## Viewing on an iPad or phone
Click **Other devices** at the top of the app and turn it on. Then, on the iPad or phone (same WiFi), type the address it shows into Safari and enter the 6-digit PIN. Turning it off signs every other device out. Five wrong PINs lock it for a minute.

## With the car and the THOR adapter
1. Plug the adapter into the OBD port (driver's footwell) and turn the ignition on. The engine can be off.
2. On the Mac, join the adapter's WiFi network.
3. If the connection doesn't work, set a manual IP. xHP's guide says this is needed on Apple devices. Go to System Settings, then Wi-Fi, then Details next to the adapter's network, then TCP/IP. Set "Configure IPv4: Manually", IP **192.168.4.100**, subnet mask **255.255.255.0**, and leave Router empty.
4. In Wrenchlight, open **Connect** and click **Run probe**. If it recognizes the adapter, it fills in the settings. Then click Connect.
5. If the probe doesn't recognize the adapter, send the report file from the Wrenchlight folder in your home folder to Claude.

Only one device can use the adapter at a time, so close xHP, BimmerLink, and similar apps first.

## Android (XTRONS head unit)
1. Copy **Wrenchlight-0.3.apk** to a USB stick, or download it on the unit. Open it with the file manager and allow "install unknown apps" for the file manager when Android asks.
2. Open **Wrenchlight** from the app list and enter your licence key while the unit has internet. Try **Simulator** first.
3. With the car: join the adapter's WiFi in Android settings. If Android warns that the network has no internet, choose to stay connected. Then run the probe as above.
4. Probe reports and `notes.json` live in `Android/data/app.wrenchlight/files/`.

The app needs Android 7 or newer. The Android version hasn't been run on a real device yet, so if it won't install or open, tell Claude what the screen says.

## Known unknowns (please read)
- THOR doesn't publish its WiFi protocol. Wrenchlight supports both likely styles: raw BMW messages over TCP, and ELM327-style commands. The probe picks between them. The default address 192.168.4.1 and the port list are educated guesses.
- Module addresses come from the usual E-series map, and the scan shows what actually answers. Descriptions for BMW-specific codes aren't included because BMW's text lives in its own data files. You can add your own notes in `~/Wrenchlight/notes.json`, for example `{"2A82": "VANOS inlet"}`.
- Oil temperature only shows if the engine computer reports it through standard OBD, which many 2007–2010 cars don't. VANOS positions and other BMW-only values need BMW's own identifiers, which aren't public; they'll be mapped on the real car.
- Misfire counts come through standard OBD Mode 06, which works on cars whose OBD port uses CAN (E70s built from about 2007).

## For developers
Online demo: `python3 demo/make_demo.py` rebuilds `demo/wrenchlight-demo.html`, which runs the real screens against a simulated car in the browser.

Android: `android/build-apk.sh` builds the APK without the Android SDK, and `android/test-engine.sh` runs the Android engine on a desktop Java against the simulated car. Set `KEYSTORE` to the same signing key each time, so updates install over the old app.

Licences: `site/public/api/` holds the activation service (Vercel functions that call Polar's public licence-key API and sign a 90-day pass). It needs the Vercel env vars `LICENCE_PRIVATE_KEY`, `POLAR_ORG_ID` and `POLAR_BENEFIT_ID`. The apps check passes offline with the public key in `licensing/`. `node site/test-api.js` tests the service against a fake Polar.

`python3 -m unittest tests.test_all` runs the tests against a simulated car using both adapter styles. To run a fake adapter on a TCP port, use **Start Simulated Car.command** or `python3 -m wrenchlight.simulator --mode elm327 --port 35001`.
