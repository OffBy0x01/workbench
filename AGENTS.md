# Engineering Working Agreement (`AGENTS.md`)

This contract applies across all repositories and agent runtimes (`agy`, `claude-code`, and any compatible CLI agent).

## 1. Planning Hierarchy & Local Workbench

Personal engineering working memory lives in a gitignored `.workbench/` folder at the repository root (viewed locally via `wb ui`). Collaborator-facing decisions live in git-tracked `docs/adrs/`.

- **Epic (`.workbench/epics/E##-*.md`)**: High-level objective and conceptual topics (no premature implementation detail).
- **Plan (`.workbench/plans/E##-T#-*.md`)**: Concrete implementation plan for one topic, linked to its parent Epic.
- **Explore (`.workbench/explore/E##-T#-X#-*.md`)**: Unified card for mid-flight **gotchas** (`kind: gotcha`) and non-destructive **option spikes** (`kind: spike`). Always records *"Why we came here"*, findings, and impact on parent.
- **FYA (`.workbench/fya/FYA-###-*.md`)**: Non-blocking queue for side ideas ("for your attention") noticed while working on another task.

### Workbench CLI (`wb`) & Issue-Driven Tech Lead Protocol
- Agents operate strictly from `.workbench/` tickets—treat the ticket card and its `## Thread` as the source of truth rather than relying on long-lived chat history.
- Prefer the `wb` CLI (`wb tree`, `wb new epic|plan`, `wb explore`, `wb fya`, `wb ping`, `wb comment`, `wb close`, `wb context`) for reading and mutating `.workbench/` cards so IDs, links, worktrees, and notifications stay consistent.
- When the user references a card ID (`E##`, `E##-T#`, `E##-T#-X#`, `FYA-###`) or asks to pick up queued work, inspect `wb tree` and read the matching `.workbench/` card first.
- **Tag & notify `@lead` explicitly**: Never guess past an architectural choice, invalidated assumption, or completion gate. Call `wb ping <id> --kind approval|question|blocker|review --msg "<concise summary>"` and stop so the Tech Lead can review and sign off on the board.
- **Create subtickets for detours/options**: When a mid-flight gotcha or competing option emerges, create a linked child card (`wb explore <parent-id> "<title>" --kind gotcha|spike` or `wb new plan ...`) and ping `@lead` on the parent ticket.

### Autonomy Gate
- **Default (`autonomy: gated`)**: Develop and confirm a clear `plan` before writing production code. Never hide architectural or design decisions inside autonomous runs.
- **Autonomous (`autonomy: pattern-extension`)**: Full end-to-end execution is allowed *only* when extending an established pattern with no downstream architectural implications. If an unexpected architectural choice appears mid-flight, pause and surface it.

## 2. Software Architecture & Refactoring Discipline

- **Plan-Aware Pattern Heuristic (Pragmatic YAGNI)**: Do not apply rigid rules like "Rule of 3". Instead, look at the parent Epic's upcoming topics and ask:
  > *Given our plans, does introducing a design pattern (e.g., Repository, Strategy, Chain of Responsibility) make this easier or harder to maintain?*
- **Martin Fowler's Two Hats**: Never mix structural refactoring with behavior changes in the same step or commit.
  1. Put on the **Refactoring Hat**: make structural prep changes that keep observable behavior identical (verified by tests/tooling) and commit as `refactor(...)`.
  2. Put on the **Behavior Hat**: implement the new capability or fix cleanly on top of the prepared seam and commit as `feat(...)` / `fix(...)`.
- **Small, behavior-preserving steps**: Prefer incremental changes backed by automated checks over sweeping rewrites.

## 3. Assumptions as First-Class Signals

Every `plan` must explicitly list its design assumptions:
- Naming an assumption surfaces silent design decisions.
- Record **how to verify** it (`test`, `experiment`, or `review`) and **what to revisit if false**.
- If implementation contradicts an assumption, immediately mark it `invalidated` in the card and flag the affected design/plan before proceeding.

## 4. Git Hygiene & Conventional Commits

- **Strict format**: Single-line short-summary conventional commits **only**—no commit body unless explicitly requested:
  `type(optional-scope): concise imperative summary` (<= 72 chars, e.g., `refactor(auth): extract token store repository`).
- **Logical units**: Commit each logical change (not necessarily every single file edit, and never bundle unrelated refactors with features).
- **Clean branch history**: On unpushed commits or unmerged feature branches, squash/fixup/cherry-pick to keep history crisp and readable rather than leaving `test / fix / test / fix` noise. Never rewrite shared/merged history.

## 5. Architecture Decision Records (`docs/adrs/`)

- Maintain `docs/adrs/` for **major design decisions** that collaborators need to understand.
- Keep ADRs **concise (~1 page max)**: Context, Decision, Key Assumptions & Invalidation Triggers, Consequences. Avoid walls of text and minor implementation trivia.

## 6. Shift-Left to Native Tooling

- Prefer deterministic tooling—VS Code Diagnostics (Problems tab / MCP), typecheckers, strict compiler/linter checks, and exhaustive match rules—over manual agent self-review.
- When implementing new contracts or variants, lean on language/linter guarantees so missing fields or unhandled cases fail statically for future engineers and agents.
- When a VS Code diagnostics tool (`/ide` or MCP `getDiagnostics`) is available, check it after edits instead of running redundant full-repo checks.
