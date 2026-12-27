# ROXY — Issues & Decisions Log

This document records:
1. **Architectural & Technical Decisions (`DEC-XXX`)**: Why we chose a specific approach, language, model, file layout, or protocol, along with all alternatives considered.
2. **Project Issues (`ISSUE-XXX`)**: Every bug, limitation, or anticipated challenge we encounter—kept `OPEN` until verified and fixed, then updated to `RESOLVED` with root cause, options considered, and final solution.

---

## Part 1: Architectural & Technical Decisions

### DEC-001 — Hub-and-Spoke Architecture (Central Brain + Device Clients)
- **Date:** 2026-12-16 (Module 0)
- **Context:** ROXY needs to run seamlessly across a Windows Laptop, Samsung S26 Ultra, Google Android TV, Amazon Echo Dot, and Ray-Ban Meta Glasses, where separate device projects handle device-specific hardware.
- **Options Considered:**
  1. *Independent AI per device* — Each device project embeds its own LLM calls, prompts, and memory.
  2. *Hub-and-Spoke (Central ROXY Brain + Thin Device Clients)* — This repo hosts the brain, memory, persona, and tools; devices communicate over a unified API/WebSocket gateway.
- **Chosen Path & Why:** **Option 2 (Hub-and-Spoke).** Guarantees one shared memory, consistent ROXY personality, zero duplicated tool logic, and instant cross-device handoff (start on glasses/phone, continue on laptop/TV).

### DEC-002 — Hybrid Cloud-First Compute Strategy
- **Date:** 2026-12-16 (Module 0)
- **Context:** The user works on a Windows laptop (no dedicated heavy desktop workstation) and wants fast responses without overloading laptop CPU/RAM/GPU.
- **Options Considered:**
  1. *100% Local AI (Ollama/local LLM + local Whisper + local TTS on laptop)* — Zero API cost, full offline privacy, but heavy VRAM/RAM usage, fan noise, battery drain, and weaker tool-calling compared to frontier models.
  2. *100% Frontier Cloud APIs* — Best intelligence and zero laptop load, but higher cost if every trivial intent hits a large model.
  3. *Hybrid Cloud-First* — Fast/cheap cloud models (e.g., Gemini Flash) + lightweight local/rule-based routing for simple commands, escalating to stronger frontier Gemini/reasoning models for complex planning/tasks, with cloud hosting for the core server.
- **Chosen Path & Why:** **Option 3 (Hybrid Cloud-First).** Keeps the Windows laptop completely light and responsive while preserving frontier intelligence and controlling API costs.

### DEC-003 — Cloud-Deployable Central Server (Offloading the Laptop)
- **Date:** 2026-12-16 (Module 0)
- **Context:** The user wants ROXY available whenever needed across mobile/wearable/TV devices without keeping a heavy server running on their Windows laptop.
- **Options Considered:**
  1. *Run permanently on Windows laptop* — Laptop sleep/battery/travel breaks Echo Dot, TV, and phone access.
  2. *Cloud-deployable backend (stateless/DB-backed container) with optional local dev mode* — Runs 24/7 in the cloud (e.g., Cloud Run / Railway / Fly.io / small VPS) and stays reachable from anywhere, while still allowing local development/testing on the laptop.
- **Chosen Path & Why:** **Option 2 (Cloud-First Backend with local dev parity).** Ensures 24/7 uptime for Phone, Ray-Ban Meta, Echo Dot, and TV without straining the laptop.

### DEC-004 — Modular Voice Pipeline (STT → LLM → Custom TTS) vs. End-to-End Speech API
- **Date:** 2026-12-16 (Module 0)
- **Context:** ROXY must sound like a female assistant with a distinct warm, admiring, slightly playful/flirty voice and accent, while still supporting low-latency conversation.
- **Options Considered:**
  1. *End-to-End Speech-to-Speech API only (e.g., Gemini Live / OpenAI Realtime)* — Lowest latency (~300–500ms), but limited control over custom voice identity, accent, and fine-tuned persona routing.
  2. *Modular Streaming Pipeline (VAD + STT → LLM → Custom TTS)* — Full control over voice cloning/selection, accent, emotional cadence, and hybrid LLM routing, with streaming sentence-by-sentence playback (~0.8–1.5s latency).
- **Chosen Path & Why:** **Option 2 (Modular Streaming Pipeline)** as primary architecture (with room to test Gemini Live later as an optional low-latency mode if desired), because voice identity and custom ROXY persona control are core requirements.

### DEC-005 — Two-Tier Action Confirmation Safety Model
- **Date:** 2026-12-16 (Module 0)
- **Context:** An everyday personal AI with access to email, calendar, files, and devices can cause accidental damage if it mishears a command.
- **Options Considered:**
  1. *Auto-execute everything* — Fast, but risky for deletes, emails, or system commands.
  2. *Confirm everything* — Annoying and ruins the Jarvis experience for simple lookups/TV controls.
  3. *Two-Tier Safety Gate* — Auto-execute safe/reversible actions (Tier 1); require explicit confirmation for external/destructive/financial actions (Tier 2).
- **Chosen Path & Why:** **Option 3 (Two-Tier Safety Gate).** Best balance of speed and safety.

### DEC-006 — Documentation & Git Discipline Structure
- **Date:** 2026-12-16 (Module 0)
- **Context:** Long-term multi-module project across devices needs durable memory so nothing is forgotten over time.
- **Options Considered:**
  1. *Ad-hoc README notes* — Gets outdated fast.
  2. *`.agents/rules/` + dedicated `MODULES_ROADMAP.md`, `CHANGELOG.md`, `ISSUES_AND_DECISIONS.md`, and `IDEAS_AND_FUTURE_MODULES.md` + per-prompt/per-module Git commits.*
- **Chosen Path & Why:** **Option 2.** Automatically guides every future AI session and keeps complete human-readable history in Git.

### DEC-007 — Python 3.11+ & Official `google-genai` SDK for Central Brain
- **Date:** 2026-12-16 (Module 1)
- **Context:** Needed to pick the primary backend language, config loader, and Gemini SDK for the central ROXY Hub.
- **Options Considered:**
  1. *Node.js / TypeScript* — Strong WebSocket/JSON ergonomics, but weaker native ecosystem for future Python voice/audio/VAD/embedding tools.
  2. *Python 3.11+ with legacy `google-generativeai` SDK* — Deprecated SDK package.
  3. *Python 3.11+ with official `google-genai` SDK + `pydantic-settings`* — Active official Google AI Studio SDK, clean async/FastAPI path for Module 3, strict `.env` validation, and seamless voice/AI library support for Module 4.
- **Chosen Path & Why:** **Option 3 (Python 3.11+ + `google-genai` + `pydantic-settings`).** Best ecosystem alignment across Gemini, FastAPI Gateway, memory embeddings, and voice pipelines.

### DEC-008 — Zero-Latency Heuristic Hybrid Router & Verified Gemini Models
- **Date:** 2026-12-16 (Module 1)
- **Context:** Hybrid compute requires splitting trivial/fast commands from deep planning/coding requests without adding noticeable lag or burning quota.
- **Options Considered:**
  1. *LLM-based pre-router call* — Adds an extra 400–800ms network round-trip before every response.
  2. *Deterministic heuristic `HybridRouter` (`FAST` vs `REASONING`) with explicit override* — Zero added latency, predictable routing, configurable model IDs via `.env`.
- **Chosen Path & Why:** **Option 2 (`HybridRouter` + `gemini-3.5-flash-lite` Fast / `gemini-3.6-flash` Reasoning).** Live API probing showed `gemini-3.5-flash-lite` (~750ms) and `gemini-3.6-flash` (~1.2s) respond reliably with low latency on the active AI Studio key, while remaining overridable via `.env`.

### DEC-009 — Dynamic Persona Engine with Anti-Sycophancy Separation
- **Date:** 2026-12-16 (Module 1)
- **Context:** ROXY needs a devoted, admiring, playfully flirtatious female persona addressing the user as `"Sir"` (with easy runtime/config customization), without lying or slowing down short commands.
- **Options Considered:**
  1. *Single static system prompt string* — Hard to change honorific, tone level, or verbosity dynamically.
  2. *`PersonaProfile` + `build_system_prompt(...)` separating style (`honorific`, `flirt_level`, `response_mode`) from non-negotiable honesty/safety rules, paired with `update_user_honorific` tool.*
- **Chosen Path & Why:** **Option 2.** Lets the user switch honorific (`"Sir"` -> anything else) or toggle `concise` mode anytime while keeping factual honesty intact.

### DEC-010 — Promoting Inference Cost Optimization to Module 2 (Tier 0 + Cache + Token Diet)
- **Date:** 2026-12-16 (Module 2)
- **Context:** Live CLI testing showed simple `"hi"` greetings were hitting Gemini (`4739ms`, `652 tokens`). Probing Gemma models (`gemma-4-26b-a4b-it`, `gemma-4-31b-it`) on AI Studio returned `503 UNAVAILABLE` and `504 DEADLINE_EXCEEDED`, making them unreliable as primary fast handlers.
- **Options Considered:**
  1. *Run a local LLM (Ollama) on the Windows laptop* — Avoids API credits, but loads the user's laptop CPU/RAM/battery (violating laptop-relief rule).
  2. *Rely on Gemma 4 on AI Studio* — Currently unstable (`503`/`504`).
  3. *Deterministic Tier 0 Local Handlers + Normalized TTL Cache + Prompt/Tool Diet + Daily Budget* — Zero laptop load, <1ms latency, 0 tokens for common turns, and ~65% token reduction on pure Q&A cloud calls.
- **Chosen Path & Why:** **Option 3** now in Module 2, with optional open-weight/free cloud fallback (e.g., Groq/Gemma when stable) reserved for Module 9.3.

### DEC-011 — Inserting Personal Customization as Module 4 (Post-Memory, Pre-Gateway)
- **Date:** 2026-12-16 (Post-Module 2)
- **Context:** User requested a Personal Customization capability (`IDEA-004`) so ROXY knows everything about them (identity, routines, contacts, tastes, goals, boundaries) instead of acting generic, and added the rule to evaluate roadmap order before logging any new feature.
- **Options Considered:**
  1. *Append at the end (Module 9)* — Delays personalization until after devices, voice, and daily tasks are already built without knowing the user.
  2. *Merge into Module 3 (Memory)* — Overloads Module 3 (which builds the underlying storage/embedding engine) with interactive onboarding, personal schema design, and privacy controls.
  3. *Insert as Module 4 right after Module 3 (Unified Memory) and before Module 5 (Device Gateway), pushing Gateway/Voice/Tasks/Clients/Deployment down by 1 (Modules 5–9).*
- **Chosen Path & Why:** **Option 3 (Insert as Module 4).** Personal Customization directly depends on Module 3's persistent profile & semantic memory database, and completing it *before* Modules 5–8 ensures that when devices, voice, and daily tasks come online, ROXY already knows who the user is.

### DEC-012 — Scheduling Obsidian Markdown Vault Sync as Optional Module 10 (Keeping Modules 3–4 DB-Native)
- **Date:** 2026-12-16 (Pre-Module 3)
- **Context:** Evaluated using Obsidian as a companion knowledge/note interface for ROXY.
- **Options Considered:**
  1. *Use Obsidian Markdown files as the primary memory/profile backend in Modules 3–4* — Introduces cloud-vs-local sync conflicts and slow file parsing for real-time cross-device use.
  2. *Insert Obsidian as an optional Module 10 bridge after core DB-native memory, personalization, daily notes, and cloud deployment.*
- **Chosen Path & Why:** **Option 2 (Module 10).** Keeps Modules 3 & 4 fast, database-native, and conflict-free across S26 Ultra, Android TV, Echo Dot, and Ray-Ban Meta, while enabling an optional Obsidian dashboard later.

### DEC-013 — SQLite + Deterministic Local BLAKE2b Hybrid Embeddings for Module 3
- **Date:** 2026-12-16 (Module 3)
- **Context:** Module 3 needed persistent cross-device memory and semantic recall without overloading the Windows laptop with heavy local ML frameworks or burning Gemini API credits on every embedding lookup.
- **Options Considered:**
  1. *Local PyTorch / `sentence-transformers`* — Hundreds of MBs + heavy RAM/CPU on laptop.
  2. *Cloud Gemini Embeddings on every turn* — Adds latency and API dependency/cost to every recall.
  3. *SQLite (WAL mode, thread-safe) + BLAKE2b `LocalHashedEmbedder` + lexical overlap hybrid scoring (with optional `GeminiEmbedder` toggle).*
- **Chosen Path & Why:** **Option 3.** Zero laptop bloat, 0 API tokens for memory saves/recalls, deterministic vectors across restarts, and a clean `EmbeddingProvider` interface to swap to `GeminiEmbedder` or Postgres in Module 9 cloud deployment.

### DEC-014 — One-Shot Gemini Profile Export + Gap-Only Onboarding for Module 4
- **Date:** 2026-12-16 (Module 4)
- **Context:** User's existing Gemini chat already holds extensive personal knowledge, and Google does not expose a consumer API for ROXY to pull private Gemini app memories remotely.
- **Options Considered:**
  1. *Manual full interview* — Forces user to re-type dozens of facts Gemini already knows.
  2. *One-shot structured Gemini export prompt + resilient JSON/markdown importer + gap-only follow-up Q&A (`onboarding.py`).*
- **Chosen Path & Why:** **Option 2.** Lets the user copy-paste one prompt into Gemini, import all known facts in 0 API tokens, and only answer remaining missing gaps, while persisting everything DB-natively in SQLite (`data/` gitignored).

### DEC-015 — FastAPI + WebSockets + SHA-256 Device Tokens + Same-Room Deduplication for Module 5
- **Date:** 2026-12-16 (Module 5)
- **Context:** Needed a unified Hub API for Samsung S26 Ultra, Google Android TV, HP OMEN 16, Echo Dot, and Ray-Ban Meta—all co-located in the user's `bedroom`—with bidirectional push support and safe multi-device auth.
- **Options Considered:**
  1. *REST polling only* — No real-time proactive pushes or cross-device response forwarding.
  2. *FastAPI REST + WebSocket Hub sharing SQLite connection, SHA-256 hashed Bearer tokens, `X-Admin-Key` registration, and `DeviceContextArbitrator`.*
- **Chosen Path & Why:** **Option 2.** Gives real-time bidirectional events plus REST fallback for simple webhook bridges (Echo Dot), prevents bedroom mic collisions via short-window deduplication, and queues offline notifications reliably.

### DEC-016 — Free Expressive Voice Stack (`edge-tts` + Pure-Python VAD + Pluggable STT) for Module 6
- **Date:** 2026-12-16 (Module 6)
- **Context:** User wanted an expressive, accent-rich female voice for ROXY at \$0 API cost without loading the HP OMEN 16 laptop with multi-GB PyTorch weights, and wanted to audition multiple accents before locking one.
- **Options Considered:**
  1. *Paid ElevenLabs/Cartesia* — High quality, but charges per character.
  2. *GPU-heavy Chatterbox/Fish Speech* — Great cloning, but requires 6–8GB+ VRAM and isn't cloud-CPU-friendly.
  3. *`edge-tts` neural voices (6 presets across British, American, Australian, Indian-English) + bounded `TTSAudioCache` + pure-Python `VoiceActivityDetector` + pluggable `GeminiAudioSTT`/`GroqWhisperSTT`.*
- **Chosen Path & Why:** **Option 3.** Zero GPU/VRAM load, \$0 TTS cost, rich tunable accents ready for live auditioning, and clean protocol interfaces to drop in `Kokoro-82M` or `ElevenLabs` later.

### DEC-017 — Dual Favorite Voice Support (`british_playful` Libby & `american_warm` Ava)
- **Date:** 2026-12-16 (Module 6 Follow-up)
- **Context:** After auditioning all 6 presets, the user liked both `british_playful` (Libby) and `american_warm` (Ava) and wants to keep both accessible and switch effortlessly while deciding long-term.
- **Chosen Path & Why:** Added `FAVORITE_VOICE_PRESETS = ("british_playful", "american_warm")`, `/voice swap` in CLI, and `POST /v1/voice/presets/toggle` on the Gateway with SQLite persistence.

### DEC-018 — Database-Backed Tasks, Free DuckDuckGo Search & Action-Queue Pattern for Module 7
- **Date:** 2026-12-16 (Module 7)
- **Context:** Needed alarms/reminders, calendar, briefings, phone calls, TV on/off, coding/web search, and Waterloo deal hunting without external OAuth blockers or paid search API keys, while keeping piracy/DRM circumvention strictly excluded.
- **Options Considered:**
  1. *Hard-require Google Calendar OAuth & paid SerpAPI/Tavily keys* — Blocks setup and adds ongoing costs.
  2. *SQLite-backed tasks/calendar/deals + zero-key DuckDuckGo search + Gateway device action queue (`google-android-tv`, `samsung-s26-ultra`) ready for Module 8 hardware adapters.*
- **Chosen Path & Why:** **Option 2.** Works immediately out of the box at \$0 extra API cost, supports offline/queued device actions, and cleanly separates brain intents (Module 7) from device drivers (Module 8).

### DEC-019 — Device Bridge Endpoints + Lightweight Client SDK + Allowlisted ADB for Module 8
- **Date:** 2026-12-16 (Module 8)
- **Context:** User already maintains separate external device setups for Echo Dot and Ray-Ban Meta and needs clean, safe integration for Samsung S26 Ultra, Google Android TV, and HP OMEN 16 without heavy laptop apps.
- **Options Considered:**
  1. *Embed Android/Alexa/Meta repositories directly inside this repo* — Bloats the central brain repo and duplicates existing user projects.
  2. *Expose dedicated Gateway bridge endpoints (`/v1/bridges/echo-dot`, `/v1/bridges/rayban-meta`, `/v1/bridges/s26-ultra`, `/v1/bridges/contracts`) + lightweight `roxy.clients` SDK, `AndroidTVAdapter`, and `WindowsLaptopClient`.*
- **Chosen Path & Why:** **Option 2.** Clean separation of concerns, zero laptop overhead, and immediate plug-in compatibility for every external device project.

### DEC-020 — Containerization, Sliding-Window Rate Limiting & OpenAI-Compatible Fallback for Module 9
- **Date:** 2026-12-16 (Module 9)
- **Context:** Needed 24/7 cloud deployment with zero laptop load, brute-force/spam protection, compromised-token rotation, and an optional open-weight/free LLM fallback (`ISSUE-015`).
- **Options Considered:**
  1. *Bare `uvicorn` with no rate limits or fallback* — Vulnerable to client loops and single-provider outages.
  2. *Non-root `Dockerfile` + `docker-compose.yml` (`cloudflared` tunnel sidecar) + `SlidingWindowRateLimiter` + `POST /v1/devices/{id}/rotate` + `OpenAICompatibleLLMClient`/`FallbackLLMClient`.*
- **Chosen Path & Why:** **Option 2.** Keeps deployment portable across any VPS/Cloud Run/Railway host while giving instant TLS tunneling and provider resilience.

### DEC-021 — Inserting Cross-Device UI / Installable PWA as Module 10 (Shifting Obsidian to Module 11)
- **Date:** 2026-12-16 (Post-Module 9 Planning)
- **Context:** User requested a visual app or web interface (`IDEA-006`) to replace `roxy-cli` across Samsung S26 Ultra (phone), Samsung Galaxy Tab S11/S12 Ultra (tablet), and HP OMEN 16 (Windows laptop). Reviewed `docs/MODULES_ROADMAP.md` before logging.
- **Placement Decision:** Inserted as **Module 10** immediately after Module 9 (Gateway + Voice + Tasks + Cloud/CORS hardening are all ready) and shifted **Obsidian Markdown Vault Sync (`IDEA-005`)** from Module 10 to **Module 11** (`[ ]` optional knowledge bridge).
- **UI Architecture Options Considered:**
  1. *Separate native apps (Kotlin Android app + Windows Electron/WinUI app)* — Doubles/triples maintenance across OSes and adds heavy RAM/APK packaging overhead.
  2. *Cross-platform compiled native (Flutter / React Native)* — Single codebase, strong native OS hooks, but requires separate Android APK + Windows build pipelines alongside the Gateway.
  3. *Responsive Web App + Installable PWA served cleanly via Gateway (with existing Module 8.1 S26 Ultra bridge handling OS-level phone calls/Tasker)* — Zero laptop bloat, installs as a standalone app on Android phone/tablet and Windows Edge/Chrome from one URL, supports WebSockets + mic capture + MP3 TTS playback, and pairs immediately with Module 9's CORS and Docker deployment.
- **Chosen Path & Why:** **Option 3 (PWA-first Web App as Module 10)**, designed with responsive Phone/Tablet/Laptop layouts so all three screen devices share one lightweight cloud-hosted interface (with room to wrap as an Android TWA later if native lock-screen widgets are wanted).

### DEC-022 — Modules 11–13 Ordering & Existing-Domain Subdomain (`roxy.<domain>`) Hosting Strategy
- **Date:** 2026-12-16 (Post-Module 10)
- **Context:** User requested adding Live External Integrations (`IDEA-007`) and Native Android Companion/Widgets (`IDEA-008`), pushing Obsidian Vault Sync (`IDEA-005`) to last, and asked whether ROXY can share their existing personal portfolio domain (`domain.com/ROXY`) or needs a new/free domain.
- **Roadmap Placement:** Inserted **Module 11 (Live Cloud Go-Live, Calendar OAuth & Fallback Providers)** -> **Module 12 (Native Android Companion Wrapper & Quick Triggers)** -> **Module 13 (Optional Obsidian Markdown Vault Sync, shifted last)**.
- **Domain Strategy Options Considered:**
  1. *Buy a second paid domain* — Unnecessary cost when an existing domain already allows unlimited subdomains.
  2. *Subpath proxy (`portfolio.com/ROXY`)* — Requires reverse-proxy path rewriting on the portfolio host (often unsupported for WebSockets on static hosts like GitHub Pages) plus base-path adjustments across root-relative PWA/API paths (`/ui/`, `/v1/ws`, Service Worker scope).
  3. *Free subdomain on existing domain (`roxy.<portfolio-domain>`) OR free cloud subdomain (`*.trycloudflare.com` / `*.up.railway.app`)* — Zero extra domain cost, isolates Service Worker/PWA scope cleanly, leaves the portfolio untouched, and supports full HTTPS + WSS WebSockets natively.
- **Chosen Path & Why:** **Option 3 (`roxy.<existing-domain>` CNAME or free cloud subdomain)** with optional subpath support documented if ever needed.

### DEC-023 — Inserting Cloud Cost Guard & Inactivity Email Watchdog as Module 12
- **Date:** 2026-12-16 (Post-Module 11 Azure Go-Live)
- **Context:** User chose Always-On Azure `B2pts_v2` VM + Standard Public IP (`roxy-ip`) and requested an automatic email alert whenever ROXY receives no real user requests for ~1 week so unused Azure credits aren't silently drained (`IDEA-009`).
- **Placement Decision:** Checked `docs/MODULES_ROADMAP.md` and inserted **Module 12: Cloud Cost Guard & Inactivity Email Watchdog** right after **Module 11 (Live Cloud Go-Live)**, shifting Android TWA (`IDEA-008`) to **Module 13** and Obsidian (`IDEA-005`) to **Module 14**.
- **Chosen Path & Why:** Protects live Azure billing immediately using Module 11's background `ProactiveTaskScheduler` lifespan loop rather than waiting until after mobile TWA polish.

### DEC-024 — Inserting Dual Calendar (Module 14) & OmniRoute 2.0 (Module 15) Ahead of Obsidian (Module 16)
- **Date:** 2026-12-16 (Post-Module 13 Live Pairing)
- **Context:** User asked to (1) defer Obsidian to the end, (2) merge **Microsoft Outlook / Teams Calendar** with **Google Calendar** for unified availability checks, and (3) integrate **OmniRoute 2.0** (`diegosouzapw/OmniRoute`) to pool free LLM API keys/tiers across providers for minimal cost.
- **Placement Decision:** Checked `docs/MODULES_ROADMAP.md` and inserted **Module 14: Unified Dual-Calendar Hub** (`IDEA-010`) and **Module 15: OmniRoute 2.0 Free-Tier LLM Aggregation & Cost Mesh** (`IDEA-011`) ahead of Obsidian, shifting Obsidian Vault Sync (`IDEA-005`) to **Module 16**.
- **Chosen Path & Why:**
  1. **Calendar (`14.1`–`14.3`):** Supports both Microsoft Graph API OAuth2 and Outlook Web `.ics` feed URLs because university Microsoft 365 tenants (such as `@uwaterloo.ca`) frequently block third-party Azure AD OAuth app consent, whereas secret `.ics` feeds require zero IT approval.
  2. **OmniRoute 2.0 (`15.1`–`15.3`):** Runs as an internal-only `--profile omniroute` Docker service (`http://omniroute:20128/v1`) or external endpoint without exposing port `20128`, with an explicit `arm64` + `1 GiB` RAM memory audit for the live Azure `B2pts_v2` VM (keeping heavy local ML compressors disabled).

### DEC-025 — Inserting Mobile Wake Word & System Assistant ("Hey ROXY") as Module 15
- **Date:** 2026-12-17 (Post-Module 14 Dual Calendar)
- **Context:** User requested hands-free, background voice access on Samsung S26 Ultra and Galaxy Tab S12 Ultra even when the app is closed (like *"Ok Google"* or *"Hi Bixby"*) to run tasks anytime.
- **Placement Decision:** Checked `docs/MODULES_ROADMAP.md` and inserted **Module 15: Hands-Free Mobile Wake Word & Android System Assistant ("Hey ROXY")** (`IDEA-012`) right after Dual Calendar (Module 14), shifting OmniRoute 2.0 (`IDEA-011`) to **Module 16** and Obsidian (`IDEA-005`) to **Module 17**.
- **Chosen Path & Why:** Directly builds on Module 13's `/v1/bridges/s26-ultra` contract and Tasker/MacroDroid OS bridge while keeping hardware reality clear (user apps provide `VoiceInteractionService` / side-button replacement + foreground wake word, whereas true screen-off 0%-battery DSP hotword is restricted to OEM system-signed apps on Android).

### DEC-026 — Merging Module 15 Into the Unified Single "ROXY" Android APK (`android/s26-companion/`)
- **Date:** 2026-12-17 (Module 15 Execution)
- **Context:** Installing a separate companion APK alongside the Samsung Browser PWA caused multiple ROXY launcher icons (plus Samsung's `user 95` Dual App clone). User requested keeping everything inside one unified ROXY app.
- **Chosen Path & Why:** Embedded the `/ui/` WebView (`MainActivity`), `RoxyPhoneService`, `RoxyVoiceInteractionService` / `RoxyAssistActivity`, `RoxyAssistTileService`, `RoxyWakeWordMonitor`, and `OsActionExecutor` inside the single `dev.ramprakashraja.roxy.phone` APK with `--user 0` installation and Phone (`s26-ultra-bridge`) vs. Tablet (`tab-s12-ultra-bridge`) role switching.

### DEC-027 — Adding Samsung Galaxy Watch9 Wear OS Companion as Module 17 (Keeping Obsidian Last as Module 18) & Cross-Device Bluetooth Audio Router
- **Date:** 2026-12-21 (Post-Module 15)
- **Context:** User requested (1) full voice + manual control over which host device connects to which Bluetooth audio headset/earbuds (to fix auto-connect hijacking across S26 Ultra, Tab S12 Ultra, HP OMEN 16, and Google TV), and (2) a new dedicated module for Samsung Galaxy Watch9 Wear OS features.
- **Chosen Path & Why:**
  1. Checked `docs/MODULES_ROADMAP.md` and kept **Module 16 (OmniRoute 2.0)** first to lower LLM latency before adding **Module 17: Samsung Galaxy Watch9 Wear OS Companion & Wrist Assistant** (`IDEA-013`), pushing **Obsidian Vault Sync** (`IDEA-005`) to **Module 18 (Last)**.
  2. Added zero-token Tier 0 + Web/Android manual Bluetooth Audio Routing (`bt_audio_connect` / `bt_audio_disconnect` + device-reported paired inventory) right on top of Module 15 so existing devices gain immediate multi-headset switching without LLM token waste.

---

## Part 2: Tracked Issues (Common Anticipated Issues & Live Bugs)

> All common architectural risks identified during Module 0 planning are logged below as `OPEN` so we systematically verify and resolve every one of them as modules are completed.

### ISSUE-001 — End-to-End Voice Latency ("Jarvis Lag")
- **Status:** `RESOLVED` (Modules 2, 6 & 9 — 2026-12-16)
- **Context:** Sequential STT → LLM → TTS without streaming can take 3–6 seconds.
- **Resolution:** Combined Tier 0 <1ms local handlers, `TTSAudioCache`, sentence-by-sentence streaming (`VoicePipeline.stream_sentences`), fast `gemini-3.5-flash-lite` (~750ms), and Echo fast-tier pinning; verified ASGI Tier 0 round-trip <250ms in `tests/test_module9_hardening.py`.

### ISSUE-002 — Audio Collisions, Echo Cancellation & Barge-In
- **Status:** `RESOLVED` (Modules 5, 6 & 8 — 2026-12-16)
- **Context:** Multiple bedroom mics can trigger simultaneously or pick up ROXY's TTS output.
- **Resolution:** Implemented `DeviceContextArbitrator` (`2.0s` same-room deduplication + device priorities with `rayban-meta` at `100`) and `BargeInController` + WebSocket `asyncio.Task` stream cancellation; verified in `tests/test_module5_gateway.py`, `tests/test_module6_voice.py`, and `tests/test_module8_clients.py`.

### ISSUE-003 — Multi-Device Context & Target Routing Ambiguity
- **Status:** `RESOLVED` (Modules 3, 5, 7 & 8 — 2026-12-16)
- **Context:** Ambiguous commands like *"pause it"* or *"turn up the volume"* depend on which device is targeted when multiple devices share `bedroom`.
- **Resolution:** Implemented `session_state` device tracking, `reply_target_device_id` WebSocket routing, typed `device_action_queue` (`google-android-tv` vs `samsung-s26-ultra`), and dedicated per-device bridge endpoints verified in `tests/test_module7_tasks.py` and `tests/test_module8_clients.py`.

### ISSUE-004 — Persona Fatigue & Sycophancy Bias
- **Status:** `RESOLVED` (Modules 1 & 6 — 2026-12-16)
- **Context:** Devoted/flirty persona must stay concise on quick commands and honest on technical facts.
- **Resolution:** Implemented `conversational` vs `concise` mode, adjustable `flirt_level`, explicit anti-sycophancy honesty guardrails, and user-auditioned dual favorite voices (`british_playful` Libby & `american_warm` Ava) verified in `tests/test_persona.py` and live runs.

### ISSUE-005 — Cloud API Cost Creep & Inference Credit Conservation
- **Status:** `RESOLVED` (Modules 2, 6 & 9 — 2026-12-16)
- **Context:** Prevent unnecessary Gemini API credit burn on trivial turns, silence, or client loops.
- **Resolution:** Implemented Tier 0 zero-API handlers, normalized TTL `ResponseCache`, compact prompts + tool-schema pruning, `VoiceActivityDetector` silence gating, `TTSAudioCache`, daily token budget caps, Gateway rate limiting (`429`), and optional `OpenAICompatibleLLMClient` fast-tier offload—verified in `tests/test_module2_cost_cascade.py`, `tests/test_module6_voice.py`, and `tests/test_module9_hardening.py`.

### ISSUE-006 — Cross-Device Auth & Secure Remote Access
- **Status:** `RESOLVED` (Modules 5 & 9 — 2026-12-16)
- **Context:** Exposing a personal AI assistant over the internet requires strong auth, token rotation, and TLS transport.
- **Resolution:** Implemented SHA-256 hashed Bearer tokens, `X-Admin-Key` registration/revocation/rotation (`POST /v1/devices/{id}/rotate`), mandatory prod admin key enforcement, WebSocket `4401` pre-accept auth, `SlidingWindowRateLimiter`, and Cloudflare Tunnel / Tailscale deployment in `docs/CLOUD_DEPLOYMENT_GUIDE.md` — verified in `tests/test_module5_gateway.py` and `tests/test_module9_hardening.py`.

### ISSUE-007 — Platform Constraints on Smart TV, Echo Dot & Ray-Ban Meta Bridges
- **Status:** `RESOLVED` (Module 8 — 2026-12-16)
- **Context:** Google Android TV, Echo Dot (8s Alexa timeout + ASK JSON envelope), and Ray-Ban Meta have distinct payload and media needs.
- **Resolution:** Built isolated Gateway bridges (`POST /v1/bridges/echo-dot` pinning fast tier + ASK v1.0 envelope, `POST /v1/bridges/rayban-meta` returning speakable text + MP3 `audio_base64`, `POST /v1/bridges/s26-ultra` returning notifications + confirmed phone call actions) and `AndroidTVAdapter` (`adb` keyevents), all documented in `docs/DEVICE_INTEGRATION_GUIDE.md` and verified in `tests/test_module8_clients.py`.

### ISSUE-008 — Deprecated Gemini 2.5 / Quota-Limited Gemini 4 Models on AI Studio Key
- **Status:** `RESOLVED` (Module 1 — 2026-12-16)
- **Context / Error:** Initial probes showed `gemini-2.5-flash`, `gemini-2.5-pro`, and `gemini-4-argon` returning `404 NOT_FOUND` (no longer available to new keys), `gemini-4-carbon` returning `429 RESOURCE_EXHAUSTED`, and `gemini-3.7-flash` / `gemini-3.8-flash` hitting `504 DEADLINE_EXCEEDED` (>11s).
- **Options Considered:**
  1. Hardcode older `gemini-2.5-*` defaults and fail at runtime.
  2. Probe `client.models.list()` + benchmark live latency against the active key, select verified low-latency models (`gemini-3.5-flash-lite` ~750ms and `gemini-3.6-flash` ~1.2s), and expose `ROXY_FAST_MODEL` / `ROXY_REASONING_MODEL` in `.env`.
- **Resolution:** Chose **Option 2**. Verified both `gemini-3.5-flash-lite` and `gemini-3.6-flash` respond quickly and reliably, and kept model names environment-configurable for future upgrades.

### ISSUE-009 — Windows Application Control Blocking `.venv\Scripts\pytest.exe`
- **Status:** `RESOLVED` (Module 1 — 2026-12-16)
- **Context / Error:** Running `.\.venv\Scripts\pytest.exe` on Windows triggered `Application Control policy has blocked this file`, whereas `python.exe` and `ruff.exe` ran normally.
- **Options Considered:**
  1. Disable or alter Windows App Control policy (rejected: violates system security).
  2. Invoke pytest as a Python module via `.\.venv\Scripts\python.exe -m pytest`.
- **Resolution:** Chose **Option 2** (`python -m pytest`). Documented in `README.md` so tests always run cleanly without touching Windows security policies.

### ISSUE-010 — Unhandled Cloud API / Network Failures Crashing Brain Turns
- **Status:** `RESOLVED` (Post-Module 1 Audit — 2026-12-16)
- **Context / Risk:** If Gemini returned `429 RESOURCE_EXHAUSTED`, `504 DEADLINE_EXCEEDED`, or a network drop, `RoxyBrain.process_turn()` raised an uncaught exception and crashed the CLI/turn instead of falling back or responding gracefully.
- **Options Considered:**
  1. Let callers catch raw exceptions.
  2. Add `_generate_with_fallback()` in `src/roxy/brain/engine.py` to auto-fallback from `REASONING` -> `FAST` on transient failures and return a clean `BrainTurnResult(error=...)` without polluting conversation history.
- **Resolution:** Chose **Option 2**. Verified via `test_reasoning_error_falls_back_gracefully_to_fast_tier` and `test_total_cloud_failure_returns_graceful_reply_without_polluting_history`.

### ISSUE-011 — Consecutive `"user"` Turns & Unsynthesized Max-Tool-Round Exits
- **Status:** `RESOLVED` (Post-Module 1 Audit — 2026-12-16)
- **Context / Risk:** Appending `[Verified Tool Outputs]` directly after a `"user"` message created consecutive `"user"` roles in Gemini history, and exhausting 3 tool rounds without text fell back to a generic placeholder instead of summarizing the gathered tool outputs.
- **Options Considered:**
  1. Leave raw consecutive user turns.
  2. Insert a `[Requested tools: ...]` `model` turn before `[Verified Tool Outputs]`, merge confirmation follow-ups into one `user` turn, and run a final `tool_declarations=None` synthesis pass when max tool rounds are reached.
- **Resolution:** Chose **Option 2**. Verified via `test_tool_loop_preserves_alternating_user_model_turns_and_synthesizes`.

### ISSUE-012 — Mixed Tier 1 + Tier 2 Tool Batches in One Model Turn
- **Status:** `RESOLVED` (Post-Module 1 Audit — 2026-12-16)
- **Context / Risk:** If an LLM requested both a Tier 1 tool (auto-run) and a Tier 2 tool (needs confirmation) in one batch, the Tier 1 action executed silently while only the Tier 2 confirmation prompt was shown.
- **Options Considered:**
  1. Block the whole batch until confirmed.
  2. Execute Tier 1 safe tools immediately, gate the Tier 2 tool, and explicitly report both in the reply prefix and `tool_results`.
- **Resolution:** Chose **Option 2**. Verified via `test_mixed_tier1_and_tier2_tool_batch_reports_completed_and_gates_sensitive`.

### ISSUE-013 — Silent Stale Pending Confirmation on Topic Switch
- **Status:** `RESOLVED` (Post-Module 1 Audit — 2026-12-16)
- **Context / Risk:** Switching topics after a Tier 2 confirmation prompt discarded `pending_confirmation` silently without informing the LLM that the prior action was not executed.
- **Options Considered:**
  1. Keep blocking until explicit yes/no.
  2. Discard the stale pending action and prepend `[System Note: Previous unconfirmed Tier 2 action (...) was NOT executed.]` to the new turn.
- **Resolution:** Chose **Option 2**. Verified via `test_topic_switch_cancels_stale_pending_confirmation_explicitly`.

### ISSUE-014 — Over-Eager Reasoning Escalation & Punctuation-Only Inputs Wasting Credits
- **Status:** `RESOLVED` (Post-Module 1 Audit — 2026-12-16)
- **Context / Risk:** Casual phrases containing `"plan"` or `"design"` (*"plan for dinner"*) unnecessarily escalated to the more expensive Reasoning tier, and punctuation-only strings (*"..."*, *"??!"*) could still trigger API calls.
- **Options Considered:**
  1. Keep broad single-word regexes.
  2. Require technical/multi-step context for `design`/`plan` escalation in `HybridRouter` and reject inputs without alphanumeric characters in `RoxyBrain.process_turn()` before any API call.
- **Resolution:** Chose **Option 2**. Verified via `test_casual_plan_or_design_does_not_waste_reasoning_credits` and `test_punctuation_only_and_blank_inputs_are_rejected_before_api_call`.

### ISSUE-015 — Gemma 4 Models Unavailable/Slow on Google AI Studio (`503`/`504`)
- **Status:** `RESOLVED` (Module 9 — 2026-12-16)
- **Context:** Live probing of `gemma-4-26b-a4b-it` (`503 UNAVAILABLE`) and `gemma-4-31b-it` (`504 DEADLINE_EXCEEDED`) showed AI Studio capacity spikes make Gemma unreliable as the primary fast cloud tier today.
- **Resolution:** Built `OpenAICompatibleLLMClient` + `FallbackLLMClient` (`src/roxy/brain/llm_client.py`) so any free/open-weight OpenAI-compatible provider (Groq, OpenRouter `:free`, etc.) can serve as either automatic fallback or preferred fast tier via `.env`, verified in `tests/test_module9_hardening.py`.

### ISSUE-016 — Empty `ResponseCache` Truthiness Bug Discarding Injected Cache
- **Status:** `RESOLVED` (Post-Module 2 Audit — 2026-12-16)
- **Context / Error:** `ResponseCache` defines `__len__()`, so an empty injected cache evaluated as `False` in `cache or ResponseCache(...)`, silently replacing the custom cache instance with defaults.
- **Resolution:** Changed `RoxyBrain.__init__` to explicit `cache if cache is not None else ResponseCache(...)` (and same for `usage_tracker`). Verified via `test_cache_serves_repeated_queries_at_zero_cost_and_respects_persona_key`.

### ISSUE-017 — Post-Module 2 Audit: Math Injection, Compound Greeting Interception & Cache Persona Drift
- **Status:** `RESOLVED` (Post-Module 2 Audit — 2026-12-16)
- **Context / Risks:**
  1. Unbounded math expressions (`9**9**9**9` or `__import__`) could cause DoS/code execution.
  2. Compound prompts starting with `"hi, please plan..."` could be wrongly swallowed by Tier 0 greetings.
  3. Changing honorific/mode could serve stale cached text with the old honorific, or cache time-sensitive queries.
- **Resolution:** Enforced strict AST whitelist + exponent/depth bounds (`safe_evaluate_math`), anchored Tier 0 regexes to full standalone turns only, keyed cache by `(normalized_query, honorific, flirt_level, response_mode)` with non-cacheable temporal filter, and verified all in `tests/test_module2_cost_cascade.py`.

### ISSUE-018 — SQLite `LIMIT ?` Missing Trailing Tuple Comma (`ProgrammingError`)
- **Status:** `RESOLVED` (Post-Module 3 Audit — 2026-12-16)
- **Context / Error:** `SQLiteMemoryStore.list_memories()` passed `(max(1, limit))` instead of `(max(1, limit),)`, raising `sqlite3.ProgrammingError: parameters are of unsupported type`.
- **Resolution:** Fixed tuple syntax `(max(1, limit),)` and verified across all 37 tests including multi-threaded access.

### ISSUE-019 — Conversational Filler Dilution in Memory Recall Scoring
- **Status:** `RESOLVED` (Post-Module 3 Audit — 2026-12-16)
- **Context / Risk:** Conversational queries like `"Suggest a good morning latte drink"` diluted lexical overlap below `min_score=0.28` against `"User likes oat milk lattes in the morning"`.
- **Resolution:** Capped `lexical_overlap_score` denominator at `min(len(q_tokens), 3.5)` and strengthened prefix match weighting to `0.75`; verified selective injection vs. unrelated query filtering in `test_memory_injection_is_selective_and_bypasses_response_cache`.

### ISSUE-020 — Post-Module 3 Audit: Cross-Restart Determinism, Cache Poisoning, Tier 2 Forget Safety & Concurrency
- **Status:** `RESOLVED` (Post-Module 3 Audit — 2026-12-16)
- **Context / Risks:**
  1. Python's built-in `hash()` changes per process (`PYTHONHASHSEED`), breaking persisted embeddings on restart.
  2. Personalized memory-injected replies could poison `ResponseCache` across future turns.
  3. Natural-language memory deletion could wipe important facts without confirmation.
  4. Concurrent device requests could raise SQLite thread/locking errors.
- **Resolution:** Used deterministic BLAKE2b hashing (`LocalHashedEmbedder`), bypassed cache whenever `recalled_memories` is non-empty, gated `forget_memory` behind `TIER_2_CONFIRM`, enabled WAL mode + `RLock` in `SQLiteMemoryStore`, and verified all scenarios in `tests/test_module3_memory.py`.

### ISSUE-021 — Plural Keyword Misses in Selective Personal Context Injection
- **Status:** `RESOLVED` (Post-Module 4 Audit — 2026-12-16)
- **Context / Error:** Queries like `"Tell me about all my contacts"` missed `_PEOPLE_SIGNAL` because the regex matched singular `"contact"` instead of `"contacts"`/`"people"`.
- **Resolution:** Added plural forms across `_SCHEDULE_SIGNAL`, `_PEOPLE_SIGNAL`, `_PREF_SIGNAL`, `_GOALS_SIGNAL`, and `_DEVICE_SIGNAL` in `src/roxy/personal/context.py` and verified in `test_local_only_and_private_notes_never_leak_to_cloud_prompts`.

### ISSUE-022 — Post-Module 4 Audit: Messy Gemini Imports & `local_only` Privacy Isolation
- **Status:** `RESOLVED` (Post-Module 4 Audit — 2026-12-16)
- **Context / Risks:**
  1. Gemini outputs frequently include markdown ```json fences, prose wrappers, `null` lists, comma-separated scalar strings, or template placeholder items (`"Example Name"`, `"Example Goal"`).
  2. Sensitive fields (`sensitivity == "local_only"` or `private_local_notes`) must never leak into cloud Gemini prompts or global `ResponseCache`.
- **Resolution:** Hardened `extract_json_payload` + `_sanitize_profile_dict` + `merge_personal_profiles`, enforced strict cloud filtering in `PersonalContextSelector`, bypassed `ResponseCache` whenever `personal_ctx` is active, and verified all cases in `tests/test_module4_personal.py`.

### ISSUE-023 — Consumer Gemini App Refusing Strict JSON "Export" Prompt
- **Status:** `RESOLVED` (Module 4 Follow-up — 2026-12-16)
- **Context / Error:** Pasting the initial `"export what you already know about me... Return ONLY valid JSON..."` prompt into the Gemini consumer app triggered a refusal (`"I'm having a hard time fulfilling your request"`).
- **Options Considered:**
  1. Tell the user to fill everything manually.
  2. Replace the prompt with a natural plain-English bulleted-summary request and add a zero-token deterministic bullet parser (`_parse_bullet_summary`) alongside JSON parsing in `src/roxy/personal/onboarding.py`.
- **Resolution:** Chose **Option 2**. Verified plain-English bullet import in `test_plain_english_bullet_summary_imports_cleanly_at_zero_cost`.

### ISSUE-024 — Live Notification Push Over-Marking Older Offline Notifications as Delivered
- **Status:** `RESOLVED` (Module 5 Audit — 2026-12-16)
- **Context / Risk:** Calling `pop_pending_notifications(target_id)` after a live WebSocket send would have marked *all* earlier unread queued notifications for that device as delivered even though only the newest notification was sent live.
- **Resolution:** Added `mark_notification_delivered(notification_id)` in `src/roxy/gateway/registry.py` so live pushes mark only the exact delivered `notification_id`.

### ISSUE-025 — Post-Module 5 Audit: Shared `:memory:` DB, WebSocket Disconnect Race & Brain Concurrency
- **Status:** `RESOLVED` (Post-Module 5 Audit — 2026-12-16)
- **Context / Risks:**
  1. Using a separate `sqlite3.connect(":memory:")` for `DeviceRegistryStore` creates a disconnected empty DB in `:memory:` mode.
  2. Stale WebSocket `finally` cleanup could remove a newly reconnected socket for the same `device_id`.
  3. Concurrent device requests calling synchronous `RoxyBrain.process_turn` could block the FastAPI event loop or race on `pending_confirmation` / `history`.
- **Resolution:** Shared `SQLiteMemoryStore`'s connection + `RLock` with `DeviceRegistryStore`, verified exact socket identity on `ConnectionManager.disconnect(...)`, serialized turns via `asyncio.Lock` + `anyio.to_thread.run_sync(...)`, and verified REST/WS auth, revocation, dedup, offline flush, and error isolation in `tests/test_module5_gateway.py`.

### ISSUE-026 — Post-Module 6 Audit: Silence Filtering, Markdown Speech Clutter, Bounded Cache & Barge-In Races
- **Status:** `RESOLVED` (Post-Module 6 Audit — 2026-12-16)
- **Context / Risks:**
  1. Sending silent/ambient or malformed WAV buffers to STT wastes API credits or crashes `wave.open`.
  2. Speaking raw markdown (`**Sir**`, code blocks, URLs) aloud sounds robotic.
  3. Unbounded TTS audio caching could grow RAM indefinitely; overlapping `voice_turn` or `barge_in` events over WebSocket must abort in-flight sentence streaming cleanly.
- **Resolution:** Added RMS `VoiceActivityDetector` gating (`has_speech=False` skips STT), `clean_for_speech` markdown stripping, byte/entry-bounded LRU `TTSAudioCache`, and `BargeInController` + `asyncio.Task` cancellation on `WS /v1/ws` — all verified in `tests/test_module6_voice.py`.

### ISSUE-027 — Post-Module 7 Audit: Past-Due Clock Alarms, Repeating Rules, Tier 2 Call Gating & Search Timeouts
- **Status:** `RESOLVED` (Post-Module 7 Audit — 2026-12-16)
- **Context / Risks:**
  1. Setting `"7:30 AM"` after 7:30 AM could accidentally create an immediately-expired alarm instead of tomorrow's morning alarm; daily/weekday alarms must reschedule on trigger.
  2. Misheard voice commands must never dial contacts without confirmation.
  3. DuckDuckGo search timeouts or network drops must not crash brain turns.
- **Resolution:** Auto-rolled past clock times to tomorrow in `parse_natural_trigger_time`, added `daily`/`weekdays` auto-advancement in `pop_due_reminders`, gated `place_phone_call` behind `TIER_2_CONFIRM` with `PersonalProfile` contact resolution, wrapped HTTP search calls in timeout + safe empty fallback, and verified all in `tests/test_module7_tasks.py`.

### ISSUE-028 — Post-Module 8 Audit: Bridge Auth Isolation, ADB Injection & Unsafe Browser Schemes
- **Status:** `RESOLVED` (Post-Module 8 Audit — 2026-12-16)
- **Context / Risks:**
  1. Device bridge endpoints could allow unauthenticated calls if missed by `require_device`.
  2. Passing unvalidated command strings to `adb shell` or `webbrowser.open` could create command/URL-scheme injection risks.
- **Resolution:** Enforced Bearer token auth on all `/v1/bridges/*` routes, strictly allowlisted ADB keyevents (`ADB_KEYEVENTS`) with `subprocess.run(..., shell=False)`, enforced `http`/`https`-only validation in `safe_open_url`, and verified all cases in `tests/test_module8_clients.py`.

### ISSUE-029 — Post-Module 10 Audit: Static Asset Rate Limits, Browser WAV Mic Encoding, WS Voice Transcript & Profile Redaction
- **Status:** `RESOLVED` (Post-Module 10 Audit — 2026-12-16)
- **Context / Risks:**
  1. Loading `/ui/`, CSS, JS, SW, icon, and manifest bursts 6+ GET requests that could trip tight API rate limits (`SlidingWindowRateLimiter`).
  2. Standard browser `MediaRecorder` emits WebM/Opus, which Python's `wave.open` VAD/STT pipeline cannot decode without `ffmpeg`.
  3. WebSocket `voice_turn` needed to echo the recognized `transcript` for the UI without breaking Module 6 `turn_response` event ordering, and `/v1/ui/profile` must strictly redact `local_only` and `private_local_notes` fields.
  4. User/assistant Markdown must render safely with zero unescaped `innerHTML`.
- **Resolution:** Exempted `/` and `/ui*` static routes in `rate_limit_middleware` (`src/roxy/gateway/app.py`), encoded 16kHz PCM16 RIFF/WAV directly in the browser (`encodeWav16k` in `src/roxy/ui/app.js`) with safe DOM/XSS-proof Markdown rendering, added top-level `"transcript"` on `voice_turn` `"turn_response"` events, enforced `local_only`/`private_local_notes` redaction in `_safe_profile_view` (`src/roxy/gateway/ui_routes.py`), and verified all paths in `tests/test_module10_ui.py`.

### ISSUE-030 — Self-Identity Query ("Who are you?") Taking 3–4s via Cloud LLM & Passive Waiting UI
- **Status:** `RESOLVED` (Module 10 Follow-up — 2026-12-16)
- **Context:** Asking `"Who are you?"` bypassed `LocalTier0Handler` and hit Gemini Cloud (~3–4s), while waiting for cloud replies lacked engaging visual feedback and the initial cyan/violet UI did not reflect ROXY's pure Red (`rgb(255, 0, 0)`) primary identity.
- **Options Considered:**
  1. *Keep `"Who are you?"` on Gemini Flash-Lite* — Always pays network latency + tokens for static self-identity.
  2. *Add deterministic `_WHO_ARE_YOU_RE` & `_CAPABILITIES_RE` Tier 0 handlers in `src/roxy/brain/local_tier0.py` + overhaul UI to pure Red (`#ff0000` / `rgb(255, 0, 0)`) with reactive mic-amplitude orb, ambient grid/cursor glow, and animated in-chat thinking indicator (`showThinkingIndicator`).*
- **Resolution:** Chose **Option 2**. `"Who are you?"` and `"What can you do?"` now respond in `<5ms` at `0` Gemini tokens while preserving `"who am i"` for `PersonalProfileService`; verified in `tests/test_module10_ui.py` (`test_tier0_instant_roxy_identity_and_pure_red_theme`).

### ISSUE-031 — Post-Module 11 Audit: Missing Runtime `httpx` in Docker, Duplicate Synced Calendar Events, Reflected OAuth Error XSS & Scheduler Crash Safety
- **Status:** `RESOLVED` (Post-Module 11 Audit — 2026-12-16)
- **Context / Risks:**
  1. `pyproject.toml` listed `httpx` only under `[project.optional-dependencies] dev` even though `web_deals.py` and `google_calendar.py` import `httpx` in production Docker installs.
  2. Re-syncing Google Calendar via `add_calendar_event` would insert duplicate copies of the same remote event.
  3. OAuth callback errors (`?error=...`) echoed into HTML could risk reflected XSS without escaping, and CSRF `state` must be validated on `/v1/calendar/oauth/callback`.
  4. An unhandled exception inside a background `scheduler.tick()` could silently kill the periodic alarm loop.
- **Resolution:** Promoted `"httpx>=0.27.0"` into main runtime `dependencies` in `pyproject.toml`, added deterministic `upsert_calendar_event` (`id=f"gcal-{id}"`) in `src/roxy/tasks/store.py`, enforced constant-time CSRF `state` check + `html.escape(error)` on `/v1/calendar/oauth/callback`, wrapped lifespan `_scheduler_loop` ticks safely in exception handling, and verified all scenarios in `tests/test_module11_golive.py`.

### ISSUE-032 — Post-Module 12 Audit: False Activity Resets from Bots/Pollers, Alert Email Spam & Event-Loop Blocking SMTP Calls
- **Status:** `RESOLVED` (Post-Module 12 Audit — 2026-12-16)
- **Context / Risks:**
  1. Unauthenticated internet scanners (`401`), `/health` probes, and background device pollers (`/v1/notifications/pending`, `/v1/devices/*/actions`) could falsely reset `last_activity_at` so inactivity emails never fire.
  2. Running `evaluate_and_notify` every 30s once idle could spam dozens of emails unless cooldown deduplication is persisted.
  3. Blocking `smtplib.SMTP_SSL` / `httpx` network calls directly inside `async def _scheduler_loop()` would stall FastAPI WebSockets.
- **Resolution:** Restricted `watchdog.record_activity(...)` strictly to authenticated (`status < 400`) user routes and `_execute_turn` (explicitly excluding `/health`, `401` errors, pollers, and `/v1/watchdog/*`), enforced `roxy_inactivity_cooldown_hours` (`72h` default) resetting cleanly on new user turns, wrapped email evaluation in `anyio.to_thread.run_sync(...)`, and verified all scenarios in `tests/test_module12_watchdog.py`.

### ISSUE-033 — Post-Module 13 Audit: Asset Links Rate Limiting, Background S26 Poll Resetting Watchdog & URL Cleanup
- **Status:** `RESOLVED` (Post-Module 13 Audit — 2026-12-16)
- **Context / Risks:**
  1. Android TWA verification checks `/.well-known/assetlinks.json`, which could hit tight API rate limits if not exempted alongside `/ui*`.
  2. Background Tasker/MacroDroid polling on `GET /v1/bridges/s26-ultra/poll` would reset `InactivityWatchdog` unless explicitly excluded.
  3. Launching `/ui/?action=listen` or `?action=hud` could re-trigger on browser reload if query params stay in the address bar.
- **Resolution:** Exempted `/.well-known/assetlinks.json` from `rate_limit_middleware`, excluded `/v1/bridges/s26-ultra/poll` from `watchdog.record_activity`, cleaned launch query params via `window.history.replaceState` inside `handleLaunchAction`, and verified all cases in `tests/test_module13_android.py`.

### ISSUE-034 — Post-Module 15 Audit: Android 14 Boot Microphone FGS Restrictions, Samsung `user 95` Clones & Bridge Dedup
- **Status:** `RESOLVED` (Module 15 — 2026-12-17)
- **Context / Risks:**
  1. Starting a foreground service declared with `foregroundServiceType="dataSync|microphone"` from `BOOT_COMPLETED` throws `ForegroundServiceStartNotAllowedException` on Android 14+ when microphone FGS isn't user-initiated.
  2. Default `adb install` on Samsung One UI installs APKs onto `User 95: DUAL_APP` (Dual Messenger), creating duplicate launcher icons, and launching `RoxyAssistActivity` while `RoxyWakeWordMonitor` holds the mic causes audio contention.
  3. Duplicating `/v1/bridges/s26-ultra` and `/v1/bridges/mobile` turn code risks drift between phone and tablet behavior.
- **Resolution:** Guarded `promoteForeground(..., withMicrophone=false)` on boot in `RoxyPhoneService.java` (promoting `FOREGROUND_SERVICE_TYPE_MICROPHONE` only on explicit foreground toggle), enforced `--user 0` installs + Dual App uninstall, coordinated `ACTION_PAUSE_WAKE` / `ACTION_RESUME_WAKE` around `RoxyAssistActivity` recording, consolidated both mobile endpoints via `_run_mobile_bridge_turn` in `src/roxy/gateway/app.py`, and verified in `tests/test_module15_mobile_assistant.py`.

### ISSUE-035 — UI Freeze Across Phone & Laptop (`SyntaxError: Identifier 'renderSavedChats' has already been declared`)
- **Status:** `RESOLVED` (2026-12-27)
- **Context:** Users could not type in chat or switch between navigation tabs (`Devices & TV`, `Persona & Memory`, `Calendar & Deals`) on either phone or laptop PWAs. Headless Edge logged `Uncaught SyntaxError: Identifier 'renderSavedChats' has already been declared` in `src/roxy/ui/app.js` under `<script type="module">` mode because duplicate `function renderSavedChats(savedChats)` declarations aborted module evaluation before `wireEvents()` ran.
- **Resolution:** Deleted the duplicate `renderSavedChats` block in `src/roxy/ui/app.js`, bumped `src/roxy/ui/sw.js` to `"roxy-ui-shell-v10"`, and added automated ES-module validation (`node --experimental-vm-modules` + `vm.SourceTextModule`) in `tests/test_ui_remote_keyboard.py` so top-level ES module syntax errors fail CI immediately.
