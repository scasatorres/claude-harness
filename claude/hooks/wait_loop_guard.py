"""PreToolUse hook: deny shell loops that wait with `pgrep -f`.

`-f` matches whole command lines, and the shell of another waiting loop holds the
same pattern: two such loops see each other and never end, even on macOS, where
pgrep leaves its own ancestors out. It can only deny; on any error it says nothing.
"""
import json
import re
import sys

HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*$", re.S | re.M)
QUOTED_OR_COMMENT = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|(?<![^\s;&|()])#[^\n]*", re.S)
CONDITION = re.compile(r"(?:^|[;&|(){}\n]|\b(?:do|then|else)\s)\s*(?:while|until)\b(.*?)(?:[;\n]\s*do\b|\Z)", re.S)
PGREP = re.compile(r"\bpgrep\b([^;|&)\n]*)")
FULL = re.compile(r"(?<!\S)(?:-[A-Za-z]*f[A-Za-z]*|--full)(?!\S)")
REASON = (
    "Blocked by wait_loop_guard: a loop that waits with `pgrep -f` can see the shell of another "
    "such loop and never end. A background command notifies you when it finishes, so wait for that "
    "notification; if you need a loop, wait for the process id: `while kill -0 <pid>; do sleep 5; done`."
)


def _unquote(match):
    """Quoted text and comments are data, except a command substitution in double quotes."""
    text = match.group(0)
    return text[1:-1] if text.startswith('"') and "$(" in text else " _ "


def waits_with_pgrep(command):
    code = QUOTED_OR_COMMENT.sub(_unquote, HEREDOC.sub(r"\3", command))
    return any(
        FULL.search(options)
        for condition in CONDITION.findall(code)
        for options in PGREP.findall(condition)
    )


def main():
    command = json.load(sys.stdin)["tool_input"]["command"]
    if waits_with_pgrep(command):
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON,
        }}))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # A broken guard must not stop every command.
        pass
    sys.exit(0)
