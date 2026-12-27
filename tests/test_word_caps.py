import unittest

from test_harness import REPO


class WordCapTest(unittest.TestCase):
    """What every session loads must not keep growing."""

    CAPS = {
        "guidelines/global.md": 2335,
        "guidelines/vault.md": 732,
        "claude/skills/router/SKILL.md": 1392,
        "claude/skills/router/agent-log.md": 810,
        "claude/skills/router/slices.md": 600,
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
