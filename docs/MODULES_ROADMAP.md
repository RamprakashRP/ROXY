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

## Module 2: Cost-Optimized Inference Cascade & Token Diet `[x]`
> Minimize Gemini API credit spending by handling everyday greetings, time/status, math, honorific switches, and repeated queries locally at zero cost, and trimming prompt/tool overhead when cloud inference is genuinely needed (`IDEA-003`).
- [x] **2.1** **Tier 0 Zero-API Local Handlers:** Deterministic intent handlers (greetings, pleasantries, time/date, system status, honorific updates, safe AST math/unit evaluator) with persona-aware varied ROXY replies (0 tokens, <5ms)
- [x] **2.2** **TTL Response Cache:** Normalized in-memory cache for repeated non-tool informational queries (0 tokens on repeat hits)
- [x] **2.3** **Prompt & Tool Schema Diet:** Compact fast-tier system prompt, conditional tool declaration injection (omit tool schemas on pure Q&A turns), and strict `max_output_tokens` caps
- [x] **2.4** **Usage Telemetry & Daily Credit Budget:** Track Tier 0/Cache savings vs. Gemini token spend, add `ROXY_DAILY_TOKEN_BUDGET` guardrail + `/usage` CLI command
- [x] **2.5** **Post-Module 2 Audit & Verification:** Audit edge cases (math injection/overflow, false-positive Tier 0 interception, cache staleness/persona drift, budget lockout), add targeted tests, and push milestone

---

## Module 3: Unified Memory, Context & Persistence `[x]`
> Give ROXY continuity across devices and sessions so she remembers conversations, preferences, and user context.
- [x] **3.1** Short-term cross-device conversation buffer (shared session state across Phone, TV, Laptop, Echo Dot, Ray-Ban Meta)
- [x] **3.2** Structured user profile & preference store (SQLite/Postgres cloud-ready schema)
- [x] **3.3** Long-term episodic & semantic memory (embedding + retrieval of past facts, routines, and notes)
- [x] **3.4** Memory inspection, forgetting/editing controls, and post-module audit tests

---

## Module 4: Personal Customization & User Identity Onboarding `[x]`
> Make ROXY truly know *everything* about the user—their life, people, routines, tastes, goals, and boundaries—using Module 3's memory layer before devices and daily automations go live (`IDEA-004`).
- [x] **4.1** **Personal Knowledge Schema:** Structured domains for identity/bio, daily schedule & routines, key people/relationships, preferences/likes/dislikes, health/goals, home rooms & devices, and personal boundaries
- [x] **4.2** **Interactive Onboarding Interview & Profile Import:** Conversational Q&A / YAML-JSON import so the user can teach ROXY about themselves once (and update any detail anytime via chat)
- [x] **4.3** **Token-Efficient Personal Context Injection:** Retrieve only relevant personal facts per turn (respecting Module 2's token diet) + Tier 0 local answers for simple personal profile lookups (*"what's my favorite..."*)
- [x] **4.4** **Privacy Controls & Post-Module 4 Audit:** Sensitivity flags (what stays local/never sent to cloud unless needed), edit/export/delete personal data, and audit tests

---

## Module 5: Central Device Gateway & Communication Protocol `[x]`
> Create the device-agnostic Hub API so all external device projects and clients talk to ROXY seamlessly.
- [x] **5.1** Unified message & event schema (`device_id`, `device_type`, `room`, `modality`, `session_id`)
- [x] **5.2** FastAPI REST + bidirectional WebSocket Gateway for real-time text/audio/status events
- [x] **5.3** Device registry & per-device Bearer token authentication
- [x] **5.4** Context-aware device routing (knowing which device/room the user spoke from and where to reply, plus same-room collision deduplication)
- [x] **5.5** Proactive push/notification channel & post-module audit tests

---

## Module 6: Voice Pipeline (STT, Custom ROXY TTS & Streaming) `[x]`
> Give ROXY her signature voice, low-latency streaming audio, and smooth conversation flow (`IDEA-002`).
- [x] **6.1** Voice Activity Detection (VAD) & low-latency Speech-to-Text (STT) integration
- [x] **6.2** Custom ROXY female TTS integration (warm, admiring, subtle flirty accent/cadence, tunable speed/emotion, 6 auditionable presets)
- [x] **6.3** Sentence-by-sentence LLM → TTS streaming pipeline to minimize response latency
- [x] **6.4** Barge-in / interruption handling, audio format negotiation, and post-module audit tests

---

## Module 7: Everyday Tasks & Daily Automation Suite `[x]`
> Populate and build the user's daily-life capabilities one cohesive batch at a time (`IDEA-001`).
- [x] **7.1** **Core Daily Essentials:** Persistent alarms, reminders, timers & background proactive scheduler pushing due alerts to devices via Gateway
- [x] **7.2** **Calendar & Daily Briefings:** Local + optional Google Calendar sync, personalized morning/sleep-routine briefings
- [x] **7.3** **Device & Communication Actions:** Tier 2 confirmation-gated `place_phone_call` (with `PersonalProfile` contact resolution) & TV on/off/media command intents for Module 8 adapters
- [x] **7.4** **Doubts, Coding Helper & Free Web Search:** Zero-API-key web search + HybridRouter coding/debugging assistance
- [x] **7.5** **Deal, Food Promo & Marketplace Watcher:** Persistent price/deal watchlist, legal free-game/streaming deal finder, unit-price/budget comparator, and Marketplace/auction search helper
- [x] **7.6** **Post-Module 7 Audit & Verification:** Edge-case hardening (past-due alarms, Tier 2 call gating, web-search timeouts, scheduler concurrency) and automated tests

---

## Module 8: Device Clients & External Bridge Connectors `[x]`
> Connect each target device cleanly to the ROXY Gateway.
- [x] **8.1** **Samsung S26 Ultra (Android):** Mobile companion bridge endpoint (`POST /v1/bridges/s26-ultra`) & Android/Tasker contract
- [x] **8.2** **Google Android TV:** TV control adapter (`AndroidTVAdapter` ADB keyevents + queue worker)
- [x] **8.3** **Amazon Echo Dot Connector:** Standardized Alexa Skills Kit + webhook adapter (`POST /v1/bridges/echo-dot`)
- [x] **8.4** **Ray-Ban Meta Glasses Connector:** Standardized audio/text bridge (`POST /v1/bridges/rayban-meta`) for the user's existing glasses project
- [x] **8.5** **Windows Laptop Client:** Lightweight HP OMEN 16 client (`WindowsLaptopClient`), `RoxyDeviceClient` SDK, integration guide & post-module audit tests

---

## Module 9: Cloud Deployment, Hardening & Full Issue Audit `[x]`
> Deploy ROXY to the cloud so the Windows laptop stays unloaded, secure remote access, add optional free/open-weight cloud fallback, and audit every open issue.
- [x] **9.1** Containerization (`Dockerfile` / `docker-compose.yml` / `.dockerignore`) & cloud hosting guide (`docs/CLOUD_DEPLOYMENT_GUIDE.md`)
- [x] **9.2** Secure remote networking (Cloudflare Tunnel / Tailscale guide, mandatory prod `ROXY_GATEWAY_ADMIN_KEY`, per-device token rotation `POST /v1/devices/{id}/rotate`, CORS controls)
- [x] **9.3** Optional free/open-weight cloud provider plug-in (`OpenAICompatibleLLMClient` + `FallbackLLMClient`) & Gateway sliding-window rate limiting (`429` + `Retry-After`)
- [x] **9.4** Full audit & resolution of every remaining `OPEN` issue in `docs/ISSUES_AND_DECISIONS.md`

---

## Module 10: Cross-Device Interactive UI & Installable PWA `[x]`
> Replace the CLI with a fast, cloud-ready web app & installable PWA that adapts cleanly across Samsung S26 Ultra (Phone), Galaxy Tab S12 Ultra (Tablet), and HP OMEN 16 (Windows Laptop) without loading the laptop (`IDEA-006`).
- [x] **10.1** **Gateway UI Serving & Dashboard Read APIs:** Serve compiled static UI from FastAPI/Docker + add UI hydration endpoints (recent chat history, active alarms/calendar/deals summary, connected devices list, safe profile inspector)
- [x] **10.2** **Core App Shell, Device Pairing & Interactive Chat UX:** Per-device Bearer pairing/login, rich Markdown + code-block chat view, token-tier badges, and clickable Tier 2 confirmation cards (`Approve` / `Cancel`)
- [x] **10.3** **Voice Orb, Mic Capture & Libby/Ava Controls:** Browser push-to-talk mic capture, animated ROXY presence/voice orb, streaming TTS playback, one-tap Libby (`british_playful`) ↔ Ava (`american_warm`) toggle, and instant Barge-In stop button
- [x] **10.4** **Adaptive Phone / Tablet / Laptop Layouts & Control Center:**
  - *Phone (S26 Ultra):* Single-column thumb-friendly bottom composer + floating voice orb
  - *Tablet (Galaxy Tab Ultra):* 2-pane split view + optional Desk/Nightstand "Jarvis HUD" (clock, briefing, bedroom TV remote controls)
  - *Laptop (HP OMEN 16):* 3-column workstation layout with keyboard shortcuts (`Alt+R` / `Ctrl+Space`), Tasks/Deals/Memory panels, and Usage/Budget gauge
- [x] **10.5** **Installable PWA, Reconnect Resilience & Post-Module 10 Audit:** Web App Manifest (`Add to Home Screen` / Windows app install), WebSocket reconnect queue on Wi-Fi ↔ 5G switches, XSS/token-hygiene audit, automated tests, and milestone push

---

## Module 11: Live Cloud Go-Live, Calendar OAuth & Fallback Providers `[~]`
> Take ROXY live 24/7 on a cloud host/domain (`https://roxy.ramprakashraja.dev`), wire live Google Calendar OAuth, enable persistent proactive alarm ticking, and connect free/open-weight LLM fallback (`IDEA-007`).
- [x] **11.1** **Live Cloud Hosting & Domain Routing (`roxy.ramprakashraja.dev`):** Deployed Docker + Caddy Let's Encrypt HTTPS/WSS live on Azure `Standard_B2pts_v2` (`40.85.221.109`) with Name.com `A` record (`/health` & `/ui/` verified `200 OK`)
- [x] **11.2** **Background Proactive Scheduler Worker:** Run automatic periodic scheduler tick inside Gateway lifespan so due alarms/reminders/briefings push live via WebSocket without manual triggers
- [x] **11.3** **Live Google Calendar OAuth2 Sync:** Connect real Google Calendar (read upcoming events & create events with Tier 2 confirmation) feeding `build_daily_briefing` and UI calendar panel
- [ ] **11.4** **Fallback Provider & Multi-Device Pairing Rollout:** Fallback LLM & automated tests verified (`test_module11_golive.py`); **HP OMEN 16**, **Samsung S26 Ultra**, **Galaxy Tab S12 Ultra**, and **Google TV Streamer 4K (`streamer-4k`)** paired & verified live on `roxy.ramprakashraja.dev`; ready for **Echo Dot**, **Ray-Ban Meta Glasses**, and optional free LLM fallback rollout

---

## Module 12: Cloud Cost Guard & Inactivity Email Watchdog `[x]`
> Automatically monitor ROXY usage and email the user if no commands/requests arrive for nearly a week (~6–7 days) so cloud VMs/Public IPs aren't left burning credits unused (`IDEA-009`).
- [x] **12.1** **Persistent Activity Tracker:** Persist `last_user_activity_at` across `/v1/chat`, `/v1/ws`, UI, and device bridges in SQLite (ignoring `/health`, pollers, and unauthenticated `401` calls)
- [x] **12.2** **Email Alert Notifier (SMTP / Gmail App Password / Resend):** Lightweight email client sending a clear shutdown/cost reminder (`Personal_AI` / `roxy-ip`) plus cooldown de-duplication so it doesn't spam daily
- [x] **12.3** **Background Watchdog Hook & Audit Tests:** Hook into Gateway `ProactiveTaskScheduler` lifespan loop + `GET /v1/watchdog/status`, `POST /v1/watchdog/check` + automated tests (`tests/test_module12_watchdog.py`)

---

## Module 13: Native Android Companion Wrapper (TWA) & Quick Triggers `[x]`
> Give ROXY native Android ergonomics on Samsung S26 Ultra and Galaxy Tab Ultra while keeping the UI powered by Module 10's PWA (`IDEA-008`).
- [x] **13.1** **Trusted Web Activity (TWA) / WebView Shell:** Package ROXY `/ui/` as an installable Android APK/app shell (`android/twa/twa-manifest.json`) with Digital Asset Links (`/.well-known/assetlinks.json`) & `GET /v1/android/companion-config`
- [x] **13.2** **Quick Settings Tile & Lock-Screen/Home Shortcuts:** Android PWA shortcuts (`Voice Command`, `Crimson HUD`, `Daily Briefing` in `manifest.webmanifest`) + `?action=` deep-link launcher (`handleLaunchAction` in `app.js`)
- [x] **13.3** **Tasker / MacroDroid OS Action Bridge:** Zero-LLM background poll endpoint (`GET /v1/bridges/s26-ultra/poll`) for confirmed phone calls & alarms, `docs/ANDROID_COMPANION_GUIDE.md` + audit tests (`tests/test_module13_android.py`)

---

## Module 14: Unified Dual-Calendar Hub (Google Calendar + Microsoft Outlook / Teams) `[x]`
> Check personal and university/work schedules together across Google Calendar and Microsoft Outlook / Teams Calendar (`IDEA-010`).
- [x] **14.1** Microsoft Outlook / Teams Calendar connector supporting **both** Microsoft Graph OAuth2 and private `.ics` calendar feed URL sync (`src/roxy/tasks/outlook_calendar.py` with RFC 5545 `RRULE`, `EXDATE`, Windows `TZID` mapping, and zero-admin-consent UWaterloo M365 support)
- [x] **14.2** Unified schedule aggregator & availability tool (`UnifiedCalendarHub.check_availability` & `check_schedule_availability` tool merging Google Calendar, Microsoft/Teams Calendar, and local events with source tags, timezone normalization, deduplication, Tier 0 instant queries, background auto-sync, and `/ui/` Tasks/Calendar panel)
- [x] **14.3** Post-Module 14 audit & automated tests (`tests/test_module14_dual_calendar.py` covering SSRF/ICS URL validation, Windows TZID + `RRULE`, Graph token refresh, dedup, partial outage resilience, and Tier 0 checks)

---

## Module 15: Hands-Free Mobile Wake Word & Android System Assistant ("Hey ROXY") `[x]`
> Make ROXY accessible anytime on Samsung S26 Ultra and Galaxy Tab S12 Ultra even when the app is closed—just like "Ok Google" / "Hey Bixby"—executing tasks via voice and OS intents (`IDEA-012`).
- [x] **15.1** **Default Android Digital Assistant (`VoiceInteractionService` / `ROLE_ASSISTANT`):** Unified Android APK (`android/s26-companion/`, package `dev.ramprakashraja.roxy.phone`) registering `RoxyVoiceInteractionService`, `RoxyVoiceSessionService`, `RoxyAssistActivity` (translucent Crimson Assist Sheet working over lock screens via `ACTION_ASSIST`/`VOICE_COMMAND`), and `RoxyAssistTileService` (`Ask ROXY` Quick Settings tile), posting audio WAV + text turns to `POST /v1/bridges/mobile` and speaking Libby/Ava TTS replies back
- [x] **15.2** **Always-On Background Wake-Word Engine ("Hey ROXY"):** `RoxyWakeWordMonitor` wired into `RoxyPhoneService` (`FOREGROUND_SERVICE_TYPE_DATA_SYNC | FOREGROUND_SERVICE_TYPE_MICROPHONE` toggled safely from foreground to respect Android 14 boot restrictions), using `SpeechRecognizer` (on-device when supported) for `"Hey ROXY"` / `"OK ROXY"` with automatic pause/resume around overlay capture
- [x] **15.3** **Native OS Action Executor & Post-Module 15 Audit:** `OsActionExecutor` executing `phone_call` (`TelecomManager` / `ContactsContract`), `os_alarm` (`AlarmClock.ACTION_SET_ALARM`), and `os_open_app` (`PackageManager` launch across apps + Settings) on both `samsung-s26-ultra` and `samsung-tab-s12` via WebSocket + `GET /v1/bridges/mobile/poll`, `mobile_os_action` brain tool + Tier 0 local intents, and `tests/test_module15_mobile_assistant.py`

---

## Module 16: OmniRoute 2.0 Free-Tier LLM Aggregation & Cost Mesh `[x]`
> Pool multiple free LLM API keys & provider pathways behind ROXY's OpenAI-compatible routing tier via OmniRoute 2.0 (`IDEA-011`).
- [x] **16.1** Optional `omniroute` sidecar service in `docker-compose.yml` (`--profile omniroute`, internal Docker network `http://omniroute:20128/v1` only — never exposed publicly, `mem_limit: 256m`, `NODE_OPTIONS=--max-old-space-size=192`) + `ROXY_OMNIROUTE_URL` & zero-sidecar `ROXY_FREE_LLM_ENDPOINTS` mesh config connecting `PooledOpenAICompatibleLLMClient` / `FallbackLLMClient`
- [x] **16.2** Memory-footprint audit on the live Azure `Standard_B2pts_v2` ARM64 (`944 MiB` RAM + `2 GB` swap) VM (`roxy-gateway` 82 MiB + `roxy-caddy` 38 MiB, 511 MiB RAM available -> optional memory-capped sidecar OR 0-RAM pure-Python `PooledOpenAICompatibleLLMClient` with `CircuitBreaker`)
- [x] **16.3** Post-Module 16 audit & automated integration tests (`tests/test_module16_omniroute.py` covering multi-key failover, circuit-breaker cooldown/recovery, multimodal `image_url`, and internal-only sidecar security)

---

## Module 17: Samsung Galaxy Watch9 Wear OS Companion & Wrist Assistant `[x]`
> Bring ROXY directly to your Samsung Galaxy Watch9 with a native Wear OS app, Tile, Complication, and Bluetooth/voice quick actions (`IDEA-013`).
- [x] **17.1** **Wear OS Companion App (`android/watch9-companion/`):** Standalone Wear OS dark-crimson APK (`dev.ramprakashraja.roxy.watch`, `device_type="samsung-watch9"`) pairing with `https://roxy.ramprakashraja.dev`, hosting the wavy Crimson Jarvis Core orb trigger over `/v1/bridges/mobile` + instant wrist replies
- [x] **17.2** **Watch Tile, Complication & Hardware Triggers:** Samsung Watch9 Wear OS **Tile** + watch-face **Complication** shortcut (1-tap voice command, quick TV mute/home, phone call confirmation cards, Bluetooth audio switch to **Galaxy Buds4 Pro** / **Pixel Buds Pro 2** / **Sony XM5**, and due alarm/calendar haptics)
- [x] **17.3** **Power-Aware Wear OS Network & Post-Module 17 Audit:** Wi-Fi/BLE-proxied Gateway calls (`include_audio=false` by default with optional Watch Speaker TTS toggle), zero-idle-drain design (foreground service only during Watch9 Bluetooth A2DP switch or active turn, no continuous hotword), and automated Gateway/device contract tests (`tests/test_module17_watch9.py`)

---

## Module 18: ROXY Token & Latency Turbo Optimization `[x]`
> Apply IRis's best cloud-token & latency optimizations directly to ROXY so every device (Laptop, S26 Ultra, Tab S12 Ultra, Watch9, Ray-Ban Meta) responds faster and spends fewer tokens (`IDEA-014`).
- [x] **18.1** **Minimal Thinking & Voice Output Caps:** Pass `thinking_config` (`MINIMAL` on Gemini 3.x / `0` budget on Gemini 2.5 `fast` tier) in `GeminiLLMClient` + tight voice-device output caps (`160` tokens default for compact/voice devices)
- [x] **18.2** **Rolling History Compression:** Keep only the last `4` verbatim turns in `RoxyBrain` and fold older evicted exchanges into a compact `<= 700`-char earlier-conversation digest instead of sending `20` full turns
- [x] **18.3** **Zero-Token Live Weather (`Open-Meteo`) & Tier 0 Watch Bluetooth Audit:** Handle standard weather/temperature queries locally at `0` LLM tokens via `Open-Meteo` (defaulting to Waterloo, ON), add `watch`/`watch9` to Tier 0 Bluetooth patterns, and verify via `tests/test_module18_optimization.py`

---

## Module 19: Ray-Ban Meta Gen 2 Vision & IRis Cloud Bridge `[x]`
> Connect your existing **IRis** Ray-Ban Meta Gen 2 Android app directly to ROXY's 24/7 Azure Gateway with full multimodal "Talk + See" vision support (`IDEA-015`).
- [x] **19.1** **ROXY Multimodal Image Pipeline:** Add optional `image_base64`, `mime_type`, and `vision_profile` support across `RayBanMetaBridgeRequest`, `RoxyBrain`, and `GeminiLLMClient` (with adaptive OCR/dense-reading routing and zero impact on text-only calls)
- [x] **19.2** **IRis Android "ROXY Cloud Mode" (`RaybanMeta/android/`):** Configure IRis's Android app to send **"Talk"**, **"Talk + See" (glasses camera snapshot)**, and hardware button triggers directly over HTTPS to `https://roxy.ramprakashraja.dev/v1/bridges/rayban-meta` with Bearer auth (no laptop bridge required, while keeping `bridge-server/` optional for Gemini Live 1fps video)
- [x] **19.3** **Integration Verification, Device Registration & Post-Module 19 Audit:** Register `rayban-meta-iris` on Azure, verify `RaybanMeta/android` Gradle build, add multimodal & IRis bridge contract tests (`tests/test_module19_iris_vision.py`), push, and deploy

---

## Module 20: Ephemeral Chat Lifecycle, Auto-Titled Saved Chats & Device Provenance `[x]`
> Keep one unified cross-device conversation flow (no per-device chat silos), archive each explicitly saved conversation as its own auto-titled Saved Chat tagged with `origin_device` and `used_devices`, and auto-distill + batch-purge expired unpinned turns (`IDEA-016`).
- [x] **20.1** **Unified Active Chat + Per-Conversation Separation:** Active conversation flows continuously across devices while saving archives ONLY the unarchived turns into a standalone `SavedChatRecord` with `origin_device` & `used_devices` provenance tags (keeping `memories` & `PersonalProfile` shared)
- [x] **20.2** **Auto-Titled `"Save this chat"` Vault & UI:** Smart zero-token topic auto-titling (`auto_title_conversation`), `saved_chats` SQLite vault (`saved_chat_id` + `pinned` isolation), zero-token `"Save this chat"` trigger + `save_current_chat` tool, and **Saved Chats** UI list (`View` transcript & manual `Delete`)
- [x] **20.3** **Pre-Purge Memory Distillation & Scheduled Batch Cleanup:** Auto-distill durable user facts from expiring unpinned turns at `0` LLM tokens right before hourly batch deletion (`roxy_chat_retention_hours = 24`) + `tests/test_module20_chat_retention.py`

---

## Module 21: Outbound Secret Scrubber & Bedroom Voice ID Guard `[ ]`
> Prevent false bedroom wake triggers from TV/friends and scrub OTPs, passwords, and card numbers before any prompt leaves the device or gateway (inspired by OpenUltron Voice ID & secret redaction, `IDEA-017`).
- [ ] **21.1** **Outbound Secret Scrubber (`SecretScrubber`):** Automatically mask OTPs, API keys, passwords, and credit-card sequences before prompts or screen text reach cloud LLMs (complementing Module 4 `local_only` redaction)
- [ ] **21.2** **Speaker Voice ID Guard (`WeSpeaker` / ONNX):** Lightweight speaker-verification filter so `"Hey ROXY"` ignores bedroom TV speakers, YouTube audio, and unrecognized voices
- [ ] **21.3** Post-module 21 audit & automated tests (scrubbing precision, speaker threshold bypass resistance, latency overhead)

---

## Module 22: Android In-App Pilot Mode (`AccessibilityService` UI Operator) `[ ]`
> Upgrade `android/s26-companion/` from app-launching to hands-free in-app tapping, scrolling, and typing across Samsung S26 Ultra & Galaxy Tab S12 Ultra apps (inspired by OpenUltron Pilot, `IDEA-018`).
- [ ] **22.1** **Opt-In `RoxyPilotAccessibilityService`:** Read structured UI node hierarchies (button/field text only — zero continuous screenshots) with floating **STOP** pill, automatic lock-screen / 5-minute idle shutoff, and strict blocking of banking/payment apps & password boxes
- [ ] **22.2** **Multi-Step UI Planner & Tier-2 Confirmation Gate:** Bounded step execution loop asking explicit **Yes / No** before any click that posts, sends, buys, or deletes
- [ ] **22.3** Post-module 22 audit & safety tests

---

## Module 23: On-Demand Windows UI Pilot (HP OMEN 16) `[ ]`
> Extend `WindowsLaptopClient` on-demand (zero background load) to drive desktop apps and browser tabs when explicitly requested (inspired by OpenUltron Windows Pilot, `IDEA-019`).
- [ ] **23.1** **On-Demand Windows UI Automation Worker:** Starts only when invoked via `WindowsLaptopClient` / Gateway (`roxy-pilot`), driving Windows UI Automation elements (`Esc×2` / mouse movement instant kill-switch)
- [ ] **23.2** **Explicit Side-Effect Confirmation & Window Reuse:** Confirmation gate before submits/purchases/deletes and post-module audit tests

---

## Module 24: Optional Knowledge Bridges — Obsidian Markdown Vault Sync `[ ]`
> Optional human-facing Markdown dashboard & note sync while keeping Modules 3–4 strictly database-native (`IDEA-005`).
- [ ] **24.1** Obsidian-compatible Markdown Vault exporter/reader (YAML frontmatter + `[[wikilinks]]`)
- [ ] **24.2** Cloud-safe Vault sync adapter (Git-backed or cloud-storage sync with conflict detection)
- [ ] **24.3** Two-way note capture & search tools + post-module audit tests
