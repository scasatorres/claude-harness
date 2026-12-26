"""PreToolUse guard for every session: changes to main or master need the user.

Commits and pushes, `gh pr merge`, `gh api` calls that write to branch
protection, rulesets, the refs of main or master, merges, pull request merges,
repository contents, the repository itself or those GraphQL mutations, and
`gh repo delete` or `gh repo edit` with --visibility or --default-branch.

Reads the hook payload on stdin and prints a permission decision: `ask` for one
protected operation, `deny` for several in one command, nothing otherwise. A
protected operation that cannot be analysed is asked about, never let through.
The automatic commit and push of the configured vault are exempt.

The folder of `git -C` and `cd` may be a quoted variable, `"$V"`, only if V is
assigned a literal absolute path at the start of the command and nothing else in
it can change V: see `literal_variables`.

Limits: the usual spellings only. An alias, a script that runs Git or gh, a
request with another program (curl) or `git update-ref` are not detected. Of
`gh api`, only the writes listed above: others, such as setting a secret or
triggering a workflow, pass. A GraphQL query is
recognised by the names of its mutations. A substitution inside a word of a read
is taken as part of that word, although unquoted its output could add options. When the branch, the destination or
the request cannot be worked out, it asks.
"""
import sys

RAW = None  # The payload. It stays None if it cannot be read.
if __name__ == "__main__":
    try:
        RAW = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    except Exception:
        pass
    # Leave before the slow imports when the command names neither program: it runs on every Bash call.
    start = -1 if RAW is None else RAW.find('"command"')
    if start >= 0 and "git" not in RAW[start:] and "gh" not in RAW[start:]:
        sys.exit(0)

import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import unquote

PROTECTED = ("main", "master")
# Subcommands that create commits on the current branch.
COMMITS = ("commit", "cherry-pick", "revert", "am", "merge", "pull")
MENTIONS = re.compile(
    r"\bgit\b.*\b(?:commit|push|merge|pull|cherry-pick|revert|am)\b"
    r"|\bgh\b.*(?:\bpr\b.*\bmerge\b|\bapi\b|\brepo\b.*\b(?:edit|delete)\b)", re.S)
# Options of `gh api` that take a value, by their short letter.
API_SHORT = {"X": "--method", "f": "--raw-field", "F": "--field", "H": "--header", "q": "--jq",
             "t": "--template", "p": "--preview"}
API_VALUES = {*API_SHORT.values(), "--input", "--hostname", "--cache"}
# GraphQL mutations that change a branch, merge or change what protects one.
MUTATIONS = re.compile(
    r"\b(?:(?:create|update|delete)(?:BranchProtectionRule|RepositoryRuleset)|createRef|updateRefs?|deleteRef"
    r"|mergePullRequest|mergeBranch|createCommitOnBranch|enablePullRequestAutoMerge|enqueuePullRequest)\b")
# Long and short options whose value is the next word: it is data, not an option.
VALUES = {"commit": ({"--message", "--file", "--author", "--date", "--template", "--trailer",
                      "--reuse-message", "--reedit-message", "--fixup", "--squash"}, "mFCct"),
          "merge": ({"--message", "--file", "--strategy", "--strategy-option", "--into-name"}, "mFsX"),
          "pull": ({"--strategy", "--strategy-option"}, "sX"),
          "cherry-pick": ({"--mainline", "--strategy", "--strategy-option"}, "mXS"),
          "revert": ({"--mainline", "--strategy", "--strategy-option"}, "mXS"),
          "push": ({"--push-option", "--receive-pack", "--exec", "--repo"}, "o")}
GIT_ENV = re.compile(r"(?:GIT_DIR|GIT_WORK_TREE|GIT_COMMON_DIR)=")
GIT_CONFIG_ENV = re.compile(r"(?:GIT_CONFIG\w*|HOME|XDG_CONFIG_HOME)=")
CONDITIONALS = {"if", "while", "until", "for", "case"}
# Long options of push that change where it goes: Git accepts them abbreviated.
PUSH_LONG = ("--all", "--branches", "--delete", "--mirror", "--prune", "--force", "--force-with-lease",
             "--repo", "--push-option", "--receive-pack", "--exec")
# Configuration that changes where a push goes.
PUSH_CONFIG = re.compile(r"(?:push|remote|branch|url|include|includeif)\.", re.I)
# Quoted as one word, these can only be the current branch.
CURRENT_BRANCH = ("$(git branch --show-current)", "$(git rev-parse --abbrev-ref HEAD)")
BRACES = re.compile(r"\$\{|\{[^{}]*(?:,|\.\.)[^{}]*\}")
# `NAME=value` and the separator that makes it last for the rest of the command.
# Not `&&`: a later `&` would send the whole chain, assignment included, to a subshell.
LITERAL = re.compile(r"""[ \t\n]*([A-Z][A-Z0-9_]*)=(?:"(/[^"$`\\!\n]*)"|'(/[^'\\\n]*)'|(/[\w./-]*))[ \t]*[;\n]""")
# Names that the shell changes on its own or gives a meaning to.
SHELL_NAMES = re.compile(
    r"(?:BASH|ZSH|GIT_)\w*|PWD|OLDPWD|DIRSTACK|HOME|IFS|RANDOM|SRANDOM|SECONDS|LINENO|EPOCH\w+|E?[UG]ID|PPID|SHLVL"
    r"|HISTCMD|COLUMNS|LINES|FUNCNAME|PIPESTATUS|GROUPS|SHELLOPTS|USERNAME|ERRNO|OPTIND|OPTARG|REPLY|TTYIDLE")
# The only programs a command with those variables may run: none can change one.
HARMLESS = {"git", "cd", "echo", "true", "head", "tail"}
QUERY_TIMEOUT = 2  # Seconds for one Git query.
BUDGET = 6  # Seconds for all of them: a hook that times out lets the command through.


class Unknown(Exception):
    """The repository or the branch cannot be worked out."""


def options(sub, args):
    """Split the arguments of a subcommand into options, {name: value}, and the rest."""
    long_values, short_values = VALUES.get(sub, (set(), ""))
    found, rest, index = {}, [], 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            rest.extend(args[index:])
            break
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if sub == "push" and len(name) > 2 and name not in PUSH_LONG:
                name = next((full for full in PUSH_LONG if full.startswith(name)), name)
            if name in long_values and not equals:
                value, index = "".join(args[index:index + 1]), index + 1
            found[name] = value
        elif arg.startswith("-") and len(arg) > 1:
            for position, letter in enumerate(arg[1:], 1):
                value = ""
                if letter in short_values:
                    value = arg[position + 1:]
                    if not value:
                        value, index = "".join(args[index:index + 1]), index + 1
                found["-" + letter] = value
                if letter in short_values:
                    break
        else:
            rest.append(arg)
    return found, rest


def dynamic(word):
    """Whether the shell may change the word, so its value is not known."""
    return "$" in word or "`" in word or bool(BRACES.search(word))


def fed_arguments(before, args):
    """The arguments after xargs or parallel, and whether it appends more.

    Where it replaces a mark instead, the mark becomes `$_`, an unknown value.
    """
    names = [os.path.basename(word) for word in before]
    start = next((i for i, name in enumerate(names) if name in ("xargs", "parallel")), None)
    if start is None:
        return args, False
    options = before[start + 1:]
    mark = "{}" if names[start] == "parallel" else None
    for index, option in enumerate(options):
        if option in ("-I", "-J"):
            mark = "".join(options[index + 1:index + 2])
        elif option.startswith(("-I", "-J")):
            mark = option[2:]
        elif option in ("-i", "--replace"):
            mark = "{}"
        elif option.startswith("--replace="):
            mark = option.partition("=")[2]
    if mark and any(mark in arg for arg in args):
        return [arg.replace(mark, "$_") for arg in args], False
    return args, True


def closing(text, start, quoted):
    """Index of the parenthesis that closes a `$(` whose content starts at `start`, skipping quoted ones.

    `quoted` matches a substitution inside double quotes, as `strip_data` does: it
    may still hold a heredoc, whose quotes are not quotes.
    """
    depth, quote, index = 1, None, start
    while index < len(text):
        char = text[index]
        if char == "\\" and quote != "'":
            index += 2
            continue
        if quote == '"' and text.startswith("$(", index):  # It has its own quotes.
            index = quoted(text, index + 2)
        elif quote:
            quote = None if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in "()":
            depth += 1 if char == "(" else -1
            if not depth:
                return index
        index += 1
    raise ValueError("unterminated command substitution")


def api_request(args):
    """The positional words and the (option, value) pairs of a `gh api` call."""
    positional, found, index = [], [], 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
        elif arg.startswith("-") and len(arg) > 1:
            body = arg[1:].lstrip("i")  # `-i` takes no value and may lead a cluster.
            name = API_SHORT.get(body[:1])
            if not name:
                continue
            value = body[1:]
            equals, value = value[:1] == "=" or bool(value), value[1:] if value[:1] == "=" else value
        else:
            positional.append(arg)
            continue
        if name in API_VALUES and not equals:
            value, index = "".join(args[index:index + 1]), index + 1
        found.append((name, value))
    return positional, found


def graphql_writes(fields, from_file):
    """Whether a GraphQL request may run one of the MUTATIONS."""
    queries = [(name, value.partition("=")[2]) for name, value in fields if value.startswith("query=")]
    if from_file:
        return True
    for name, query in queries:
        # `$name` is a GraphQL variable; these other forms come from the shell.
        if query.startswith("$") or "$(" in query or "${" in query or "`" in query:
            return True
        if (name == "--field" and query.startswith("@")) or MUTATIONS.search(query):
            return True
    return False


def api_write(args):
    """What a `gh api` call may change that needs the user, or None."""
    positional, found = api_request(args)
    fields = [(name, value) for name, value in found if name in ("--field", "--raw-field")]
    from_file = any(name == "--input" for name, _ in found)
    methods = [value for name, value in found if name == "--method"]
    method = methods[-1].upper() if methods else "POST" if fields or from_file else "GET"
    endpoint = positional[0] if positional else ""
    unclear = "una llamada a gh api que no se puede comprobar"
    hidden_option = any(a.startswith("--") and dynamic(a.partition("=")[0]) or re.match(r"-i*[$`]", a)
                        for a in args)
    if hidden_option or len(positional) > 1 and any(map(dynamic, positional)) or endpoint.startswith(("$", "`")):
        return unclear  # The variable may add any option.
    path = re.sub(r"^[a-z]+://[^/]+/", "", endpoint, flags=re.I).partition("?")[0]
    parts = [part for part in unquote(path).split("/") if part not in ("", ".")]
    if parts[:2] == ["api", "v3"]:
        parts = parts[2:]
    lower = [part.lower() for part in parts]
    what = f"escritura con gh api en {endpoint}"
    if lower in (["graphql"], ["api", "graphql"]):
        return what if graphql_writes(fields, from_file) else None
    if method in ("GET", "HEAD"):
        return None
    if "$" in method or "`" in method or dynamic(endpoint) or "{branch}" in endpoint or ".." in parts:
        return unclear
    if lower[:1] == ["orgs"]:
        return what if lower[2:3] == ["rulesets"] else None
    if (lower[:1], len(lower)) in ((["repos"], 3), (["repositories"], 2)):
        return what  # The repository itself: PATCH changes it, DELETE removes it.
    rest = lower[3:] if lower[:1] == ["repos"] else lower[2:] if lower[:1] == ["repositories"] else []
    if rest[:1] in (["rulesets"], ["contents"]) or rest in (["merges"], ["merge-upstream"], ["transfer"]):
        return what
    if rest[:1] == ["branches"] and ("protection" in rest or rest[-1] == "rename"):
        return what
    if rest[:1] == ["pulls"] and rest[2:] == ["merge"]:
        return what
    if rest[:2] != ["git", "refs"]:
        return None
    ref = "/".join(rest[2:])
    if not ref:  # Creating a ref: it is named in the body.
        refs = [value.partition("=")[2] for _, value in fields if value.startswith("ref=")]
        if from_file or not refs or dynamic(refs[-1]) or refs[-1].startswith("@"):
            return what
        ref = re.sub(r"^refs/", "", refs[-1])
    return what if ref in [f"heads/{name}" for name in PROTECTED] else None


def expand(base, path):
    """The folder that `path` names from `base`, or None if it cannot be known."""
    path = os.path.expanduser(path)
    if "$" in path or "`" in path or path == "-" or any(char in path for char in "*?["):
        return None
    if not os.path.isabs(path):
        if base is None:
            return None
        path = os.path.join(base, path)
    path = os.path.realpath(path)
    return path if os.path.isdir(path) else None


def literal_variables(command, shell):
    """{"$V": path} for the variables that surely hold that literal path.

    V must be assigned at the start of the command, so it runs once and in this
    shell, and be named nowhere else except as the whole word `"$V"` or `"${V}"`.
    Every command must be one of HARMLESS: `read`, `eval`, `source` and others set
    variables without naming them. No other expansion but `$(` may appear: zsh can
    assign one whose name it builds, as in `${(P)name::=value}`.
    """
    values, end = {}, 0
    while match := LITERAL.match(command, end):
        name, end = match.group(1), match.end()
        if name in values or SHELL_NAMES.fullmatch(name):
            return {}
        values[name] = next(filter(None, match.groups()[1:]))
    rest = command[end:].replace("\\\n", "")  # Not before: single quotes keep it.
    if not values or "((" in rest or "$[" in rest:
        return {}
    for tokens, _ in shell.pieces(shell.strip_data(rest)[0]):
        if tokens and tokens[0] not in HARMLESS:
            return {}
    literals, other = {}, rest
    for name in values:
        other = re.sub(rf'(?<![^ \t\n;&|])"(?:\${name}|\$\{{{name}\}})"(?![^ \t\n;&|])', "", other)
    if re.search(r"\$(?!\()", other):
        return {}
    for name, value in values.items():
        if not re.search(rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])", other):
            literals[f"${name}"] = literals[f"${{{name}}}"] = value
    return literals


def merged(*groups):
    result = []
    for state in (s for group in groups for s in group):
        if state not in result:
            result.append(state)
    return result


class Analyzer:
    """Walks a command keeping every folder and branch it may be in.

    A state is (folder or None, {repository: branch switched to in the command}).
    """

    def __init__(self, shell):
        self.shell = shell  # The role_guard module, for its shell parsing.
        self.deadline = time.monotonic() + BUDGET
        self.cache = {}
        self.operations = []  # One description for each protected operation.
        self.reconfigured = False  # The command may change the remotes of the vault.
        self.remapped = False  # The command may change the branch a push goes to.
        self.stdin_shell = False  # A shell reads commands that are not analysed.
        self.literals = {}  # See `literal_variables`: only the top-level command has them.

    # --- Git queries ---------------------------------------------------------

    def query(self, folder, *args):
        """Output of a Git query, or None if Git answers with status 1."""
        key = (folder, args)
        if key not in self.cache:
            left = self.deadline - time.monotonic()
            if left <= 0:
                raise Unknown("Git tarda demasiado")
            result = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True,
                                    errors="replace", timeout=min(left, QUERY_TIMEOUT))
            self.cache[key] = (result.returncode, result.stdout.strip())
        code, output = self.cache[key]
        if code > 1:
            raise Unknown("Git no responde sobre el repositorio")
        return output if code == 0 else None

    def repository(self, folder):
        if folder is None:
            raise Unknown("no se sabe en qué carpeta se ejecuta")
        try:
            return os.path.realpath(self.query(folder, "rev-parse", "--show-toplevel"))
        except Unknown:
            return folder

    def branch(self, state):
        """Current branch, or "" with a detached HEAD."""
        folder, switched = state
        key = self.repository(folder)
        if key in switched:
            if switched[key] is None:
                raise Unknown("no se sabe a qué rama cambia el comando")
            return switched[key]
        head = self.query(folder, "symbolic-ref", "-q", "HEAD")
        return head[len("refs/heads/"):] if head else ""

    def config(self, folder, name):
        return self.query(folder, "config", "--get", name)

    # --- The vault -----------------------------------------------------------

    def vault(self, folder):
        """The vault settings if `folder` is in the vault repository."""
        try:
            path = Path.home() / ".config" / "claude-harness" / "config.json"
            vault = json.loads(path.read_text(encoding="utf-8"))["vault"]
            return vault if os.path.realpath(vault["path"]) == self.repository(folder) else None
        except (OSError, ValueError, KeyError, TypeError, Unknown):
            return None

    def push_remote(self, state, remote):
        if remote:
            return remote
        folder, branch = state[0], self.branch(state)
        return (self.config(folder, f"branch.{branch}.pushRemote") or self.config(folder, "remote.pushDefault")
                or self.config(folder, f"branch.{branch}.remote") or "origin")

    def vault_push(self, state, remote):
        vault = self.vault(state[0])
        if not vault or not vault.get("auto_push_remote") or self.reconfigured:
            return False
        remote = self.push_remote(state, remote)
        urls = self.query(state[0], "remote", "get-url", "--push", "--all", remote)
        return urls == vault["auto_push_remote"]

    # --- Protected operations --------------------------------------------------

    def describe(self, what, state):
        return what + (f" (repositorio {self.repository(state[0])})" if state[0] else "")

    def commit(self, sub, args, state):
        found, _ = options(sub, args)
        if "--help" in found or "-h" in found:
            return None
        if sub in ("cherry-pick", "revert", "am", "merge") and "--abort" in found:
            return None
        if (sub in ("merge", "pull") and "--ff-only" in found
                and not {"--no-ff", "--ff", "--rebase", "-r"} & set(found)):
            return None
        # These only prepare the changes: the later `git commit` is what asks.
        # `--no-commit` alone still fast-forwards, which moves the branch.
        if (sub in ("merge", "pull") and "--commit" not in found
                and ("--squash" in found or {"--no-commit", "--no-ff"} <= set(found))):
            return None
        if sub in ("cherry-pick", "revert") and {"-n", "--no-commit"} & set(found):
            return None
        branch = self.branch(state)
        first = self.query(state[0], "rev-parse", "-q", "--verify", "HEAD") is None
        if (branch not in PROTECTED and not first) or (sub == "commit" and self.vault(state[0])):
            return None
        return self.describe(f"primer commit del repositorio, en la rama {branch}" if first
                             else f"{sub} en la rama {branch}", state)

    def push(self, args, state, same_folder=True):
        found, rest = options("push", args)
        if "--help" in found or "-h" in found:
            return None
        if same_folder:  # With `-C`, the substitution would read another repository.
            rest = ["HEAD" if arg in CURRENT_BRANCH else arg for arg in rest]
        if any(BRACES.search(arg) for arg in rest):
            raise Unknown("el shell puede convertir un argumento en otra rama")
        remote = found.get("--repo") or (rest[0] if rest else None)
        refspecs = rest if found.get("--repo") else rest[1:]
        if remote and ("$" in remote or "`" in remote) and not refspecs:
            raise Unknown("el remoto y la rama vienen de una variable")
        colonless = []  # Branches pushed without saying where to.
        destination = None
        destructive = bool({"--delete", "-d", "--mirror", "--all", "--branches", "--prune",
                            "--force", "-f", "--force-with-lease"} & set(found))
        if {"--all", "--mirror", "--branches"} & set(found):
            destination = "todas las ramas"
        index = 0
        while index < len(refspecs) and not destination:
            spec = refspecs[index]
            index += 1
            if spec == "tag":
                index += 1
                continue
            destructive = destructive or spec.startswith(("+", ":"))
            spec = spec.lstrip("+")
            if spec == ":":
                destination = "todas las ramas"
                continue
            source, colon, target = spec.partition(":")
            target = target if colon else source
            if target in ("HEAD", "@"):
                target = self.branch(state)
            elif "$" in target or "`" in target:
                raise Unknown("el destino del push viene de una variable")
            destination = self.protected_target(target)
            if not colon:
                colonless.append(re.sub(r"^(?:refs/)?heads/", "", target))
        if not destination and (colonless or (not refspecs and "--tags" not in found)):
            if self.remapped:
                raise Unknown("el comando cambia la configuración del push")
            destination = self.configured_destination(state, remote, colonless)
        if not destination:
            return None
        if not destructive and state[0] and self.vault_push(state, remote):
            return None
        return self.describe(f"push a {destination}", state)

    @staticmethod
    def protected_target(target):
        name = re.sub(r"^(?:refs/)?heads/", "", target)
        if name in PROTECTED:
            return f"la rama {name}"
        return "varias ramas" if "*" in name and not target.startswith("refs/tags/") else None

    def configured_destination(self, state, remote, colonless):
        """The protected destination that the configuration gives to a push, or None."""
        folder = state[0]
        if folder is None:
            raise Unknown("no se sabe en qué carpeta se ejecuta")
        remote = self.push_remote(state, remote)
        if self.query(folder, "config", "--bool", "--get", f"remote.{remote}.mirror") == "true":
            return "todas las ramas"
        specs = (self.query(folder, "config", "--get-all", f"remote.{remote}.push") or "").split()
        for spec in specs:
            source, colon, target = spec.lstrip("+").partition(":")
            target = target if colon else source
            if spec == ":":
                return "todas las ramas"
            found = self.protected_target(self.branch(state) if target == "HEAD" else target)
            if found:
                return found
        mode = self.config(folder, "push.default")
        if colonless:
            for name in colonless if mode in ("upstream", "tracking") else []:
                upstream = self.config(folder, f"branch.{name}.merge")
                if upstream:
                    found = self.protected_target(upstream)
                    if found:
                        return found
                elif name in state[1].values() and self.query(
                        folder, "rev-parse", "-q", "--verify", f"refs/heads/{name}") is None:
                    raise Unknown("la rama todavía no existe y su destino depende de la configuración")
            return None
        if specs:
            return None
        if mode == "matching":
            return "todas las ramas"
        branch = self.branch(state)
        target = branch
        if branch:
            try:
                ref = self.query(folder, "rev-parse", "--symbolic-full-name", f"{branch}@{{push}}")
            except Unknown:
                ref = None  # No upstream yet: it goes to a branch of the same name.
            for name in (self.query(folder, "remote") or "").split():
                if ref and ref.startswith(f"refs/remotes/{name}/"):
                    target = ref[len(f"refs/remotes/{name}/"):]
        return self.protected_target(target)

    def protect(self, evaluate, states, what):
        """Record the operation if it is protected in any of the possible states."""
        for state in states:
            try:
                reason = evaluate(state)
            except Exception as error:
                reason = f"{what} que no se puede comprobar ({error})"
            if reason:
                self.operations.append(reason)
                return

    # --- Commands ------------------------------------------------------------

    def git(self, args, states, unknown_folder, appended=False):
        """Check one git call and return the states after it."""
        if unknown_folder:
            states = [(None, switched) for _, switched in states]
        same_folder = True
        while args and args[0].startswith("-"):
            option = args[0]
            if option == "-C":
                path = "".join(args[1:2])
                path = self.literals.get(path, path)
                states = [(expand(folder, path), switched) for folder, switched in states]
                same_folder = False
            elif option == "-c" or option.startswith("--config-env"):
                self.reconfigured = True
                value = option.partition("=")[2] or "".join(args[1:2])
                self.remapped = self.remapped or bool(PUSH_CONFIG.match(value))
                if option == "--config-env":
                    args = args[1:]
            elif option.split("=")[0] in ("--git-dir", "--work-tree", "--namespace"):
                states = [(None, switched) for _, switched in states]
            args = args[2:] if option in self.shell.GIT_OPTIONS_WITH_VALUE else args[1:]
        if not args:
            if appended:
                self.operations.append("orden de Git que xargs completa y no se puede comprobar")
            return None
        sub, args = args[0], args[1:]
        if "$" in sub or "`" in sub or BRACES.search(sub):
            self.operations.append("orden de Git que viene de una variable y no se puede comprobar")
        elif sub in COMMITS:
            self.protect(lambda state: self.commit(sub, args, state), states, f"git {sub}")
        elif sub == "push":
            def push(state):
                if appended:
                    raise Unknown("xargs añade el destino")
                return self.push(args, state, same_folder)

            self.protect(push, states, "git push")
        elif sub == "remote" and args[:1] and args[0] in ("add", "set-url", "rename", "remove", "rm"):
            self.reconfigured = self.remapped = True
        elif sub == "config" and not self.shell.git_reads(sub, args):
            self.reconfigured = True
            whole = {"--edit", "-e", "--rename-section", "--remove-section"}
            self.remapped = self.remapped or any(PUSH_CONFIG.match(a) or a in whole for a in args)
        elif sub == "branch" and any(a.startswith(("-u", "--set-upstream", "--unset-upstream", "-t", "--track"))
                                     for a in args):
            self.remapped = True
        return self.new_branch(sub, args)

    def new_branch(self, sub, args):
        """A function giving the branch that a state is left in, or None if it does not change."""
        found, rest = options(sub, args)
        if sub in ("switch", "checkout"):
            for flag in ("-c", "-C", "-b", "-B", "--create", "--force-create", "--orphan"):
                if flag in args:
                    name = "".join(args[args.index(flag) + 1:][:1])
                    return lambda state: name
            if "--detach" in found or (sub == "switch" and "-d" in found):
                return lambda state: ""
            if "--" in args or len(rest) != 1:
                return (lambda state: None) if args == ["-"] else None
            name = rest[0]
            if {"--track", "-t"} & set(found):
                # `--track origin/main` creates the local branch `main`.
                name = re.sub(r"^(?:refs/)?(?:remotes/)?[^/]+/", "", name)
                return lambda state: name
            if sub == "switch":
                return lambda state: name

            def checkout(state):
                if name in PROTECTED:
                    return name
                is_branch = state[0] and self.query(state[0], "rev-parse", "-q", "--verify",
                                                    f"refs/heads/{name}")
                if not is_branch and state[0] and os.path.lexists(os.path.join(state[0], name)):
                    return self.branch(state)  # Restores a file.
                return name

            return checkout
        if sub == "branch" and {"-m", "-M", "--move"} & set(found) and rest:
            return lambda state: rest[-1] if len(rest) == 1 or rest[0] == self.branch(state) else self.branch(state)
        if sub == "rebase" and len(rest) == 2:
            return lambda state: rest[1]
        if sub == "symbolic-ref" and len(rest) >= 2 and rest[-2] == "HEAD":
            return lambda state: re.sub(r"^refs/heads/", "", rest[-1])
        if sub == "init":
            return lambda state: None
        return None

    def switch(self, states, branch_of):
        result = []
        for folder, switched in states:
            try:
                key = self.repository(folder)
            except Exception:
                result.append((folder, switched))  # Already unknown.
                continue
            try:
                branch = branch_of((folder, switched))
                if branch and ("$" in branch or "`" in branch or branch == "-"):
                    branch = None
            except Exception:
                branch = None
            result.append((folder, {**switched, key: branch}))
        return merged(result)

    def gh(self, args, states):
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in ("-R", "--repo") else args[1:]
        words = [a for i, a in enumerate(args) if not a.startswith("-") and args[i - 1:i] not in (["-R"], ["--repo"])]
        if words[:2] == ["pr", "checkout"]:
            return lambda state: None
        return None

    def change_folder(self, args, states):
        args = [a for a in args if a not in ("-L", "-P", "-e", "-@", "--")]
        path = args[0] if args else "~"
        path = self.literals.get(path, path)
        return merged([(None if path.startswith("+") else expand(folder, path), switched)
                       for folder, switched in states])

    def run(self, command, states):
        """Analyse a command from the given states. Returns every state seen and the final ones."""
        command, nested = self.shell.strip_data(command)
        seen, states = self.walk(command, states)
        self.literals = {}  # A nested shell may not have them.
        for inner in nested:
            self.run(inner, seen)
        self.gh_calls(command, seen)
        return seen, states

    # --- gh calls --------------------------------------------------------------

    def collapse(self, text):
        """`text` with `$_` for each substitution, and the commands of the unquoted ones.

        The walk splits a call at an unquoted substitution: this keeps it whole.
        """
        kept, inners, quote, index = [], [], None, 0
        while index < len(text):
            char = text[index]
            if char == "\\" and quote != "'":
                kept.append(text[index:index + 2])
                index += 2
                continue
            if quote != "'" and (text.startswith("$(", index) or char == "`"):
                start = index + (2 if char == "$" else 1)
                if char == "`":
                    end = text.index("`", start)
                elif quote:
                    end = self.shell.closing(text, start)
                else:
                    end = closing(text, start, self.shell.closing)
                if not quote:  # The quoted ones are already analysed apart.
                    inners.append(text[start:end])
                kept.append("$_")
                index = end + 1
                continue
            if char == quote:
                quote = None
            elif not quote and char in "'\"":
                quote = char
            kept.append(char)
            index += 1
        return "".join(kept), inners

    def gh_calls(self, command, states):
        """Record the protected gh calls, read whole even with an unquoted substitution."""
        collapsed, inners = self.collapse(command)
        for tokens in self.shell.segments(collapsed):
            words = self.shell.command_words(tokens)
            wrapped = words and os.path.basename(words[0]) in self.shell.WRAPPERS
            for index in range(len(words) if wrapped else 1):
                program = os.path.basename(words[index]) if words else ""
                if program == "gh":
                    self.gh_call(words[:index], words[index + 1:], states)
                if program in ("gh", "git", "eval", *self.shell.SHELLS):
                    break
        for inner in inners:
            self.gh_calls(inner, states)

    def gh_call(self, before, args, states):
        args, appended = fed_arguments(before, args)
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in ("-R", "--repo") else args[1:]
        words = [a for i, a in enumerate(args) if not a.startswith("-") and args[i - 1:i] not in (["-R"], ["--repo"])]
        if "--help" in args:
            return
        if words[:1] and dynamic(words[0]) or words[:1] in (["repo"], ["pr"]) and words[1:] and dynamic(words[1]):
            self.operations.append("orden de gh que viene de una variable y no se puede comprobar")
        elif words[:1] == ["api"]:
            reason = ("llamada a gh api que xargs completa y no se puede comprobar" if appended
                      else api_write(args[args.index("api") + 1:]))
            if reason:
                self.operations.append(reason)
        elif words[:2] == ["pr", "merge"]:
            # The first state: the folder only names the repository in the message.
            self.protect(lambda state: self.describe("fusión de un pull request (gh pr merge)", state),
                         states[:1], "gh pr merge")
        elif words[:2] == ["repo", "delete"]:
            self.operations.append("borrado de un repositorio (gh repo delete)")
        elif words[:2] == ["repo", "edit"]:
            # A word that is, or may become, one of the two options.
            if appended or any(a.partition("=")[0] in ("--visibility", "--default-branch")
                               or a.startswith(("$", "`")) or BRACES.search(a)
                               or a.startswith("-") and dynamic(a.partition("=")[0])
                               for a in args[args.index("edit") + 1:]):
                self.operations.append("cambio de visibilidad o de rama por defecto (gh repo edit)")

    def walk(self, command, states):
        seen = states
        fallback = []  # States to return to if the `&&` chain was cut short.
        stack = []
        previous, conditional = "", False
        substituted = False  # A substitution just stood where the program name goes.
        backticks = None
        for tokens, separator in self.shell.pieces(command):
            kind = separator.replace("(", "").replace(")", "")
            kind = "&&" if kind.startswith("&&") and not kind[2:].strip("\n") else kind
            before = states
            conditional = conditional or bool(CONDITIONALS & set(tokens[:1]))
            changed = False
            if any(GIT_CONFIG_ENV.match(token) for token in tokens):
                self.reconfigured = self.remapped = True
            if any(GIT_ENV.match(token) for token in tokens):
                self.reconfigured = True
                if tokens[0] in ("export", "declare", "typeset") or all("=" in t for t in tokens):
                    states = [(None, switched) for _, switched in states]
            words = self.shell.command_words(tokens)
            if words[:1] in (["builtin"], ["command"]) and words[1:2] in (["cd"], ["pushd"]):
                words = words[1:]
            if substituted and words and words[0] in ("push", *COMMITS):
                self.operations.append("posible operación de Git: el programa viene de una sustitución")
            substituted = False
            if words and os.path.basename(words[0]) in self.shell.SHELLS and all(
                    w.startswith("-") and not w.endswith("c") for w in words[1:]):
                # No script and no `-c`: it reads its input. A heredoc is analysed apart.
                self.stdin_shell = self.stdin_shell or previous.strip("()\n") in ("|", "|&")
            if words[:1] in (["cd"], ["pushd"]):
                states, changed = self.change_folder(words[1:], states), True
            elif words[:1] == ["popd"]:
                states, changed = [(None, switched) for _, switched in states], True
            elif words:
                unknown = any(GIT_ENV.match(token) for token in tokens)
                states, changed = self.command(words, states, unknown)
            if changed:
                # A pipeline or a background job runs apart: its `cd` may not last.
                apart = (previous.strip("()\n") in ("|", "|&") or kind in ("|", "|&", "&"))
                if apart or conditional or "||" in previous:
                    states = merged(before, states)
                elif words[0] not in ("cd", "pushd") or "&&" in previous:
                    fallback = merged(fallback, before)
                seen = merged(seen, states)
            if kind != "&&" and fallback:
                states, fallback = merged(states, fallback), []
            for char in separator:
                if char == "(":
                    stack.append((states, fallback, words == ["$"]))
                    fallback = []
                elif char == "`":
                    if backticks is None:
                        backticks = not words
                        if words[-1:] == ["git"]:
                            self.operations.append("orden de Git que viene de una sustitución")
                    else:
                        substituted, backticks = backticks, None
                elif char == ")" and stack:
                    outer, fallback, substituted = stack.pop()
                    # Folders do not leave a subshell; branch switches do.
                    states = merged(outer, [(folder, switched) for folder, _ in outer
                                            for _, switched in states if switched])
            previous = separator
        return seen, states

    def command(self, words, states, unknown):
        """Check one simple command. Returns the states after it and whether it may change them."""
        wrapped = os.path.basename(words[0]) in self.shell.WRAPPERS
        hidden = self.shell.hidden_program(words)
        if hidden:
            if set(words[1:]) & {"push", *COMMITS}:
                self.operations.append(f"posible operación de Git: el programa `{hidden}` viene de una variable")
            return states, False
        for index in range(len(words) if wrapped else 1):
            program, rest = os.path.basename(words[index]), words[index + 1:]
            elsewhere = unknown or bool({"-C", "--chdir", "-execdir"} & set(words[:index]))
            if program == "git":
                appended = bool({"xargs", "parallel"} & {os.path.basename(w) for w in words[:index]})
                change = self.git(rest, states, elsewhere, appended)
            elif program == "gh":
                change = self.gh(rest, states)
            elif program == "eval":
                after = self.run(" ".join(rest), states)[1]
                return after, after != states
            elif program in self.shell.SHELLS:
                for i, arg in enumerate(rest):
                    if " " in arg or (i and re.fullmatch(r"-[a-z]*c", rest[i - 1])):
                        self.run(arg, [(None, s) for _, s in states] if elsewhere else states)
                return states, False
            else:
                continue
            if change:
                return self.switch(states, change), True
            break
        return states, False


def decide(payload):
    """(decision, reason), or None to leave the normal permissions."""
    command = payload["tool_input"].get("command", "")  # Monitor may watch a socket instead.
    if not re.search(r"\b(?:git|gh)\b", command):
        return None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        sys.dont_write_bytecode = True  # The folder is inside the harness repository.
        import role_guard
        analyzer = Analyzer(role_guard)
        cwd = payload.get("cwd")
        analyzer.literals = literal_variables(command, role_guard)
        analyzer.run(command, [(expand(None, cwd) if cwd else None, {})])
    except Exception as error:
        if not MENTIONS.search(command):
            return None
        return "ask", (f"No se ha podido analizar el comando ({error}). Puede afectar a main o master: "
                       "autorízalo solo si sabes lo que hace.")
    found = analyzer.operations
    fed = analyzer.stdin_shell or "<<<" in command and re.search(r"\b(?:ba|z|da)?sh\b[^|;&\n]*<<<", command)
    if fed and not found and MENTIONS.search(command):
        found = ["un shell ejecuta texto que no se puede comprobar"]
    if len(found) > 1:
        return "deny", (f"Hay varias operaciones protegidas: {'; '.join(found)}. Ejecútalas por separado: "
                        "cada una necesita su propia autorización.")
    if found:
        return "ask", f"Necesita tu autorización: {found[0]}."
    return None


def main():
    raw = "git push" if RAW is None else RAW  # Assume the worst if it could not be read.
    try:
        decision = decide(json.loads(raw))
    except Exception as error:
        decision = None
        if MENTIONS.search(raw):
            decision = "ask", f"No se ha podido comprobar el comando ({error})."
    if decision:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": decision[0],
            "permissionDecisionReason": decision[1]}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
