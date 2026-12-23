"""Acceptance tests of the periodic review reminder, through the real entry points."""
import datetime
import io
import json
import os
import subprocess
import sys
import tarfile
import unittest

from test_acceptance_updates import Base, entry
from test_harness import REPO

PREVIOUS = "2264d2a"  # main with the 1.14.0 code, before the reminder.
HOOK = "review_reminder_hook.py"


class ReminderFromPreviousVersionTest(Base):
    def setUp(self):
        super().setUp()
        self.vault = self.root / "my vault"
        self.project = self.vault / "Proyectos" / "claude-harness"

    def reminder(self):
        """The command registered in settings.json, run from an unrelated project."""
        other = self.root / "other project"
        other.mkdir(exist_ok=True)
        command = next(c for c in self.commands() if HOOK in c)
        command = command.replace("python3", f'"{sys.executable}"')
        result = subprocess.run(command, shell=True, cwd=other, env=self.env, text=True, encoding="utf-8",
                                capture_output=True, timeout=20,
                                input=json.dumps({"source": "startup", "cwd": str(other)}))
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return json.loads(result.stdout) if result.stdout else None

    def test_update_registers_the_reminder_and_uninstall_removes_it(self):
        self.upstream.mkdir()
        archive = subprocess.run(["git", "archive", PREVIOUS], cwd=REPO, capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(self.upstream)
        self.git("init", "-q", "-b", "main", cwd=self.upstream)
        self.commit("feat: 1.14.0")
        self.git("clone", "-q", str(self.upstream), str(self.clone), cwd=self.root)
        installed = self.cli("--yes", "--vault", str(self.vault))
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.assertNotIn(HOOK, self.settings.read_text())
        self.copy_current()
        (self.upstream / "CHANGELOG.md").write_text(
            "# Cambios\n\n" + entry("1.15.0", "reminder") + entry("1.14.0", "previous"), encoding="utf-8")
        self.commit("feat: 1.15.0")

        result = self.cli("update", answers=["a"])

        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(sum(HOOK in c for c in self.commands()), 1)
        self.assertTrue((self.claude / "hooks" / HOOK).is_symlink())
        self.assertEqual(self.cli("status").returncode, 0)

        self.project.mkdir(parents=True, exist_ok=True)
        old = datetime.date.today() - datetime.timedelta(days=30)
        (self.project / "Roadmap.md").write_bytes(f"# Roadmap\r\n\r\nÚltima revisión: {old}\r\n".encode("utf-8-sig"))
        self.assertIn("Días desde la última: 30; informes de sesión: 0.", self.reminder()["systemMessage"])
        self.assertIsNone(self.reminder())
        self.assertEqual((self.project / "Roadmap.md").read_text(encoding="utf-8-sig").count(str(old)), 1)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.clone).stdout, "")

        self.assertEqual(self.cli("uninstall", "--yes").returncode, 0)
        self.assertNotIn(HOOK, self.settings.read_text())
        self.assertFalse(os.path.lexists(self.claude / "hooks" / HOOK))

    # Criterion 3: whatever is wrong with the vault, the session starts in silence.
    def test_unreadable_or_vanished_vault_is_silent(self):
        data = self.home / ".config" / "claude-harness"
        data.mkdir(parents=True)

        def hook():
            result = subprocess.run([sys.executable, "-I", str(REPO / "claude" / "hooks" / HOOK)], env=self.env,
                                    text=True, capture_output=True, input='{"source": "startup"}', timeout=20)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

        hook()  # Nothing installed.
        for config in ("{broken", json.dumps({"vault": {"path": str(self.root / "gone")}})):
            (data / "config.json").write_text(config)
            hook()
        (data / "config.json").write_text(json.dumps({"vault": {"path": str(self.vault)}}))
        self.project.mkdir(parents=True)
        (self.project / "Roadmap.md").write_bytes(b"\xff\xfe\x00 not utf-8")
        hook()


if __name__ == "__main__":
    unittest.main()
