import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parent.parent / "claude" / "hooks" / "role_guard.py"
sys.dont_write_bytecode = True
sys.path.insert(0, str(GUARD.parent))
import role_guard  # noqa: E402

BLOCKED = [
    "git commit -m 'feat: x'", "git add a.js", "git push", "git push -u origin feat/x", "git pull",
    "git fetch origin", "git checkout main", "git checkout -- src/a.js", "git switch -c x",
    "git restore .", "git reset HEAD~1", "git stash", "git stash pop", "git merge main",
    "git rebase main", "git rm a", "git mv a b", "git apply p.diff", "git clean -fd", "git init",
    "git branch new-one", "git branch -D old", "git branch -m new", "git tag v1", "git tag -d v1",
    "git remote add x url", "git config user.name x", "git config --unset user.name",
    "git worktree add ../x", "git diff --output=x", "git -C /tmp/x commit -m y", "git -c a=b commit",
    "git -c alias.x=push x", "git --no-pager commit", "/usr/bin/git commit", "FOO=1 git commit",
    "cd x && git add .", "git status; git commit -m x", "git status\ngit push", "(git push)",
    "echo $(git stash)", 'echo "$(git stash)"', "echo `git stash`", 'bash -c "git push"',
    "eval git push", "xargs git add", "env A=1 git push", "timeout 5 git push", "sudo -n git push",
    "find . -exec git add {} +", "if true; then git commit; fi", "bash <<'EOF'\ngit push\nEOF",
    "cat <<EOF\n$(git push)\nEOF", "cat <<'EOF' > a\nx\nEOF\ngit push", "git status # it's\ngit push",
    "gh pr create --title x", "gh pr merge 1", "gh pr comment 1 -b x", "gh pr checkout 1",
    "g=git; $g commit -m x", "g=git; ${g} push", '"$g" push', "${g:-/usr/bin/git} push", "gi${x}t push",
    "/usr/bin/$g push", "cd x && $g add .", "FOO=1 $g commit", "if true; then $g push; fi", "env A=1 $g push",
    "sudo -u bob $g push", "timeout 5 $g push", "xargs -I {} $g add {}", "find . -exec $g add {} +",
    "nohup nice -n 5 $g push", ">log $g push", "2>/dev/null $g push", "echo $($g stash)", 'bash -c "$g push"',
    'sh -c "$cmd"', 'eval "$cmd"', "((git push))", "git log >x; $g push", "[[ -n $a ]] && $g push",
    "gh api -X $M repos/o/r", 'gh api --method "$M" repos/o/r', "gh api --method=${M} repos/o/r",
    "gh api -X$M repos/o/r", "gh api -X GET -X DELETE repos/o/r", "gh api -iXDELETE repos/o/r",
    "gh repo delete x", "gh repo clone x", "gh run rerun 1", "gh run download 1", "gh secret set A",
    "gh -R o/r issue close 1", "gh api -X DELETE repos/o/r", "gh api repos/o/r/issues -f title=x",
    "gh api graphql -f query=x", "gh auth token", "gh auth status --show-token", "git commit -m 'open",
]
ALLOWED = [
    "git status -sb", "git diff HEAD~1 -- src", "git log --oneline -5 | head", "git show HEAD:a.js",
    "git -C /tmp/x status", "git --no-pager diff", "git branch", "git branch -a -vv",
    "git branch --show-current", "git branch --contains HEAD", "git tag -l 'v*'", "git remote -v",
    "git config --get user.name", "git config user.name", "git stash list", "git worktree list",
    "git ls-files '*.js'", "git rev-parse HEAD", "git --version", "command -v git",
    "gh pr view 1", "gh pr diff 1", "gh run view 1 --log-failed", "gh api repos/o/r/pulls",
    "gh api -X GET search/issues -f q=x", "gh auth status",
    "npm test", "npm run lint && npm run build", "npx playwright test --reporter=line",
    "node --test test/*.test.js 2>&1 | tail -20", "python3 -m pytest -q", "PORT=0 node server.js",
    'grep -rn "git commit" src', "cat .gitignore", "ls .git", 'echo "git push is not allowed here"',
    "node - <<'EOF'\nconst s = 'git push'; // it's data\nconsole.log(`git ${s}`)\nEOF",
    "PORT=3201 npm start", "PORT=$PORT npm start", "kill $PID", 'kill "$(cat server.pid)"', '"$DIR/file" a',
    "${DIR}/bin/tool --flag", "env PORT=$P npm start", "timeout $T npm test", "xargs rm $f", "sudo kill $PID",
    'command -v "$tool"', "echo $HOME $PATH", "npm test > $LOG 2>&1", 'node x.js 2> "$err"', "cat < $input",
    "n=$(($n+1))", "(( $x > 0 )) && echo ok", "[[ -n $a && $b == c ]] && echo ok", 'files=($a $b); ls "${files[@]}"',
    "for f in $FILES; do cat $f; done", 'bash "$SCRIPT"', 'gh api "repos/$OWNER/$REPO/pulls"',
    "gh api -X GET repos/o/r -f q=$Q", "git log 2>&1 | head", "git branch -a 2>/dev/null",
    "cat <<EOF\nit's fine\nEOF", "find . -name '*.test.js' -not -path './node_modules/*'",
]
QA_BROWSER = [
    "node -e \"chromium.connectOverCDP('http://localhost:9222')\"",
    "node - <<'EOF'\nawait chromium.connectOverCDP(url)\nEOF",
    "npx @playwright/mcp --cdp-endpoint http://x", "npx @playwright/mcp --extension",
    "google-chrome --remote-debugging-port=9222", "chromium --load-extension=/x",
    "node -e \"chromium.launchPersistentContext(os.homedir() + '/Library/Application Support/Google/Chrome')\"",
    "npx playwright open --user-data-dir ~/.config/google-chrome http://localhost",
    "node -e \"chromium.launchPersistentContext(dir, {channel: 'chrome'})\"",
    "npx playwright codegen --channel=msedge --user-data-dir=/x", 'open -a "Google Chrome" http://x',
    "open http://localhost:3000", "npm start & open http://localhost:3000",
    "node -e \"require('puppeteer').connect(o)\"", "node - <<'EOF'\nawait puppeteer.connect(options)\nEOF",
    "node -e \"p.connect({ browserURL: 'http://127.0.0.1:9222' })\"", "node -e \"p.connect({browserWSEndpoint: ws})\"",
    "node -e \"chromium.connect('ws://localhost:9222/devtools/browser/abc')\"",
    "node -e \"chromium.connect({ wsEndpoint: 'http://127.0.0.1:9222' })\"",
    '"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless',
    "cp -r ~/Library/Application\\ Support/Google/Chrome /tmp/p",
]
QA_BROWSER_ALLOWED = [
    "node -e \"chromium.launch()\"", "node -e \"require('puppeteer').launch({headless: true})\"",
    "node -e \"chromium.connect('ws://localhost:40123/server')\"", "node -e \"db.connect('localhost:5432')\"",
    "grep -rn puppeteer.connect src", "npx playwright test --headed", "npx playwright install chromium",
    "node -e \"chromium.launch({channel: 'chrome'})\"", "grep -rn connectOverCDP tests",
    "mocha --extension ts", "npx playwright show-trace test-results/a/trace.zip",
    # Saved sessions of fictitious users.
    "npx playwright test --project=setup", "mkdir -p playwright/.auth",
    "npx playwright open --load-storage=playwright/.auth/customer.json http://localhost:3000",
    "node - <<'EOF'\nconst c = await browser.newContext({ storageState: 'playwright/.auth/admin.json' })\n"
    "await c.storageState({ path: 'playwright/.auth/admin.json' })\nEOF",
    "E2E_PASSWORD=$E2E_PASSWORD npx playwright test",
]
# path, qa may write it, coder may change it when it exists
PATHS = [
    ("src/app.js", False, True), ("server.js", False, True), ("package.json", False, True),
    (".gitignore", False, True), ("vite.config.js", False, True), ("src/fixtures/list.js", False, True),
    ("src/latest.java", False, True), ("docs/api.spec.md", False, True), ("e2e.md", False, True),
    ("test/app.test.js", True, True), ("tests/unit/a.py", True, True), ("src/a.test.ts", True, True),
    ("src/__tests__/a.js", True, True), ("fixtures/users.json", True, True), ("pkg/x_test.go", True, True),
    ("src/FooTest.java", True, True), ("vitest.config.ts", True, True), ("conftest.py", True, True),
    (".github/workflows/test.yml", True, True), (".github/workflows/e2e-tests.yaml", True, True),
    (".github/workflows/deploy.yml", False, True), (".github/dependabot.yml", False, True),
    ("e2e/home.spec.js", True, False), ("e2e/auth.setup.ts", True, False), ("web/E2E/a.js", True, False),
    ("tests/e2e/a.js", True, False), ("tests/integration/api.test.js", True, False),
    ("test/functional/a.py", True, False), ("tests/regression/b.py", True, False),
    ("src/login.e2e.ts", True, False), ("playwright.config.js", True, False),
    ("web/playwright.config.ts", True, False),
]


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def run(role, payload, script=GUARD):
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run([sys.executable, "-I", str(script), role], input=stdin, text=True,
                          capture_output=True)


class BashTest(unittest.TestCase):
    def decide(self, role, command):
        try:
            return role_guard.decide(role, bash(command))
        except ValueError as error:
            return str(error)

    def assert_decisions(self, roles, commands, blocked):
        for role in roles:
            for command in commands:
                with self.subTest(role=role, command=command):
                    reason = self.decide(role, command)
                    self.assertEqual(bool(reason), blocked, reason)

    def test_blocked(self):
        self.assert_decisions(("coder", "qa", "designer"), BLOCKED, True)

    def test_allowed(self):
        self.assert_decisions(("coder", "qa", "designer"), ALLOWED, False)

    def test_qa_and_designer_cannot_reach_the_users_browser(self):
        self.assert_decisions(("qa", "designer"), QA_BROWSER, True)
        self.assert_decisions(("qa", "designer"), QA_BROWSER_ALLOWED, False)


class PathTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(os.path.realpath(temporary.name))
        self.project = self.root / "tests" / "my project"  # A parent called tests must not count.
        (self.project / ".git").mkdir(parents=True)
        self.set_env("CLAUDE_PROJECT_DIR", None)
        self.set_env("HOME", str(self.root / "home"))

    def set_env(self, name, value):
        previous = os.environ.pop(name, None)
        if value is not None:
            os.environ[name] = value

        def restore():
            os.environ.pop(name, None)
            if previous is not None:
                os.environ[name] = previous
        self.addCleanup(restore)

    def blocked(self, role, path, tool="Write", cwd=None):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        payload = {"tool_name": tool, "tool_input": {key: str(path)}, "cwd": str(cwd or self.project)}
        return bool(role_guard.decide(role, payload))

    def make(self, path):
        target = self.project / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x")
        return target

    def test_rules_by_role(self):
        for path, qa, coder in PATHS:
            with self.subTest(path=path):
                self.assertEqual(self.blocked("qa", self.project / path), not qa)
                self.assertFalse(self.blocked("coder", self.project / path), "new files are allowed")
                self.make(path)
                self.assertEqual(self.blocked("coder", self.project / path, "Edit"), not coder)

    def test_designer_writes_only_mockups_and_design_md(self):
        for path in ("docs/design/x/index.html", "DESIGN.md", "docs/design/x/shot.png"):
            with self.subTest(path=path):
                self.assertFalse(self.blocked("designer", self.project / path))
                self.make(path)
                self.assertFalse(self.blocked("designer", self.project / path, "Edit"))
        for path in ("src/app.js", "e2e/a.spec.js", "docs/a.md", "docs/design", "docs/DESIGN.md",
                     "src/DESIGN.md", "docs/design/../../src/a.js", "README.md", ".git/config",
                     self.root / "docs" / "design" / "a.html", self.root / "DESIGN.md"):
            with self.subTest(path=path):
                self.assertTrue(self.blocked("designer", self.project / path))

    def test_designer_in_a_project_that_is_a_subfolder(self):
        web = self.project / "apps" / "web"
        (web / "src").mkdir(parents=True)
        allowed = (web / "docs" / "design" / "x" / "index.html", web / "DESIGN.md")
        denied = (web / "src" / "DESIGN.md", web / "src" / "docs" / "design" / "a.html",
                  web / "src" / "a.js", self.project / "apps" / "DESIGN.md",
                  self.project / "apps" / "other" / "docs" / "design" / "a.html",
                  web / ".git" / "docs" / "design" / "a.html", self.root / "DESIGN.md")
        for source in ("cwd", "CLAUDE_PROJECT_DIR"):
            cwd = web if source == "cwd" else self.project
            self.set_env("CLAUDE_PROJECT_DIR", str(web) if source != "cwd" else None)
            for path in allowed:
                with self.subTest(source=source, path=path):
                    self.assertFalse(self.blocked("designer", path, cwd=cwd))
            for path in denied:
                with self.subTest(source=source, path=path):
                    self.assertTrue(self.blocked("designer", path, cwd=cwd))

    def test_designer_needs_the_subfolder_to_be_where_the_project_is(self):
        web = self.project / "apps" / "web"
        web.mkdir(parents=True)
        self.assertTrue(self.blocked("designer", web / "DESIGN.md"))
        self.assertTrue(self.blocked("designer", web / "docs" / "design" / "a.html"))

    def test_designer_in_a_subfolder_of_a_linked_worktree(self):
        administration = self.project / ".git" / "worktrees" / "topic"
        administration.mkdir(parents=True)
        (administration / "commondir").write_text("../..\n")
        worktree = self.root / "topic"
        worktree.mkdir()
        (worktree / ".git").write_text(f"gitdir: {administration}\n")
        web = self.project / "apps" / "web"
        web.mkdir(parents=True)
        self.assertFalse(self.blocked("designer", worktree / "apps" / "web" / "DESIGN.md", cwd=web))
        self.assertTrue(self.blocked("designer", worktree / "apps" / "DESIGN.md", cwd=web))

    def test_designer_cannot_leave_docs_design_through_a_symlink(self):
        app = self.make("src/app.js")
        (self.project / "docs" / "design").mkdir(parents=True)
        (self.project / "docs" / "design" / "link").symlink_to(app.parent)
        self.assertTrue(self.blocked("designer", "docs/design/link/app.js"))

    def test_relative_paths_dots_and_subfolders(self):
        self.make("e2e/a.spec.js")
        self.make("src/app.js")
        self.assertTrue(self.blocked("qa", "tests/../src/app.js"))
        self.assertTrue(self.blocked("qa", "../src/app.js", cwd=self.project / "tests"))
        self.assertTrue(self.blocked("coder", "src/../e2e/a.spec.js"))
        self.assertTrue(self.blocked("coder", "a.spec.js", cwd=self.project / "e2e"))
        self.assertTrue(self.blocked("qa", self.project / "src" / "app.js", "NotebookEdit"))

    def test_symlinks_are_resolved(self):
        app = self.make("src/app.js")
        spec = self.make("e2e/a.spec.js")
        (self.project / "tests").mkdir()
        (self.project / "tests" / "link.js").symlink_to(app)
        (self.project / "tests" / "folder").symlink_to(app.parent)
        (self.project / "src" / "spec.js").symlink_to(spec)
        self.assertTrue(self.blocked("qa", "tests/link.js"))
        self.assertTrue(self.blocked("qa", "tests/folder/app.js"))
        self.assertTrue(self.blocked("coder", "src/spec.js"))

    def test_writes_stay_inside_the_project(self):
        other = self.root / "other"
        (other / ".git").mkdir(parents=True)
        outside = [other / "tests" / "a.py", self.root / "loose" / "tests" / "a.py",
                   self.root / "home" / ".ssh" / "config", self.root / "home" / ".claude" / "settings.json"]
        for role in ("coder", "qa"):
            for path in outside:
                with self.subTest(role=role, path=path):
                    self.assertTrue(self.blocked(role, path))
        self.set_env("CLAUDE_PROJECT_DIR", str(other))
        self.assertFalse(self.blocked("qa", other / "tests" / "a.py"))
        self.assertFalse(self.blocked("coder", other / "src" / "a.py"))

    def test_git_data_is_never_written(self):
        for role in ("coder", "qa"):
            for path in (".git/hooks/pre-commit", ".git/config", "src/../.GIT/hooks/tests/a.py"):
                with self.subTest(role=role, path=path):
                    self.assertTrue(self.blocked(role, path))
            self.assertFalse(self.blocked(role, ".github/workflows/test.yml"))

    def test_working_from_a_subfolder(self):
        folder = self.project / "src" / "deep"
        folder.mkdir(parents=True)
        self.assertFalse(self.blocked("coder", self.project / "README.md", cwd=folder))
        self.assertFalse(self.blocked("qa", self.project / "tests" / "a.py", cwd=folder))
        self.assertTrue(self.blocked("coder", self.root / "tests" / "x.py", cwd=folder))

    def test_linked_worktrees_are_the_same_project(self):
        administration = self.project / ".git" / "worktrees" / "topic"
        administration.mkdir(parents=True)
        (administration / "commondir").write_text("../..\n")
        worktree = self.root / "topic"
        worktree.mkdir()
        (worktree / ".git").write_text(f"gitdir: {administration}\n")
        for cwd, target in ((self.project, worktree), (worktree, self.project)):
            self.assertFalse(self.blocked("coder", target / "src" / "a.py", cwd=cwd))
            self.assertFalse(self.blocked("qa", target / "tests" / "a.py", cwd=cwd))
        self.assertTrue(self.blocked("qa", worktree / "src" / "a.py"))

    def test_the_home_folder_is_not_a_project(self):
        home = self.root / "home"
        project = home / "git" / "app"
        (project / ".git").mkdir(parents=True)
        for kept_in_git in (False, True):
            if kept_in_git:
                (home / ".git").mkdir()
            with self.subTest(kept_in_git=kept_in_git):
                self.assertTrue(self.blocked("coder", home / ".ssh" / "config", cwd=home))
                self.assertTrue(self.blocked("coder", home / ".claude" / "settings.json", cwd=home))
                self.assertTrue(self.blocked("coder", home / ".ssh" / "config", cwd=project))
                self.assertFalse(self.blocked("coder", project / "src" / "a.py", cwd=home))
                self.assertFalse(self.blocked("qa", project / "tests" / "a.py", cwd=home))


class ProcessTest(unittest.TestCase):
    def test_exit_codes_and_message(self):
        self.assertEqual(run("coder", bash("npm test")).returncode, 0)
        result = run("qa", bash("git commit -m x"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("Blocked by role_guard", result.stderr)

    def test_fails_closed(self):
        ok = bash("ls")
        for role, payload in (("coder", "not json"), ("coder", "{}"), ("admin", ok),
                              ("qa", {"tool_name": "Write", "tool_input": {}, "cwd": "/"}),
                              ("qa", {"tool_name": "Other", "tool_input": {}})):
            with self.subTest(role=role, payload=payload):
                self.assertEqual(run(role, payload).returncode, 2)
        missing = subprocess.run([sys.executable, "-I", str(GUARD)], input=json.dumps(ok), text=True,
                                 capture_output=True)
        self.assertEqual(missing.returncode, 2)

    def test_works_through_a_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            link = Path(folder) / "role_guard.py"
            link.symlink_to(GUARD)
            self.assertEqual(run("coder", bash("npm test"), link).returncode, 0)
            self.assertEqual(run("coder", bash("git push"), link).returncode, 2)


if __name__ == "__main__":
    unittest.main()
