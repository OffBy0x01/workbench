# Agentic Workbench (`agent-kit`)

> **New here?** See the [Usage Guide](docs/usage-guide.md) for the complete day-to-day walkthrough inside VS Code (`wb attach`, `wb ui`, `Epic → Plan → Explore → Rollup → ADR`, worktrees, and `FYA` triage).

A single-source, platform-agnostic agentic development kit built to work identically across **Antigravity (`agy`, personal/Linux)** and **Claude Code (`claude-code`, work/macOS)**—combining:

- **Stateless issue-driven Tech Lead console (`wb ui`):** Assign tickets to `agy` or `claude` and let the built-in background dispatcher run fresh headless turns (`agy -p` / `claude -p`) inside isolated per-ticket git worktrees—no long-lived chats or terminal babysitting. Agents update tickets, spawn child subtickets, and notify you (`@lead`) for approvals, questions, or review sign-off.
- **Per-project `.workbench/` local board** (globally gitignored) for Epics, Plans, unified Explorations (`gotcha` + `spike`), Assumptions, ticket `## Thread` logs, and `fya` inbox capture.
- **Optional persistent `tmux` sessions (`wb attach`):** Still available whenever you want a restart-proof interactive shell/agent tab in VS Code or iTerm.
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
wb init        # Creates .workbench/ directory & templates (+ links docs/adrs if present)
wb ui          # Launches the local Asana/Linear-style web board (drag-and-drop, tree, assumptions)
wb attach      # Starts/attaches persistent tmux session (1:<agent> | 2:<shell>) in VS Code or iTerm
```

### Staying 100% Inside VS Code
1. Copy `templates/vscode-tasks.json` into your VS Code User Tasks (`Cmd/Ctrl+Shift+P` → **Tasks: Open User Tasks**).
2. Run **Workbench: Attach (tmux)** in VS Code's bottom terminal—it bootstraps `1:agy | 2:zsh` (or `1:claude | 2:zsh` on macOS) with restart immunity and top breadcrumb banners.
3. Run **Workbench: Start Board (wb ui)** and dock `http://127.0.0.1:7742` in a VS Code editor tab via **Simple Browser: Show**. From that tab you can move cards with 1 click or drag-and-drop, flip assumptions, spawn git worktrees + tmux tabs, and click **Open in VS Code** on any card.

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
wb go E01-T1-X2                                            # Optional: open card's interactive tmux tab
wb ping E01-T1 --kind approval --msg "Ready for sign-off"  # Tag @lead & send OS notification
wb approve E01-T1 --msg "Proceed with Strategy pattern"    # Approve gated plan & queue headless execution
wb comment E01-T1 "Check edge case X" --dispatch           # Reply on ticket thread & wake agent
wb run E01-T1 [--agent agy|claude] [--sync]                # Run a single stateless headless turn in a worktree
wb worker [--interval 2]                                   # Run standalone headless background dispatcher
wb ui [--port 7742] [--no-open] [--no-worker]              # Launch Tech Lead Console + background dispatcher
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

- `WB_AGENT` — Default headless agent (`agy` or `claude`; auto-detected from `PATH` if unset).
- `WB_AUTO_DISPATCH_SUBTICKETS` — `1` to auto-dispatch child subtickets created by agents (default: `0`, queue for Tech Lead approval).
- `WB_NOTIFICATIONS` — Notification channel: `os` (default, desktop notification + UI badge), `ui`, or `none`.
- `WB_MAX_CONCURRENCY` — Max parallel headless ticket runs (default: `2`).
- `WB_AGY_MODE` / `WB_CLAUDE_PERMISSION_MODE` — Override headless execution modes (defaults: `accept-edits` / `acceptEdits`; set to `default` to omit the flag).
- `WB_WORKTREE_ROOT` — Base directory for isolated ticket worktrees (default: `~/.worktrees`).
- `WB_CARD` — Override active card ID detection for `wb context` / `SessionStart` hook.
- `WB_ALLOW_COMMIT_BODY=1` — Temporarily allow multi-line commit messages in `hooks/commit-msg`.
