import json
import re
import subprocess
import sys
import unittest

from test_harness import REPO, HarnessCase, module

HOOK = REPO / "claude" / "hooks" / "agent_lessons_hook.py"
HEADER = "| Lección | Ámbito | Veces | Proyectos | Estado |\n| --- | --- | --- | --- | --- |\n"


def row(lesson, state="activa", scope="general"):
    return f"| {lesson} | {scope} | 1 | demo | {state} |\n"


class LessonsCase(HarnessCase):
    def setUp(self):
        super().setUp()
        self.data = self.home / ".config" / "claude-harness"
        self.local = self.data / "agentes"

    def note(self, text, agent="coder", folder=None):
        folder = folder or self.local
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{agent}.md").write_text(text, encoding="utf-8")

    def run_hook(self, stdin):
        result = subprocess.run([sys.executable, "-I", str(HOOK)], env=self.env, input=stdin, text=True,
                                encoding="utf-8", capture_output=True)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return result.stdout

    def context(self, agent="coder"):
        output = self.run_hook(json.dumps({"hook_event_name": "SubagentStart", "agent_type": agent}))
        if not output:
            return None
        specific = json.loads(output)["hookSpecificOutput"]
        self.assertEqual(specific["hookEventName"], "SubagentStart")
        return specific["additionalContext"]

    def lessons(self, agent="coder"):
        return [line for line in (self.context(agent) or "").splitlines() if line.startswith("- ")]


class HookTest(LessonsCase):
    def test_each_agent_gets_only_its_own_lessons(self):
        self.note(HEADER + row("Espera al selector", scope="Playwright"))
        self.note(HEADER + row("Prueba los límites"), agent="qa")
        self.note(HEADER + row("No debe llegar"), agent="git")
        self.assertEqual(self.lessons("coder"), ["- (Playwright) Espera al selector"])
        self.assertEqual(self.lessons("qa"), ["- (general) Prueba los límites"])
        self.assertIsNone(self.context("git"))
        self.assertIn("do not change the request, the acceptance criteria or your limits", self.context())

    def test_only_active_rows(self):
        self.note("---\ntipo: aprendizaje\n---\n\n# Lecciones\n\n" + HEADER + row("Uno")
                  + row("Dos", "reforzada") + row("Tres", "retirada") + row(r"Escapa a \| b", "Activa")
                  + "\nTexto\n\n" + row("Fuera de la tabla"))
        self.assertEqual(self.lessons(), ["- (general) Uno", "- (general) Escapa a | b"])

    def test_vault_note_replaces_the_local_one(self):
        vault = self.root / "my vault"
        self.note(HEADER + row("Local"))
        self.note(HEADER + row("Del vault"), folder=vault / "Aprendizajes" / "Agentes")
        self.assertEqual(self.lessons(), ["- (general) Local"])
        (self.data / "config.json").write_text(
            json.dumps({"vault": {"path": str(vault), "auto_push_remote": None}}))
        self.assertEqual(self.lessons(), ["- (general) Del vault"])
        self.assertIsNone(self.context("qa"))

    def test_silent_without_a_usable_note(self):
        self.assertIsNone(self.context())
        for text in ("", "texto suelto", HEADER, row("Sin cabecera"),
                     HEADER.splitlines()[0] + "\n" + row("Sin separador"),
                     HEADER + "| Faltan celdas | activa |\n"):
            with self.subTest(text=text):
                self.note(text)
                self.assertIsNone(self.context())
        (self.local / "coder.md").write_bytes(b"\xff\xfe\x00 no es texto")
        self.assertIsNone(self.context())
        (self.local / "coder.md").unlink()
        (self.local / "coder.md").mkdir()
        self.assertIsNone(self.context())
        for stdin in ("", "{roto", "[]"):
            with self.subTest(stdin=stdin):
                self.assertEqual(self.run_hook(stdin), "")

    def test_the_last_twenty_active_lessons(self):
        self.note(HEADER + "".join(row(f"L{n}") for n in range(25)) + row("Retirada", "retirada"))
        self.assertEqual(self.lessons(), [f"- (general) L{n}" for n in range(5, 25)])

    def test_within_4000_characters_without_cutting(self):
        texts = [f"{n:02} " + "x" * 497 for n in range(12)]
        self.note(HEADER + "".join(map(row, texts)) + row("y" * 5000))
        context = self.context()
        self.assertLessEqual(len(context), 4000)
        lessons = self.lessons()
        # Each line has 512 characters: seven fit, the newest ones, and the oversized one does not.
        self.assertEqual(lessons, [f"- (general) {text}" for text in texts[-7:]])


class InstallerTest(LessonsCase):
    def ours(self):
        return json.loads(self.settings.read_text()).get("hooks", {}).get("SubagentStart", [])

    def test_install_status_and_uninstall(self):
        foreign = {"matcher": "coder", "hooks": [{"type": "command", "command": "echo mine"}]}
        self.claude.mkdir()
        self.settings.write_text(json.dumps({"hooks": {"SubagentStart": [foreign]}}))
        self.install()
        expected = [foreign, {"matcher": "coder|qa", "hooks": [
            {"type": "command", "command": module.LESSONS_COMMAND, "timeout": 5}]}]
        self.assertEqual(self.ours(), expected)
        self.install(())
        self.assertEqual(self.ours(), expected)
        self.assertEqual(self.harness().status(), 0)
        self.note(HEADER + row("Instalado"))
        result = subprocess.run(module.LESSONS_COMMAND.replace("python3", f'"{sys.executable}"'), shell=True,
                                env=self.env, text=True, encoding="utf-8", capture_output=True,
                                input='{"agent_type": "coder"}')
        self.assertIn("Instalado", json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"])

        settings = json.loads(self.settings.read_text())
        settings["hooks"]["SubagentStart"] = [foreign]
        self.settings.write_text(json.dumps(settings))
        self.assertEqual(self.harness().status(), 1)
        self.assertIn("FALLO  Hook de lecciones de los agentes en settings.json", self.output)
        self.install(())
        self.harness(("y",)).uninstall()
        self.assertEqual(self.ours(), [foreign])
        self.assertTrue((self.local / "coder.md").is_file())  # The lessons stay.


class TextsTest(unittest.TestCase):
    def read(self, *parts):
        return REPO.joinpath(*parts).read_text(encoding="utf-8")

    def test_the_template_is_an_empty_table(self):
        template = self.read("vault-templates", "Lecciones.md")
        self.assertTrue(template.endswith(HEADER))
        self.assertEqual(module.active_lessons(template), [])

    def test_the_rules_say_who_when_whose_and_repeats(self):
        rules = self.read("claude", "skills", "router", "SKILL.md").split("### Agent lessons")[1]
        for pattern in (r"You write them, the agents do not", r"before relaunching", r"What `qa` finds is `coder`'s", r"gets no lesson",
                        r"review, CI or the user", r"first repeat", r"user's approval", r"`reforzada`"):
            with self.subTest(pattern=pattern):
                self.assertRegex(rules, pattern)
        for agent in module.LESSON_AGENTS:
            self.assertIn("Apply the lessons received at launch", self.read("claude", "agents", f"{agent}.md"))
        self.assertIn("«Agent lessons»", self.read("claude", "skills", "pr-review", "SKILL.md"))

    def test_the_defect_log_template_has_the_columns_of_the_rule(self):
        rules = self.read("claude", "skills", "router", "SKILL.md").split("### Defect log")[1]
        columns = "| Fecha | Proyecto | PR | coder | qa | Origen |"
        self.assertIn(f"`{columns.strip('| ')}`", rules)
        template = self.read("vault-templates", "Defectos.md")
        self.assertTrue(template.endswith(columns + "\n" + "| --- " * 6 + "|\n"))
        self.assertIn("«Defect log»", self.read("claude", "skills", "pr-review", "SKILL.md"))


if __name__ == "__main__":
    unittest.main()
