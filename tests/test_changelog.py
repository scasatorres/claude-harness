import sys
import unittest

from test_harness import REPO, module

sys.path.insert(0, str(REPO / ".github" / "scripts"))
from check_changelog import check, needs_version  # noqa: E402


def changelog(*versions):
    return "# Cambios\n" + "".join(f"\n## {v} - 2026-01-02\n\n### Mejoras\n\n- x\n" for v in versions)


class ChangelogTest(unittest.TestCase):
    def test_the_real_changelog_is_valid_and_complete(self):
        text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(module.changelog_errors(text), [])
        versions = [e.version for e in module.parse_changelog(text)]
        self.assertEqual(versions[-8:], [f"1.{minor}.0" for minor in range(7, -1, -1)])

    def test_invalid_changelogs(self):
        for text in (
            "", "## 1.0 - 2026-01-02\n", changelog("1.0.0", "1.0.0"), changelog("1.0.0", "1.1.0"),
            changelog("1.0.0").replace("2026-01-02", "2026-13-02"),
            changelog("1.0.0").replace("Mejoras", "Otros"),
            changelog("1.0.0").replace("### Mejoras", ""),
        ):
            with self.subTest(text=text):
                self.assertTrue(module.changelog_errors(text))

    def test_versions_are_compared_as_numbers(self):
        entries = module.parse_changelog(changelog("1.10.0", "1.9.1", "1.9.0"))
        self.assertEqual([e.version for e in module.entries_after(entries, "1.9.0")], ["1.10.0", "1.9.1"])


class PullRequestCheckTest(unittest.TestCase):
    def test_titles(self):
        for title in ("feat: x", "fix(a): x", "perf: x", "revert: x", 'Revert "feat: x"', "docs!: x",
                      "refactor(a)!: x"):
            self.assertTrue(needs_version(title), title)
        for title in ("docs: x", "chore(deps): x", "test: x", "ci: x", "add feat: x"):
            self.assertFalse(needs_version(title), title)

    def test_a_breaking_change_footer_needs_a_new_version(self):
        for body in ("BREAKING CHANGE: x", "Why\r\n\r\nBREAKING-CHANGE: x"):
            self.assertTrue(needs_version("refactor: x", body), body)
        self.assertFalse(needs_version("refactor: x", "no BREAKING CHANGE: here"))
        base = changelog("1.0.0")
        self.assertTrue(check("refactor: x", base, base, "BREAKING CHANGE: x"))

    def test_a_feature_needs_a_new_version(self):
        base = changelog("1.0.0")
        self.assertTrue(check("feat: x", base, base))
        self.assertEqual(check("feat: x", base, changelog("1.1.0", "1.0.0")), [])
        self.assertEqual(check("docs: x", base, base), [])
        self.assertEqual(check("feat: x", None, base), [])
        self.assertTrue(check("docs: x", base, "broken"))


if __name__ == "__main__":
    unittest.main()
