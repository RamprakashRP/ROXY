# ROXY — Changelog

All notable changes to the ROXY project are documented in this file.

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
