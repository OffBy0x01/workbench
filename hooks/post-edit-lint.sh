#!/usr/bin/env bash
# Fast file-scoped linter fallback for secondary worktrees (where VS Code's
# main window Problems tab may not index the worktree).
#
# Usage:
#   post-edit-lint.sh --format claude   (PostToolUse hook in Claude Code)
#   post-edit-lint.sh --format agy      (Stop or PostToolUse hook in agy)

set -euo pipefail

FORMAT="claude"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --format) FORMAT="$2"; shift 2 ;;
    *) shift ;;
  esac
done

INPUT="$(cat || true)"

# Extract file path and cwd from stdin JSON (supports both Claude Code & agy payloads)
FILE_PATH="$(python3 -c '
import json, sys
try:
    d = json.loads(sys.stdin.read() or "{}")
except Exception:
    d = {}
# Claude Code: tool_input.file_path; agy: toolCall.args.Path / TargetFile
ti = d.get("tool_input") or (d.get("toolCall") or {}).get("args") or {}
print(ti.get("file_path") or ti.get("Path") or ti.get("TargetFile") or "")
' <<< "$INPUT")"

if [[ -z "$FILE_PATH" || ! -f "$FILE_PATH" ]]; then
  echo "{}"
  exit 0
fi

LINT_OUT=""
EXT="${FILE_PATH##*.}"

case "$EXT" in
  py)
    if command -v ruff >/dev/null 2>&1; then
      LINT_OUT="$(ruff check --quiet "$FILE_PATH" 2>&1 || true)"
    fi
    ;;
  ts|tsx|js|jsx|mjs|cjs)
    if command -v oxlint >/dev/null 2>&1; then
      LINT_OUT="$(oxlint "$FILE_PATH" 2>&1 || true)"
    elif [[ -x ./node_modules/.bin/eslint ]]; then
      LINT_OUT="$(./node_modules/.bin/eslint --quiet "$FILE_PATH" 2>&1 || true)"
    fi
    ;;
  sh|bash)
    if command -v shellcheck >/dev/null 2>&1; then
      LINT_OUT="$(shellcheck -f gcc "$FILE_PATH" 2>&1 || true)"
    fi
    ;;
  go)
    if command -v go >/dev/null 2>&1; then
      LINT_OUT="$(go vet "$(dirname "$FILE_PATH")" 2>&1 || true)"
    fi
    ;;
esac

if [[ -z "$LINT_OUT" ]]; then
  echo "{}"
  exit 0
fi

if [[ "$FORMAT" == "claude" ]]; then
  python3 -c '
import json, sys
msg = "Post-edit lint issues in " + sys.argv[1] + ":\n" + sys.stdin.read().strip()
print(json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "additionalContext": msg[:4000]
    }
}))
' "$FILE_PATH" <<< "$LINT_OUT"
else
  # agy PostToolUse expects {} on stdout; print diagnostics to stderr for visibility
  printf '%s\n' "$LINT_OUT" >&2
  echo "{}"
fi
