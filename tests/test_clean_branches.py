import contextlib
import fcntl
import io
import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from test_harness import REPO, HarnessCase, snapshot

sys.path.insert(0, str(REPO / "claude" / "skills" / "git"))
import clean_branches as module  # noqa: E402

URL = "https://github.com/acme/widget.git"
HOOK = REPO / "claude" / "hooks" / "clean_branches_hook.py"
FAKE_GH = """
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_GH"]) as file:
    data = json.load(file)
with open(os.environ["FAKE_GH"] + ".calls", "a") as file:
    file.write(" ".join(args) + "\\n")
if data["fail"]:
    sys.exit("To get started with GitHub CLI, please run: gh auth login")
option = lambda name: args[args.index(name) + 1] if name in args else None
if args[:2] == ["repo", "view"]:
    print(json.dumps({"defaultBranchRef": {"name": data["default"]}}))
else:
    state, head = option("--state"), option("--head")
    print(json.dumps([p for p in data["prs"] if (state == "all" or p["state"] == "OPEN")
                      and head in (None, p["headRefName"])]))
"""


class CleanCase(HarnessCase):
    def setUp(self):
        super().setUp()
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "gh").write_text(f"#!{sys.executable}\n{FAKE_GH}")
        (tools / "gh").chmod(0o755)
        self.gh_file = self.root / "gh.json"
        self.env.update(PATH=f"{tools}{os.pathsep}{self.env['PATH']}", FAKE_GH=str(self.gh_file))
        os.environ.update(self.env)
        self.github = {"default": "trunk", "prs": [], "fail": False}
        self.save()
        self.repo = self.make_repo("project")
        self.bare = self.root / "project.git"
        self.git("config", "--global", f"url.{self.bare}.insteadOf", URL, cwd=self.root)
        self.git("remote", "set-url", "origin", URL, cwd=self.repo)
        (self.repo / ".gitignore").write_text(".env\n__pycache__/\nnode_modules/\n*.log\n")
        self.git("add", ".gitignore", cwd=self.repo)
        self.commit("chore: start")
        self.git("push", "-q", "origin", "main", cwd=self.repo)
        # The real lsof is slow; one test below uses it.
        patcher = mock.patch.object(module, "process_cwds", return_value=[])
        self.cwds = patcher.start()
        self.addCleanup(patcher.stop)

    def save(self):
        self.gh_file.write_text(json.dumps(self.github))

    def pr(self, branch, head, state="MERGED", base="main", fork=False):
        number = len(self.github["prs"]) + 1
        self.github["prs"].append({"number": number, "state": state, "headRefName": branch,
                                   "headRefOid": head, "baseRefName": base, "isCrossRepository": fork})
        self.save()

    def commit(self, message, cwd=None):
        self.git("commit", "-q", "--allow-empty", "-m", message, cwd=cwd or self.repo)
        return self.rev("HEAD", cwd)

    def rev(self, ref, cwd=None):
        return self.git("rev-parse", "--verify", "-q", ref, cwd=cwd or self.repo, check=False).stdout.strip()

    def branch(self, name="feat/x", merged=True, push=False):
        self.git("switch", "-q", "-c", name, "main", cwd=self.repo)
        tip = self.commit(f"feat: {name}")
        if push:
            self.git("push", "-q", "-u", "origin", name, cwd=self.repo)
        self.git("switch", "-q", "main", cwd=self.repo)
        if merged:
            self.pr(name, tip)
        return tip

    def worktree(self, name="feat/x"):
        path = self.root / "tree"
        self.git("worktree", "add", "-q", str(path), name, cwd=self.repo)
        return path

    def run_clean(self, *args, repo=None):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            self.status = module.main(["--repo", str(repo or self.repo), *args])
        return output.getvalue()

    def assert_kept(self, reason, name="feat/x"):
        tip = self.rev(f"refs/heads/{name}")
        output = self.run_clean()
        self.assertEqual(self.rev(f"refs/heads/{name}"), tip, output)
        self.assertRegex(output, f"{name}: .*{reason}")


class DeleteTest(CleanCase):
    def test_merged_branch_is_deleted_logged_and_restorable(self):
        tip = self.branch(push=True)
        self.git("push", "-q", str(self.bare), ":feat/x", cwd=self.repo)  # Deleted on GitHub.
        self.git("update-ref", "refs/remotes/origin/feat/x", tip, cwd=self.repo)
        self.git("update-ref", "refs/keep/me", tip, cwd=self.repo)
        output = self.run_clean()
        self.assertEqual(self.rev("refs/heads/feat/x"), "", output)
        self.assertEqual(self.rev("refs/remotes/origin/feat/x"), "")
        self.assertEqual(self.rev("refs/keep/me"), tip)
        self.assertNotIn("feat/x", (self.repo / ".git" / "config").read_text())
        self.assertIn(f"git branch feat/x {tip}", output)
        log = (self.home / ".config" / "claude-harness" / "cleaned-branches.log").read_text()
        self.assertIn(f"\tfeat/x\t{tip}\tPR #1\n", log)

    def test_existing_remote_branch_keeps_its_tracking_ref(self):
        tip = self.branch(push=True)
        self.run_clean()
        self.assertEqual(self.rev("refs/heads/feat/x"), "")
        self.assertEqual(self.rev("refs/remotes/origin/feat/x"), tip)
        self.assertEqual(self.rev("refs/heads/feat/x", self.bare), tip)

    def test_tip_behind_the_merged_head(self):
        tip = self.branch(merged=False)
        self.git("switch", "-q", "-c", "other", tip, cwd=self.repo)
        head = self.commit("fix: added on GitHub")
        self.git("push", "-q", "origin", "other:refs/pull/1/head", cwd=self.repo)
        self.git("switch", "-q", "main", cwd=self.repo)
        self.git("branch", "-q", "-D", "other", cwd=self.repo)
        self.pr("feat/x", head)
        self.run_clean()
        self.assertEqual(self.rev("refs/heads/feat/x"), "")

    def test_dry_run_changes_nothing(self):
        self.branch(push=True)
        self.worktree()
        before = snapshot(self.repo)
        output = self.run_clean("--dry-run")
        self.assertIn("Se borrarían:", output)
        self.assertIn("feat/x", output)
        self.assertEqual(snapshot(self.repo), before)
        self.assertFalse((self.home / ".config").exists())

    def test_quiet_reports_only_deletions(self):
        self.branch(merged=False)
        self.assertEqual(self.run_clean("--quiet"), "")
        self.branch("feat/y")
        output = self.run_clean("--quiet")
        self.assertIn("feat/y", output)
        self.assertNotIn("Se conservan", output)

    def test_tip_that_changes_in_between(self):
        tip = self.branch()
        log = self.home / ".config" / "claude-harness" / "cleaned-branches.log"
        original, moved, logged = module.git, [], []

        def racing(path, *args, **options):
            if args[0] == "update-ref" and not moved:
                logged.append(log.read_text())  # Recorded before the deletion.
                moved.append(self.git("commit-tree", "-p", "feat/x", "-m", "feat: late", "feat/x^{tree}",
                                      cwd=self.repo).stdout.strip())
                self.git("update-ref", "refs/heads/feat/x", moved[0], cwd=self.repo)
            return original(path, *args, **options)

        with mock.patch.object(module, "git", racing):
            output = self.run_clean()
        self.assertEqual(self.rev("refs/heads/feat/x"), moved[0])
        self.assertIn("ha cambiado", output)
        self.assertIn(f"\tfeat/x\t{tip}\tPR #1\n", logged[0])
        self.assertIn(f"\tfeat/x\t{tip}\tPR #1\tno borrada\n", log.read_text())


class KeepTest(CleanCase):
    def test_pull_request_state(self):
        tip = self.branch(merged=False)
        for state, fork in ((None, False), ("CLOSED", False), ("MERGED", True)):
            with self.subTest(state=state, fork=fork):
                self.github["prs"] = []
                self.save()
                if state:
                    self.pr("feat/x", tip, state, fork=fork)
                self.assert_kept("no tiene un pull request fusionado")

    def test_commits_after_the_merge(self):
        self.branch()
        self.git("switch", "-q", "feat/x", cwd=self.repo)
        self.commit("feat: more")
        self.git("switch", "-q", "main", cwd=self.repo)
        self.assert_kept("no constan")

    def test_open_pull_request_uses_it(self):
        tip = self.branch()
        for head, base, fork in (("feat/x", "main", False), ("feat/next", "feat/x", False),
                                 ("feat/x", "main", True)):
            with self.subTest(head=head, base=base, fork=fork):
                del self.github["prs"][1:]
                self.pr(head, tip, "OPEN", base=base, fork=fork)
                self.assert_kept("sigue abierto")

    def test_protected_branches(self):
        for name in ("master", "develop", "trunk"):
            self.branch(name)
            self.assert_kept("protegida", name)
        self.pr("main", self.rev("main"))
        self.git("switch", "-q", "-c", "elsewhere", cwd=self.repo)
        self.assert_kept("protegida", "main")

    def test_checked_out_in_the_main_directory_even_from_a_worktree(self):
        self.branch()
        self.git("switch", "-q", "feat/x", cwd=self.repo)
        other = self.root / "other"
        self.git("worktree", "add", "-q", str(other), "main", cwd=self.repo)
        self.assertIn("directorio principal", self.run_clean(repo=other))
        self.assertNotEqual(self.rev("refs/heads/feat/x"), "")

    def test_symbolic_reference(self):
        self.branch()
        self.git("symbolic-ref", "refs/heads/alias", "refs/heads/feat/x", cwd=self.repo)
        self.pr("alias", self.rev("feat/x"))
        self.assertIn("alias: es una referencia simbólica", self.run_clean())
        self.assertEqual(self.git("symbolic-ref", "refs/heads/alias", cwd=self.repo).returncode, 0)

    def test_rebase_in_progress(self):
        self.branch()
        self.git("rebase", "-q", "--exec", "false", "--force-rebase", "main", "feat/x",
                 cwd=self.repo, check=False)
        self.assert_kept("rebase")

    def test_github_unavailable(self):
        self.branch()
        self.github["fail"] = True
        self.save()
        self.assertIn("gh auth login", self.run_clean())
        self.assertEqual(self.status, 1)
        self.assertEqual(self.run_clean("--quiet"), "")
        self.assertEqual(self.status, 0)
        self.assertNotEqual(self.rev("refs/heads/feat/x"), "")

    def test_not_github_or_not_a_repository(self):
        self.branch()
        self.git("remote", "set-url", "origin", str(self.bare), cwd=self.repo)
        for repo in (self.repo, self.home):
            self.assertEqual(self.run_clean("--quiet", repo=repo), "")
            self.assertEqual(self.status, 0)
        self.assertNotEqual(self.rev("refs/heads/feat/x"), "")
        self.assertFalse(self.gh_file.with_name("gh.json.calls").exists())

    def test_simultaneous_run(self):
        self.branch()
        with open(self.repo / ".git" / "claude-harness-cleanup.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("en curso", self.run_clean())
        self.assertNotEqual(self.rev("refs/heads/feat/x"), "")

    def test_unwritable_log(self):
        self.branch()
        (self.home / ".config").write_text("not a folder")
        self.assert_kept("no se pudo")


class WorktreeTest(CleanCase):
    def setUp(self):
        super().setUp()
        self.branch()
        self.tree = self.worktree()

    def assert_tree_kept(self, reason):
        self.assert_kept(reason)
        self.assertTrue(self.tree.is_dir())

    def assert_removed(self):
        output = self.run_clean()
        self.assertFalse(self.tree.exists(), output)
        self.assertEqual(self.rev("refs/heads/feat/x"), "", output)

    def test_clean_worktree_with_regenerable_files_is_removed(self):
        for name in ("__pycache__/a.pyc", "node_modules/pkg/index.js"):
            (self.tree / name).parent.mkdir(parents=True)
            (self.tree / name).write_text("x")
        self.assert_removed()

    def test_ignored_files_that_cannot_be_rebuilt(self):
        for name in (".env", "debug.log", "__pycache__/.env"):
            with self.subTest(name=name):
                path = self.tree / name
                path.parent.mkdir(exist_ok=True)
                path.write_text("x")
                self.assert_tree_kept("no se pueden regenerar")
                path.unlink()

    def test_modified_and_untracked_files(self):
        (self.tree / "new.txt").write_text("x")
        self.assert_tree_kept("sin guardar")
        (self.tree / "new.txt").unlink()
        (self.tree / ".gitignore").write_text("changed")
        self.assert_tree_kept("sin guardar")
        self.git("update-index", "--assume-unchanged", ".gitignore", cwd=self.tree)
        self.assert_tree_kept("assume-unchanged")

    def test_locked(self):
        self.git("worktree", "lock", str(self.tree), cwd=self.repo)
        self.assert_tree_kept("bloqueado")

    def test_operation_in_progress(self):
        directory = self.repo / ".git" / "worktrees" / "tree"
        (directory / "MERGE_HEAD").write_text(self.rev("main") + "\n")
        self.assert_tree_kept("operación de Git en curso")

    def test_script_directory_inside(self):
        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.tree)
        self.assert_tree_kept("trabajando dentro")
        os.chdir(previous)
        self.assertIn("trabajando dentro", self.run_clean(repo=self.tree))

    def test_processes_unknown(self):
        self.cwds.return_value = None
        self.assert_tree_kept("no se puede saber")

    def test_running_process_inside(self):
        mock.patch.stopall()
        (self.tree / "__pycache__").mkdir()
        process = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                                   cwd=self.tree / "__pycache__", stdin=subprocess.PIPE)
        with process:
            self.assert_tree_kept("un proceso")
        self.assert_removed()


class HookTest(CleanCase):
    def hook(self, cwd):
        started = time.monotonic()
        result = subprocess.run([sys.executable, "-I", str(HOOK)], env=self.env, text=True,
                                input=json.dumps({"cwd": str(cwd)}), capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertLess(time.monotonic() - started, 5)

    def wait(self, condition):
        deadline = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)

    def wait_cleaned(self, branch):
        """Waits for the background cleanup to delete the branch and to stop writing."""
        self.wait(lambda: not self.rev(f"refs/heads/{branch}"))
        # It still writes to .git after deleting the branch, until it releases its lock.
        with open(self.repo / ".git" / "claude-harness-cleanup.lock") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)

    def test_cleans_in_the_background_once_every_few_minutes(self):
        self.branch()
        self.hook(self.repo)
        self.wait_cleaned("feat/x")
        self.branch("feat/y")
        calls = self.gh_file.with_name("gh.json.calls")
        before = calls.read_text()
        self.hook(self.repo)
        time.sleep(0.5)
        self.assertEqual(calls.read_text(), before)
        stamp = next((self.home / ".config" / "claude-harness" / "cleanup").iterdir())
        os.utime(stamp, (time.time() - 600,) * 2)
        self.hook(self.repo)
        self.wait_cleaned("feat/y")

    def test_silent_outside_a_repository_or_with_bad_input(self):
        self.hook(self.home)
        self.hook(self.root / "missing")
        result = subprocess.run([sys.executable, "-I", str(HOOK)], env=self.env, text=True,
                                input="not json", capture_output=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertFalse((self.home / ".config").exists())


class HookInstallTest(HarnessCase):
    def commands(self):
        groups = json.loads(self.settings.read_text()).get("hooks", {}).get("SessionStart", [])
        return [h["command"] for g in groups for h in g["hooks"]]

    def test_upgrade_status_and_uninstall(self):
        from harness import CLEANUP_COMMAND, HOOK_COMMAND, REVIEW_COMMAND, UPDATE_COMMAND
        self.claude.mkdir()
        old = {"model": "opusplan", "hooks": {"SessionStart": [
            {"hooks": [{"type": "command", "command": HOOK_COMMAND, "timeout": 5}]}]}}
        self.settings.write_text(json.dumps(old))
        self.assertEqual(self.harness().status(), 1)
        self.install()
        self.assertEqual(self.commands(), [HOOK_COMMAND, CLEANUP_COMMAND, UPDATE_COMMAND, REVIEW_COMMAND])
        backups = list((self.home / ".config" / "claude-harness" / "backups").rglob("settings.json"))
        self.assertEqual([json.loads(p.read_text()) for p in backups], [old])
        self.assertTrue((self.claude / "hooks" / "clean_branches_hook.py").is_file())
        self.assertTrue((self.claude / "skills" / "git" / "clean_branches.py").is_file())
        self.assertEqual(self.harness().status(), 0)
        self.install(())
        self.assertEqual(self.commands(), [HOOK_COMMAND, CLEANUP_COMMAND, UPDATE_COMMAND, REVIEW_COMMAND])
        # The installed command works as Claude Code would run it.
        result = subprocess.run(CLEANUP_COMMAND, shell=True, env=self.env, text=True, capture_output=True,
                                input=json.dumps({"cwd": str(self.home)}))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.harness(("y",)).uninstall()
        self.assertEqual(self.commands(), [])


if __name__ == "__main__":
    unittest.main()
