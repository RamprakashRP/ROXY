# ROXY — Device Integration Guide

All devices connect to the central **ROXY Gateway** using a per-device Bearer token issued via `POST /v1/devices/register` (protected by `X-Admin-Key`).

---

## 1. Registering Your Devices (One-Time Setup)
```http
POST /v1/devices/register
X-Admin-Key: <ROXY_GATEWAY_ADMIN_KEY>
Content-Type: application/json

{
  "device_id": "s26-ultra",
  "device_name": "Samsung S26 Ultra",
  "device_type": "samsung-s26-ultra",
  "room": "bedroom"
}
```
Save the returned `bearer_token` securely on that device (`Authorization: Bearer <token>`).

---

## 2. Samsung S26 Ultra (Android / Tasker / Companion App)
- **Single-Round-Trip Bridge:** `POST /v1/bridges/s26-ultra`
  - Send `{"text": "...", "include_audio": true}` or `{"audio_base64": "...", "mime_type": "audio/wav"}`.
  - Returns `reply_text`, optional `audio_base64` (MP3), `pending_confirmation`, `pending_notifications`, and `queued_phone_actions` (confirmed `place_phone_call` commands ready for Android `ACTION_CALL` / `Intent.ACTION_DIAL`).
- **Zero-LLM Background Poll:** `GET /v1/bridges/s26-ultra/poll` returns `pending_notifications` + `queued_phone_actions` cleanly for Tasker/MacroDroid without waking the LLM or resetting the Module 12 inactivity watchdog.
- **Real-Time Socket & TWA Wrapper:** `WS /v1/ws?token=<token>` + TWA/Quick-Trigger setup in [docs/ANDROID_COMPANION_GUIDE.md](ANDROID_COMPANION_GUIDE.md).

---

## 3. Ray-Ban Meta Glasses (Existing Project Bridge)
- **Bridge Endpoint:** `POST /v1/bridges/rayban-meta`
  - Send `{"text": "...", "include_audio": true}` or `{"audio_base64": "...", "mime_type": "audio/wav"}`.
  - Returns `reply_text`, `speakable_text` (markdown-free), and MP3 `audio_base64` ready to play over Bluetooth HFP/A2DP into the glasses.
  - Priority `100` ensures your glasses win bedroom mic arbitration when Echo Dot or Laptop also hear you.

---

## 4. Amazon Echo Dot (Existing Project / Alexa Skill)
- **Bridge Endpoint:** `POST /v1/bridges/echo-dot`
  - Accepts **either** Alexa Skills Kit v1.0 JSON (`LaunchRequest`, `IntentRequest`, `SessionEndedRequest`) **or** `{"utterance": "..."}`.
  - Returns a compliant Alexa `version: "1.0"` `PlainText` response with `shouldEndSession: false` and fast-tier routing to stay well within Alexa's 8s timeout.

---

## 5. Google Android TV (Bedroom TV Control)
- **Queue Polling Endpoint:** `GET /v1/devices/google-android-tv/actions`
- **Python Adapter:** `roxy.clients.android_tv.AndroidTVAdapter` translates queued `on`, `off`, `play`, `pause`, `mute`, `unmute`, `volume_up`, `volume_down`, `home`, `back` commands into allowlisted `adb -s <ip>:5555 shell input keyevent <code>` calls.
- **Run Live Bridge on HP OMEN 16 (on same Wi-Fi as TV):**
  ```powershell
  adb connect <TV_LAN_IP>:5555
  .\.venv\Scripts\python.exe -m roxy.clients.android_tv --tv-ip <TV_LAN_IP> --token <tv_device_token>
  ```
  *(Supports `--dry-run --once` for testing before TV ADB is connected; polling `/actions` does not reset the Module 12 inactivity watchdog.)*

---

## 6. HP OMEN 16 Windows Laptop Client
- **Lightweight SDK & Client:** `roxy.clients.sdk.RoxyDeviceClient` & `roxy.clients.windows_laptop.WindowsLaptopClient` (zero heavy local models or background polling).
