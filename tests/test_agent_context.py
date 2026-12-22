"""The subagents that skip CLAUDE.md, and the files the browser skill points to."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "claude" / "skills" / "browser-testing"


def frontmatter(agent):
    text = (REPO / "claude" / "agents" / f"{agent}.md").read_text(encoding="utf-8")
    return text.split("---\n")[1].splitlines()


class AgentContext(unittest.TestCase):
    def test_coder_qa_and_reviewer_omit_claude_md(self):
        for agent in ("coder", "qa", "pr-reviewer"):
            self.assertIn("omitClaudeMd: true", frontmatter(agent), agent)

    def test_git_keeps_claude_md_for_the_vault_remote(self):
        self.assertNotIn("omitClaudeMd: true", frontmatter("git"))

    def test_browser_skill_points_to_existing_files(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        names = set(re.findall(r"~/\.claude/skills/browser-testing/([\w.-]+)", text))
        self.assertEqual(names, {path.name for path in SKILL.glob("*.md")} - {"SKILL.md"})


if __name__ == "__main__":
    unittest.main()
