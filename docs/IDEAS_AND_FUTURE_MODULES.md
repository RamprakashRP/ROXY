# ROXY — Ideas & Future Modules Backlog

Whenever a new idea, capability, or device integration comes up, log it here so it isn't forgotten and can be scheduled cleanly into future modules without derailing current work.

---

## Backlog Queue

### IDEA-001 — User's Daily Everyday Tasks List (Pending Input)
- **Logged:** 2026-12-16 (Module 0)
- **Target Module:** Module 6 (Everyday Tasks & Daily Automation Suite)
- **Description:** User will provide their custom list of everyday tasks/features once the foundational modules are ready or as we prioritize them one by one.
- **Status:** Waiting on user's feature list.

### IDEA-002 — ROXY Voice Options Menu for Module 5 Selection
- **Logged:** 2026-12-16 (Module 1)
- **Target Module:** Module 5 (Voice Pipeline — STT, Custom ROXY TTS & Streaming)
- **Description:** User wants a soft, devoted, slightly submissive, subtly flirty English-speaking female voice for ROXY and requested clear options to choose from when we reach Module 5 (voice timbre, accent—e.g. soft British/Neutral/warm American, speaking pace, TTS provider tradeoffs like ElevenLabs vs Cartesia vs Gemini Live/local options, and wake-word/barge-in behavior).
- **Status:** Scheduled for Module 5 decision gate.

### IDEA-003 — Cost-Optimized Inference Cascade (Minimize Gemini API Credit Usage)
- **Logged:** 2026-12-16 (Post-Module 1 Audit)
- **Target Module:** **Completed in Module 2** (with optional free/open-weight cloud provider plug-in scheduled in Module 8.3)
- **Description:** Minimize Gemini API credit spending by using frontier Gemini models **only** when deterministic/free/lightweight resources are not enough:
  - **Tier 0 (Zero API Cost):** Deterministic local handlers for greetings, time/date, status, honorific updates, safe math, and TTL response cache — **0 Gemini tokens spent**.
  - **Tier 1 (Token-Diet Fast Tier):** Compact system prompt, conditional tool injection, and `max_output_tokens` caps on `gemini-3.5-flash-lite`.
  - **Tier 2 (Frontier Reasoning — Last Resort):** Escalate to `gemini-3.6-flash` only when Tier 0/1 cannot handle complex planning, coding, or deep synthesis.
  - **Budget Guardrail:** Track daily spend vs. savings and enforce configurable `ROXY_DAILY_TOKEN_BUDGET`.
- **Status:** Implemented in Module 2 (optional open-weight cloud provider plug-in queued in Module 8.3).

---

## How New Ideas Are Added
When you share a new idea in chat, we will log it here with:
- **ID:** `IDEA-XXX`
- **Logged Date & Context**
- **Suggested Target Module** (or proposed new Module)
- **Description & Notes**
- **Status:** `Backlog` / `Scheduled in Module X` / `Implemented`
