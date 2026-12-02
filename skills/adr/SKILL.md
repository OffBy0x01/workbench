---
name: adr
description: >-
  Distill a major architectural or design decision into a concise, collaborator-
  facing Architecture Decision Record in docs/adrs/. Use only for significant
  decisions with lasting impact—never for minor implementation details.
---

# Concise ADR Workflow (`docs/adrs/`)

Use this skill to document a major design decision for collaborators in committed `docs/adrs/`.

## Quality Bar
- **Concise (~1 page max)**: High signal, easy to skim—no walls of text or exhaustive code dumps.
- **Collaborator-facing**: Do not reference private `.workbench/` links inside committed ADRs (those paths are gitignored). Extract the relevant rationale cleanly into the ADR itself.
- **Explicit assumptions**: Include key assumptions and what would invalidate the decision so future engineers know when to revisit it.

## Steps

1. **Check existing ADRs**:
   - Inspect `docs/adrs/` to match existing numbering (default `NNNN-kebab-title.md`, e.g., `0004-token-store-repository.md`) and local conventions.
2. **Draft the ADR**:
   ```markdown
   # NNNN: <Short Decision Title>

   - **Status:** Accepted | Proposed | Superseded by NNNN
   - **Date:** YYYY-MM-DD

   ## Context
   2–4 sentences describing the concrete problem, constraints, and forces at play.

   ## Decision
   Clear statement of what we chose (e.g., pattern, boundary, technology) and why.

   ## Options Considered
   - **<Option A> (chosen):** Key pros/cons.
   - **<Option B> (rejected):** Why not chosen.

   ## Key Assumptions & Revisit Triggers
   - Assumes <X>; revisit if <Y>.

   ## Consequences
   - **Positive:** ...
   - **Trade-offs / Risks:** ...
   ```
3. **Back-link in `.workbench/`**:
   - Add a reference to `docs/adrs/NNNN-....md` inside the parent Epic's **Linked ADRs** section.
   - Commit the ADR cleanly with a short conventional commit: `docs(adr): add NNNN <short title>`.
