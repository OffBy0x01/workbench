#!/usr/bin/env bash
# Safe, idempotent installer for agent-kit (agy + claude-code).
# Usage: ./install.sh [--dry-run] [--agy] [--claude] [--all]

set -euo pipefail

KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRY_RUN=0
DO_AGY=0
DO_CLAUDE=0

if [[ $# -eq 0 ]]; then
  DO_AGY=1
  DO_CLAUDE=1
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --agy) DO_AGY=1; shift ;;
    --claude) DO_CLAUDE=1; shift ;;
    --all) DO_AGY=1; DO_CLAUDE=1; shift ;;
    -h|--help)
      echo "Usage: $0 [--dry-run] [--agy] [--claude] [--all]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

if [[ $DO_AGY -eq 0 && $DO_CLAUDE -eq 0 ]]; then
  DO_AGY=1
  DO_CLAUDE=1
fi

run() {
  if [[ $DRY_RUN -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

link_safe() {
  local src="$1"
  local dst="$2"
  run mkdir -p "$(dirname "$dst")"
  if [[ -L "$dst" ]]; then
    run ln -sfn "$src" "$dst"
  elif [[ -e "$dst" ]]; then
    echo "  SKIP (exists and is not a symlink): $dst"
  else
    run ln -s "$src" "$dst"
    echo "  LINK $dst -> $src"
  fi
}

echo "==> Installing agent-kit from: $KIT_DIR"

# 1. Executable permissions & wb CLI symlink
run chmod +x "$KIT_DIR/bin/wb" "$KIT_DIR/hooks/session-start.py" "$KIT_DIR/hooks/post-edit-lint.sh" "$KIT_DIR/hooks/commit-msg"
link_safe "$KIT_DIR/bin/wb" "$HOME/.local/bin/wb"

# 2. Global gitignore for .workbench/
GLOBAL_IGNORE="$(git config --global core.excludesfile 2>/dev/null || true)"
if [[ -z "$GLOBAL_IGNORE" ]]; then
  GLOBAL_IGNORE="$HOME/.gitignore_global"
  run git config --global core.excludesfile "$GLOBAL_IGNORE"
fi
GLOBAL_IGNORE="${GLOBAL_IGNORE/#\~/$HOME}"
if [[ ! -f "$GLOBAL_IGNORE" ]] || ! grep -qxF ".workbench/" "$GLOBAL_IGNORE" 2>/dev/null; then
  if [[ $DRY_RUN -eq 1 ]]; then
    echo "[dry-run] append '.workbench/' to $GLOBAL_IGNORE"
  else
    mkdir -p "$(dirname "$GLOBAL_IGNORE")"
    printf '\n# Local agentic workbench (Obsidian vault)\n.workbench/\n' >> "$GLOBAL_IGNORE"
    echo "  ADDED .workbench/ to $GLOBAL_IGNORE"
  fi
else
  echo "  OK .workbench/ already in $GLOBAL_IGNORE"
fi

# 3. Antigravity (agy)
if [[ $DO_AGY -eq 1 ]]; then
  echo "==> Wiring Antigravity (agy) -> ~/.gemini/config/"
  link_safe "$KIT_DIR/AGENTS.md" "$HOME/.gemini/config/AGENTS.md"
  for skill_dir in "$KIT_DIR"/skills/*; do
    [[ -d "$skill_dir" ]] || continue
    skill_name="$(basename "$skill_dir")"
    link_safe "$skill_dir" "$HOME/.gemini/config/skills/$skill_name"
  done
  AGY_HOOKS="$HOME/.gemini/config/hooks.json"
  if [[ ! -e "$AGY_HOOKS" ]]; then
    if [[ $DRY_RUN -eq 1 ]]; then
      echo "[dry-run] write $AGY_HOOKS"
    else
      mkdir -p "$(dirname "$AGY_HOOKS")"
      sed "s|~/agent-kit|$KIT_DIR|g" "$KIT_DIR/hooks/agy-hooks.json" > "$AGY_HOOKS"
      echo "  CREATED $AGY_HOOKS"
    fi
  else
    echo "  NOTE $AGY_HOOKS already exists; merge workbench-breadcrumb from $KIT_DIR/hooks/agy-hooks.json"
  fi
fi

# 4. Claude Code
if [[ $DO_CLAUDE -eq 1 ]]; then
  echo "==> Wiring Claude Code -> ~/.claude/"
  CLAUDE_MD="$HOME/.claude/CLAUDE.md"
  IMPORT_LINE="@$KIT_DIR/AGENTS.md"
  if [[ ! -f "$CLAUDE_MD" ]] || ! grep -qxF "$IMPORT_LINE" "$CLAUDE_MD" 2>/dev/null; then
    if [[ $DRY_RUN -eq 1 ]]; then
      echo "[dry-run] append '$IMPORT_LINE' to $CLAUDE_MD"
    else
      mkdir -p "$(dirname "$CLAUDE_MD")"
      printf '%s\n' "$IMPORT_LINE" >> "$CLAUDE_MD"
      echo "  ADDED $IMPORT_LINE to $CLAUDE_MD"
    fi
  else
    echo "  OK $CLAUDE_MD already imports AGENTS.md"
  fi
  for skill_dir in "$KIT_DIR"/skills/*; do
    [[ -d "$skill_dir" ]] || continue
    skill_name="$(basename "$skill_dir")"
    link_safe "$skill_dir" "$HOME/.claude/skills/$skill_name"
  done
  echo "  NOTE Merge hooks from $KIT_DIR/hooks/claude-hooks-snippet.json into ~/.claude/settings.json (replacing ~/agent-kit with $KIT_DIR)"
fi

echo ""
echo "Done! Optional extras:"
echo "  • Ensure ~/.local/bin is on your PATH."
echo "  • tmux banner config:   ln -s $KIT_DIR/templates/tmux.conf ~/.tmux.conf"
echo "  • Per-repo commit guard: ln -s $KIT_DIR/hooks/commit-msg <repo>/.git/hooks/commit-msg"
