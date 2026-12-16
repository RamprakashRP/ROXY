# ROXY — Modules Roadmap

ROXY is built **one cohesive module at a time**. Each module groups related subparts into a complete functional category so we finish a whole capability cleanly before moving to the next.

**Status Legend:** `[ ]` Planned · `[~]` In Progress · `[x]` Completed

---

## Module 0: Project Foundation, Rules, Logs & Repo Setup `[x]`
> Establish the project brain rules, documentation logs, security hygiene, and Git workflow.
- [x] **0.1** Set up `AGENTS.md` and `.agents/rules/` long-term operational rules
- [x] **0.2** Create cohesive `MODULES_ROADMAP.md`
- [x] **0.3** Initialize `CHANGELOG.md`, `ISSUES_AND_DECISIONS.md`, and `IDEAS_AND_FUTURE_MODULES.md`
- [x] **0.4** Configure `.gitignore`, `.env` (secrets), `.env.example`, and `README.md`
- [x] **0.5** Initialize Git repository, link `origin`, and push Module 0 milestone

---

## Module 1: Core Brain, Hybrid LLM Router & ROXY Persona Engine `[x]`
> Build the central AI reasoning core powered by Google AI Studio (Gemini) with hybrid routing and ROXY's personality.
- [x] **1.1** Project runtime & package setup (lightweight Python structure, `pyproject.toml`, `pydantic-settings` config loader, `.env` validation)
- [x] **1.2** Google AI Studio / Gemini client (`google-genai`) + Hybrid Model Router (`gemini-3.5-flash-lite` fast tier vs. `gemini-3.6-flash` reasoning tier)
- [x] **1.3** ROXY Persona Engine (female assistant persona: warm, admiring, loyal exclusively to the user, playful/flirty tone, configurable `"Sir"` honorific, honest technical grounding, concise mode for quick commands)
- [x] **1.4** Tool/Function-calling framework & Tier 1 (auto) / Tier 2 (confirm) safety gate
- [x] **1.5** Interactive CLI test harness (`roxy-cli`) & automated unit tests for router, persona, and tool safety

---

## Module 2: Unified Memory, Context & Persistence `[ ]`
> Give ROXY continuity across devices and sessions so she remembers conversations, preferences, and user context.
- [ ] **2.1** Short-term cross-device conversation buffer (shared session state across Phone, TV, Laptop, Echo Dot, Ray-Ban Meta)
- [ ] **2.2** Structured user profile & preference store (SQLite/Postgres cloud-ready schema)
- [ ] **2.3** Long-term episodic & semantic memory (embedding + retrieval of past facts, routines, and notes)
- [ ] **2.4** Memory inspection, forgetting/editing controls, and tests

---

## Module 3: Central Device Gateway & Communication Protocol `[ ]`
> Create the device-agnostic Hub API so all external device projects and clients talk to ROXY seamlessly.
- [ ] **3.1** Unified message & event schema (`device_id`, `device_type`, `room`, `modality`, `session_id`)
- [ ] **3.2** FastAPI REST + bidirectional WebSocket Gateway for real-time text/audio/status events
- [ ] **3.3** Device registry & per-device Bearer token authentication
- [ ] **3.4** Context-aware device routing (knowing which device/room the user spoke from and where to reply)
- [ ] **3.5** Proactive push/notification channel (allowing ROXY to initiate alerts/briefings to devices)

---

## Module 4: Voice Pipeline (STT, Custom ROXY TTS & Streaming) `[ ]`
> Give ROXY her signature voice, low-latency streaming audio, and smooth conversation flow.
- [ ] **4.1** Voice Activity Detection (VAD) & low-latency Speech-to-Text (STT) integration
- [ ] **4.2** Custom ROXY female TTS integration (warm, admiring, subtle flirty accent/cadence, tunable speed/emotion)
- [ ] **4.3** Sentence-by-sentence LLM → TTS streaming pipeline to minimize response latency (<1.5s target)
- [ ] **4.4** Barge-in / interruption handling & audio format negotiation across devices

---

## Module 5: Everyday Tasks & Daily Automation Suite `[ ]`
> Populate and build the user's daily-life capabilities one cohesive batch at a time (to be detailed with user's feature list).
- [ ] **5.1** Core daily essentials (Reminders, timers, alarms, daily briefings, quick notes)
- [ ] **5.2** Personal productivity integrations (Google Calendar, Gmail/Email triage, To-do/Task management)
- [ ] **5.3** Web search, real-time info, and research assistant tools
- [ ] **5.4** Windows Laptop lightweight companion actions (app launch, media, clipboard/files with Tier 2 confirmations)
- [ ] **5.5** Scheduled proactive routines (morning summary, evening wrap-up, custom triggers)

---

## Module 6: Device Clients & External Bridge Connectors `[ ]`
> Connect each target device cleanly to the ROXY Gateway.
- [ ] **6.1** **Samsung S26 Ultra (Android):** Mobile companion app / background voice & notification bridge
- [ ] **6.2** **Google Android TV:** TV control adapter (ADB / Cast / Android TV Remote / media & app control)
- [ ] **6.3** **Amazon Echo Dot Connector:** Standardized webhook/adapter contract for the user's Echo Dot setup
- [ ] **6.4** **Ray-Ban Meta Glasses Connector:** Standardized audio/event contract for the user's existing Ray-Ban Meta project
- [ ] **6.5** **Windows Laptop Client:** Lightweight tray/hotkey client (minimal CPU/RAM footprint)

---

## Module 7: Cloud Deployment, Hardening & Issue Audit `[ ]`
> Deploy ROXY to the cloud so the Windows laptop stays unloaded, secure remote access, and audit every open issue.
- [ ] **7.1** Containerization (`Dockerfile` / `docker-compose`) & cloud hosting deployment (VPS / Cloud Run / Railway / Fly.io)
- [ ] **7.2** Secure remote networking (HTTPS/WSS, Tailscale or Cloudflare Tunnel, secret rotation)
- [ ] **7.3** Cost & inference optimization cascade (Tier 0 zero-API deterministic handlers, free/ultra-cheap model routing before frontier Gemini, token budgets, silence filtering, rate limits) — `IDEA-003`
- [ ] **7.4** Full audit & resolution of every remaining `OPEN` issue in `docs/ISSUES_AND_DECISIONS.md`
