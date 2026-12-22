"""Acceptance tests of the product and design agents and skills."""
import io
import json
import re
import shutil
import subprocess
import tarfile
import unittest

from test_acceptance_updates import Base
from test_harness import REPO, HarnessCase

PREVIOUS = "b53315d"  # main with the 1.9.0 code, before this feature.
AGENTS = ("product-researcher", "idea-critic", "designer")
SKILLS = ("pm", "design", "mobile-first-design")
THIRD_PARTY = ("frontend-design", "web-design-guidelines", "review-animations")


def pieces(claude, repo):
    """Installed path of each new piece, and what it must link to."""
    result = {claude / "agents" / f"{n}.md": repo / "claude" / "agents" / f"{n}.md" for n in AGENTS}
    result.update({claude / "skills" / n: repo / "claude" / "skills" / n for n in SKILLS})
    result.update({claude / "skills" / n: repo / "third_party" / "skills" / n for n in THIRD_PARTY})
    return result


class Checks:
    def assert_installed(self, repo):
        for link, source in pieces(self.claude, repo).items():
            with self.subTest(piece=link.name):
                self.assertTrue(link.is_symlink())
                self.assertEqual(link.resolve(), source.resolve())
                self.assertTrue((link if link.is_file() else link / "SKILL.md").is_file())
        # Files that the designer is told to read through the installed skills.
        for path in ("web-design-guidelines/references/command.md", "review-animations/STANDARDS.md"):
            self.assertTrue((self.claude / "skills" / path).is_file(), path)


# Criterion 1
class InstallAndUninstall(Checks, HarnessCase):
    def test_install_links_the_new_pieces_and_uninstall_removes_them(self):
        self.install()
        self.assert_installed(REPO)
        self.assertEqual(self.harness().status(), 0)
        self.harness(("y",)).uninstall()
        for link in pieces(self.claude, REPO):
            with self.subTest(piece=link.name):
                self.assertFalse(link.is_symlink() or link.exists())

    # Criterion 5: the guard is wired to the designer, not only implemented.
    def test_the_installed_designer_hook_applies_the_designer_rules(self):
        self.install()
        text = (self.claude / "agents" / "designer.md").read_text(encoding="utf-8")
        command = json.loads(re.search(r'^\s*command: (".*")$', text, re.M).group(1))
        project = self.make_repo("project", remote=False)

        def run(tool, **tool_input):
            payload = {"tool_name": tool, "tool_input": tool_input, "cwd": str(project)}
            return subprocess.run(["sh", "-c", command], env=self.env, text=True, capture_output=True,
                                  input=json.dumps(payload)).returncode

        for path in ("docs/design/x/index.html", "DESIGN.md"):
            self.assertEqual(run("Write", file_path=str(project / path)), 0, path)
        for path in (project / "src" / "a.js", project / "e2e" / "a.spec.js", self.root / "DESIGN.md"):
            self.assertEqual(run("Write", file_path=str(path)), 2, path)
        self.assertEqual(run("Bash", command="git commit -m 'feat: x'"), 2)

    def test_the_installed_designer_hook_accepts_a_project_in_a_subfolder(self):
        self.install()
        text = (self.claude / "agents" / "designer.md").read_text(encoding="utf-8")
        command = json.loads(re.search(r'^\s*command: (".*")$', text, re.M).group(1))
        repo = self.make_repo("project", remote=False)
        web = repo / "apps" / "web"
        (web / "src").mkdir(parents=True)

        def run(path, cwd, project_dir):
            env = {k: v for k, v in self.env.items() if k != "CLAUDE_PROJECT_DIR"}
            if project_dir:
                env["CLAUDE_PROJECT_DIR"] = str(project_dir)
            payload = {"tool_name": "Write", "tool_input": {"file_path": str(path)}, "cwd": str(cwd)}
            return subprocess.run(["sh", "-c", command], env=env, text=True, capture_output=True,
                                  input=json.dumps(payload)).returncode

        allowed = (web / "DESIGN.md", web / "docs" / "design" / "x" / "index.html")
        blocked = (web / "src" / "a.js", web / "src" / "DESIGN.md",
                   web / "src" / "docs" / "design" / "a.html",
                   repo / "apps" / "other" / "DESIGN.md",
                   repo / "apps" / "other" / "docs" / "design" / "a.html",
                   web / ".git" / "DESIGN.md", repo / ".git" / "docs" / "design" / "a.html",
                   self.root / "DESIGN.md", self.root / "docs" / "design" / "a.html")
        for name, cwd, project_dir in (("cwd", web, None), ("cwd and variable", web, web),
                                       ("variable", repo, web)):
            for expected, paths in ((0, allowed), (2, blocked)):
                for path in paths:
                    with self.subTest(source=name, path=path):
                        self.assertEqual(run(path, cwd, project_dir), expected)


# Criterion 2
class IdeasTemplate(HarnessCase):
    SOURCE = REPO / "vault-templates" / "Ideas.md"

    def test_a_vault_receives_the_ideas_template(self):
        vault = self.home / "My vault"
        self.install(("y",), vault=str(vault))  # Confirms creating the folder.
        self.assertEqual((vault / "Plantillas" / "Ideas.md").read_bytes(), self.SOURCE.read_bytes())

    def test_an_existing_ideas_template_is_not_overwritten(self):
        vault = self.home / "My vault"
        (vault / "Plantillas").mkdir(parents=True)
        (vault / "Plantillas" / "Ideas.md").write_text("mine")
        self.install((), vault=str(vault))
        self.install(())
        self.assertEqual((vault / "Plantillas" / "Ideas.md").read_text(), "mine")


# Criterion 3
class UpgradeFromPrevious(Checks, Base):
    def test_update_from_1_9_0_adds_the_new_pieces_and_template(self):
        self.upstream.mkdir()
        archive = subprocess.run(["git", "archive", PREVIOUS], cwd=REPO, capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(self.upstream)
        self.git("init", "-q", "-b", "main", cwd=self.upstream)
        self.commit("feat: 1.9.0")
        self.git("clone", "-q", str(self.upstream), str(self.clone), cwd=self.root)
        vault = self.home / "My vault"
        result = self.cli("--yes", "--vault", str(vault))
        self.assertEqual(result.returncode, 0, result.stderr)
        for link in pieces(self.claude, self.clone):
            self.assertFalse(link.is_symlink() or link.exists(), link.name)
        self.assertFalse((vault / "Plantillas" / "Ideas.md").exists())
        self.copy_current()
        shutil.copy2(REPO / "CHANGELOG.md", self.upstream / "CHANGELOG.md")
        target = self.commit("feat: product team")

        result = self.cli("update", f"--approve={target}")

        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)
        self.assertEqual(self.head(self.clone), target)
        self.assert_installed(self.clone)
        self.assertTrue((vault / "Plantillas" / "Ideas.md").is_file())
        self.assertEqual(self.cli("status").returncode, 0)


# Criterion 6
class PreloadedSkills(unittest.TestCase):
    def test_every_preloaded_skill_exists_and_can_be_preloaded(self):
        preloaded = {}
        for agent in sorted((REPO / "claude" / "agents").glob("*.md")):
            header = agent.read_text(encoding="utf-8").split("---\n")[1]
            block = re.search(r"^skills:[ \t]*\n((?:[ \t]+- .*\n)+)", header, re.M)
            if re.search(r"^skills:", header, re.M):
                self.assertIsNotNone(block, f"{agent.name}: unreadable skills list")
                preloaded[agent.stem] = [line.split("- ", 1)[1].strip() for line in block[1].splitlines()]
        self.assertEqual(preloaded.get("designer"), ["frontend-design", "mobile-first-design"])
        for agent, skills in preloaded.items():
            for skill in skills:
                with self.subTest(agent=agent, skill=skill):
                    found = [p for p in (REPO / "claude" / "skills" / skill / "SKILL.md",
                                         REPO / "third_party" / "skills" / skill / "SKILL.md") if p.is_file()]
                    self.assertEqual(len(found), 1)
                    header = found[0].read_text(encoding="utf-8").split("---\n")[1]
                    self.assertRegex(header, rf"(?m)^name: {re.escape(skill)}$")
                    self.assertNotRegex(header, r"(?m)^disable-model-invocation:\s*true")


if __name__ == "__main__":
    unittest.main()
