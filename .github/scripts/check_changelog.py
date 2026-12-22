"""CI check of a pull request: a user-visible change needs a new version in CHANGELOG.md.

Reads the title from PR_TITLE and the description from PR_BODY, and compares with the base branch, the first parent of the
merge commit that GitHub checks out.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "installer"))
from harness import changelog_errors, is_newer, latest_version, parse_changelog  # noqa: E402


def needs_version(title, body=""):
    if title.startswith("Revert ") or re.search(r"^BREAKING[ -]CHANGE:", body, re.MULTILINE):
        return True
    match = re.match(r"([a-z]+)(\([^)]*\))?(!)?:", title)
    return bool(match) and (match[1] in ("feat", "fix", "perf", "revert") or bool(match[3]))


def check(title, base_text, head_text, body=""):
    """Problems found. base_text is None if the base branch has no changelog."""
    errors = changelog_errors(head_text)
    if needs_version(title, body):
        head = latest_version(parse_changelog(head_text))
        base = latest_version(parse_changelog(base_text))
        if not head or (base and not is_newer(head, base)):
            errors.append("Este PR cambia algo que nota el usuario: añade una versión nueva a CHANGELOG.md.")
    return errors


def git(*args):
    return subprocess.run(["git", *args], cwd=REPO, text=True, encoding="utf-8", capture_output=True)


def main():
    if git("rev-parse", "--verify", "--quiet", "HEAD^1^{commit}").returncode:
        print("Falta la rama base: hace falta fetch-depth 2.")
        return 1
    base = git("show", "HEAD^1:CHANGELOG.md")
    path = REPO / "CHANGELOG.md"
    head = path.read_text(encoding="utf-8") if path.is_file() else ""
    errors = check(os.environ["PR_TITLE"], None if base.returncode else base.stdout, head,
                   os.environ.get("PR_BODY", ""))
    for error in errors:
        print(error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
