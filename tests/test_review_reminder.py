import datetime
import json
import subprocess
import sys
import unittest

from test_harness import REPO, HarnessCase, module

TODAY = datetime.date.today()


class ReviewReminderTest(HarnessCase):
    def setUp(self):
        super().setUp()
        self.vault = self.root / "my vault"
        self.project = self.vault / "Proyectos" / "claude-harness"
        self.project.mkdir(parents=True)
        self.data = self.home / ".config" / "claude-harness"
        self.data.mkdir(parents=True)
        (self.data / "config.json").write_text(
            json.dumps({"vault": {"path": str(self.vault), "auto_push_remote": None}}))

    def ago(self, days):
        return (TODAY - datetime.timedelta(days=days)).isoformat()

    def reviewed(self, days):
        (self.project / "Roadmap.md").write_text(
            f"# Roadmap\n\nÚltima revisión: {self.ago(days)}\n", encoding="utf-8")

    def reports(self, count, days=0):
        folder = self.project / "Informes" / self.ago(days)
        folder.mkdir(parents=True, exist_ok=True)
        for number in range(count):
            (folder / f"{number:04}-x.md").write_text("x")

    def notice(self, source="startup"):
        return module.review_start(REPO, self.home, {"source": source})

    def test_nothing_under_both_limits(self):
        self.reviewed(13)
        self.reports(9)
        self.reports(5, days=14)  # Before the last review.
        self.reports(5, days=13)  # The day of the review does not count.
        (self.project / "Informes" / "notes").mkdir()
        (self.project / "Informes" / "notes" / "a.md").write_text("x")
        (self.project / "Informes" / self.ago(0) / "a.txt").write_text("x")
        self.assertIsNone(self.notice())
        self.assertFalse((self.data / "review-reminder").exists())

    def test_due_after_fourteen_days(self):
        self.reviewed(14)
        self.reports(2, days=13)
        notice = self.notice()
        self.assertIn("Días desde la última: 14; informes de sesión: 2.", notice["systemMessage"])
        output = notice["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "SessionStart")
        for text in ("una sola línea", "No empieces la revisión", "Última revisión:"):
            self.assertIn(text, output["additionalContext"])

    def test_due_with_ten_reports(self):
        self.reviewed(3)
        self.reports(6, days=2)
        self.reports(4)
        self.assertIn("Días desde la última: 3; informes de sesión: 10.", self.notice()["systemMessage"])

    def test_once_a_day_and_only_at_start_or_resume(self):
        self.reviewed(20)
        for source in ("clear", "compact"):
            self.assertIsNone(self.notice(source))
        self.assertIsNotNone(self.notice("resume"))
        self.assertIsNone(self.notice())
        (self.data / "review-reminder").write_text(self.ago(1))
        self.assertIsNotNone(self.notice())

    def test_nothing_without_vault_roadmap_or_line(self):
        self.assertIsNone(self.notice())  # No roadmap.
        (self.project / "Roadmap.md").write_text("# Roadmap\n", encoding="utf-8")
        self.assertIsNone(self.notice())
        self.reviewed(20)
        (self.data / "config.json").write_text('{"vault": null}')
        self.assertIsNone(self.notice())
        (self.data / "config.json").unlink()
        self.assertIsNone(self.notice())

    def test_installed_hook(self):
        self.install(vault=str(self.vault))
        settings = json.loads(self.settings.read_text())
        commands = [h["command"] for g in settings["hooks"]["SessionStart"] for h in g["hooks"]]
        self.assertEqual(commands.count(module.REVIEW_COMMAND), 1)
        self.assertEqual(self.harness().status(), 0)

        def run():
            result = subprocess.run(module.REVIEW_COMMAND.replace("python3", f'"{sys.executable}"'),
                                    shell=True, env=self.env, text=True, encoding="utf-8",
                                    capture_output=True, input='{"source": "startup"}')
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            return result.stdout

        (self.project / "Roadmap.md").write_text("Última revisión: 2026-99-99\n", encoding="utf-8")
        self.assertEqual(run(), "")  # An impossible date is silent too.
        self.reviewed(20)
        self.assertIn("revisión periódica", json.loads(run())["systemMessage"])
        self.harness(("y",)).uninstall()
        self.assertNotIn("review_reminder_hook", self.settings.read_text())


if __name__ == "__main__":
    unittest.main()
