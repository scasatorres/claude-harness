"""PreToolUse guard for the `pr-reviewer` subagent: read-only commands, no user secrets.

Reads the hook payload on stdin. Exit 0 allows the call, exit 2 blocks it.
For Bash this is an allowlist: whatever it does not recognise is blocked.

Bash and Read may not reach, after resolving `~`, `..`, `cd`, globs and symlinks:
- anything in a hidden file or folder directly under the home directory, or in ~/Library
- `.env` files, except examples such as `.env.example`
- /proc and /.vol, and the environment through jq
The exception is this session's `tool-results` folder, where Claude Code keeps long
command outputs. A repository that lives in a hidden home folder stays readable if
the session runs inside it, unless that folder usually holds credentials.

This lowers the risk, it is not a sandbox. Other files stay readable, including
secrets kept in ordinary folders, and so does whatever Git already tracks (a
committed `.env` through `git show` or `git grep`). `git` and `gh` use the user's
credentials. It trusts the shell to have default glob options.
"""
import fnmatch
import json
import os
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
              "--upload-pack", "--exec-path", "--exec", "--no-index", "--contents",
              "--pathspec-from-file", "--ignore-revs-file")
REF = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*\Z")


GLOB = "*?["
# Home folders that hold credentials: no repository inside them is an exception.
SECRET_HOMES = {".ssh", ".aws", ".config", ".codex", ".claude", ".gnupg", ".netrc", ".docker", ".kube"}
ENV_EXAMPLES = (".example", ".sample", ".template", ".dist")
# `$ ENV` is valid jq, so `ENV` alone counts; `.env` and `"env"` are just data.
JQ_UNSAFE = re.compile(r'''(?<![\w."])(?:ENV|__loc__)(?!\w)|(?<![\w."$])(?:env|import|include)(?!\w)''')


def is_env_file(name):
    name = name.casefold()
    if name.endswith(ENV_EXAMPLES):
        return False
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def stat_of(path):
    try:
        return os.stat(path)
    except OSError:
        return None


def ancestors(path):
    """The path and every folder above it."""
    while True:
        yield path
        parent = os.path.dirname(path)
        if parent == path:
            return
        path = parent


def inside(path, folder):
    """By inode, so that letter case and alternative mount paths do not matter."""
    target = stat_of(folder)
    return target is not None and any(
        found is not None and os.path.samestat(found, target) for found in map(stat_of, ancestors(path)))


class Files:
    """Decides which files a call may reach. Paths that do not exist reveal nothing."""

    def __init__(self, payload):
        cwd = payload.get("cwd") or os.getcwd()
        self.home = os.path.realpath(os.path.expanduser("~"))
        self.cwds = [cwd]
        transcript = payload.get("transcript_path")
        self.results = os.path.join(os.path.splitext(transcript)[0], "tool-results") if transcript else None
        self.repo = self.hidden_repo(os.path.realpath(cwd))
        above_home = [found for found in map(stat_of, ancestors(self.home)) if found]
        self.hidden = []
        for name in os.listdir(self.home):
            if name.startswith(".") or name.casefold() == "library":
                found = stat_of(os.path.join(self.home, name))
                # A link to /dev/null or to a parent of home would block everything.
                if found and not os.path.samestat(found, os.stat(os.devnull)) \
                        and not any(os.path.samestat(found, other) for other in above_home):
                    self.hidden.append(found)

    def hidden_repo(self, cwd):
        """The session's repository when it lives in a hidden home folder."""
        for folder in ancestors(cwd):
            if os.path.exists(os.path.join(folder, ".git")):
                parts = os.path.relpath(folder, self.home).split(os.sep)
                if parts[0].startswith(".") and parts[0] not in (".", "..") and parts[0] not in SECRET_HOMES:
                    return folder
                return None
        return None

    def under_hidden_home(self, path):
        for folder in ancestors(path):
            found = stat_of(folder)
            if found and any(os.path.samestat(found, other) for other in self.hidden):
                return True
            parent, name = os.path.split(folder)
            if name.startswith(".") or name.casefold() == "library":
                above = stat_of(parent)
                if above and os.path.samestat(above, os.stat(self.home)):
                    return True
        return False

    def check_path(self, path):
        """Check an absolute path, both as written and with links resolved."""
        real = os.path.realpath(path)
        forms = (os.path.normpath(path), real)
        for form in forms:
            if form.split(os.sep)[1].casefold() in ("proc", ".vol"):
                raise Blocked(f"{form} is not readable")
        if not os.path.lexists(path) or real == os.devnull:
            return
        for form in forms:
            if not os.path.isdir(path) and is_env_file(os.path.basename(form)):
                raise Blocked(f"{path} looks like a secrets file (.env)")
        if self.results and inside(real, self.results):
            return
        if self.repo and inside(real, self.repo):
            return
        if any(self.under_hidden_home(form) for form in forms):
            raise Blocked(f"{path} is in a hidden or private folder of the user's home")

    def expand(self, text, mask):
        """The words the shell would make of this one."""
        if mask.startswith("="):
            raise Blocked("`=` expansion")
        if mask.startswith("~"):
            if text != "~" and not text.startswith("~/"):
                raise Blocked("only `~` and `~/` expansions")
        value_starts = text.find("=~") + 1
        if text == "~" or text.startswith("~/"):
            text, mask = self.home + text[1:], "_" * len(self.home) + mask[1:]
        elif value_starts:
            text = text[:value_starts] + self.home + text[value_starts + 1:]
            mask = "_" * len(text)
        if not set(GLOB) & set(mask):
            return [text]
        if "**" in mask:
            raise Blocked("recursive globs")
        matches = []
        for cwd in self.cwds:
            found = [os.sep] if os.path.isabs(text) else [cwd]
            for part in [p for p in text.split(os.sep) if p]:
                if set(GLOB) & set(part):
                    # Hidden names are matched too, in case the shell is set to do so.
                    found = [os.path.join(folder, name) for folder in found if os.path.isdir(folder)
                             for name in os.listdir(folder) if fnmatch.fnmatch(name.casefold(), part.casefold())]
                else:
                    found = [os.path.join(folder, part) for folder in found]
                if len(found) > 2000:
                    raise Blocked("the glob matches too many files; name them")
            matches += found
        return matches

    def read(self, text, mask=None):
        if text in ("", "-"):
            return
        for word in self.expand(text, "_" * len(text) if mask is None else mask):
            for cwd in self.cwds:
                self.check_path(os.path.join(cwd, word))

    def change_directory(self, words):
        words = [w for w in words if w[0] not in ("-L", "-P", "--")]
        if len(words) > 1 or (words and words[0][0].startswith(("-", "+"))):
            raise Blocked("only `cd` with one folder")
        text, mask = words[0] if words else (self.home, "_" * len(self.home))
        targets = self.expand(text, mask)
        search = [f for f in os.environ.get("CDPATH", "").split(os.pathsep) if f]
        added = [os.path.join(cwd, target) for target in targets for cwd in self.cwds + search]
        for target in added:
            self.check_path(target)
        # Both are kept: the change may fail or happen in a subshell.
        self.cwds = list(dict.fromkeys(self.cwds + added))
        if len(self.cwds) > 32:
            raise Blocked("too many directory changes")


def short_cluster(word):
    return len(word) > 1 and word[0] == "-" and word[1] != "-"


def long_option(word, names):
    """True for the option or an abbreviation of it."""
    name = word.split("=")[0]
    return len(name) > 3 and name.startswith("--") and any(option.startswith(name) for option in names)


def check_jq_filter(program):
    if JQ_UNSAFE.search(program):
        raise Blocked("jq may not read the environment or load modules")


def split_operands(words):
    """Return (options, operands), honouring `--`."""
    options, operands = [], []
    for index, word in enumerate(words):
        if word[0] == "--":
            return options, operands + words[index + 1:]
        (options if len(word[0]) > 1 and word[0].startswith("-") else operands).append(word)
    return options, operands


def check_jq(words, files):
    operands, index = [], 0
    while index < len(words):
        word = words[index][0]
        index += 1
        if long_option(word, ("--from-file", "--slurpfile", "--rawfile", "--argfile", "--library-path",
                              "--run-tests")) or (short_cluster(word) and set("fL") & set(word)):
            raise Blocked("jq options that read other files")
        if word in ("--arg", "--argjson"):
            index += 2
        elif word == "--indent":
            index += 1
        elif not (len(word) > 1 and word.startswith("-")):
            operands.append(words[index - 1])
    if operands:
        check_jq_filter(operands[0][0])
    for text, mask in operands[1:]:
        files.read(text, mask)


def check_grep(words, files):
    operands, pattern_given, index = [], False, 0
    while index < len(words):
        text = words[index][0]
        index += 1
        if text == "--":
            operands += words[index:]
            break
        if not (len(text) > 1 and text.startswith("-")):
            operands.append(words[index - 1])
            continue
        short, name, value = short_cluster(text), text.split("=")[0], text.partition("=")[2]
        # The first `e` or `f` of a cluster takes the rest of it, or the next word, as its value.
        taker = next((i for i, c in enumerate(text) if i and c in "ef"), None) if short else None
        if long_option(text, ("--recursive", "--dereference-recursive", "--directories")) \
                or (short and set("rRd") & set(text[:taker])):
            raise Blocked("recursive grep; use `git grep`")
        pattern = long_option(text, ("--regexp",)) or (taker and text[taker] == "e")
        reads = long_option(text, ("--file", "--exclude-from")) or (taker and text[taker] == "f")
        pattern_given = pattern_given or bool(pattern) or name.startswith("--fi") or (reads and short)
        if taker:
            value = text[taker + 1:]
        if (pattern or reads) and not value and index < len(words):
            value = words[index][0]
            index += 1
        if reads:
            files.read(value)
    for text, mask in operands if pattern_given else operands[1:]:
        files.read(text, mask)


def check_filter(name, words, files):
    if name == "cd":
        return files.change_directory(words)
    if name == "jq":
        return check_jq(words, files)
    if name == "grep":
        return check_grep(words, files)
    if name == "tr":
        return None
    options, operands = split_operands(words)
    if name == "echo":  # Only a glob reveals anything: the names it matches.
        operands = [(text, mask) for text, mask in words if set(GLOB) & set(mask)]
    for text, _ in options:
        if name == "wc" and long_option(text, ("--files0-from",)):
            raise Blocked("wc --files0-from")
        if name == "ls" and (long_option(text, ("--recursive",)) or (short_cluster(text) and "R" in text)):
            raise Blocked("recursive ls; use `git ls-files`")
    if name == "ls" and not operands:
        operands = [(".", "_")]
    for text, mask in operands:
        files.read(text, mask)


def check_git(args, files):
    folder = None
    while args[:1] == ["-C"]:
        if len(args) > 1:
            folder = os.path.join(folder or "", os.path.expanduser(args[1]))
        args = args[2:]
    if folder:
        files.read(folder)
        files.cwds = list(dict.fromkeys(os.path.join(cwd, folder) for cwd in files.cwds))
    if not args or args[0] not in GIT_READ:
        raise Blocked("only read-only git subcommands, with no global option other than -C")
    sub, args = args[0], args[1:]

    if sub == "fetch":
        if args[:1] == ["--quiet"]:
            args = args[1:]
        if len(args) != 2 or args[0] != "origin" or not REF.match(args[1]):
            raise Blocked("fetch only as `git fetch [--quiet] origin <ref or pull/N/head>`")
        return

    unsafe = GIT_UNSAFE + {"cat-file": ("--filters",), "grep": ("--untracked",)}.get(sub, ())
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
        if sub == "blame" and short_cluster(arg) and "S" in arg:
            raise Blocked("git blame -S reads any file")
    # `git diff` and `git grep` can read files outside any repository.
    for arg in args:
        values = [arg]
        if arg.startswith("-"):
            values = [arg.split("=", 1)[1]] if "=" in arg else []
            if sub == "grep" and short_cluster(arg) and "f" in arg:
                values.append(arg.split("f", 1)[1])
        for value in values:
            files.read(os.path.expanduser(value))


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
    for index, arg in enumerate(args):
        # gh runs its own jq, which can read the environment too.
        if arg.split("=")[0] == "--jq" or (short_cluster(arg) and "q" in arg):
            value = arg.split("=", 1)[1] if arg.startswith("--") and "=" in arg else \
                ("" if arg.startswith("--") else arg.split("q", 1)[1])
            check_jq_filter(value or "".join(args[index + 1:index + 2]))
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


def check(command, files):
    for words in parse(command):
        if any(has_brace_expansion(mask) for _, mask in words):
            raise Blocked("brace expansion; quote the braces")
        name = words[0][0]
        if name in CHECKED:
            # A file name matched by a leading glob could be read as an option.
            if any(mask[:1] in ("*", "?", "[") or (mask[:1] == "-" and set("*?[") & set(mask))
                   for _, mask in words[1:]):
                raise Blocked("unquoted glob in a git or gh argument; quote it")
            if any(mask[:1] == "~" and text != "~" and not text.startswith("~/") for text, mask in words[1:]):
                raise Blocked("only `~` and `~/` expansions")
            args = [text for text, _ in words[1:]]
            if name == "git":
                cwds = files.cwds
                check_git(args, files)
                files.cwds = cwds  # `-C` only applies to its own command.
            else:
                check_gh(args)
        elif name in FILTERS:
            check_filter(name, words[1:], files)
        else:
            raise Blocked(f"`{name}` is not on the read-only allowlist")


def check_call(payload):
    tool, request = payload.get("tool_name", "Bash"), payload["tool_input"]
    files = Files(payload)
    if tool == "Bash":
        check(request["command"], files)
    elif tool == "Read":
        path = request["file_path"]
        if not isinstance(path, str) or not path:
            raise Blocked("no file path")
        files.read(os.path.expanduser(path))
    else:
        raise Blocked(f"unexpected tool {tool}")


def main():
    try:
        check_call(json.load(sys.stdin))
    except Exception as error:  # Fail closed: an unreadable call is not allowed.
        print(f"Blocked by review_guard: {error}. Do not work around it; "
              "use a simple read-only command or report what you could not check.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
