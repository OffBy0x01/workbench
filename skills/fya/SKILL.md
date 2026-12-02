---
name: fya
description: >-
  Non-blocking capture of side ideas, tech debt, or follow-up tasks ("for your
  attention") into .workbench/fya/ without derailing current work. Use when the
  user says "fya ...", "note for later", or wants to queue a random idea quickly.
---

# FYA (For Your Attention) Quick Capture

Use this skill to capture a side thought in seconds without interrupting the current task or switching branches/context.

## Steps

1. **Create the FYA card immediately**:
   - Prefer `wb fya "<short title>" [--note "<details>"] [--epic E##]` if `wb` is available, or create `.workbench/fya/FYA-###-<slug>.md`.
   - Set frontmatter:
     - `id: FYA-###`
     - `type: fya`
     - `status: inbox`
     - `epic:` (link to active Epic if relevant, otherwise leave empty)
     - `captured_during:` (link to current Plan/Explore card if one is active)
2. **Keep it ultra-brief**:
   - Write 2–5 bullet lines max: what the idea is, why it matters, and any file/symbol pointer spotted right now.
3. **Return immediately to main work**:
   - Confirm in one line (`Captured FYA-###: <title>`) and resume the active task without asking follow-up questions unless the user asks to triage.
