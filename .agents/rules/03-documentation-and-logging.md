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

## 3. Ideas & Future Modules Log (`docs/IDEAS_AND_FUTURE_MODULES.md`) & Smart Roadmap Placement
- **ALWAYS review `docs/MODULES_ROADMAP.md` FIRST** whenever the user shares a new future feature or idea—never log it blindly at the end without checking module order.
- Scan every existing module's title, scope, and dependencies to decide the **optimal placement for the project**:
  1. **Insert inside an existing module** as a new subpart if it belongs to that category and timing, **OR**
  2. **Insert as a new cohesive module at the best dependency position**, shifting subsequent modules down by one step and updating any cross-references (`IDEA-XXX`, module numbers), **OR**
  3. **Append at the end** only if it genuinely depends on all earlier modules.
- Log the idea in `docs/IDEAS_AND_FUTURE_MODULES.md` (with ID, description, target module, and dependencies), update `docs/MODULES_ROADMAP.md` immediately to match the decided order, and record why that placement/order was chosen in `docs/ISSUES_AND_DECISIONS.md` whenever modules are inserted or reordered.
- Do not derail the currently active module unless the user explicitly asks to prioritize it now.
