import json
import subprocess
import sys
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parent.parent / "claude" / "hooks" / "wait_loop_guard.py"


def run(stdin):
    return subprocess.run([sys.executable, "-I", str(GUARD)], input=stdin, capture_output=True, text=True)


def denied(command, tool="Bash"):
    result = run(json.dumps({"tool_name": tool, "tool_input": {"command": command}}))
    assert result.returncode == 0, result.stderr
    if not result.stdout:
        return False
    return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


class WaitLoopGuardTest(unittest.TestCase):
    def test_denies_loops_that_wait_with_pgrep_full(self):
        for command in (
            'while pgrep -f "python3 -I mut.py" >/dev/null; do sleep 10; done',
            "while pgrep -f mut.py\ndo sleep 10\ndone",
            "until ! pgrep -f vitest; do sleep 5; done",
            "cd /tmp && while pgrep -lf server; do sleep 1; done; cat out",
            "while pgrep --full server; do sleep 1; done",
            "while pgrep -u nobody -f server; do sleep 1; done",
            'while [ -n "$(pgrep -f server)" ]; do sleep 1; done',
            "while ps >/dev/null && pgrep -f server; do sleep 1; done",
            "for i in 1 2; do while pgrep -f x; do sleep 1; done; done",
            'while pgrep -u "$(id -u)" -f server; do sleep 1; done',
            "while pgrep \\\n  -f server; do sleep 1; done",
            "echo don\\'t; while pgrep -f x; do sleep 1; done; echo it\\'s",
            'while [ -n "$(pgrep -f "my server")" ]; do sleep 1; done',
            'while [ "$(pgrep -cf server)" -gt 0 ]; do sleep 1; done',
            "while pgrep -Af server; do sleep 1; done",
            "# wait \\\nwhile pgrep -f x; do sleep 1; done",
            "cat <<'EOF'\nends with \\\nEOF\nwhile pgrep -f x; do sleep 1; done",
            "while pgrep -u $((UID)) -f server; do sleep 1; done",
            'while [ -n "`pgrep -f x`" ]; do sleep 1; done',
            "((n = 1<<2))\nwhile pgrep -f x; do sleep 1; done",
            "cat <<<word\nwhile pgrep -f x; do sleep 1; done",
            "while [ $(( $(pgrep -f server | wc -l) )) -gt 0 ]; do sleep 1; done",
            "echo $'it\\'s'; while pgrep -f x; do sleep 1; done",
        ):
            with self.subTest(command=command):
                self.assertTrue(denied(command))

    def test_denies_it_in_monitor_too(self):
        self.assertTrue(denied("until ! pgrep -f build; do sleep 2; done", tool="Monitor"))

    def test_allows_everything_else(self):
        for command in (
            "pgrep -f server",
            "pgrep -fl server; echo done",
            "while pgrep -x node; do sleep 1; done",
            "while kill -0 1234 2>/dev/null; do sleep 1; done",
            "while read pid; do pgrep -f x; done < pids",
            "until curl -sf localhost:1; do sleep 1; done",
            'git commit -m "docs: never write while pgrep -f x; do sleep 1; done"',
            "echo 'until ! pgrep -f x; do :; done'",
            "cat > note.md <<'EOF'\nwhile pgrep -f x; do sleep 1; done\nEOF",
            "# while pgrep -f x; do sleep 1; done\nls",
            "cat > n.md <<\\EOF\nwhile pgrep -f x; do sleep 1; done\nEOF",
            "cat > n.md <<'END-DOC'\nwhile pgrep -f x; do sleep 1; done\nEND-DOC",
            'cat > n.md <<"EOF.1"\nwhile pgrep -f x; do sleep 1; done\nEOF.1',
            'git commit -m "docs: $(date +%F); while pgrep -f x; do never"',
            'echo "\\$(x); while pgrep -f y; do :"',
            "while pgrep -ustaff node; do sleep 1; done",
            '''echo "$(grep -c 'x; while pgrep -f y' log)"''',
            "cat <<-EOF\n\twhile pgrep -f x; do sleep 1; done\n\tEOF\nls",
            "cat <<EOF\n  EOF\nwhile pgrep -f x; do :; done\nEOF",
        ):
            with self.subTest(command=command):
                self.assertFalse(denied(command))

    def test_says_what_to_do_instead(self):
        result = run(json.dumps({"tool_name": "Bash", "tool_input": {"command": "while pgrep -f x; do :; done"}}))
        reason = json.loads(result.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("kill -0", reason)

    def test_never_fails_on_unexpected_input(self):
        for stdin in ("", "nope", "[]", "{}", '{"tool_input": null}', '{"tool_input": {"command": 3}}'):
            with self.subTest(stdin=stdin):
                result = run(stdin)
                self.assertEqual((result.returncode, result.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
