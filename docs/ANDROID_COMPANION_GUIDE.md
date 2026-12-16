# ROXY — Android Companion Wrapper (TWA) & Quick Triggers Guide

This guide covers **Module 13** for your **Samsung Galaxy S26 Ultra** and **Samsung Galaxy Tab S11/S12 Ultra**.

---

## 1. Instant One UI Shortcuts & Quick Tiles (Zero Build Needed)

Once your live HTTPS server is up at `https://roxy.ramprakashraja.dev/ui/` (or testing locally over USB/LAN tunnel):
1. Open `https://roxy.ramprakashraja.dev/ui/` in **Chrome on Android** and tap **Install app** (Add to Home Screen).
2. **Long-press the ROXY app icon** on your home screen — Samsung One UI shows 3 native deep-link shortcuts defined in `manifest.webmanifest`:
   - **Voice Command** (`/ui/?action=listen`) — Opens ROXY and activates the mic automatically.
   - **Crimson HUD** (`/ui/?action=hud`) — Opens full-screen OLED black-and-red Jarvis HUD (ideal for Galaxy Tab Ultra on your desk/nightstand).
   - **Daily Briefing** (`/ui/?action=briefing`) — Opens alarms, briefing, and calendar.
3. **Lock Screen / Side-Button / Quick Settings Tile (Samsung Modes & Routines or MacroDroid):**
   - Create a Quick Tile or double-press Routine that runs **Open Website / Deep Link**: `https://roxy.ramprakashraja.dev/ui/?action=listen`.

---

## 2. Optional Native APK via Trusted Web Activity (TWA / Bubblewrap)

If you want a standalone signed Android `.apk` (zero browser badge):
1. On your Windows laptop (once `https://roxy.ramprakashraja.dev` is live), install Bubblewrap CLI (`npm i -g @bubblewrap/cli`) inside `android/twa/`:
   ```powershell
   cd android\twa
   bubblewrap init --manifest="https://roxy.ramprakashraja.dev/ui/manifest.webmanifest"
   bubblewrap build
   ```
2. Copy your signing keystore's SHA-256 fingerprint into `.env` on the server:
   ```env
   ROXY_ANDROID_PACKAGE_NAME=dev.ramprakashraja.roxy
   ROXY_ANDROID_SHA256_FINGERPRINTS=["AA:BB:CC:..."]
   ```
3. Verify ROXY serves `https://roxy.ramprakashraja.dev/.well-known/assetlinks.json` (status `200`, matching package & fingerprint). Android automatically opens ROXY full-screen with zero address bar.

---

## 3. Tasker / MacroDroid OS Action Bridge (`S26 Ultra` Phone Calls & Alarms)

Use **`GET /v1/bridges/s26-ultra/poll`** (`Authorization: Bearer <s26_device_token>`) in a MacroDroid/Tasker HTTP action (every 2 min or on notification trigger—zero LLM tokens, does not reset the 7-day inactivity watchdog):
- **`queued_phone_actions`**: When non-empty (`action_type == "phone_call"`), extract `payload.contact_name` and run Android **Call Contact / `Intent.ACTION_DIAL`** (already confirmation-gated in Tier 2!).
- **`pending_notifications`**: When non-empty, show high-priority Android notification or vibrate/chime for due alarms.
- **Hands-Free Voice Macro (`POST /v1/bridges/s26-ultra`):** Send `{"text": "<voice_input>", "include_audio": true}` to receive `reply_text`, `audio_base64` MP3, notifications, and confirmed call actions in one round-trip.
