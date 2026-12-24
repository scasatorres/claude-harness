"""PreToolUse hook: deny shell loops that wait with `pgrep -f`.

`-f` matches whole command lines, and the shell of another waiting loop holds the
same pattern: two such loops see each other and never end, even on macOS, where
pgrep leaves its own ancestors out. It can only deny; on any error it says nothing.
"""
import json
import re
import sys

# The delimiter may be quoted ('END-DOC', "EOF.1") or escaped (\EOF).
HEREDOC = re.compile(
    r"""<<-?[ \t]*(?:'([^'\n]+)'|"([^"\n]+)"|\\?([^\s;&|<>()'"\\]+))([^\n]*)\n.*?^[ \t]*(?:\1|\2|\3)[ \t]*$""",
    re.S | re.M,
)
# Escapes go first: an escaped quote does not open a string.
QUOTED_OR_COMMENT = re.compile(r"""\\.|'[^']*'|"(?:\\.|[^"\\])*"|(?<![^\s;&|()])#[^\n]*""", re.S)
SUBSTITUTION_START = re.compile(r"\\.|\$\(", re.S)
OTHER_SUBSTITUTION = re.compile(r"\$\((?![^()]*\bpgrep\b)[^()]*\)")
CONDITION = re.compile(r"(?:^|[;&|(){}\n]|\b(?:do|then|else)\s)\s*(?:while|until)\b(.*?)(?:[;\n]\s*do\b|\Z)", re.S)
PGREP = re.compile(r"\bpgrep\b([^;|&)\n]*)")
# Only letters of options without a value may come before the f: in `-ustaff` it is data.
FULL = re.compile(r"(?<!\S)(?:-[ailnoqrvwxLI]*f[A-Za-z]*|--full)(?!\S)")
REASON = (
    "Blocked by wait_loop_guard: a loop that waits with `pgrep -f` can see the shell of another "
    "such loop and never end. A background command notifies you when it finishes, so wait for that "
    "notification; if you need a loop, wait for the process id: `while kill -0 <pid>; do sleep 5; done`."
)


def _substitutions(text):
    """The `$(...)` commands of a double-quoted string; the rest of it is data."""
    found, end = [], 0
    for match in SUBSTITUTION_START.finditer(text):
        if match.group(0) != "$(" or match.start() < end:
            continue
        depth, end = 1, match.end()
        while end < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[end], 0)
            end += 1
        found.append(text[match.start():end - 1 if not depth else end] + ")")
    return " ".join(found)


def _unquote(match):
    """Quoted text, escapes and comments are data, except a command substitution in double quotes."""
    text = match.group(0)
    return (_substitutions(text[1:-1]) if text.startswith('"') else "") or " _ "


def _without_other_substitutions(code):
    """Replaces `$(...)` with no pgrep inside, so its `)` does not cut the options of one."""
    count = 1
    while count:
        code, count = OTHER_SUBSTITUTION.subn(" _ ", code)
    return code


def waits_with_pgrep(command):
    code = HEREDOC.sub(r"\4", command.replace("\\\n", " "))
    code = _without_other_substitutions(QUOTED_OR_COMMENT.sub(_unquote, code))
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
