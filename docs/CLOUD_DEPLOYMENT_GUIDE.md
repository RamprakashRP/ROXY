# ROXY — Cloud Deployment & Name.com Live Setup Guide

Running ROXY in the cloud keeps your HP OMEN 16 laptop unloaded while keeping your Samsung S26 Ultra, Galaxy Tab Ultra, Google Android TV, Echo Dot, and Ray-Ban Meta connected 24/7 at `https://roxy.ramprakashraja.dev`.

---

## 1. Hosting Comparison (Where ROXY's Docker Container Runs)

| Option | Cost | Pros | Cons | Best For |
| :--- | :--- | :--- | :--- | :--- |
| **Azure Container Apps (`minReplicas: 0`) + GHCR (`$0`) + Azure Files (`~$0.05/mo`)** *(Recommended)* | **~\$0.05/mo** idle (`\$0` compute + `\$0` IP + `\$0` TLS) | Auto-scales to `0` when unused, auto-wakes on open, free managed HTTPS/WSS for `roxy.ramprakashraja.dev` | `~5–15s` cold wake after idle; use `ROXY_SQLITE_JOURNAL_MODE=DELETE` on Azure Files SMB | Zero wasted credits when idle for weeks |
| **Azure VM (`B2pts_v2`) + `roxy-ip` + Caddy** | **~\$3.65/mo** Year 1 credit | Always on 24/7, `<1ms` local SQLite WAL, zero cold start | Standard Public IP bills `~\$3.65/mo` even if VM is stopped | 24/7 Echo Dot & live 30s alarms |
| **Railway / Render / Fly.io** *(Managed PaaS)* | ~\$0–\$5/mo | Push GitHub/Dockerfile -> instant HTTPS + WSS URL | Free tiers sleep & have ephemeral disks | Quick experiments |

---

## 2. Connecting `roxy.ramprakashraja.dev` on Name.com

Your main portfolio (`https://www.ramprakashraja.dev/`) stays completely untouched. Add **one subdomain record** in **Name.com → My Domains → `ramprakashraja.dev` → Manage DNS Records**:

1. **Azure Container Apps (`minReplicas: 0` + Free Managed TLS — Recommended):**
   - Push the Docker image to **GitHub Container Registry (`ghcr.io/ramprakashrp/roxy:latest`)** (`\$0`, avoids Azure Container Registry's `~\$5/mo` fee).
   - Set `ROXY_SQLITE_JOURNAL_MODE=DELETE` when mounting an **Azure Files** share at `/app/data`.
   - In Azure Container Apps → **Custom domains → Add custom domain**, bind `roxy.ramprakashraja.dev` with **Managed certificate** (`\$0`) and add the shown `CNAME` + `asuid.roxy` `TXT` record in **Name.com**.
2. **Direct Azure VM + Caddy Automatic HTTPS (Ports 80 & 443 open):**
   - In Name.com, add:
     - **Type:** `A`
     - **Host:** `roxy` *(so it creates `roxy.ramprakashraja.dev`)*
     - **Answer:** `<Your Azure VM Public IP>`
     - **TTL:** `300`
   - On the Azure VM (`Standard_B2pts_v2` ARM64 Ubuntu 24.04), run:
     ```bash
     docker compose --profile caddy up -d --build
     ```
2. **If using Railway / Render / Fly.io:**
   - Add a custom domain `roxy.ramprakashraja.dev` inside your cloud host dashboard; it will give you a target hostname (e.g., `xxxx.up.railway.app` or `roxy-app.onrender.com`).
   - In Name.com, add:
     - **Type:** `CNAME`
     - **Host:** `roxy`
     - **Answer / Target:** `<your-host-target>`
     - **TTL:** `300`
3. **If using Cloudflare Tunnel on a VPS:**
   - Either point a `CNAME` (`roxy` -> `<tunnel-id>.cfargotunnel.com`) or manage DNS via Cloudflare NS and route `roxy.ramprakashraja.dev -> http://roxy-gateway:8000`.

---

## 3. Production `.env` Checklist

Before running in `ROXY_ENV=production`:
1. Set `ROXY_PUBLIC_URL=https://roxy.ramprakashraja.dev` (automatically adds CORS origin and sets the Google Calendar OAuth callback to `https://roxy.ramprakashraja.dev/v1/calendar/oauth/callback`).
2. Set a strong `ROXY_GATEWAY_ADMIN_KEY` (`openssl rand -hex 32` or Python `secrets.token_urlsafe(32)`). Production mode refuses to boot without an explicit admin key.
3. Keep `GOOGLE_AI_STUDIO_API_KEY` only in `.env` / cloud secret variables—never in Git.
4. *(Optional)* Free/open-weight cloud fallback (Groq / OpenRouter):
   ```env
   ROXY_FALLBACK_LLM_BASE_URL=https://api.groq.com/openai/v1
   ROXY_FALLBACK_LLM_API_KEY=your_groq_key
   ROXY_FALLBACK_LLM_MODEL=llama-3.3-70b-versatile
   ROXY_PREFER_FALLBACK_FOR_FAST=false
   ```
5. *(Optional)* Live Google Calendar OAuth2 sync:
   ```env
   ROXY_GOOGLE_CLIENT_ID=your_oauth_client_id
   ROXY_GOOGLE_CLIENT_SECRET=your_oauth_client_secret
   ROXY_GOOGLE_CALENDAR_ID=primary
   ```
   Add `https://roxy.ramprakashraja.dev/v1/calendar/oauth/callback` as an Authorized Redirect URI in Google Cloud Console.
6. Background proactive alarm scheduler runs automatically every `ROXY_SCHEDULER_INTERVAL_SECONDS=30` seconds (`ROXY_SCHEDULER_ENABLED=true`).

---

## 4. Rotating Compromised Device Tokens

If a phone or client token is ever exposed:
```http
POST /v1/devices/{device_id}/rotate
X-Admin-Key: <ROXY_GATEWAY_ADMIN_KEY>
```
This immediately invalidates the old token hash, disconnects any active WebSocket with `4401`, and returns a fresh `bearer_token`.
