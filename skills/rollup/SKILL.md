---
name: rollup
description: >-
  Feed concrete learnings, assumption outcomes, and completed explore/plan
  results back up into parent Plans and Epics in .workbench/. Optionally
  produces a brief non-technical stakeholder update for Jira when requested.
---

# Rollup Workflow (Bottom-Up Feedback Loop)

Use this skill after completing a Plan or Explore card (or mid-Epic) so higher-level plans stay synchronized with concrete implementation reality.

## Steps

1. **Gather child state**:
   - Read the completed/updated `explore` or `plan` card(s) and their parent `plan` and `epic`.
2. **Propagate concrete reality upward**:
   - Update **Assumptions** in parent Plan/Epic (`unverified` -> `verified` or `invalidated`). If an assumption was `invalidated`, explicitly highlight which downstream topics or designs must be revisited.
   - Append concise bullets (3–5 lines max) to the parent's **Decisions & Learnings Rollup** / **Feedback to Epic**.
   - Check off completed topics in the Epic's Topics list and update status frontmatter (`active` -> `done`).
   - Flag any major settled design decision that warrants promotion to `docs/adrs/` via the `adr` skill.
3. **Optional stakeholder summary (only when asked)**:
   - If the user asks for a Jira/manager update, output 3–5 plain-English outcome bullets focusing on user/business progress and timeline/risk impact—omitting low-level engineering details.
