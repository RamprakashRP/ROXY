---
description: Mandatory documentation rules for Changelog, Issues & Decisions Log, and Future Ideas Backlog.
---

# Documentation & Logging Rules

Every piece of work must be documented clearly enough that anyone (including the user months later) can understand the project's state, history, and reasoning from the docs alone.

## 1. Changelog (`docs/CHANGELOG.md`)
- Log every noteworthy change, new file/module, architectural shift, or dependency addition.
- Include the date, module reference, summary of changes, and verification performed.

## 2. Issues & Decisions Log (`docs/ISSUES_AND_DECISIONS.md`)
- **Every issue encountered** (bugs, hardware limits, latency spikes, API errors, design tradeoffs) MUST be logged immediately with status `OPEN` or `RESOLVED`.
- **Every architectural/technical decision** (choice of language, framework, model, database, file layout, communication protocol) MUST be recorded with:
  1. **Context / Problem**
  2. **Options Considered** (all realistic alternatives)
  3. **Chosen Path & Why** (exact reasons we picked this method/module/language/model/file)
- When an `OPEN` issue is solved later, update its entry to `RESOLVED` with:
  - Root cause
  - Options considered for the fix
  - Final solution implemented and why

## 3. Ideas & Future Modules Log (`docs/IDEAS_AND_FUTURE_MODULES.md`)
- Whenever the user shares a new idea, device capability, or feature request for later, log it immediately in `docs/IDEAS_AND_FUTURE_MODULES.md` with:
  - Idea description
  - Suggested target module (or proposed new module)
  - Dependencies / notes
- Do not derail the current module unless the user explicitly asks to prioritize it now.
