import json
import os
import subprocess
import sys
import time
import unittest

from test_harness import REPO, HarnessCase, module

HOOK = REPO / "claude" / "hooks" / "context_size_hook.py"


def message(tokens, **extra):
    usage = {"input_tokens": 2, "cache_creation_input_tokens": 1000,
             "cache_read_input_tokens": tokens - 1002, "output_tokens": 90000}
    return {"type": "assistant", "isSidechain": False, "message": {"usage": usage}, **extra}


class ContextCase(HarnessCase):
    def setUp(self):
        super().setUp()
        self.data = self.home / ".config" / "claude-harness"
        self.transcript = self.root / "my session.jsonl"

    def write(self, *entries):
        self.transcript.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")

    def warning(self, session="s1", path=None):
        event = {"session_id": session, "transcript_path": str(path or self.transcript)}
        output = module.prompt_submit(REPO, self.home, event)
        if output is None:
            return None
        specific = output["hookSpecificOutput"]
        self.assertEqual(specific["hookEventName"], "UserPromptSubmit")
        return specific["additionalContext"]

    def at(self, tokens, session="s1"):
        self.write(message(tokens))
        return self.warning(session)


class WarningTest(ContextCase):
    def test_one_warning_per_band(self):
        self.assertIsNone(self.at(199_999))
        self.assertIsNone(self.at(200_000))
        self.assertIn("200.000", self.at(200_001))
        self.assertIsNone(self.at(200_001))
        self.assertIsNone(self.at(250_000))
        self.assertIn("250.000", self.at(250_001))
        self.assertIsNone(self.at(299_999))
        self.assertIn("350.000", self.at(380_000))  # Several bands at once: one warning.

    def test_a_damaged_record_is_discarded(self):
        record = self.home / ".config" / "claude-harness" / "context-warnings.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        for content in ('[]', '{"s1": 3}', '{"old": {"band": 1}}', '{"s1": {"band": "x", "time": 1}}'):
            with self.subTest(content=content):
                record.write_text(content, encoding="utf-8")
                self.assertIsNotNone(self.at(210_000, "s1"))

    def test_a_compaction_rearms_the_warning(self):
        self.assertIsNotNone(self.at(210_000))
        self.write(message(210_000), {"type": "system", "subtype": "compact_boundary"})
        self.assertIsNone(self.warning())
        self.assertIsNotNone(self.at(220_000))

    def test_each_session_is_warned_and_again_after_shrinking(self):
        self.assertIsNotNone(self.at(210_000, "a"))
        self.assertIsNotNone(self.at(210_000, "b"))
        self.assertIsNone(self.at(210_000, "a"))
        self.assertIsNone(self.at(40_000, "a"))
        self.assertIsNotNone(self.at(210_000, "a"))

    def test_the_text_is_short_and_says_where_to_save(self):
        text = self.at(210_000)
        self.assertLessEqual(len(text.split()), 60)
        for part in ("GitHub Issues", "`/clear`", "retomar", "sin reiniciar"):
            self.assertIn(part, text)
        self.assertNotIn("ficha", text)
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "config.json").write_text(
            json.dumps({"vault": {"path": str(self.root / "vault"), "auto_push_remote": None}}))
        text = self.at(210_000, "with vault")
        self.assertLessEqual(len(text.split()), 60)
        self.assertIn("ficha", text)
        self.assertNotIn("GitHub Issues", text)

    def test_only_the_main_session_counts(self):
        self.write(message(50_000), message(900_000, isSidechain=True))
        self.assertIsNone(self.warning())
        # Entries without usage, made-up messages and broken lines are skipped.
        self.write(message(210_000), message(900_000, isSidechain=True),
                   {"type": "assistant", "message": {"usage": {"input_tokens": 0}}},
                   {"type": "user", "message": {"content": "x"}}, [1])
        with open(self.transcript, "a") as file:
            file.write('{"type": "assis')
        self.assertIsNotNone(self.warning())

    def test_nothing_before_a_compaction_counts(self):
        self.write(message(210_000), {"type": "system", "subtype": "compact_boundary"})
        self.assertIsNone(self.warning())

    def test_reads_the_end_of_a_huge_transcript(self):
        filler = {"type": "user", "message": {"content": "x" * 1_000_000}}
        self.write(message(900_000), *[filler] * 6, message(210_000), filler)
        self.assertIn("200.000", self.warning())

    def test_silent_without_a_usable_transcript(self):
        self.assertIsNone(self.warning())  # Missing.
        self.assertIsNone(self.warning(path=self.root))  # A folder.
        for content in (b"", b"\xff\xfe\x00\n", b"text\n", b'{"type": "assistant", "message": null}\n'):
            with self.subTest(content=content):
                self.transcript.write_bytes(content)
                self.assertIsNone(self.warning())
        self.write(message(210_000))
        if os.geteuid():
            self.transcript.chmod(0)
            self.assertIsNone(self.warning())
            self.transcript.chmod(0o600)
        self.assertIsNone(module.prompt_submit(REPO, self.home, {}))
        self.assertFalse((self.data / "context-warnings.json").exists())

    def test_old_and_broken_records_are_dropped(self):
        record = self.data / "context-warnings.json"
        self.data.mkdir(parents=True)
        record.write_text(json.dumps({"old": {"band": 1, "time": time.time() - module.CONTEXT_KEEP - 60},
                                      "recent": {"band": 1, "time": time.time()}}))
        self.at(210_000, "new")
        self.assertEqual(sorted(json.loads(record.read_text())), ["new", "recent"])
        record.write_text("{broken")
        self.assertIsNotNone(self.at(210_000))


class HookTest(ContextCase):
    def run_hook(self, stdin):
        result = subprocess.run([sys.executable, "-I", str(HOOK)], env=self.env, input=stdin, text=True,
                                encoding="utf-8", capture_output=True)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return result.stdout

    def test_warns_once_as_a_process(self):
        self.write(message(210_000))
        stdin = json.dumps({"session_id": "s1", "transcript_path": str(self.transcript)})
        self.assertIn("GitHub Issues", json.loads(self.run_hook(stdin))["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.run_hook(stdin), "")

    def test_silent_on_bad_input(self):
        for stdin in ("", "{broken", "[]", '{"session_id": "s1", "transcript_path": "/does/not/exist"}'):
            with self.subTest(stdin=stdin):
                self.assertEqual(self.run_hook(stdin), "")


class InstallerTest(ContextCase):
    def ours(self):
        return json.loads(self.settings.read_text()).get("hooks", {}).get("UserPromptSubmit", [])

    def test_install_status_and_uninstall(self):
        foreign = {"hooks": [{"type": "command", "command": "echo mine"}]}
        self.claude.mkdir()
        self.settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [foreign]}}))
        self.install()
        expected = [foreign, {"hooks": [{"type": "command", "command": module.CONTEXT_COMMAND, "timeout": 5}]}]
        self.assertEqual(self.ours(), expected)
        self.install(())
        self.assertEqual(self.ours(), expected)
        self.assertEqual(self.harness().status(), 0)
        self.assertTrue((self.claude / "hooks" / "context_size_hook.py").is_file())
        self.harness(("y",)).uninstall()
        self.assertEqual(self.ours(), [foreign])


class WordCapTest(unittest.TestCase):
    """What every session loads must not keep growing."""

    CAPS = {
        "guidelines/global.md": 2335,
        "guidelines/vault.md": 732,
        "claude/skills/router/SKILL.md": 1392,
        "claude/skills/router/agent-log.md": 810,
        "claude/skills/router/slices.md": 560,
        "claude/agents/coder.md": 760,
        "claude/agents/designer.md": 410,
        "claude/agents/git.md": 1590,
        "claude/agents/idea-critic.md": 230,
        "claude/agents/pr-reviewer.md": 990,
        "claude/agents/product-researcher.md": 200,
        "claude/agents/qa.md": 850,
        "claude/skills/browser-testing/SKILL.md": 1000,
        "claude/skills/code/SKILL.md": 160,
        "claude/skills/design/SKILL.md": 350,
        "claude/skills/git/SKILL.md": 210,
        "claude/skills/git/pull_request_template.md": 150,
        "claude/skills/mobile-first-design/SKILL.md": 240,
        "claude/skills/pm/SKILL.md": 570,
        "claude/skills/pr-review/SKILL.md": 980,
        "claude/skills/qa/SKILL.md": 170,
    }

    def test_every_skill_and_agent_has_a_cap(self):
        texts = [*REPO.glob("claude/skills/*/*.md"), *REPO.glob("claude/agents/*.md")]
        self.assertEqual({text.relative_to(REPO).as_posix() for text in texts} - set(self.CAPS), set())

    def test_the_texts_stay_within_their_cap(self):
        for name, cap in self.CAPS.items():
            with self.subTest(name=name):
                words = len((REPO / name).read_text(encoding="utf-8").split())
                self.assertLessEqual(words, cap, f"{name}: {words} words, cap {cap}. "
                                                 "Move what only some cases need to another file; do not compress "
                                                 "or reword other rules. Raising a cap needs the user's approval.")


if __name__ == "__main__":
    unittest.main()
