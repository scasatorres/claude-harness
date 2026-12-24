import json
import os
import subprocess
import sys
import time
import unittest

from test_harness import REPO, HarnessCase, module

HOOK = REPO / "claude" / "hooks" / "main_branch_guard.py"


class GuardCase(HarnessCase):
    def setUp(self):
        super().setUp()
        self.main = self.new_repo("main-repo")
        self.feat = self.new_repo("feat-repo")
        self.git("switch", "-q", "-c", "feat/x", cwd=self.feat)

    def new_repo(self, name):
        path = self.make_repo(name)
        self.git("commit", "-q", "--allow-empty", "-m", "chore: start", cwd=path)
        self.git("push", "-q", "-u", "origin", "main", cwd=path)
        return path

    def run_hook(self, stdin, script=HOOK):
        return subprocess.run([sys.executable, "-I", str(script)], env=self.env, input=stdin,
                              text=True, capture_output=True)

    def decide(self, command, cwd=None):
        payload = {"cwd": str(cwd or self.main), "tool_name": "Bash", "tool_input": {"command": command}}
        result = self.run_hook(json.dumps(payload))
        self.assertEqual((result.returncode, result.stderr), (0, ""), command)
        if not result.stdout:
            return None
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        return output["permissionDecision"]

    def expect(self, decision, commands, cwd=None):
        for command in commands:
            with self.subTest(command=command, cwd=str(cwd or self.main)):
                self.assertEqual(self.decide(command, cwd), decision)


class CommitTest(GuardCase):
    def test_commits_on_main_ask(self):
        self.expect("ask", (
            "git commit -m 'feat: x'", "git commit --amend --no-edit", "/usr/bin/git commit -m x",
            "git cherry-pick abc", "git revert HEAD", "git am x.patch", "git merge feat/x", "git pull",
            "git merge --continue", "git merge -m '--abort' feat/x", "git pull --ff-only --rebase",
            "env git commit -m x", "bash -c 'git commit -m x'", "eval 'git commit -m x'",
            'echo "$(git commit -m x)"', "git status; git commit -m x", "bash <<'E'\ngit commit -m x\nE",
        ))

    def test_master_and_the_first_commit_ask(self):
        self.git("switch", "-q", "-c", "master", cwd=self.feat)
        self.expect("ask", ["git commit -m x"], cwd=self.feat)
        empty = self.make_repo("empty", remote=False)
        self.expect("ask", ["git commit -m 'chore: start'"], cwd=empty)
        plain = self.root / "plain"
        plain.mkdir()
        self.expect("ask", ["git init && git commit -m x", "git commit -m x"], cwd=plain)

    def test_guidelines_commits_ask(self):
        (self.main / "guidelines").mkdir()
        self.expect("ask", ["git commit -m 'docs: x' -- global.md"], cwd=self.main / "guidelines")

    def test_commands_without_new_commits_pass(self):
        self.expect(None, (
            "ls", "git status", "git log --grep=commit", "echo git commit", "git merge --abort",
            "git cherry-pick --abort", "git merge --ff-only origin/main", "git pull --ff-only",
            "git commit --help", "git fetch origin", "gh pr view 3",
        ))

    def test_work_branches_pass(self):
        self.expect(None, (
            "git commit -m 'feat: x'", "git commit -m 'docs: run git push origin main'",
            "git commit -m \"$(cat <<'EOF'\nfix: x\n\ngit push origin main\nEOF\n)\"",
            "git add a && git commit -m x", "git push", "git push -u origin feat/x",
            "git commit -m x && git push", "git merge main", "git pull origin main",
        ), cwd=self.feat)

    def test_monitor_commands_are_checked(self):
        payload = {"cwd": str(self.main), "tool_name": "Monitor", "tool_input": {"command": "git commit -m x"}}
        self.assertIn('"ask"', self.run_hook(json.dumps(payload)).stdout)
        payload["tool_input"] = {"ws": {"url": "wss://github.example"}}
        self.assertEqual(self.run_hook(json.dumps(payload)).stdout, "")

    def test_the_first_commit_asks_on_any_branch(self):
        path = self.root / "trunk"
        path.mkdir()
        self.git("init", "-q", "-b", "trunk", cwd=path)
        self.expect("ask", ["git commit -m x"], cwd=path)

    def test_hidden_programs_and_fed_shells_ask(self):
        self.expect("ask", (
            "$(which git) commit -m x", "`which git` push", "git $SUB", "git `echo push` origin x",
            "echo 'git push origin main' | sh", "bash <<< 'git commit -m x'", "git symbolic-ref HEAD refs/heads/main && git commit -m x",
        ), cwd=self.feat)

    def test_detached_head_passes(self):
        self.git("switch", "-q", "--detach", cwd=self.main)
        self.expect(None, ["git commit -m x"])


class PushTest(GuardCase):
    def test_pushes_to_main_ask_from_any_branch(self):
        self.expect("ask", (
            "git push origin main", "git push origin master", "git push origin HEAD:main",
            "git push origin x:refs/heads/main", "git push origin +main", "git push origin :main",
            "git push origin --delete main", "git push -d origin master", "git push --all",
            "git push --mirror origin", "git push origin feat/x main", "git push -o ci.skip origin main",
            "git push origin 'refs/heads/*:refs/heads/*'", "git push origin :",
            "gh pr merge 3 --squash", "gh -R a/b pr merge 3",
        ), cwd=self.feat)

    def test_pushes_elsewhere_pass(self):
        self.expect(None, (
            "git push origin feat/x", "git push origin main:feat/y", "git push --tags",
            "git push origin tag v1.0", "git push origin feat/x:refs/heads/feat/x",
        ))

    def test_push_without_refspec_uses_the_push_destination(self):
        self.expect("ask", ["git push", "git push origin", "git push -u origin HEAD"])
        self.git("branch", "-q", "-u", "origin/main", cwd=self.feat)
        self.expect(None, ["git push"], cwd=self.feat)  # `simple` refuses a different name.
        self.git("config", "push.default", "upstream", cwd=self.feat)
        self.expect("ask", ["git push"], cwd=self.feat)
        self.git("config", "push.default", "matching", cwd=self.feat)
        self.expect("ask", ["git push"], cwd=self.feat)

    def test_destinations_hidden_in_arguments_or_configuration_ask(self):
        self.expect("ask", (
            "git push --al", "git push --mirr origin", "git push --rep=origin main", "git push origin {main,feat/x}",
            "git push origin ${B:-main}", "echo main | xargs git push origin",
            "git -c remote.origin.push=HEAD:main push", "git config remote.origin.mirror true && git push",
            "git branch -u origin/main && git push",
            f"git -C {self.main} push origin \"$(git branch --show-current)\"",
        ), cwd=self.feat)
        self.expect(None, (
            "git push -u origin \"$(git branch --show-current)\"", "git -c user.name=x push origin feat/x",
            "git config user.name x && git push",
        ), cwd=self.feat)
        self.git("config", "remote.origin.push", "refs/heads/feat/x:refs/heads/main", cwd=self.feat)
        self.expect("ask", ["git push", "git push origin feat/x"], cwd=self.feat)

    def test_several_protected_operations_are_denied(self):
        self.expect("deny", (
            "git commit -m x && git push", "git commit -m x; git push origin main",
            "git push origin main && gh pr merge 3", "bash -c 'git commit -m x && git push'",
            "git init && git commit -m x && git push -u origin main",
        ))


class ResolutionTest(GuardCase):
    def test_folders_are_followed(self):
        feat, main = self.feat, self.main
        self.expect(None, (
            f"cd {feat} && git commit -m x", f"cd '{feat}'\ngit commit -m x", f"git -C {feat} commit -m x",
            "cd ../feat-repo && git commit -m x", f"(cd {feat} && git commit -m x)",
        ))
        self.expect("ask", (
            f"cd {main} && git commit -m x", f"git -C {main} commit -m x", f"cd {main}; git push",
            f"(cd {feat} && git status); git commit -m x", f"cd {feat} | cat; git commit -m x",
            f"false && cd {feat}; git commit -m x", f"true || cd {feat}; git commit -m x",
            f"if false; then cd {feat}; fi; git commit -m x",
        ), cwd=main)
        self.expect("ask", [f"git -C {main} commit -m x"], cwd=feat)

    def test_tracking_a_remote_main_is_followed(self):
        self.expect("ask", (
            "git switch -t origin/main && git commit -m x", "git switch --track origin/main && git commit -m x",
            "git checkout --track origin/main && git commit -m x",
        ), self.feat)

    def test_commands_that_create_no_commit_add_no_prompt(self):
        self.expect(None, (
            "git merge --squash feat/x", "git merge --no-ff --no-commit feat/x", "git cherry-pick -n HEAD",
            "git revert --no-commit HEAD",
        ), self.main)
        self.expect("ask", (
            "git merge --squash feat/x && git commit -m x", "git merge --no-commit feat/x",
            "git pull --no-commit", "git cherry-pick -Xignore-space-change HEAD",
            "git cherry-pick -Xpatience HEAD", "git revert -Xrenormalize HEAD",
        ), self.main)

    def test_branch_switches_are_followed(self):
        self.expect(None, (
            "git switch -c feat/y && git commit -m x", "git checkout -b feat/y && git commit -m x",
            "git switch -c feat/y && git add a && git commit -m x",
            "git switch -c feat/y && git push -u origin HEAD", "git switch -c feat/y && git push",
        ))
        self.expect("ask", (
            "git switch main && git commit -m x", "git checkout main && git commit -m x",
            "git switch main; git commit -m x",
            "git branch -M main && git push -u origin main", "git branch -m main && git commit -m x",
            "(git switch main) && git commit -m x",
        ), cwd=self.feat)
        self.expect("ask", ["git switch -c feat/y || git commit -m x", "git switch -c feat/y; git commit -m x"])
        (self.main / "README").write_text("x")
        self.expect("ask", ["git checkout README && git commit -m x"])  # Restores a file.

    def test_what_cannot_be_analysed_asks(self):
        self.expect("ask", (
            "git commit -m 'unterminated", "cd $DIR && git commit -m x", "cd /does/not/exist && git commit -m x",
            "git -C \"$REPO\" commit -m x", "GIT_DIR=/x git commit -m x", "git --git-dir=/x/.git commit -m x",
            "git push origin \"$BRANCH\"", "$G commit -m git", "cd - && git push",
            "git switch \"$B\" && git commit -m x",
        ), cwd=self.feat)
        self.expect("ask", ["git push origin 'main"], cwd=self.feat)
        self.expect(None, ["git log 'unterminated"], cwd=self.feat)

    def test_unreadable_payloads(self):
        result = self.run_hook("not json: git push origin main")
        self.assertIn('"ask"', result.stdout)
        self.assertEqual(self.run_hook("not json").stdout, "")

    def test_a_missing_repository_folder_asks(self):
        self.assertEqual(self.decide("git commit -m x", cwd=self.root / "gone"), "ask")

    def test_commands_without_git_are_fast(self):
        started = time.monotonic()
        self.expect(None, ["ls -la"])
        self.assertLess(time.monotonic() - started, 0.5)


class VaultTest(GuardCase):
    def setUp(self):
        super().setUp()
        self.vault = self.new_repo("my vault")
        self.remote = str(self.root / "my vault.git")
        self.configure(self.remote)

    def configure(self, remote):
        data = self.home / ".config" / "claude-harness"
        data.mkdir(parents=True, exist_ok=True)
        (data / "config.json").write_text(json.dumps(
            {"vault": {"path": str(self.vault), "auto_push_remote": remote}}))

    def test_commit_and_push_pass(self):
        self.expect(None, (
            "git commit -m x", "git push", "git push origin main", "git commit -m x && git push",
        ), cwd=self.vault)
        self.expect(None, [f"git -C '{self.vault}' push"])

    def test_other_remotes_and_destructive_pushes_ask(self):
        self.git("remote", "add", "other", str(self.root / "main-repo.git"), cwd=self.vault)
        self.expect("ask", (
            "git push other main", "git push --force origin main", "git push origin :main",
            "git remote set-url origin /x && git push", "git -c remote.origin.pushurl=/x push",
        ), cwd=self.vault)
        self.configure(None)
        self.expect("ask", ["git push"], cwd=self.vault)
        self.expect(None, ["git commit -m x"], cwd=self.vault)
        self.configure("/elsewhere.git")
        self.expect("ask", ["git push"], cwd=self.vault)


class InstallTest(GuardCase):
    def groups(self):
        return json.loads(self.settings.read_text()).get("hooks", {}).get("PreToolUse", [])

    def ours(self):
        return [g for g in self.groups()
                if any(h["command"] == module.MAIN_GUARD_COMMAND for h in g["hooks"])]

    def test_install_status_and_uninstall_keep_foreign_hooks(self):
        foreign = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
        self.claude.mkdir()
        self.settings.write_text(json.dumps({"hooks": {"PreToolUse": [foreign]}}))
        self.assertEqual(self.harness().status(), 1)
        self.install()
        self.install(())
        self.assertEqual(self.groups()[0], foreign)
        self.assertEqual(self.ours(), [{"matcher": "Bash|Monitor", "hooks": [
            {"type": "command", "command": module.MAIN_GUARD_COMMAND, "timeout": 10}]}])
        added = [h for h in module.HOOKS.values() if h.event == "PreToolUse"]
        self.assertEqual(len(self.groups()), 1 + len(added))
        self.assertEqual(self.harness().status(), 0)
        self.harness(("y",)).uninstall()
        self.assertEqual(self.groups(), [foreign])

    def test_a_wrong_matcher_is_repaired(self):
        self.install()
        settings = json.loads(self.settings.read_text())
        settings["hooks"]["PreToolUse"][0]["matcher"] = "Edit"
        self.settings.write_text(json.dumps(settings))
        self.assertEqual(self.harness().status(), 1)
        self.install(())
        self.assertEqual([g["matcher"] for g in self.ours()], ["Bash|Monitor"])
        self.assertNotIn("Edit", [g["matcher"] for g in self.groups()])

    def test_the_installed_wait_loop_guard_denies(self):
        self.install()
        payload = {"tool_name": "Bash", "tool_input": {"command": "while pgrep -f x; do sleep 1; done"}}
        result = subprocess.run(module.WAIT_GUARD_COMMAND, shell=True, env=self.env, text=True,
                                capture_output=True, input=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_installed_command_runs_and_asks_if_the_script_fails(self):
        self.install()

        def run():
            payload = {"cwd": str(self.main), "tool_input": {"command": "git commit -m x"}}
            return subprocess.run(module.MAIN_GUARD_COMMAND, shell=True, env=self.env, text=True,
                                  capture_output=True, input=json.dumps(payload))

        def decision(result):
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"]

        self.assertEqual(decision(run()), "ask")
        link = self.claude / "hooks" / "main_branch_guard.py"
        self.assertEqual(link.resolve(), HOOK)
        link.unlink()
        self.assertEqual(decision(run()), "ask")  # Missing: Python exits with 2.
        link.write_text("raise RuntimeError")
        self.assertEqual(decision(run()), "ask")


if __name__ == "__main__":
    unittest.main()
