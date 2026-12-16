# ROXY — Ideas & Future Modules Backlog

Whenever a new idea, capability, or device integration comes up, log it here so it isn't forgotten and can be scheduled cleanly into future modules without derailing current work.

---

## Backlog Queue

### IDEA-001 — User's Daily Everyday Tasks List (Pending Input)
- **Logged:** 2026-12-16 (Module 0)
- **Target Module:** Module 5 (Everyday Tasks & Daily Automation Suite)
- **Description:** User will provide their custom list of everyday tasks/features once the foundational modules (Module 0–4) are ready or as we prioritize them one by one.
- **Status:** Waiting on user's feature list.

### IDEA-002 — ROXY Voice Options Menu for Module 4 Selection
- **Logged:** 2026-12-16 (Module 1)
- **Target Module:** Module 4 (Voice Pipeline — STT, Custom ROXY TTS & Streaming)
- **Description:** User wants a soft, devoted, slightly submissive, subtly flirty English-speaking female voice for ROXY and requested clear options to choose from when we reach Module 4 (voice timbre, accent—e.g. soft British/Neutral/warm American, speaking pace, TTS provider tradeoffs like ElevenLabs vs Cartesia vs Gemini Live/local options, and wake-word/barge-in behavior).
- **Status:** Scheduled for Module 4 decision gate.

### IDEA-003 — Cost-Optimized Inference Cascade (Minimize Gemini API Credit Usage)
- **Logged:** 2026-12-16 (Post-Module 1 Audit)
- **Target Module:** Module 7 (Hardening & Cost Guardrails) + incremental adoption across Modules 3–6
- **Description:** Minimize Gemini API credit spending by using frontier Gemini models **only** when cheaper/free/deterministic resources are not enough:
  - **Tier 0 (Zero API Cost):** Deterministic intent handlers, regex/rule commands (time, timers, status, TV pause/volume, cached responses, quick math) executed directly without calling an LLM.
  - **Tier 1 (Ultra-Low-Cost / Free-Tier Models):** Lightweight open/free-tier or lowest-cost models (e.g. Gemma on AI Studio free tier, Groq/local lightweight fallback if desired, or `gemini-3.5-flash-lite` with tight token caps) for everyday conversational replies and simple tool routing.
  - **Tier 2 (Frontier Reasoning — Last Resort):** Escalate to stronger Gemini reasoning models only when Tier 0/1 cannot handle complex planning, coding, or deep synthesis.
  - **Prompt & Context Diet:** Compact tool schemas, strict `max_output_tokens`, prompt caching, and daily/monthly token budget enforcement.
- **Status:** Scheduled in Roadmap (linked to `ISSUE-005`).

---

## How New Ideas Are Added
When you share a new idea in chat, we will log it here with:
- **ID:** `IDEA-XXX`
- **Logged Date & Context**
- **Suggested Target Module** (or proposed new Module)
- **Description & Notes**
- **Status:** `Backlog` / `Scheduled in Module X` / `Implemented`
