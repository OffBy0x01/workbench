#!/usr/bin/env python3
"""End-to-end tests for wb CLI, SessionStart hook adapters, and commit-msg hook."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
WB_BIN = KIT_ROOT / "bin" / "wb"
SESSION_HOOK = KIT_ROOT / "hooks" / "session-start.py"
COMMIT_HOOK = KIT_ROOT / "hooks" / "commit-msg"


def run(
    args: list[str],
    cwd: Path,
    env: dict[str, str] | None = None,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        args,
        cwd=str(cwd),
        env=merged_env,
        input=stdin_text,
        text=True,
        capture_output=True,
    )


class WorkbenchTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.repo = self.base / "demo-repo"
        self.wt_root = self.base / "worktrees"
        self.repo.mkdir()

        # Initialize a clean git repo with an initial commit
        run(["git", "init", "-b", "main"], self.repo)
        run(["git", "config", "user.name", "Test User"], self.repo)
        run(["git", "config", "user.email", "test@example.com"], self.repo)
        (self.repo / "docs" / "adrs").mkdir(parents=True)
        (self.repo / "docs" / "adrs" / "0001-initial.md").write_text("# 0001\n", encoding="utf-8")
        run(["git", "add", "."], self.repo)
        run(["git", "commit", "-m", "chore: initial commit"], self.repo)

        self.env = {
            "WB_WORKTREE_ROOT": str(self.wt_root),
            "TMUX": "",  # Keep tests isolated from any host tmux session
        }

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def wb(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return run([sys.executable, str(WB_BIN), *args], cwd or self.repo, env=self.env)

    def test_full_lifecycle_and_hooks(self) -> None:
        # 1. Init creates .workbench/, board.base, and adrs symlink
        res = self.wb("init")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.repo / ".workbench" / "board.base").is_file())
        self.assertTrue((self.repo / ".workbench" / "adrs").is_symlink())

        # 2. Create Epic and Plan
        res = self.wb("new", "epic", "Auth Overhaul")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.repo / ".workbench" / "epics" / "E01-auth-overhaul.md").is_file())

        res = self.wb("new", "plan", "Token Refresh", "--epic", "E01", "--autonomy", "pattern-extension")
        self.assertEqual(res.returncode, 0, res.stderr)
        plan_file = self.repo / ".workbench" / "plans" / "E01-T1-token-refresh.md"
        self.assertTrue(plan_file.is_file())
        self.assertIn('autonomy: "pattern-extension"', plan_file.read_text(encoding="utf-8"))

        # 3. Create in-repo gotcha exploration
        res = self.wb("explore", "E01-T1", "Safari Cookie", "--kind", "gotcha")
        self.assertEqual(res.returncode, 0, res.stderr)
        gotcha_file = self.repo / ".workbench" / "explore" / "E01-T1-X1-safari-cookie.md"
        self.assertTrue(gotcha_file.is_file())

        # 4. Create isolated worktree spike sharing .workbench/ via symlink
        res = self.wb("explore", "E01-T1", "Option A Strategy", "--kind", "spike", "--worktree")
        self.assertEqual(res.returncode, 0, res.stderr)
        wt_dir = self.wt_root / "demo-repo" / "E01-T1-X2-option-a-strategy"
        self.assertTrue(wt_dir.is_dir())
        self.assertTrue((wt_dir / ".workbench").is_symlink())
        self.assertEqual((wt_dir / ".workbench").resolve(), (self.repo / ".workbench").resolve())

        # 5. FYA non-blocking capture from inside the worktree lands in shared .workbench/
        res = self.wb("fya", "Tighten eslint nulls", "--epic", "E01", "--parent", "E01-T1", cwd=wt_dir)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.repo / ".workbench" / "fya" / "FYA-001-tighten-eslint-nulls.md").is_file())

        # 6. wb context detects active spike card inside worktree with full breadcrumb
        res = self.wb("context", "--json", cwd=wt_dir)
        self.assertEqual(res.returncode, 0, res.stderr)
        ctx = json.loads(res.stdout)
        self.assertTrue(ctx["has_workbench"])
        self.assertEqual(ctx["active_card"], "E01-T1-X2")
        self.assertIn("E01: Auth Overhaul", ctx["banner"])
        self.assertIn("E01-T1: Token Refresh", ctx["banner"])
        self.assertIn("E01-T1-X2 [spike]: Option A Strategy", ctx["banner"])

        # 7. SessionStart hook outputs valid platform payloads for BOTH agy and claude
        hook_in = json.dumps({"cwd": str(wt_dir)})
        agy_res = run([sys.executable, str(SESSION_HOOK), "--format", "agy"], self.repo, env=self.env, stdin_text=hook_in)
        self.assertEqual(agy_res.returncode, 0, agy_res.stderr)
        agy_json = json.loads(agy_res.stdout)
        self.assertIn("E01-T1-X2", agy_json["injectSteps"][0]["systemMessage"]["systemMessage"])

        claude_res = run([sys.executable, str(SESSION_HOOK), "--format", "claude"], self.repo, env=self.env, stdin_text=hook_in)
        self.assertEqual(claude_res.returncode, 0, claude_res.stderr)
        claude_json = json.loads(claude_res.stdout)
        self.assertEqual(claude_json["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertIn("E01-T1-X2", claude_json["hookSpecificOutput"]["additionalContext"])

        # 8. wb tree renders hierarchy & FYA inbox
        tree_res = self.wb("tree")
        self.assertEqual(tree_res.returncode, 0, tree_res.stderr)
        self.assertIn("E01", tree_res.stdout)
        self.assertIn("E01-T1-X2 [explore/spike", tree_res.stdout)
        self.assertIn("FYA Inbox (1)", tree_res.stdout)

        # 9. wb close --discard cleans up worktree and updates card status
        close_res = self.wb("close", "E01-T1-X2", "--discard")
        self.assertEqual(close_res.returncode, 0, close_res.stderr)
        self.assertFalse(wt_dir.exists())
        spike_card = self.repo / ".workbench" / "explore" / "E01-T1-X2-option-a-strategy.md"
        self.assertIn('status: "discarded"', spike_card.read_text(encoding="utf-8"))

    def test_commit_msg_hook(self) -> None:
        msg_file = self.base / "COMMIT_EDITMSG"

        # Valid single-line conventional commits
        for valid in [
            "feat(auth): add token store repository\n",
            "refactor: extract strategy interface\n# git comment ignored\n",
            "fixup! feat(auth): add token store repository\n",
        ]:
            msg_file.write_text(valid, encoding="utf-8")
            res = run(["bash", str(COMMIT_HOOK), str(msg_file)], self.repo)
            self.assertEqual(res.returncode, 0, f"Expected valid: {valid!r}, stderr={res.stderr}")

        # Invalid: multi-line body rejected by default
        msg_file.write_text("feat(auth): add refresh\n\nDetailed body not allowed\n", encoding="utf-8")
        res = run(["bash", str(COMMIT_HOOK), str(msg_file)], self.repo)
        self.assertNotEqual(res.returncode, 0)

        # Allowed when WB_ALLOW_COMMIT_BODY=1
        res = run(["bash", str(COMMIT_HOOK), str(msg_file)], self.repo, env={"WB_ALLOW_COMMIT_BODY": "1"})
        self.assertEqual(res.returncode, 0, res.stderr)

        # Invalid: non-conventional subject
        msg_file.write_text("wip stuff\n", encoding="utf-8")
        res = run(["bash", str(COMMIT_HOOK), str(msg_file)], self.repo)
        self.assertNotEqual(res.returncode, 0)

        # Invalid: > 72 chars
        msg_file.write_text("feat(auth): " + "a" * 65 + "\n", encoding="utf-8")
        res = run(["bash", str(COMMIT_HOOK), str(msg_file)], self.repo)
        self.assertNotEqual(res.returncode, 0)


if __name__ == "__main__":
    unittest.main()
