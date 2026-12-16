# ROXY — Cloud Deployment & Name.com Live Setup Guide

Running ROXY in the cloud keeps your HP OMEN 16 laptop unloaded while keeping your Samsung S26 Ultra, Galaxy Tab Ultra, Google Android TV, Echo Dot, and Ray-Ban Meta connected 24/7 at `https://roxy.ramprakashraja.dev`.

---

## 1. Hosting Comparison (Where ROXY's Docker Container Runs)

| Option | Cost | Pros | Cons | Best For |
| :--- | :--- | :--- | :--- | :--- |
| **Railway / Render / Fly.io** *(Managed PaaS)* | ~\$0–\$5/mo | Push GitHub/Dockerfile -> instant HTTPS + WSS URL, auto-restarts, 5-minute setup | Free tiers may sleep on inactivity or have small persistent volume limits | Fastest zero-DevOps go-live |
| **Oracle Cloud Free Tier / VPS + Cloudflare Tunnel** | \$0 (Oracle Always Free ARM) or ~\$4–\$6/mo VPS | 24/7 always-on, full persistent `roxy_data` SQLite volume, zero cold start | Initial Linux + Docker Compose setup | Best long-term \$0/low-cost 24/7 hub |
| **Laptop + `cloudflared` Tunnel** *(Temporary)* | \$0 | Works immediately for live testing | Stops when OMEN 16 sleeps/shuts down | Short-term testing only |

---

## 2. Connecting `roxy.ramprakashraja.dev` on Name.com

Your main portfolio (`https://www.ramprakashraja.dev/`) stays completely untouched. Add **one subdomain record** in **Name.com → My Domains → `ramprakashraja.dev` → Manage DNS Records**:

1. **Direct Azure VM + Caddy Automatic HTTPS (Ports 80 & 443 open — Recommended):**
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
