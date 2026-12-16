# ROXY — Cloud Deployment & Security Guide

Running ROXY in the cloud keeps your HP OMEN 16 laptop unloaded while keeping your Samsung S26 Ultra, Google Android TV, Echo Dot, and Ray-Ban Meta connected 24/7.

---

## 1. Cost-Optimal Cloud Hosting Options
1. **Oracle Cloud Free Tier / Cheap VPS (\$0–\$5/mo) + Docker Compose + Cloudflare Tunnel (Recommended):**
   - Full 24/7 uptime, persistent `roxy_data` SQLite volume, zero cold-start lag for WebSockets & Alexa 8s timeout.
2. **Railway / Fly.io (with persistent volume mounted at `/app/data`):**
   - Deploy straight from the `Dockerfile` and set environment variables from `.env.example`.

---

## 2. Production `.env` Checklist
Before running in `ROXY_ENV=production`:
1. Set a strong `ROXY_GATEWAY_ADMIN_KEY` (`openssl rand -hex 32` or Python `secrets.token_urlsafe(32)`). Production startup refuses to run with an ephemeral admin key.
2. Keep `GOOGLE_AI_STUDIO_API_KEY` only in `.env` / cloud secret manager—never in Git.
3. Optional free/open-weight cloud fallback (e.g., Groq free tier or OpenRouter `:free`):
   ```env
   ROXY_FALLBACK_LLM_BASE_URL=https://api.groq.com/openai/v1
   ROXY_FALLBACK_LLM_API_KEY=your_groq_key
   ROXY_FALLBACK_LLM_MODEL=llama-3.3-70b-versatile
   ROXY_PREFER_FALLBACK_FOR_FAST=false
   ```
4. Rate limiting defaults to `60` requests/minute per device (`ROXY_RATE_LIMIT_PER_MINUTE=60`).

---

## 3. Secure Remote Networking (HTTPS / WSS)
Never expose raw HTTP port `8000` directly to the public internet without TLS:
- **Option A — Cloudflare Tunnel (Best for Echo Dot + External Mobile):**
  - Run `docker compose --profile tunnel up -d` with `CLOUDFLARE_TUNNEL_TOKEN` pointing `https://roxy.yourdomain.com` -> `http://roxy-gateway:8000`. Gives automatic TLS (`https://` and `wss://`) with zero open firewall ports.
- **Option B — Tailscale (Best for Private Devices Only):**
  - Keep port `8000` bound to `127.0.0.1` or Tailscale interface and enable `tailscale serve https / http://127.0.0.1:8000`.

---

## 4. Rotating Compromised Device Tokens
If a phone or client token is ever exposed:
```http
POST /v1/devices/{device_id}/rotate
X-Admin-Key: <ROXY_GATEWAY_ADMIN_KEY>
```
This immediately invalidates the old token hash, disconnects any active WebSocket with `4401`, and returns a fresh `bearer_token`.
