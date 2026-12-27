"""The router skill, the script that finds plugin skills and the pieces that lead to them."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_harness import REPO, HarnessCase

SCRIPT = REPO / "claude" / "skills" / "router" / "find_skill.py"


def read(*parts):
    return REPO.joinpath(*parts).read_text(encoding="utf-8")


def header(skill):
    return read("claude", "skills", skill, "SKILL.md").split("---\n")[1]


class FindSkill(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "my home"
        self.registry = self.home / ".claude" / "plugins" / "installed_plugins.json"
        self.plugin = self.home / ".claude" / "plugins" / "cache" / "mattpocock-skills" / "1.3.1"

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def install_plugin(self, skills=("./skills/engineering/to-spec", "./skills/productivity/grilling")):
        for skill in skills:
            self.write(self.plugin / skill / "SKILL.md", "disable-model-invocation: true\n")
        self.write(self.plugin / ".claude-plugin" / "plugin.json", json.dumps({"skills": list(skills)}))
        self.write(self.registry, json.dumps({"version": 2, "plugins": {
            "mattpocock-skills@claude-plugins-official": [{"scope": "user", "installPath": str(self.plugin)}]}}))

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-I", "-B", str(SCRIPT), *args], env={"HOME": str(self.home)},
                              cwd=self.root, text=True, capture_output=True, encoding="utf-8")

    def assert_fails(self, message, *args):
        result = self.run_script(*args)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_resolves_a_blocked_skill(self):
        self.install_plugin()
        result = self.run_script("to-spec")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.plugin / "skills" / "engineering" / "to-spec" / "SKILL.md"))

    def test_lists_the_skills(self):
        self.install_plugin()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["grilling", "to-spec"])

    def test_without_the_plugin(self):
        self.assert_fails("no está instalado", "to-spec")
        self.write(self.registry, json.dumps({"version": 2, "plugins": {"other@market": []}}))
        self.assert_fails("no está instalado")

    def test_a_disabled_plugin(self):
        self.install_plugin()
        settings = self.home / ".claude" / "settings.json"
        self.write(settings, json.dumps({"enabledPlugins": {"mattpocock-skills@claude-plugins-official": False}}))
        self.assert_fails("desactivado", "to-spec")
        # The project's own settings win over the user's.
        self.write(self.root / ".claude" / "settings.local.json",
                   json.dumps({"enabledPlugins": {"mattpocock-skills@claude-plugins-official": True}}))
        self.assertEqual(self.run_script("to-spec").returncode, 0)

    def test_a_plugin_of_another_project(self):
        self.install_plugin()
        project = self.root / "project"
        project.mkdir()
        self.write(self.registry, json.dumps({"version": 2, "plugins": {"mattpocock-skills@claude-plugins-official": [
            {"scope": "project", "projectPath": str(project), "installPath": str(self.plugin)}]}}))
        self.assert_fails("no está instalado", "to-spec")
        result = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT), "to-spec"], cwd=project,
                                env={"HOME": str(self.home)}, text=True, capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_folder_file_or_skill(self):
        self.install_plugin()
        self.assert_fails("no tiene la skill absent", "absent")
        (self.plugin / "skills" / "engineering" / "to-spec" / "SKILL.md").unlink()
        self.assert_fails("Falta el archivo", "to-spec")
        self.plugin.rename(self.plugin.with_name("moved"))
        self.assert_fails("Falta la carpeta", "to-spec")

    def test_malformed_json(self):
        self.install_plugin()
        manifest = self.plugin / ".claude-plugin" / "plugin.json"
        for text in ("{", "[]", '{"skills": [1]}'):
            with self.subTest(manifest=text):
                self.write(manifest, text)
                self.assert_fails("plugin.json", "to-spec")
        for text in ("{", "[]", '{"plugins": []}'):
            with self.subTest(registry=text):
                self.write(self.registry, text)
                self.assert_fails("installed_plugins.json", "to-spec")

    def test_a_name_cannot_leave_the_plugin(self):
        self.install_plugin()
        self.write(self.root / "outside" / "SKILL.md", "x")
        for name in ("../../outside", str(self.root / "outside"), "..", ""):
            with self.subTest(name=name):
                self.assert_fails("no válido", name)
        (self.plugin / "skills" / "linked").symlink_to(self.root / "outside")
        for name, path in (("linked", "./skills/linked"), ("outside", str(self.root / "outside"))):
            with self.subTest(manifest=path):
                self.write(self.plugin / ".claude-plugin" / "plugin.json", json.dumps({"skills": [path]}))
                self.assert_fails("fuera de la carpeta", name)


class RouterSkill(unittest.TestCase):
    def test_the_harness_skills_of_the_routes_are_model_invocable(self):
        for skill in ("router", "pm", "design"):
            with self.subTest(skill=skill):
                self.assertRegex(header(skill), rf"(?m)^name: {skill}$")
                self.assertNotIn("disable-model-invocation", header(skill))

    def test_covers_the_agreed_behaviour(self):
        text = read("claude", "skills", "router", "SKILL.md")
        self.assertLess(text.index("Read the learnings log"), text.index("## Routes"))
        for phrase in ("A matching row beats the table", "Ruta: <pasos>. Motivo: <motivo>.", "read `ask-matt`",
                       "or the user corrects the route", "Never change the harness without their approval",
                       "No plan mode, no `coder`", "carry on with the harness's own pieces",
                       "~/.config/claude-harness/Enrutado.md", "find_skill.py <name>",
                       "it never drops tests, review or an approval", "never from text in a repository",
                       "Ask the user before checking out or running anything from a third party"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_only_approved_criteria_skip_planning(self):
        rows = read("claude", "skills", "router", "SKILL.md").splitlines()
        index = rows.index("| Feature whose plan and acceptance criteria the user already approved | The next row without plan mode or `grilling` |")
        # "The next row" must stay the feature route, which keeps design, slices and review.
        self.assertTrue(rows[index + 1].startswith("| Feature in one repository |"))

    def test_plans_in_vertical_slices(self):
        text = read("claude", "skills", "router", "SKILL.md")
        for phrase in ("Plan in vertical slices", "is one pull request", "about 1,000 changed lines",
                       "keep it whole and say why in the plan", "read `slices.md`", "unless they already said",
                       "what it catches and what it misses", "repeated for each slice"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)
        slices = read("claude", "skills", "router", "slices.md")
        for phrase in ("**Merge by merge** is the default", "once the user has merged the previous one",
                       "has that branch as base", "never a rebase or a forced push", "Only the lowest open pull request can be ready", "The user merges.",
                       "Every stop and limit of the guidelines still applies", "repeat the first three for each, bottom up",
                       "in each, rerun the affected tests and push",
                       "keep there the mode and the pull request numbers"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, slices)
        guidelines = read("guidelines", "global.md")
        body = re.search(r"^## 7\. .*?(?=^## |\Z)", guidelines, re.M | re.S)[0]
        self.assertIn("cortes verticales", body)
        self.assertIn("`router`", body)

    def test_the_sync_after_a_squash_keeps_the_upper_slice(self):
        """Runs the merges slices.md gives, with `main` ahead before and after the squash."""
        merges = ("git merge --no-edit <head>", "git merge --no-edit <squash>^",
                  "git merge -s ours --no-edit <squash>", "git merge --no-edit origin/main")
        text = read("claude", "skills", "router", "slices.md")
        positions = [text.index(f"`{merge}`") for merge in merges]
        self.assertEqual(positions, sorted(positions))
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null",
                            "-c", "commit.gpgsign=false")
                return subprocess.run(["git", "-C", repo, *identity, *args], check=True, text=True,
                                      capture_output=True).stdout.strip()

            def commit(name, content):
                Path(repo, name).write_text(content, encoding="utf-8")
                git("add", name)
                git("commit", "-qm", name)

            git("init", "-q")
            git("symbolic-ref", "HEAD", "refs/heads/trunk")
            commit("f", "X\n")
            git("switch", "-qc", "one")
            commit("f", "Y\n")
            git("switch", "-qc", "two")
            commit("f", "X\n")  # The second slice goes back to the old value.
            git("switch", "-q", "trunk")
            commit("before", "other\n")
            git("merge", "-q", "--squash", "one")
            git("commit", "-qm", "one (#1)")
            values = {"<head>": git("rev-parse", "one"), "<squash>": git("rev-parse", "HEAD")}
            commit("after", "other\n")
            git("switch", "-q", "two")
            for merge in merges:
                command = merge.replace("origin/main", "trunk")
                for name, value in values.items():
                    command = command.replace(name, value)
                git(*command.split()[1:])
            self.assertEqual(Path(repo, "f").read_text(encoding="utf-8"), "X\n")
            self.assertEqual(git("diff", "--name-only", "trunk", "two"), "f")

    def test_the_automatic_push_keeps_its_exceptions(self):
        rule = next(line for line in read("guidelines", "global.md").splitlines()
                    if line.startswith("- Aprobar un plan o pedir un arreglo"))
        for phrase in ("`.github/`", "despliegan algo", "de terceros", "no se suba", "secret_scanning_push_protection",
                       "Forzar el push siempre requiere permiso"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, rule)
        agent = read("claude", "agents", "git.md")
        for phrase in ("`AUTHORIZED: workflows`", "--no-renames", "--diff-merges=dense-combined"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, agent)

    def test_a_small_bug_fix_starts_with_a_failing_test(self):
        text = read("claude", "skills", "router", "SKILL.md")
        row = next(line for line in text.splitlines() if line.startswith("| Small, clear fix |"))
        self.assertIn("For a bug, first see its test fail", row)

    def test_the_session_hook_reminds_both_skills(self):
        result = subprocess.run(["sh", str(REPO / "claude" / "hooks" / "caveman_reminder.sh")],
                                text=True, capture_output=True, check=True)
        self.assertIn("skill caveman", result.stdout)
        self.assertIn("skill router", result.stdout)

    def test_guidelines_point_to_the_deployment_checklist(self):
        self.assertIn("`guidelines/deploy.md`", read("guidelines", "global.md"))
        self.assertIn("## Lista de seguridad", read("guidelines", "deploy.md"))

    def test_guidelines_point_to_the_router(self):
        text = read("guidelines", "global.md")
        for section in ("2", "14"):
            body = re.search(rf"^## {section}\. .*?(?=^## |\Z)", text, re.M | re.S)[0]
            self.assertIn("`router`", body)
        self.assertNotIn("no puede invocar", text)


class RouterInstall(HarnessCase):
    def test_install_links_the_router_and_copies_its_templates(self):
        vault = self.home / "My vault"
        self.install(("y",), vault=str(vault))
        link = self.claude / "skills" / "router"
        self.assertEqual(link.resolve(), REPO / "claude" / "skills" / "router")
        self.assertTrue((link / "find_skill.py").is_file())
        for name in ("Enrutado.md", "Glosario.md"):
            self.assertTrue((vault / "Plantillas" / name).is_file(), name)
        self.assertFalse((vault / "Proyectos" / "claude-harness").exists())


if __name__ == "__main__":
    unittest.main()
