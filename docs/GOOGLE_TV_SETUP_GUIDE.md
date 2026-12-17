# ROXY — Google Android TV Live Setup Guide

Because ROXY Gateway runs in the Azure cloud (`https://roxy.ramprakashraja.dev`) while your Google TV sits on your local bedroom Wi-Fi, **nothing on your home router needs port forwarding**. Instead, a lightweight local bridge (`roxy-tv` / `python -m roxy.clients.android_tv`) polls `GET /v1/devices/google-android-tv/actions` over HTTPS and executes allowlisted `adb` keyevents directly on your bedroom Wi-Fi.

> Zero-token bonus: Polling `/v1/devices/google-android-tv/actions` does **not** wake any LLM and does **not** reset the Module 12 inactivity watchdog.

---

## Step 1 — Enable ADB Debugging on Your Google Android TV

1. On your Google TV remote, open **Settings** (gear icon) -> **System** -> **About**.
2. Scroll down to **Android TV OS build** and press **Select / OK 7 times** until it says *"You are now a developer!"*.
3. Go back to **Settings** -> **System** -> **Developer options** and turn **ON**:
   - **USB debugging** (also turns on Network/ADB debugging over Wi-Fi on most Google TVs; if you see a separate **Network debugging** or **ADB over Wi-Fi** toggle, turn that ON too).
4. Optional (for reliable **"Turn on TV"** from standby):
   - In TV **Settings -> Network & Internet** (or **System -> Power & Energy**), enable **Wake on Wi-Fi / Networked Standby** if your TV brand offers it.
   - Note your TV's **IP Address** (e.g. `192.168.1.50`) and **Wi-Fi MAC Address** (for Wake-on-LAN) in **Settings -> Network & Internet** (click your connected Wi-Fi name) or **Settings -> System -> About -> Status**.
   - *(Tip: Set a DHCP reservation for your TV in your router so its IP never changes.)*

---

## Step 2 — Accept the ADB RSA Trust Prompt Once (From HP OMEN 16)

Your HP OMEN 16 already has Android Platform Tools (`adb`) installed. In PowerShell on your laptop (connected to the **same Wi-Fi** as the TV):

```powershell
adb connect <TV_IP>:5555
```

Look at your **TV screen** right away and check **"Always allow from this computer"** -> **Allow / OK**.

Verify connection:
```powershell
adb devices
# Should show: <TV_IP>:5555    device   (NOT "unauthorized")
```

Quick manual sanity test (volume up):
```powershell
adb -s <TV_IP>:5555 shell input keyevent 24
```

---

## Step 3 — Register `bedroom-google-tv` on ROXY Gateway

Run this once in PowerShell (substituting your `ROXY_GATEWAY_ADMIN_KEY` from `.env`):

```powershell
$body = @{
    device_id   = "bedroom-google-tv"
    device_name = "Bedroom Google TV"
    device_type = "google-android-tv"
    room        = "bedroom"
} | ConvertTo-Json

$resp = Invoke-RestMethod `
    -Method Post `
    -Uri "https://roxy.ramprakashraja.dev/v1/devices/register" `
    -Headers @{ "X-Admin-Key" = "<YOUR_ROXY_GATEWAY_ADMIN_KEY>" } `
    -ContentType "application/json" `
    -Body $body

$resp.bearer_token
```

Save the printed `bearer_token` (or store it in local `.env` as `ROXY_TV_DEVICE_TOKEN`).

---

## Step 4 — Start the ROXY Google TV Bridge

Start the bridge from your project root (`--connect-now` connects ADB immediately on launch):
```powershell
.\.venv\Scripts\python.exe -m roxy.clients.android_tv `
    --url "https://roxy.ramprakashraja.dev" `
    --token "<YOUR_TV_BEARER_TOKEN>" `
    --tv-ip "<TV_IP>" `
    --tv-mac "<OPTIONAL_TV_MAC>" `
    --connect-now
```

*(If you put `ROXY_PUBLIC_URL`, `ROXY_TV_DEVICE_TOKEN`, `ROXY_TV_ADB_TARGET`, and optionally `ROXY_TV_MAC_ADDRESS` in `.env`, running `.\.venv\Scripts\roxy-tv.exe --connect-now` reads them automatically!)*

---

## Step 5 — Test End-to-End Across All Paired Devices

From your **Samsung S26 Ultra**, **Galaxy Tab S12 Ultra**, or **HP OMEN 16** ROXY app:
- Tap **Vol + / Mute / Play-Pause / Home / Back / Off / On** in the Bedroom TV remote strip, **or**
- Say / type `"mute the tv"`, `"pause the tv"`, `"turn off the tv"`, or `"go home on tv"` (handled at **Tier 0 = 0 LLM tokens!**).

---

## Optional: Run Without Your Laptop (Android Termux on S26 Ultra / Tab S12 Ultra)

If you want TV control even when your HP OMEN 16 is off:
1. Install **Termux** on your phone/tablet (from F-Droid / GitHub releases) and run:
   ```bash
   pkg update && pkg install -y python android-tools git
   git clone https://github.com/RamprakashRP/ROXY.git && cd ROXY
   pip install httpx python-dotenv
   adb connect <TV_IP>:5555
   PYTHONPATH=src python -m roxy.clients.android_tv \
       --url "https://roxy.ramprakashraja.dev" \
       --token "<YOUR_TV_BEARER_TOKEN>" \
       --tv-ip "<TV_IP>"
   ```
