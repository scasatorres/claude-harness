"""PreToolUse hook: deny shell loops that wait with `pgrep -f`.

`-f` matches whole command lines, and the shell of another waiting loop holds the
same pattern: two such loops see each other and never end, even on macOS, where
pgrep leaves its own ancestors out. It can only deny; on any error it says nothing.
"""
import json
import re
import sys

OTHER_SUBSTITUTION = re.compile(r"\$\((?![^()]*\bpgrep\b)[^()]*\)")
CONDITION = re.compile(r"(?:^|[;&|(){}\n]|\b(?:do|then|else)\s)\s*(?:while|until)\b(.*?)(?:[;\n]\s*do\b|\Z)", re.S)
PGREP = re.compile(r"\bpgrep\b([^;|&)\n]*)")
# `f` alone or grouped. After a letter that takes a value (`-ustaff`) the rest is that value.
FULL = re.compile(r"(?<!\S)(?:-[^-\sdFgGPstuU]*f\S*|--full)(?!\S)")
PLAIN_QUOTE = re.compile(r"[^']*'")
ESCAPED_QUOTE = re.compile(r"(?:\\.|[^'\\])*'", re.S)
# A heredoc delimiter, plain, quoted or escaped. Not a number: `1<<2` is arithmetic.
DELIMITER = re.compile(r"""-?[ \t]*(?:'([^'\n]*)'|"([^"\n]*)"|\\?([^\s\d;&|<>()'"\\][^\s;&|<>()'"\\]*))""")
REASON = (
    "Blocked by wait_loop_guard: a loop that waits with `pgrep -f` can see the shell of another "
    "such loop and never end. A background command notifies you when it finishes, so wait for that "
    "notification; if you need a loop, wait for the process id: `while kill -0 <pid>; do sleep 5; done`."
)


def _quoted(text, i):
    """The commands run inside the double quotes opened before `i`; the rest is data."""
    found = []
    while i < len(text) and text[i] != '"':
        if text[i] == "\\":
            i += 2
        elif text.startswith("$(", i) or text[i] == "`":
            closer = "`" if text[i] == "`" else ")"
            inner, i = _code(text, i + (1 if closer == "`" else 2), closer)
            found.append(f"$({inner})")
        else:
            i += 1
    return " ".join(found) or "_", i + 1


def _after_heredocs(text, i, delimiters):
    """Where the code resumes after the bodies that start at `i`."""
    for delimiter, tabbed in delimiters:
        while i < len(text):
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
            line, i = text[i:end], end + 1
            # Only `<<-` lets the closing line be indented, and only with tabs.
            if (line.lstrip("\t") if tabbed else line) == delimiter:
                break
    return i


def _code(text, i=0, closer=None):
    """What the shell would run from `i` up to `closer`, with its data replaced by `_`."""
    out, heredocs = [], []
    while i < len(text) and text[i] != closer:
        char = text[i]
        if char == "\\":
            out.append(" " if text.startswith("\\\n", i) else "_")
            i += 2
        elif char == "'":
            # In `$'...'` a backslash escapes, the quote included.
            match = (ESCAPED_QUOTE if i and text[i - 1] == "$" else PLAIN_QUOTE).match(text, i + 1)
            out.append("_")
            i = match.end() if match else len(text)
        elif char == '"':
            commands, i = _quoted(text, i + 1)
            out.append(commands)
        elif char == "#" and (i == 0 or text[i - 1] in " \t\n;&|()"):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif text.startswith("<<<", i):
            out.append("<<<")
            i += 3
        elif text.startswith("<<", i) and (match := DELIMITER.match(text, i + 2)):
            delimiter = next(group for group in match.groups() if group is not None)
            heredocs.append((delimiter, text.startswith("-", i + 2)))
            i = match.end()
        elif text.startswith("$((", i):
            # Arithmetic is data, unless a command inside it looks for processes.
            inner, i = _code(text, i + 2, ")")
            out.append(f"$({inner})" if "pgrep" in inner else "_")
        elif text.startswith("$(", i) or char in "(`":
            opening = 2 if char == "$" else 1
            inner, i = _code(text, i + opening, "`" if char == "`" else ")")
            out.append(f"({inner})" if char == "(" else f"$({inner})")
        else:
            out.append(char)
            i += 1
            if char == "\n" and heredocs:
                i, heredocs = _after_heredocs(text, i, heredocs), []
    return "".join(out), i + 1


def _without_other_substitutions(code):
    """Replaces `$(...)` with no pgrep inside, so its `)` does not cut the options of one."""
    count = 1
    while count:
        code, count = OTHER_SUBSTITUTION.subn(" _ ", code)
    return code


def waits_with_pgrep(command):
    code = _without_other_substitutions(_code(command)[0])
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
