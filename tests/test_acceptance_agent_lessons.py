"""Acceptance tests of the per-user lessons that `coder` and `qa` receive at launch."""

import json
import os
import subprocess
import sys
import unittest

from test_harness import REPO, HarnessCase, snapshot

HOOK = REPO / "claude" / "hooks" / "agent_lessons_hook.py"
HEADER = "| Lección | Ámbito | Veces | Proyectos | Estado |"
TEMPLATE_HEADER = "| Lección | Ámbito | Veces | Proyectos | Desde | Repetida | Estado |"
SEPARATOR = "| --- | --- | --- | --- | --- |"


def row(lesson, state="activa"):
    return f"| {lesson} | general | 1 | demo | {state} |"


def table(*rows):
    return "\n".join((HEADER, SEPARATOR) + rows) + "\n"


class Case(HarnessCase):
    def setUp(self):
        super().setUp()
        self.data = self.home / ".config" / "claude-harness"
        self.vault = self.root / "my vault"
        self.local = self.data / "agentes"
        self.shared = self.vault / "Aprendizajes" / "Agentes"

    def note(self, text, agent="coder", folder=None):
        folder = folder or self.local
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{agent}.md"
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
        return path

    def config(self, text):
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "config.json").write_text(text, encoding="utf-8")

    def use_vault(self):
        self.config(json.dumps({"vault": {"path": str(self.vault), "auto_push_remote": None}}))

    def hook(self, payload, env=None, command=None):
        result = subprocess.run(
            command or [sys.executable, str(HOOK)], shell=bool(command), env={**self.env, **(env or {})},
            input=payload.encode("utf-8"), capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr.decode()), (0, ""))
        return result.stdout.decode("utf-8")

    def context(self, agent="coder", **options):
        output = self.hook(json.dumps({"hook_event_name": "SubagentStart", "agent_type": agent}), **options)
        if not output.strip():
            return ""
        specific = json.loads(output)["hookSpecificOutput"]
        self.assertEqual(specific["hookEventName"], "SubagentStart")
        return specific["additionalContext"]

    def assert_lessons(self, text, loaded, absent=()):
        context = self.context()
        lines = context.splitlines()
        for lesson in loaded:
            self.assertTrue(any(line.endswith(lesson) for line in lines), f"{lesson!r} not in {context!r} ({text!r})")
        for lesson in absent:
            self.assertNotIn(lesson, context)
        self.assertEqual(len([line for line in lines if line.startswith("- ")]), len(loaded), context)


class LoadingTest(Case):
    def test_each_agent_only_its_own_and_others_nothing(self):
        self.note(table(row("Lesson for coder")))
        self.note(table(row("Lesson for qa")), agent="qa")
        for agent in ("git", "designer"):
            self.note(table(row("Lesson for " + agent)), agent=agent)
        self.assertIn("Lesson for coder", self.context("coder"))
        self.assertNotIn("Lesson for qa", self.context("coder"))
        self.assertIn("Lesson for qa", self.context("qa"))
        self.assertNotIn("Lesson for coder", self.context("qa"))
        for agent in ("git", "designer", "pr-reviewer", "general-purpose", "Explore", "coder2", "../agentes/coder", ""):
            with self.subTest(agent=agent):
                self.assertEqual(self.context(agent), "")

    def test_reinforced_and_retired_are_not_loaded(self):
        text = table(row("Keep"), row("Covered", "reforzada"), row("Gone", "retirada"),
                     row("Unknown state", "inactiva"), row("No state", ""))
        self.note(text)
        self.assert_lessons(text, ["Keep"], ["Covered", "Gone", "Unknown state", "No state"])

    def test_vault_or_local(self):
        self.note(table(row("Local lesson")))
        self.note(table(row("Vault lesson")), folder=self.shared)
        for config in (None, '{"vault": null}', "{}"):
            with self.subTest(config=config):
                if config:
                    self.config(config)
                self.assertIn("Local lesson", self.context())
                self.assertNotIn("Vault lesson", self.context())
        self.use_vault()
        self.assertIn("Vault lesson", self.context())
        self.assertNotIn("Local lesson", self.context())
        (self.shared / "coder.md").unlink()
        self.assertEqual(self.context(), "", "with a vault, the local note is not read")


class SilenceTest(Case):
    def test_missing_empty_or_malformed_note(self):
        self.assertEqual(self.context(), "")
        for text in ("", "\n\n", "just text", "|", "||||", HEADER, table(), SEPARATOR + "\n" + row("x"),
                     table("| one cell |"), table("|"), table(row("")), "a | b\n--- | ---\n1 | activa\n"):
            with self.subTest(text=text):
                self.note(text)
                self.assertEqual(self.context(), "")

    def test_unreadable_note(self):
        path = self.note(table(row("Secret")))
        path.chmod(0)
        self.assertEqual(self.context(), "")
        path.chmod(0o600)
        self.note(b"\xff\xfe\x00\x81 binary")
        self.assertEqual(self.context(), "")
        path.unlink()
        path.mkdir()
        self.assertEqual(self.context(), "")
        path.rmdir()
        path.symlink_to(self.root / "nowhere")
        self.assertEqual(self.context(), "")

    def test_broken_configuration_or_input(self):
        self.note(table(row("Local lesson")))
        for config in ("", "{broken", "[]", "null", '"text"', '{"vault": "text"}', '{"vault": []}',
                       '{"vault": {}}', '{"vault": {"path": 5}}', '{"vault": {"path": null}}'):
            with self.subTest(config=config):
                self.config(config)
                self.context()  # Only the exit code and stderr matter here.
        for payload in ("", "{broken", "[]", "null", '"coder"', "{}", '{"agent_type": null}',
                        '{"agent_type": 3}', '{"agent_type": ["coder"]}', '{"agent_type": {"a": 1}}'):
            with self.subTest(payload=payload):
                self.assertEqual(self.hook(payload), "")

    def test_non_utf8_locale(self):
        self.note(table(row("Añade la validación — «límites»")))
        for locale in ("C", "POSIX", "en_US.ISO8859-1"):
            with self.subTest(locale=locale):
                self.assertIn("Añade la validación — «límites»",
                              self.context(env={"LANG": locale, "LC_ALL": locale}))


class LimitsTest(Case):
    def loaded(self, texts):
        self.note(table(*map(row, texts)))
        context = self.context()
        self.assertLessEqual(len(context), 4000)
        lines = [line for line in context.splitlines() if line.startswith("- ")]
        for line in lines:
            self.assertEqual(len([text for text in texts if line.endswith(" " + text)]), 1, f"cut: {line!r}")
        return lines

    def test_twenty_at_most(self):
        for count, expected in ((1, 1), (19, 19), (20, 20), (21, 20), (200, 20)):
            with self.subTest(count=count):
                self.assertEqual(len(self.loaded([f"lesson {n:03}." for n in range(count)])), expected)

    def test_4000_characters_at_every_length_around_the_limit(self):
        # Twenty lessons of each size sweep the total across the limit one step at a time.
        for size in (*range(150, 205), 399, 1000, 3800, 3999, 4000, 5000):
            with self.subTest(size=size):
                self.loaded([f"{n:02}" + "é" * (size - 3) + "." for n in range(20)])

    def test_an_oversized_lesson_does_not_hide_the_others(self):
        for texts in (["short.", "y" * 6000 + "."], ["y" * 6000 + ".", "short."]):
            with self.subTest(first=texts[0][:6]):
                self.assertEqual(len(self.loaded(texts)), 1)


class HandEditedTest(Case):
    def check(self, text, loaded, absent=()):
        self.note(text)
        self.assert_lessons(text, loaded, absent)

    def test_aligned_columns_and_extra_spaces(self):
        self.check("|   Lección            |  Ámbito   | Veces |  Proyectos |   Estado    |\n"
                   "| -------------------- | --------- | ----- | ---------- | ----------- |\n"
                   "|  Wait for the list    |  general  |     1 |  demo      |   activa    |\n"
                   "|  Old one              |  general  |     1 |  demo      |   retirada  |\n",
                   ["Wait for the list"], ["Old one"])

    def test_alignment_colons(self):
        for separator in ("|:---|:---:|---:|:--|--|", "| :-- | :-: | --: | - | :------ |"):
            with self.subTest(separator=separator):
                self.check(f"{HEADER}\n{separator}\n{row('Aligned')}\n", ["Aligned"])

    def test_crlf_bom_and_trailing_blanks(self):
        text = table(row("First"), row("Second"))
        for name, data in (("crlf", text.replace("\n", "\r\n")), ("bom", "\ufeff" + text),
                           ("bom+crlf", "\ufeff" + text.replace("\n", "\r\n")),
                           ("trailing", text.replace("\n", "  \t\n")),
                           ("no final newline", text.rstrip("\n"))):
            with self.subTest(name=name):
                self.check(data, ["First", "Second"])

    def test_escaped_pipes_and_wiki_links(self):
        self.check(table(row(r"Run `a \| b` first"), row(r"Read [[Notes\|the notes]] first")),
                   ["Run `a | b` first", "Read [[Notes|the notes]] first"])

    def test_unescaped_pipe_never_loads_a_mangled_lesson(self):
        # Invalid in a Markdown table: the row may be skipped, but never loaded cut.
        self.note(table(row("Read [[Notes|the notes]] first"), row("Good one")))
        context = self.context()
        self.assertIn("Good one", context)
        if "Read [[" in context:
            self.assertIn("Read [[Notes|the notes]] first", context)

    def test_state_written_by_hand(self):
        self.check(table(row("Capital", "Activa"), row("Upper", "ACTIVA")), ["Capital", "Upper"])

    def test_text_and_other_tables_around(self):
        before = "---\ntipo: aprendizaje\n---\n\n# Lecciones\n\n| Estado | Significado |\n| --- | --- |\n| activa | se carga |\n\n"
        after = "\n## Notas\n\nTexto libre.\n\n| Otra | tabla |\n| --- | --- |\n| Not a lesson | activa |\n"
        self.check(before + table(row("Real")) + after, ["Real"], ["Not a lesson", "se carga"])

    def test_rows_without_the_closing_pipe(self):
        self.check(table("| Open row | general | 1 | demo | activa"), ["Open row"])


class InstallerTest(Case):
    foreign = {"hooks": [{"type": "command", "command": "echo mine"}]}
    matched = {"matcher": "coder|qa", "hooks": [{"type": "command", "command": "echo mine too"}]}

    def entries(self):
        return json.loads(self.settings.read_text()).get("hooks", {}).get("SubagentStart", [])

    def ours(self):
        return [hook["command"] for entry in self.entries() for hook in entry["hooks"]
                if "agent_lessons" in hook["command"]]

    def test_lifecycle_keeps_the_hooks_of_others(self):
        self.claude.mkdir()
        before = {"SubagentStart": [self.foreign, self.matched], "Stop": [self.foreign]}
        self.settings.write_text(json.dumps({"hooks": before}))
        self.install()
        self.assertEqual(len(self.ours()), 1)
        self.assertEqual(self.entries()[:2], before["SubagentStart"])
        self.assertEqual(self.harness().status(), 0)
        installed = snapshot(self.home)
        self.install(())
        self.assertEqual(snapshot(self.home), installed)

        self.note(table(row("Through the installed command")))
        self.assertIn("Through the installed command", self.context(command=self.ours()[0]))

        self.harness(("y",)).uninstall()
        hooks = json.loads(self.settings.read_text())["hooks"]
        self.assertEqual(hooks, before)
        self.assertTrue((self.local / "coder.md").is_file())

    def test_a_hook_added_by_hand_to_our_entry_survives(self):
        self.install()
        settings = json.loads(self.settings.read_text())
        settings["hooks"]["SubagentStart"][0]["hooks"].append(self.foreign["hooks"][0])
        self.settings.write_text(json.dumps(settings))
        self.install(())
        self.assertEqual(len(self.ours()), 1)
        self.harness(("y",)).uninstall()
        left = [hook["command"] for entry in self.entries() for hook in entry["hooks"]]
        self.assertEqual(left, ["echo mine"])

    def test_status_reports_a_missing_hook_and_reinstall_restores_it(self):
        self.install()
        settings = json.loads(self.settings.read_text())
        del settings["hooks"]["SubagentStart"]
        self.settings.write_text(json.dumps(settings))
        self.assertEqual(self.harness().status(), 1)
        self.install(())
        self.assertEqual(len(self.ours()), 1)
        self.assertEqual(self.harness().status(), 0)

    def test_the_vault_gets_an_empty_template_and_no_lessons(self):
        self.vault.mkdir()
        self.install(vault=str(self.vault))
        template = self.vault / "Plantillas" / "Lecciones.md"
        self.assertTrue(template.is_file(), "the rules start a missing note from this template")
        self.assertFalse(list(self.shared.glob("*.md")))
        self.assertEqual(self.context(), "")
        self.note(template.read_text(encoding="utf-8"), folder=self.shared)
        self.assertEqual(self.context(), "")
        self.note(template.read_text(encoding="utf-8").rstrip("\n") + "\n| Added | general | 1 | demo | 2026-01-02 | — | activa |\n",
                  folder=self.shared)
        self.assertIn("Added", self.context())


class RepositoryTest(unittest.TestCase):
    def test_no_lessons_in_the_repository(self):
        files = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=REPO,
                               capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual([name for name in files
                          if "Aprendizajes/Agentes" in name or name.startswith("agentes/")], [])
        template = (REPO / "vault-templates" / "Lecciones.md").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(template[-2], TEMPLATE_HEADER)
        self.assertRegex(template[-1], r"^\|[\s:|-]+\|$")


if __name__ == "__main__":
    unittest.main()
