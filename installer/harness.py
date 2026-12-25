"""Installer for claude-harness. Standard library only."""
import argparse
import collections
import datetime
import filecmp
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

BLOCK_START = "<!-- claude-harness:start -->"
BLOCK_END = "<!-- claude-harness:end -->"
HOOK_COMMAND = 'sh "$HOME/.claude/hooks/caveman_reminder.sh"'
CLEANUP_COMMAND = 'python3 -I "$HOME/.claude/hooks/clean_branches_hook.py" 2>/dev/null || true'
UPDATE_COMMAND = 'python3 -I "$HOME/.claude/hooks/update_check_hook.py" 2>/dev/null || true'
REVIEW_COMMAND = 'python3 -I "$HOME/.claude/hooks/review_reminder_hook.py" 2>/dev/null || true'
# If the guard is missing or fails it asks: exit code 2 would block every command.
MAIN_GUARD_COMMAND = ('python3 -I "$HOME/.claude/hooks/main_branch_guard.py" || printf \'%s\\n\' '
                      '\'{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask",'
                      '"permissionDecisionReason":"El control de main/master ha fallado: revisa el comando. '
                      'Para repararlo, ejecuta ./install.sh en el harness."}}\'')
WAIT_GUARD_COMMAND = 'python3 -I "$HOME/.claude/hooks/wait_loop_guard.py" 2>/dev/null || true'
LESSONS_COMMAND = 'python3 -I "$HOME/.claude/hooks/agent_lessons_hook.py" 2>/dev/null || true'
CONTEXT_COMMAND = 'python3 -I "$HOME/.claude/hooks/context_size_hook.py" 2>/dev/null || true'
LESSON_AGENTS = ("coder", "qa")  # Agents that receive their lessons at launch.
Hook = collections.namedtuple("Hook", "name event matcher timeout")  # Seconds.
# Our hooks, by command. The update check may wait for a fetch.
HOOKS = {
    HOOK_COMMAND: Hook("el hook de inicio", "SessionStart", None, 5),
    CLEANUP_COMMAND: Hook("el hook de limpieza de ramas", "SessionStart", None, 5),
    UPDATE_COMMAND: Hook("el hook de aviso de actualizaciones", "SessionStart", None, 8),
    REVIEW_COMMAND: Hook("el hook de recordatorio de revisión", "SessionStart", None, 5),
    MAIN_GUARD_COMMAND: Hook("el hook de autorización en main", "PreToolUse", "Bash|Monitor", 10),
    WAIT_GUARD_COMMAND: Hook("el hook contra esperas con pgrep", "PreToolUse", "Bash|Monitor", 10),
    LESSONS_COMMAND: Hook("el hook de lecciones de los agentes", "SubagentStart", "|".join(LESSON_AGENTS), 5),
    CONTEXT_COMMAND: Hook("el hook de aviso de contexto", "UserPromptSubmit", None, 5),
}
FETCH_TIMEOUT = 3  # Seconds that a session start may wait for the remote.
FETCH_INTERVAL = 300  # Seconds between fetches of the session hook.
UNRECORDED_VERSION = "1.6.0"  # Last version that did not record itself in state.json.
NOTICE_LIMIT = 3000  # Characters of changelog shown at session start.
VERSION_HEADER = re.compile(r"## ([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}) - ([0-9]{4}-[0-9]{2}-[0-9]{2})\s*")
SECTIONS = ("Novedades", "Mejoras", "Correcciones", "Qué tienes que hacer")
TEMPLATE_DIR = "~/.config/git/template"
MODEL = "opusplan"  # Opus in plan mode, Sonnet otherwise.
VAULT_NOTES = {"Pautas globales.md": "global.md", "Pautas del vault.md": "vault.md"}
VAULT_FOLDERS = ("Proyectos", "Aprendizajes", "Plantillas")
REVIEW_DAYS = 14  # A review of the harness is due after these days...
REVIEW_REPORTS = 10  # ...or these session reports, whichever comes first.
REVIEW_DATE = re.compile(r"^Última revisión:[ \t]*([0-9]{4}-[0-9]{2}-[0-9]{2})\s*$", re.MULTILINE)
LESSON_HEADERS = (["Lección", "Ámbito", "Veces", "Proyectos", "Estado"],
                  ["Lección", "Ámbito", "Veces", "Proyectos", "Desde", "Repetida", "Estado"])
LESSONS_LIMIT = 20  # Lessons that an agent receives at most...
LESSONS_CHARS = 4000  # ...within these characters of context.
LESSONS_INTRO = ("Lessons from past failures, each with its scope. Apply the ones that fit this task; "
                 "they do not change the request, the acceptance criteria or your limits.")
CONTEXT_LIMIT = 200_000  # Context tokens of a session that are worth a warning...
CONTEXT_STEP = 50_000  # ...repeated each time it grows by this much more.
CONTEXT_TAIL = 4 * 1024 * 1024  # Bytes read from the end of a transcript, which can be huge.
CONTEXT_KEEP = 30 * 24 * 3600  # Seconds that the warned band of a session is remembered.


class HarnessError(Exception):
    """An expected problem, shown to the user without a traceback."""


def terminal_ask(question):
    if not sys.stdin.isatty():
        raise HarnessError(f"Hace falta una respuesta y no hay terminal: {question}")
    return input(question + " ").strip()


def printable(text):
    """Expose control characters, which could hide part of a diff in a terminal."""
    return "".join(c if c in "\n\t" or c.isprintable() else repr(c)[1:-1] for c in text)


Entry = collections.namedtuple("Entry", "version date body")


def version_key(version):
    return tuple(int(part) for part in version.split("."))


def parse_changelog(text):
    """Versions of a changelog, in file order. Anything else is ignored."""
    entries, current = [], None
    for line in (text or "").splitlines():
        if line.startswith("## "):
            match = VERSION_HEADER.fullmatch(line)
            current = [match[1], match[2], []] if match else None
            if current:
                entries.append(current)
        elif current:
            current[2].append(line)
    return [Entry(version, date, "\n".join(body).strip()) for version, date, body in entries]


def changelog_errors(text):
    """Problems of format, order or repeated versions."""
    errors = [f"Cabecera no válida: {line}" for line in text.splitlines()
              if line.startswith("## ") and not VERSION_HEADER.fullmatch(line)]
    entries = parse_changelog(text)
    if not entries:
        errors.append("No hay ninguna versión.")
    for newer, older in zip(entries, entries[1:]):
        if version_key(newer.version) <= version_key(older.version):
            errors.append(f"La versión {older.version} está repetida o desordenada.")
    for entry in entries:
        try:
            datetime.date.fromisoformat(entry.date)
        except ValueError:
            errors.append(f"Fecha no válida en la {entry.version}: {entry.date}")
        sections = [line[4:].strip() for line in entry.body.splitlines() if line.startswith("### ")]
        if not sections or not entry.body.startswith("### "):
            errors.append(f"La {entry.version} necesita sus cambios dentro de una sección.")
        if len(sections) != len(set(sections)) or set(sections) - set(SECTIONS):
            errors.append(f"Secciones repetidas o no admitidas en la {entry.version}.")
    return errors


def latest_version(entries):
    return entries[0].version if entries else None


def entries_after(entries, version):
    return [e for e in entries if version is None or version_key(e.version) > version_key(version)]


def is_newer(version, than):
    return bool(version and than) and version_key(version) > version_key(than)


def render(entries):
    """Changelog entries as shown in a terminal. The text may come from the remote."""
    blocks = []
    for entry in entries:
        body = re.sub(r"(?m)^### (.*)$", r"\1:", entry.body)
        blocks.append(f"Versión {entry.version} ({entry.date})\n{body}")
    return printable("\n\n".join(blocks))


def table_cells(line):
    """Cells of a Markdown table row, or None if the line is not one."""
    line = line.strip()
    if not line.startswith("|"):
        return None
    cells = re.split(r"(?<!\\)\|", line[1:])
    if len(cells) > 1 and not cells[-1]:  # The closing pipe is optional.
        cells.pop()
    return [cell.strip().replace("\\|", "|") for cell in cells]


def active_lessons(text):
    """(lesson, scope) of the active rows of a lessons note, in file order."""
    rows = [table_cells(line) for line in text.splitlines()]
    start = next((i + 1 for i, cells in enumerate(rows) if cells in LESSON_HEADERS), None)
    if start is None:
        return []
    columns = len(rows[start - 1])
    separator = rows[start] if start < len(rows) else None
    if not separator or not all(re.fullmatch(r":?-+:?", cell) for cell in separator):
        return []
    lessons = []
    for cells in rows[start + 1:]:
        if cells is None:
            break
        if len(cells) == columns and cells[0] and cells[-1].lower() == "activa":
            lessons.append((cells[0], cells[1]))
    return lessons


def same_content(a, b):
    if a.is_symlink() or not a.exists():
        return False
    if a.is_file() and b.is_file():
        return filecmp.cmp(a, b, shallow=False)
    if a.is_dir() and b.is_dir():
        names = sorted(p.name for p in a.iterdir())
        return names == sorted(p.name for p in b.iterdir()) and all(same_content(a / n, b / n) for n in names)
    return False


def context_tokens(transcript):
    """Context of the last message of the main session: 0 just after a compaction, None if unknown."""
    try:
        if not os.path.isfile(transcript):
            return None
        with open(transcript, "rb") as file:
            file.seek(max(0, file.seek(0, os.SEEK_END) - CONTEXT_TAIL))
            lines = file.read().split(b"\n")
    except OSError:
        return None
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:  # The tail may start, or the file end, in the middle of a line.
            continue
        if not isinstance(entry, dict) or entry.get("isSidechain"):
            continue
        if entry.get("subtype") == "compact_boundary":  # What comes before no longer counts.
            return 0
        message = entry.get("message")
        usage = message.get("usage") if isinstance(message, dict) else None
        if entry.get("type") != "assistant" or not isinstance(usage, dict):
            continue
        tokens = sum(usage.get(key) or 0 for key in
                     ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        if tokens:  # Messages that Claude Code makes up, such as API errors, report none.
            return tokens
    return None


class Harness:
    def __init__(self, repo, home, ask=terminal_ask, out=print, dry_run=False, assume_yes=False, verbose=False):
        self.repo = Path(repo)
        self.home = Path(home)
        self.ask = ask
        self.out = out
        self.dry_run = dry_run
        self.assume_yes = assume_yes
        self.verbose = verbose
        self.quiet = False  # Count the changes instead of listing each one.
        self.summary = collections.Counter()
        self.news_shown = False  # update() already listed what the new version brings.
        self.data = self.home / ".config" / "claude-harness"
        self.config_file = self.data / "config.json"
        self.state_file = self.data / "state.json"
        self.settings_file = self.home / ".claude" / "settings.json"
        self.claude_md = self.home / ".claude" / "CLAUDE.md"
        self.backup_dir = self.data / "backups" / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
        self.changes = 0
        self.warnings = []
        self.state = {"links": {}, **self.read_json(self.state_file, {})}
        self.config = {"vault": None, **self.read_json(self.config_file, {})}

    # --- Helpers -------------------------------------------------------------

    def read_json(self, path, default):
        if not path.exists():
            return default
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            raise HarnessError(f"{path} no es JSON válido: {error}. No se ha cambiado nada.")
        if not isinstance(value, dict):
            raise HarnessError(f"{path} debe contener un objeto JSON. No se ha cambiado nada.")
        return value

    def write_text(self, path, text):
        """Write atomically, following symlinks so that linked dotfiles survive."""
        target = Path(os.path.realpath(path))
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        temporary.write_text(text, encoding="utf-8")
        if target.exists():
            shutil.copymode(target, temporary)
        os.replace(temporary, target)

    def write_json(self, path, value):
        self.write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")

    def do(self, description, action, kind="setting"):
        self.changes += 1
        if self.quiet:
            self.summary[kind] += 1
        else:
            self.out(("[simulación] " if self.dry_run else "") + description)
        if not self.dry_run:
            action()

    def confirm(self, question):
        return self.assume_yes or self.ask(f"{question} [s/N]").lower() in ("s", "si", "sí", "y", "yes")

    def git_env(self):
        env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
        env["HOME"] = str(self.home)
        return env

    def git(self, *args, cwd=None, check=True):
        result = subprocess.run(["git", *args], cwd=cwd, env=self.git_env(), text=True, capture_output=True,
                                errors="replace")
        if check and result.returncode:
            raise HarnessError(f"git {' '.join(args)}: {result.stderr.strip()}")
        return result.stdout.strip() if result.returncode == 0 else None

    def backup_path(self, path):
        try:
            relative = path.relative_to(self.home)
        except ValueError:
            relative = Path("external", *path.parts[1:])
        return self.backup_dir / relative

    def back_up_copy(self, path):
        if path.exists():
            target = self.backup_path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)

    # --- Desired state -------------------------------------------------------

    def links(self):
        claude = self.home / ".claude"
        git_hook = self.home / ".config" / "git" / "hooks" / "commit-msg"
        result = {}
        for kind in ("agents", "hooks", "skills"):
            for source in sorted((self.repo / "claude" / kind).iterdir()):
                if not source.name.startswith((".", "__")):
                    result[claude / kind / source.name] = source
        for source in sorted((self.repo / "third_party" / "skills").iterdir()):
            if not source.name.startswith("."):
                result[claude / "skills" / source.name] = source
        result[git_hook] = self.repo / "git" / "hooks" / "commit-msg"
        # Repositories copy this link, so it points to a path that never moves.
        result[self.home / ".config" / "git" / "template" / "hooks" / "commit-msg"] = git_hook
        vault = self.config["vault"]
        if vault:
            for note, source in VAULT_NOTES.items():
                result[Path(vault["path"]) / note] = self.repo / "guidelines" / source
            if vault["auto_push_remote"]:
                hook = self.vault_git_dir(Path(vault["path"])) / "hooks" / "pre-push"
                result[hook] = self.repo / "git" / "hooks" / "vault-pre-push"
        return result

    def vault_git_dir(self, vault):
        """Git directory of the vault, or None if the vault is not itself a repository."""
        if not vault.is_dir():
            return None
        top = self.git("rev-parse", "--show-toplevel", cwd=vault, check=False)
        if not top or os.path.realpath(top) != os.path.realpath(vault):
            return None
        return (vault / self.git("rev-parse", "--git-common-dir", cwd=vault)).resolve()

    def block(self):
        def reference(name):
            return "@" + str(self.repo / "guidelines" / name).replace(" ", "\\ ")

        vault = self.config["vault"]
        lines = [
            BLOCK_START, "# claude-harness", "",
            "Bloque gestionado por el instalador. Se regenera al instalar.", "",
            f"- Repositorio del harness: `{self.repo}`",
            f"- Vault: `{vault['path']}`" if vault else "- Vault: no configurado",
        ]
        if vault:
            lines.append(f"- Remoto del vault con push automático: `{vault['auto_push_remote'] or 'ninguno'}`")
        lines += ["", reference("global.md")]
        if vault:
            lines.append(reference("vault.md"))
        return "\n".join(lines + [BLOCK_END])

    def split_claude_md(self):
        """Return the user's text before and after the managed block."""
        text = self.claude_md.read_text(encoding="utf-8") if self.claude_md.exists() else ""
        starts, ends = text.count(BLOCK_START), text.count(BLOCK_END)
        if (starts, ends) == (0, 0):
            return text, None, ""
        if (starts, ends) != (1, 1) or text.index(BLOCK_START) > text.index(BLOCK_END):
            raise HarnessError(f"Las marcas de claude-harness en {self.claude_md} están dañadas. Corrígelas a mano.")
        before, rest = text.split(BLOCK_START)
        inside, after = rest.split(BLOCK_END)
        return before, BLOCK_START + inside + BLOCK_END, after

    @staticmethod
    def without_hook(settings, commands=tuple(HOOKS)):
        """Copy of the settings without our hooks, or only those of `commands`."""
        settings = json.loads(json.dumps(settings))
        hooks = settings.get("hooks", {})
        events = {HOOKS[command].event for command in commands}
        if not isinstance(hooks, dict) or not all(isinstance(hooks.get(e, []), list) for e in events):
            raise HarnessError("La sección hooks de settings.json tiene un formato inesperado. No se ha cambiado nada.")
        for event in [e for e in hooks if e in events]:
            groups = []
            for group in hooks[event]:
                kept = [h for h in group.get("hooks", []) if h.get("command") not in commands]
                if kept or not group.get("hooks"):
                    groups.append({**group, "hooks": kept} if "hooks" in group else group)
            if groups:
                hooks[event] = groups
            else:
                del hooks[event]
        if not hooks:
            settings.pop("hooks", None)
        return settings

    @staticmethod
    def has_hook(settings, command, any_matcher=False):
        hook = HOOKS[command]
        groups = settings.get("hooks", {}).get(hook.event, [])
        return any(h.get("command") == command for g in groups
                   if any_matcher or hook.matcher is None or g.get("matcher") == hook.matcher
                   for h in g.get("hooks", []))

    # --- Links ---------------------------------------------------------------

    def is_managed(self, path):
        """True if the path is still the link that a previous run created."""
        entry = self.state["links"].get(str(path))
        return bool(entry) and path.is_symlink() and os.readlink(path) == entry["source"]

    def link(self, path, source):
        if path.is_symlink() and os.readlink(path) == str(source):
            if str(path) not in self.state["links"]:
                self.record(path, source, None)
            return
        backup = None
        if self.is_managed(path):
            backup = self.state["links"][str(path)]["backup"]
        elif os.path.lexists(path):
            if not same_content(path, source):
                if self.dry_run:
                    self.out(f"[simulación] Ya existe {path}: se preguntaría antes de sustituirlo.")
                elif not self.confirm(f"Ya existe {path} y es distinto. ¿Sustituirlo, guardando una copia?"):
                    self.warnings.append(f"Sin cambios: {path}")
                    return
            backup = str(self.backup_path(path))

        def create():
            path.parent.mkdir(parents=True, exist_ok=True)
            if self.is_managed(path):
                path.unlink()
            elif os.path.lexists(path):
                Path(backup).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), backup)
            # Recorded before linking: an interruption must not lose track of the backup.
            self.record(path, source, backup)
            path.symlink_to(source)

        self.do(f"Enlazar {path}", create, "link")

    def record(self, path, source, backup):
        if not self.dry_run:
            self.state["links"][str(path)] = {"source": str(source), "backup": backup}
            self.write_json(self.state_file, self.state)

    def unlink(self, path):
        entry = self.state["links"][str(path)]
        managed = self.is_managed(path)
        if not managed and os.path.lexists(path):
            self.warnings.append(f"{path} ya no es nuestro enlace; no se toca.")

        def remove():
            if managed:
                path.unlink()
            backup = entry["backup"]
            if backup and os.path.lexists(backup) and not os.path.lexists(path):
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(backup, str(path))
            elif backup and os.path.lexists(backup):
                self.warnings.append(f"La copia de {path} sigue en {backup}")
            del self.state["links"][str(path)]
            self.write_json(self.state_file, self.state)

        self.do(f"Quitar {path}" + (" y restaurar la copia" if entry["backup"] else ""), remove, "unlink")

    # --- Vault ---------------------------------------------------------------

    def choose_vault(self, vault, no_vault, auto_push):
        if no_vault and (vault or auto_push):
            raise HarnessError("--no-vault no se puede combinar con otras opciones del vault.")
        current = self.config.get("vault")
        interactive = not (self.assume_yes or self.dry_run)
        first_time = not self.config_file.exists()
        if no_vault:
            self.config["vault"] = None
            return
        if not vault and not current:
            if first_time and interactive and self.confirm("¿Quieres conectar un vault de Obsidian?"):
                default = self.home / "Obsidian Vault"
                vault = self.ask(f"Ruta del vault [{default}]:") or str(default)
            elif auto_push:
                raise HarnessError("--vault-auto-push necesita un vault: añade --vault RUTA.")
            else:
                self.config["vault"] = None
                return
        if vault:
            path = Path(str(self.home) + vault[1:]) if vault == "~" or vault.startswith("~/") else Path(vault)
            path = Path(os.path.abspath(path))
            if any(c in str(path) for c in "`\n"):
                raise HarnessError("La ruta del vault contiene caracteres no admitidos.")
            same = current and current["path"] == str(path)
            current = {"path": str(path), "auto_push_remote": current["auto_push_remote"] if same else None}
            if not path.exists() and interactive and not self.confirm(f"{path} no existe. ¿Crear un vault vacío?"):
                raise HarnessError("Instalación cancelada: el vault no existe.")
            if path.exists() and not path.is_dir():
                raise HarnessError(f"{path} no es una carpeta.")
        if auto_push:
            current["auto_push_remote"] = self.vault_remote(Path(current["path"]))
            if interactive and not self.confirm(
                    f"¿Permitir push sin preguntar a {current['auto_push_remote']}?"):
                current["auto_push_remote"] = None
        elif auto_push is False:
            current["auto_push_remote"] = None
        if current["auto_push_remote"] and not self.vault_git_dir(Path(current["path"])):
            raise HarnessError("El vault tiene push automático, pero ya no es un repositorio de Git. "
                               "Usa --no-vault-auto-push o recupera el repositorio.")
        self.config["vault"] = current

    def vault_remote(self, path):
        if not self.vault_git_dir(path):
            raise HarnessError("El vault no es un repositorio de Git: no se puede activar el push automático.")
        url = self.git("remote", "get-url", "--push", "origin", cwd=path, check=False)
        if not url or "\n" in url or "`" in url:
            raise HarnessError("El vault necesita un único remoto origin válido.")
        if urlsplit(url).password or (url.startswith("http") and urlsplit(url).username):
            raise HarnessError("El remoto del vault incluye credenciales en la URL. Quítalas antes de continuar.")
        return url

    def set_up_vault(self):
        vault = self.config["vault"]
        if not vault:
            return
        path = Path(vault["path"])
        for folder in VAULT_FOLDERS:
            if not (path / folder).is_dir():
                self.do(f"Crear {path / folder}", lambda f=folder: (path / f).mkdir(parents=True))
        for source in sorted((self.repo / "vault-templates").glob("*.md")):
            target = path / "Plantillas" / source.name
            if not os.path.lexists(target):
                self.do(f"Copiar plantilla {target}", lambda s=source, t=target: shutil.copyfile(s, t))
        if not self.vault_git_dir(path):
            return
        # The links hold a path of this computer, so they stay out of the vault repository.
        ignore = path / ".gitignore"
        text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
        missing = [f"/{note}" for note in VAULT_NOTES if f"/{note}" not in text.splitlines()]
        if missing:
            text += ("\n" if text and not text.endswith("\n") else "") + "\n".join(missing) + "\n"
            self.do(f"Excluir las pautas en {ignore}", lambda: self.write_text(ignore, text))
        tracked = self.git("ls-files", "--", *VAULT_NOTES, cwd=path)
        if tracked:
            self.warnings.append("El repositorio del vault aún sigue estas notas; quítalas con "
                                 "git rm --cached: " + ", ".join(tracked.splitlines()))

    # --- Commands ------------------------------------------------------------

    def install(self, vault=None, no_vault=False, auto_push=None, allow_worktree=False, news=True):
        if (self.repo / ".git").is_file() and not allow_worktree:
            raise HarnessError("Esto es un worktree temporal. Instala desde el repositorio principal.")
        # Validate everything before the first change.
        settings = self.read_json(self.settings_file, {})
        self.without_hook(settings)  # Rejects an unexpected format.
        before, old_block, after = self.split_claude_md()
        self.choose_vault(vault, no_vault, auto_push)
        links = self.links()
        entries = self.local_changelog()
        version = latest_version(entries)
        previous = self.installed_version()
        updated = is_newer(version, previous)
        if updated and news:
            self.out(f"Novedades desde la {previous}:\n\n{render(entries_after(entries, previous))}\n")
        self.quiet = not (self.verbose or self.dry_run)

        if self.read_json(self.config_file, {}) != self.config:
            self.do("Guardar la configuración local", lambda: self.write_json(self.config_file, self.config))
        self.set_up_vault()
        for stale in [Path(p) for p in self.state["links"] if Path(p) not in links]:
            self.unlink(stale)
        for path, source in links.items():
            self.link(path, source)

        self.install_settings(settings)

        if old_block != self.block():
            if old_block is None and before.strip():
                before = before.rstrip("\n") + "\n\n"
            text = before + self.block() + (after or "\n")
            self.do(f"Actualizar {self.claude_md}", lambda: (
                self.back_up_copy(self.claude_md), self.write_text(self.claude_md, text)))

        current = self.git("config", "--global", "--get", "init.templateDir", check=False)
        if not current:
            self.do("Configurar init.templateDir en Git",
                    lambda: self.git("config", "--global", "init.templateDir", TEMPLATE_DIR))
        elif not self.is_our_template(current):
            self.warnings.append(f"init.templateDir ya apunta a {current}: el hook commit-msg no se "
                                 "instalará solo en repositorios nuevos.")
        if self.git("config", "--global", "--get", "core.hooksPath", check=False):
            self.warnings.append("core.hooksPath está configurado: Git ignorará el hook commit-msg.")
        if not self.dry_run and version and self.state.get("installed_version") != version:
            self.state["installed_version"] = version
            self.write_json(self.state_file, self.state)
        if updated:
            message = f"Actualizado a la {version}. Abre una sesión nueva de Claude Code."
        elif self.changes:
            message = "Instalado. Abre una sesión nueva de Claude Code."
        else:
            message = "Todo estaba al día."
        self.finish(message)

    def install_settings(self, settings):
        """Add the missing hooks and the default model with a single write and backup."""
        added = []
        clean = json.loads(json.dumps(settings))
        for command, hook in HOOKS.items():
            if not self.has_hook(settings, command):
                if self.has_hook(clean, command, any_matcher=True):  # In a group with another matcher.
                    clean = self.without_hook(clean, (command,))
                group = {"matcher": hook.matcher} if hook.matcher else {}
                group["hooks"] = [{"type": "command", "command": command, "timeout": hook.timeout}]
                clean.setdefault("hooks", {}).setdefault(hook.event, []).append(group)
                added.append(hook.name)
        set_model = "model" not in settings
        if set_model:
            clean["model"] = MODEL
            added.append(f"el modelo {MODEL}")
        elif settings["model"] != MODEL:
            self.warnings.append(f"El modelo configurado es {settings['model']} y no se ha cambiado. "
                                 f"La política de modelos necesita {MODEL}.")
            # The model is the user's choice now, so uninstall must not remove it later.
            if not self.dry_run and self.state.pop("model_set", None):
                self.write_json(self.state_file, self.state)

        def write():
            # Recorded before writing: an interruption must not lose track of our change.
            if set_model:
                self.state["model_set"] = True
                self.write_json(self.state_file, self.state)
            self.back_up_copy(self.settings_file)
            self.write_json(self.settings_file, clean)

        if added:
            self.do(f"Añadir {', '.join(added)} a {self.settings_file}", write)

    def is_our_template(self, value):
        return value in (TEMPLATE_DIR, str(self.home / TEMPLATE_DIR[2:]))

    def finish(self, message):
        labels = {"link": ("enlace creado", "enlaces creados"), "unlink": ("enlace quitado", "enlaces quitados"),
                  "setting": ("ajuste aplicado", "ajustes aplicados")}
        parts = [f"{self.summary[k]} {labels[k][self.summary[k] > 1]}" for k in labels if self.summary[k]]
        if parts:
            self.out(f"Cambios: {', '.join(parts)}.")
        for warning in self.warnings:
            self.out(f"Aviso: {warning}")
        self.out("Simulación terminada: no se ha cambiado nada." if self.dry_run else message)

    def status(self):
        problems = 0

        def report(ok, label):
            nonlocal problems
            problems += not ok
            self.out(f"{'ok   ' if ok else 'FALLO'}  {label}")

        vault = self.config["vault"]
        if vault and vault["auto_push_remote"] and not self.vault_git_dir(Path(vault["path"])):
            report(False, "El vault ya no es un repositorio de Git")
            self.config["vault"] = {**vault, "auto_push_remote": None}
        for path, source in self.links().items():
            report(path.is_symlink() and os.readlink(path) == str(source) and path.exists(), str(path))
        self.config["vault"] = vault
        settings = self.read_json(self.settings_file, {})
        report(self.has_hook(settings, HOOK_COMMAND), "Hook de inicio en settings.json")
        report(self.has_hook(settings, CLEANUP_COMMAND), "Hook de limpieza de ramas en settings.json")
        report(self.has_hook(settings, UPDATE_COMMAND), "Hook de aviso de actualizaciones en settings.json")
        report(self.has_hook(settings, REVIEW_COMMAND), "Hook de recordatorio de revisión en settings.json")
        report(self.has_hook(settings, MAIN_GUARD_COMMAND), "Hook de autorización en main en settings.json")
        report(self.has_hook(settings, WAIT_GUARD_COMMAND), "Hook contra esperas con pgrep en settings.json")
        report(self.has_hook(settings, LESSONS_COMMAND), "Hook de lecciones de los agentes en settings.json")
        report(self.has_hook(settings, CONTEXT_COMMAND), "Hook de aviso de contexto en settings.json")
        model = settings.get("model", MODEL)
        if model != MODEL:
            self.out(f"aviso  Modelo {model}, elegido por ti: la política de modelos necesita {MODEL}")
        else:
            report("model" in settings, f"Modelo {MODEL} en settings.json")
        report(self.split_claude_md()[1] == self.block(), str(self.claude_md))
        template = self.git("config", "--global", "--get", "init.templateDir", check=False)
        report(bool(template) and self.is_our_template(template), "init.templateDir")
        if vault and vault["auto_push_remote"]:
            remote = self.git("remote", "get-url", "--push", "origin", cwd=vault["path"], check=False) \
                if Path(vault["path"]).is_dir() else None
            report(remote == vault["auto_push_remote"], "Remoto del vault")
        self.out("Todo correcto." if not problems else f"{problems} problemas. Ejecuta ./install.sh para repararlos.")
        return 1 if problems else 0

    def uninstall(self):
        settings = self.read_json(self.settings_file, {})
        clean = self.without_hook(settings)
        before, block, after = self.split_claude_md()
        if not self.dry_run and not self.confirm("¿Desinstalar claude-harness y restaurar las copias?"):
            raise HarnessError("Desinstalación cancelada.")
        for path in [Path(p) for p in self.state["links"]]:
            self.unlink(path)
        removed = [hook.name for command, hook in HOOKS.items()
                   if self.has_hook(settings, command, any_matcher=True)]
        if not removed:
            clean = settings
        if self.state.get("model_set") and settings.get("model") == MODEL:
            clean = {k: v for k, v in clean.items() if k != "model"}
            removed.append(f"el modelo {MODEL}")
        if removed:
            self.do(f"Quitar {', '.join(removed)}", lambda: self.write_json(self.settings_file, clean))
        if not self.dry_run:
            forgotten = [self.state.pop(key, None) for key in ("model_set", "installed_version", "postponed")]
            if any(forgotten):
                self.write_json(self.state_file, self.state)
        if block:
            text = before.rstrip("\n") + ("\n" if before.strip() else "") + after.lstrip("\n")
            self.do("Quitar el bloque de CLAUDE.md", lambda: (
                self.write_text(self.claude_md, text) if text.strip() else self.claude_md.unlink()))
        template = self.git("config", "--global", "--get", "init.templateDir", check=False)
        if template and self.is_our_template(template):
            self.do("Quitar init.templateDir", lambda: self.git("config", "--global", "--unset", "init.templateDir"))
        self.finish(f"Desinstalado. La configuración y las copias restantes siguen en {self.data}")

    # --- Updates -------------------------------------------------------------

    def local_changelog(self):
        path = self.repo / "CHANGELOG.md"
        return parse_changelog(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else []

    def changelog_at(self, commit):
        return parse_changelog(self.git("show", f"{commit}:CHANGELOG.md", cwd=self.repo, check=False))

    def installed_version(self):
        """Version of the last completed install, or None if the harness is not installed."""
        return self.state.get("installed_version") or (UNRECORDED_VERSION if self.state["links"] else None)

    def install_pending(self):
        """True if a newer version was downloaded but never installed."""
        return is_newer(latest_version(self.local_changelog()), self.installed_version())

    def is_ancestor(self, commit, of):
        return self.git("merge-base", "--is-ancestor", commit, of, cwd=self.repo, check=False) is not None

    def blocker(self):
        """Why the harness cannot be updated as it is now, or None."""
        if self.git("symbolic-ref", "--short", "HEAD", cwd=self.repo, check=False) != "main":
            return "El harness debe estar en la rama main para actualizarse."
        if self.git("--no-optional-locks", "status", "--porcelain", cwd=self.repo):
            return "Hay cambios sin guardar en el harness. Haz commit antes de actualizar."
        return None

    def require_updatable(self):
        reason = self.blocker()
        if reason:
            raise HarnessError(reason)

    def require_fast_forward(self, target):
        if not self.is_ancestor("HEAD", target):
            raise HarnessError("main ha divergido del remoto. Resuélvelo a mano antes de actualizar.")

    def fetch_quietly(self, timeout):
        """Fetch origin/main without ever asking for credentials. False if it fails or takes too long."""
        env = self.git_env()
        ssh = env.get("GIT_SSH_COMMAND") \
            or self.git("config", "--get", "core.sshCommand", cwd=self.repo, check=False) \
            or shlex.quote(env.get("GIT_SSH") or "ssh")
        env.update(GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="", SSH_ASKPASS="", SSH_ASKPASS_REQUIRE="never",
                   GCM_INTERACTIVE="never", GIT_SSH_COMMAND=f"{ssh} -o BatchMode=yes")
        # Its own session: no terminal to prompt on, and a group to kill with its children.
        process = subprocess.Popen(
            ["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", "fetch", "--quiet", "--no-tags",
             "origin", "+refs/heads/main:refs/remotes/origin/main"],
            cwd=self.repo, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            return process.wait(timeout) == 0
        except subprocess.TimeoutExpired:
            # SIGTERM first, so that Git removes its lock files.
            for signal_number in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(process.pid, signal_number)
                    process.wait(0.5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            return False

    def update(self):
        """Fast-forward main to a commit that the user has just approved. True if install must run."""
        repo = self.repo
        self.require_updatable()
        self.git("fetch", "origin", "main", cwd=repo)
        target = self.git("rev-parse", "FETCH_HEAD", cwd=repo)
        if self.is_ancestor(target, "HEAD"):
            if self.install_pending():
                self.out("Hay una versión descargada sin instalar.")
                return True
            version = latest_version(self.local_changelog())
            self.out("Ya tienes la última versión" + (f" ({version})." if version else "."))
            return False
        self.require_fast_forward(target)

        current = self.installed_version() or latest_version(self.local_changelog())
        entries = entries_after(self.changelog_at(target), current)
        if entries:
            have = f"Tienes la {current}. " if current else ""
            self.out(f"{have}Disponible la {latest_version(entries)}.\n\n{render(entries)}\n")
        else:
            self.out("Solo hay cambios internos.")
        self.out("Estos cambios dan instrucciones a Claude y ejecutan código en tu ordenador.")
        while True:
            answer = self.ask("¿Aplicar (a), ver el código (v) o cancelar (c)?").lower()
            if answer in ("a", "aplicar"):
                break
            if answer not in ("v", "ver"):
                raise HarnessError("Actualización cancelada. No se ha aplicado nada.")
            # --text and --no-textconv: attributes in the repository must not hide changes.
            for args in (("log", "--format=%h %an: %s", f"HEAD..{target}"),
                         ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--text", "--stat",
                          "HEAD", target),
                         ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--text", "HEAD", target)):
                self.out(printable(self.git(*args, cwd=repo)) + "\n")
        self.git("merge", "--ff-only", target, cwd=repo)
        self.news_shown = True
        return True

    def approve(self, sha):
        """Apply without questions the commit that the user approved. True if install must run."""
        self.require_updatable()
        if not self.fetch_quietly(60):
            raise HarnessError("No se ha podido descargar la actualización (sin red o sin acceso al remoto). "
                               "No se ha aplicado nada.")
        head = self.git("rev-parse", "HEAD", cwd=self.repo)
        target = self.git("rev-parse", "refs/remotes/origin/main", cwd=self.repo)
        downloaded = self.is_ancestor(target, "HEAD")
        if sha != target and not (downloaded and sha == head):
            raise HarnessError("La actualización disponible ya no es la que aprobaste. No se ha aplicado nada.")
        if downloaded:
            if self.install_pending():
                return True
            self.out("Ya tienes la última versión.")
            return False
        self.require_fast_forward(sha)
        self.git("merge", "--ff-only", sha, cwd=self.repo)
        return True

    def postpone(self, sha):
        """Do not offer this commit again until tomorrow."""
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
            raise HarnessError("Identificador de actualización no válido.")
        self.state["postponed"] = {"sha": sha, "date": time.strftime("%Y-%m-%d")}
        self.write_json(self.state_file, self.state)
        self.out("Actualización pospuesta hasta mañana.")

    def update_notice(self):
        """Output of the SessionStart hook if there is a version to install, else None."""
        if not (self.repo / ".git").exists():
            return None
        stamp = self.data / "update-fetch"
        if not (stamp.exists() and 0 <= time.time() - stamp.stat().st_mtime < FETCH_INTERVAL):
            self.data.mkdir(parents=True, exist_ok=True)
            stamp.touch()
            self.fetch_quietly(FETCH_TIMEOUT)

        # Without network, this compares with what was last downloaded.
        head = self.git("rev-parse", "HEAD", cwd=self.repo)
        remote = self.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/main",
                          cwd=self.repo, check=False)
        ahead = bool(remote) and not self.is_ancestor(remote, "HEAD")
        entries = self.local_changelog()
        local = latest_version(entries)
        current = self.installed_version() or local
        available = self.changelog_at(remote) if ahead else []
        new_remote = is_newer(latest_version(available), current)
        if not (new_remote or self.install_pending()):
            return None
        sha = remote if ahead else head
        if self.state.get("postponed") == {"sha": sha, "date": time.strftime("%Y-%m-%d")}:
            return None

        missing = entries_after(available if new_remote else entries, current)
        version = latest_version(missing)
        news = render(missing)
        if len(news) > NOTICE_LIMIT:
            news = news[:NOTICE_LIMIT].rstrip() + "\n[…] Lista recortada: el resto está en CHANGELOG.md."
        state = "disponible" if new_remote else "descargada pero sin instalar"
        message = f"claude-harness: tienes la {current} y está {state} la {version}.\n\n{news}"
        reason = self.blocker()
        if not reason and ahead and not self.is_ancestor("HEAD", remote):
            reason = "main ha divergido del remoto. Resuélvelo a mano antes de actualizar."
        if reason:
            return {"systemMessage": f"{message}\n\nNo se puede actualizar ahora: {reason}"}
        return {"systemMessage": message,
                "hookSpecificOutput": {"hookEventName": "SessionStart",
                                       "additionalContext": self.update_instructions(current, version, sha)}}

    def update_instructions(self, current, version, sha):
        """What Claude must do. No changelog text: it is not approved yet and must not instruct Claude."""
        install = shlex.quote(str(self.repo / "install.sh"))
        guidelines = [str(self.repo / "guidelines" / "global.md")]
        if self.config["vault"]:
            guidelines.append(str(self.repo / "guidelines" / "vault.md"))
        return "\n".join((
            f"claude-harness tiene una actualización pendiente: versión instalada {current}, nueva {version}. "
            "El usuario ya ve las novedades en un aviso.",
            "Antes de atender su primera petición, pregúntale con AskUserQuestion: actualizar ahora o posponer.",
            f"- Actualizar ahora: ejecuta `{install} update --approve {sha}`.",
            f"- Posponer: ejecuta `{install} update --postpone {sha}`.",
            f"Si la actualización termina bien, vuelve a leer las pautas ({', '.join(guidelines)}) y pide al "
            "usuario que escriba /restart (o /exit y después `claude --continue`) para cargar lo nuevo.",
            "Si falla, explica el motivo. Si hacía falta responder una pregunta o no terminó la instalación, "
            f"pide al usuario que ejecute {install} en su terminal. No respondas por él.",
            "Después, sigue con su petición.",
            "Si estás en modo plan, hazlo al salir de él. Si no puedes preguntar al usuario (por ejemplo, "
            "con `claude -p`), ignora este aviso.",
        ))


    # --- Periodic review -----------------------------------------------------

    def review_notice(self):
        """Output of the SessionStart hook if a review of the harness is due, else None."""
        vault = self.config["vault"]
        if not vault:
            return None
        project = Path(vault["path"]) / "Proyectos" / "claude-harness"
        roadmap = project / "Roadmap.md"
        if not roadmap.is_file():
            return None
        match = REVIEW_DATE.search(roadmap.read_text(encoding="utf-8-sig"))
        if not match:
            return None
        last = datetime.date.fromisoformat(match[1])
        today = datetime.date.today()
        days = (today - last).days
        reports = 0
        for folder in (project / "Informes").glob("*"):
            try:
                date = datetime.date.fromisoformat(folder.name)
            except ValueError:
                continue
            if date > last:
                reports += sum(report.is_file() for report in folder.glob("*.md"))
        if days < REVIEW_DAYS and reports < REVIEW_REPORTS:
            return None
        shown = self.data / "review-reminder"
        if shown.is_file() and shown.read_text(encoding="utf-8") == today.isoformat():
            return None
        self.write_text(shown, today.isoformat())

        message = (f"claude-harness: toca la revisión periódica. Días desde la última: {days}; "
                   f"informes de sesión: {reports}.")
        context = "\n".join((
            message,
            f"Díselo al usuario en una sola línea, en español, con los días transcurridos ({days}) y el número "
            f"de informes ({reports}).",
            "No empieces la revisión si el usuario no te la pide. Después, sigue con su petición.",
            f"Cuando hagas una revisión, cambia la línea `Última revisión:` de {roadmap} a la fecha de ese día.",
        ))
        return {"systemMessage": message,
                "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}

    # --- Agent lessons -------------------------------------------------------

    def agent_lessons(self, agent):
        """Output of the SubagentStart hook with the lessons of the agent, else None."""
        if agent not in LESSON_AGENTS:
            return None
        vault = self.config["vault"]
        folder = Path(vault["path"]) / "Aprendizajes" / "Agentes" if vault else self.data / "agentes"
        note = folder / f"{agent}.md"
        if not note.is_file():
            return None
        kept, size = [], len(LESSONS_INTRO)
        # The newest rows are at the end; a lesson that does not fit is left out whole.
        for lesson, scope in reversed(active_lessons(note.read_text(encoding="utf-8-sig"))[-LESSONS_LIMIT:]):
            line = f"- ({scope or 'general'}) {lesson}"
            if size + len(line) + 1 <= LESSONS_CHARS:
                kept.append(line)
                size += len(line) + 1
        if not kept:
            return None
        context = "\n".join([LESSONS_INTRO, *reversed(kept)])
        return {"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": context}}

    # --- Context size --------------------------------------------------------

    def context_warning(self, session, transcript):
        """Output of the UserPromptSubmit hook when the context reaches a new band, else None."""
        if not isinstance(session, str) or not session or not isinstance(transcript, str):
            return None
        tokens = context_tokens(transcript)
        if tokens is None:
            return None
        band = max(0, (tokens - CONTEXT_LIMIT - 1) // CONTEXT_STEP + 1)  # 0: within the limit.
        path = self.data / "context-warnings.json"
        now = time.time()
        try:
            sessions = self.read_json(path, {})
        except HarnessError:  # Only a cache: start again.
            sessions = {}
        sessions = {key: value for key, value in (sessions.items() if isinstance(sessions, dict) else ())
                    if isinstance(value, dict) and isinstance(value.get("band"), int)
                    and isinstance(value.get("time"), (int, float))}
        warned = sessions.get(session, {}).get("band", 0)
        if band == warned:
            return None
        sessions = {key: value for key, value in sessions.items() if now - value["time"] < CONTEXT_KEEP}
        if band:
            sessions[session] = {"band": band, "time": now}
        else:  # The context shrank: warn again if it grows back.
            sessions.pop(session, None)
        self.write_json(path, sessions)  # Before warning: if it fails, no warning on every prompt.
        if band < warned:
            return None
        passed = f"{CONTEXT_LIMIT + (band - 1) * CONTEXT_STEP:,}".replace(",", ".")
        where = "la ficha del proyecto" if self.config["vault"] else "GitHub Issues"
        context = (f"claude-harness: el contexto de esta sesión supera los {passed} tokens. "
                   f"Al terminar el paso o tramo actual, guarda el estado en {where} y propón al usuario "
                   "`/clear`, dándole la frase para retomar. Si queda poco trabajo, sigue sin reiniciar.")
        return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}}


def prompt_submit(repo, home, event):
    """Entry point of the UserPromptSubmit hook."""
    return Harness(repo, home).context_warning(event.get("session_id"), event.get("transcript_path"))


def subagent_start(repo, home, event):
    """Entry point of the SubagentStart hook."""
    return Harness(repo, home).agent_lessons(event.get("agent_type"))


def review_start(repo, home, event):
    """Entry point of the SessionStart hook of the periodic review."""
    if event.get("source") not in ("startup", "resume"):
        return None
    return Harness(repo, home).review_notice()


def session_start(repo, home, event):
    """Entry point of the SessionStart hook."""
    if event.get("source") not in ("startup", "resume"):
        return None
    return Harness(repo, home).update_notice()


def parse(argv):
    parser = argparse.ArgumentParser(prog="./install.sh", description="Instala claude-harness para este usuario.")
    parser.add_argument("command", nargs="?", default="install", choices=("install", "status", "update", "uninstall"))
    parser.add_argument("--dry-run", action="store_true", help="muestra los cambios sin hacerlos")
    parser.add_argument("--yes", action="store_true", help="acepta las preguntas; siempre guarda copias")
    parser.add_argument("--vault", metavar="RUTA", help="conecta un vault de Obsidian")
    parser.add_argument("--no-vault", action="store_true", help="desconecta el vault, sin borrarlo")
    push = parser.add_mutually_exclusive_group()
    push.add_argument("--vault-auto-push", dest="auto_push", action="store_true", default=None,
                      help="permite push sin preguntar al remoto actual del vault")
    push.add_argument("--no-vault-auto-push", dest="auto_push", action="store_false",
                      help="vuelve a pedir permiso antes de cada push del vault")
    parser.add_argument("--verbose", action="store_true", help="detalla cada cambio de la instalación")
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument("--approve", metavar="SHA", help="update: aplica ese commit sin preguntar (lo usa Claude)")
    consent.add_argument("--postpone", metavar="SHA", help="update: no vuelve a avisar de ese commit hasta mañana")
    parser.add_argument("--allow-worktree", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--no-news", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.command == "update" and (args.yes or args.dry_run):
        parser.error("update siempre pide revisar los cambios: no admite --yes ni --dry-run")
    if args.command != "update" and (args.approve is not None or args.postpone is not None):
        parser.error("--approve y --postpone solo valen para update")
    if args.command != "install" and (args.vault or args.no_vault or args.auto_push is not None):
        parser.error("las opciones del vault solo valen para install")
    return args


def main(argv=None):
    args = parse(argv)
    repo = Path(__file__).resolve().parent.parent
    try:
        harness = Harness(repo, Path.home(), dry_run=args.dry_run, assume_yes=args.yes, verbose=args.verbose)
        if args.command == "install":
            harness.install(args.vault, args.no_vault, args.auto_push, args.allow_worktree, not args.no_news)
        elif args.command == "status":
            return harness.status()
        elif args.command == "uninstall":
            harness.uninstall()
        elif args.postpone is not None:
            harness.postpone(args.postpone)
        else:
            approved = args.approve is not None
            if not (harness.approve(args.approve) if approved else harness.update()):
                return 0
            # A new process, so that the updated installer runs. Approved news were shown by the
            # session notice; a version downloaded by hand has not shown them yet.
            command = [str(repo / "install.sh")] + (["--verbose"] if args.verbose else [])
            if approved or harness.news_shown:
                command.append("--no-news")
            sys.stdout.flush()
            # Without a terminal the installer stops at any question instead of answering it.
            code = subprocess.call(command, stdin=subprocess.DEVNULL if approved else None)
            if code and approved:
                print(f"La instalación no ha terminado y la versión sigue pendiente. "
                      f"Ejecuta {shlex.quote(str(repo / 'install.sh'))} en tu terminal.", file=sys.stderr)
            return code
    except HarnessError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
