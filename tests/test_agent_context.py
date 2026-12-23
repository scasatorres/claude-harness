"""The subagents that skip CLAUDE.md."""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def read(*parts):
    return REPO.joinpath("claude", *parts).read_text(encoding="utf-8")


def frontmatter(agent):
    text = (REPO / "claude" / "agents" / f"{agent}.md").read_text(encoding="utf-8")
    return text.split("---\n")[1].splitlines()


class AgentContext(unittest.TestCase):
    def test_coder_qa_and_reviewer_omit_claude_md(self):
        for agent in ("coder", "qa", "pr-reviewer"):
            self.assertIn("omitClaudeMd: true", frontmatter(agent), agent)

    def test_product_and_design_agents_omit_claude_md(self):
        for agent in ("product-researcher", "idea-critic", "designer"):
            self.assertIn("omitClaudeMd: true", frontmatter(agent), agent)

    def test_product_agents_have_only_their_tools(self):
        self.assertIn("tools: WebSearch, WebFetch", frontmatter("product-researcher"))
        self.assertIn("tools: Read", frontmatter("idea-critic"))

    def test_git_keeps_claude_md_for_the_vault_remote(self):
        self.assertNotIn("omitClaudeMd: true", frontmatter("git"))


class AgentBehaviour(unittest.TestCase):
    def assert_phrases(self, text, *phrases):
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_coder_gets_the_seams_and_the_rules_of_tests_and_design(self):
        rules = read("agents", "coder.md").split("## Tests and design")[1].split("## Limits")[0]
        self.assertEqual(len([line for line in rules.splitlines() if line.startswith("- ")]), 5)
        self.assert_phrases(rules, "at the seams the request names", "never by repeating",
                            "Replace only what the project does not control", "starts with a test that fails",
                            "an abstraction with a single use")
        for text in (" ".join(frontmatter("coder")), read("skills", "code", "SKILL.md")):
            self.assert_phrases(text, "test seams", "of the current slice only")

    def test_pull_requests_carry_the_acceptance_criteria(self):
        template = read("skills", "git", "pull_request_template.md")
        self.assertLess(template.index("## Why"), template.index("## Acceptance criteria"))
        self.assertLess(template.index("## Acceptance criteria"), template.index("## How"))
        self.assert_phrases(read("agents", "git.md"), "if the project's template has no such section",
                            "omit the section and say so in the report")
        self.assert_phrases(" ".join(frontmatter("git")), "its acceptance criteria")
        self.assert_phrases(read("skills", "git", "SKILL.md"), "the acceptance criteria")

    def test_reviewer_grades_the_acceptance_criteria(self):
        self.assert_phrases(read("agents", "pr-reviewer.md"), "3. Acceptance criteria listed",
                            "Missing or partly met is at least `importante`", "nobody asked for is `menor`")

    def test_qa_changes_state_with_the_screen_open(self):
        self.assert_phrases(read("agents", "qa.md"), "change state while the screen is already open",
                            "the focus and the keyboard")


if __name__ == "__main__":
    unittest.main()
