"""PreToolUse guard for the `coder` and `qa` subagents. Argument: the role.

Reads the hook payload on stdin. Exit 0 allows the call, exit 2 blocks it, and
anything unreadable or unknown is blocked.

Bash, both roles: only Git and gh commands that read. Other commands pass, so
that the project's tools and tests run. `qa` also may not reach the user's real
browser (CDP, extensions, real profiles). Fresh contexts and `storageState`
files of fictitious users are allowed.

Edit, Write and NotebookEdit, on the path after resolving symlinks and `..`,
relative to the nearest folder with `.git` (else the working directory),
ignoring case:

- `qa` may write only inside the project, and only:
  - anything under a folder named e2e, test, tests, spec, __tests__,
    __fixtures__ or __mocks__, or under a top-level fixtures/;
  - test files by name: *.test|spec|e2e.<js or ts>, test_*.py, *_test.py,
    conftest.py, *_test.go, *_test.rb, *_spec.rb, *Test.java, *Test.kt;
  - test configuration: playwright, vitest and jest config files, pytest.ini;
  - .github/workflows/ files with test, tests, ci, e2e, playwright, qa or
    checks as a word of their name.
- `coder` may not change an existing file that is in a folder named e2e, in
  tests/ or test/ under integration, functional or regression, or is named
  *.e2e.* or playwright.config.*.

Limits: this covers the usual spellings, not obfuscation. Shell commands
(redirections, sed, scripts, package managers) can bypass the path rules, and a
test file or script can do what the Bash rules forbid.
"""
import json
import os
import re
import shlex
import sys

SEPARATORS = ";&|()<>\n`"
SHELLS = {"sh", "bash", "zsh", "dash"}
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "}", "time"}
WRAPPERS = {"env", "sudo", "doas", "xargs", "timeout", "gtimeout", "nice", "nohup", "command",
            "exec", "stdbuf", "setsid", "find", "arch", "caffeinate", "watch", "parallel", "time"}
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*\+?=")
HEREDOC = re.compile(r"<<(-?)[ \t]*(\\?)(['\"]?)([A-Za-z_][\w.-]*)\3")


# --- Shell parsing -----------------------------------------------------------

def closing(text, start):
    """Index of the parenthesis that closes a `$(` whose content starts at `start`."""
    depth = 1
    for index in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[index], 0)
        if not depth:
            return index
    raise ValueError("unterminated command substitution")


def substitutions(text):
    """Commands run by `$(...)` or backticks inside a string."""
    found = [text[m.end():closing(text, m.end())] for m in re.finditer(r"\$\((?!\()", text)]
    return found + re.findall(r"`([^`]*)`", text)


def strip_data(command):
    """Remove comments and heredoc bodies.

    Returns the remaining command and the other texts to check as commands:
    substitutions inside double quotes or heredocs, and scripts fed to a shell.
    """
    command = command.replace("\\\n", "")
    kept, nested, pending = [], [], []
    quote, index, line_start = None, 0, 0
    while index < len(command):
        char = command[index]
        if quote:
            if char == quote:
                quote = None
            elif quote == '"' and char == "\\":
                kept.append(command[index:index + 2])
                index += 2
                continue
            elif quote == '"' and (command.startswith("$(", index) or char == "`"):
                start = index + (2 if char == "$" else 1)
                end = closing(command, start) if char == "$" else command.index("`", start)
                nested.append(command[start:end])
                kept.append(command[index:end + 1])
                index = end + 1
                continue
        elif char == "\\":
            kept.append(command[index:index + 2])
            index += 2
            continue
        elif char in "'\"":
            quote = char
        elif char == "#" and (index == 0 or command[index - 1] in " \t\n;&|("):
            end = command.find("\n", index)
            index = len(command) if end < 0 else end
            continue
        elif command.startswith("<<<", index):
            kept.append("<<<")
            index += 3
            continue
        elif command.startswith("<<", index):
            match = HEREDOC.match(command, index)
            if match:
                quoted = bool(match.group(2) or match.group(3))
                pending.append((match.group(4), quoted, bool(match.group(1))))
                index = match.end()
                continue
        elif char == "\n" and pending:
            words = re.split(r"[\s;&|()]+", "".join(kept)[line_start:])
            to_shell = any(os.path.basename(word) in SHELLS for word in words)
            index += 1
            for delimiter, quoted, dashed in pending:
                body = []
                while index < len(command):
                    end = command.find("\n", index)
                    end = len(command) if end < 0 else end
                    line, index = command[index:end], end + 1
                    if (line.lstrip("\t") if dashed else line) == delimiter:
                        break
                    body.append(line)
                body = "\n".join(body)
                if to_shell:
                    nested.append(body)
                elif not quoted:
                    nested.extend(substitutions(body))
            pending = []
            kept.append("\n")
            line_start = len("".join(kept))
            continue
        kept.append(char)
        if char == "\n":
            line_start = len("".join(kept))
        index += 1
    return "".join(kept), nested


def segments(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=SEPARATORS)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    current = []
    for token in lexer:
        if token and all(char in SEPARATORS for char in token):
            if current:
                yield current
            current = []
        else:
            current.append(token)
    if current:
        yield current


def command_words(tokens):
    """Drop what may come before the program name."""
    while tokens and (tokens[0] in KEYWORDS or ASSIGNMENT.match(tokens[0])):
        tokens = tokens[1:]
    return tokens


# --- Git and gh --------------------------------------------------------------

GIT_READ = {"status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree", "ls-remote",
            "cat-file", "rev-parse", "rev-list", "merge-base", "describe", "shortlog", "name-rev",
            "for-each-ref", "show-ref", "check-ignore", "check-attr", "diff-tree", "count-objects",
            "version", "help"}
GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
LIST_BRANCH = {"-a", "-r", "-v", "-vv", "-av", "-avv", "-rv", "-l", "--list", "--all", "--remotes",
               "--verbose", "--show-current", "--sort", "--format", "--column", "--no-column",
               "--color", "--no-color", "--contains", "--no-contains", "--merged", "--no-merged",
               "--points-at"}
LIST_TAG = {"-l", "--list", "-n", "--sort", "--format", "--column", "--contains", "--no-contains",
            "--merged", "--no-merged", "--points-at"}
TAKES_PATTERN = {"-l", "--list", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at"}


def only_lists(args, allowed):
    flags = [a.split("=")[0] for a in args if a.startswith("-")]
    if any(f not in allowed and not re.fullmatch(r"-n\d+", f) for f in flags):
        return False
    return len(flags) == len(args) or bool(TAKES_PATTERN & set(flags))


def git_reads(sub, args):
    first = args[0] if args else ""
    positional = [a for a in args if not a.startswith("-")]
    if sub in GIT_READ:
        return not any(a == "--output" or a.startswith("--output=") for a in args)
    if sub == "branch":
        return only_lists(args, LIST_BRANCH)
    if sub == "tag":
        return only_lists(args, LIST_TAG)
    if sub == "remote":
        return first in ("", "-v", "--verbose", "show", "get-url")
    if sub == "config":
        writes = {"--add", "--unset", "--unset-all", "--replace-all", "--rename-section",
                  "--remove-section", "--edit", "-e"}
        if writes & set(args):
            return False
        reads = {"--get", "--get-all", "--get-regexp", "--list", "-l"}
        return bool(reads & set(args)) or first in ("get", "list") or len(positional) == 1
    if sub == "stash":
        return first in ("list", "show")
    if sub == "worktree":
        return first == "list"
    if sub == "submodule":
        return first in ("", "status")
    if sub == "reflog":
        return first not in ("expire", "delete", "drop")
    if sub == "symbolic-ref":
        return len(positional) == 1 and not {"-d", "--delete"} & set(args)
    return False


def check_git(args):
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in GIT_OPTIONS_WITH_VALUE else args[1:]
    if args and not git_reads(args[0], args[1:]):
        return f"`git {args[0]}` can change state; the `git` subagent does that"
    return None


GH_READ = {"pr": {"view", "diff", "checks", "list", "status"}, "issue": {"view", "list", "status"},
           "run": {"view", "list", "watch"}, "repo": {"view", "list"}, "release": {"view", "list"},
           "workflow": {"view", "list"}, "label": {"list"}, "cache": {"list"}, "auth": {"status"}}


def check_gh(args):
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in ("-R", "--repo") else args[1:]
    if not args or args[0] in ("search", "help", "version", "status"):
        return None
    if args[0] == "api":
        rest = " ".join(args[1:])
        method = re.search(r"(?:^| )(?:-X ?|--method[= ])(\w+)", rest)
        sends = re.search(r"(?:^| )(?:-[fF]|--field|--raw-field|--input)", rest)
        if "graphql" in rest or (method and method.group(1).upper() != "GET") or (sends and not method):
            return "`gh api` only with GET requests"
        return None
    if args[1:2] and args[1] in GH_READ.get(args[0], ()):
        if args[0] == "auth" and {"-t", "--show-token"} & set(args):
            return "printing the GitHub token"
        return None
    return f"`gh {' '.join(args[:2])}` is not a read-only gh command"


def check(command):
    command, nested = strip_data(command)
    for inner in nested:
        reason = check(inner)
        if reason:
            return reason
    for tokens in segments(command):
        tokens = command_words(tokens)
        if not tokens:
            continue
        # A wrapper runs one of its arguments: look at all of them.
        starts = range(len(tokens)) if os.path.basename(tokens[0]) in WRAPPERS else range(1)
        for index in starts:
            program, rest = os.path.basename(tokens[index]), tokens[index + 1:]
            reason = None
            if program == "git":
                reason = check_git(rest)
            elif program == "gh":
                reason = check_gh(rest)
            elif program == "eval":
                reason = check(" ".join(rest))
            elif program in SHELLS:
                reason = next(filter(None, (check(a) for a in rest if " " in a)), None)
            else:
                continue
            if reason:
                return reason
            break
    return None


# --- The user's browser (qa) -------------------------------------------------

BROWSERS = r"(?:Google Chrome|Chromium|Safari|Firefox|Microsoft Edge|Brave Browser|Arc)"
REAL_PROFILE = (r"Application\\? Support/(?:Google|Chromium|Microsoft\\? Edge|BraveSoftware|Firefox|Arc)"
                r"|Library/Safari|\.config/(?:google-chrome|chromium|microsoft-edge|BraveSoftware)"
                r"|\.mozilla/firefox|AppData[/\\]+Local[/\\]+(?:Google|Microsoft[/\\]+Edge)")
PERSISTENT = r"launchPersistentContext|launch_persistent_context|user-?data-?dir|user_data_dir"
INSTALLED_CHANNEL = r"(?:channel['\"]?\s*[:=]\s*|--channel[= ])['\"]?(?:chrome|msedge)"
BROWSER_RULES = (
    ("attaching to a running browser (CDP)",
     r"connectOverCDP|connect_over_cdp|--cdp-(?:endpoint|url)|cdpEndpoint|--remote-debugging-(?:port|pipe)"),
    ("driving a browser extension", r"--load-extension|(?:playwright|mcp)[^\n;|&]*\s--extension\b"),
    ("using a real browser profile", REAL_PROFILE),
    ("opening the user's browser",
     rf"/Applications/{BROWSERS}\.app|\bopen\b[^\n;|&]*-a\s*['\"]?{BROWSERS}"
     rf"|\bosascript\b[^\n]*{BROWSERS}|(?:^|[;&|\n]\s*)(?:xdg-)?open\s+['\"]?https?://"),
)
SEARCHES = {"grep", "rg", "ls", "wc"}


def check_browser(command):
    stripped, nested = strip_data(command)
    names = [os.path.basename(words[0]) for words in map(command_words, segments(stripped)) if words]
    # Searching the code for these words is not using them.
    if names and not nested and "<<" not in command and all(name in SEARCHES for name in names):
        return None
    for reason, pattern in BROWSER_RULES:
        if re.search(pattern, command):
            return reason
    if re.search(PERSISTENT, command) and re.search(INSTALLED_CHANNEL, command):
        return "launching an installed browser with a user profile"
    return None


# --- File paths --------------------------------------------------------------

JS = r"\.(?:[cm]?[jt]s|[jt]sx)"
TEST_FOLDERS = {"e2e", "test", "tests", "spec", "__tests__", "__fixtures__", "__mocks__"}
TEST_NAMES = re.compile(
    rf".+\.(?:test|spec|e2e){JS}|test_.+\.py|.+_test\.(?:py|go|rb)|conftest\.py|.+_spec\.rb")
CLASS_TESTS = re.compile(r".+Test\.(?:java|kt)")  # Case matters: `latest.java` is not a test.
TEST_CONFIG = re.compile(rf"(?:playwright(?:-ct)?|vitest|jest)\.config(?:{JS}|\.json)|pytest\.ini")
WORKFLOW_WORDS = {"test", "tests", "ci", "e2e", "playwright", "qa", "checks"}


def is_within(path, folder):
    return path.startswith(os.path.join(folder, ""))


def project_root(path, cwd):
    folder = os.path.dirname(path)
    while folder != os.path.dirname(folder):
        if os.path.exists(os.path.join(folder, ".git")):
            return folder
        folder = os.path.dirname(folder)
    return cwd if is_within(path, cwd) else None


def qa_may_write(parts, name):
    *folders, lower = parts
    if TEST_FOLDERS & set(folders) or folders[:1] == ["fixtures"]:
        return True
    if folders == [".github", "workflows"]:
        stem, extension = os.path.splitext(lower)
        return extension in (".yml", ".yaml") and bool(WORKFLOW_WORDS & set(re.split(r"[-_.]", stem)))
    return bool(TEST_NAMES.fullmatch(lower) or TEST_CONFIG.fullmatch(lower) or CLASS_TESTS.fullmatch(name))


def is_qa_area(parts):
    *folders, name = parts
    if "e2e" in folders or re.fullmatch(r".+\.e2e\..+|playwright\.config\..+", name):
        return True
    return any(top in ("tests", "test") and below in ("integration", "functional", "regression")
               for top, below in zip(folders, folders[1:]))


def check_path(role, path, cwd):
    if not (isinstance(path, str) and path and isinstance(cwd, str) and os.path.isabs(cwd)):
        raise ValueError("missing path or working directory")
    cwd = os.path.realpath(cwd)
    target = os.path.realpath(os.path.join(cwd, path))
    root = project_root(target, cwd)
    if role == "qa":
        # Another repository is not the project, even if it has a tests folder.
        started = os.environ.get("CLAUDE_PROJECT_DIR")
        homes = [cwd] + ([os.path.realpath(started)] if started else [])
        if not root or not any(root == home or is_within(root, home) or is_within(home, root) for home in homes):
            return "qa writes only inside the project"
    relative = os.path.relpath(target, root) if root else target.lstrip(os.sep)
    parts = relative.lower().split(os.sep)
    if role == "qa" and not qa_may_write(parts, os.path.basename(target)):
        return (f"qa writes only tests, fixtures, test configuration and test workflows, not {relative}; "
                "report what needs changing")
    if role == "coder" and os.path.lexists(target) and is_qa_area(parts):
        return f"{relative} belongs to QA; if the test is wrong, return it with the reason"
    return None


# --- Entry point -------------------------------------------------------------

def decide(role, payload):
    if role not in ("coder", "qa"):
        raise ValueError(f"unknown role {role!r}")
    tool, data = payload["tool_name"], payload["tool_input"]
    if tool == "Bash":
        command = data["command"]
        return check(command) or (check_browser(command) if role == "qa" else None)
    if tool in ("Edit", "Write", "NotebookEdit"):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        return check_path(role, data[key], payload["cwd"])
    raise ValueError(f"unexpected tool {tool!r}")


def main():
    try:
        reason = decide(sys.argv[1], json.load(sys.stdin))
    except Exception as error:  # Fail closed: an unreadable call is not allowed.
        reason = f"the call could not be checked ({error}); use a simpler command"
    if reason:
        print(f"Blocked by role_guard: {reason}. Do not work around it.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
