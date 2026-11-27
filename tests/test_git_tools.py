import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.tools.git import (
    GitAddTool,
    GitBranchTool,
    GitCommitTool,
    GitDiffTool,
    GitLogTool,
    GitRestoreTool,
    GitShowTool,
    GitStashTool,
    GitStatusTool,
    GitSwitchTool,
    git_available,
    reset_git_availability_cache,
)

GIT_TESTS_ENABLED = git_available()


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=True,
    )


@unittest.skipUnless(GIT_TESTS_ENABLED, "git is not installed")
class TestGitTools(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        reset_git_availability_cache()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "agent@example.com")
        _git(self.root, "config", "user.name", "Orion Agent")
        (self.root / "a.txt").write_text("hello\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _patch_settings(self):
        return patch(
            "agent.tools.git.get_settings",
            **{"return_value.resolve_workspace.return_value": self.root},
        )

    def test_status_reports_untracked_file(self) -> None:
        with self._patch_settings():
            res = GitStatusTool().run()
        self.assertTrue(res.success, res.output)
        self.assertIn("a.txt", res.output)
        self.assertIn("1 changed/untracked path(s)", res.output)

    def test_add_then_commit_and_log(self) -> None:
        with self._patch_settings():
            add = GitAddTool().run(paths="a.txt")
            self.assertTrue(add.success, add.output)
            commit = GitCommitTool().run(message="feat: add a.txt")
            self.assertTrue(commit.success, commit.output)
            log = GitLogTool().run(limit=5)
        self.assertTrue(log.success, log.output)
        self.assertIn("feat: add a.txt", log.output)

    def test_commit_with_paths_stages_automatically(self) -> None:
        with self._patch_settings():
            res = GitCommitTool().run(message="chore: initial", paths="a.txt")
        self.assertTrue(res.success, res.output)

    def test_commit_without_changes_reports_hint(self) -> None:
        with self._patch_settings():
            GitAddTool().run(paths="a.txt")
            GitCommitTool().run(message="one")
            second = GitCommitTool().run(message="two")
        self.assertFalse(second.success)
        self.assertIn("git_add", second.output)

    def test_diff_and_show(self) -> None:
        with self._patch_settings():
            GitAddTool().run(paths="a.txt")
            GitCommitTool().run(message="base")
            (self.root / "a.txt").write_text("hello\nworld\n", encoding="utf-8")
            diff = GitDiffTool().run()
            show = GitShowTool().run(ref="HEAD", stat_only=True)
        self.assertTrue(diff.success, diff.output)
        self.assertIn("+world", diff.output)
        self.assertTrue(show.success, show.output)

    def test_branch_lists_current(self) -> None:
        with self._patch_settings():
            res = GitBranchTool().run()
        self.assertTrue(res.success, res.output)
        self.assertIn("Current branch:", res.output)

    def test_rejects_option_injection(self) -> None:
        with self._patch_settings():
            diff = GitDiffTool().run(ref="--exec=boom")
            commit = GitCommitTool().run(message="x", paths="-rf")
        self.assertFalse(diff.success)
        self.assertIn("Invalid ref", diff.output)
        self.assertFalse(commit.success)
        self.assertIn("Invalid path", commit.output)

    def test_not_a_repo_gives_hint(self) -> None:
        with tempfile.TemporaryDirectory() as plain:
            root = Path(plain)
            with patch(
                "agent.tools.git.get_settings",
                **{"return_value.resolve_workspace.return_value": root},
            ):
                res = GitStatusTool().run()
        self.assertFalse(res.success)
        self.assertIn("not a git repository", res.output.lower())


    def test_restore_discards_worktree_changes(self) -> None:
        with self._patch_settings():
            GitAddTool().run(paths="a.txt")
            GitCommitTool().run(message="base")
            (self.root / "a.txt").write_text("dirty\n", encoding="utf-8")
            res = GitRestoreTool().run(paths="a.txt")
        self.assertTrue(res.success, res.output)
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "hello\n")

    def test_stash_push_and_pop(self) -> None:
        with self._patch_settings():
            GitAddTool().run(paths="a.txt")
            GitCommitTool().run(message="base")
            (self.root / "a.txt").write_text("dirty\n", encoding="utf-8")
            push = GitStashTool().run(action="push", message="wip-note")
            listing = GitStashTool().run(action="list")
            pop = GitStashTool().run(action="pop")
        self.assertTrue(push.success, push.output)
        self.assertIn("wip-note", listing.output)
        self.assertTrue(pop.success, pop.output)
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "dirty\n")

    def test_switch_creates_branch(self) -> None:
        with self._patch_settings():
            GitAddTool().run(paths="a.txt")
            GitCommitTool().run(message="base")
            res = GitSwitchTool().run(branch="feature/x", create=True)
            listing = GitBranchTool().run()
        self.assertTrue(res.success, res.output)
        self.assertIn("feature/x", listing.output)

    def test_restore_rejects_option_injection(self) -> None:
        with self._patch_settings():
            res = GitRestoreTool().run(paths="-rf")
        self.assertFalse(res.success)
        self.assertIn("Invalid path", res.output)


if __name__ == "__main__":
    unittest.main()
