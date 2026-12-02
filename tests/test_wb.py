#!/usr/bin/env python3
"""End-to-end tests for wb CLI, SessionStart hook adapters, and commit-msg hook."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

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

    def _load_wb_module(self):
        loader = importlib.machinery.SourceFileLoader("wb_mod", str(WB_BIN))
        spec = importlib.util.spec_from_loader("wb_mod", loader)
        assert spec is not None
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod

    def test_wb_ob_registration_and_restart_order(self) -> None:
        wb_mod = self._load_wb_module()
        obs_cfg = self.base / "obsidian" / "obsidian.json"
        obs_cfg.parent.mkdir(parents=True)
        obs_cfg.write_text(
            json.dumps({"vaults": {"1111222233334444": {"path": "/other/vault", "ts": 1}}}),
            encoding="utf-8",
        )

        # Create a worktree so we can also verify `wb ob` resolves the main repo's .workbench
        self.wb("init")
        self.wb("new", "epic", "Auth")
        self.wb("explore", "E01", "Spike", "--kind", "spike", "--worktree")
        wt_dir = self.wt_root / "demo-repo" / "E01-X1-spike"

        events: list[str] = []
        opened_uris: list[str] = []
        orig_cwd = os.getcwd()
        try:
            os.chdir(wt_dir)
            with mock.patch.dict(os.environ, {"WB_OBSIDIAN_CONFIG": str(obs_cfg)}):
                # Case 1: Unregistered vault while Obsidian IS running -> stop BEFORE writing config, then open
                def fake_stop() -> bool:
                    # Verify obsidian.json has NOT been modified yet when stopping
                    data = json.loads(obs_cfg.read_text(encoding="utf-8"))
                    self.assertEqual(len(data["vaults"]), 1)
                    events.append("stop")
                    return True

                def fake_open(uri: str) -> None:
                    events.append("open")
                    opened_uris.append(uri)

                with (
                    mock.patch.object(wb_mod, "is_obsidian_running", return_value=True),
                    mock.patch.object(wb_mod, "stop_obsidian", side_effect=fake_stop),
                    mock.patch.object(wb_mod, "open_obsidian_uri", side_effect=fake_open),
                ):
                    rc = wb_mod.main(["ob", "--file", "board.base"])
                    self.assertEqual(rc, 0)

                self.assertEqual(events, ["stop", "open"])
                data = json.loads(obs_cfg.read_text(encoding="utf-8"))
                self.assertEqual(len(data["vaults"]), 2)
                # Existing vault preserved; new vault points to MAIN repo's .workbench (not worktree symlink)
                self.assertIn("1111222233334444", data["vaults"])
                new_ids = [k for k in data["vaults"] if k != "1111222233334444"]
                self.assertEqual(len(new_ids), 1)
                new_id = new_ids[0]
                self.assertEqual(len(new_id), 16)
                self.assertEqual(
                    Path(data["vaults"][new_id]["path"]).resolve(),
                    (self.repo / ".workbench").resolve(),
                )
                self.assertTrue((self.repo / ".workbench" / ".obsidian").is_dir())
                self.assertEqual(
                    opened_uris[-1],
                    f"obsidian://open?vault={new_id}&file=board.base",
                )

                # Case 2: Already registered vault while Obsidian IS running -> NO restart!
                events.clear()
                with (
                    mock.patch.object(wb_mod, "is_obsidian_running", return_value=True),
                    mock.patch.object(wb_mod, "stop_obsidian", side_effect=AssertionError("should not restart")),
                    mock.patch.object(wb_mod, "open_obsidian_uri", side_effect=fake_open),
                ):
                    rc = wb_mod.main(["ob"])
                    self.assertEqual(rc, 0)

                self.assertEqual(events, ["open"])
                self.assertEqual(opened_uris[-1], f"obsidian://open?vault={new_id}")

                # Case 3: Unregistered vault with --no-restart while Obsidian IS running -> error, no edit
                obs_cfg.write_text(json.dumps({"vaults": {}}), encoding="utf-8")
                with mock.patch.object(wb_mod, "is_obsidian_running", return_value=True):
                    rc = wb_mod.main(["ob", "--no-restart"])
                    self.assertEqual(rc, 1)
                self.assertEqual(json.loads(obs_cfg.read_text(encoding="utf-8"))["vaults"], {})
        finally:
            os.chdir(orig_cwd)

    def test_wb_ui_server_api(self) -> None:
        if str(KIT_ROOT / "lib") not in sys.path:
            sys.path.insert(0, str(KIT_ROOT / "lib"))
        import wb_ui

        server, port = wb_ui.create_server(self.repo, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"

        def req(method: str, path: str, body: dict | None = None) -> tuple[int, dict | str]:
            data = json.dumps(body).encode("utf-8") if body is not None else None
            r = urllib.request.Request(
                base + path,
                data=data,
                method=method,
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(r) as resp:
                    raw = resp.read().decode("utf-8")
                    ct = resp.headers.get("Content-Type", "")
                    return resp.status, json.loads(raw) if "application/json" in ct else raw
            except urllib.error.HTTPError as e:
                try:
                    return e.code, json.loads(e.read().decode("utf-8"))
                finally:
                    e.close()

        try:
            # 1. Serves HTML frontend
            code, html = req("GET", "/")
            self.assertEqual(code, 200)
            self.assertIn("Quick FYA capture", html)

            # 2. Create Epic, Plan, Explore, FYA via REST API
            code, epic = req("POST", "/api/cards", {"type": "epic", "title": "Auth Overhaul"})
            self.assertEqual(code, 201)
            self.assertEqual(epic["id"], "E01")

            code, plan = req("POST", "/api/cards", {
                "type": "plan",
                "title": "Token Refresh",
                "epic": "E01",
                "autonomy": "pattern-extension",
            })
            self.assertEqual(code, 201)
            self.assertEqual(plan["id"], "E01-T1")
            self.assertEqual(plan["autonomy"], "pattern-extension")

            code, exp = req("POST", "/api/cards", {
                "type": "explore",
                "title": "Safari Cookie",
                "parent": "E01-T1",
                "kind": "gotcha",
            })
            self.assertEqual(code, 201)
            self.assertEqual(exp["id"], "E01-T1-X1")
            self.assertEqual(exp["kind"], "gotcha")

            code, fya = req("POST", "/api/cards", {"type": "fya", "title": "Tighten null lint", "epic": "E01"})
            self.assertEqual(code, 201)
            self.assertEqual(fya["id"], "FYA-001")

            # 3. Drag-and-drop status update + inline markdown edit
            code, moved = req("PATCH", "/api/cards/E01-T1", {"status": "active"})
            self.assertEqual(code, 200)
            self.assertEqual(moved["status"], "active")

            # 4. Toggle assumption A1 -> invalidated in the Markdown table
            code, updated = req("POST", "/api/cards/E01-T1/assumptions/A1", {"status": "invalidated"})
            self.assertEqual(code, 200)
            self.assertEqual(updated["invalidated_assumptions"], 1)

            # 5. Promote FYA -> Plan under E01
            code, promoted = req("POST", "/api/cards/FYA-001/promote", {"target_type": "plan", "epic": "E01"})
            self.assertEqual(code, 201)
            self.assertEqual(promoted["id"], "E01-T2")

            code, state = req("GET", "/api/state")
            self.assertEqual(code, 200)
            fya_after = next(c for c in state["cards"] if c["id"] == "FYA-001")
            self.assertEqual(fya_after["status"], "done")
            self.assertEqual(len(state["adrs"]), 1)

            # 6. ADR viewer & path traversal protection
            code, adr = req("GET", "/api/adrs/0001-initial.md")
            self.assertEqual(code, 200)
            self.assertIn("# 0001", adr["content"])

            code, _ = req("GET", "/api/adrs/..%2F..%2Fetc%2Fpasswd")
            self.assertEqual(code, 404)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
