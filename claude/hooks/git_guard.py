"""PreToolUse guard for the `git` subagent: blocks destructive Git commands.

Reads the hook payload on stdin. Exit 0 allows the command, exit 2 blocks it.
Covers the usual spellings, not every possible obfuscation.
"""
import json
import os
import shlex
import sys

SEPARATORS = ";&|()<>\n`"
SHELLS = {"sh", "bash", "zsh", "dash"}
GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
# Short options that take a value: anything after them in a cluster is data.
VALUE_LETTERS = {"commit": "mFCctuS", "push": "o", "branch": "u", "switch": "cC", "checkout": "bB"}


def segments(command):
    lexer = shlex.shlex(command.replace("\\\n", " "), posix=True, punctuation_chars=SEPARATORS)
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


def has_long(args, *names):
    # Git accepts unambiguous prefixes, such as --forc for --force.
    given = [a.split("=")[0] for a in args if a.startswith("--") and len(a) > 2]
    return any(name.startswith(g) or g == name for g in given for name in names)


def has_short(sub, args, letters):
    for arg in args:
        if not arg.startswith("-") or arg.startswith("--"):
            continue
        for char in arg[1:]:
            if char in letters:
                return True
            if char in VALUE_LETTERS.get(sub, ""):
                break
    return False


def check_git(args):
    while args and args[0].startswith("-"):
        if args[0] == "-c" and len(args) > 1 and args[1].lower().startswith("core.hookspath"):
            return "changing core.hooksPath"
        args = args[2:] if args[0] in GIT_OPTIONS_WITH_VALUE else args[1:]
    if not args:
        return None
    sub, args = args[0], args[1:]

    if has_long(args, "--no-verify") or (sub == "commit" and has_short(sub, args, "n")):
        return "skipping hooks with --no-verify"
    if sub == "push":
        if has_long(args, "--force", "--force-with-lease", "--force-if-includes", "--mirror") or has_short(sub, args, "f"):
            return "force push"
        if has_long(args, "--delete", "--prune") or has_short(sub, args, "d"):
            return "deleting remote branches"
        if any(a.startswith(("+", ":")) for a in args):
            return "force push or remote deletion through a refspec"
    if sub == "reset" and has_long(args, "--hard"):
        return "git reset --hard"
    if sub == "clean" and not (has_long(args, "--dry-run") or has_short(sub, args, "n")):
        return "git clean"
    if sub == "branch" and (has_long(args, "--force") or has_short(sub, args, "Df")):
        return "forced branch deletion or move"
    if sub == "stash" and args[:1] in (["drop"], ["clear"]):
        return "deleting stashes"
    if sub in ("checkout", "switch") and (has_long(args, "--force", "--discard-changes") or has_short(sub, args, "f")):
        return "discarding local changes"
    if sub == "add" and (has_long(args, "--all") or has_short(sub, args, "A") or any(a in (".", "./", ":/", "*") for a in args)):
        return "bulk staging; add files by name"
    if sub == "commit" and (has_long(args, "--all") or has_short(sub, args, "a")):
        return "bulk staging; add files by name"
    return None


def check(command):
    for tokens in segments(command):
        names = [os.path.basename(token) for token in tokens]
        for index, name in enumerate(names):
            rest = tokens[index + 1:]
            reason = None
            if name == "git":
                reason = check_git(rest)
            elif name == "gh" and rest[:2] == ["pr", "merge"]:
                reason = "merging pull requests; the user does it"
            elif name == "gh" and rest[:2] == ["repo", "delete"]:
                reason = "deleting repositories"
            elif name == "eval":
                reason = check(" ".join(rest))
            elif name in SHELLS:
                scripts = [a for a in rest if " " in a]
                reason = next(filter(None, map(check, scripts)), None)
            else:
                continue
            if reason:
                return reason
            break
    return None


def main():
    try:
        command = json.load(sys.stdin)["tool_input"]["command"]
        reason = check(command)
    except Exception as error:  # Fail closed: an unreadable command is not allowed.
        reason = f"command could not be parsed ({error}); use simple commands and git commit -m"
    if reason:
        print(f"Blocked by git_guard: {reason}. Do not work around it; stop and report it.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
