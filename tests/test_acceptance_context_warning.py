"""Acceptance tests of the context size warning, run as Claude Code runs the installed hook."""
import json
import os
import subprocess
import unittest

from test_harness import REPO, HarnessCase

KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def entry(sidechain=False, **usage):
    return {"type": "assistant", "isSidechain": sidechain, "message": {"usage": usage}}


class ContextWarningAcceptanceTest(HarnessCase):
    def setUp(self):
        super().setUp()
        self.install()
        self.transcript = self.root / "session.jsonl"

    def write(self, *entries):
        self.transcript.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")

    def submit(self, session="s1"):
        """Run the command registered in settings.json and return the warning, or None."""
        groups = json.loads(self.settings.read_text())["hooks"]["UserPromptSubmit"]
        [command] = [h["command"] for g in groups for h in g["hooks"] if "context_size_hook" in h["command"]]
        stdin = json.dumps({"session_id": session, "transcript_path": str(self.transcript),
                            "hook_event_name": "UserPromptSubmit", "prompt": "continue"})
        # Without "|| true", so that a failure of the script is seen.
        result = subprocess.run(["sh", "-c", command.split(" 2>/dev/null")[0]], env=self.env, input=stdin,
                                text=True, encoding="utf-8", capture_output=True)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        if not result.stdout:
            return None
        return json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_each_input_field_counts_at_the_limit(self):
        for number, key in enumerate(KEYS):
            with self.subTest(key=key):
                usage = dict.fromkeys(KEYS, 1)
                usage[key] = 199_999 - 2
                self.write(entry(**usage, output_tokens=500_000))
                self.assertIsNone(self.submit(f"s{number}"))
                usage[key] += 2
                self.write(entry(**usage))
                self.assertIn("200.000", self.submit(f"s{number}"))
                self.assertIsNone(self.submit(f"s{number}"))

    def test_no_repeat_up_to_250000_while_growing(self):
        for tokens, warns in ((200_001, True), (220_000, False), (250_000, False), (250_001, True),
                              (250_002, False)):
            with self.subTest(tokens=tokens):
                self.write(entry(input_tokens=tokens))
                self.assertEqual(self.submit() is not None, warns)

    def test_subagent_usage_does_not_count(self):
        self.write(entry(input_tokens=1000), entry(True, input_tokens=900_000))
        folder = self.root / "session" / "subagents"
        folder.mkdir(parents=True)
        (folder / "agent-a1.jsonl").write_text(json.dumps(entry(True, input_tokens=900_000)) + "\n")
        self.assertIsNone(self.submit())

    def test_missing_empty_and_unreadable_transcripts_are_silent(self):
        self.assertIsNone(self.submit())
        self.transcript.write_bytes(b"")
        self.assertIsNone(self.submit())
        self.write(entry(input_tokens=300_000))
        if os.geteuid():
            self.transcript.chmod(0)
            self.addCleanup(self.transcript.chmod, 0o600)
            self.assertIsNone(self.submit())

    def test_without_a_vault_it_points_to_github_issues(self):
        self.write(entry(input_tokens=200_001))
        self.assertIn("GitHub Issues", self.submit())

    def test_installing_twice_registers_once_and_uninstall_removes_it(self):
        self.install(())
        self.assertEqual(self.settings.read_text().count("context_size_hook.py"), 1)
        self.harness(("y",)).uninstall()
        left = self.settings.read_text() if self.settings.exists() else ""
        self.assertNotIn("context_size_hook", left)
        self.assertFalse((self.claude / "hooks" / "context_size_hook.py").exists())


if __name__ == "__main__":
    unittest.main()
