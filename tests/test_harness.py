import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "installer"))
import harness as module  # noqa: E402
from harness import Harness, HarnessError  # noqa: E402

COPIED = ("claude", "git", "guidelines", "installer", "third_party", "vault-templates", "install.sh")


def snapshot(root):
    result = {}
    for path in sorted(Path(root).rglob("*")):
        key = str(path.relative_to(root))
        if path.is_symlink():
            result[key] = "-> " + os.readlink(path)
        elif path.is_file():
            result[key] = path.read_bytes()
        else:
            result[key] = None
    return result


class HarnessCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(os.path.realpath(temporary.name))
        self.home = self.root / "my home"
        self.home.mkdir()
        self.output = []
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com",
        }
        previous = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(previous)))
        os.environ.clear()
        os.environ.update(self.env)
        self.claude = self.home / ".claude"
        self.settings = self.claude / "settings.json"
        self.claude_md = self.claude / "CLAUDE.md"

    def git(self, *args, cwd, check=True):
        result = subprocess.run(["git", *args], cwd=cwd, env=self.env, text=True, capture_output=True)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def harness(self, answers=(), repo=REPO, **options):
        answers = iter(answers)

        def ask(question):
            try:
                return next(answers)
            except StopIteration:
                self.fail(f"Unexpected question: {question}")

        return Harness(repo, self.home, ask=ask, out=self.output.append, **options)

    def install(self, answers=("n",), repo=REPO, vault=None, no_vault=False, auto_push=None, **options):
        instance = self.harness(answers, repo, **options)
        instance.install(vault, no_vault, auto_push, allow_worktree=True)
        return instance

    def make_repo(self, name, remote=True):
        path = self.root / name
        path.mkdir()
        self.git("init", "-q", "-b", "main", cwd=path)
        if remote:
            self.git("init", "-q", "--bare", "-b", "main", str(self.root / f"{name}.git"), cwd=self.root)
            self.git("remote", "add", "origin", str(self.root / f"{name}.git"), cwd=path)
        return path


class InstallTest(HarnessCase):
    def test_fresh_install_is_complete_and_repeatable(self):
        self.install()
        self.assertEqual(self.harness().status(), 0)
        self.assertEqual((self.claude / "agents" / "git.md").resolve(), REPO / "claude" / "agents" / "git.md")
        self.assertTrue((self.claude / "skills" / "caveman" / "SKILL.md").is_file())
        self.assertIn("- Vault: no configurado", self.claude_md.read_text())
        self.assertNotIn("vault.md", self.claude_md.read_text())
        before = snapshot(self.home)
        self.install(())
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(self.output[-1], "Todo estaba al día.")

    def test_dry_run_changes_nothing(self):
        (self.claude / "agents").mkdir(parents=True)
        (self.claude / "agents" / "git.md").write_text("mine")
        before = snapshot(self.home)
        self.install((), dry_run=True, vault=str(self.home / "New vault"))
        self.assertEqual(snapshot(self.home), before)

    def test_settings_and_claude_md_are_merged(self):
        self.claude.mkdir()
        other = {"hooks": [{"type": "command", "command": "echo mine"}]}
        self.settings.write_text(json.dumps({"theme": "dark", "hooks": {"SessionStart": [other], "Stop": [other]}}))
        self.claude_md.write_text("# Mine\n")
        self.install()
        settings = json.loads(self.settings.read_text())
        self.assertEqual(settings["theme"], "dark")
        self.assertEqual(settings["hooks"]["SessionStart"][0], other)
        self.assertEqual(len(settings["hooks"]["SessionStart"]), 5)
        self.assertEqual(settings["hooks"]["Stop"], [other])
        self.assertTrue(self.claude_md.read_text().startswith("# Mine\n\n" + module.BLOCK_START))

    def test_linked_settings_stay_linked(self):
        self.claude.mkdir()
        real = self.home / "dotfiles.json"
        real.write_text("{}")
        self.settings.symlink_to(real)
        self.install()
        self.assertTrue(self.settings.is_symlink())
        self.assertIn("SessionStart", real.read_text())

    def test_invalid_files_abort_before_any_change(self):
        self.claude.mkdir()
        for path, text in ((self.settings, "{broken"), (self.claude_md, module.BLOCK_START)):
            with self.subTest(path=path.name):
                path.write_text(text)
                before = snapshot(self.home)
                with self.assertRaises(HarnessError):
                    self.install()
                self.assertEqual(snapshot(self.home), before)
                path.unlink()

    def test_conflict_declined_keeps_the_file(self):
        mine = self.claude / "skills" / "git"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("mine")
        self.install(("n", "n"))
        self.assertEqual((mine / "SKILL.md").read_text(), "mine")
        self.assertFalse(mine.is_symlink())
        self.assertEqual(self.harness().status(), 1)

    def test_uninstall_restores_everything(self):
        (self.claude / "agents").mkdir(parents=True)
        (self.claude / "skills").mkdir()
        (self.claude / "agents" / "git.md").write_text("mine")
        (self.home / "elsewhere").mkdir()
        (self.claude / "skills" / "caveman").symlink_to("../../elsewhere")
        self.settings.write_text('{\n  "theme": "dark"\n}\n')
        self.claude_md.write_text("# Mine\n")
        self.git("config", "--global", "user.name", "Someone", cwd=self.home)
        before = {k: v for k, v in snapshot(self.home).items() if v is not None}
        self.install(("n", "y", "y"))
        self.assertEqual(self.harness().status(), 0)
        self.harness(("y",)).uninstall()
        after = {k: v for k, v in snapshot(self.home).items()
                 if v is not None and not k.startswith(".config/claude-harness")}
        self.assertEqual(after, before)

    def test_uninstall_keeps_files_replaced_by_the_user(self):
        self.install()
        agent = self.claude / "agents" / "git.md"
        agent.unlink()
        agent.write_text("new")
        self.harness(("y",)).uninstall()
        self.assertEqual(agent.read_text(), "new")
        self.assertFalse(self.claude_md.exists())

    def test_moved_repository_is_relinked_without_questions(self):
        first, second = self.root / "one", self.root / "two words"
        for target in (first, second):
            target.mkdir()
            for name in COPIED:
                source = REPO / name
                (shutil.copytree if source.is_dir() else shutil.copy2)(source, target / name)
        self.install(repo=first)
        shutil.rmtree(first)
        self.assertEqual(self.harness(repo=second).status(), 1)
        self.install((), repo=second)
        self.assertEqual(self.harness(repo=second).status(), 0)
        self.assertIn("two\\ words", self.claude_md.read_text())

    def test_worktree_is_refused(self):
        repo = self.root / "worktree"
        repo.mkdir()
        (repo / ".git").write_text("gitdir: elsewhere")
        with self.assertRaisesRegex(HarnessError, "worktree"):
            self.harness(repo=repo).install()

    def test_existing_git_template_is_respected(self):
        self.git("config", "--global", "init.templateDir", "/mine", cwd=self.home)
        self.install()
        value = self.git("config", "--global", "init.templateDir", cwd=self.home).stdout.strip()
        self.assertEqual(value, "/mine")
        self.assertTrue(any("init.templateDir" in line for line in self.output))

    def test_shell_entry_point(self):
        run = lambda *args: subprocess.run(  # noqa: E731
            [str(REPO / "install.sh"), *args], env=self.env, text=True, capture_output=True,
            stdin=subprocess.DEVNULL)
        result = run("--yes", "--allow-worktree")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(run("status").returncode, 0)
        self.assertEqual(run("uninstall").returncode, 1)  # Needs an answer.
        self.assertEqual(run("update", "--yes").returncode, 2)


class ModelTest(HarnessCase):
    def read_settings(self):
        return json.loads(self.settings.read_text())

    def write_settings(self, value):
        self.claude.mkdir(exist_ok=True)
        self.settings.write_text(json.dumps(value))

    def state(self):
        return json.loads((self.home / ".config" / "claude-harness" / "state.json").read_text())

    def test_fresh_install_sets_the_model_once(self):
        self.install()
        self.assertEqual(self.read_settings()["model"], "opusplan")
        self.assertIs(self.state()["model_set"], True)
        before = snapshot(self.home)
        self.install(())
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(self.output[-1], "Todo estaba al día.")

    def test_hook_and_model_share_one_write_and_backup(self):
        self.write_settings({"theme": "dark"})
        self.install(verbose=True)
        lines = [line for line in self.output if str(self.settings) in line]
        self.assertEqual(len(lines), 1, lines)
        backups = list((self.home / ".config" / "claude-harness" / "backups").rglob("settings.json"))
        self.assertEqual([json.loads(p.read_text()) for p in backups], [{"theme": "dark"}])

    def test_existing_model_is_kept_with_a_warning(self):
        self.write_settings({"model": "sonnet"})
        self.install()
        self.assertEqual(self.read_settings()["model"], "sonnet")
        self.assertNotIn("model_set", self.state())
        self.assertTrue(any(line.startswith("Aviso:") and "opusplan" in line for line in self.output))
        self.assertEqual(self.harness().status(), 0)
        self.assertTrue(any(line.startswith("aviso") and "sonnet" in line for line in self.output))
        self.harness(("y",)).uninstall()
        self.assertEqual(self.read_settings(), {"model": "sonnet"})

    def test_missing_model_is_a_problem_and_is_repaired(self):
        self.install()
        settings = self.read_settings()
        del settings["model"]
        self.write_settings(settings)
        self.assertEqual(self.harness().status(), 1)
        self.install(())
        self.assertEqual(self.harness().status(), 0)

    def test_uninstall_removes_only_our_model(self):
        self.install()
        self.harness(("y",)).uninstall()
        self.assertNotIn("model", self.read_settings())
        self.assertNotIn("model_set", self.state())

    def test_uninstall_keeps_a_model_the_user_had_or_changed(self):
        self.write_settings({"model": "opusplan"})
        self.install()
        self.assertNotIn("model_set", self.state())
        self.harness(("y",)).uninstall()
        self.assertEqual(self.read_settings(), {"model": "opusplan"})
        self.write_settings({})
        self.install()
        self.write_settings({**self.read_settings(), "model": "haiku"})
        self.harness(("y",)).uninstall()
        self.assertEqual(self.read_settings(), {"model": "haiku"})
        self.assertNotIn("model_set", self.state())

    def test_a_model_chosen_again_after_switching_is_the_users(self):
        self.install()
        self.write_settings({**self.read_settings(), "model": "sonnet"})
        self.install(())
        self.write_settings({**self.read_settings(), "model": "opusplan"})
        self.harness(("y",)).uninstall()
        self.assertEqual(self.read_settings().get("model"), "opusplan")

    def test_dry_run_keeps_settings_and_record(self):
        self.write_settings({"theme": "dark"})
        before = snapshot(self.home)
        self.install((), dry_run=True)
        self.assertEqual(snapshot(self.home), before)
        self.install()
        before = snapshot(self.home)
        self.harness(dry_run=True).uninstall()
        self.assertEqual(snapshot(self.home), before)


class CompactWindowTest(HarnessCase):
    read_settings = ModelTest.read_settings
    write_settings = ModelTest.write_settings
    state = ModelTest.state

    def test_fresh_install_sets_it_once_without_a_prompt_hook(self):
        self.install()
        settings = self.read_settings()
        self.assertEqual(settings["autoCompactWindow"], 250000)
        self.assertNotIn("UserPromptSubmit", settings["hooks"])
        self.assertIs(self.state()["compact_window_set"], True)
        before = snapshot(self.home)
        self.install(())
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(self.output[-1], "Todo estaba al día.")

    def test_a_value_of_the_user_is_kept_with_a_notice(self):
        self.write_settings({"autoCompactWindow": 300000})
        self.install()
        self.assertEqual(self.read_settings()["autoCompactWindow"], 300000)
        self.assertNotIn("compact_window_set", self.state())
        self.assertTrue(any(line.startswith("Aviso:") and "300000" in line for line in self.output))
        self.assertEqual(self.harness().status(), 0)
        self.assertTrue(any(line.startswith("aviso") and "300000" in line for line in self.output))
        self.harness(("y",)).uninstall()
        self.assertEqual(self.read_settings(), {"autoCompactWindow": 300000})

    def test_a_missing_value_is_a_problem_and_is_repaired(self):
        self.install()
        settings = self.read_settings()
        del settings["autoCompactWindow"]
        self.write_settings(settings)
        self.assertEqual(self.harness().status(), 1)
        self.install(())
        self.assertEqual(self.harness().status(), 0)

    def test_uninstall_removes_only_the_value_we_added(self):
        self.install()
        self.harness(("y",)).uninstall()
        self.assertNotIn("autoCompactWindow", self.read_settings())
        self.assertNotIn("compact_window_set", self.state())
        self.write_settings({"autoCompactWindow": 250000})
        self.install()
        self.harness(("y",)).uninstall()
        self.assertEqual(self.read_settings(), {"autoCompactWindow": 250000})

    def test_a_value_chosen_again_after_changing_it_is_the_users(self):
        self.install()
        self.write_settings({**self.read_settings(), "autoCompactWindow": 300000})
        self.install(())
        self.write_settings({**self.read_settings(), "autoCompactWindow": 250000})
        self.harness(("y",)).uninstall()
        self.assertEqual(self.read_settings().get("autoCompactWindow"), 250000)


class RetiredContextHookTest(HarnessCase):
    COMMAND = 'python3 -I "$HOME/.claude/hooks/context_size_hook.py" 2>/dev/null || true'
    FOREIGN = {"hooks": [{"type": "command", "command": "echo mine"}]}

    def old_install(self, *foreign):
        """The state that a previous version left behind."""
        self.install()
        data = self.home / ".config" / "claude-harness"
        link = self.claude / "hooks" / "context_size_hook.py"
        source = str(REPO / "claude" / "hooks" / "context_size_hook.py")
        link.symlink_to(source)
        state = json.loads((data / "state.json").read_text())
        state["links"][str(link)] = {"source": source, "backup": None}
        (data / "state.json").write_text(json.dumps(state))
        settings = json.loads(self.settings.read_text())
        group = {"hooks": [{"type": "command", "command": self.COMMAND, "timeout": 5}]}
        settings["hooks"]["UserPromptSubmit"] = [*foreign, group]
        self.settings.write_text(json.dumps(settings))
        cache = data / "context-warnings.json"
        cache.write_text("{}")
        (data / "other.json").write_text("{}")
        return link, cache

    def hooks(self):
        return json.loads(self.settings.read_text())["hooks"]

    def test_upgrade_removes_entry_link_and_cache(self):
        link, cache = self.old_install(self.FOREIGN)
        self.assertEqual(self.harness().status(), 0)
        self.assertFalse(any("aviso de contexto" in line for line in self.output))
        before = snapshot(self.home)
        self.install((), dry_run=True)
        self.assertEqual(snapshot(self.home), before)
        self.install(())
        self.assertEqual(self.hooks()["UserPromptSubmit"], [self.FOREIGN])
        self.assertFalse(os.path.lexists(link))
        self.assertFalse(cache.exists())
        self.assertTrue((cache.parent / "other.json").exists())
        before = snapshot(self.home)
        self.install(())
        self.assertEqual(snapshot(self.home), before)

    def test_upgrade_leaves_no_empty_structures(self):
        self.old_install()
        self.install(())
        self.assertNotIn("UserPromptSubmit", self.hooks())
        self.assertNotIn([], self.hooks().values())

    def test_uninstall_removes_a_leftover_entry(self):
        link, _ = self.old_install(self.FOREIGN)
        self.harness(("y",)).uninstall()
        self.assertEqual(self.hooks(), {"UserPromptSubmit": [self.FOREIGN]})
        self.assertFalse(os.path.lexists(link))


class CommitHookTest(HarnessCase):
    def test_new_repositories_reject_bad_messages(self):
        self.install()
        repo = self.make_repo("project", remote=False)
        cases = {
            "feat: add x": True, "fix(api): handle null": True, "feat(api)!: drop v1": True,
            "Revert \"feat: add x\"": True, "fixup! feat: add x": True,
            "Add x": False, "feature: add x": False, "feat:add x": False, "Feat: add x": False,
            "feat(): add x": False, "Merge my stuff": False,
        }
        for message, accepted in cases.items():
            with self.subTest(message=message):
                result = self.git("commit", "-q", "--allow-empty", "-m", message, cwd=repo, check=False)
                self.assertEqual(result.returncode == 0, accepted, result.stderr)


class VaultTest(HarnessCase):
    def test_new_vault(self):
        vault = self.home / "My vault"
        self.install(("y", str(vault), "y"))
        self.assertEqual((vault / "Pautas globales.md").resolve(), REPO / "guidelines" / "global.md")
        self.assertTrue((vault / "Plantillas" / "Ficha.md").is_file())
        self.assertIn(f"- Vault: `{vault}`", self.claude_md.read_text())
        self.assertIn("automático: `ninguno`", self.claude_md.read_text())
        self.install(())
        self.assertEqual(self.output[-1], "Todo estaba al día.")

    def test_disconnecting_keeps_the_notes(self):
        vault = self.make_repo("vault")
        (vault / "Plantillas").mkdir()
        (vault / "Plantillas" / "Ficha.md").write_text("mine")
        (vault / "Pautas globales.md").write_text("old")
        self.install(("y",), vault=str(vault))
        self.assertEqual((vault / "Plantillas" / "Ficha.md").read_text(), "mine")
        self.assertEqual(self.git("status", "--porcelain", "--", "*.md", cwd=vault).stdout.count("Pautas"), 0)
        self.install((), no_vault=True)
        self.assertEqual((vault / "Pautas globales.md").read_text(), "old")
        self.assertFalse(os.path.lexists(vault / "Pautas del vault.md"))
        self.assertEqual(self.harness().status(), 0)

    def test_auto_push_is_limited_to_the_configured_remote(self):
        vault = self.make_repo("vault")
        self.install((), vault=str(vault))
        self.assertFalse(os.path.lexists(vault / ".git" / "hooks" / "pre-push"))
        self.install(("y",), auto_push=True)
        self.assertEqual(self.harness().status(), 0)
        self.git("commit", "-q", "--allow-empty", "-m", "docs: x", cwd=vault)
        self.git("push", "-q", "origin", "main", cwd=vault)
        self.git("init", "-q", "--bare", str(self.root / "other.git"), cwd=self.root)
        self.git("remote", "set-url", "origin", str(self.root / "other.git"), cwd=vault)
        result = self.git("push", "origin", "main", cwd=vault, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Push rechazado", result.stderr)
        self.assertEqual(self.harness().status(), 1)
        self.install((), auto_push=False)
        self.assertFalse(os.path.lexists(vault / ".git" / "hooks" / "pre-push"))

    def test_auto_push_never_rewrites_or_deletes_main(self):
        vault = self.make_repo("vault")
        self.install(("y",), vault=str(vault), auto_push=True)
        for branch in ("main", "master"):
            with self.subTest(branch=branch):
                self.git("switch", "-q", "-C", branch, cwd=vault)
                self.git("commit", "-q", "--allow-empty", "-m", "docs: one", cwd=vault)
                self.git("push", "-q", "origin", branch, cwd=vault)  # New branch.
                self.git("commit", "-q", "--allow-empty", "-m", "docs: two", cwd=vault)
                self.git("push", "-q", "origin", branch, cwd=vault)  # Fast-forward.
                pushed = self.git("rev-parse", "HEAD", cwd=vault).stdout
                self.git("commit", "-q", "--amend", "--allow-empty", "-m", "docs: other", cwd=vault)
                for args in (("--force", "origin", branch), ("origin", f":{branch}")):
                    result = self.git("push", *args, cwd=vault, check=False)
                    self.assertNotEqual(result.returncode, 0, args)
                    self.assertIn("Push rechazado", result.stderr)
                remote = self.git("rev-parse", branch, cwd=self.root / "vault.git").stdout
                self.assertEqual(remote, pushed)
        self.git("switch", "-q", "-c", "feat/x", cwd=vault)
        self.git("push", "-q", "origin", "feat/x", cwd=vault)
        self.git("commit", "-q", "--amend", "--allow-empty", "-m", "docs: again", cwd=vault)
        self.git("push", "-q", "--force", "origin", "feat/x", cwd=vault)

    def test_auto_push_accepts_a_source_written_with_spaces(self):
        vault = self.make_repo("vault")
        self.install(("y",), vault=str(vault), auto_push=True)
        self.git("commit", "-q", "--allow-empty", "-m", "docs: one two", cwd=vault)
        self.git("push", "-q", "origin", "HEAD^{/one two}:refs/heads/main", cwd=vault)

    def test_auto_push_rejects_main_when_ancestry_is_unknown(self):
        vault = self.make_repo("vault")
        self.install(("y",), vault=str(vault), auto_push=True)
        self.git("commit", "-q", "--allow-empty", "-m", "docs: one", cwd=vault)
        hook = vault / ".git" / "hooks" / "pre-push"
        head = self.git("rev-parse", "HEAD", cwd=vault).stdout.strip()
        remote = str(self.root / "vault.git")
        for line in (f"refs/heads/main {head} refs/heads/main {'1' * 40}\n", "garbage\n"):
            result = subprocess.run([str(hook), "origin", remote], cwd=vault, env=self.env, input=line,
                                    text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0, line)
            self.assertIn("Push rechazado", result.stderr)

    def test_auto_push_refuses_unsafe_vaults(self):
        plain = self.root / "plain"
        plain.mkdir()
        with self.assertRaisesRegex(HarnessError, "repositorio"):
            self.install((), vault=str(plain), auto_push=True)
        vault = self.make_repo("vault")
        self.git("remote", "set-url", "origin", "https://user:secret@example.com/v.git", cwd=vault)
        with self.assertRaisesRegex(HarnessError, "credenciales") as caught:
            self.install((), vault=str(vault), auto_push=True)
        self.assertNotIn("secret", str(caught.exception))


class UpdateTest(HarnessCase):
    def setUp(self):
        super().setUp()
        self.upstream = self.make_repo("upstream", remote=False)
        (self.upstream / "file.txt").write_text("one\n")
        self.commit("feat: one")
        self.git("clone", "-q", str(self.upstream), str(self.root / "clone"), cwd=self.root)
        self.clone = self.root / "clone"

    def commit(self, message):
        self.git("add", "--all", cwd=self.upstream)
        self.git("commit", "-q", "-m", message, cwd=self.upstream)

    def head(self, repo):
        return self.git("rev-parse", "HEAD", cwd=repo).stdout

    def test_shows_the_diff_and_applies_after_approval(self):
        self.assertFalse(self.harness(repo=self.clone).update())
        (self.upstream / "file.txt").write_text("two\x1b[2K hidden\n")
        (self.upstream / ".gitattributes").write_text("* -diff\n")
        self.commit("feat: two")
        old = self.head(self.clone)
        with self.assertRaisesRegex(HarnessError, "cancelada"):
            self.harness(("v", "n"), repo=self.clone).update()
        self.assertEqual(self.head(self.clone), old)
        self.assertIn("+two\\x1b[2K hidden", "\n".join(self.output))
        self.assertTrue(self.harness(("a",), repo=self.clone).update())
        self.assertEqual(self.head(self.clone), self.head(self.upstream))

    def test_refuses_unsafe_states(self):
        (self.clone / "file.txt").write_text("local\n")
        with self.assertRaisesRegex(HarnessError, "sin guardar"):
            self.harness(repo=self.clone).update()
        self.git("checkout", "-q", "--", "file.txt", cwd=self.clone)
        self.git("switch", "-q", "-c", "feat/x", cwd=self.clone)
        with self.assertRaisesRegex(HarnessError, "rama main"):
            self.harness(repo=self.clone).update()
        self.git("switch", "-q", "main", cwd=self.clone)
        self.git("commit", "-q", "--allow-empty", "-m", "feat: local", cwd=self.clone)
        (self.upstream / "file.txt").write_text("three\n")
        self.commit("feat: three")
        with self.assertRaisesRegex(HarnessError, "divergido"):
            self.harness(repo=self.clone).update()


class PrivacyTest(unittest.TestCase):
    def test_no_personal_data(self):
        listing = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                                 cwd=REPO, text=True, capture_output=True, check=True).stdout
        remote = subprocess.run(["git", "remote", "get-url", "origin"], cwd=REPO, text=True, capture_output=True).stdout
        owner = os.environ.get("GITHUB_REPOSITORY_OWNER") or "".join(re.findall(r"github\.com[:/]([^/]+)/", remote))
        patterns = [r"/(?:Users|home)/[A-Za-z0-9_]", r"github\.com[:/][^/\s]+/[^/\s]*vault"]
        if owner:
            patterns.append(re.escape(owner))
        for name in listing.splitlines():
            if name == "tests/test_harness.py":
                continue
            text = (REPO / name).read_text(encoding="utf-8")
            for pattern in patterns:
                with self.subTest(file=name, pattern=pattern):
                    self.assertIsNone(re.search(pattern, text, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
