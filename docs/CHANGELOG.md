# ROXY — Changelog

All notable changes to the ROXY project are documented in this file.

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
