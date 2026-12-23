"""Acceptance tests of the router, written from its criteria."""
import getpass
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import unittest

from test_harness import REPO, HarnessCase

sys.path.insert(0, str(REPO / ".github" / "scripts"))
from check_changelog import check  # noqa: E402

PREVIOUS = "696ea95"  # main before the router.
TEMPLATES = ("Enrutado.md", "Glosario.md")


def show(path):
    return subprocess.run(["git", "show", f"{PREVIOUS}:{path}"], cwd=REPO, text=True, encoding="utf-8",
                          capture_output=True, check=True).stdout


# Criterion 1
class InstalledPieces(HarnessCase):
    def assert_router(self, repo):
        link = self.claude / "skills" / "router"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), (repo / "claude" / "skills" / "router").resolve())
        self.assertTrue((link / "SKILL.md").is_file())
        self.assertTrue((link / "find_skill.py").is_file())
        for skill in ("router", "pm", "design"):
            with self.subTest(skill=skill):
                header = (self.claude / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").split("---\n")[1]
                self.assertRegex(header, rf"(?m)^name: {skill}$")
                self.assertRegex(header, r"(?m)^description: \S")
                self.assertNotIn("disable-model-invocation", header)

    def assert_removed(self):
        link = self.claude / "skills" / "router"
        self.assertFalse(os.path.lexists(link))

    def test_clean_install_and_uninstall(self):
        self.install()
        self.assert_router(REPO)
        self.assertEqual(self.harness().status(), 0)
        self.harness(("y",)).uninstall()
        self.assert_removed()

    def test_installing_over_the_previous_version_adds_the_router(self):
        repo = self.root / "repo"
        repo.mkdir()
        archive = subprocess.run(["git", "archive", PREVIOUS], cwd=REPO, capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(repo)
        self.install(repo=repo)
        self.assert_removed()
        for folder in ("claude", "guidelines", "vault-templates", "installer"):
            shutil.rmtree(repo / folder)
            shutil.copytree(REPO / folder, repo / folder, ignore=shutil.ignore_patterns("__pycache__"))

        self.install((), repo=repo)

        self.assert_router(repo)
        self.assertEqual(self.harness(repo=repo).status(), 0)
        self.harness(("y",), repo=repo).uninstall()
        self.assert_removed()


# Criteria 2 and 3, run through what the installation leaves in the home.
class InstalledCommands(HarnessCase):
    def setUp(self):
        super().setUp()
        self.install()
        self.plugins = self.claude / "plugins"
        self.registry = self.plugins / "installed_plugins.json"
        self.plugin = self.plugins / "cache" / "claude-plugins-official" / "mattpocock-skills" / "1.3.1"
        self.manifest = self.plugin / ".claude-plugin" / "plugin.json"

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))

    def register(self, entries):
        self.write(self.registry, json.dumps({"version": 2,
                                              "plugins": {"mattpocock-skills@claude-plugins-official": entries}}))

    def install_plugin(self):
        paths = ["./skills/engineering/to-spec", "./skills/productivity/grilling"]
        self.write(self.plugin / paths[0] / "SKILL.md",
                   "---\nname: to-spec\ndisable-model-invocation: true\n---\n")
        self.write(self.plugin / paths[1] / "SKILL.md", "---\nname: grilling\n---\n")
        self.write(self.manifest, json.dumps({"name": "mattpocock-skills", "skills": paths}))
        self.register([{"scope": "user", "installPath": str(self.plugin), "version": "1.3.1"}])

    def find(self, *args):
        command = f'"{sys.executable}" -I -B ~/.claude/skills/router/find_skill.py {shlex.join(args)}'
        return subprocess.run(["sh", "-c", command], env=self.env, text=True, encoding="utf-8",
                              capture_output=True, cwd=self.root)

    def assert_clear_failure(self, *args):
        result = self.find(*args)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertRegex(result.stderr, r"(?i)plugin|skill|\bNo\b")
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)

    def test_prints_the_path_of_a_blocked_and_of_a_free_skill(self):
        self.install_plugin()
        for name, group in (("to-spec", "engineering"), ("grilling", "productivity")):
            with self.subTest(name=name):
                result = self.find(name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f"{self.plugin / 'skills' / group / name / 'SKILL.md'}\n")

    def test_without_argument_lists_the_skills(self):
        self.install_plugin()
        result = self.find()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(result.stdout.split()), ["grilling", "to-spec"])

    def test_no_registry(self):
        self.assert_clear_failure("to-spec")
        self.assert_clear_failure()

    def test_malformed_registry(self):
        self.install_plugin()
        key = "mattpocock-skills@claude-plugins-official"
        contents = [b"", b"{", b"\xff\xfe\x00", b"null", b"[]", b'"x"', b"{}", b"[" * 100000]
        contents += [json.dumps(value).encode() for value in (
            {"plugins": None}, {"plugins": []}, {"plugins": {}}, {"plugins": {key: None}},
            {"plugins": {key: {}}}, {"plugins": {key: []}}, {"plugins": {key: [None, "x"]}},
            {"plugins": {key: [{}]}}, {"plugins": {key: [{"installPath": 3}]}},
            {"plugins": {key: [{"installPath": ""}]}}, {"plugins": {key: [{"installPath": "relative"}]}},
            {"plugins": {key: [{"installPath": str(self.root / "gone")}]}},
            {"plugins": {key: [{"installPath": "/a\0b"}]}},
        )]
        for content in contents:
            with self.subTest(content=content[:80]):
                self.write(self.registry, content)
                self.assert_clear_failure("to-spec")

    def test_an_impossibly_long_install_path(self):
        self.register([{"scope": "user", "installPath": "/" + "a" * 300}])
        self.assert_clear_failure("to-spec")

    def test_the_registry_is_a_folder(self):
        self.registry.mkdir(parents=True)
        self.assert_clear_failure("to-spec")

    def test_a_plugin_folder_without_permission(self):
        locked = self.root / "locked"
        (locked / "plugin").mkdir(parents=True)
        self.register([{"scope": "user", "installPath": str(locked / "plugin")}])
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        self.assert_clear_failure("to-spec")

    def test_unknown_skill(self):
        self.install_plugin()
        self.assert_clear_failure("nope")

    def test_names_that_try_to_escape(self):
        self.install_plugin()
        self.write(self.plugin.parent / "SKILL.md", "outside")
        self.write(self.root / "SKILL.md", "outside")
        for name in ("..", ".", "../..", "../../../../..", "to-spec/../../..", "/etc/passwd",
                     str(self.root), "a\\..\\b", "to-spec/", "%2e%2e", "-x", ""):
            with self.subTest(name=name):
                self.assert_clear_failure(name)

    # Criterion 3
    def test_the_installed_session_start_hook_asks_for_caveman_and_router(self):
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        commands = [hook["command"] for group in settings["hooks"]["SessionStart"] for hook in group["hooks"]
                    if "caveman_reminder" in hook["command"]]
        self.assertEqual(len(commands), 1)
        result = subprocess.run(["sh", "-c", commands[0]], env=self.env, text=True, encoding="utf-8",
                                capture_output=True, input="{}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"invoca la skill caveman")
        self.assertRegex(result.stdout, r"invoca la skill router")


# Criteria 4 and 5
class Texts(unittest.TestCase):
    def setUp(self):
        self.router = (REPO / "claude" / "skills" / "router" / "SKILL.md").read_text(encoding="utf-8")
        self.guidelines = (REPO / "guidelines" / "global.md").read_text(encoding="utf-8")

    def test_the_router_states_each_required_behaviour(self):
        for label, pattern in (
                ("log first", r"1\. \*\*Read the learnings log\*\*"),
                ("route table", r"(?m)^\| Situation \| Route \|$"),
                ("announcement", r"(?i)announce\*\* it in one line"),
                ("ask-matt before asking", r"(?i)in doubt, read `ask-matt`; still in doubt, ask"),
                ("learning on correction", r"(?i)record the learning\*\*.*corrects the route"),
                ("without vault", r"~/\.config/claude-harness/Enrutado\.md`? without a vault"),
                ("approval", r"Never change the harness without their approval"),
                ("small fix", r"(?m)^\| Small, clear fix \|.*No plan mode, no `coder`"),
                ("no plugin", r"(?i)script fails, tell the user what it says, and carry on")):
            with self.subTest(rule=label):
                self.assertRegex(self.router, pattern)

    def test_the_rules_of_sections_2_and_14_survive(self):
        text = self.guidelines + self.router
        for label, pattern in (
                ("plan and grilling first", r"proyecto nuevo, una funcionalidad nueva o una decisión de arquitectura: "
                                            r"modo plan y `grilling`"),
                ("small fixes", r"arreglos pequeños, directamente"),
                ("acceptance criteria", r"verifiable acceptance criteria"),
                ("confirm before building", r"No construir hasta que el usuario confirme"),
                ("grill-me shortcut", r"/grill-me"),
                ("pm flow", r"`pm` researches and scores → the user chooses → the critic reviews only those → "
                            r"the user approves"),
                ("user idea", r"skips `pm`: `grilling` \(`idea-critic` only if asked\).*`Ideas\.md` as `aprobada`"),
                ("chain", r"`grilling` → `designer` if needed → `coder` → `qa` → `designer` compares once → "
                          r"pull request"),
                ("stops", r"\(idea, plan, mockup, push or pull request\).*permissions and limits"),
                ("current step", r"current step in `Ideas\.md`"),
                ("designer scope", r"`designer` only for new screens or flows.*`DESIGN\.md`"),
                ("design shortcut", r"`/design`"),
                ("DESIGN.md to coder", r"interface change, the `coder` prompt names `DESIGN\.md`"),
                ("mockup path", r"approved mockup, `coder` and `qa` get its path"),
                ("read the skills first", r"Invoke `design` before delegating to it.*`pm` before recording"),
                ("built", r"merged it becomes `construida`")):
            with self.subTest(rule=label):
                self.assertRegex(text, pattern)

    def test_the_guidelines_did_not_grow(self):
        # Same count as `wc -w`.
        self.assertLessEqual(len(self.guidelines.encode("utf-8").split()), 2044)


# Criterion 6
class VaultTemplates(HarnessCase):
    def test_new_templates_are_added_and_existing_notes_kept(self):
        vault = self.home / "My vault"
        notes = [vault / "Plantillas" / name for name in ("Ficha.md", "Enrutado.md", "Glosario.md")]
        notes += [vault / "Aprendizajes" / "Enrutado.md", vault / "Proyectos" / "x" / "Glosario.md"]
        for note in notes:
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text("mine")
        self.install((), vault=str(vault))
        self.install(())
        for note in notes:
            with self.subTest(note=str(note.relative_to(vault))):
                self.assertEqual(note.read_text(), "mine")

    def test_a_vault_of_the_previous_version_receives_them(self):
        vault = self.home / "My vault"
        (vault / "Plantillas").mkdir(parents=True)
        (vault / "Plantillas" / "Ficha.md").write_text("mine")
        self.install((), vault=str(vault))
        for name in TEMPLATES:
            with self.subTest(template=name):
                self.assertEqual((vault / "Plantillas" / name).read_bytes(),
                                 (REPO / "vault-templates" / name).read_bytes())


# Criterion 7
class Repository(unittest.TestCase):
    def test_the_changelog_passes_the_check_with_version_1_12_0(self):
        head = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(re.search(r"^## (\S+)", head, re.M)[1], "1.12.0")
        self.assertEqual(check("feat: add router", show("CHANGELOG.md"), head), [])

    def test_the_changed_files_name_no_local_user_or_path(self):
        def git(*args):
            return subprocess.run(["git", *args], cwd=REPO, text=True, encoding="utf-8",
                                  capture_output=True, check=True).stdout

        added = [line for line in git("diff", PREVIOUS).splitlines() if line.startswith("+")]
        for name in git("ls-files", "--others", "--exclude-standard").splitlines():
            added += (REPO / name).read_text(encoding="utf-8").splitlines()
        text = "\n".join(added)
        user = getpass.getuser()
        if user not in ("root", "runner"):  # Generic accounts, also ordinary words.
            self.assertIsNone(re.search(re.escape(user), text, re.I), "the local user name appears")
        self.assertIsNone(re.search(r"/(?:Users|home)/\w|git@[\w.-]+:", text))


if __name__ == "__main__":
    unittest.main()
