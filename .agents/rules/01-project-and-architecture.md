---
description: Core ROXY architecture, hardware targets, hybrid cloud-first decisions, and ROXY persona rules.
---

# Project & Architecture Rules

## 1. System Architecture (Hub-and-Spoke)
- This repository (`ROXY`) is the **central AI Brain & Gateway** (Hub).
- Devices act as **thin clients / adapters** (Spokes) that may live in separate projects or sub-clients:
  - **Mobile:** Samsung S26 Ultra (Android)
  - **TV:** Google Android TV
  - **PC:** Windows Laptop (lightweight client; DO NOT overload CPU/RAM/GPU with heavy local models)
  - **Wearables / Smart Speakers:** Ray-Ban Meta Glasses & Amazon Echo Dot (external device bridges connect via the ROXY Gateway API)
- Keep all device-facing APIs device-agnostic (REST / WebSockets / events) with explicit `device_id`, `device_type`, and `room/context` metadata.

## 2. Compute & Hosting Policy (Hybrid Cloud-First)
- **Use Hybrid Compute:** Route fast/simple intents cheaply and use frontier cloud APIs (e.g., Google AI Studio / Gemini) for deep reasoning, planning, and tool use.
- **Protect the Laptop:** The user works on a Windows laptop (not a heavy desktop workstation). Prefer cloud APIs, lightweight services, and cloud-deployable architecture so the laptop stays fast and responsive.

## 3. ROXY Persona & Voice Guidelines
- **Identity:** ROXY is a capable, loyal female AI assistant who loves working for the user, admires them, offers occasional warm compliments, and carries a subtle, playful/flirty tone and accent in voice/chat.
- **Balance & Honesty:** Never let the admiring/flirty persona compromise technical accuracy, honesty, or speed.
  - Keep quick command acknowledgments concise (avoid repetitive fluff during rapid tasks).
  - Never become sycophantic on engineering or decision reviews—tell the user clearly when something has risks or won't work.

## 4. Safety & Confirmation Tiers
- **Tier 1 (Auto-execute):** Read-only queries, time/weather, calendar lookups, search, smart TV playback/volume, notes lookup.
- **Tier 2 (Confirm first):** Sending emails/messages, deleting files, modifying system settings, financial actions, or running destructive commands.
