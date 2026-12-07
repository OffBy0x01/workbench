# Workbench Usage Guide

A practical day-to-day guide for running the **Workbench** workflow inside **VS Code** with **Antigravity (`agy`)** and **Claude Code (`claude-code`)**.

---

## 1. One-Time Machine Setup

```bash
git clone git@github.com:OffBy0x01/workbench.git ~/workbench
cd ~/workbench
./install.sh --dry-run   # preview symlinks & global gitignore
./install.sh             # wire AGENTS.md, skills, wb CLI, and agy hooks
ln -sf "$(pwd)/templates/tmux.conf" ~/.tmux.conf
```

- **PATH:** Ensure `~/.local/bin` is on your `PATH` so `wb` works in every repo.
- **Claude Code hooks (macOS / work):** Merge the `hooks` block from `hooks/claude-hooks-snippet.json` into `~/.claude/settings.json` (replacing `~/agent-kit` with your clone path, e.g., `~/workbench`).
- **VS Code User Tasks (stay 100% inside VS Code):** Open Command Palette (`Cmd/Ctrl+Shift+P`) → **Tasks: Open User Tasks** and copy in `templates/vscode-tasks.json`.
- **Optional commit guard (per repo):**
  ```bash
  ln -sf ~/workbench/hooks/commit-msg .git/hooks/commit-msg
  ```

---

## 2. Starting Your Day Inside VS Code

Everything runs inside **one VS Code window**—no external browser or separate app required.

### Once per repository
```bash
wb init
```
Creates the globally gitignored `.workbench/` directory (`epics/`, `plans/`, `explore/`, `fya/`).

### Daily launch inside VS Code (Tech Lead Mode — Zero Long-Lived Chats)
1. **Start the Tech Lead Console (`wb ui`):** Run VS Code task **Workbench: Start Board (wb ui)** (or `wb ui` in a terminal), then open **Simple Browser: Show** → `http://127.0.0.1:7742` and dock it as a VS Code editor tab.
   - `wb ui` includes a built-in **stateless headless dispatcher** (pauseable from the top bar) that automatically runs assigned tickets using `agy -p` or `claude -p` inside isolated per-ticket git worktrees.
   - Configure **Default Agent (`agy` / `claude`)**, **Auto-dispatch subtickets** (default: off — queue for your approval), **Notifications** (default: OS desktop + UI badge), and **Max Concurrency** via **⚙ Settings** (saved in `.workbench/config.json`).
2. **Work like a Tech Lead from the Board:**
   - Click **`+ New`** to create a ticket (or promote an FYA), choose `Assignee` (`agy` / `claude`), and check **Dispatch immediately**.
   - Gated plans automatically run in **Planning Phase** first (no production code edits), fill in the Architecture Check + Assumptions + Two-Hat steps, and ping `@lead` (`Needs You` inbox + OS desktop notification).
   - Open **`Needs You`**, inspect the ticket & thread, and click **✓ Approve & Dispatch** (or type a steering reply and click **Reply & Dispatch**). The agent launches a fresh, stateless headless turn in the ticket's isolated worktree, executes, and pings `@lead` again when ready for review or if a gotcha arises.
   - Click **Run Log** inside any ticket drawer to inspect live output without opening a terminal.
3. **Optional interactive terminal (`wb attach`):** Whenever you *do* want a restart-proof interactive `tmux` terminal (`1:agy | 2:zsh`), run task **Workbench: Attach (tmux)**.

---

## 3. The End-to-End Development Loop

### Step 1 — Define the Epic (Conceptual)
Ask your agent:
> *"Let's start an epic for auth overhaul covering token storage, refresh rotation, and session revocation."*

The **`epic`** skill creates `.workbench/epics/E01-auth-overhaul.md` with conceptual topics (`T1`, `T2`, `T3`)—deliberately avoiding premature implementation detail.

### Step 2 — Plan One Topic Before Writing Code
Ask your agent:
> *"Split T1 from E01 into an implementation plan."*

The **`plan`** skill reads the **entire Epic** first, creates `.workbench/plans/E01-T1-token-storage.md`, and pauses for your review with four explicit gates:
1. **Architecture & Pattern Check:** *"Given the upcoming topics in `E01`, does a pattern (e.g., Repository, Strategy, Chain of Responsibility) make this easier or harder to maintain?"*
2. **Autonomy Mode:**
   - `gated` (default) — review and confirm design decisions before editing code.
   - `pattern-extension` — safe for autonomous end-to-end execution because it only extends an established pattern.
3. **Two-Hat Sequence:** Structural prep commits (`refactor(...)`) separated cleanly from behavior commits (`feat(...)` / `fix(...)`).
4. **Assumptions Table:** Every non-obvious assumption listed with `Verify via` (`test | experiment | review`), `Status`, and `If false, revisit`.

### Step 3 — Capture Side Ideas Without Breaking Flow (`FYA`)
Whenever a random idea or tech-debt item pops up mid-task:
- **In chat:** Say *"fya tighten strict-null lint rule in auth module"* (agent logs `FYA-001` in 1 line and resumes immediately).
- **In `wb ui`:** Type into the top **+ Quick FYA capture** bar and hit Enter.
- **In your `2:zsh` tab:** `wb fya "Tighten strict-null lint rule" --epic E01`.

**Picking up an FYA later:**
- Every new `agy` / `claude-code` session automatically receives a `SessionStart` summary of open cards and FYA inbox items.
- Just tell the agent *"Pick up `FYA-002`"* (or promote it into a `Plan` / `Explore` card directly inside `wb ui`'s card drawer).

### Step 4 — Handle a Gotcha or Compare Options Non-Destructively (`/explore`)

- **Quick gotcha (same branch/repo):**
  Say *"Track this Safari SameSite cookie gotcha under `E01-T1`"* → creates `.workbench/explore/E01-T1-X1-safari-cookie.md` recording **"Why We Came Here"** so you never lose parent intent.
- **Competing implementations (Option A vs. Option B in parallel git worktrees):**
  Either ask the agent, run from `2:zsh`, or click **`+ New` → `Explore`** in `wb ui` with **Isolate in git worktree** + **Open tmux tab** checked:
  ```bash
  wb explore E01-T1 "Option A strategy" --kind spike --worktree --open-tmux --agent claude
  wb explore E01-T1 "Option B middleware" --kind spike --worktree --open-tmux --agent claude
  ```
  - Each spike gets an isolated git worktree (`~/.worktrees/<repo>/...`) with `.workbench/` **symlinked back to the main repo**, so both parallel agents share the same board.
  - Each gets its own clickable tab in the bottom `tmux` bar, a top breadcrumb banner, and automatic `SessionStart` context injection.
  - Compare results side-by-side (`code --diff`), verify or invalidate assumptions in `wb ui`'s **Assumptions** tab, cherry-pick/merge the winner cleanly onto your feature branch, and clean up the loser:
    ```bash
    wb close E01-T1-X2 --discard
    ```
    *(You can also click **Close** or **Discard** directly in the card drawer in `wb ui`.)*

### Step 5 — Execute Cleanly, Roll Up, and Promote Major Decisions
- **Git hygiene:** Keep short-summary-only conventional commits (`type(scope): summary`, <= 72 chars). Keep `refactor(...)` commits separate from `feat(...)`/`fix(...)`, and squash/fixup noisy work-in-progress commits on unmerged feature branches.
- **Roll up reality (`/rollup`):** After finishing a Plan or Explore card, say *"Roll up `E01-T1` into `E01`"*. Concrete findings and verified/invalidated assumptions propagate up to the Epic. *(Ask *"give me a Jira summary for `E01`"* whenever you want 3–5 non-technical bullets for managers.)*
- **Promote major decisions (`/adr`):** When a lasting architectural decision settles, say *"Write an ADR for the token store repository decision"*. Creates a concise (~1 page) collaborator-facing ADR in committed `docs/adrs/` (never leaking private `.workbench/` links) and back-links it in the Epic.

---

## 4. Quick Reference

| I want to… | CLI (`2:zsh` tab) | Agent Prompt | `wb ui` (VS Code tab) |
| :--- | :--- | :--- | :--- |
| Start / reattach after VS Code restart | `wb attach` | — | Run VS Code task **Workbench: Attach** |
| See all active work & FYAs | `wb tree` | *"Check `wb tree`"* | **Board** or **Hierarchy** tab |
| Start a new Epic | `wb new epic "Title"` | *"/epic for …"* | **`+ New` → Epic** |
| Plan an Epic topic | `wb new plan "Title" --epic E01` | *"/plan T1 from E01"* | Row **`+ Plan`** button in Hierarchy |
| Capture a side thought | `wb fya "Idea"` | *"fya …"* | Top **Quick FYA** bar + Enter |
| Pick up a queued FYA | `wb tree` | *"Pick up FYA-002"* | Click card → **Promote** or open in tmux |
| Spike an option in a worktree | `wb explore E01-T1 "Opt A" --kind spike --worktree --open-tmux` | *"/explore spike Option A in a worktree"* | **`+ New` → Explore** (check worktree + tmux) |
| Jump to a card's tmux tab | `wb go E01-T1-X1` | — | Click card → **Open in tmux** |
| Flip an assumption status | Edit card markdown | *"Mark A1 invalidated"* | **Assumptions** tab → status dropdown |
| Move a card's status | Edit card frontmatter | — | Drag-and-drop or 1-click card status menu |
| Close card & remove worktree | `wb close E01-T1-X2 --discard` | *"Close E01-T1-X2"* | Click card → **Close** / **Discard** |
| Document a major decision | — | *"/adr for …"* | Browse committed ADRs in **ADRs** tab |

---

## 5. Tips & Overrides

- **Force a specific default agent in `wb attach`:** Export `WB_AGENT=claude` (work Mac) or `WB_AGENT=agy` (personal Linux) in your shell profile, or pass `wb attach --agent claude --no-launch`.
- **Reconnect Claude Code `/ide` after a VS Code restart:** Reattach via `wb attach`, then run `/ide` inside Claude Code to reconnect to the restarted VS Code window's Problems tab.
- **Custom worktree location:** Export `WB_WORKTREE_ROOT=~/worktrees` (defaults to `~/.worktrees`).
- **One-off multi-line commit message:** Run `WB_ALLOW_COMMIT_BODY=1 git commit ...` if a rare commit genuinely requires a body.
