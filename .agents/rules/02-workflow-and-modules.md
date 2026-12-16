---
description: Module-by-module execution discipline, cohesive module grouping, and Git commit/push workflow.
---

# Workflow, Modules & Git Discipline

## 1. Module-by-Module Execution
- Work strictly **one module at a time** as tracked in `docs/MODULES_ROADMAP.md`.
- Do **not** jump ahead to build the whole project in one go.
- Group related small tasks into cohesive **category modules** with subparts, and complete all subparts of the active module together cleanly before moving to the next module.
- Before starting a new module (or when adding user features), review `docs/MODULES_ROADMAP.md` and `docs/IDEAS_AND_FUTURE_MODULES.md` to confirm scope.

## 2. Git Commit & Push Rules
- **After every prompt/task step:** Stage changes, verify no secrets are included, and make a **small, descriptive commit + push** to `origin main` explaining what was completed and changed.
- **Upon completing a full module:** Update module status in `docs/MODULES_ROADMAP.md`, finalize logs, and make a **major milestone commit + push** (e.g., `feat(module-X): complete <Module Name>`) summarizing everything built, verified, and changed in that module.
- Commit messages must clearly explain **what** changed and **why**.
