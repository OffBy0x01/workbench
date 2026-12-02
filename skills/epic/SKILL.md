---
name: epic
description: >-
  Create or refine a high-level Epic in .workbench/epics/ with conceptual topics
  and clear outcomes. Use when starting a major piece of work or breaking a goal
  into high-level topics before implementation planning.
---

# Epic Workflow

Use this skill when the user wants to define a new Epic or update an existing Epic's high-level conceptual topics.

## Rules
- Stay **conceptual**: describe *what* needs to be achieved and the high-level topics without locking into premature implementation details.
- Keep it concise and scannable—no walls of text.
- If `.workbench/` does not exist yet in the repository, initialize it with `wb init` (or create `.workbench/epics/`).

## Steps

1. **Clarify the high-level goal** (if not already clear):
   - Desired outcome and boundaries (what is in scope vs. explicitly out of scope).
   - High-level conceptual topics (`T1`, `T2`, `T3`, ...), ordered loosely by dependency.
   - Any upfront known constraints or cross-cutting assumptions.
2. **Create or update the Epic card**:
   - Prefer `wb new epic "<title>"` if `wb` is available, or create `.workbench/epics/E##-<slug>.md` with the next sequential number (`E01`, `E02`, ...).
   - Fill frontmatter:
     - `id: E##`, `type: epic`, `status: active`, `epic: "[[E##-<slug>]]"`
   - Fill sections:
     - **Objective** (2–4 sentences max)
     - **Topics** (checklist with `T1`, `T2`, ... and short conceptual descriptions—link to `[[E##-T#-...]]` once split into plans)
     - **Cross-Cutting Assumptions** (table: `ID | Assumption | Verify via | Status | If false, revisit`)
     - **Decisions & Learnings Rollup** (updated via `rollup` skill as plans solidify)
     - **Linked ADRs** (links to `docs/adrs/...` as major decisions land)
3. **Confirm next step**:
   - Ask which Topic (`T1`, `T2`, ...) the user wants to split into a concrete `plan` first.
