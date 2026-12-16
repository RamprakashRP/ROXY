---
description: Security rules for API keys, .env secrets, device authentication, and safe Git hygiene.
---

# Security & Secrets Rules

## 1. Never Commit Secrets
- **NEVER** commit `.env`, API keys, tokens, passwords, or personal credentials to Git.
- Store all secrets in `.env` (which MUST remain in `.gitignore`) and document variable names with safe placeholder values in `.env.example`.
- Before every `git commit`, inspect staged files (`git diff --cached` / `git status`) to confirm no secrets or `.env` files are staged.

## 2. Gateway & Device Security
- All external requests to the ROXY Gateway must require authenticated device tokens or secure tunnel/VPN access (e.g., Tailscale / Cloudflare Tunnel / Bearer tokens).
- Never expose unauthenticated local/cloud control endpoints to the public internet.
