"""Shared core helpers for wb CLI and wb ui (stdlib-only Python 3)."""

from __future__ import annotations

import re
import shutil
import subprocess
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
        base_src = TEMPLATE_DIR / "board.base"
        if base_src.is_file() and not (wb / "board.base").exists():
            shutil.copyfile(base_src, wb / "board.base")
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
