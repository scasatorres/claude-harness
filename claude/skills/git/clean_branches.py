"""Delete local branches whose pull request GitHub reports as merged.

With squash merges Git cannot tell that a branch is merged, so the proof comes
from GitHub. Whenever something is unclear or a command fails, the branch stays.
Never touches remote branches, stashes or other references.
"""
import argparse
import fcntl
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROTECTED = {"main", "master", "develop"}
# Ignored files inside these directories, or with these names, can be rebuilt.
REGENERABLE_DIRS = {"__pycache__", "node_modules", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
REGENERABLE_FILES = re.compile(r"(\.DS_Store|.+\.py[co])\Z")
OPERATIONS = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
              "BISECT_LOG", "sequencer", "index.lock")
GITHUB_URL = re.compile(
    r"(?:https://(?:[^/@]+@)?github\.com/|(?:ssh://)?git@github\.com[:/]|ssh://git@ssh\.github\.com:443/)"
    r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?\Z")
OPEN_LIMIT = 1000


class Failure(Exception):
    """A command failed or gave an answer that cannot be trusted."""


class Keep(Exception):
    """Why a branch stays."""


class Unavailable(Exception):
    """Nothing can be cleaned here."""


def run(args, timeout=30):
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_NAMESPACE")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GH_PROMPT_DISABLED="1")
    env.setdefault("GIT_SSH_COMMAND", "ssh -oBatchMode=yes -oConnectTimeout=10")
    try:
        return subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="surrogateescape", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Failure(f"no se pudo ejecutar {args[0]}: {error}")


def git(path, *args, ok=(0,), timeout=30):
    result = run(["git", "-C", str(path), *args], timeout)
    if result.returncode not in ok:
        lines = result.stderr.strip().splitlines()
        raise Failure(f"git {args[0]}: {lines[-1] if lines else result.returncode}")
    return result


def gh(*args):
    result = run(["gh", *args])
    if result.returncode:
        lines = result.stderr.strip().splitlines()
        raise Failure(f"gh {args[0]} {args[1]}: {lines[0] if lines else result.returncode}")
    try:
        return json.loads(result.stdout)
    except ValueError:
        raise Failure(f"gh {args[0]} {args[1]}: respuesta no válida")


def pull_requests(slug, *filters, limit=100):
    return gh("pr", "list", "-R", slug, *filters, "--limit", str(limit), "--json",
              "number,state,headRefName,headRefOid,baseRefName,isCrossRepository")


def worktrees(repo):
    """The main working tree comes first."""
    result, current = [], {}
    for field in git(repo, "worktree", "list", "--porcelain", "-z").stdout.split("\0"):
        if field:
            key, _, value = field.partition(" ")
            current[key] = value
        elif current:
            result.append(current)
            current = {}
    if not result:
        raise Failure("git worktree list no devolvió nada")
    return result


def read(path):
    try:
        return path.read_text(encoding="utf-8", errors="surrogateescape")
    except FileNotFoundError:
        return ""


def busy_in_operation(common, branch):
    """True if a rebase or bisect, which detaches HEAD, is working on the branch."""
    ref = f"refs/heads/{branch}"
    for directory in [common, *common.glob("worktrees/*")]:
        for name in ("rebase-merge/head-name", "rebase-apply/head-name"):
            if read(directory / name).strip() == ref:
                return True
        if read(directory / "BISECT_START").strip() in (branch, ref):
            return True
        if ref in read(directory / "rebase-merge" / "update-refs").splitlines():
            return True
    return False


def process_cwds():
    """Working directories of the running processes, or None if they cannot be known."""
    if os.path.islink("/proc/self/cwd"):
        try:
            result = []
            for name in filter(str.isdigit, os.listdir("/proc")):
                try:
                    result.append(os.readlink(f"/proc/{name}/cwd"))
                except (PermissionError, FileNotFoundError, ProcessLookupError):
                    # Some are always unreadable, such as other users' or `systemd --user`.
                    # The worktree is clean anyway, so skipping them loses no work.
                    pass
            return result
        except OSError:
            return None
    program = shutil.which("lsof") or shutil.which("lsof", path="/usr/sbin:/sbin")
    if not program:
        return None
    try:
        output = run([program, "-w", "-n", "-P", "-d", "cwd", "-F", "pn"], timeout=20).stdout
    except Failure:
        return None
    pid, result, saw_self = None, [], False
    for line in output.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("n/"):
            result.append(line[1:])
            saw_self = saw_self or pid == str(os.getpid())
    # lsof may exit with an error and still be complete; it must at least see us.
    return result if saw_self else None


def inside(path, directory):
    """Compare files rather than text: symlinks and case may differ."""
    try:
        target = os.stat(directory)
    except OSError:
        return True
    current = Path(os.path.realpath(path))
    for candidate in (current, *current.parents):
        try:
            if os.path.samestat(os.stat(candidate), target):
                return True
        except OSError:
            pass
    return False


def environment_file(name):
    return name.startswith(".env") or name.endswith(".env")


def fail_walk(error):
    raise Failure(f"no se puede leer {error.filename}")


def regenerable(root, entry):
    """True if the ignored entry of the worktree can be deleted without losing anything."""
    parts = entry.rstrip("/").split("/")
    if environment_file(parts[-1]):
        return False
    # Git lists an ignored directory as a whole: look for environment files inside.
    if entry.endswith("/"):
        for _, folders, files in os.walk(os.path.join(root, entry), onerror=fail_walk):
            if any(map(environment_file, folders + files)):
                return False
    return bool(REGENERABLE_DIRS.intersection(parts)) or (
        not entry.endswith("/") and bool(REGENERABLE_FILES.match(parts[-1])))


class Cleaner:
    def __init__(self, repo, dry_run):
        self.dry_run = dry_run
        self.asked_from = os.path.realpath(repo)
        try:
            common = git(repo, "rev-parse", "--git-common-dir").stdout.rstrip("\n")
        except Failure:
            raise Unavailable("no es un repositorio de Git")
        self.common = Path(os.path.realpath(os.path.join(self.asked_from, common)))
        self.repo = self.asked_from
        self.slug = self.github_slug()

    def github_slug(self):
        # The configured URL first; `get-url` resolves aliases set with insteadOf.
        for args in (("config", "--get", "remote.origin.url"), ("remote", "get-url", "origin")):
            match = GITHUB_URL.match(git(self.repo, *args, ok=(0, 1, 2, 128)).stdout.strip())
            if match:
                return "github.com/" + match.group(1)
        raise Unavailable("origin no está en GitHub")

    def load(self):
        try:
            self.default = gh("repo", "view", self.slug, "--json", "defaultBranchRef")["defaultBranchRef"]["name"]
            opened = pull_requests(self.slug, "--state", "open", limit=OPEN_LIMIT)
            if not self.default or len(opened) >= OPEN_LIMIT:
                raise Failure("respuesta incompleta")
            self.open = {}
            for pr in opened:
                for name in (pr["headRefName"], pr["baseRefName"]):
                    self.open.setdefault(name, pr["number"])
        except (Failure, KeyError, TypeError) as error:
            raise Unavailable(f"no se puede consultar GitHub ({error})")

    def branches(self):
        output = git(self.repo, "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)",
                     "refs/heads/").stdout
        for line in output.split("\n"):
            if line:
                ref, oid, symref = line.split("\0")
                yield ref[len("refs/heads/"):], oid, symref

    def merged_pull_request(self, branch, tip):
        """Number of the merged pull request that contains the local tip."""
        merged = [pr for pr in pull_requests(self.slug, "--head", branch, "--state", "all")
                  if pr["state"] == "MERGED" and pr["headRefName"] == branch and pr["isCrossRepository"] is False]
        if not merged:
            raise Keep("no tiene un pull request fusionado")
        for pr in merged:
            if pr["headRefOid"] == tip:
                return pr["number"]
        for pr in merged:
            head = pr["headRefOid"]
            if git(self.repo, "cat-file", "-e", f"{head}^{{commit}}", ok=(0, 1, 128)).returncode and not self.dry_run:
                # Commits added on GitHub: download the objects, without writing any reference.
                git(self.repo, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "--refmap=",
                    "--no-recurse-submodules", "origin", f"refs/pull/{int(pr['number'])}/head",
                    ok=(0, 1, 128))
            if git(self.repo, "merge-base", "--is-ancestor", tip, head, ok=(0, 1, 128)).returncode == 0:
                return pr["number"]
        raise Keep(f"tiene commits que no constan en el PR #{merged[0]['number']} fusionado")

    def linked_worktree(self, branch):
        """The linked worktree that has the branch checked out, if any."""
        trees = worktrees(self.repo)
        using = [t for t in trees if t.get("branch") == f"refs/heads/{branch}"]
        if not using:
            return None
        if using[0] is trees[0]:
            raise Keep("está en uso en el directorio principal")
        if len(using) > 1:
            raise Keep("está en uso en varios worktrees")
        tree = using[0]
        path = tree["worktree"]
        if "locked" in tree:
            raise Keep(f"su worktree está bloqueado: {path}")
        if not os.path.isdir(path):
            raise Keep(f"su worktree no existe en disco (revisa `git worktree prune`): {path}")
        if any(t is not tree and os.path.isdir(t["worktree"]) and inside(t["worktree"], path) for t in trees):
            raise Keep(f"su worktree contiene otro worktree: {path}")
        self.check_clean(path, branch)
        self.check_unused(path)
        return path

    def check_clean(self, path, branch):
        if git(path, "symbolic-ref", "-q", "HEAD").stdout.strip() != f"refs/heads/{branch}":
            raise Keep(f"su worktree ha cambiado de rama: {path}")
        directory = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.rstrip("\n"))
        if any(os.path.lexists(directory / name) for name in OPERATIONS):
            raise Keep(f"hay una operación de Git en curso en {path}")
        # These flags hide changes from `git status`.
        if any(line[:1].islower() or line[:1] == "S" for line in git(path, "ls-files", "-v").stdout.splitlines()):
            raise Keep(f"hay archivos marcados como assume-unchanged o skip-worktree en {path}")
        if any(line.startswith("160000") for line in git(path, "ls-files", "-s").stdout.splitlines()):
            raise Keep(f"su worktree tiene submódulos: {path}")
        status = git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all",
                     "--ignored=matching", "--ignore-submodules=none").stdout
        entries = [e for e in status.split("\0") if e]
        if any(not e.startswith("!! ") for e in entries):
            raise Keep(f"hay cambios sin guardar o archivos sin seguimiento en {path}")
        valuable = [e[3:] for e in entries if not regenerable(path, e[3:])]
        if valuable:
            raise Keep(f"hay archivos ignorados que no se pueden regenerar en {path}: " + ", ".join(valuable[:3]))

    def check_unused(self, path):
        if inside(os.getcwd(), path) or inside(self.asked_from, path):
            raise Keep(f"estás trabajando dentro de su worktree: {path}")
        cwds = process_cwds()
        if cwds is None:
            raise Keep(f"no se puede saber si algún proceso usa su worktree: {path}")
        if any(os.path.exists(cwd) and inside(cwd, path) for cwd in cwds):
            raise Keep(f"un proceso está usando su worktree: {path}")

    def remote_branch_gone(self, branch):
        """Object of a stale origin/<branch>, only if the remote branch no longer exists."""
        ref = f"refs/remotes/origin/{branch}"
        found = git(self.repo, "rev-parse", "--verify", "-q", ref, ok=(0, 1))
        if found.returncode:
            return None
        remote = run(["git", "-C", self.repo, "ls-remote", "--exit-code", "origin", f"refs/heads/{branch}"])
        return found.stdout.strip() if remote.returncode == 2 else None

    def clean(self, branch, tip, symref):
        """Delete the branch or raise Keep. Returns (PR number, worktree, stale ref object)."""
        if symref:
            raise Keep("es una referencia simbólica")
        if branch == self.default or branch in PROTECTED:
            raise Keep("es una rama protegida")
        trees = worktrees(self.repo)
        if trees[0].get("branch") == f"refs/heads/{branch}":
            raise Keep("está en uso en el directorio principal")
        if branch in self.open:
            raise Keep(f"la usa el PR #{self.open[branch]}, que sigue abierto")
        if busy_in_operation(self.common, branch):
            raise Keep("hay un rebase o un bisect en curso sobre ella")
        number = self.merged_pull_request(branch, tip)
        tree = self.linked_worktree(branch)
        stale = self.remote_branch_gone(branch)
        if not self.dry_run:
            self.delete(branch, tip, number, tree, stale)
        return number, tree, stale

    def delete(self, branch, tip, number, tree, stale):
        ref = f"refs/heads/{branch}"
        log = Path.home() / ".config" / "claude-harness" / "cleaned-branches.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        # Opened first: without a record, nothing is deleted.
        with log.open("a", encoding="utf-8", errors="surrogateescape") as record:
            if git(self.repo, "rev-parse", "--verify", ref).stdout.strip() != tip:
                raise Keep("ha cambiado mientras se comprobaba")
            if tree:
                git(self.repo, "worktree", "remove", tree, timeout=300)  # Never --force.
            if any(t.get("branch") == ref for t in worktrees(self.repo)):
                raise Keep("se ha abierto en un worktree mientras se comprobaba")
            entry = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')}\t{self.slug}\t{branch}\t{tip}\tPR #{number}"
            # On disk before the deletion, so that an interruption cannot lose the commit.
            record.write(entry + "\n")
            record.flush()
            os.fsync(record.fileno())
            if git(self.repo, "update-ref", "--no-deref", "-d", ref, tip, ok=(0, 1, 128)).returncode:
                record.write(entry + "\tno borrada\n")
                removed = f" (su worktree {tree} sí se quitó)" if tree else ""
                raise Keep("ha cambiado mientras se comprobaba" + removed)
        # From here on the branch is gone: failures only leave harmless leftovers.
        try:
            git(self.repo, "config", "--local", "--remove-section", f"branch.{branch}", ok=(0, 1, 128))
            if stale:
                git(self.repo, "update-ref", "--no-deref", "-d", f"refs/remotes/origin/{branch}", stale)
        except Failure:
            pass


def clean(repo, dry_run=False, quiet=False, out=print):
    cleaner = Cleaner(repo, dry_run)
    lock = None
    if not dry_run:
        lock = open(cleaner.common / "claude-harness-cleanup.lock", "a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock.close()
            raise Unavailable("ya hay otra limpieza en curso en este repositorio")
    try:
        cleaner.load()
        deleted, kept = [], []
        for branch, tip, symref in list(cleaner.branches()):
            try:
                number, tree, stale = cleaner.clean(branch, tip, symref)
                extra = (f", worktree {tree}" if tree else "") + (f", referencia origin/{branch}" if stale else "")
                deleted.append(f"  {branch} ({tip}, PR #{number}{extra})\n"
                               f"    Para recuperarla: git branch {shlex.quote(branch)} {tip}")
            except Keep as reason:
                kept.append(f"  {branch}: {reason}")
            except Exception as error:  # Anything unexpected keeps the branch.
                kept.append(f"  {branch}: no se pudo comprobar o borrar ({error})")
    finally:
        if lock:
            lock.close()
    if deleted:
        out("Se borrarían:" if dry_run else "Ramas borradas:")
        out("\n".join(deleted))
    if not quiet:
        if not deleted:
            out("No hay ramas que borrar." if dry_run else "No se ha borrado ninguna rama.")
        if kept:
            out("Se conservan:")
            out("\n".join(kept))
        if dry_run:
            out("Simulación: no se ha cambiado nada.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Borra las ramas locales cuyo pull request está fusionado.")
    parser.add_argument("--repo", default=".", help="repositorio (por defecto, el actual)")
    parser.add_argument("--dry-run", action="store_true", help="muestra qué borraría, sin cambiar nada")
    parser.add_argument("--quiet", action="store_true", help="solo informa de lo borrado")
    args = parser.parse_args(argv)
    try:
        clean(args.repo, args.dry_run, args.quiet)
    except (Unavailable, Failure, OSError) as error:
        if args.quiet:
            return 0
        print(f"No se ha limpiado nada: {error}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
