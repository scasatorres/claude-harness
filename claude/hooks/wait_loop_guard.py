"""PreToolUse hook: deny shell loops that can wait for ever.

In every session, loops that wait with `pgrep -f`: `-f` matches whole command
lines, and the shell of another waiting loop holds the same pattern, so two such
loops see each other and never end, even on macOS, where pgrep leaves its own
ancestors out. In a subagent's Bash, any `while` or `until` loop that sleeps and
has no limit: while it runs, the agent never delivers its report.
It can only deny; on any error it says nothing.
"""
import json
import re
import sys

OTHER_SUBSTITUTION = re.compile(r"\$\((?![^()]*\bpgrep\b)[^()]*\)")
CONDITION = re.compile(r"(?:^|[;&|(){}\n]|\b(?:do|then|else)\s)\s*(?:while|until)\b(.*?)(?:[;\n]\s*do\b|\Z)", re.S)
PGREP = re.compile(r"\bpgrep\b([^;|&)\n]*)")
# `f` alone or grouped. After a letter that takes a value (`-ustaff`) the rest is that value.
FULL = re.compile(r"(?<!\S)(?:-[^-\sdFgGPstuU]*f\S*|--full)(?!\S)")
TOKEN = re.compile(r"[;&|()<>\n]|[^\s;&|()<>\n]+")
# After these, the next word is a command.
OPENERS = {";", "&", "|", "(", ")", "\n", "{", "do", "then", "else", "elif", "if", "while", "until", "!", "time"}
# What makes a loop end by itself, besides leaving it from the body.
CLOCK = re.compile(r"\bSECONDS\b|\bdate \+%s\b")
COMPARISON = re.compile(r"(?<!\S)-(?:lt|le|gt|ge)(?!\S)|\(\([^\n]*[<>]")
# The names a body moves on: by arithmetic, or by reading the clock again.
STEP = re.compile(
    r"\b(\w+)(?:\+\+|--|\s*\+=|\s*-=|=(?=_arith_|\$\(\(|\$\(\s*expr\b|\$\(date \+%s))"
    # A prefix, or a spaced suffix, only in arithmetic: `--count` and `-- path` are not steps.
    r"|(?:\(\(|\blet\b)\s*(?:\+\+|--)\s*(\w+)|\(\(\s*(\w+)\s*(?:\+\+|--|=\s*\3\b)"
)
VARIABLE = re.compile(r"\$\{?(\w+)")
# A process that is waited for ends; one that is waited to appear may never do.
WHILE_ALIVE = re.compile(r"(?:^\s*|&&\s*)kill\s+-0\b")
UNTIL_GONE = re.compile(r"(?:^\s*|\|\|\s*)!\s*kill\s+-0\b")
PLAIN_QUOTE = re.compile(r"[^']*'")
ESCAPED_QUOTE = re.compile(r"(?:\\.|[^'\\])*'", re.S)
# A heredoc delimiter, plain, quoted or escaped. Not a number: `1<<2` is arithmetic.
DELIMITER = re.compile(r"""-?[ \t]*(?:'([^'\n]*)'|"([^"\n]*)"|\\?([^\s\d;&|<>()'"\\][^\s;&|<>()'"\\]*))""")
REASON = (
    "Blocked by wait_loop_guard: a loop that waits with `pgrep -f` can see the shell of another "
    "such loop and never end. A background command notifies you when it finishes, so wait for that "
    "notification; if you need a loop, wait for the process id: `while kill -0 <pid>; do sleep 5; done`."
)


UNBOUNDED = (
    "Blocked by wait_loop_guard: in a subagent, a loop that sleeps needs a limit, or it can hang "
    "for hours and your report never arrives. Run the command itself in the background and wait "
    "for its notification; if you need a loop, bound it: "
    "`for i in $(seq 60); do <check> && break; sleep 10; done`."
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
        elif match := VARIABLE.match(text, i):
            # Which variables are read matters to the limit of a loop.
            found.append(f"${match[1]}")
            i = match.end()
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
            out.append(f"$({inner})" if "pgrep" in inner else "_arith_")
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


def _loops(code):
    """Every `while` and `until` as (keyword, condition, body, words of the body run as commands)."""
    open_loops, command = [], True
    for match in TOKEN.finditer(code):
        word = match.group()
        if command and word in ("while", "until", "for", "select"):
            open_loops.append([word, match.end(), None, set()])
        elif command and open_loops:
            keyword, start, body, commands = open_loops[-1]
            if word == "do" and body is None:
                open_loops[-1][2] = match
            elif word == "done" and body is not None:
                open_loops.pop()
                if open_loops:
                    open_loops[-1][3].update(commands - {"break"})
                if keyword in ("while", "until"):
                    yield keyword, code[start:body.start()], code[body.end():match.start()], commands
            elif body is not None:
                # `break 2` leaves the outer loop too.
                commands.add("exit" if word == "break" and re.match(r"[ \t]+[2-9]", code[match.end():]) else word)
        command = word in OPENERS


def _ends(keyword, condition, body, commands):
    if (WHILE_ALIVE if keyword == "while" else UNTIL_GONE).search(condition):
        return True
    reads = keyword == "while" and "read" in condition.split()[:2]
    # A counter is a limit only if what moves is what is compared.
    compared = set(VARIABLE.findall(condition))
    if "((" in condition:
        compared.update(re.findall(r"[A-Za-z_]\w*", condition))
    stepped = {name for names in STEP.findall(condition + body) for name in names if name}
    counts = COMPARISON.search(condition) and compared & stepped
    return bool(reads or counts or CLOCK.search(condition) or commands & {"break", "exit", "return"})


def waits_without_limit(command):
    return any(
        re.search(r"\bsleep\b", condition + body) and not _ends(keyword, condition, body, commands)
        for keyword, condition, body, commands in _loops(_code(command)[0])
    )


def main():
    call = json.load(sys.stdin)
    command = call["tool_input"]["command"]
    reason = None
    if waits_with_pgrep(command):
        reason = REASON
    # `agent_id` is only sent for a subagent. Monitor has a time limit of its own.
    elif call.get("agent_id") and call.get("tool_name") == "Bash" and waits_without_limit(command):
        reason = UNBOUNDED
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # A broken guard must not stop every command.
        pass
    sys.exit(0)
