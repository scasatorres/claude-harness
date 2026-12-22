import json
import subprocess
import sys
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parent.parent / "claude" / "hooks" / "git_guard.py"

BLOCKED = [
    "git push --force", "git push -f origin x", "git push --force-with-lease", "git push -uf origin x",
    "git push origin +main", "git push origin :old", "git push origin --delete old",
    'git -C "/a b" reset --hard HEAD~1', "git reset --har", "git clean -fd", "cd /x && git clean -fdx",
    "git branch -D foo", "git branch -d -f foo", "git stash drop", "git stash clear",
    'git commit --no-verify -m "feat: x"', 'git commit -nm "feat: x"',
    'git -c core.hooksPath=/dev/null commit -m "feat: x"',
    "git add -A", "git add .", "git add --all", 'git commit -am "feat: x"',
    'bash -c "git reset --hard"', "eval git push -f", "echo $(git reset --hard)", "/usr/bin/git push -f",
    "FOO=1 git push -f", "git status\ngit reset --hard", "git checkout -f main", "gh pr merge 3 --squash",
    "gh repo delete x", "git commit -m 'unterminated",
]
ALLOWED = [
    "git status -sb", "git push -u origin feat/x", "git push", "git fetch origin && git pull --ff-only",
    "git switch --no-track -c feat/x origin/main", "git branch -d foo", "git clean -n",
    'python3 -I "$HOME/.claude/skills/git/clean_branches.py" --repo /tmp/x --dry-run',
    'git stash push -m "wip"', "git stash list", 'git add src/a.py "b c.txt"', "git add .gitignore",
    'git commit -m "fix: avoid git push --force and git reset --hard" -m "Body; with (parens) & more"',
    'git commit -m "feat: add -A flag\n\nline two"', "git commit -mfoo-nota", "git reset HEAD a.py",
    "git rebase origin/main", "git merge --no-edit origin/main", "git merge --abort",
    'gh pr create --title "feat: x" --body "ran git clean -fd"', "git log --oneline -n 5 | head",
]


def run(stdin):
    return subprocess.run([sys.executable, "-I", str(GUARD)], input=stdin, text=True, capture_output=True).returncode


class GitGuardTest(unittest.TestCase):
    def test_blocked(self):
        for command in BLOCKED:
            with self.subTest(command=command):
                self.assertEqual(run(json.dumps({"tool_input": {"command": command}})), 2)

    def test_allowed(self):
        for command in ALLOWED:
            with self.subTest(command=command):
                self.assertEqual(run(json.dumps({"tool_input": {"command": command}})), 0)

    def test_fails_closed_on_bad_input(self):
        self.assertEqual(run("not json"), 2)


if __name__ == "__main__":
    unittest.main()
