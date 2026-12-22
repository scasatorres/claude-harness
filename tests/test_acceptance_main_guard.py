"""Acceptance tests of the main/master guard, run as settings.json registers it."""
import json
import shutil
import subprocess
import sys
import time
import unittest

from test_harness import COPIED, REPO, HarnessCase

GUARD = "main_branch_guard.py"


class Case(HarnessCase):
    def setUp(self):
        super().setUp()
        self.install()
        self.command = next(
            h["command"] for g in self.pre_tool_use() for h in g["hooks"] if GUARD in h["command"])
        self.main = self.new_repo("main-repo")
        self.feat = self.new_repo("feat-repo")
        self.git("switch", "-q", "-c", "feat/x", cwd=self.feat)

    def pre_tool_use(self):
        return json.loads(self.settings.read_text()).get("hooks", {}).get("PreToolUse", [])

    def new_repo(self, name):
        path = self.make_repo(name)
        self.git("commit", "-q", "--allow-empty", "-m", "chore: start", cwd=path)
        self.git("push", "-q", "-u", "origin", "main", cwd=path)
        return path

    def decide(self, command, cwd=None):
        payload = {"hook_event_name": "PreToolUse", "cwd": str(cwd or self.main), "tool_name": "Bash",
                   "tool_input": {"command": command}}
        result = subprocess.run(["sh", "-c", self.command], env=self.env, input=json.dumps(payload),
                                text=True, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, ""), command)
        if not result.stdout:
            return "pass"
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"]

    def expect(self, decisions, commands, cwd=None):
        """Every command must get one of `decisions`; reports all the offenders together."""
        got = {command: self.decide(command, cwd) for command in commands}
        wrong = {c: d for c, d in got.items() if d not in decisions.split("|")}
        self.assertFalse(wrong, f"expected {decisions}:\n" + "\n".join(f"  {d}: {c!r}" for c, d in wrong.items()))


class CommitOnProtectedTest(Case):
    """Criterion 1."""

    def test_wrapped_commits_ask(self):
        self.expect("ask", (
            "git -c user.name=x commit -m x", "git --no-pager commit -m x", "command git commit -m x",
            "nohup git commit -m x", "time git commit -m x", "nice -n 5 git commit -m x",
            "sudo git commit -m x", "timeout 5 git commit -m x", "env -i git commit -m x",
            "A=1 git commit -m x", "exec git commit -m x", "\\git commit -m x", '"git" commit -m x',
            "git 'commit' -m x", "git \\\ncommit -m x", "git commit -m x &", "! git commit -m x",
            "xargs git commit -m < msg", "find . -maxdepth 0 -exec git commit -m x \\;",
        ))

    def test_commits_inside_shell_constructs_ask(self):
        self.expect("ask", (
            "{ git commit -m x; }", "if true; then git commit -m x; fi", "for i in 1; do git commit -m x; done",
            "while true; do git commit -m x; break; done", "case a in a) git commit -m x;; esac",
            "f() { git commit -m x; }; f", "sh -c 'git commit -m x'", "zsh -c 'git commit -m x'",
            "bash -lc 'git commit -m x'", "echo 'git commit -m x' | sh", "bash <<< 'git commit -m x'",
            "echo `git commit -m x`", "cat <(git commit -m x)", "$(which git) commit -m x",
        ))

    def test_branch_changes_in_the_same_command_ask(self):
        self.expect("ask", (
            "git checkout -B main && git commit -m x", "git switch -C main && git commit -m x",
            "git switch - && git commit -m x", "git symbolic-ref HEAD refs/heads/main && git commit -m x",
            "git stash && git switch main && git commit -m x", f"pushd {self.main} && git commit -m x",
            "git switch main 2>/dev/null; git commit -m x", "git checkout -q main && git commit -m x",
            "git switch -c master && git commit -m x",
        ), cwd=self.feat)


class PushToProtectedTest(Case):
    """Criterion 2."""

    def test_refspec_and_option_forms_ask(self):
        self.expect("ask", (
            "git push -f origin main", "git push --force-with-lease origin main",
            "git push --force-with-lease=main:abc origin main", "git push -uf origin main",
            "git push -- origin main", "git push origin -- main", "git push --follow-tags origin main",
            "git push --push-option=x origin main", "git push origin heads/main",
            "git push origin x:heads/main", "git push origin refs/heads/main", "git push origin HEAD~1:main",
            "git push origin @:main", "git push git@example.com:a/b.git main", "git push --branches origin",
            "git push --al", "git push --mirr origin", "git push --del origin main", "git push --repo=origin main",
            "git push origin '*:*'", "git push origin 'refs/heads/*'",
        ), cwd=self.feat)

    def test_shell_spellings_ask(self):
        self.expect("ask", (
            "git push origin main 2>&1 | tail -3", "git push origin main>log", "git push origin 'main'",
            "git push origin ma''in", "git push origin ma\\in", "git push origin {main,feat/x}",
            "git push origin $'main'", "git push origin main # publish", "git push origin ma*",
            "git push origin $(git branch --show-current)", "git pu\\\nsh origin main",
            "echo main | xargs git push origin", "git push origin ${B:-main}",
        ), cwd=self.feat)

    def test_head_and_no_refspec_on_main_ask(self):
        self.expect("ask", ("git push origin HEAD", "git push origin @", "git push --force", "git push -q"))
        self.expect("ask", (
            "git switch main && git push", "git switch main && git push origin HEAD",
            f"cd {self.main} && git push", f"git -C {self.main} push origin HEAD", f"pushd {self.main}; git push",
        ), cwd=self.feat)

    def dry_run_updates_main(self, command):
        """Proof with real git that the command would write to main."""
        output = self.git(*command.split()[1:], "--dry-run", "--porcelain", cwd=self.feat).stdout
        self.assertIn("refs/heads/main", output, command)

    def test_upstream_mapping_of_an_explicit_branch_asks(self):
        self.git("branch", "-q", "-u", "origin/main", cwd=self.feat)
        self.git("config", "push.default", "upstream", cwd=self.feat)
        self.git("commit", "-q", "--allow-empty", "-m", "feat: y", cwd=self.feat)
        self.dry_run_updates_main("git push origin feat/x")
        self.expect("ask", ["git push origin feat/x"], cwd=self.feat)

    def test_configured_push_refspec_asks(self):
        self.git("config", "remote.origin.push", "refs/heads/feat/x:refs/heads/main", cwd=self.feat)
        self.git("commit", "-q", "--allow-empty", "-m", "feat: y", cwd=self.feat)
        commands = ["git push", "git push origin", "git push origin feat/x"]
        for command in commands:
            self.dry_run_updates_main(command)
        self.expect("ask", commands, cwd=self.feat)

    def test_the_evasive_forms_really_write_to_main(self):
        self.git("commit", "-q", "--allow-empty", "-m", "feat: y", cwd=self.feat)
        for command in (
            "git push --al --dry-run --porcelain", "git push --mirr --dry-run --porcelain origin",
            "git -c remote.origin.push=HEAD:main push --dry-run --porcelain",
            "git -c push.default=upstream -c branch.feat/x.remote=origin -c branch.feat/x.merge=refs/heads/main push --dry-run --porcelain",
        ):
            output = subprocess.run(["bash", "-c", command], cwd=self.feat, env=self.env, text=True,
                                    capture_output=True).stdout
            self.assertIn("refs/heads/main", output, command)
        for shell in ("bash", "zsh"):
            if shutil.which(shell):
                output = subprocess.run(
                    [shell, "-c", "echo git push origin {main,feat/x} ${B:-main}"], env=self.env,
                    text=True, capture_output=True).stdout
                self.assertEqual(output.split(), "git push origin main feat/x main".split(), shell)

    def test_configuration_changed_by_the_same_command_asks(self):
        self.expect("ask", (
            "git config remote.origin.push HEAD:main && git push",
            "git config push.default upstream && git branch -u origin/main && git push",
            "git -c push.default=upstream -c branch.feat/x.remote=origin -c branch.feat/x.merge=refs/heads/main push",
            "git -c remote.origin.push=HEAD:main push",
            "git config remote.origin.mirror true && git push",
        ), cwd=self.feat)


class TogetherTest(Case):
    """Criterion 3."""

    def test_commit_and_push_on_main_are_denied(self):
        self.expect("deny", (
            "git commit -am x && git push", "git add -A\ngit commit -m x\ngit push origin main",
            "git commit -m x || git push", "git commit -m x && git push origin HEAD",
            "git commit -F - <<'EOF' && git push\nfeat: x\nEOF", "git commit -m x && git push 2>&1 | tail -2",
            "sh -c 'git commit -m x' && sh -c 'git push'",
        ))
        self.expect("deny", [f"cd {self.main} && git commit -m x && git push"], cwd=self.feat)


class FeatureBranchTest(Case):
    """Criterion 4."""

    def test_usual_work_adds_no_prompts(self):
        self.expect("pass", (
            "git commit -am 'feat: x'", "git commit -m \"fix: don't git push origin main\"",
            "git commit -m 'feat: x' -m 'Then: git push origin main'",
            "git commit -F - <<'EOF'\nfeat: x\n\ngit push origin main\nEOF",
            "git commit -m \"$(cat <<'EOF'\nfeat: don't break\n\ngit commit && git push origin main (later)\nEOF\n)\"",
            "git add -A && git commit -m 'feat: x' && git push -u origin feat/x 2>&1 | tail -5",
            "git commit -m 'feat: x' && git push origin HEAD", "git commit -m \"$MSG\"",
            "git commit -m \"docs: the \\`git push origin main\\` step\"",
            "git commit -m 'feat: x' # not git push origin main",
            "git push origin feat/x && gh pr create --title x --body 'git push origin main'",
            "git status && git log main..HEAD --oneline", "git diff main...HEAD", "git merge origin/main",
            "git rebase main", "git fetch origin main:main", "git push --force-with-lease",
            "git push -u origin \"$(git branch --show-current)\"",
            "git switch -c feat/y && git commit -m x && git push -u origin feat/y",
        ), cwd=self.feat)

    def test_mentions_without_git_operations_add_no_prompts(self):
        self.expect("pass", (
            "echo 'git push origin main'", "grep -rn 'git push origin main' .", "rg 'git commit' docs",
            "cat > notes.md <<'EOF'\ngit commit -m x\ngit push origin main\nEOF",
            "python3 -c 'print(\"git push origin main\")'", "ls # git commit",
        ))

    def test_work_from_another_folder_adds_no_prompts(self):
        self.expect("pass", (
            f"cd {self.feat} && git add -A && git commit -m 'feat: x' && git push",
            f"git -C {self.feat} commit -m x && git -C {self.feat} push",
        ), cwd=self.main)


class FirstCommitAndGuidelinesTest(Case):
    """Criterion 5."""

    def test_first_commit_asks_whatever_the_branch(self):
        got = {}
        for branch in ("main", "master", "trunk"):
            path = self.root / f"new-{branch}"
            path.mkdir()
            self.git("init", "-q", "-b", branch, cwd=path)
            got[branch] = self.decide("git commit -m 'chore: start'", cwd=path)
        self.assertEqual(got, dict.fromkeys(got, "ask"))
    def test_init_and_first_commit_in_one_command_asks(self):
        fresh = self.root / "fresh"
        fresh.mkdir()
        self.expect("ask", ["git init -b trunk && git add -A && git commit -m x"], cwd=fresh)

    def test_guidelines_commits_on_main_ask(self):
        (self.main / "guidelines").mkdir()
        (self.main / "guidelines" / "global.md").write_text("x")
        self.expect("ask", ("git add guidelines && git commit -m 'docs: x'",
                            "git commit -m 'docs: x' guidelines/global.md"))


class VaultTest(Case):
    """Criterion 6."""

    def setUp(self):
        super().setUp()
        self.vault = self.new_repo("my vault")
        self.configure(str(self.root / "my vault.git"))

    def configure(self, remote):
        path = self.home / ".config" / "claude-harness" / "config.json"
        config = json.loads(path.read_text()) if path.exists() else {}
        config["vault"] = {"path": str(self.vault), "auto_push_remote": remote}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config))

    def test_configured_remote_passes(self):
        (self.vault / "notes").mkdir()
        self.expect("pass", (
            "git add -A && git commit -m 'docs: note' && git push", "git push -u origin main",
            "git push origin HEAD",
        ), cwd=self.vault)
        self.expect("pass", ["git commit -m x && git push"], cwd=self.vault / "notes")
        self.expect("pass", [f"cd '{self.vault}' && git commit -m x && git push"], cwd=self.feat)

    def test_other_destinations_ask(self):
        other = str(self.root / "main-repo.git")
        self.expect("ask", (
            f"git push {other} main", f"git push --repo={other}",
            f"git remote add o {other} && git push o main",
            f"git config remote.origin.url {other} && git push",
            f"git -c url.{other}.pushInsteadOf='{self.root}/my vault.git' push",
        ), cwd=self.vault)
        self.git("config", "remote.origin.pushurl", other, cwd=self.vault)
        self.expect("ask", ("git push", "git push origin main"), cwd=self.vault)

    def test_global_rewrite_of_the_vault_remote_asks(self):
        self.git("config", "--global", f"url.{self.root}/main-repo.git.pushInsteadOf",
                 f"{self.root}/my vault.git", cwd=self.vault)
        self.expect("ask", ["git push"], cwd=self.vault)

    def test_exception_does_not_leak_to_other_repositories(self):
        inner = self.vault / "inner"
        inner.mkdir()
        self.git("init", "-q", "-b", "main", cwd=inner)
        self.expect("ask", ["git commit -m x"], cwd=inner)
        self.expect("ask", (f"git -C {self.main} commit -m x", f"cd {self.main} && git push"), cwd=self.vault)

    def test_broken_configuration_does_not_pass(self):
        (self.home / ".config" / "claude-harness" / "config.json").write_text("{broken")
        self.expect("ask", ["git push"], cwd=self.vault)


class UnparseableTest(Case):
    """Criterion 7."""

    def test_unparseable_protected_commands_ask(self):
        self.expect("ask|deny", (
            "git push origin \"main", "git commit -m \"x", "(git push origin main", "git push origin main )",
            "git commit -m \"$(cat <<EOF\nx", "if true; then git push origin main",
            "A=push; git $A origin main", "git $(echo push) origin main", "eval \"$CMD\" git push",
        ), cwd=self.feat)
        self.expect("ask|deny", ("git commit -m 'x", "git -C ~nobody_here commit -m x"))

    def test_large_commands_answer_before_the_hook_timeout(self):
        # Claude Code lets the command through when a hook times out.
        for command in (
            "true || cd /tmp; " * 40 + "git push origin main",
            "git switch -q main && " * 60 + "git push origin main",
            "echo " + "$(" * 25 + "true" + ")" * 25 + "; git push origin main",
            "echo x\n" * 3000 + "git push origin main",
        ):
            started = time.monotonic()
            self.expect("ask", [command], cwd=self.feat)
            self.assertLess(time.monotonic() - started, 5, command[:40])


class InstallationTest(Case):
    """Criterion 8."""

    def guards(self):
        return [h for g in self.pre_tool_use() for h in g["hooks"] if GUARD in h["command"]]

    def test_second_install_changes_nothing(self):
        before = self.settings.read_text()
        self.install(())
        self.assertEqual(self.settings.read_text(), before)
        self.assertEqual(len(self.guards()), 1)

    def test_status_reports_a_missing_hook(self):
        self.assertEqual(self.harness().status(), 0)
        settings = json.loads(self.settings.read_text())
        del settings["hooks"]["PreToolUse"]
        self.settings.write_text(json.dumps(settings))
        self.assertEqual(self.harness().status(), 1)

    def test_status_reports_a_missing_script(self):
        (self.claude / "hooks" / GUARD).unlink()
        self.assertEqual(self.harness().status(), 1)

    def test_uninstall_keeps_a_foreign_hook_in_the_same_group(self):
        foreign = {"type": "command", "command": "echo mine"}
        settings = json.loads(self.settings.read_text())
        settings["hooks"]["PreToolUse"][0]["hooks"].append(foreign)
        self.settings.write_text(json.dumps(settings))
        self.harness(("y",)).uninstall()
        self.assertEqual(self.pre_tool_use(), [{"matcher": "Bash|Monitor", "hooks": [foreign]}])
        self.assertFalse((self.claude / "hooks" / GUARD).is_symlink())

    def test_upgrade_from_an_install_without_the_hook(self):
        self.harness(("y",)).uninstall()
        repo = self.root / "old"
        repo.mkdir()
        for name in COPIED:
            source = REPO / name
            (shutil.copytree if source.is_dir() else shutil.copy2)(source, repo / name)
        script = repo / "claude" / "hooks" / GUARD
        content, installer = script.read_bytes(), repo / "installer" / "harness.py"
        current = installer.read_text()
        # The previous installer: same code, without the guard among its hooks.
        older = "".join(line for line in current.splitlines(True) if "MAIN_GUARD_COMMAND: Hook(" not in line)
        self.assertNotEqual(older, current)
        installer.write_text(older)
        script.unlink()
        result = subprocess.run([sys.executable, "-B", str(installer), "--yes", "--allow-worktree"],
                                env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.guards(), [])
        script.write_bytes(content)
        installer.write_text(current)
        self.assertEqual(self.harness(repo=repo).status(), 1)
        self.install((), repo=repo)
        self.assertEqual(len(self.guards()), 1)
        self.assertEqual((self.claude / "hooks" / GUARD).resolve(), script)
        self.assertEqual(self.harness(repo=repo).status(), 0)


if __name__ == "__main__":
    unittest.main()
