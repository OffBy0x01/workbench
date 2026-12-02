# Agentic Workbench (`agent-kit`)

A single-source, platform-agnostic agentic development kit built to work identically across **Antigravity (`agy`, personal/Linux)** and **Claude Code (`claude-code`, work/macOS)**—combining:

- **Per-project `.workbench/` Obsidian vault** (globally gitignored) for Epics, Plans, unified Explorations (`gotcha` + `spike`), Assumptions, and `fya` inbox capture.
- **Persistent `tmux` sessions under VS Code / iTerm** (1 session per repo, 1 window per card, live top pane breadcrumb banner) so managed VS Code force-restarts never kill active agent runs.
- **Non-destructive git worktrees** with automatic `.workbench/` symlinking back to the main repo.
- **Shared `AGENTS.md` + `SKILL.md` skills** encoding Two-Hat refactoring, plan-aware architecture pattern checks, explicit autonomy gating, strict short-summary conventional commits, and concise `docs/adrs/`.

---

## Quickstart

```bash
# 1. Preview what will be linked
./install.sh --dry-run

# 2. Install for both agy and claude-code (or pass --agy / --claude individually)
./install.sh

# 3. Optional: enable mouse-friendly tmux with top breadcrumb banners
ln -s "$(pwd)/templates/tmux.conf" ~/.tmux.conf
```

Make sure `~/.local/bin` is on your `PATH`, then in any git repository:

```bash
wb init        # Creates .workbench/ + Obsidian board.base (+ links docs/adrs if present)
wb ob          # Registers & opens this repo's .workbench/ vault in Obsidian
wb attach      # Starts/attaches the repo's restart-proof tmux session inside VS Code or iTerm
```

Open `<repo>/.workbench/` in **Obsidian** with `wb ob` (or `wb ob --file board.base`) for your live Status Board, Active Hierarchy, Open Explorations, and FYA Inbox. If Obsidian is already running and this project's vault hasn't been registered yet, `wb ob` cleanly restarts Obsidian after registering it in `obsidian.json` so it loads without a "vault not found" error.

---

## Day-to-Day Loop

### Agent Skills (identical in `agy` and `claude-code`)
| Skill | When to use |
| :--- | :--- |
| **`epic`** | Start a high-level Epic with conceptual Topics (`E01`, `E02`, ...). |
| **`plan`** | Split a Topic into a concrete implementation plan with Architecture/Pattern check, Autonomy tag (`gated` vs. `pattern-extension`), Two-Hat sequence, and Assumptions table. |
| **`explore`** | Track a mid-flight `gotcha` or non-destructive option `spike` linked to its parent Plan. |
| **`fya`** | Non-blocking side capture into `.workbench/fya/` without breaking flow. |
| **`rollup`** | Propagate concrete learnings and verified/invalidated assumptions back up into Plan/Epic (optionally producing a brief non-technical Jira summary when asked). |
| **`adr`** | Distill a major settled decision + key invalidation assumptions into concise (~1 page) committed `docs/adrs/`. |

### `wb` CLI Cheatsheet
```bash
wb init                                                    # Initialize .workbench/ in repo
wb attach                                                  # Attach/create persistent tmux session
wb new epic "Auth overhaul"                                # Create E01
wb new plan "Token refresh" --epic E01                     # Create E01-T1
wb explore E01-T1 "Safari cookie gotcha" --kind gotcha     # Track detour in current repo
wb explore E01-T1 "Option A strategy" --kind spike --worktree  # Isolated worktree + shared .workbench/
wb fya "Tighten strict-null lint rule" --epic E01          # Instant non-blocking capture
wb tree                                                    # Live hierarchy + assumption counters
wb context                                                 # Print active breadcrumb for current branch/worktree
wb go E01-T1-X2                                            # Jump to (or open) card's tmux window
wb ob [--file board.base] [--no-restart]                   # Open project's .workbench/ vault in Obsidian
wb close E01-T1-X2 --discard                               # Close card & remove its worktree cleanly
```

---

## VS Code Diagnostics & Guardrails

- **Claude Code (work / macOS):** Install the official Claude Code VS Code extension and run `/ide` inside a session to expose VS Code's live **Problems tab**, open files, and inline diffs. *(If corporate VS Code force-restarts, reattach via `wb attach` and re-run `/ide`.)*
- **Antigravity (`agy`) / Cross-Agent MCP:** Pair VS Code with a local VS Code MCP diagnostics bridge (`getDiagnostics`) in `~/.gemini/config/mcp_config.json` (or `.mcp.json`) so agents query VS Code's Problems tab natively across restarts.
- **Secondary Worktrees:** `hooks/post-edit-lint.sh` provides fast file-scoped linter feedback (`ruff`, `oxlint`/`eslint`, `go vet`, `shellcheck`) for worktrees not currently open in your main VS Code window.
- **Conventional Commit Guard:** Link `hooks/commit-msg` into `<repo>/.git/hooks/commit-msg` (or a global `core.hooksPath`) to enforce single-line conventional commits (<= 72 chars). Override on rare occasions with `WB_ALLOW_COMMIT_BODY=1 git commit ...`.

---

## Configuration Environment Variables

- `WB_WORKTREE_ROOT` — Base directory for `wb explore --worktree` (default: `~/.worktrees`).
- `WB_OBSIDIAN_CONFIG` — Override path to Obsidian's `obsidian.json` (auto-detected on macOS and Linux).
- `WB_CARD` — Override active card ID detection for `wb context` / `SessionStart` hook.
- `WB_ALLOW_COMMIT_BODY=1` — Temporarily allow multi-line commit messages in `hooks/commit-msg`.
