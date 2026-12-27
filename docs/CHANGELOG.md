# ROXY — Changelog

All notable changes to the ROXY project are documented in this file.

---

## [UI Unfreeze Fix & Remote Laptop Keyboard for Smart Devices] — 2026-12-27
### Fixed
- **UI Complete Unfreeze (`src/roxy/ui/app.js`, `src/roxy/ui/sw.js`)**: Removed the duplicate top-level `function renderSavedChats(savedChats)` declaration (`app.js` line 1042) introduced during Module 20 editing, which triggered `Uncaught SyntaxError: Identifier 'renderSavedChats' has already been declared` under `<script type="module">` mode across Chrome, Edge, Samsung Internet, and Android PWAs (blocking typing, tab switching, bootstrap hydration, and WebSockets). Bumped `CACHE_NAME` to `"roxy-ui-shell-v10"`.

### Added
- **Remote Laptop Keyboard -> Smart Devices (`src/roxy/gateway/ui_routes.py`, `src/roxy/clients/android_tv.py`, `src/roxy/brain/builtin_tools.py`, `src/roxy/ui/`)**: Added `POST /v1/ui/remote-keyboard`, `remote_keyboard_type` brain tool, `ADB_KEYEVENTS` (`enter`/`backspace`/`space`/`search`) + safe shell-quoted `AndroidTVAdapter.execute_tv_text` (`%s` space encoding), and a **Remote Laptop Keyboard (0 Tokens)** card inside **Devices & TV** (`Alt+K` global focus shortcut, target device selector for **Google TV Streamer 4K**, **Samsung S26 Ultra**, **Galaxy Tab S12 Ultra**, and **Watch9**, **Live Keystroke Sync** debounced streaming toggle, and `Space`/`Backspace`/`Enter`/`Search`/`Clear` quick keys).
- **Android Companion Remote Keyboard Execution (`android/tv-companion`, `android/s26-companion`)**: Added focused `AccessibilityNodeInfo` `ACTION_SET_TEXT` / `ACTION_PASTE` / `ACTION_IME_ENTER` text injection, `ClipboardManager` instant fallback, password-field safety refusal (`isPassword()`), and compiled both Android APKs cleanly (`assembleDebug` `BUILD SUCCESSFUL`).
- **Audit Tests (`tests/test_ui_remote_keyboard.py`)**: Added Node `--experimental-vm-modules` ES-module syntax verification (guarding against duplicate top-level symbols), DOM ID integrity checks, safe ADB text escaping checks, `POST /v1/ui/remote-keyboard` queue/WS routing tests, and `remote_keyboard_type` tool execution tests.

---

## [Module 16 Complete: OmniRoute 2.0 Cost Mesh, Circuit Breaker & OpenUltron Roadmap] — 2026-12-23
### Added
- **OmniRoute 2.0 & Free-Tier Mesh (`src/roxy/brain/llm_client.py`, `src/roxy/brain/engine.py`, `src/roxy/config.py`)**: Added thread-safe `CircuitBreaker` (`closed`/`open`/`half_open`) and `PooledOpenAICompatibleLLMClient` supporting internal `ROXY_OMNIROUTE_URL` (`http://omniroute:20128/v1`), optional zero-sidecar `ROXY_FREE_LLM_ENDPOINTS` (`NVIDIA`/`OpenRouter`/`Groq` round-robin), optional blank Bearer keys, OpenAI `image_url` multimodal serialization, and live `llm_mesh` health inside `GET /v1/usage`.
- **Memory-Bounded Compose Sidecar & Azure Audit (`docker-compose.yml`, `.env.example`)**: Verified live Azure `Standard_B2pts_v2` ARM64 footprint (`roxy-gateway` 82.04 MiB, `roxy-caddy` 37.9 MiB, 511 MiB RAM available + 2047 MiB swap); added internal-only `omniroute` sidecar under `--profile omniroute` capped at `mem_limit: 256m` & `NODE_OPTIONS=--max-old-space-size=192` with zero exposed host ports.
- **OpenUltron Review Logged (`docs/MODULES_ROADMAP.md`, `docs/IDEAS_AND_FUTURE_MODULES.md`)**: Logged selective high-ROI modules in dependency order—**Module 21** (Outbound Secret Scrubber & Bedroom Voice ID), **Module 22** (Android In-App Accessibility Pilot), and **Module 23** (On-Demand Windows UI Pilot)—keeping Obsidian Vault Sync last as **Module 24**.
- **Audit Tests (`tests/test_module16_omniroute.py`)**: Verified pooled failover, circuit-breaker open/half-open recovery, multimodal image forwarding, and internal-only memory-capped Compose sidecar config.

---

## [Module 20 Complete: Ephemeral Chat Retention, Auto-Titled Saved Chats & Device Provenance] — 2026-12-21
### Added
- **Unified Cross-Device Flow + Separate Saved Conversations (`src/roxy/memory/retention.py`, `store.py`, `brain/engine.py`)**: Replaced per-device silos with one unified cross-device conversation stream where each `"Save this chat"` action archives ONLY the current conversation into its own standalone `SavedChatRecord` (`saved_chat_id` isolation + `pinned = 1`), keeping Conversation #1 and Conversation #2 completely separate and untouchable until manually deleted.
- **Auto-Titling & Device Provenance Tags (`auto_title_conversation`, `origin_device`, `used_devices`)**: Saved chats automatically generate a clean topic title at `0` LLM tokens (or honor explicit custom titles) and track which device started the conversation (`origin_device`) plus every participating device (`used_devices`).
- **UI Saved Chats & 1-Click Save (`src/roxy/ui/index.html`, `src/roxy/ui/app.js`, `src/roxy/gateway/ui_routes.py`)**: Added **Save Chat** button next to **Clear Chat** and a **Saved Chats** card showing auto-titles, `Origin` / `Used` device tags, expandable transcript `View`, and manual `Delete`.
- **Pre-Purge Memory Distillation & Timed Batch Purge (`src/roxy/memory/retention.py`, `gateway/app.py`)**: Hourly scheduled sweep promotes durable user facts from expired unpinned turns (`roxy_chat_retention_hours = 24`) to long-term `memories` at `0` tokens before batch-deleting old chat turns.
- **Audit Tests (`tests/test_module20_chat_retention.py`)**: Verified multi-device origin/used provenance, topic auto-titling, strict separation across multiple saved chats, manual deletion, and pre-purge TTL distillation.

---

## [Modules 18 & 19 Complete: Token/Latency Turbo Optimization & Ray-Ban Meta IRis Cloud Bridge] — 2026-12-21
### Added (Module 18 — Token & Latency Turbo Optimization)
- **Thinking Caps & Voice Output Limits (`src/roxy/brain/llm_client.py`, `src/roxy/brain/engine.py`, `src/roxy/config.py`)**: Added `_build_thinking_config` (`MINIMAL` thinking level on Gemini 3.x / `thinking_budget=0` on Gemini 2.5 `fast` tier) and tightened `FAST` tier `max_output_tokens` to `160` for voice-first endpoints (`rayban-meta`, `samsung-watch9`, `echo-dot`).
- **Rolling Conversation Compression (`src/roxy/brain/engine.py`)**: Bounded verbatim recent history to `4` turns (`roxy_rolling_recent_turns`) and folded older evicted exchanges into a `<= 700`-char earlier-conversation digest (`history_digest`).
- **Zero-Token Live Weather (`src/roxy/brain/weather.py`) & Watch Bluetooth Tier 0 (`src/roxy/brain/local_tier0.py`)**: Resolved standard weather/temperature queries locally via Open-Meteo (defaulting to Waterloo, ON) at `0` LLM tokens and added `watch`/`watch9`/`galaxy watch` patterns to Tier 0 Bluetooth routing.
- **Audit Tests (`tests/test_module18_optimization.py`)**: Verified thinking config helper, fast vs reasoning caps, 4-turn rolling digest, Open-Meteo weather formatting, and Watch9 zero-token Bluetooth routing.

### Added (Module 19 — Ray-Ban Meta Gen 2 Vision & IRis Cloud Bridge)
- **Multimodal Vision Support (`src/roxy/brain/llm_client.py`, `router.py`, `engine.py`, `gateway/bridges.py`, `gateway/schemas.py`, `gateway/app.py`)**: Added `MediaAttachment` + base64 JPEG/PNG support across `POST /v1/bridges/rayban-meta`, `GatewayMessageRequest`, `RoxyBrain.process_turn`, and `GeminiLLMClient`, with adaptive dense-OCR (`1280px@85%`) reasoning escalation and cache/dedup bypass for camera frames.
- **IRis Android "ROXY Cloud Mode" (`RaybanMeta/android/`)**: Updated `IrisBridgeClient.kt`, `IrisRuntime.kt`, `IrisViewModel.kt`, and `IrisScreen.kt` with a **ROXY Azure Cloud Mode** switch routing **Talk**, **Talk + See**, quick captures, and glasses button triggers directly over HTTPS to `https://roxy.ramprakashraja.dev/v1/bridges/rayban-meta` (zero laptop required).
- **Audit & Verification (`tests/test_module19_iris_vision.py`)**: Verified multimodal image + audio response flow, OCR escalation, and IRis Android Gradle `assembleDebug` build (`BUILD SUCCESSFUL`).

---

## [Module 17 Complete: Samsung Galaxy Watch9 Wear OS Companion, Tile & Complication] — 2026-12-21
### Added
- **Wear OS Companion APK (`android/watch9-companion/`)**: Built standalone Wear OS app (`dev.ramprakashraja.roxy.watch`) with circular pure-black (`#000000`) & pure-red (`#FF0000`) Crimson HUD UI, multi-wave `RoxyJarvisCoreView`, push-to-talk speech recognition over `/v1/bridges/mobile` (`device_type="samsung-watch9"`), optional Watch Speaker TTS (`include_audio`), inline Tier-2 Confirm/Cancel pill controls, 0-token wrist action shortcuts (`TV Mute`, `TV Home`, `Buds4 Pro`, `Pixel Buds`, `Sony XM5`, `Omen 16`), and Quick Pair setup.
- **Wear OS Tile & Complication**: Added `RoxyWatchTileService` (quick-launch **Ask ROXY**, **TV Mute**, and **Buds4 Pro** wrist tile) and `RoxyComplicationService` (watch-face complication shortcut).
- **Power-Aware Background Service & Watch Actions (`RoxyWatchService`, `WatchActionExecutor`)**: Polls pending `samsung-watch9` actions only when awake/active (zero always-on hotword CPU drain), triggers wrist haptics on incoming alarms/reminders, and executes Bluetooth A2DP switches (`BluetoothAdapter`/`BluetoothA2dp`), media key events, and native Wear alarms.
- **Gateway & UI Watch9 Support**:
  - Updated `DEFAULT_DEVICE_PRIORITIES` in `src/roxy/gateway/arbitrator.py` (`samsung-watch9`: `95`, `samsung-tab-s12`: `75`).
  - Added `samsung-watch9` dispatch across WebSocket `/ws/device`, `/v1/bridges/mobile/poll`, and `/v1/bridges/mobile` in `src/roxy/gateway/app.py`.
  - Added `watch`/`watch9`/`galaxy watch`/`samsung-watch9` target resolution in `src/roxy/brain/builtin_tools.py`, `src/roxy/gateway/ui_routes.py`, and `#bt-host-device` / `#bt-from-device` in `src/roxy/ui/index.html`.
- **Module 17 Audit Tests**: Added `tests/test_module17_watch9.py`; verified full backend suite (`94 passed`) and `ruff check src tests` (`All checks passed`).

---

## [Bluetooth Audio Router (Voice + Manual UI) & Samsung Watch9 Roadmap Module 17] — 2026-12-21
### Added / Changed
- **Zero-Token Bluetooth Audio Router (`builtin_tools.py`, `local_tier0.py`, `router.py`, `ui_routes.py`, `app.py`):** Added `bluetooth_audio_route` (`connect`, `disconnect`, `switch`, `refresh` across `samsung-s26-ultra`, `samsung-tab-s12`, `windows-laptop`, `google-android-tv`), instant Tier 0 voice phrases (*"connect XM5 to my phone"*, *"switch pixel buds from laptop to tablet"*), `GET /v1/ui/bluetooth`, `POST /v1/ui/bluetooth/route`, `POST /v1/devices/bluetooth/inventory`, and WebSocket push for `windows-laptop`.
- **Manual UI & Android Profile Control (`index.html`, `app.js`, `BluetoothAudioManager.java`, `MainActivity.java`):** Added the **Bluetooth Audio Router** panel in `/ui/` Devices & TV plus native A2DP/HFP profile routing and manual device buttons (`XM5`, `Pixel Buds`, `Galaxy Buds4`, `Connect Here`, `Disconnect`) in the S26 Ultra Bridge panel.
- **Planned Module 17 (`IDEA-013`, `DEC-027`):** Logged **Samsung Galaxy Watch9 Wear OS Companion & Wrist Assistant** as **Module 17** in [MODULES_ROADMAP.md](MODULES_ROADMAP.md) (after Module 16 OmniRoute 2.0, keeping Obsidian last as **Module 18**).

---

## [Voice Naturalness Upgrade, Mobile Latency Split & Power-Smart Wake Word] — 2026-12-17
### Added / Changed
- **Human-Grade Neural Voices (`src/roxy/voice/tts.py`, `src/roxy/config.py`):** Upgraded `american_warm` to `en-US-AvaMultilingualNeural` (now default) and `american_expressive` to `en-US-EmmaMultilingualNeural`, removed SSML pitch/rate warping (`+0Hz` / `+0%`) across all presets to eliminate metallic synthesis artifacts, and streamed pure neural waveforms when prosody is unwarped.
- **2-Stage Non-Blocking Assist Turn (`RoxyAssistActivity.java`, `RoxyJarvisCoreView.java`):** Split `/v1/bridges/mobile` (`include_audio=false`) from asynchronous `POST /v1/voice/speak` playback so Tier 0 commands, reply text, and phone/TV actions execute in `<150 ms` without waiting 2–3.5s for TTS audio generation; replaced flat round orb icons with a 60 FPS animated **Jarvis Crimson Hologram Core** (`RoxyJarvisCoreView` on Android + fluid `jarvisWaveMorph` waveform animation in `src/roxy/ui/styles.css`).
- **Voice Wake-Word Toggles (`builtin_tools.py`, `local_tier0.py`, `router.py`, `OsActionExecutor.java`):** Added `"turn on hey roxy"` / `"turn off hey roxy"` commands (`os_wake_word`) executable via Side Button or any paired device at 0 LLM cost.
- **Bounded Gemini Retry Budget (`src/roxy/brain/llm_client.py`):** Configured `HttpOptions(timeout=12_000, retry_options=HttpRetryOptions(attempts=2))` to prevent 19-second stalls on transient Google AI Studio `503` spikes.
- **Battery-Smart `"Hey ROXY"` Gating (`RoxyPhoneService.java`):** Auto-pauses `RoxyWakeWordMonitor` on `ACTION_SCREEN_OFF` (unless charging) and resumes on `ACTION_SCREEN_ON` / power connect.

---

## [Module 15 Complete: Mobile System Assistant ("Hey ROXY"), Wake Word & OS Executor] — 2026-12-17
### Added / Changed
- **15.1 System Digital Assistant (`android/s26-companion/`):** Registered `RoxyVoiceInteractionService`, `RoxyVoiceSessionService`, lock-screen `RoxyAssistActivity` (translucent dark-crimson Voice Assist bottom sheet with auto-VAD 16kHz WAV capture, Libby/Ava MP3 playback, Tier 2 Confirm/Cancel buttons, and quick text bar), and `RoxyAssistTileService` (`Ask ROXY` Quick Settings tile).
- **15.2 Always-On "Hey ROXY" Wake-Word Engine (`RoxyWakeWordMonitor.java`, `RoxyPhoneService.java`):** Added toggleable wake-word listener using `SpeechRecognizer` (on-device when supported) with Android 14 boot-safe `DATA_SYNC` vs foreground `MICROPHONE` service typing and automatic pause/resume coordination with the Assist Sheet.
- **15.3 Native OS Action Executor, Tablet Support & Backend (`OsActionExecutor.java`, `builtin_tools.py`, `local_tier0.py`, `app.py`):** Added `mobile_os_action` (`open_app`, `set_alarm`, `volume_up/down/set/mute/unmute`, `media_pause/play/next/previous`, `flashlight_on/off`, `brightness_up/down/set`, `dnd_on/off`) with zero-API Tier 0 intents, shared `_run_mobile_bridge_turn`, `GET /v1/bridges/mobile/poll`, `POST /v1/bridges/mobile`, `samsung-tab-s12` WebSocket action routing, Phone/Tablet role selector inside `MainActivity`, `RoxyRecognitionService` (resolving Android `VoiceInteractionServiceInfo` validation), and [tests/test_module15_mobile_assistant.py](../tests/test_module15_mobile_assistant.py).

---

## [Unified S26 Ultra ROXY App (Web UI + Phone Bridge) & Duplicate Cleanup] — 2026-12-17
### Added / Changed
- **Unified Single-App Experience (`android/s26-companion/`):** Merged the ROXY PWA Web UI (`WebView` -> `https://roxy.ramprakashraja.dev/ui/` with mic capture, autoplay TTS audio, and app shortcuts) directly into the native `dev.ramprakashraja.roxy.phone` APK labeled **ROXY**, with a compact top switcher between **ROXY UI** and **Bridge** diagnostics.
- **Samsung Dual App (`--user 95`) Cleanup:** Switched ADB deployment to `--user 0`, uninstalled the unintended Samsung Dual Messenger clone from `user 95` and the redundant Samsung Browser WebAPK (`roxy.ramprakashraja.dev`), and granted `RECORD_AUDIO` alongside `CALL_PHONE`, `READ_CONTACTS`, and `POST_NOTIFICATIONS`.

---

## [Native Samsung S26 Ultra Phone Bridge APK & Live ADB Setup] — 2026-12-17
### Added / Changed
- **Native S26 Companion APK (`android/s26-companion/`):** Built `dev.ramprakashraja.roxy.phone` (`RoxyPhoneService`, `PhoneCallExecutor`, `RoxyConfig`, `BootReceiver`, `MainActivity`) modeled on the proven TV companion architecture. Maintains a persistent `WSS /v1/ws` link as `s26-ultra-bridge` (plus catch-up `GET /v1/bridges/s26-ultra/poll` with action-ID deduplication), resolves numbers from memory or local `ContactsContract`, and places calls hands-free via `TelecomManager.placeCall` (with `ACTION_CALL` / tap-to-dial notification fallback).
- **WebSocket Dispatch Generalization (`src/roxy/gateway/app.py`):** Generalized `dispatch_tv_actions_ws` -> `dispatch_device_actions_ws(target_device_type)` to push both `google-android-tv` and `samsung-s26-ultra` actions instantaneously over WebSocket while skipping `*-web` PWA clients (`not d.device_id.endswith("-web")`) so calls never route to browser tabs.
- **S26 Ultra Live Provisioning & Verification (`tests/test_module13_android.py`):** Installed and pre-granted runtime permissions (`CALL_PHONE`, `READ_CONTACTS`, `POST_NOTIFICATIONS`, `SYSTEM_ALERT_WINDOW`, Doze exemption) via live wireless ADB (`10.0.0.199:44361`), and added WebSocket `s26-ultra-bridge` vs `s26-ultra-web` isolation tests.

---

## [S26 Ultra Tasker Call Trigger Complete & Roadmap Module 15 Planned] — 2026-12-17
### Added / Changed
- **Tasker / MacroDroid Phone Call Upgrade (`schema.py`, `service.py`, `builtin_tools.py`, `app.py`):** Added private `PersonContact.phone_number` (excluded from cloud LLM prompts), normalized direct/saved number resolution in `_place_phone_call`, added flat convenience fields (`has_call`, `first_call_contact`, `first_call_number`, `has_notifications`, `first_notification_title`, `first_notification_message`) to `GET /v1/bridges/s26-ultra/poll`, added `android/tasker/roxy_tasker_handler.js`, and expanded [docs/ANDROID_COMPANION_GUIDE.md](ANDROID_COMPANION_GUIDE.md).
- **Planned Module 15 (`IDEA-012`, `DEC-025`):** Checked [docs/MODULES_ROADMAP.md](MODULES_ROADMAP.md) and inserted **Module 15: Hands-Free Mobile Wake Word & Android System Assistant ("Hey ROXY")** ahead of OmniRoute 2.0 (shifted to **Module 16**) and Obsidian (shifted to **Module 17**).

---

## [Module 14 Complete — Unified Dual-Calendar Hub (Google + Microsoft Outlook / Teams)] — 2026-12-17
### Added / Changed
- Implemented **Module 14.1** (`src/roxy/tasks/outlook_calendar.py`): dual-mode Microsoft Outlook / Teams connector supporting zero-admin-consent private `.ics` feeds (`webcal://` -> `https://` SSRF-safe validation, RFC 5545 folded-line parser, Windows `TZID` -> `ZoneInfo` mapping, daily/weekly `RRULE` + `EXDATE`, masked URL display) AND Microsoft Graph OAuth2 (`Calendars.ReadWrite`).
- Implemented **Module 14.2** (`src/roxy/tasks/calendar_hub.py`, `src/roxy/tasks/store.py`, `src/roxy/tasks/scheduler.py`, `src/roxy/brain/builtin_tools.py`, `src/roxy/brain/local_tier0.py`, `src/roxy/gateway/app.py`, `src/roxy/gateway/ui_routes.py`, `src/roxy/ui/`): range-overlap queries (`list_events_in_range`), cross-calendar deduplication, `check_schedule_availability` Tier 1 tool + zero-token Tier 0 natural date queries (*"Am I free on Friday?"*), background sync loop, `/v1/calendar/outlook/*` + `/v1/calendar/availability` endpoints, and **Tasks** UI Outlook `.ics`/OAuth panel (`sw.js v9`).
- Implemented **Module 14.3** (`tests/test_module14_dual_calendar.py`): verified full test suite (`87 passed`) and `ruff` clean.

---

## [Live Verification — Google Calendar OAuth2 Connected (`ramprakashraja1@gmail.com`)] — 2026-12-17
### Added / Changed
- Configured `ROXY_GOOGLE_CLIENT_ID`, `ROXY_GOOGLE_CLIENT_SECRET`, `ROXY_PUBLIC_URL=https://roxy.ramprakashraja.dev`, and `ROXY_GOOGLE_CALENDAR_ID=primary` on local & Azure `.env` (`chmod 600`), verified `oauth_token_stored= True` live in `user_preferences` on Azure `roxy_memory.db` after OAuth consent.

---

## [Google TV Phone-Style Remote, Installed-Apps Discovery & WSS Fix] — 2026-12-17
### Added / Changed
- **Google TV Mobile-Style Remote (`src/roxy/ui/`):** Redesigned `#view-devices` with a swipe + tap **Touch Trackpad / D-Pad**, Google TV pill nav (`Back`, `Home`, `Voice/Search`), horizontal **Volume − / Mute Toggle / Volume +** strip, `⚙ Settings`, transport row, **3 Favorite Apps** dock, and a visual **3-Slot Favorite App Picker** populated by live Streamer apps + curated presets (`sw.js` bumped to `v8` with `cache: "no-store"` + automatic `controllerchange` PWA reload + `Cache-Control: no-cache` in `src/roxy/gateway/app.py`).
- **Fixed TV WebSocket Reconnect Storm & Minimal Paired Screen (`RoxyTvService.java`, `MainActivity.java`, `activity_main.xml`):** Guarded WebSocket callbacks against replaced sockets (`webSocket != activeSocket`), simplified the paired TV screen to a clean status receiver card (no remote clutter on the TV itself), and synced launchable TV apps to `/v1/ui/bootstrap` (`device_report` -> `tv_installed_apps`).

---

## [TV Companion Paired Dashboard & Bulletproof Mute Toggle] — 2026-12-17
### Added / Changed
- **Paired Connected Dashboard (`MainActivity.java` + `activity_main.xml`):** Opening **ROXY TV Companion** when a scoped device Bearer token is already saved now launches straight into a crimson-accented **PAIRED Live Dashboard** (showing live WSS status, Gateway/device summary, Accessibility indicator, Quick TV test buttons, and `Reconnect Bridge`), keeping the Pairing/Admin form tucked behind a **Pairing & Setup** toggle.
- **Bulletproof Mute / Unmute Toggle (`TvCommandExecutor.java`):** `mute_toggle` and `unmute` now combine `AudioManager.isStreamMute(STREAM_MUSIC)`, local tracked mute state, `ADJUST_TOGGLE_MUTE` fallback, and pre-mute volume restoration (`savedPreMuteVolume`) so repeated Mute clicks unmute reliably on Google TV Streamer 4K HDMI audio.
- **Auto-Restart on APK Upgrade (`AndroidManifest.xml` + `BootReceiver.java`):** Added `Intent.ACTION_MY_PACKAGE_REPLACED` so `RoxyTvService` restarts automatically after `adb install -r` upgrades.

---

## [Physical TV Remote UI, Mute Toggle Fix, App & Media Launching] — 2026-12-17
### Added / Changed
- **Fixed Mute/Unmute Toggle:** Added `mute_toggle` command (`AudioManager.isStreamMute` toggle inside `TvCommandExecutor.java`) and updated all UI Mute buttons (`src/roxy/ui/index.html`, `android/tv-companion/.../MainActivity.java`) so pressing Mute again unmutes cleanly.
- **Physical TV Remote Graphic (`src/roxy/ui/`):** Replaced flat buttons in the **Devices** view with a sculpted Black + Crimson TV remote (`On`, `Settings`, `Off`, circular D-Pad `Up`/`Down`/`Left`/`Right`/`OK`, `Back`/`Home`/`Mute`, `Vol +/-` rocker, `Rew`/`Play-Pause`/`Fwd`, plus **3 customizable Favorite App buttons** persisted in `localStorage` and a **Play/Search Media or Open App** bar); bumped `sw.js` to `v7`.
- **Android TV App & Media Launch (`TvCommandExecutor.java` + `builtin_tools.py` + `local_tier0.py`):** Added `QUERY_ALL_PACKAGES` + `<queries>` visibility, dynamic installed-app label resolution, D-Pad Android 13+ `AccessibilityService` global actions (`GLOBAL_ACTION_DPAD_*`), `Settings.ACTION_SETTINGS`, `open_app`, and `play_media` (YouTube, Spotify, Netflix, and generic `MEDIA_PLAY_FROM_SEARCH` / search fallbacks), verified by `test_module8_clients.py`.

---

## [Live Verification — Google TV Streamer 4K Connected (`streamer-4k`)] — 2026-12-17
### Added / Changed
- Verified `streamer-4k` (standalone Android TV APK) connected live via WebSocket alongside `omen16-web`, `s26-ultra-web`, and `tab-s12-ultra-web` (`registered_devices_count: 4` on `https://roxy.ramprakashraja.dev/health`) and updated `11.4` progress in [docs/MODULES_ROADMAP.md](MODULES_ROADMAP.md).

---

## [Standalone Google TV Streamer 4K Companion APK & Instant WSS Dispatch] — 2026-12-17
### Added / Changed
- Added instant live WebSocket TV action delivery (`dispatch_tv_actions_ws` in `src/roxy/gateway/app.py`, hooked into `_execute_turn`, WebSocket connect flush, and `/v1/ui/tv` in `src/roxy/gateway/ui_routes.py`, backed by atomic `peek_queued_device_actions` / `mark_device_actions_dispatched` in `src/roxy/tasks/store.py`) so connected `google-android-tv` devices execute actions in <50ms with zero polling traffic.
- Built standalone Android TV APK project in `android/tv-companion/` (`dev.ramprakashraja.roxy.tv`) with `RoxyTvService` (persistent auto-reconnecting `WSS /v1/ws` + offline action catch-up + boot auto-start via `BootReceiver`), `TvCommandExecutor` (`AudioManager`, media keys, `WakeScreenActivity`, `RoxyAccessibilityService` for `Home`/`Back`/`Sleep`), and a D-Pad Pure Black + Crimson Red (`#FF0000`) Leanback UI (`MainActivity`).
- Updated [docs/GOOGLE_TV_SETUP_GUIDE.md](GOOGLE_TV_SETUP_GUIDE.md) for Google TV Streamer 4K (`Android 14`) + non-CEC RCA TV software volume tips, updated `.gitignore` for Gradle build outputs, and verified `pytest` (`83 passed`) + `ruff` clean (`tests/test_module8_clients.py`).

---

## [Google TV Bridge Runner & Setup Guide (Module 11.4)] — 2026-12-17
### Added / Changed
- Upgraded `src/roxy/clients/android_tv.py` into a runnable bridge worker (`roxy-tv` in `pyproject.toml` / `python -m roxy.clients.android_tv`) with auto `adb connect` retry on disconnected errors, `normalize_adb_target`, optional Wake-on-LAN (`send_wol_packet`) before `KEYCODE_WAKEUP`, and `--connect-now` / `--once` / `--dry-run` flags.
- Synced `_control_tv` (`src/roxy/brain/builtin_tools.py`) and Tier 0 regex matching (`src/roxy/brain/local_tier0.py`) to support `home`, `back`, and `play_pause` alongside all UI Bedroom TV buttons.
- Added [docs/GOOGLE_TV_SETUP_GUIDE.md](GOOGLE_TV_SETUP_GUIDE.md), updated [docs/DEVICE_INTEGRATION_GUIDE.md](DEVICE_INTEGRATION_GUIDE.md) & `.env.example`, and verified `82 passed` (`pytest`) + `ruff` clean (`tests/test_module8_clients.py`).

---

## [Roadmap Expansion — Modules 14 & 15 Planned (Dual Calendar & OmniRoute 2.0)] — 2026-12-16
### Added / Changed
- Checked `docs/MODULES_ROADMAP.md` per `.agents/rules/03-documentation-and-logging.md` and inserted **Module 14: Unified Dual-Calendar Hub (Google Calendar + Microsoft Outlook / Teams)** (`IDEA-010`) and **Module 15: OmniRoute 2.0 Free-Tier LLM Aggregation & Cost Mesh** (`IDEA-011`) ahead of **Module 16: Optional Knowledge Bridges — Obsidian Markdown Vault Sync** (`IDEA-005`, shifted from Module 14 -> Module 16).
- Recorded architecture & placement rationale in `docs/ISSUES_AND_DECISIONS.md` (`DEC-024`), including private `.ics` + Microsoft Graph dual-mode support for University of Waterloo M365 and `1 GiB` RAM / ARM64 guardrails for OmniRoute 2.0 on the Azure `B2pts_v2` VM.

---

## [PWA Fix — Samsung Internet PNG Icons] — 2026-12-16
### Added / Changed
- Generated `src/roxy/ui/icon-192.png` and `src/roxy/ui/icon-512.png`, added them to `src/roxy/ui/manifest.webmanifest`, `index.html`, and `sw.js` (`v6`) so **Samsung Internet Browser** on Galaxy S26 Ultra generates a standalone WebAPK cleanly, and verified icon serving in `tests/test_module13_android.py`.

---

## [UI & Profile Correction — Samsung Galaxy Tab S12 Ultra] — 2026-12-16
### Added / Changed
- Updated tablet device detection in `src/roxy/ui/app.js` (`detectDevicePreset` using `navigator.maxTouchPoints > 1 && width >= 768` so large tablets running in Desktop UA mode auto-preset `tab-s12-ultra-web` instead of `omen16-web`), updated UI label in `src/roxy/ui/index.html`, bumped `sw.js` to `v5`, updated local `data/roxy_memory.db` (`Samsung Galaxy Tab S12 Ultra`), and cleaned `S11/S12` references in docs.

---

## [Module 11.1 Live Milestone — `https://roxy.ramprakashraja.dev`] — 2026-12-16
### Added / Changed
- Completed live Azure `Standard_B2pts_v2` ARM64 (`40.85.221.109`) + Caddy Let's Encrypt HTTPS/WSS deployment mapped to `https://roxy.ramprakashraja.dev` via Name.com `A` record, seeded `roxy_memory.db` into `roxy_data`, and verified live `GET /health` (`200 ok`) and `GET /ui/` (`200`). Marked `11.1` `[x]` in `docs/MODULES_ROADMAP.md`.

---

## [Module 13] — 2026-12-16
### Added / Changed
- Implemented **Native Android Companion Wrapper (TWA) & Quick Triggers**:
  - Added Digital Asset Links route `GET /.well-known/assetlinks.json` (exempt from rate limits) and `GET /v1/android/companion-config` (`src/roxy/gateway/app.py`, `src/roxy/config.py`, `.env.example`).
  - Added Bubblewrap-ready `android/twa/twa-manifest.json` for `dev.ramprakashraja.roxy` at `roxy.ramprakashraja.dev`.
  - Added native Android PWA `shortcuts` (`Voice Command`, `Crimson HUD`, `Daily Briefing`) in `src/roxy/ui/manifest.webmanifest`, `?action=` deep-link launcher (`handleLaunchAction`) in `src/roxy/ui/app.js`, and `sw.js` `v4`.
  - Added zero-LLM background poll endpoint `GET /v1/bridges/s26-ultra/poll` (sharing `_pop_s26_pending_payload` without resetting Module 12's inactivity watchdog) and documented setup in `docs/ANDROID_COMPANION_GUIDE.md` & `docs/DEVICE_INTEGRATION_GUIDE.md`.
- Logged Post-Module 13 Audit (`ISSUE-033`) in `docs/ISSUES_AND_DECISIONS.md` and added 3 tests in `tests/test_module13_android.py` (81 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 81 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Module 12] — 2026-12-16
### Added / Changed
- Implemented **Cloud Cost Guard & Inactivity Email Watchdog** (`src/roxy/tasks/watchdog.py`):
  - `InactivityWatchdog` tracks `last_user_activity_at` persistently in SQLite across real authenticated `/v1/chat`, `/v1/ws`, UI, and bridge interactions while ignoring `/health`, background pollers, and `401` errors.
  - Added `SmtplibEmailTransport` (Gmail App Password SSL/STARTTLS) and `ResendEmailTransport` with `ROXY_INACTIVITY_ALERT_DAYS=6.0` and `ROXY_INACTIVITY_COOLDOWN_HOURS=72.0` deduplication (`src/roxy/config.py`, `.env.example`).
  - Wired watchdog into FastAPI `lifespan` scheduler loop + added `GET /v1/watchdog/status` and `POST /v1/watchdog/check` (`src/roxy/gateway/app.py`).
- Marked **Module 11** `[~]` In Progress in `docs/MODULES_ROADMAP.md` (`11.1` Azure VM IP `40.85.221.109` created; holding Name.com `A` record & live rollout until passkey device is back at ~9 PM).
- Logged Post-Module 12 Audit (`ISSUE-032`) in `docs/ISSUES_AND_DECISIONS.md` and added 3 automated tests in `tests/test_module12_watchdog.py` (78 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 78 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Roadmap Update — Post-Module 11] — 2026-12-16
### Added / Changed
- Inserted **Module 12: Cloud Cost Guard & Inactivity Email Watchdog** (`IDEA-009`) right after Module 11 to alert the user by email after ~6–7 days of inactivity, shifting Android TWA (`IDEA-008`) to **Module 13** and Obsidian (`IDEA-005`) to **Module 14** (`DEC-023`).

---

## [Azure Go-Live Prep — Caddy HTTPS Sidecar] — 2026-12-16
### Added / Changed
- Added `Caddyfile` and `caddy` reverse-proxy profile (`--profile caddy`, automatic Let's Encrypt TLS/WSS on ports `80`/`443`) to `docker-compose.yml`, bound `roxy-gateway` to `127.0.0.1:8000` for tighter host isolation, and updated `docs/CLOUD_DEPLOYMENT_GUIDE.md` with Azure `B2pts_v2` + Name.com `A` record instructions.

---

## [Module 11] — 2026-12-16
### Added / Changed
- Implemented **Live Cloud Go-Live, Background Scheduler & Google Calendar OAuth2 Sync**:
  - Added `roxy_public_url`, `effective_allowed_origins`, `resolved_google_redirect_uri`, `roxy_scheduler_enabled`, `roxy_scheduler_interval_seconds`, and `roxy_google_*` OAuth settings in `src/roxy/config.py` and `.env.example`.
  - Wired FastAPI `lifespan` background proactive scheduler worker in `src/roxy/gateway/app.py` to automatically push due alarms/reminders to connected/queued devices.
  - Built `GoogleCalendarSyncService` (`src/roxy/tasks/google_calendar.py`) + `upsert_calendar_event` (`src/roxy/tasks/store.py`) + Gateway `/v1/calendar/status`, `/v1/calendar/oauth/start`, `/v1/calendar/oauth/callback`, `/v1/calendar/sync`, and UI **Connect Google** / **Sync** controls (`src/roxy/ui/index.html`, `src/roxy/ui/app.js`, `src/roxy/gateway/ui_routes.py`).
  - Promoted `httpx>=0.27.0` into runtime `dependencies` in `pyproject.toml`, expanded `docs/CLOUD_DEPLOYMENT_GUIDE.md` with Docker hosting comparison and **Name.com (`roxy.ramprakashraja.dev`)** CNAME setup, and logged Post-Module 11 Audit (`ISSUE-031`) in `docs/ISSUES_AND_DECISIONS.md`.
- Added 4 Module 11 tests in `tests/test_module11_golive.py` (74 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 74 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Pre-Module 11 — Portfolio Ingestion & Live Domain Target] — 2026-12-16
### Added / Changed
- Scraped public portfolio & project pages from `https://www.ramprakashraja.dev/` directly into gitignored local `data/roxy_memory.db` (`PersonalProfile` enrichment + 7 semantic `MemoryManager` entries covering Vector AI Scholar, Top 6 Google Student Ambassador, Best Outgoing Student at SRM IST, 10 featured/internship projects, and engineering services; zero private data committed to Git).
- Locked target live subdomain `https://roxy.ramprakashraja.dev` in `docs/MODULES_ROADMAP.md` (`11.1`).

---

## [Roadmap Update — Post-Module 10] — 2026-12-16
### Added / Changed
- Inserted **Module 11: Live Cloud Go-Live, Calendar OAuth & Fallback Providers** (`IDEA-007`) and **Module 12: Native Android Companion Wrapper (TWA) & Quick Triggers** (`IDEA-008`), shifting **Obsidian Markdown Vault Sync** (`IDEA-005`) to **Module 13 (Last)** in `docs/MODULES_ROADMAP.md`.
- Logged `DEC-022` in `docs/ISSUES_AND_DECISIONS.md` covering Modules 11–13 ordering and existing-domain subdomain (`roxy.<domain>`) vs subpath hosting guidance.

---

## [Module 10 — OLED Black Dominant & Pure Red Accent Theme] — 2026-12-16
### Added / Changed
- Refined the UI palette (`src/roxy/ui/styles.css`, `index.html`, `manifest.webmanifest`, `icon.svg`, `sw.js` `v3`) so the interface is **OLED Black (`#000000`) / matte charcoal** dominant with crisp white/zinc contrast and **pure Red (`rgb(255, 0, 0)` / `#ff0000`)** reserved cleanly as the accent color (orb ring/core, active navigation indicator, primary CTA, equalizer waves, thinking pulse).

---

## [Module 10 — Crimson Red Reactive Overhaul & Tier 0 Identity] — 2026-12-16
### Added / Changed
- Re-themed the entire ROXY Web UI & PWA (`src/roxy/ui/styles.css`, `index.html`, `icon.svg`, `manifest.webmanifest`, `sw.js` `v2`) around **pure Red (`rgb(255, 0, 0)` / `#ff0000`)** with ambient cyber-grid, cursor spotlight glow, holographic orbital rings, and live equalizer bars.
- Added interactive thinking & voice reactivity in `src/roxy/ui/app.js`: engaging in-chat `thinking-bubble` with spinner, animated neural wave bars, cycling stage labels, and elapsed timer; plus real-time microphone RMS reactivity (`--mic-level`) on the voice orb.
- Added zero-cost Tier 0 local identity (`_WHO_ARE_YOU_RE`) and capability (`_CAPABILITIES_RE`) handlers in `src/roxy/brain/local_tier0.py` so questions like *"Who are you?"* and *"What can you do?"* answer in `<5ms` and `0` Gemini tokens without affecting `"who am i"`.
- Added `test_tier0_instant_roxy_identity_and_pure_red_theme` in `tests/test_module10_ui.py` (70 total tests) and logged `ISSUE-030` in `docs/ISSUES_AND_DECISIONS.md`.

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 70 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Module 10] — 2026-12-16
### Added / Changed
- Built the dark, responsive **Cross-Device Web UI & Installable PWA** (`src/roxy/ui/`: `index.html`, `styles.css`, `app.js`, `manifest.webmanifest`, `sw.js`, `icon.svg`) adapting cleanly across **Samsung S26 Ultra** (bottom-thumb mobile view), **Galaxy Tab S11/S12 Ultra** (2-pane + Nightstand/Desk **Jarvis HUD** overlay), and **HP OMEN 16** (3-column workstation layout with `Alt+R` voice shortcut).
- Added `src/roxy/gateway/ui_routes.py` (`register_ui_routes`) and wired into `src/roxy/gateway/app.py`: `/ui/` static serving (redirecting `/` -> `/ui/`), `/v1/ui/bootstrap`, `/v1/ui/persona`, `/v1/ui/reminders`, `/v1/ui/deals`, `/v1/ui/tv`, `/v1/ui/memories`, `/v1/ui/profile` (strict `local_only` & `private_local_notes` redaction), and `/v1/ui/history/clear`.
- Added pure-JS 16kHz PCM16 WAV mic capture, XSS-safe Markdown/code renderer, WebSocket reconnect queue, clickable Tier 2 confirmation cards, Libby ↔ Ava quick toggle, Barge-In stop control, and WS `voice_turn` transcript echo (`src/roxy/gateway/app.py`).
- Updated `pyproject.toml` `[tool.setuptools.package-data]` to package `roxy/ui/*` and documented Post-Module 10 Audit (`ISSUE-029`) in `docs/ISSUES_AND_DECISIONS.md`.
- Added 4 UI, PWA, auth, privacy, and WebSocket transcript tests in `tests/test_module10_ui.py` (69 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 69 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Roadmap Update — Post-Module 9] — 2026-12-16
### Added / Changed
- Reviewed `docs/MODULES_ROADMAP.md` and inserted **Module 10: Cross-Device Interactive UI & Installable PWA** (`IDEA-006`) for Phone (S26 Ultra), Tablet (Galaxy Tab Ultra), and Laptop (HP OMEN 16), shifting **Obsidian Markdown Vault Sync** (`IDEA-005`) to **Module 11**.
- Documented placement and PWA-first cross-device UI architecture plan in `docs/ISSUES_AND_DECISIONS.md` (`DEC-021`) and `docs/IDEAS_AND_FUTURE_MODULES.md`.

---

## [Module 9] — 2026-12-16
### Added / Changed
- Added container & cloud deployment files: `Dockerfile` (non-root `roxy` user, `/app/data` persistence, `/health` check), `.dockerignore` (excludes `.env` & `data/`), `docker-compose.yml` (with optional `cloudflared` tunnel profile), and `docs/CLOUD_DEPLOYMENT_GUIDE.md`.
- Added `OpenAICompatibleLLMClient` and `FallbackLLMClient` (`src/roxy/brain/llm_client.py`) wired into `RoxyBrain` (`src/roxy/brain/engine.py`) and `RoxySettings` (`src/roxy/config.py`, `.env.example`) for optional free/open-weight cloud providers (e.g., Groq/OpenRouter).
- Added `SlidingWindowRateLimiter` (`src/roxy/gateway/ratelimit.py`), `rotate_device_token` (`src/roxy/gateway/registry.py`), `POST /v1/devices/{device_id}/rotate`, strict `ROXY_ENV=production` `ROXY_GATEWAY_ADMIN_KEY` enforcement, and configurable `CORSMiddleware` in `src/roxy/gateway/app.py`.
- Audited and closed all remaining `OPEN` issues (`ISSUE-001`, `ISSUE-002`, `ISSUE-004`, `ISSUE-005`, `ISSUE-006`, `ISSUE-015`) and logged `DEC-020` in `docs/ISSUES_AND_DECISIONS.md`.
- Added 4 Module 9 hardening, rotation, rate-limit, and fallback LLM tests in `tests/test_module9_hardening.py` (65 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 65 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Module 8] — 2026-12-16
### Added / Changed
- Built `src/roxy/clients/` package:
  - `sdk.py`: Reusable lightweight `RoxyDeviceClient` HTTP client SDK for device bridges.
  - `android_tv.py`: `AndroidTVAdapter` mapping ROXY TV intents (`on`/`off`/`play`/`pause`/`mute`/`volume_up`/`volume_down`) to allowlisted `adb shell input keyevent` commands without `shell=True`.
  - `windows_laptop.py`: Minimal-footprint `WindowsLaptopClient` for HP OMEN 16 with `safe_open_url` scheme validation.
- Built `src/roxy/gateway/bridges.py` and wired 4 bridge endpoints into `src/roxy/gateway/app.py`:
  - `POST /v1/bridges/echo-dot` (Alexa Skills Kit v1.0 `LaunchRequest`/`IntentRequest`/`SessionEndedRequest` + simple utterance webhook, fast-tier pinned for Alexa's 8s timeout).
  - `POST /v1/bridges/rayban-meta` (text/WAV audio -> VAD -> Brain -> MP3 `audio_base64` with priority `100` bedroom arbitration).
  - `POST /v1/bridges/s26-ultra` (single-round-trip mobile companion returning reply, optional MP3 audio, pending proactive notifications, and confirmed phone call actions).
  - `GET /v1/bridges/contracts` + `docs/DEVICE_INTEGRATION_GUIDE.md`.
- Added 4 comprehensive device bridge, dedup, ADB safety, and SDK tests in `tests/test_module8_clients.py` (61 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 61 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Module 7] — 2026-12-16
### Added / Changed
- Built `src/roxy/tasks/` package (`store.py`, `scheduler.py`, `web_deals.py`):
  - `DailyTaskStore` (sharing SQLite connection + `RLock`): persistent alarms/reminders/timers (`parse_natural_trigger_time`, daily/weekday repeating schedules), calendar events, price/deal watchlist, and device action queue (`google-android-tv`, `samsung-s26-ultra`).
  - `ProactiveTaskScheduler` + zero-token `build_daily_briefing` combining calendar, alarms, deals, and personal goals.
  - `DuckDuckGoWebSearch` / `WebSearchClient` (zero-API-key web search), `DealHunter` (Waterloo food promos, Marketplace, eBay auctions, legal free games/streaming), and deterministic `compare_unit_prices` calculator.
- Added 12 Module 7 tools to `src/roxy/brain/builtin_tools.py` including Tier 2 confirmation-gated `place_phone_call` (with nickname/relationship resolution from `PersonalProfile`) and `control_tv`.
- Added 0-token Tier 0 shortcuts (`turn on/off tv`, `pause/mute tv`, `set alarm/timer/reminder`, `list my alarms`, `daily briefing`, `list my deals`) in `src/roxy/brain/local_tier0.py`, wired `tasks` + `web_search` + `deal_hunter` into `RoxyBrain`, added `POST /v1/scheduler/tick` & `GET /v1/devices/{device_type}/actions` in `src/roxy/gateway/app.py`, and added `/tasks` + `/deals` in `src/roxy/cli.py`.
- Added 5 Module 7 & Post-Module 7 Audit tests in `tests/test_module7_tasks.py` (57 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 57 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Module 6 — Favorite Voice Toggle Update] — 2026-12-16
### Added / Changed
- Pinned user's auditioned favorites (`british_playful` Libby and `american_warm` Ava) in `FAVORITE_VOICE_PRESETS` (`src/roxy/voice/tts.py`), updated default preset to `british_playful`, and added `/voice swap` (CLI) + `POST /v1/voice/presets/toggle` (Gateway) for instant switching between Libby and Ava.

---

## [Module 6] — 2026-12-16
### Added / Changed
- Added `edge-tts>=7.0.0` to `pyproject.toml` and Voice Pipeline settings to `src/roxy/config.py` and `.env.example`.
- Built `src/roxy/voice/` package:
  - `vad.py`: Pure-Python PCM16/WAV `VoiceActivityDetector` filtering silence/ambient noise before STT (`0` Python 3.13 `audioop` dependency).
  - `stt.py`: `VoiceTranscriber` with VAD gating and pluggable `GeminiAudioSTT` (zero extra API keys), `GroqWhisperSTT` (optional free-tier Whisper), and `MockSTTProvider`.
  - `tts.py`: `EdgeTTSProvider` (\$0 neural voices) with 6 auditionable female accent presets (`british_soft`, `british_playful`, `american_warm`, `american_expressive`, `australian_smooth`, `indian_warm`), format negotiation, and bounded `TTSAudioCache`.
  - `pipeline.py`: `clean_for_speech`, `split_speakable_sentences`, `BargeInController`, and sentence-by-sentence streaming `VoicePipeline`.
- Integrated voice endpoints into `src/roxy/gateway/app.py` (`GET /v1/voice/presets`, `POST /v1/voice/presets/select`, `POST /v1/voice/speak`, `POST /v1/voice/transcribe`, and `WS /v1/ws` `voice_turn` + `barge_in` cancellation) and `src/roxy/gateway/schemas.py`.
- Added `/voice presets|accent|speak|audition` with native Windows MP3 playback (`winmm`) in `src/roxy/cli.py`.
- Added 5 Module 6 & Post-Module 6 Audit tests in `tests/test_module6_voice.py` (52 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 52 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.
- Verified live `EdgeTTSProvider` synthesis producing valid MP3 audio for `british_soft` (24,336 bytes) and `american_warm` (21,024 bytes).

---

## [Module 5] — 2026-12-16
### Added / Changed
- Added `fastapi>=0.115.0`, `uvicorn[standard]>=0.30.0`, and `httpx>=0.27.0` (`dev`) to `pyproject.toml` with `roxy-server` entrypoint (`roxy.gateway.app:run_server`), plus Gateway config settings in `src/roxy/config.py` and `.env.example`.
- Built `src/roxy/gateway/` package:
  - `schemas.py`: Unified `GatewayMessageRequest`, `GatewayMessageResponse`, `DeviceRegistrationRequest`, `DeviceInfo`, `ProactiveNotificationRequest`, and `ProactivePushResult`.
  - `registry.py`: SQLite-backed `DeviceRegistryStore` storing SHA-256 hashed per-device Bearer tokens (constant-time `hmac.compare_digest` verification) and an offline `proactive_queue` flushed automatically upon WebSocket reconnect.
  - `arbitrator.py`: `DeviceContextArbitrator` with configurable device priorities (`rayban-meta` -> `samsung-s26-ultra` -> `windows-laptop` -> `echo-dot` -> `google-android-tv`), explicit reply-target routing, and short-window same-room utterance deduplication (essential when all devices share `bedroom`).
  - `connections.py`: Race-safe WebSocket `ConnectionManager` supporting live JSON delivery, cross-device forwarding, and clean disconnect/revocation handling.
  - `app.py`: FastAPI REST + WebSocket Gateway (`/health`, `/v1/devices/register`, `/v1/devices`, `/v1/devices/{id}`, `/v1/chat`, `/v1/usage`, `/v1/notifications/push`, `/v1/notifications/pending`, `WS /v1/ws`) with `asyncio.Lock` + `anyio.to_thread.run_sync` brain serialization.
- Added 4 comprehensive Gateway REST/WebSocket/security/dedup tests in `tests/test_module5_gateway.py` (47 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 47 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Module 4 — Prompt & Bullet-Import Fix] — 2026-12-16
### Fixed
- Replaced strict JSON-export Gemini prompt with a conversational plain-English bullet-summary prompt (`build_gemini_export_prompt`) after consumer Gemini refused JSON data-export phrasing (`ISSUE-023`).
- Added deterministic 0-token bulleted-summary parser (`_parse_bullet_summary`) in `src/roxy/personal/onboarding.py` so both plain-English Gemini replies and JSON import seamlessly.
- Added `test_plain_english_bullet_summary_imports_cleanly_at_zero_cost` (43 total tests).

---

## [Module 4] — 2026-12-16
### Added / Changed
- Built `src/roxy/personal/` package (`schema.py`, `onboarding.py`, `context.py`, `service.py`):
  - Structured `PersonalProfile` across `identity`, `schedule`, `people`, `preferences`, `goals`, `devices`, `boundaries`, `extra_notes`, and `private_local_notes`.
  - One-shot Gemini export prompt generator (`build_gemini_export_prompt`), resilient markdown/JSON importer (`extract_json_payload`), non-destructive merger (`merge_personal_profiles`), and gap finder (`find_missing_profile_fields`) so ROXY only asks what Gemini didn't know.
  - Token-efficient `PersonalContextSelector` injecting only tiny core anchor + turn-relevant slices while strictly blocking `local_only` and `private_local_notes` from cloud prompts.
  - Zero-cost Tier 0 personal lookups (`"who am i?"`, `"what is my name?"`, `"where do I live?"`, `"what's my schedule?"`, `"what are my goals?"`, `"what are my devices?"`, `"who is <person>?"`).
- Integrated `PersonalProfileService` into `RoxyBrain`, `ToolContext`, `builtin_tools.py` (`update_personal_profile`, `get_personal_profile`), `local_tier0.py`, `router.py`, and `cli.py` (`/profile gemini-prompt|import|onboard|show|set|export|wipe`).
- Added 5 Module 4 & Post-Module 4 Audit tests in `tests/test_module4_personal.py` (42 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 42 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.

---

## [Module 3] — 2026-12-16
### Added / Changed
- Added **Module 10 (Optional Knowledge Bridges — Obsidian Markdown Vault Sync)** to `docs/MODULES_ROADMAP.md` (`IDEA-005`, `DEC-012`), keeping Modules 3 & 4 strictly database-native.
- Built `src/roxy/memory/` package (`store.py`, `embeddings.py`, `manager.py`):
  - Thread-safe `SQLiteMemoryStore` with WAL mode (`conversation_turns`, `user_preferences`, `session_state`, `memories`).
  - Zero-cost deterministic `LocalHashedEmbedder` (BLAKE2b feature hashing + lexical overlap hybrid scoring) plus optional `GeminiEmbedder`.
  - `MemoryManager` with cross-device turn persistence, active device/room tracking, preference persistence, deduplicated long-term `remember`, `recall`, `edit_memory`, and soft/hard `forget_memory`.
- Integrated unified memory into `RoxyBrain` (`src/roxy/brain/engine.py`), `ToolContext`, `builtin_tools.py` (`remember_memory`, `recall_memories`, and Tier 2 confirmation-gated `forget_memory`), `local_tier0.py` (0-token `"remember that ..."` and `"what do you remember..."`), `router.py`, `config.py`, `.env.example`, and `cli.py` (`/memory`, `/device`).
- Added 7 Module 3 & Post-Module 3 Audit tests in `tests/test_module3_memory.py` (37 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 37 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.
- Live cross-device persistence test confirmed S26 Ultra -> SQLite -> Android TV continuity with 0-token Tier 0 memory storage and cross-restart recall.

---

## [Roadmap & Rules Update] — 2026-12-16
### Added / Changed
- Added mandatory **Smart Roadmap Placement** rule to `.agents/rules/03-documentation-and-logging.md` requiring a full review of `docs/MODULES_ROADMAP.md` titles and dependencies before logging any new feature/idea, inserting or nesting it in the optimal order.
- Logged `IDEA-004` (**Personal Customization & User Identity Onboarding**) in `docs/IDEAS_AND_FUTURE_MODULES.md` and inserted it as **Module 4** in `docs/MODULES_ROADMAP.md` (after Module 3 Unified Memory and before Module 5 Device Gateway), shifting Gateway -> Module 5, Voice -> Module 6, Everyday Tasks -> Module 7, Device Clients -> Module 8, and Cloud Deployment -> Module 9.
- Documented placement rationale in `docs/ISSUES_AND_DECISIONS.md` (`DEC-011`) and aligned cross-references across `IDEA-001`..`IDEA-004`.

---

## [Module 2] — 2026-12-16
### Added / Changed
- Reordered roadmap per user priority to promote Inference Optimization to **Module 2** (`docs/MODULES_ROADMAP.md`), shifting Memory -> Module 3, Gateway -> Module 4, Voice -> Module 5, Everyday Tasks -> Module 6, Device Clients -> Module 7, Cloud Deployment & Final Audit -> Module 8.
- Added **Tier 0 Zero-API Local Handlers** (`src/roxy/brain/local_tier0.py`) handling greetings, pleasantries, farewells, time/date, system status, instant honorific updates, and safe AST-bounded math at 0 tokens (<1ms) while keeping ROXY's persona.
- Added **Normalized TTL+LRU Response Cache** (`src/roxy/brain/cache.py`) keyed by normalized query + persona (`honorific`, `flirt_level`, `response_mode`), automatically skipping time-sensitive or tool-backed queries.
- Added **Prompt & Tool Schema Diet** across `src/roxy/brain/persona.py`, `src/roxy/brain/router.py`, `src/roxy/brain/llm_client.py`, and `src/roxy/config.py`: compact fast-tier prompt, conditional tool schema attachment (`HybridRouter.needs_tools`), and `max_output_tokens` bounds.
- Added **Usage Telemetry & Daily Token Budget** (`src/roxy/brain/usage.py`) + `/usage` and `/cache clear` commands in `src/roxy/cli.py`.
- Added 7 Module 2 & Post-Module 2 Audit tests in `tests/test_module2_cost_cascade.py` (30 total tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — 30 passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 errors.
- Live benchmark verified `"hi"` (0.01ms, 0 tokens), `"what time is it?"` (0.07ms, 0 tokens), `"what is 245 * 18?"` (0.19ms, 0 tokens), pure Q&A (852.3ms, 211 tokens down from ~652), and cache repeat (0.01ms, 0 tokens).

---

## [Module 1 — Post-Module Audit & Rules Update] — 2026-12-16
### Added
- Added mandatory **Post-Module Issue Audit & Verification** rule to `.agents/rules/02-workflow-and-modules.md` and `AGENTS.md`.
- Logged `IDEA-003` (Cost-Optimized Inference Cascade to minimize Gemini credit usage) in `docs/IDEAS_AND_FUTURE_MODULES.md` and linked it to `docs/MODULES_ROADMAP.md` (`7.3`) and `ISSUE-005`.
- Hardened `src/roxy/brain/engine.py`, `src/roxy/brain/router.py`, and `src/roxy/cli.py` against all uncovered Module 1 edge cases (`ISSUE-010` through `ISSUE-014`): reasoning->fast automatic fallback, graceful cloud failure handling, strict alternating user/model turns in tool loops, mixed Tier 1 + Tier 2 batch reporting, explicit stale confirmation cancellation, tighter cost-saving router heuristics, and punctuation-only input rejection.
- Added 8 audit tests in `tests/test_module1_audit.py` (23 total unit tests).

### Verification
- `.\.venv\Scripts\python.exe -m pytest -v` — all 23 tests passed.
- `.\.venv\Scripts\ruff.exe check src tests` — 0 lint errors.

---

## [Module 1] — 2026-12-16
### Added
- Set up Python 3.11+ package structure (`pyproject.toml`, `src/roxy/`) with `google-genai`, `pydantic-settings`, `python-dotenv`, `rich`, `pytest`, and `ruff`.
- Implemented validated `.env` runtime configuration in `src/roxy/config.py` (`RoxySettings`) and updated `.env.example` with routing and persona defaults.
- Implemented `HybridRouter` (`src/roxy/brain/router.py`) routing simple/quick commands to `gemini-3.5-flash-lite` (Fast Tier) and planning/coding/multi-part requests to `gemini-3.6-flash` (Reasoning Tier).
- Implemented `PersonaProfile` and `build_system_prompt` (`src/roxy/brain/persona.py`) delivering ROXY's loyal, admiring, playfully flirtatious female persona with configurable honorific (`"Sir"` by default, changeable anytime), flirt level (`off`/`subtle`/`playful`), response mode (`conversational`/`concise`), and strict anti-sycophancy honesty guardrails.
- Implemented `ToolRegistry`, `ActionTier` (`TIER_1_AUTO`, `TIER_2_CONFIRM`), and starter built-in tools (`src/roxy/brain/tools.py`, `src/roxy/brain/builtin_tools.py`), including live honorific switching and Tier 2 confirmation gating.
- Implemented `GeminiLLMClient` (`src/roxy/brain/llm_client.py`), `RoxyBrain` orchestrator (`src/roxy/brain/engine.py`), and interactive terminal CLI (`src/roxy/cli.py`).
- Added 15 deterministic unit tests across `tests/test_config.py`, `tests/test_router.py`, `tests/test_persona.py`, `tests/test_tools_and_safety.py`, and `tests/test_engine.py`.

### Verification
- All 15 unit tests passed via `.\.venv\Scripts\python.exe -m pytest -v`.
- `ruff check src tests` passed with 0 errors.
- Verified live Google AI Studio end-to-end execution across Fast & Reasoning models, Tier 1 auto tool calls, and Tier 2 confirmation gating.

---

## [Module 0] — 2026-12-16
### Added
- Created `AGENTS.md` and `.agents/rules/` (`01-project-and-architecture.md`, `02-workflow-and-modules.md`, `03-documentation-and-logging.md`, `04-security-and-secrets.md`) to enforce long-term project, workflow, documentation, Git, and security standards.
- Created `docs/MODULES_ROADMAP.md` breaking the entire ROXY system into 8 cohesive category modules (Module 0 through Module 7) with subparts.
- Created `docs/ISSUES_AND_DECISIONS.md` documenting initial architectural decisions (Hub-and-Spoke, Hybrid Cloud-First compute, Modular Voice pipeline, Safety Tiers) and logging all anticipated common issues (`ISSUE-001` through `ISSUE-007`) for tracking and post-build resolution.
- Created `docs/IDEAS_AND_FUTURE_MODULES.md` to capture future ideas and feature requests.
- Added `.gitignore`, `.env` (local secret storage, untracked), `.env.example`, and `README.md`.
- Initialized Git repository on `main` branch and linked remote `https://github.com/RamprakashRP/ROXY.git`.

### Verification
- Verified `.env` is ignored by Git and never staged before committing.
- Verified Module 0 files pushed cleanly to `origin main`.
