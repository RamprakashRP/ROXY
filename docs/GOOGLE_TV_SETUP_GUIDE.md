# ROXY — Google TV Streamer (4K) Setup Guide

ROXY supports your **Google TV Streamer (4K)** (`Android 14`) completely **standalone** via the **ROXY TV Companion APK** (`android/tv-companion/`) — **no external laptop, no always-on phone, and no continuous ADB connection required.**

> **Zero-token & Instant:** The app holds one lightweight `WSS /v1/ws` WebSocket directly to `https://roxy.ramprakashraja.dev`. Commands from your S26 Ultra, Tab S12 Ultra, Echo Dot, Meta Glasses, or Laptop execute in **<50ms** without resetting the Module 12 inactivity watchdog or spending LLM credits.

---

## Step 1 — Enable "Google TV" Software Volume (For Non-CEC RCA TVs)

If your Google TV Streamer is plugged into an older RCA TV without HDMI-CEC:
1. On the Streamer, open **Settings** -> **Remotes & Accessories** -> **Set up remote buttons** -> **Volume control**.
2. Choose **Google TV** (instead of Auto/CEC or RCA IR).
   - That lets ROXY adjust HDMI audio volume & mute in software cleanly (`AudioManager.STREAM_MUSIC`) from anywhere without needing an IR blaster!
3. *(Optional hardware note for RCA power: Because older RCA TVs lack HDMI-CEC power-on/off over the HDMI cable, ROXY's `"TV off"` pauses media and sleeps/homes the Streamer. To physically click the RCA panel's infrared power button on/off, pair a $10–$15 Wi-Fi IR Blaster like BroadLink RM4 Mini / SwitchBot Hub Mini with Alexa/Echo Dot.)*

---

## Step 2 — Build & Sideload the Standalone APK Once

Built APK location:
`android/tv-companion/app/build/outputs/apk/debug/app-debug.apk`

### Easy Install Method A (ADB Over Wi-Fi — One Time Only, Disconnect Afterward!)
1. On the Google TV Streamer: **Settings** -> **System** -> **About** -> click **Android TV OS build** **7 times**.
2. **Settings** -> **System** -> **Developer options** -> enable **Wireless debugging**, open it, and select **Pair device with pairing code**.
3. On your laptop PowerShell (same Wi-Fi):
   ```powershell
   adb pair <STREAMER_IP>:<PAIR_PORT>
   # Enter the 6-digit pairing code shown on TV
   adb connect <STREAMER_IP>:<CONNECT_PORT>
   adb install -r android\tv-companion\app\build\outputs\apk\debug\app-debug.apk
   adb disconnect
   ```
   You can turn Wireless Debugging back **OFF** afterward — **ROXY TV Companion never needs ADB again!**

### Easy Install Method B (Zero ADB — Send Files to TV / Downloader)
- Transfer `app-debug.apk` directly to the Streamer using **Send Files to TV** (Play Store on TV & phone) and open it to install.

---

## Step 3 — Pair Directly Inside the App on Your TV Screen

1. Open **ROXY TV Companion** from your Google TV Apps row.
2. Verify Gateway URL is `https://roxy.ramprakashraja.dev`.
3. Under **Quick Pair**, enter your `ROXY_GATEWAY_ADMIN_KEY` once and click **Pair Streamer** *(the admin key is used once over HTTPS to register `streamer-4k` and is NOT saved; only the scoped `bearer_token` is persisted)*.
4. Click **Enable Accessibility** and turn on **ROXY TV Remote Control** (enables `Back` and `Sleep / Lock Screen` directly on Android 14).
5. Test **Vol +**, **Mute**, and **Home** right inside the app, then leave it running — it auto-starts on Streamer reboot!

---

## Fallback Bridge (`roxy-tv` Python ADB Worker)

If you ever control a legacy Android TV over static TCP ADB (`:5555`) from Windows/Linux/Termux, use:
```powershell
.\.venv\Scripts\roxy-tv.exe --url "https://roxy.ramprakashraja.dev" --token "<TV_TOKEN>" --tv-ip "<TV_IP>" --connect-now
```
