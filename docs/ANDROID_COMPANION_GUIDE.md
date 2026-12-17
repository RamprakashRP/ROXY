# ROXY — Android Companion Wrapper (TWA) & Quick Triggers Guide

This guide covers **Module 13** for your **Samsung Galaxy S26 Ultra** and **Samsung Galaxy Tab S12 Ultra**.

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

ROXY resolves saved contacts (including `phone_number` in `PersonalProfile`) or direct phone numbers (`"Call +1 519-555-0199"`), confirms with Tier 2 safety, and queues the call at `GET /v1/bridges/s26-ultra/poll`.

**Endpoint:** `GET https://roxy.ramprakashraja.dev/v1/bridges/s26-ultra/poll`  
**Header:** `Authorization: Bearer <YOUR_S26_DEVICE_TOKEN>`  
*(Zero LLM tokens; does **not** reset the 7-day inactivity watchdog.)*

JSON response helpers returned on every poll:
- `has_call`: `true` | `false`
- `first_call_contact`: `"Sheerin Suresh Babu"`
- `first_call_number`: `"+15195550101"` *(or `null` if only name was stored)*
- `queued_phone_actions`: full list of queued `phone_call` actions
- `has_notifications`: `true` | `false`, `first_notification_title`, `first_notification_message`, `pending_notifications`

### Setup A — MacroDroid (Free on Play Store, Fastest)
1. **Trigger:** `Regular Interval` -> `1 minute` (or `2 minutes`).
2. **Action 1 — HTTP Request (`GET`):**
   - URL: `https://roxy.ramprakashraja.dev/v1/bridges/s26-ultra/poll`
   - Header: `Authorization` = `Bearer <YOUR_S26_DEVICE_TOKEN>`
   - Save HTTP response in Local Variable `roxy_json`.
3. **Action 2 — JSON Parse:** Extract `has_call`, `first_call_number`, `first_call_contact`, `has_notifications`, `first_notification_title`, `first_notification_message`.
4. **Action 3 — Call Action (If `has_call = true`):**
   - If `first_call_number` is non-empty -> **Make Call** (`{lv=first_call_number}`)
   - Else -> **Call Contact** / **Launch Shortcut -> Dial `{lv=first_call_contact}`**.
5. **Action 4 — Notification / Sound (If `has_notifications = true`):** Show Notification (`{lv=first_notification_title}: {lv=first_notification_message}`) with high priority sound.

### Setup B — Tasker (Using Included Script)
1. Create Global Variable `%ROXY_S26_TOKEN` = `<YOUR_S26_DEVICE_TOKEN>`.
2. Profile: **Time -> Repeat Every 2 Minutes**.
3. Task:
   - **Net -> HTTP Request:** Method `GET`, URL `https://roxy.ramprakashraja.dev/v1/bridges/s26-ultra/poll`, Headers `Authorization:Bearer %ROXY_S26_TOKEN`.
   - **Code -> JavaScriptlet:** Paste [android/tasker/roxy_tasker_handler.js](../android/tasker/roxy_tasker_handler.js).
   - **Phone -> Call:** Number `%roxy_dial_number` (check **Auto Dial**) `If %roxy_dial_number Is Set`.
   - **Alert -> Notify:** Title `%roxy_alert_title`, Text `%roxy_alert_body` `If %roxy_alert_title Is Set`.

### Saving Contact Phone Numbers in ROXY (Private, Never Sent to Cloud LLM Prompts)
- Any contact's `phone_number` saved on `PersonalProfile` (`add_person(..., phone_number="+1...")`) is excluded from LLM prompts and used **only** inside `queued_phone_actions` when you confirm a call. Direct numbers (*"Call +1 519-555-0199"*) also work immediately without saving.

- **Hands-Free Voice Macro (`POST /v1/bridges/s26-ultra`):** Send `{"text": "<voice_input>", "include_audio": true}` to receive `reply_text`, `audio_base64` MP3, notifications, and confirmed call actions in one round-trip.
