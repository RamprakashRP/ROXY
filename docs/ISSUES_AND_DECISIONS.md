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

---

## Part 2: Tracked Issues (Common Anticipated Issues & Live Bugs)

> All common architectural risks identified during Module 0 planning are logged below as `OPEN` so we systematically verify and resolve every one of them as modules are completed.

### ISSUE-001 — End-to-End Voice Latency ("Jarvis Lag")
- **Status:** `OPEN` (Logged in Module 0; target resolution in Module 4 & Module 7)
- **Description:** Sequential STT → LLM → TTS without streaming can easily take 3–6 seconds, breaking natural conversation.
- **Planned Mitigation / Options to Evaluate:**
  - Sentence-level streaming from LLM into TTS.
  - Fast VAD endpointing (detecting end-of-speech quickly).
  - Pre-warmed WebSocket connections and fast Gemini Flash routing for simple queries.
- **Resolution:** *Pending.*

### ISSUE-002 — Audio Collisions, Echo Cancellation & Barge-In
- **Status:** `OPEN` (Logged in Module 0; target resolution in Module 4 & Module 6)
- **Description:** Multiple mics in the same room (Samsung S26 Ultra, Echo Dot, Laptop, Ray-Ban Meta) can trigger simultaneously, or ROXY's mic may pick up her own TTS voice output.
- **Planned Mitigation / Options to Evaluate:**
  - Client-side AEC (Acoustic Echo Cancellation) / pause-mic-during-TTS or hardware barge-in detection.
  - Device proximity/active-session arbitration in the Gateway (Module 3).
- **Resolution:** *Pending.*

### ISSUE-003 — Multi-Device Context & Target Routing Ambiguity
- **Status:** `OPEN` (Logged in Module 0; target resolution in Module 3 & Module 6)
- **Description:** Ambiguous commands like *"pause it"* or *"turn up the volume"* depend on which device/room the user is currently interacting with (Android TV vs. Phone vs. Laptop).
- **Planned Mitigation / Options to Evaluate:**
  - Mandatory `device_id`, `device_type`, and `room` metadata on every Gateway request.
  - Active-context tracking in short-term memory (Module 2).
- **Resolution:** *Pending.*

### ISSUE-004 — Persona Fatigue & Sycophancy Bias
- **Status:** `OPEN` (Logged in Module 0; target resolution in Module 1)
- **Description:** Configuring ROXY to admire and flirt with the user can cause excessive verbosity during quick tasks or make the LLM agree with flawed ideas instead of giving honest feedback.
- **Planned Mitigation / Options to Evaluate:**
  - Separate persona tone rules from factual/tool reasoning.
  - Dynamic verbosity/tone modes (e.g., concise mode for quick smart-home commands vs. conversational mode for chat).
  - Explicit anti-sycophancy rule in ROXY's system prompt.
- **Resolution:** *Pending.*

### ISSUE-005 — Cloud API Cost Creep & Always-On Audio Streaming Waste
- **Status:** `OPEN` (Logged in Module 0; target resolution in Module 4 & Module 7)
- **Description:** Streaming continuous background audio to cloud STT or calling expensive TTS/LLM models for noise/silence/trivial phrases can spike API bills.
- **Planned Mitigation / Options to Evaluate:**
  - Local/client-side VAD before streaming audio to STT.
  - Hybrid router using cheap/fast Gemini Flash for routing and simple commands.
  - Per-day/month token and character usage tracking & alerts.
- **Resolution:** *Pending.*

### ISSUE-006 — Cross-Device Auth & Secure Remote Access
- **Status:** `OPEN` (Logged in Module 0; target resolution in Module 3 & Module 7)
- **Description:** Exposing a personal assistant capable of accessing private data and device controls over the internet carries high security risk if endpoints are weak.
- **Planned Mitigation / Options to Evaluate:**
  - HTTPS/WSS + per-device Bearer tokens + optional Tailscale/Cloudflare Access.
  - Strict Tier 2 confirmation before sensitive actions.
- **Resolution:** *Pending.*

### ISSUE-007 — Platform Constraints on Smart TV, Echo Dot & Ray-Ban Meta Bridges
- **Status:** `OPEN` (Logged in Module 0; target resolution in Module 6)
- **Description:** Google Android TV, Echo Dot, and Ray-Ban Meta have different payload formats, timeout limits, and media restrictions compared to a custom Android/Windows app.
- **Planned Mitigation / Options to Evaluate:**
  - Keep ROXY's Gateway protocol clean and build lightweight per-device adapters so platform quirks stay isolated from the core brain.
- **Resolution:** *Pending.*
