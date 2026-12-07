"""Shared core helpers for wb CLI and wb ui (stdlib-only Python 3)."""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

KIT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = KIT_ROOT / "templates" / "workbench"
TMUX_CONF = KIT_ROOT / "templates" / "tmux.conf"

CARD_DIRS = {
    "epic": "epics",
    "plan": "plans",
    "explore": "explore",
    "fya": "fya",
}

VALID_PING_KINDS = {"approval", "question", "blocker", "review", ""}

DEFAULT_CONFIG: dict[str, Any] = {
    "default_agent": "",
    "auto_dispatch_subtickets": False,
    "notifications": "os",  # os | ui | none
    "max_concurrency": 2,
    "agy_mode": "accept-edits",
    "claude_permission_mode": "acceptEdits",
}


# ---------------------------------------------------------------------------
# Git & path helpers
# ---------------------------------------------------------------------------

def run_cmd(
    args: list[str],
    cwd: Path | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        check=check,
    )


def get_repo_root(start: Path | None = None) -> Path:
    cwd = start or Path.cwd()
    res = run_cmd(["git", "rev-parse", "--show-toplevel"], cwd=cwd, check=False)
    if res.returncode == 0 and res.stdout.strip():
        return Path(res.stdout.strip()).resolve()
    return cwd.resolve()


def get_main_repo_root(start: Path | None = None) -> Path:
    """Resolve the primary repository root even when invoked inside a git worktree."""
    cwd = start or Path.cwd()
    res = run_cmd(["git", "rev-parse", "--git-common-dir"], cwd=cwd, check=False)
    if res.returncode == 0 and res.stdout.strip():
        common = Path(res.stdout.strip())
        if not common.is_absolute():
            common = (cwd / common).resolve()
        else:
            common = common.resolve()
        if common.name == ".git":
            return common.parent
    return get_repo_root(cwd)


def get_current_branch(start: Path | None = None) -> str:
    cwd = start or Path.cwd()
    res = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, check=False)
    if res.returncode == 0:
        branch = res.stdout.strip()
        if branch and branch != "HEAD":
            return branch
    return ""


def workbench_dir(start: Path | None = None) -> Path:
    return get_repo_root(start) / ".workbench"


def ensure_workbench(root: Path) -> Path:
    wb = root / ".workbench"
    if not wb.exists():
        for sub in CARD_DIRS.values():
            (wb / sub).mkdir(parents=True, exist_ok=True)
    return wb


def slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:max_len].rstrip("-")) or "untitled"


# ---------------------------------------------------------------------------
# Minimal YAML frontmatter parser / serializer (stdlib-only)
# ---------------------------------------------------------------------------

def extract_section(body: str, heading: str) -> str:
    pattern = rf"^##\s+{re.escape(heading)}\s*$"
    lines = body.splitlines()
    capture = False
    out: list[str] = []
    for line in lines:
        if re.match(pattern, line.strip()):
            capture = True
            continue
        if capture:
            if line.startswith("## "):
                break
            cleaned = re.sub(r"<!--.*?-->", "", line).strip()
            if cleaned:
                out.append(cleaned)
    return " ".join(out)[:240]


def parse_card(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    body = raw
    if raw.startswith("---\n"):
        end = raw.find("\n---\n", 4)
        if end != -1:
            fm_block = raw[4:end]
            body = raw[end + 5 :]
            for line in fm_block.splitlines():
                if ":" not in line or line.lstrip().startswith("#"):
                    continue
                k, v = line.split(":", 1)
                val = v.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                    val = val[1:-1]
                meta[k.strip()] = val

    title = ""
    for line in body.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break

    unverified = len(re.findall(r"\|\s*unverified\s*\|", body, flags=re.IGNORECASE))
    invalidated = len(re.findall(r"\|\s*invalidated\s*\|", body, flags=re.IGNORECASE))

    why = extract_section(body, "Why We Came Here")
    goal = extract_section(body, "Goal & Scope") or extract_section(body, "Objective")

    return {
        "path": path,
        "stem": path.stem,
        "meta": meta,
        "title": title or path.stem,
        "body": body,
        "unverified_assumptions": unverified,
        "invalidated_assumptions": invalidated,
        "why": why,
        "goal": goal,
    }


def update_frontmatter(path: Path, updates: dict[str, str]) -> None:
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---\n"):
        return
    end = raw.find("\n---\n", 4)
    if end == -1:
        return
    fm_lines = raw[4:end].splitlines()
    body = raw[end + 5 :]
    seen: set[str] = set()
    new_lines: list[str] = []
    for line in fm_lines:
        if ":" in line and not line.lstrip().startswith("#"):
            key = line.split(":", 1)[0].strip()
            if key in updates:
                new_lines.append(f'{key}: "{updates[key]}"')
                seen.add(key)
                continue
        new_lines.append(line)
    for key, val in updates.items():
        if key not in seen:
            new_lines.append(f'{key}: "{val}"')
    path.write_text("---\n" + "\n".join(new_lines) + "\n---\n" + body, encoding="utf-8")


def load_all_cards(wb: Path) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for folder in CARD_DIRS.values():
        d = wb / folder
        if not d.is_dir():
            continue
        for md in sorted(d.glob("*.md")):
            cards.append(parse_card(md))
    return cards


def strip_wikilink(val: str) -> str:
    val = val.strip()
    if val.startswith("[[") and val.endswith("]]"):
        return val[2:-2].split("|", 1)[0]
    return val


def find_card(cards: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    q = strip_wikilink(query).lower()
    for c in cards:
        cid = c["meta"].get("id", "").lower()
        if cid == q or c["stem"].lower() == q:
            return c
    for c in cards:
        if c["stem"].lower().startswith(q + "-") or c["meta"].get("id", "").lower() == q:
            return c
    return None


def breadcrumb_chain(card: dict[str, Any], cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    cur: dict[str, Any] | None = card
    while cur is not None:
        cid = cur["meta"].get("id", cur["stem"])
        if cid in seen:
            break
        seen.add(cid)
        chain.append(cur)
        parent_ref = strip_wikilink(cur["meta"].get("parent", ""))
        if not parent_ref or parent_ref == cur["stem"]:
            break
        cur = find_card(cards, parent_ref)
    chain.reverse()
    return chain


def format_banner(card: dict[str, Any], cards: list[dict[str, Any]]) -> str:
    chain = breadcrumb_chain(card, cards)
    parts: list[str] = []
    for c in chain:
        cid = c["meta"].get("id", c["stem"])
        short_title = re.sub(rf"^{re.escape(cid)}(\s*\[[^\]]+\])?:\s*", "", c["title"])
        kind = c["meta"].get("kind", "")
        if kind:
            parts.append(f"{cid} [{kind}]: {short_title}")
        else:
            parts.append(f"{cid}: {short_title}")
    trail = " > ".join(parts)
    extras: list[str] = []
    branch = card["meta"].get("branch", "")
    if branch:
        extras.append(f"branch: {branch}")
    unv = card["unverified_assumptions"]
    inv = card["invalidated_assumptions"]
    if inv:
        extras.append(f"! {inv} invalidated")
    if unv:
        extras.append(f"{unv} unverified assumptions")
    if extras:
        return f"{trail}  |  " + "  |  ".join(extras)
    return trail


# ---------------------------------------------------------------------------
# Next ID allocation & template rendering
# ---------------------------------------------------------------------------

def next_epic_id(wb: Path) -> str:
    nums = [0]
    for p in (wb / "epics").glob("E*.md"):
        m = re.match(r"^E(\d+)", p.name)
        if m:
            nums.append(int(m.group(1)))
    return f"E{max(nums) + 1:02d}"


def next_plan_id(wb: Path, epic_id: str) -> str:
    nums = [0]
    prefix = f"{epic_id}-T" if epic_id else "P"
    for p in (wb / "plans").glob(f"{prefix}*.md"):
        m = re.match(rf"^{re.escape(prefix)}(\d+)", p.name)
        if m:
            nums.append(int(m.group(1)))
    if epic_id:
        return f"{epic_id}-T{max(nums) + 1}"
    return f"P{max(nums) + 1:02d}"


def next_explore_id(wb: Path, parent_id: str) -> str:
    nums = [0]
    prefix = f"{parent_id}-X"
    for p in (wb / "explore").glob(f"{prefix}*.md"):
        m = re.match(rf"^{re.escape(prefix)}(\d+)", p.name)
        if m:
            nums.append(int(m.group(1)))
    return f"{parent_id}-X{max(nums) + 1}"


def next_fya_id(wb: Path) -> str:
    nums = [0]
    for p in (wb / "fya").glob("FYA-*.md"):
        m = re.match(r"^FYA-(\d+)", p.name)
        if m:
            nums.append(int(m.group(1)))
    return f"FYA-{max(nums) + 1:03d}"


def render_template(name: str, values: dict[str, str]) -> str:
    tpl_path = TEMPLATE_DIR / f"{name}.md"
    content = tpl_path.read_text(encoding="utf-8")
    for k, v in values.items():
        content = content.replace("{{" + k + "}}", v)
    return content


# ---------------------------------------------------------------------------
# Per-repo workbench config, agent detection, threads, worktrees & pings
# ---------------------------------------------------------------------------

def _parse_bool(val: str) -> bool:
    return val.strip().lower() in ("1", "true", "yes", "on")


def load_config(wb: Path) -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    cfg_path = wb / "config.json"
    if cfg_path.is_file():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for k in DEFAULT_CONFIG:
                    if k in loaded:
                        cfg[k] = loaded[k]
        except (json.JSONDecodeError, OSError):
            pass

    if os.environ.get("WB_AGENT"):
        cfg["default_agent"] = os.environ["WB_AGENT"].strip()
    if "WB_AUTO_DISPATCH_SUBTICKETS" in os.environ:
        cfg["auto_dispatch_subtickets"] = _parse_bool(os.environ["WB_AUTO_DISPATCH_SUBTICKETS"])
    if os.environ.get("WB_NOTIFICATIONS"):
        mode = os.environ["WB_NOTIFICATIONS"].strip().lower()
        if mode in ("os", "ui", "none"):
            cfg["notifications"] = mode
    if os.environ.get("WB_MAX_CONCURRENCY"):
        try:
            cfg["max_concurrency"] = max(1, int(os.environ["WB_MAX_CONCURRENCY"]))
        except ValueError:
            pass
    if os.environ.get("WB_AGY_MODE"):
        cfg["agy_mode"] = os.environ["WB_AGY_MODE"].strip()
    if os.environ.get("WB_CLAUDE_PERMISSION_MODE"):
        cfg["claude_permission_mode"] = os.environ["WB_CLAUDE_PERMISSION_MODE"].strip()
    return cfg


def save_config(wb: Path, updates: dict[str, Any]) -> dict[str, Any]:
    wb.mkdir(parents=True, exist_ok=True)
    cfg_path = wb / "config.json"
    current: dict[str, Any] = dict(DEFAULT_CONFIG)
    if cfg_path.is_file():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                current.update(loaded)
        except (json.JSONDecodeError, OSError):
            pass

    for k, v in updates.items():
        if k not in DEFAULT_CONFIG:
            continue
        if k == "auto_dispatch_subtickets":
            current[k] = bool(v)
        elif k == "notifications":
            s = str(v).strip().lower()
            if s not in ("os", "ui", "none"):
                raise ValueError(f"Invalid notifications mode: {s}")
            current[k] = s
        elif k == "max_concurrency":
            current[k] = max(1, min(8, int(v)))
        else:
            current[k] = str(v).strip()

    tmp = cfg_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, cfg_path)
    return load_config(wb)


def detect_default_agent(explicit: str = "", config: dict[str, Any] | None = None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()
    if config and str(config.get("default_agent", "")).strip():
        return str(config["default_agent"]).strip()
    env_agent = os.environ.get("WB_AGENT", "").strip()
    if env_agent:
        return env_agent
    for candidate in ("agy", "claude"):
        if shutil.which(candidate):
            return candidate
    return "agy"


def parse_thread(body: str) -> list[dict[str, str]]:
    """Parse structured entries from ## Thread."""
    entries: list[dict[str, str]] = []
    in_section = False
    pat = re.compile(
        r"^-\s+\*\*\[([^\]]+)\]\s+@([a-zA-Z0-9_-]+)(?:\s+\(([^)]+)\))?:\*\*\s*(.*)$"
    )
    for line in body.splitlines():
        stripped = line.strip()
        if re.match(r"^##\s+Thread\s*$", stripped, re.IGNORECASE):
            in_section = True
            continue
        if in_section and stripped.startswith("## "):
            break
        if not in_section or not stripped:
            continue
        m = pat.match(stripped)
        if m:
            entries.append(
                {
                    "timestamp": m.group(1).strip(),
                    "author": m.group(2).strip(),
                    "tag": (m.group(3) or "").strip(),
                    "message": m.group(4).strip(),
                }
            )
    return entries


def append_thread_entry(
    path: Path,
    author: str,
    message: str,
    tag: str = "",
) -> dict[str, str]:
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    clean_msg = " ".join(line.strip() for line in message.strip().splitlines() if line.strip())
    tag_part = f" ({tag})" if tag else ""
    entry_line = f"- **[{ts}] @{author}{tag_part}:** {clean_msg}\n"

    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)
    thread_idx: int | None = None
    insert_idx: int | None = None

    for idx, line in enumerate(lines):
        if re.match(r"^##\s+Thread\s*$", line.strip(), re.IGNORECASE):
            thread_idx = idx
            continue
        if thread_idx is not None and line.startswith("## "):
            insert_idx = idx
            break

    if thread_idx is None:
        sep = "\n" if raw.endswith("\n") else "\n\n"
        path.write_text(raw + f"{sep}## Thread\n{entry_line}", encoding="utf-8")
    else:
        if insert_idx is None:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            lines.append(entry_line)
        else:
            lines.insert(insert_idx, entry_line)
        path.write_text("".join(lines), encoding="utf-8")

    return {"timestamp": ts, "author": author, "tag": tag, "message": clean_msg}


def ensure_card_worktree(main_repo: Path, card: dict[str, Any]) -> Path:
    """Guarantee an isolated git worktree sharing .workbench/ for a card."""
    main_repo = main_repo.resolve()
    wb = ensure_workbench(main_repo)
    existing_wt = card["meta"].get("worktree", "").strip()
    if existing_wt:
        wt_path = Path(existing_wt).expanduser()
        if wt_path.is_dir():
            wt_wb = wt_path / ".workbench"
            if not wt_wb.exists():
                os.symlink(str(wb), str(wt_wb))
            return wt_path.resolve()

    cid = card["meta"].get("id", card["stem"])
    stem = card["stem"]
    branch = card["meta"].get("branch", "").strip()
    if not branch or branch in ("main", "master"):
        branch = f"wb/{stem}"

    wt_base = Path(
        os.environ.get("WB_WORKTREE_ROOT", str(Path.home() / ".worktrees"))
    ).expanduser()
    wt_dir = wt_base / main_repo.name / stem
    wt_dir.parent.mkdir(parents=True, exist_ok=True)

    # Check if branch already exists
    ref_check = run_cmd(
        ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
        cwd=main_repo,
        check=False,
    )
    if ref_check.returncode == 0:
        cmd = ["git", "worktree", "add", str(wt_dir), branch]
    else:
        cmd = ["git", "worktree", "add", "-b", branch, str(wt_dir)]

    res = run_cmd(cmd, cwd=main_repo, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to create worktree for {cid}: {res.stderr.strip()}")

    wt_wb = wt_dir / ".workbench"
    if not wt_wb.exists():
        os.symlink(str(wb), str(wt_wb))

    update_frontmatter(
        card["path"],
        {"worktree": str(wt_dir.resolve()), "branch": branch},
    )
    return wt_dir.resolve()


def send_notification(title: str, message: str, mode: str = "os") -> bool:
    """Fire a non-blocking OS desktop notification when mode == 'os'."""
    if mode != "os":
        return False
    safe_title = title.replace('"', "'")[:80]
    safe_msg = message.replace('"', "'")[:220]
    try:
        if sys.platform == "darwin" and shutil.which("osascript"):
            script = f'display notification "{safe_msg}" with title "{safe_title}"'
            subprocess.Popen(
                ["osascript", "-e", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        if shutil.which("notify-send"):
            subprocess.Popen(
                ["notify-send", safe_title, safe_msg],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
    except OSError:
        return False
    return False


def ping_card(
    wb: Path,
    card_id: str,
    kind: str,
    message: str,
    author: str = "agent",
    notify: bool = True,
) -> dict[str, Any]:
    if kind not in VALID_PING_KINDS or not kind:
        raise ValueError(f"Invalid ping kind: {kind}")
    cards = load_all_cards(wb)
    card = find_card(cards, card_id)
    if not card:
        raise KeyError(f"Card not found: {card_id}")

    cid = card["meta"].get("id", card["stem"])
    append_thread_entry(card["path"], author=author, message=f"@lead {message}", tag=kind)
    update_frontmatter(
        card["path"],
        {
            "status": "needs_input",
            "waiting_on": "lead",
            "ping_kind": kind,
            "ping_summary": message[:160].replace('"', "'"),
            "agent_state": "idle",
        },
    )
    if notify:
        cfg = load_config(wb)
        send_notification(
            f"Workbench [{kind.upper()}] {cid}",
            message,
            mode=cfg.get("notifications", "os"),
        )
    return parse_card(card["path"])

