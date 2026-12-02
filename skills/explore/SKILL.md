---
name: explore
description: >-
  Track a mid-flight gotcha or run a non-destructive option spike in
  .workbench/explore/ linked back to the parent plan, preserving why this path
  was taken and optionally isolating code in a git worktree. Use whenever a
  surprise derails a plan or when comparing multiple approaches.
---

# Explore Workflow (Gotchas & Option Spikes)

Use this skill whenever:
- A **gotcha** (`kind: gotcha`) emerges mid-implementation and requires investigation or a sub-task.
- You want to **compare options** (`kind: spike`, e.g., Option A vs. Option B) non-destructively.

## Steps

1. **Anchor the breadcrumb immediately** (before diving down the rabbit hole):
   - Identify the current parent card (`E##-T#` or `E##`).
   - Run `wb explore <parent-id> "<title>" --kind gotcha|spike [--worktree]` if `wb` is available, or create `.workbench/explore/<parent-id>-X#-<slug>.md`.
   - Use `--worktree` whenever the exploration will mutate code or test competing implementations so the main working tree stays clean.
   - If working in a forked chat session (no worktree), suggest/apply a matching session name: `<card-id>: <short title>` and record it in the card's `session:` frontmatter.
2. **Fill "Why We Came Here" first**:
   - Record the exact trigger in the parent plan and the concrete question/hypothesis (or assumption ID like `A1`) being tested.
3. **Investigate / Experiment**:
   - Keep experiments focused on answering the question or validating/invalidating the target assumption.
   - Do not silently expand scope into unrelated refactoring.
4. **Close the loop back to the parent**:
   - Record concise findings and any assumption status changes (`verified` or `invalidated`).
   - State the outcome: `adopt` | `discard` | `spawn-plan` | `promote-to-adr`.
   - If adopting code from a worktree spike, apply it cleanly to the feature branch with Two-Hat conventional commits, then close and remove the worktree (`wb close <id>`).
   - If discarding, mark `status: discarded`, keep the 3-line rationale in the card, and link the lesson in the parent Plan's **Feedback to Epic** section.
