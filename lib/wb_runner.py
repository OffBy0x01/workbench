"""Stateless ticket-driven headless agent runner & background dispatcher.

Uses the Strategy pattern (`AgentRunner`) to drive `agy -p` and `claude -p`
identically inside isolated per-ticket git worktrees. Zero long-lived chats.
Stdlib-only Python 3.
"""

from __future__ import annotations

import abc
import datetime
import os
import shlex
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from wb_core import (
    KIT_ROOT,
    detect_default_agent,
    ensure_card_worktree,
    ensure_workbench,
    find_card,
    load_all_cards,
    load_config,
    parse_card,
    ping_card,
    run_cmd,
    strip_wikilink,
    update_frontmatter,
)


# ---------------------------------------------------------------------------
# Strategy Pattern: AgentRunner
# ---------------------------------------------------------------------------

class AgentRunner(abc.ABC):
    name: str

    @abc.abstractmethod
    def build_command(
        self,
        prompt: str,
        config: dict[str, Any],
        extra_dirs: list[Path] | None = None,
    ) -> list[str]:
        """Build the headless CLI argv for a single stateless turn."""


class AgyRunner(AgentRunner):
    name = "agy"

    def build_command(
        self,
        prompt: str,
        config: dict[str, Any],
        extra_dirs: list[Path] | None = None,
    ) -> list[str]:
        mode = str(config.get("agy_mode") if "agy_mode" in config else "accept-edits").strip()
        cmd = ["agy", "-p", prompt, "--output-format", "text"]
        if mode and mode.lower() != "default":
            cmd += ["--mode", mode]
        cmd.append("--sandbox")
        for d in extra_dirs or []:
            cmd += ["--add-dir", str(d)]
        extra = os.environ.get("WB_AGY_FLAGS", "").strip()
        if extra:
            cmd.extend(shlex.split(extra))
        return cmd


class ClaudeRunner(AgentRunner):
    name = "claude"

    def build_command(
        self,
        prompt: str,
        config: dict[str, Any],
        extra_dirs: list[Path] | None = None,
    ) -> list[str]:
        pmode = str(config.get("claude_permission_mode") if "claude_permission_mode" in config else "acceptEdits").strip()
        cmd = ["claude", "-p", prompt, "--output-format", "text"]
        if pmode and pmode.lower() != "default":
            cmd += ["--permission-mode", pmode]
        for d in extra_dirs or []:
            cmd += ["--add-dir", str(d)]
        extra = os.environ.get("WB_CLAUDE_FLAGS", "").strip()
        if extra:
            cmd.extend(shlex.split(extra))
        return cmd


class CustomRunner(AgentRunner):
    """Pluggable command runner (via WB_CUSTOM_RUNNER) for tests or other CLIs."""

    def __init__(self, command_template: str, name: str = "custom") -> None:
        self.name = name
        self.command_template = command_template

    def build_command(
        self,
        prompt: str,
        config: dict[str, Any],
        extra_dirs: list[Path] | None = None,
    ) -> list[str]:
        parts = shlex.split(self.command_template)
        return [*parts, prompt]


def get_runner(agent_name: str) -> AgentRunner:
    custom = os.environ.get("WB_CUSTOM_RUNNER", "").strip()
    if custom:
        return CustomRunner(custom, name=agent_name or "custom")
    key = (agent_name or "").strip().lower()
    if key == "claude":
        return ClaudeRunner()
    if key == "agy":
        return AgyRunner()
    raise ValueError(f"Unsupported agent runner: '{agent_name}'. Expected 'agy' or 'claude'.")


# ---------------------------------------------------------------------------
# Stateless Ticket Packet Builder
# ---------------------------------------------------------------------------

def determine_phase(card: dict[str, Any]) -> str:
    m = card["meta"]
    ctype = m.get("type", "plan")
    if ctype == "epic":
        return "epic"
    if ctype == "explore":
        return "explore"
    if ctype == "plan":
        autonomy = m.get("autonomy", "gated")
        approved = m.get("plan_approved", "false").lower() == "true"
        if autonomy != "pattern-extension" and not approved:
            return "planning"
    return "execution"


def build_ticket_packet(
    main_repo: Path,
    worktree_dir: Path,
    card: dict[str, Any],
    all_cards: list[dict[str, Any]],
    phase: str,
    config: dict[str, Any],
) -> str:
    m = card["meta"]
    cid = m.get("id", card["stem"])
    epic_ref = strip_wikilink(m.get("epic", ""))
    parent_ref = strip_wikilink(m.get("parent", ""))
    epic_card = find_card(all_cards, epic_ref) if epic_ref else None
    parent_card = find_card(all_cards, parent_ref) if parent_ref else None

    git_status = run_cmd(["git", "status", "--short"], cwd=worktree_dir, check=False).stdout.strip()
    git_log = run_cmd(["git", "log", "-n", "5", "--oneline"], cwd=worktree_dir, check=False).stdout.strip()

    subticket_note = (
        "Subtickets you create will auto-dispatch automatically."
        if config.get("auto_dispatch_subtickets")
        else "Subtickets you create queue for Tech Lead approval before running."
    )

    if phase == "planning":
        phase_rules = (
            "PHASE: PLANNING ONLY (GATED — DO NOT EDIT PRODUCTION CODE).\n"
            f"1. Inspect the codebase and parent Epic to complete `{card['path'].name}`:\n"
            "   - Architecture & Pattern Check (given upcoming Epic topics, does a design pattern help?)\n"
            "   - Two-Hat commit sequence (refactor prep vs behavior)\n"
            "   - Explicit Assumptions table (verify_via + if_false triggers)\n"
            "   - Concrete Steps checklist\n"
            f"2. When the plan is ready, run:\n"
            f"   wb ping {cid} --kind approval --msg \"<concise 1-2 sentence summary of design & key assumptions>\"\n"
            "3. Stop immediately after pinging the lead."
        )
    elif phase == "explore":
        phase_rules = (
            "PHASE: EXPLORATION (GOTCHA / OPTION SPIKE).\n"
            "1. Answer the hypothesis or test the competing option inside this isolated worktree.\n"
            "2. Update Findings, Assumption updates, and Decision/Impact in the card.\n"
            f"3. Run `wb ping {cid} --kind question --msg \"...\"` if you need a decision, "
            f"or `wb ping {cid} --kind review --msg \"...\"` with your concise findings & recommendation."
        )
    elif phase == "epic":
        phase_rules = (
            "PHASE: EPIC REFINEMENT.\n"
            "1. Refine conceptual Topics and Cross-Cutting Assumptions without premature implementation detail.\n"
            f"2. Run `wb ping {cid} --kind approval --msg \"<summary of topics & assumptions>\"` when ready."
        )
    else:
        phase_rules = (
            "PHASE: EXECUTION (APPROVED / PATTERN-EXTENSION).\n"
            "1. Execute the ticket inside this isolated git worktree following AGENTS.md:\n"
            "   - Martin Fowler's Two Hats: separate `refactor(...)` commits from `feat(...)`/`fix(...)`.\n"
            "   - Single-line short-summary conventional commits only (<= 72 chars).\n"
            "   - Run tests/linters/typecheckers to verify.\n"
            "2. Update Steps checkboxes and Assumptions statuses in the card as you go.\n"
            f"3. If a gotcha or architectural choice appears mid-flight, create a child subticket "
            f"(`wb explore {cid} \"<title>\" --kind gotcha|spike`) and run "
            f"`wb ping {cid} --kind question --msg \"...\"` rather than guessing silently. ({subticket_note})\n"
            f"4. When implementation & verification are complete, run:\n"
            f"   wb ping {cid} --kind review --msg \"<concise summary of commits, tests, and any assumption updates>\""
        )

    parts = [
        f"You are an autonomous engineer operating strictly from the local Workbench issue board.",
        f"Ticket ID: {cid}",
        f"Card Path: {card['path']}",
        f"Worktree:  {worktree_dir} (branch: {m.get('branch', '')})",
        "",
        phase_rules,
        "",
        "Available board commands (run via shell):",
        f"  wb ping {cid} --kind approval|question|blocker|review --msg \"...\"",
        f"  wb comment {cid} \"...\" --author agent",
        f"  wb explore {cid} \"<title>\" --kind gotcha|spike",
        f"  wb new plan \"<title>\" --epic {epic_card['meta'].get('id', '') if epic_card else 'E01'}",
        "  wb fya \"<side idea>\"",
    ]

    if epic_card and epic_card["stem"] != card["stem"]:
        parts += [
            "",
            f"--- PARENT EPIC ({epic_card['meta'].get('id', epic_card['stem'])}) ---",
            epic_card["body"][:2500],
        ]

    if parent_card and parent_card["stem"] not in (card["stem"], epic_card["stem"] if epic_card else ""):
        parts += [
            "",
            f"--- PARENT CARD ({parent_card['meta'].get('id', parent_card['stem'])}) ---",
            parent_card["body"][:1800],
        ]

    parts += [
        "",
        f"--- ACTIVE TICKET ({cid}) ---",
        card["path"].read_text(encoding="utf-8"),
        "",
        "--- GIT STATE IN WORKTREE ---",
        f"Status:\n{git_status or '(clean)'}",
        f"Recent commits:\n{git_log or '(none)'}",
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Background Ticket Dispatcher
# ---------------------------------------------------------------------------

def _summarize_log_tail(log_path: Path, max_chars: int = 200) -> str:
    try:
        lines = [ln.strip() for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    except OSError:
        return "Completed run."
    if not lines:
        return "Completed run (no output)."
    tail = " | ".join(lines[-3:])
    return tail[:max_chars]


class TicketDispatcher:
    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()
        self.wb = ensure_workbench(self.repo_root)
        self.runs_dir = self.wb / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)

        self._lock = threading.Lock()
        self._active: dict[str, dict[str, Any]] = {}
        self._stop_event = threading.Event()
        self._paused = False
        self._watcher_thread: threading.Thread | None = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            running_ids = list(self._active.keys())
        cfg = load_config(self.wb)
        return {
            "running": running_ids,
            "running_count": len(running_ids),
            "max_concurrency": cfg.get("max_concurrency", 2),
            "paused": self._paused,
            "watcher_active": self._watcher_thread is not None and self._watcher_thread.is_alive(),
        }

    def set_paused(self, paused: bool) -> dict[str, Any]:
        self._paused = paused
        return self.status()

    def start_watcher(self, interval: float = 2.0) -> None:
        if self._watcher_thread is not None and self._watcher_thread.is_alive():
            return
        self._stop_event.clear()
        self._watcher_thread = threading.Thread(
            target=self._watch_loop,
            args=(interval,),
            daemon=True,
            name="wb-dispatcher",
        )
        self._watcher_thread.start()

    def stop_watcher(self) -> None:
        self._stop_event.set()
        if self._watcher_thread is not None:
            self._watcher_thread.join(timeout=3.0)

    def _watch_loop(self, interval: float) -> None:
        while not self._stop_event.is_set():
            if not self._paused:
                try:
                    self.poll_once()
                except Exception:
                    pass
            self._stop_event.wait(interval)

    def poll_once(self) -> list[str]:
        """Find queued/waiting_on=agent cards and launch them up to max_concurrency."""
        cfg = load_config(self.wb)
        max_conc = max(1, int(cfg.get("max_concurrency", 2)))
        with self._lock:
            slots = max_conc - len(self._active)
        if slots <= 0:
            return []

        cards = load_all_cards(self.wb)
        launched: list[str] = []
        for c in cards:
            if len(launched) >= slots:
                break
            m = c["meta"]
            cid = m.get("id", c["stem"])
            if m.get("status") in ("done", "discarded", "blocked", "needs_input"):
                continue
            if m.get("waiting_on") != "agent":
                continue
            if m.get("agent_state") in ("running",):
                continue
            with self._lock:
                if cid in self._active:
                    continue
            self.dispatch(cid, agent=m.get("assignee") or None, sync=False)
            launched.append(cid)
        return launched

    def dispatch(
        self,
        card_id: str,
        agent: str | None = None,
        sync: bool = False,
    ) -> dict[str, Any]:
        cfg = load_config(self.wb)
        cards = load_all_cards(self.wb)
        card = find_card(cards, card_id)
        if not card:
            raise KeyError(f"Card not found: {card_id}")

        cid = card["meta"].get("id", card["stem"])
        chosen_agent = detect_default_agent(
            explicit=agent or card["meta"].get("assignee", ""),
            config=cfg,
        )
        runner = get_runner(chosen_agent)

        with self._lock:
            if cid in self._active:
                return {"card_id": cid, "status": "already_running", "agent": chosen_agent}
            # Reserve slot immediately
            entry: dict[str, Any] = {
                "card_id": cid,
                "agent": chosen_agent,
                "proc": None,
                "cancelled": False,
                "log_path": None,
                "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
            }
            self._active[cid] = entry

        # Update card state to queued/active
        update_frontmatter(
            card["path"],
            {
                "assignee": chosen_agent,
                "status": "active",
                "waiting_on": "agent",
                "ping_kind": "",
                "agent_state": "queued",
            },
        )

        if sync:
            self._execute_run(cid, card["path"], runner, cfg, entry)
            return {
                "card_id": cid,
                "agent": chosen_agent,
                "log_path": str(entry.get("log_path") or ""),
                "returncode": entry.get("returncode"),
            }

        t = threading.Thread(
            target=self._execute_run,
            args=(cid, card["path"], runner, cfg, entry),
            daemon=True,
            name=f"wb-run-{cid}",
        )
        entry["thread"] = t
        t.start()
        return {"card_id": cid, "status": "dispatched", "agent": chosen_agent}

    def _execute_run(
        self,
        cid: str,
        card_path: Path,
        runner: AgentRunner,
        cfg: dict[str, Any],
        entry: dict[str, Any],
    ) -> None:
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        log_path = self.runs_dir / f"{cid}-{ts}.log"
        entry["log_path"] = log_path

        try:
            card = parse_card(card_path)
            all_cards = load_all_cards(self.wb)
            phase = determine_phase(card)

            # ALWAYS isolate dispatched runs in a per-ticket git worktree
            wt_dir = ensure_card_worktree(self.repo_root, card)
            card = parse_card(card_path)
            prompt = build_ticket_packet(self.repo_root, wt_dir, card, all_cards, phase, cfg)
            extra_dirs = [self.wb]
            git_dir = self.repo_root / ".git"
            if git_dir.is_dir():
                extra_dirs.append(git_dir)
            cmd = runner.build_command(prompt, cfg, extra_dirs=extra_dirs)

            update_frontmatter(
                card_path,
                {
                    "agent_state": "running",
                    "last_run_log": log_path.name,
                },
            )

            env = os.environ.copy()
            env["WB_CARD"] = cid
            env["WB_DISPATCHED"] = "1"
            bin_dir = str(KIT_ROOT / "bin")
            env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")

            with log_path.open("w", encoding="utf-8") as lf:
                lf.write(f"=== Workbench Run: {cid} ({runner.name} | phase={phase}) ===\n")
                lf.write(f"Worktree: {wt_dir}\n")
                lf.write(f"Started:  {entry['started_at']}\n\n")
                lf.flush()

                proc = subprocess.Popen(
                    cmd,
                    cwd=str(wt_dir),
                    env=env,
                    stdout=lf,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                entry["proc"] = proc
                rc = proc.wait()
                entry["returncode"] = rc
                lf.write(f"\n=== Exited with code {rc} ===\n")

            if entry.get("cancelled"):
                update_frontmatter(card_path, {"agent_state": "idle", "waiting_on": "none"})
                return

            refreshed = parse_card(card_path)
            already_pinged = refreshed["meta"].get("waiting_on") == "lead"
            is_closed = refreshed["meta"].get("status") in ("done", "discarded")

            if rc != 0:
                if not already_pinged:
                    tail = _summarize_log_tail(log_path)
                    ping_card(
                        self.wb,
                        cid,
                        kind="blocker",
                        message=f"Headless run ({runner.name}) exited {rc}: {tail}",
                        author=runner.name,
                        notify=True,
                    )
                update_frontmatter(card_path, {"agent_state": "errored"})
            else:
                if not already_pinged and not is_closed:
                    tail = _summarize_log_tail(log_path)
                    default_kind = "approval" if phase in ("planning", "epic") else "review"
                    ping_card(
                        self.wb,
                        cid,
                        kind=default_kind,
                        message=f"Run finished ({runner.name}): {tail}",
                        author=runner.name,
                        notify=True,
                    )
                else:
                    update_frontmatter(card_path, {"agent_state": "idle"})
        except Exception as exc:
            entry["returncode"] = 1
            try:
                log_path.write_text(f"Dispatcher error: {exc}\n", encoding="utf-8")
                ping_card(
                    self.wb,
                    cid,
                    kind="blocker",
                    message=f"Dispatcher error: {exc}",
                    author="wb",
                    notify=True,
                )
                update_frontmatter(card_path, {"agent_state": "errored"})
            except Exception:
                pass
        finally:
            with self._lock:
                self._active.pop(cid, None)

    def cancel(self, card_id: str) -> bool:
        with self._lock:
            entry = self._active.get(card_id)
        if not entry:
            return False
        entry["cancelled"] = True
        proc = entry.get("proc")
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
        return True

    def get_latest_log(self, card_id: str, max_bytes: int = 32000) -> dict[str, Any]:
        logs = sorted(self.runs_dir.glob(f"{card_id}-*.log"))
        if not logs:
            return {"card_id": card_id, "log_name": "", "content": "", "runs": []}
        latest = logs[-1]
        raw = latest.read_text(encoding="utf-8", errors="replace")
        if len(raw) > max_bytes:
            raw = "... (truncated) ...\n" + raw[-max_bytes:]
        return {
            "card_id": card_id,
            "log_name": latest.name,
            "content": raw,
            "runs": [p.name for p in logs[-10:]],
        }
