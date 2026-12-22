"""The subagents that skip CLAUDE.md."""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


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


if __name__ == "__main__":
    unittest.main()
