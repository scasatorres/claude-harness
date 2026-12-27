"""Acceptance tests of the compaction window and the retired context warning, through install.sh."""
import io
import json
import os
import subprocess
import tarfile
import unittest

from test_acceptance_updates import Base
from test_harness import REPO, snapshot

WITH_WARNING = "dca1fbc"  # Last commit that installed the context warning.
COMMAND = 'python3 -I "$HOME/.claude/hooks/context_size_hook.py" 2>/dev/null || true'
KEY = "autoCompactWindow"
WINDOW = 250000
MINE = {"type": "command", "command": "echo mine"}


class Cli(Base):
    def setUp(self):
        super().setUp()
        self.upstream.mkdir()
        self.git("init", "-q", "-b", "main", cwd=self.upstream)
        self.data = self.home / ".config" / "claude-harness"
        self.link = self.claude / "hooks" / "context_size_hook.py"
        self.cache = self.data / "context-warnings.json"

    def clone_current(self):
        self.copy_current()
        self.commit("feat: current")
        self.git("clone", "-q", str(self.upstream), str(self.clone), cwd=self.root)

    def run_ok(self, *args, code=0):
        result = self.cli(*args)
        self.assertEqual(result.returncode, code, result.stdout[-3000:] + result.stderr[-3000:])
        self.assertEqual(result.stderr, "")
        return result.stdout

    def read(self):
        return json.loads(self.settings.read_text())

    def write(self, settings):
        self.claude.mkdir(exist_ok=True)
        self.settings.write_text(json.dumps(settings))

    def backups(self):
        return sorted(str(p) for p in self.home.rglob("*settings.json*") if p != self.settings)

    def lines(self, output, *words):
        return [line for line in output.splitlines() if all(word in line for word in words)]


class CompactWindowCliTest(Cli):
    def test_fresh_install_adds_the_window_and_no_prompt_hook(self):
        self.clone_current()
        self.run_ok("--yes")
        self.assertEqual(self.read()[KEY], WINDOW)
        self.assertNotIn("UserPromptSubmit", self.read()["hooks"])
        self.assertNotIn("context_size_hook", self.settings.read_text())
        self.assertFalse(os.path.lexists(self.link))
        self.assertEqual(self.lines(self.run_ok("status"), "contexto"), [])

    def test_dry_run_changes_nothing(self):
        self.clone_current()
        self.write({"theme": "dark"})
        before = snapshot(self.home)
        self.run_ok("--dry-run", "--yes")
        self.assertEqual(snapshot(self.home), before)

    def test_settings_are_written_once_with_one_backup(self):
        self.clone_current()
        self.write({"theme": "dark"})
        original = self.settings.read_bytes()
        self.run_ok("--yes")
        backups = self.backups()
        self.assertEqual(len(backups), 1, backups)
        with open(backups[0], "rb") as stream:
            self.assertEqual(stream.read(), original)
        written = self.settings.stat().st_mtime_ns
        self.run_ok("--yes")
        self.assertEqual(self.settings.stat().st_mtime_ns, written)
        self.assertEqual(self.backups(), backups)

    def test_any_other_value_of_the_user_is_kept_with_a_notice(self):
        self.clone_current()
        for value in (100000, 0, None, "250000"):
            with self.subTest(value=value):
                self.write({KEY: value})
                output = self.run_ok("--yes")
                self.assertEqual(self.read()[KEY], value)
                self.assertTrue(self.lines(output, "Aviso", KEY), output)
                self.assertTrue(self.lines(self.run_ok("status"), "aviso", KEY))
                self.run_ok("uninstall", "--yes")
                self.assertEqual(self.read(), {KEY: value})

    def test_status_reports_it_like_the_model(self):
        self.clone_current()
        self.run_ok("--yes")
        output = self.run_ok("status")
        model, = self.lines(output, "opusplan")[:1]
        window, = self.lines(output, KEY)
        self.assertEqual(window.split()[0], model.split()[0])

    def test_uninstall_keeps_a_value_changed_after_the_install(self):
        self.clone_current()
        self.run_ok("--yes")
        self.write({**self.read(), KEY: 300000})
        self.run_ok("uninstall", "--yes")
        self.assertEqual(self.read()[KEY], 300000)

    def test_a_file_of_the_user_with_the_old_hook_name_is_kept(self):
        self.clone_current()
        self.link.parent.mkdir(parents=True)
        self.link.write_text("mine")
        self.data.mkdir(parents=True)
        (self.data / "mine.json").write_text("mine")
        self.run_ok("--yes")
        self.assertEqual(self.link.read_text(), "mine")
        self.run_ok("uninstall", "--yes")
        self.assertEqual(self.link.read_text(), "mine")
        self.assertEqual((self.data / "mine.json").read_text(), "mine")


class UpdateFromTheWarningTest(Cli):
    """The old installer runs the update, as on a real computer."""

    def install_old(self):
        archive = subprocess.run(["git", "archive", WITH_WARNING], cwd=REPO, capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(self.upstream)
        self.commit("feat: with the warning")
        self.clone_and_install()
        self.assertIn(COMMAND, self.commands("UserPromptSubmit"))
        self.assertTrue(self.link.is_symlink())
        self.assertIn(str(self.link), self.state()["links"])
        self.assertNotIn(KEY, self.read())

    def state(self):
        return json.loads((self.data / "state.json").read_text())

    def commands(self, event):
        return [hook["command"] for group in self.read()["hooks"].get(event, []) for hook in group["hooks"]]

    def update(self):
        self.copy_current()
        changelog = (REPO / "CHANGELOG.md").read_bytes()
        (self.upstream / "CHANGELOG.md").write_bytes(changelog)
        target = self.commit("feat: current")
        output = self.run_ok("update", "--approve", target)
        self.assertEqual(self.head(self.clone), target)
        return output

    def assert_retired(self):
        self.assertNotIn("context_size_hook", self.settings.read_text())
        self.assertFalse(os.path.lexists(self.link))
        self.assertNotIn(str(self.link), self.state()["links"])
        self.assertFalse(self.cache.exists())
        self.assertNotIn([], self.read()["hooks"].values())
        self.assertEqual(self.read()[KEY], WINDOW)
        self.assertEqual(self.lines(self.run_ok("status"), "contexto"), [])
        self.assertEqual(self.git("status", "--porcelain", cwd=self.clone).stdout, "")

    def test_update_retires_the_warning(self):
        self.install_old()
        self.cache.write_text("{}")
        (self.data / "mine.json").write_text("mine")
        self.update()
        self.assert_retired()
        self.assertNotIn("UserPromptSubmit", self.read()["hooks"])
        self.assertEqual((self.data / "mine.json").read_text(), "mine")
        before = snapshot(self.home)
        self.run_ok("--yes")
        self.assertEqual(snapshot(self.home), before)
        self.run_ok("uninstall", "--yes")
        self.assertNotIn(KEY, self.read())

    def test_update_keeps_the_hooks_and_the_window_of_the_user(self):
        self.install_old()
        settings = self.read()
        ours, = settings["hooks"]["UserPromptSubmit"]
        ours["hooks"].append(MINE)  # In the same group as ours, and in another one.
        settings["hooks"]["UserPromptSubmit"].append({"hooks": [MINE]})
        self.write({**settings, KEY: 300000})
        output = self.update()
        self.assertTrue(self.lines(output, "Aviso", KEY), output)
        self.assertEqual(self.commands("UserPromptSubmit"), [MINE["command"]] * 2)
        self.assertEqual(self.read()[KEY], 300000)
        self.assertFalse(os.path.lexists(self.link))
        self.run_ok("uninstall", "--yes")
        self.assertEqual(self.commands("UserPromptSubmit"), [MINE["command"]] * 2)
        self.assertEqual(self.read()[KEY], 300000)

    def test_uninstall_of_the_new_code_removes_an_old_install(self):
        self.install_old()
        self.copy_current()
        self.commit("feat: current")
        self.git("pull", "-q", cwd=self.clone)  # Updated by hand, without installing.
        self.data.mkdir(parents=True, exist_ok=True)
        self.cache.write_text("{}")
        self.run_ok("uninstall", "--yes")
        self.assertNotIn("context_size_hook", self.settings.read_text())
        self.assertFalse(os.path.lexists(self.link))
        self.assertFalse(self.cache.exists())


if __name__ == "__main__":
    unittest.main()
