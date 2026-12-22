"""PreToolUse guard for the `pr-reviewer` subagent: only read-only commands pass.

Reads the hook payload on stdin. Exit 0 allows the command, exit 2 blocks it.
This is an allowlist: whatever it does not recognise is blocked. It protects
against writing and running code, not against reading files.
"""
import json
import re
import sys

BLANKS = " \t"
# A `$` followed by one of these expands to something this guard cannot see.
EXPANDS = re.compile(r"""[A-Za-z0-9_{(\['"@*#?$!~=^+-]""")
# Stands for a quoted or escaped character in a word's mask.
QUOTED = "_"


class Blocked(Exception):
    pass


def parse(command):
    """Split into segments of (text, mask) words. The mask hides quoted characters."""
    if not isinstance(command, str):
        raise Blocked("the command is not text")
    if any(ord(c) < 32 and c not in "\t\n" for c in command):
        raise Blocked("control characters")

    segments, words = [], []
    text, mask, quote = None, "", None
    redirect = False  # the next word is the target of an output redirection
    index, length = 0, len(command)

    def add(char, shown):
        nonlocal text, mask
        text = (text or "") + char
        mask += shown

    def end_word():
        nonlocal text, mask, redirect
        if text is not None:
            if redirect:
                if text != "/dev/null":
                    raise Blocked("output redirection to a file")
                redirect = False
            else:
                words.append((text, mask))
        text, mask = None, ""

    def end_segment():
        nonlocal words
        end_word()
        if redirect:
            raise Blocked("incomplete redirection")
        if words:
            segments.append(words)
        words = []

    while index < length:
        char = command[index]
        following = command[index + 1:index + 2]
        if quote == "'":
            if char == "'":
                quote = None
            else:
                add(char, QUOTED)
        elif char == "\\":
            if not following:
                raise Blocked("trailing backslash")
            # A joined line could spell an expansion that is not visible here.
            if following == "\n" and (quote or (text or "").endswith("$")):
                raise Blocked("line continuation inside quotes or after `$`")
            if following != "\n":
                if quote == '"' and following not in '$`"\\':
                    add(char, QUOTED)
                add(following, QUOTED)
            index += 1
        elif char == "`":
            raise Blocked("command substitution")
        elif char == "$":
            # Inside double quotes, `$"` is a literal dollar that closes the string.
            if EXPANDS.match(following) and not (quote == '"' and following == '"'):
                raise Blocked("variables and command substitution")
            add(char, QUOTED)
        elif quote == '"':
            if char == '"':
                quote = None
            else:
                add(char, QUOTED)
        elif char in "'\"":
            quote = char
            add("", "")
        elif char in BLANKS:
            end_word()
        elif char in "()":
            raise Blocked("subshells, process substitution and parentheses")
        elif char == "<":
            raise Blocked("input redirection and heredocs")
        elif char == "#" and text is None:
            raise Blocked("comments")
        elif char == ">" or (char == "&" and following == ">"):
            if char == "&":
                index += 1
            elif text == mask == "2" and command[index + 1:index + 3] == "&1":
                after = command[index + 3:index + 4]
                if after and after not in BLANKS + "\n;|&":
                    raise Blocked("output redirection")
                text, mask = None, ""
                index += 3
                continue
            if text is not None and text == mask and text.isdigit():
                text, mask = None, ""  # file descriptor, as in 2>/dev/null
            end_word()
            if redirect:
                raise Blocked("incomplete redirection")
            redirect = True
            if command[index + 1:index + 2] == ">":
                index += 1
            if command[index + 1:index + 2] in ("&", "|", "!"):
                raise Blocked("output redirection")
        elif char == "&":
            if following != "&":
                raise Blocked("background execution")
            end_segment()
            index += 1
        elif char in ";|\n":
            end_segment()
            if char == "|" and following in ("|", "&"):
                index += 1
        else:
            add(char, char)
        index += 1

    if quote:
        raise Blocked("unterminated quote")
    end_segment()
    return segments


def has_brace_expansion(mask):
    stack = []  # one flag per open brace: does it expand?
    for index, char in enumerate(mask):
        if char == "{":
            stack.append(False)
        elif char == "}" and stack:
            if stack.pop():
                return True
        elif stack and (char == "," or mask.startswith("..", index)):
            stack[-1] = True
    return False


GIT_READ = {"status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree",
            "cat-file", "rev-parse", "merge-base", "fetch"}
# Options that write files or run programs. Git accepts abbreviations of them.
GIT_UNSAFE = ("--output", "--ext-diff", "--textconv", "--open-files-in-pager",
              "--upload-pack", "--exec-path", "--exec")
REF = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*\Z")


def check_git(args):
    while args[:1] == ["-C"]:
        args = args[2:]
    if not args or args[0] not in GIT_READ:
        raise Blocked("only read-only git subcommands, with no global option other than -C")
    sub, args = args[0], args[1:]

    if sub == "fetch":
        if args[:1] == ["--quiet"]:
            args = args[1:]
        if len(args) != 2 or args[0] != "origin" or not REF.match(args[1]):
            raise Blocked("fetch only as `git fetch [--quiet] origin <ref or pull/N/head>`")
        return

    unsafe = GIT_UNSAFE + (("--filters",) if sub == "cat-file" else ())
    for arg in args:
        name = arg.split("=")[0]
        # `--text` is a real diff option, not an abbreviation of --textconv.
        if len(name) > 2 and name.startswith("--") and name != "--text":
            if any(option.startswith(name) for option in unsafe):
                raise Blocked(f"git option {name} writes files or runs programs")
        if sub == "grep" and arg.startswith("-") and not arg.startswith("--"):
            for letter in arg[1:]:
                if letter == "O":
                    raise Blocked("git grep -O runs a program")
                if letter in "efmABC":  # the rest of the cluster is its value
                    break


API_SWITCHES = {"--paginate", "--slurp", "--include", "-i", "--silent"}
API_VALUES = {"--jq", "-q", "--template", "-t", "--header", "-H", "--preview", "-p"}
API_HEADERS = ("accept:", "x-github-api-version:")


def check_api(args):
    endpoints = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if not arg.startswith("-"):
            endpoints.append(arg)
            continue
        name, separator, value = arg.partition("=")
        if arg in API_SWITCHES:
            continue
        if name not in API_VALUES:
            raise Blocked(f"gh api flag {name}; only GET requests")
        if not separator:
            if index >= len(args):
                raise Blocked(f"gh api flag {name} without a value")
            value = args[index]
            index += 1
        if name in ("--header", "-H") and not value.strip().lower().startswith(API_HEADERS):
            raise Blocked("gh api headers other than Accept and X-GitHub-Api-Version")
    if len(endpoints) != 1:
        raise Blocked("gh api needs exactly one endpoint")
    endpoint = endpoints[0]
    parts = [p for p in endpoint.split("?")[0].lower().split("/") if p not in ("", ".")]
    if "://" in endpoint or ".." in parts or parts[:1] in ([], ["graphql"]):
        raise Blocked("gh api endpoint: no URLs, no `..` and no graphql")


GH_READ = {"pr": {"view", "diff", "checks", "list"}, "run": {"view", "list"}, "repo": {"view"}}


def check_gh(args):
    if args[:1] == ["api"]:
        return check_api(args[1:])
    if len(args) < 2 or args[1] not in GH_READ.get(args[0], ()):
        raise Blocked("only gh pr view|diff|checks|list, run view|list, repo view and api")
    for arg in args[2:]:
        short_web = arg.startswith("-") and not arg.startswith("--") and "w" in arg.split("=")[0]
        # `-w` opens a browser, except in `gh run list`, where it is --workflow.
        if arg.split("=")[0] == "--web" or (short_web and args[:2] != ["run", "list"]):
            raise Blocked("opening a browser")


FILTERS = {"head", "tail", "wc", "grep", "cut", "tr", "jq", "cat", "ls", "echo", "cd"}
CHECKED = {"git": check_git, "gh": check_gh}


def check(command):
    for words in parse(command):
        if any(has_brace_expansion(mask) for _, mask in words):
            raise Blocked("brace expansion; quote the braces")
        name = words[0][0]
        if name in CHECKED:
            # A file name matched by a leading glob could be read as an option.
            if any(mask[:1] in ("*", "?", "[") or (mask[:1] == "-" and set("*?[") & set(mask))
                   for _, mask in words[1:]):
                raise Blocked("unquoted glob in a git or gh argument; quote it")
            CHECKED[name]([text for text, _ in words[1:]])
        elif name not in FILTERS:
            raise Blocked(f"`{name}` is not on the read-only allowlist")


def main():
    try:
        check(json.load(sys.stdin)["tool_input"]["command"])
    except Exception as error:  # Fail closed: an unreadable command is not allowed.
        print(f"Blocked by review_guard: {error}. Do not work around it; "
              "use a simple read-only command or report what you could not check.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
