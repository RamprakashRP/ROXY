# ROXY — Ideas & Future Modules Backlog

Whenever a new idea, capability, or device integration comes up, we first review `docs/MODULES_ROADMAP.md` to decide the optimal dependency order (insert inside an existing module or add a new module at the right position), log it here, and update the roadmap immediately.

---

## Backlog Queue

### IDEA-001 — User's Daily Everyday Tasks & Budget/Deal Suite
- **Logged:** 2026-12-16 (Module 0; populated Pre-Module 7)
- **Target Module:** **Active in Module 7** (with hardware adapters in Module 8)
- **Description:** User's core daily feature list:
  - TV on/off & media control intents (Module 7.3 -> Android TV adapter in Module 8.2)
  - Alarms, reminders, timers & proactive triggers (Module 7.1)
  - Calendar & daily briefings (Module 7.2)
  - Phone calls with contact lookup & confirmation gate (Module 7.3 -> S26 Ultra in Module 8.1)
  - Asking doubts & coding help + web search (Module 7.4)
  - Budget-conscious Deal & Bargain Hunter: food deals/offers, marketplaces/auctions price watching, legal free streaming/game deals, and cheapest-option comparisons (Module 7.5).
  - *(Boundary: Piracy/DRM circumvention and app-patching tools like Lucky Patcher are excluded per safety policy.)*
- **Status:** Implemented in Module 7 (physical TV/phone device adapters queued in Module 8).

### IDEA-002 — ROXY Voice Options Menu for Module 6 Selection
- **Logged:** 2026-12-16 (Module 1)
- **Target Module:** **Implemented in Module 6** (Voice Pipeline — STT, Custom ROXY TTS & Streaming)
- **Description:** User wants a soft, devoted, slightly submissive, subtly flirty English-speaking female voice for ROXY and requested clear options to choose from when we reach Module 6 (voice timbre, accent—e.g. soft British/Neutral/warm American, speaking pace, TTS provider tradeoffs like ElevenLabs vs Cartesia vs Gemini Live/local options, and wake-word/barge-in behavior).
- **Status:** Implemented in Module 6 (`british_soft`, `british_playful`, `american_warm`, `american_expressive`, `australian_smooth`, `indian_warm` presets + `/voice audition`).

### IDEA-003 — Cost-Optimized Inference Cascade (Minimize Gemini API Credit Usage)
- **Logged:** 2026-12-16 (Post-Module 1 Audit)
- **Target Module:** **Completed in Module 2** (with optional free/open-weight cloud provider plug-in scheduled in Module 9.3)
- **Description:** Minimize Gemini API credit spending by using frontier Gemini models **only** when deterministic/free/lightweight resources are not enough:
  - **Tier 0 (Zero API Cost):** Deterministic local handlers for greetings, time/date, status, honorific updates, safe math, and TTL response cache — **0 Gemini tokens spent**.
  - **Tier 1 (Token-Diet Fast Tier):** Compact system prompt, conditional tool injection, and `max_output_tokens` caps on `gemini-3.5-flash-lite`.
  - **Tier 2 (Frontier Reasoning — Last Resort):** Escalate to `gemini-3.6-flash` only when Tier 0/1 cannot handle complex planning, coding, or deep synthesis.
  - **Budget Guardrail:** Track daily spend vs. savings and enforce configurable `ROXY_DAILY_TOKEN_BUDGET`.
- **Status:** Implemented in Module 2 (optional open-weight cloud provider plug-in queued in Module 9.3).

### IDEA-004 — Personal Customization & User Identity ("Know Everything About Me")
- **Logged:** 2026-12-16 (Post-Module 2)
- **Target Module:** **Inserted as Module 4** (Personal Customization & User Identity Onboarding, right after Module 3 Unified Memory and before Module 5 Device Gateway)
- **Description:** Right now ROXY doesn't know who the user is, their personal life, contacts, routines, tastes, or goals. Build a comprehensive personal knowledge model exclusively for the user:
  - Structured domains (identity, schedule/routines, important people/relationships, likes/dislikes, goals/habits, home rooms/devices, personal boundaries).
  - Guided onboarding interview + easy profile import + live conversational updates (*"remember that my..."*).
  - Token-efficient selective context injection (paired with Module 2's token diet) + zero-cost Tier 0 local lookups for personal facts.
  - Privacy sensitivity flags so private details stay protected.
- **Dependencies & Placement Rationale:** Requires Module 3's persistent profile & semantic memory storage first, and should be ready *before* Module 5–8 connect devices and run personalized daily automations (see `DEC-011`).
- **Status:** Implemented in Module 4.

### IDEA-005 — Optional Obsidian Markdown Vault Sync Bridge
- **Logged:** 2026-12-16 (Pre-Module 3)
- **Target Module:** **Shifted to Module 18 (Last)** (Optional Knowledge Bridges — Obsidian Markdown Vault Sync; shifted from Module 17 -> Module 18 when `IDEA-013` Samsung Watch9 Wear OS Companion was inserted as Module 17 per `DEC-027`)
- **Description:** Provide an optional two-way Markdown Vault bridge so the user can view/edit notes and exported personal knowledge in Obsidian on Windows and Samsung S26 Ultra, while keeping Modules 3 & 4 strictly database-native for zero sync conflicts and fast cross-device access.
- **Dependencies & Placement Rationale:** Placed last (Module 18) after live deployment, cost watchdog (Module 12), Android native companion triggers (Module 13), Unified Dual Calendar (Module 14), Mobile Wake Word Assistant (Module 15), OmniRoute 2.0 LLM pooling (Module 16), and Galaxy Watch9 Wear OS Companion (Module 17) so all physical personal devices and cloud routing are live first (`DEC-012`, `DEC-023`–`DEC-027`).
- **Status:** Scheduled as Module 17.

### IDEA-006 — Cross-Device App / Web Interface (Replacing CLI for Phone, Tablet & Laptop)
- **Logged:** 2026-12-16 (Post-Module 9)
- **Target Module:** **Inserted as Module 10** (Cross-Device Interactive UI & Installable PWA, shifting Obsidian Vault Sync to Module 11)
- **Description:** Replace the CLI (`roxy-cli`) with a responsive, installable visual interface tailored for the user's screen devices:
  - **Samsung S26 Ultra (Phone):** Thumb-friendly portrait chat, bottom floating push-to-talk Voice Orb, clickable Tier 2 call/action confirmation cards, and live notification banners.
  - **Samsung Galaxy Tab S12 Ultra (Tablet):** 2-pane split UI + optional bedside/desk "Jarvis HUD" mode with live clock, briefing, deal tracker, and bedroom TV remote quick controls.
  - **HP OMEN 16 (Windows Laptop):** 3-column Edge/Chrome PWA workstation with rich code/Markdown rendering, keyboard shortcuts, Memory/Profile editor, and Token Budget meter at zero heavy desktop bloat.
- **Dependencies & Placement Rationale:** Directly consumes Modules 5 (REST + WebSocket Gateway), 6 (Voice streaming + Libby/Ava presets), 7 (Alarms/Calendar/Deals/TV controls), and 9 (Docker serving, CORS, Bearer rotation). Placing it immediately as **Module 10** ahead of optional Obsidian sync delivers immediate daily usability on all screens (`DEC-021`).
- **Status:** Implemented in Module 10 (`/ui/` installable dark PWA + `src/roxy/gateway/ui_routes.py`).

### IDEA-007 — Live Cloud Go-Live, Google Calendar OAuth & Free Fallback Providers
- **Logged:** 2026-12-16 (Post-Module 10)
- **Target Module:** **Inserted as Module 11** (ahead of Android TWA and Obsidian)
- **Description:** Take ROXY live 24/7 on a cloud server (with `roxy.ramprakashraja.dev` via free DNS CNAME / Cloudflare Tunnel), wire automatic Gateway background scheduler ticks for proactive alarm pushes, add live Google Calendar OAuth2 sync, and enable Groq/OpenRouter free fallback LLM providers.
- **Dependencies & Placement Rationale:** Directly activates all capabilities built in Modules 5–10 (`DEC-022`).
- **Status:** Implemented in Module 11.

### IDEA-008 — Dedicated Native Android Wrapper (TWA), Quick Tiles & OS Macro Triggers
- **Logged:** 2026-12-16 (Post-Module 10)
- **Target Module:** **Shifted to Module 13** (ahead of Obsidian Module 14; shifted +1 when `IDEA-009` was inserted as Module 12 per `DEC-023`)
- **Description:** Wrap Module 10's `/ui/` PWA inside a clean Android Trusted Web Activity (TWA) / companion wrapper for Samsung S26 Ultra and Galaxy Tab Ultra, adding Android Quick Settings tiles, lock-screen voice shortcuts, and Tasker/MacroDroid intent receivers for confirmed phone calls and proactive alarms.
- **Dependencies & Placement Rationale:** Depends on Module 10 (`/ui/` PWA) and Module 11 (live HTTPS domain for Digital Asset Links `assetlinks.json`), while remaining independent of optional Obsidian sync (`DEC-022`, `DEC-023`).
- **Status:** Implemented in Module 13 (`/.well-known/assetlinks.json`, `/v1/bridges/s26-ultra/poll`, `android/twa/twa-manifest.json`, PWA shortcuts).

### IDEA-009 — Cloud Cost Guard & Inactivity Email Watchdog (~7 Days Idle Alert)
- **Logged:** 2026-12-16 (Post-Module 11 Azure Go-Live)
- **Target Module:** **Inserted as Module 12** (immediately after Module 11 Live Cloud Go-Live, shifting Android TWA to Module 13 and Obsidian to Module 14)
- **Description:** Persist `last_user_activity_at` across real user interactions (`/v1/chat`, `/v1/ws`, UI, device bridges) and run a scheduled check inside ROXY's background worker that emails the user (e.g., via Gmail SMTP App Password or Resend) if no requests occur for ~6–7 days, reminding them to pause/delete unused Azure VM & Public IP resources before burning student credits.
- **Dependencies & Placement Rationale:** Directly depends on Module 11's live Azure deployment + background `ProactiveTaskScheduler` lifespan loop and protects live cloud credits immediately before building Android native polish (`DEC-023`).
- **Status:** Implemented in Module 12 (`src/roxy/tasks/watchdog.py` + `tests/test_module12_watchdog.py`).

### IDEA-010 — Unified Dual-Calendar Hub (Google Calendar + Microsoft Outlook / Teams)
- **Logged:** 2026-12-16 (Post-Module 13 / Live Pairing)
- **Target Module:** **Inserted as Module 14** (before Obsidian, shifting Obsidian from Module 14 to Module 16 per `DEC-024`)
- **Description:** Connect Microsoft Outlook / Teams Calendar alongside Google Calendar so asking *"Am I free on Friday?"* or *"What work do I have tomorrow?"* checks both personal Google events and University of Waterloo / Teams events in one unified availability summary. Supports both Microsoft Graph API OAuth2 and Outlook Web private `.ics` feed URLs as a zero-admin-consent fallback for university M365 tenants.
- **Dependencies & Placement Rationale:** Builds directly on Module 7's `GoogleCalendarClient` and `build_daily_briefing`, providing immediate everyday utility on the live cloud server ahead of optional Obsidian export (`DEC-024`).
- **Status:** Implemented in Module 14 (`src/roxy/tasks/outlook_calendar.py`, `src/roxy/tasks/calendar_hub.py`, `tests/test_module14_dual_calendar.py`).

### IDEA-011 — OmniRoute 2.0 Free-Tier LLM Aggregation & Cost Mesh
- **Logged:** 2026-12-16 (Post-Module 13 / Live Pairing)
- **Target Module:** **Shifted to Module 16** (before Obsidian Module 17; shifted from Module 15 -> Module 16 when `IDEA-012` Mobile Wake Word Assistant was inserted per `DEC-025`)
- **Description:** Integrate **OmniRoute 2.0** (`diegosouzapw/OmniRoute` OpenAI/Anthropic-compatible gateway on internal port `20128`) behind ROXY's LLM routing tier to pool multiple free-tier LLM API keys and fallback combos (`model: "auto"` across Gemini, Groq, OpenRouter, NVIDIA NIM, Mistral, etc.) for maximum intelligence at near-zero cost, with a strict memory audit for the Azure `B2pts_v2` `1 GiB` RAM (+ `2 GB` swap) ARM64 VM.
- **Dependencies & Placement Rationale:** Extends Module 2's `OpenAICompatibleLLMClient` & `FallbackLLMClient` without touching core SQLite/device contracts (`DEC-024`, `DEC-025`).
- **Status:** Implemented in Module 16 (`src/roxy/brain/llm_client.py` `CircuitBreaker` + `PooledOpenAICompatibleLLMClient`, `docker-compose.yml` `--profile omniroute`, `tests/test_module16_omniroute.py`).

### IDEA-012 — Always-On Mobile Wake Word & System Voice Assistant ("Hey ROXY" on Phone & Tab)
- **Logged:** 2026-12-17 (Post-Module 14 Dual Calendar)
- **Target Module:** **Inserted as Module 15** (ahead of OmniRoute 2.0 Module 16 and Watch9 Module 17)
- **Description:** Build a native Android Assistant companion APK for Samsung S26 Ultra and Galaxy Tab S12 Ultra combining Android's Default Digital Assistant role (`VoiceInteractionService` — triggered from side-button/corner swipe even over locked screens) with a background wake-word `ForegroundService` (*"Hey ROXY"*), executing ROXY tasks, calls, alarms, and TV/calendar commands hands-free even when the app UI is closed.
- **Dependencies & Placement Rationale:** Directly builds on Module 13 (`/v1/bridges/s26-ultra` & `/poll`) and Module 6 (`VoicePipeline`), completing the full phone/tablet hands-free experience right after Tasker call triggers before moving to backend OmniRoute 2.0 pooling (`DEC-025`).
- **Status:** Implemented in Module 15 (unified inside `android/s26-companion/` + `src/roxy/gateway/app.py` + `tests/test_module15_mobile_assistant.py`).

### IDEA-013 — Samsung Galaxy Watch9 Wear OS Companion & Wrist Assistant
- **Logged:** 2026-12-21 (Post-Module 15)
- **Target Module:** **Inserted as Module 17** (right after OmniRoute 2.0 Module 16, pushing Obsidian to Module 18 Last per `DEC-027`)
- **Description:** Dedicated native Wear OS APK (`android/watch9-companion/`) for Samsung Galaxy Watch9 with a Tile, watch-face Complication, tactile/voice Jarvis Orb trigger, quick Bluetooth audio routing controls, TV/call triggers, and wrist haptic alerts.
- **Dependencies & Placement Rationale:** Placed as Module 17 alongside Android/mobile device expansion (following Module 15 and Bluetooth audio routing).
- **Status:** Implemented in Module 17 (`android/watch9-companion/` + Gateway `samsung-watch9` arbitration, Bluetooth host routing, and `tests/test_module17_watch9.py`).

### IDEA-014 — ROXY Token & Latency Turbo Optimization (`MINIMAL` Thinking, Rolling Digest & 0-Token Weather)
- **Logged:** 2026-12-21 (Post-Module 17)
- **Target Module:** **Inserted as Module 18** (before Ray-Ban Meta Vision Module 19 and pushing Obsidian to Module 20 Last)
- **Description:** Adopt the strongest token-saving & latency-cutting optimizations discovered in the IRis (`RaybanMeta`) bridge server into ROXY's core brain: `thinking_config` (`MINIMAL` / `0` budget) on fast-tier calls, a rolling `4`-turn verbatim + `700`-char earlier-turn digest instead of `20` raw turns, tighter output caps on voice endpoints, and deterministic 0-token Open-Meteo weather queries.
- **Dependencies & Placement Rationale:** Optimizing ROXY's core LLM pipeline first reduces token burn and response latency across every connected client (OMEN 16, S26 Ultra, Tab S12 Ultra, Watch9) and immediately benefits Ray-Ban Meta glasses when wired in Module 19.
- **Status:** Implemented in Module 18 (`src/roxy/brain/weather.py`, `llm_client.py`, `engine.py`, `local_tier0.py`, `config.py`, `tests/test_module18_optimization.py`).

### IDEA-015 — Ray-Ban Meta Gen 2 Vision & IRis Cloud Bridge Integration
- **Logged:** 2026-12-21 (Post-Module 17)
- **Target Module:** **Inserted as Module 19** (pushing Obsidian to Module 20 Last)
- **Description:** Connect the user's separate **IRis** (`RaybanMeta`) Android app (Meta Wearables DAT SDK `1.1.1`) directly to ROXY's Azure Gateway (`POST /v1/bridges/rayban-meta`) by adding multimodal camera image (`image_base64`, `vision_profile`) support in ROXY and adding a zero-laptop "ROXY Cloud Mode" in IRis Android.
- **Dependencies & Placement Rationale:** Builds directly on existing Module 8 `/v1/bridges/rayban-meta` and Module 18's optimized vision/token engine while preserving separate repositories and Meta DAT SDK boundaries.
- **Status:** Implemented in Module 19 (`src/roxy/` multimodal vision + `RaybanMeta/android` ROXY Cloud Mode + `tests/test_module19_iris_vision.py`).

### IDEA-016 — Ephemeral Chat Lifecycle, Per-Device Sessions & Saved Chats Vault
- **Logged:** 2026-12-21 (Post-Module 19)
- **Target Module:** **Inserted as Module 20** (pushing Obsidian to Module 21 Last)
- **Description:** Separate active chat sessions cleanly per device (`roxy_chat_scope="per_device"`) while keeping long-term memory unified, auto-extract durable memories before scheduled time-based batch deletion of old chats (`roxy_chat_retention_hours`), and preserve full conversations permanently whenever the user says `"Save this chat"`.
- **Dependencies & Placement Rationale:** Upgrades Module 3 (`SQLiteMemoryStore` & `MemoryManager`), Module 10 (`/v1/ui/bootstrap`), and Module 11 (`_scheduler_loop`) cleanly right before Obsidian Vault Sync (`Module 21`).
- **Status:** Implemented in Module 20 (`src/roxy/memory/retention.py`, `store.py`, `brain/engine.py`, `local_tier0.py`, `ui_routes.py`, `tests/test_module20_chat_retention.py`).

### IDEA-017 — Outbound Secret Scrubber & Bedroom Voice ID Guard
- **Logged:** 2026-12-23 (Post-Module 20 / OpenUltron review)
- **Target Module:** **Inserted as Module 21** (before Android/Windows Pilot Modules 22–23, pushing Obsidian to Module 24 Last)
- **Description:** Scrub OTPs, API tokens, passwords, and payment numbers before text reaches cloud LLMs, and add lightweight speaker verification (`WeSpeaker` voiceprint) so TV/roommates don't falsely trigger `"Hey ROXY"` in the bedroom.
- **Dependencies & Placement Rationale:** Essential security & anti-false-wake foundation before letting Pilot perform autonomous multi-step UI interactions on Android or Windows.
- **Status:** Scheduled as Module 21.

### IDEA-018 — Android In-App Pilot Mode (`AccessibilityService` UI Operator)
- **Logged:** 2026-12-23 (Post-Module 20 / OpenUltron review)
- **Target Module:** **Inserted as Module 22** (pushing Obsidian to Module 24 Last)
- **Description:** Add an opt-in Android `AccessibilityService` inside `android/s26-companion/` that reads screen UI element names and taps, scrolls, and types inside apps with floating STOP kill-switch, banking/password app blocking, and Tier-2 Yes/No gates before irreversible actions.
- **Dependencies & Placement Rationale:** Builds directly on Module 15 (`android/s26-companion/`) and Module 21's privacy guardrails.
- **Status:** Scheduled as Module 22.

### IDEA-019 — On-Demand Windows UI Pilot (HP OMEN 16)
- **Logged:** 2026-12-23 (Post-Module 20 / OpenUltron review)
- **Target Module:** **Inserted as Module 23** (pushing Obsidian to Module 24 Last)
- **Description:** Optional on-demand Windows UI Automation driver invoked only when requested via `WindowsLaptopClient` (zero idle laptop RAM/CPU impact) with mouse-move / `Esc×2` instant abort and Tier-2 confirmation gates.
- **Dependencies & Placement Rationale:** Extends Module 8's `WindowsLaptopClient` after Android Pilot while keeping Obsidian Vault Sync last as Module 24.
- **Status:** Scheduled as Module 23.

---

## How New Ideas Are Added
When you share a new idea in chat, we will:
1. Inspect `docs/MODULES_ROADMAP.md` first to check every module's title and dependency order.
2. Decide whether it belongs inside an existing module or as a new module inserted at the optimal position (shifting later modules down).
3. Log it here with **ID**, **Logged Date**, **Target Module**, **Description**, **Dependencies & Placement Rationale**, and **Status**.
