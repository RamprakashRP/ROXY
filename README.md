# ROXY — Personal AI Assistant

**ROXY** is a Jarvis-inspired personal AI assistant designed as a **central cloud-first AI brain & device gateway** (Hub) connecting everyday devices (Spokes):
- **Windows Laptop** (lightweight client — heavy AI compute stays in the cloud)
- **Samsung S26 Ultra** (Android mobile client)
- **Google Android TV** (living-room media & control)
- **Amazon Echo Dot** (external device bridge)
- **Ray-Ban Meta Glasses** (external wearable bridge)

---

## Core Architecture
- **Hub-and-Spoke:** One unified brain, memory, persona, and tool suite serving all devices over a standard Gateway API.
- **Hybrid Cloud-First Compute:** Uses fast/light routing for simple commands and frontier Gemini models via Google AI Studio for complex reasoning—keeping the Windows laptop fast and unloaded.
- **ROXY Persona:** Warm, loyal, admiring female assistant with a subtle playful/flirty tone and voice accent, balanced with strict honesty and concise mode for quick commands.
- **Two-Tier Safety:** Safe reads/controls auto-execute; external or destructive actions require confirmation.

---

## Project Documentation & Rules
- **Workspace Rules:** [AGENTS.md](AGENTS.md) and `.agents/rules/`
- **Modules Roadmap:** [docs/MODULES_ROADMAP.md](docs/MODULES_ROADMAP.md)
- **Changelog:** [docs/CHANGELOG.md](docs/CHANGELOG.md)
- **Issues & Decisions Log:** [docs/ISSUES_AND_DECISIONS.md](docs/ISSUES_AND_DECISIONS.md)
- **Ideas & Future Modules:** [docs/IDEAS_AND_FUTURE_MODULES.md](docs/IDEAS_AND_FUTURE_MODULES.md)
- **Device Integration Guide:** [docs/DEVICE_INTEGRATION_GUIDE.md](docs/DEVICE_INTEGRATION_GUIDE.md)
- **Cloud Deployment Guide:** [docs/CLOUD_DEPLOYMENT_GUIDE.md](docs/CLOUD_DEPLOYMENT_GUIDE.md)

---

## Setup & Quick Start (Module 1)
1. Copy `.env.example` to `.env` and set `GOOGLE_AI_STUDIO_API_KEY` (never commit `.env`).
2. Create the virtual environment and install dependencies:
   ```powershell
   uv venv .venv
   uv pip install --python .\.venv\Scripts\python.exe -e ".[dev]"
   ```
3. Run tests and lint checks:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   .\.venv\Scripts\ruff.exe check src tests
   ```
4. Launch the interactive CLI:
   ```powershell
   .\.venv\Scripts\python.exe -m roxy.cli
   ```
5. Launch the Central Device Gateway & Cross-Device Web UI/PWA (REST + WebSocket Hub + `/ui/` on port `8000`):
   ```powershell
   .\.venv\Scripts\python.exe -m roxy.gateway.app
   ```
   Open `http://127.0.0.1:8000/ui/` in Edge/Chrome (Windows Laptop) or Chrome (Samsung S26 Ultra / Galaxy Tab Ultra) to pair your device and install ROXY as a standalone dark app.
   (Or `roxy-server` when the venv is activated. Endpoints: `GET /ui/`, `GET /health`, `POST /v1/devices/register`, `POST /v1/chat`, `GET /v1/ui/bootstrap`, `POST /v1/notifications/push`, `GET /v1/voice/presets`, `POST /v1/voice/speak`, `POST /v1/voice/transcribe`, `WS /v1/ws`.)
6. Audition ROXY's female accents in the CLI with `/voice audition` and set your favorite with `/voice accent <preset_id>`.
