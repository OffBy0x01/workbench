---
name: plan
description: >-
  Split a conceptual Epic topic into a concrete implementation plan in
  .workbench/plans/ with an architecture pattern check, explicit autonomy mode,
  Two-Hat refactoring sequence, and testable assumptions table. Use before
  writing code for any non-trivial task.
---

# Implementation Plan Workflow

Use this skill to turn a high-level topic from an Epic (or a standalone task) into a concrete, reviewable implementation plan before editing code.

## Steps

1. **Load parent context first**:
   - Read the parent Epic in `.workbench/epics/` so you understand **all upcoming topics** (critical for the architecture pattern check).
   - Inspect relevant existing code, existing patterns, and active linter/typecheck rules.
2. **Create the Plan card**:
   - Use `wb new plan "<title>" --epic E##` (if `wb` is available) or create `.workbench/plans/E##-T#-<slug>.md`.
   - Link back to the Epic in frontmatter (`parent:` and `epic:`) and add the wiki-link to the Epic's Topics checklist.
3. **Complete the four required design gates**:
   - **Architecture & Pattern Check**: Explicitly answer: *"Given the rest of this Epic, does introducing or extending a pattern (e.g., Repository, Strategy, Chain of Responsibility) make this easier or harder to maintain?"*
   - **Autonomy Classification**: Set `autonomy: gated` if new design/architecture decisions are involved, or `autonomy: pattern-extension` *only* if strictly extending an established pattern.
   - **Two-Hat Sequence**: Separate structural preparation (`refactor(...)` commits) from behavior changes (`feat(...)`/`fix(...)` commits). Note any linter/compiler checks that can enforce invariants statically.
   - **Assumptions Table**: List every non-obvious assumption with:
     `ID | Assumption | Verify via (test / experiment / review) | Status (unverified) | If false, revisit`
4. **Pause for review**:
   - Present the concise plan summary, architecture check, autonomy tag, and assumptions table to the user.
   - Do **not** begin code edits until the user approves the plan (unless the user explicitly invoked autonomous execution on a `pattern-extension` plan).
