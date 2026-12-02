#!/usr/bin/env python3
"""Cross-platform SessionStart hook for agy and claude-code.

Reads hook JSON from stdin, queries `wb context --json` for the session's cwd,
and emits the appropriate platform payload to inject the live breadcrumb,
parent intent, and open assumptions into turn 1.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

WB_BIN = Path(__file__).resolve().parent.parent / "bin" / "wb"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--format", choices=["agy", "claude"], required=True)
    args = parser.parse_args()

    raw_stdin = sys.stdin.read().strip()
    cwd = ""
    if raw_stdin:
        try:
            payload = json.loads(raw_stdin)
            cwd = payload.get("cwd") or ""
            if not cwd and isinstance(payload.get("workspacePaths"), list) and payload["workspacePaths"]:
                cwd = payload["workspacePaths"][0]
        except json.JSONDecodeError:
            pass

    cmd = [sys.executable, str(WB_BIN), "context", "--json"]
    if cwd:
        cmd += ["--cwd", cwd]

    res = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if res.returncode != 0 or not res.stdout.strip():
        print("{}")
        return 0

    try:
        ctx = json.loads(res.stdout)
    except json.JSONDecodeError:
        print("{}")
        return 0

    summary = ctx.get("summary", "").strip()
    if not summary:
        print("{}")
        return 0

    if args.format == "agy":
        out = {
            "injectSteps": [
                {
                    "systemMessage": {
                        "systemMessage": summary,
                    }
                }
            ]
        }
    else:
        out = {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": summary,
            }
        }

    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
