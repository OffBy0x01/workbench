"""Local Tech Lead Console web server for .workbench/ (stdlib-only Python 3).

Combines an Asana/Linear-style issue board with a built-in stateless headless
agent dispatcher (`wb_runner.TicketDispatcher`) supporting both `agy` and `claude`.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from wb_core import (
    CARD_DIRS,
    KIT_ROOT,
    append_thread_entry,
    breadcrumb_chain,
    ensure_workbench,
    find_card,
    get_current_branch,
    get_main_repo_root,
    load_all_cards,
    load_config,
    next_epic_id,
    next_explore_id,
    next_fya_id,
    next_plan_id,
    parse_card,
    parse_thread,
    ping_card,
    render_template,
    save_config,
    slugify,
    strip_wikilink,
    update_frontmatter,
)
from wb_runner import TicketDispatcher

WB_BIN = KIT_ROOT / "bin" / "wb"
UI_HTML_PATH = KIT_ROOT / "templates" / "ui" / "index.html"
VALID_STATUSES = {"inbox", "planned", "active", "needs_input", "blocked", "done", "discarded"}
VALID_AUTONOMY = {"gated", "pattern-extension"}
VALID_ASSUMPTION_STATUSES = {"unverified", "verified", "invalidated"}
ALLOWED_PATCH_FIELDS = {
    "status",
    "autonomy",
    "kind",
    "parent",
    "epic",
    "branch",
    "session",
    "assignee",
    "waiting_on",
    "ping_kind",
    "plan_approved",
}


# ---------------------------------------------------------------------------
# Markdown parsing & mutation helpers for UI
# ---------------------------------------------------------------------------

def parse_assumptions(body: str) -> list[dict[str, str]]:
    """Extract structured rows from ## Assumptions or ## Cross-Cutting Assumptions."""
    rows: list[dict[str, str]] = []
    in_section = False
    for line in body.splitlines():
        stripped = line.strip()
        if re.match(r"^##\s+(Cross-Cutting\s+)?Assumptions\s*$", stripped, re.IGNORECASE):
            in_section = True
            continue
        if in_section and stripped.startswith("## "):
            break
        if not in_section or not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 5:
            continue
        first = cells[0].lower()
        if first in ("id", "") or all(ch in "-: " for ch in cells[0]):
            continue
        rows.append(
            {
                "id": cells[0],
                "text": cells[1],
                "verify_via": cells[2],
                "status": cells[3].lower(),
                "if_false": cells[4],
            }
        )
    return rows


def update_assumption_status(path: Path, assumption_id: str, new_status: str) -> bool:
    """Update the status column of a specific assumption row in a card file."""
    if new_status not in VALID_ASSUMPTION_STATUSES:
        return False
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)
    in_section = False
    updated = False
    target = assumption_id.strip().lower()

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if re.match(r"^##\s+(Cross-Cutting\s+)?Assumptions\s*$", stripped, re.IGNORECASE):
            in_section = True
            continue
        if in_section and stripped.startswith("## "):
            break
        if not in_section or not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 5:
            continue
        if cells[0].lower() == target:
            cells[3] = new_status
            ending = "\n" if line.endswith("\n") else ""
            lines[idx] = "| " + " | ".join(cells) + " |" + ending
            updated = True
            break

    if updated:
        path.write_text("".join(lines), encoding="utf-8")
    return updated


def update_card_body(path: Path, new_body: str) -> None:
    raw = path.read_text(encoding="utf-8")
    if raw.startswith("---\n"):
        end = raw.find("\n---\n", 4)
        if end != -1:
            header = raw[: end + 5]
            cleaned = new_body.lstrip("\n")
            if cleaned and not cleaned.endswith("\n"):
                cleaned += "\n"
            path.write_text(header + "\n" + cleaned, encoding="utf-8")
            return
    path.write_text(new_body, encoding="utf-8")


def parse_steps_progress(body: str) -> tuple[int, int]:
    done = len(re.findall(r"^\s*-\s*\[[xX]\]\s+", body, re.MULTILINE))
    todo = len(re.findall(r"^\s*-\s*\[\s\]\s+", body, re.MULTILINE))
    return done, done + todo


def serialize_card(
    card: dict[str, Any],
    all_cards: list[dict[str, Any]],
    repo_root: Path,
) -> dict[str, Any]:
    m = card["meta"]
    assumptions = parse_assumptions(card["body"])
    thread = parse_thread(card["body"])
    steps_done, steps_total = parse_steps_progress(card["body"])
    chain = breadcrumb_chain(card, all_cards)
    parent_stem = strip_wikilink(m.get("parent", ""))
    epic_stem = strip_wikilink(m.get("epic", ""))
    parent_card = find_card(all_cards, parent_stem) if parent_stem else None
    epic_card = find_card(all_cards, epic_stem) if epic_stem else None

    try:
        rel_path = str(card["path"].resolve().relative_to(repo_root.resolve()))
    except ValueError:
        rel_path = str(card["path"])

    cid = m.get("id", card["stem"])
    clean_title = re.sub(rf"^{re.escape(cid)}(\s*\[[^\]]+\])?:\s*", "", card["title"])

    return {
        "id": cid,
        "stem": card["stem"],
        "type": m.get("type", "fya"),
        "kind": m.get("kind", ""),
        "title": clean_title,
        "full_title": card["title"],
        "status": m.get("status", "inbox"),
        "autonomy": m.get("autonomy", "gated"),
        "plan_approved": m.get("plan_approved", "false").lower() == "true",
        "assignee": m.get("assignee", ""),
        "waiting_on": m.get("waiting_on", "none"),
        "ping_kind": m.get("ping_kind", ""),
        "ping_summary": m.get("ping_summary", ""),
        "agent_state": m.get("agent_state", "idle"),
        "last_run_log": m.get("last_run_log", ""),
        "parent": parent_card["meta"].get("id", parent_card["stem"]) if parent_card else parent_stem,
        "parent_stem": parent_stem,
        "epic": epic_card["meta"].get("id", epic_card["stem"]) if epic_card else epic_stem,
        "epic_stem": epic_stem,
        "branch": m.get("branch", ""),
        "worktree": m.get("worktree", ""),
        "session": m.get("session", ""),
        "created": m.get("created", ""),
        "path": str(card["path"].resolve()),
        "rel_path": rel_path,
        "why": card["why"],
        "goal": card["goal"],
        "body": card["body"],
        "assumptions": assumptions,
        "thread": thread,
        "unverified_assumptions": sum(1 for a in assumptions if a["status"] == "unverified"),
        "invalidated_assumptions": sum(1 for a in assumptions if a["status"] == "invalidated"),
        "verified_assumptions": sum(1 for a in assumptions if a["status"] == "verified"),
        "steps_done": steps_done,
        "steps_total": steps_total,
        "breadcrumbs": [
            {"id": c["meta"].get("id", c["stem"]), "title": c["title"], "type": c["meta"].get("type", "")}
            for c in chain
        ],
    }


def list_adrs(repo_root: Path) -> list[dict[str, str]]:
    adrs_dir = repo_root / "docs" / "adrs"
    if not adrs_dir.is_dir():
        return []
    items: list[dict[str, str]] = []
    for p in sorted(adrs_dir.glob("*.md")):
        title = p.stem
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.startswith("# "):
                    title = line[2:].strip()
                    break
        except OSError:
            pass
        items.append(
            {
                "name": p.name,
                "title": title,
                "path": str(p.resolve()),
                "rel_path": f"docs/adrs/{p.name}",
            }
        )
    return items


def compute_mtime_token(repo_root: Path) -> str:
    wb = repo_root / ".workbench"
    latest = 0.0
    count = 0
    for folder in (*CARD_DIRS.values(), "runs"):
        d = wb / folder
        if not d.is_dir():
            continue
        for f in d.iterdir():
            if f.suffix not in (".md", ".log"):
                continue
            try:
                st = f.stat()
                count += 1
                if st.st_mtime > latest:
                    latest = st.st_mtime
            except OSError:
                pass
    cfg_path = wb / "config.json"
    if cfg_path.is_file():
        try:
            st = cfg_path.stat()
            if st.st_mtime > latest:
                latest = st.st_mtime
        except OSError:
            pass
    return f"{count}:{int(latest * 1000)}"


# ---------------------------------------------------------------------------
# Stateful workbench operations exposed over REST
# ---------------------------------------------------------------------------

class WorkbenchService:
    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()
        self.lock = threading.Lock()
        ensure_workbench(self.repo_root)
        self.dispatcher = TicketDispatcher(self.repo_root)

    @property
    def wb(self) -> Path:
        return ensure_workbench(self.repo_root)

    def get_state(self) -> dict[str, Any]:
        with self.lock:
            cards = load_all_cards(self.wb)
            serialized = [serialize_card(c, cards, self.repo_root) for c in cards]
            needs_you = sum(
                1
                for c in serialized
                if c["status"] not in ("done", "discarded")
                and (c["waiting_on"] == "lead" or c["status"] == "needs_input")
            )
            return {
                "repo_name": self.repo_root.name,
                "repo_root": str(self.repo_root),
                "branch": get_current_branch(self.repo_root),
                "mtime_token": compute_mtime_token(self.repo_root),
                "needs_you_count": needs_you,
                "config": load_config(self.wb),
                "dispatcher": self.dispatcher.status(),
                "cards": serialized,
                "adrs": list_adrs(self.repo_root),
            }

    def create_card(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            ctype = str(payload.get("type", "fya")).strip().lower()
            title = str(payload.get("title", "")).strip()
            if ctype not in CARD_DIRS:
                raise ValueError(f"Invalid card type: {ctype}")
            if not title:
                raise ValueError("Title is required")

            cards = load_all_cards(self.wb)
            today = datetime.date.today().isoformat()
            slug = slugify(title)

            if ctype == "epic":
                cid = next_epic_id(self.wb)
                filename = f"{cid}-{slug}"
                path = self.wb / "epics" / f"{filename}.md"
                content = render_template(
                    "epic",
                    {"id": cid, "title": title, "filename": filename, "date": today},
                )
                path.write_text(content, encoding="utf-8")
            elif ctype == "plan":
                epic_ref = str(payload.get("epic", "")).strip()
                epic_card = find_card(cards, epic_ref) if epic_ref else None
                epic_id = epic_card["meta"].get("id", "") if epic_card else ""
                epic_link = f"[[{epic_card['stem']}]]" if epic_card else ""
                cid = next_plan_id(self.wb, epic_id)
                filename = f"{cid}-{slug}"
                path = self.wb / "plans" / f"{filename}.md"
                branch = str(payload.get("branch", "")).strip() or get_current_branch(self.repo_root)
                content = render_template(
                    "plan",
                    {
                        "id": cid,
                        "title": title,
                        "parent_link": epic_link,
                        "epic_link": epic_link,
                        "branch": branch,
                        "date": today,
                    },
                )
                path.write_text(content, encoding="utf-8")
                autonomy = str(payload.get("autonomy", "")).strip()
                if autonomy in VALID_AUTONOMY:
                    update_frontmatter(path, {"autonomy": autonomy})
            elif ctype == "explore":
                parent_ref = str(payload.get("parent", "")).strip()
                parent_card = find_card(cards, parent_ref) if parent_ref else None
                if not parent_card:
                    raise ValueError("Explore cards require a valid parent card ID")
                parent_id = parent_card["meta"].get("id", parent_card["stem"])
                epic_link = parent_card["meta"].get("epic", "") or f"[[{parent_card['stem']}]]"
                kind = str(payload.get("kind", "gotcha")).strip().lower()
                if kind not in ("gotcha", "spike"):
                    kind = "gotcha"
                use_worktree = bool(payload.get("worktree"))
                launch_tmux = bool(payload.get("open_tmux"))
                agent = str(payload.get("agent", "")).strip()
                if agent not in ("", "agy", "claude"):
                    agent = ""

                if use_worktree or launch_tmux:
                    cmd = [sys.executable, str(WB_BIN), "explore", parent_id, title, "--kind", kind]
                    if use_worktree:
                        cmd.append("--worktree")
                    if launch_tmux:
                        cmd.append("--open-tmux")
                        if agent:
                            cmd += ["--agent", agent]
                    else:
                        cmd.append("--no-tmux")
                    res = subprocess.run(
                        cmd,
                        cwd=str(self.repo_root),
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                    if res.returncode != 0:
                        raise ValueError(res.stderr.strip() or "Failed to create explore card")
                    all_cards = load_all_cards(self.wb)
                    created_line = next(
                        (ln for ln in res.stdout.splitlines() if ln.startswith("Created ")), ""
                    )
                    created_path = Path(created_line[len("Created ") :].strip())
                    created = parse_card(created_path)
                    return serialize_card(created, all_cards, self.repo_root)

                cid = next_explore_id(self.wb, parent_id)
                filename = f"{cid}-{slug}"
                path = self.wb / "explore" / f"{filename}.md"
                content = render_template(
                    "explore",
                    {
                        "id": cid,
                        "kind": kind,
                        "title": title,
                        "parent_link": f"[[{parent_card['stem']}]]",
                        "epic_link": epic_link,
                        "branch": get_current_branch(self.repo_root),
                        "worktree": "",
                        "date": today,
                    },
                )
                path.write_text(content, encoding="utf-8")
            else:
                cid = next_fya_id(self.wb)
                filename = f"{cid}-{slug}"
                path = self.wb / "fya" / f"{filename}.md"
                parent_ref = str(payload.get("parent", "")).strip()
                epic_ref = str(payload.get("epic", "")).strip()
                parent_link = ""
                epic_link = ""
                if parent_ref:
                    pc = find_card(cards, parent_ref)
                    if pc:
                        parent_link = f"[[{pc['stem']}]]"
                        epic_link = pc["meta"].get("epic", "")
                if epic_ref:
                    ec = find_card(cards, epic_ref)
                    if ec:
                        epic_link = f"[[{ec['stem']}]]"
                note = str(payload.get("note", "")).strip() or "- "
                content = render_template(
                    "fya",
                    {
                        "id": cid,
                        "title": title,
                        "parent_link": parent_link,
                        "epic_link": epic_link,
                        "note": note,
                        "date": today,
                    },
                )
                path.write_text(content, encoding="utf-8")

            extra_updates: dict[str, str] = {}
            status = str(payload.get("status", "")).strip()
            if status in VALID_STATUSES:
                extra_updates["status"] = status
            assignee = str(payload.get("assignee", "")).strip()
            if assignee:
                extra_updates["assignee"] = assignee
            if extra_updates:
                update_frontmatter(path, extra_updates)

            all_cards = load_all_cards(self.wb)
            created = parse_card(path)
            created_serialized = serialize_card(created, all_cards, self.repo_root)

        if payload.get("dispatch"):
            self.dispatcher.dispatch(created_serialized["id"], agent=payload.get("assignee") or None)
            with self.lock:
                all_cards = load_all_cards(self.wb)
                created_serialized = serialize_card(parse_card(path), all_cards, self.repo_root)
        return created_serialized

    def patch_card(self, card_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            cards = load_all_cards(self.wb)
            card = find_card(cards, card_id)
            if not card:
                raise KeyError(f"Card not found: {card_id}")

            updates: dict[str, str] = {}
            for key in ALLOWED_PATCH_FIELDS:
                if key not in payload:
                    continue
                val = str(payload[key]).strip()
                if key == "status" and val not in VALID_STATUSES:
                    raise ValueError(f"Invalid status: {val}")
                if key == "autonomy" and val not in VALID_AUTONOMY:
                    raise ValueError(f"Invalid autonomy: {val}")
                if key in ("parent", "epic") and val and not val.startswith("[["):
                    target = find_card(cards, val)
                    val = f"[[{target['stem']}]]" if target else val
                updates[key] = val

            if updates:
                update_frontmatter(card["path"], updates)
            if "body" in payload and isinstance(payload["body"], str):
                update_card_body(card["path"], payload["body"])

            all_cards = load_all_cards(self.wb)
            refreshed = parse_card(card["path"])
            return serialize_card(refreshed, all_cards, self.repo_root)

    def set_assumption_status(self, card_id: str, aid: str, status: str) -> dict[str, Any]:
        with self.lock:
            cards = load_all_cards(self.wb)
            card = find_card(cards, card_id)
            if not card:
                raise KeyError(f"Card not found: {card_id}")
            if not update_assumption_status(card["path"], aid, status.strip().lower()):
                raise ValueError(f"Could not update assumption '{aid}' to '{status}'")
            all_cards = load_all_cards(self.wb)
            refreshed = parse_card(card["path"])
            return serialize_card(refreshed, all_cards, self.repo_root)

    def promote_fya(self, card_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            cards = load_all_cards(self.wb)
            fya = find_card(cards, card_id)
            if not fya:
                raise KeyError(f"Card not found: {card_id}")
            target_type = str(payload.get("target_type", "plan")).strip().lower()
            if target_type not in ("plan", "explore"):
                raise ValueError("Promote target_type must be 'plan' or 'explore'")

            clean_title = re.sub(rf"^{re.escape(fya['meta'].get('id', ''))}:\s*", "", fya["title"])
            create_payload: dict[str, Any] = {
                "type": target_type,
                "title": clean_title,
                "epic": payload.get("epic") or strip_wikilink(fya["meta"].get("epic", "")),
                "parent": payload.get("parent") or strip_wikilink(fya["meta"].get("parent", "")),
                "kind": payload.get("kind", "gotcha"),
                "dispatch": bool(payload.get("dispatch")),
            }
        new_card = self.create_card(create_payload)
        with self.lock:
            update_frontmatter(fya["path"], {"status": "done", "waiting_on": "none"})
            raw = fya["path"].read_text(encoding="utf-8")
            note_line = f"\n- Promoted to [[{new_card['stem']}]]\n"
            fya["path"].write_text(raw.rstrip() + note_line, encoding="utf-8")
        return new_card

    def approve_card(self, card_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            cards = load_all_cards(self.wb)
            card = find_card(cards, card_id)
            if not card:
                raise KeyError(f"Card not found: {card_id}")
            cid = card["meta"].get("id", card["stem"])
            msg = str(payload.get("message", "")).strip() or "Approved. Proceed with implementation."
            append_thread_entry(card["path"], author="lead", message=msg, tag="approved")
            updates: dict[str, str] = {
                "plan_approved": "true",
                "ping_kind": "",
                "ping_summary": "",
            }
            autonomy = str(payload.get("autonomy", "")).strip()
            if autonomy in VALID_AUTONOMY:
                updates["autonomy"] = autonomy
            should_dispatch = payload.get("dispatch", True) is not False
            if should_dispatch:
                updates["status"] = "active"
                updates["waiting_on"] = "agent"
            else:
                updates["waiting_on"] = "none"
            update_frontmatter(card["path"], updates)
            agent = str(payload.get("agent", "")).strip() or None
            card_path = card["path"]

        if should_dispatch:
            self.dispatcher.dispatch(cid, agent=agent, sync=bool(payload.get("sync")))

        with self.lock:
            all_cards = load_all_cards(self.wb)
            return serialize_card(parse_card(card_path), all_cards, self.repo_root)

    def reply_card(self, card_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            cards = load_all_cards(self.wb)
            card = find_card(cards, card_id)
            if not card:
                raise KeyError(f"Card not found: {card_id}")
            cid = card["meta"].get("id", card["stem"])
            msg = str(payload.get("message", "")).strip()
            if not msg:
                raise ValueError("Reply message is required")
            tag = str(payload.get("tag", "reply")).strip()
            append_thread_entry(card["path"], author="lead", message=msg, tag=tag)
            should_dispatch = payload.get("dispatch", True) is not False
            updates = {"ping_kind": "", "ping_summary": ""}
            if should_dispatch:
                updates["status"] = "active"
                updates["waiting_on"] = "agent"
            else:
                updates["waiting_on"] = "none"
            update_frontmatter(card["path"], updates)
            agent = str(payload.get("agent", "")).strip() or None
            card_path = card["path"]

        if should_dispatch:
            self.dispatcher.dispatch(cid, agent=agent, sync=bool(payload.get("sync")))

        with self.lock:
            all_cards = load_all_cards(self.wb)
            return serialize_card(parse_card(card_path), all_cards, self.repo_root)

    def dispatch_card(self, card_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        agent = str(payload.get("agent", "")).strip() or None
        return self.dispatcher.dispatch(card_id, agent=agent, sync=bool(payload.get("sync")))

    def cancel_card(self, card_id: str) -> dict[str, Any]:
        stopped = self.dispatcher.cancel(card_id)
        return {"card_id": card_id, "cancelled": stopped}

    def get_card_logs(self, card_id: str) -> dict[str, Any]:
        return self.dispatcher.get_latest_log(card_id)

    def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            return save_config(self.wb, payload)

    def launch_card_tmux(self, card_id: str, agent: str = "") -> dict[str, Any]:
        with self.lock:
            cards = load_all_cards(self.wb)
            card = find_card(cards, card_id)
            if not card:
                raise KeyError(f"Card not found: {card_id}")
            cid = card["meta"].get("id", card["stem"])
            cmd = [sys.executable, str(WB_BIN), "go", cid, "--no-attach"]
            if agent in ("agy", "claude"):
                cmd += ["--agent", agent]
            res = subprocess.run(
                cmd,
                cwd=str(self.repo_root),
                text=True,
                capture_output=True,
                check=False,
            )
            if res.returncode != 0:
                raise ValueError(res.stderr.strip() or "Failed to launch tmux window")
            return {"ok": True, "card_id": cid, "agent": agent}

    def close_card(self, card_id: str, discard: bool = False, force: bool = False) -> dict[str, Any]:
        self.dispatcher.cancel(card_id)
        with self.lock:
            cards = load_all_cards(self.wb)
            card = find_card(cards, card_id)
            if not card:
                raise KeyError(f"Card not found: {card_id}")
            cid = card["meta"].get("id", card["stem"])
            cmd = [sys.executable, str(WB_BIN), "close", cid]
            if discard:
                cmd.append("--discard")
            if force:
                cmd.append("--force")
            res = subprocess.run(
                cmd,
                cwd=str(self.repo_root),
                text=True,
                capture_output=True,
                check=False,
            )
            if res.returncode != 0:
                raise ValueError(res.stderr.strip() or "Failed to close card")
            update_frontmatter(
                card["path"],
                {"waiting_on": "none", "ping_kind": "", "ping_summary": "", "agent_state": "idle"},
            )
            all_cards = load_all_cards(self.wb)
            refreshed = parse_card(card["path"])
            return serialize_card(refreshed, all_cards, self.repo_root)

    def get_adr_content(self, name: str) -> dict[str, str]:
        adrs_dir = (self.repo_root / "docs" / "adrs").resolve()
        safe_name = Path(name).name
        target = (adrs_dir / safe_name).resolve()
        if not target.is_file() or target.parent != adrs_dir:
            raise KeyError(f"ADR not found: {name}")
        return {
            "name": safe_name,
            "path": str(target),
            "content": target.read_text(encoding="utf-8"),
        }


# ---------------------------------------------------------------------------
# HTTP handler & server factory
# ---------------------------------------------------------------------------

def make_handler(service: WorkbenchService) -> type[BaseHTTPRequestHandler]:
    class WorkbenchHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, data: Any) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            parsed = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(parsed, dict):
                raise ValueError("Expected JSON object")
            return parsed

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path in ("/", "/index.html"):
                if not UI_HTML_PATH.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "UI template missing"})
                    return
                self._send_html(UI_HTML_PATH.read_text(encoding="utf-8"))
                return

            if path == "/api/state":
                self._send_json(HTTPStatus.OK, service.get_state())
                return

            m_logs = re.match(r"^/api/cards/([^/]+)/logs$", path)
            if m_logs:
                cid = urllib.parse.unquote(m_logs.group(1))
                self._send_json(HTTPStatus.OK, service.get_card_logs(cid))
                return

            m_adr = re.match(r"^/api/adrs/([^/]+)$", path)
            if m_adr:
                try:
                    name = urllib.parse.unquote(m_adr.group(1))
                    self._send_json(HTTPStatus.OK, service.get_adr_content(name))
                except KeyError as exc:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
                if path == "/api/cards":
                    created = service.create_card(body)
                    self._send_json(HTTPStatus.CREATED, created)
                    return

                if path == "/api/dispatcher":
                    paused = bool(body.get("paused"))
                    self._send_json(HTTPStatus.OK, service.dispatcher.set_paused(paused))
                    return

                m_assump = re.match(r"^/api/cards/([^/]+)/assumptions/([^/]+)$", path)
                if m_assump:
                    cid = urllib.parse.unquote(m_assump.group(1))
                    aid = urllib.parse.unquote(m_assump.group(2))
                    status = str(body.get("status", ""))
                    updated = service.set_assumption_status(cid, aid, status)
                    self._send_json(HTTPStatus.OK, updated)
                    return

                m_promote = re.match(r"^/api/cards/([^/]+)/promote$", path)
                if m_promote:
                    cid = urllib.parse.unquote(m_promote.group(1))
                    created = service.promote_fya(cid, body)
                    self._send_json(HTTPStatus.CREATED, created)
                    return

                m_approve = re.match(r"^/api/cards/([^/]+)/approve$", path)
                if m_approve:
                    cid = urllib.parse.unquote(m_approve.group(1))
                    updated = service.approve_card(cid, body)
                    self._send_json(HTTPStatus.OK, updated)
                    return

                m_reply = re.match(r"^/api/cards/([^/]+)/reply$", path)
                if m_reply:
                    cid = urllib.parse.unquote(m_reply.group(1))
                    updated = service.reply_card(cid, body)
                    self._send_json(HTTPStatus.OK, updated)
                    return

                m_dispatch = re.match(r"^/api/cards/([^/]+)/dispatch$", path)
                if m_dispatch:
                    cid = urllib.parse.unquote(m_dispatch.group(1))
                    result = service.dispatch_card(cid, body)
                    self._send_json(HTTPStatus.OK, result)
                    return

                m_cancel = re.match(r"^/api/cards/([^/]+)/cancel$", path)
                if m_cancel:
                    cid = urllib.parse.unquote(m_cancel.group(1))
                    self._send_json(HTTPStatus.OK, service.cancel_card(cid))
                    return

                m_ping = re.match(r"^/api/cards/([^/]+)/ping$", path)
                if m_ping:
                    cid = urllib.parse.unquote(m_ping.group(1))
                    ping_card(
                        service.wb,
                        cid,
                        kind=str(body.get("kind", "question")),
                        message=str(body.get("message", "Needs review")),
                        author=str(body.get("author", "agent")),
                        notify=bool(body.get("notify", True)),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "card_id": cid})
                    return

                m_launch = re.match(r"^/api/cards/([^/]+)/launch$", path)
                if m_launch:
                    cid = urllib.parse.unquote(m_launch.group(1))
                    agent = str(body.get("agent", "")).strip()
                    result = service.launch_card_tmux(cid, agent=agent)
                    self._send_json(HTTPStatus.OK, result)
                    return

                m_close = re.match(r"^/api/cards/([^/]+)/close$", path)
                if m_close:
                    cid = urllib.parse.unquote(m_close.group(1))
                    result = service.close_card(
                        cid,
                        discard=bool(body.get("discard")),
                        force=bool(body.get("force")),
                    )
                    self._send_json(HTTPStatus.OK, result)
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except (ValueError, RuntimeError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def do_PATCH(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            try:
                body = self._read_json()
                if parsed.path == "/api/config":
                    updated = service.update_config(body)
                    self._send_json(HTTPStatus.OK, updated)
                    return

                m_card = re.match(r"^/api/cards/([^/]+)$", parsed.path)
                if not m_card:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                    return
                cid = urllib.parse.unquote(m_card.group(1))
                updated = service.patch_card(cid, body)
                self._send_json(HTTPStatus.OK, updated)
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return WorkbenchHandler


def pick_port(preferred: int, max_tries: int = 20) -> int:
    for port in range(preferred, preferred + max_tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


def create_server(
    repo_root: Path,
    port: int = 7742,
    start_dispatcher: bool = False,
) -> tuple[ThreadingHTTPServer, int, WorkbenchService]:
    service = WorkbenchService(repo_root)
    if start_dispatcher:
        service.dispatcher.start_watcher()
    handler = make_handler(service)
    chosen = port if port == 0 else pick_port(port)
    server = ThreadingHTTPServer(("127.0.0.1", chosen), handler)
    actual_port = server.server_address[1]
    return server, actual_port, service


def serve_ui(
    repo_root: Path | None = None,
    port: int = 7742,
    open_browser: bool = True,
    enable_dispatcher: bool = True,
) -> int:
    root = repo_root or get_main_repo_root()
    server, actual_port, service = create_server(
        root,
        port=port,
        start_dispatcher=enable_dispatcher,
    )
    url = f"http://127.0.0.1:{actual_port}"
    print(f"Workbench Tech Lead Console for '{root.name}' running at {url}")
    if enable_dispatcher:
        print("Headless background dispatcher: ENABLED (isolated worktrees per ticket)")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped Workbench UI.")
    finally:
        service.dispatcher.stop_watcher()
        server.server_close()
    return 0
