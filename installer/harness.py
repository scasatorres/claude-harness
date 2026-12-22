"""Installer for claude-harness. Standard library only."""
import argparse
import filecmp
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

BLOCK_START = "<!-- claude-harness:start -->"
BLOCK_END = "<!-- claude-harness:end -->"
HOOK_COMMAND = 'sh "$HOME/.claude/hooks/caveman_reminder.sh"'
CLEANUP_COMMAND = 'python3 -I "$HOME/.claude/hooks/clean_branches_hook.py" 2>/dev/null || true'
# Our SessionStart hooks: command and name shown to the user.
SESSION_HOOKS = {HOOK_COMMAND: "el hook de inicio", CLEANUP_COMMAND: "el hook de limpieza de ramas"}
TEMPLATE_DIR = "~/.config/git/template"
MODEL = "opusplan"  # Opus in plan mode, Sonnet otherwise.
VAULT_NOTES = {"Pautas globales.md": "global.md", "Pautas del vault.md": "vault.md"}
VAULT_FOLDERS = ("Proyectos", "Aprendizajes", "Plantillas")


class HarnessError(Exception):
    """An expected problem, shown to the user without a traceback."""


def terminal_ask(question):
    if not sys.stdin.isatty():
        raise HarnessError(f"Hace falta una respuesta y no hay terminal: {question}")
    return input(question + " ").strip()


def printable(text):
    """Expose control characters, which could hide part of a diff in a terminal."""
    return "".join(c if c in "\n\t" or c.isprintable() else repr(c)[1:-1] for c in text)


def same_content(a, b):
    if a.is_symlink() or not a.exists():
        return False
    if a.is_file() and b.is_file():
        return filecmp.cmp(a, b, shallow=False)
    if a.is_dir() and b.is_dir():
        names = sorted(p.name for p in a.iterdir())
        return names == sorted(p.name for p in b.iterdir()) and all(same_content(a / n, b / n) for n in names)
    return False


class Harness:
    def __init__(self, repo, home, ask=terminal_ask, out=print, dry_run=False, assume_yes=False):
        self.repo = Path(repo)
        self.home = Path(home)
        self.ask = ask
        self.out = out
        self.dry_run = dry_run
        self.assume_yes = assume_yes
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

    def do(self, description, action):
        self.changes += 1
        self.out(("[simulación] " if self.dry_run else "") + description)
        if not self.dry_run:
            action()

    def confirm(self, question):
        return self.assume_yes or self.ask(f"{question} [s/N]").lower() in ("s", "si", "sí", "y", "yes")

    def git(self, *args, cwd=None, check=True):
        env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
        env["HOME"] = str(self.home)
        result = subprocess.run(["git", *args], cwd=cwd, env=env, text=True, capture_output=True, errors="replace")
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
    def without_hook(settings):
        """Copy of the settings without our SessionStart hooks."""
        settings = json.loads(json.dumps(settings))
        hooks = settings.get("hooks", {})
        if not isinstance(hooks, dict) or not isinstance(hooks.get("SessionStart", []), list):
            raise HarnessError("La sección hooks de settings.json tiene un formato inesperado. No se ha cambiado nada.")
        groups = []
        for group in hooks.get("SessionStart", []):
            kept = [h for h in group.get("hooks", []) if h.get("command") not in SESSION_HOOKS]
            if kept or not group.get("hooks"):
                groups.append({**group, "hooks": kept} if "hooks" in group else group)
        if groups:
            hooks["SessionStart"] = groups
        else:
            hooks.pop("SessionStart", None)
        if not hooks:
            settings.pop("hooks", None)
        return settings

    @staticmethod
    def has_hook(settings, command):
        groups = settings.get("hooks", {}).get("SessionStart", [])
        return any(h.get("command") == command for g in groups for h in g.get("hooks", []))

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

        self.do(f"Enlazar {path}", create)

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

        self.do(f"Quitar {path}" + (" y restaurar la copia" if entry["backup"] else ""), remove)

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

    def install(self, vault=None, no_vault=False, auto_push=None, allow_worktree=False):
        if (self.repo / ".git").is_file() and not allow_worktree:
            raise HarnessError("Esto es un worktree temporal. Instala desde el repositorio principal.")
        # Validate everything before the first change.
        settings = self.read_json(self.settings_file, {})
        self.without_hook(settings)  # Rejects an unexpected format.
        before, old_block, after = self.split_claude_md()
        self.choose_vault(vault, no_vault, auto_push)
        links = self.links()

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
        self.finish("Instalado. Abre una sesión nueva de Claude Code." if self.changes else "Todo estaba al día.")

    def install_settings(self, settings):
        """Add the missing hooks and the default model with a single write and backup."""
        added = []
        clean = json.loads(json.dumps(settings))
        for command, name in SESSION_HOOKS.items():
            if not self.has_hook(settings, command):
                clean.setdefault("hooks", {}).setdefault("SessionStart", []).append(
                    {"hooks": [{"type": "command", "command": command, "timeout": 5}]})
                added.append(name)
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
        removed = [name for command, name in SESSION_HOOKS.items() if self.has_hook(settings, command)]
        if not removed:
            clean = settings
        if self.state.get("model_set") and settings.get("model") == MODEL:
            clean = {k: v for k, v in clean.items() if k != "model"}
            removed.append(f"el modelo {MODEL}")
        if removed:
            self.do(f"Quitar {', '.join(removed)}", lambda: self.write_json(self.settings_file, clean))
        if not self.dry_run and self.state.pop("model_set", None):
            self.write_json(self.state_file, self.state)
        if block:
            text = before.rstrip("\n") + ("\n" if before.strip() else "") + after.lstrip("\n")
            self.do("Quitar el bloque de CLAUDE.md", lambda: (
                self.write_text(self.claude_md, text) if text.strip() else self.claude_md.unlink()))
        template = self.git("config", "--global", "--get", "init.templateDir", check=False)
        if template and self.is_our_template(template):
            self.do("Quitar init.templateDir", lambda: self.git("config", "--global", "--unset", "init.templateDir"))
        self.finish(f"Desinstalado. La configuración y las copias restantes siguen en {self.data}")

    def update(self):
        """Fast-forward main to a commit whose full diff the user has just reviewed."""
        repo = self.repo
        if self.git("symbolic-ref", "--short", "HEAD", cwd=repo, check=False) != "main":
            raise HarnessError("El harness debe estar en la rama main para actualizarse.")
        if self.git("status", "--porcelain", cwd=repo):
            raise HarnessError("Hay cambios sin guardar en el harness. Haz commit antes de actualizar.")
        self.git("fetch", "origin", "main", cwd=repo)
        target = self.git("rev-parse", "FETCH_HEAD", cwd=repo)
        if self.git("merge-base", "--is-ancestor", target, "HEAD", cwd=repo, check=False) is not None:
            self.out("Ya tienes la última versión.")
            return False
        if self.git("merge-base", "--is-ancestor", "HEAD", target, cwd=repo, check=False) is None:
            raise HarnessError("main ha divergido del remoto. Resuélvelo a mano antes de actualizar.")
        # --text and --no-textconv: attributes in the repository must not hide changes.
        for args in (("log", "--format=%h %an: %s", f"HEAD..{target}"),
                     ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--text", "--stat", "HEAD", target),
                     ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--text", "HEAD", target)):
            self.out(printable(self.git(*args, cwd=repo)) + "\n")
        self.out("Estos cambios dan instrucciones a Claude y ejecutan código en tu ordenador.")
        if self.ask("¿Los has revisado y quieres aplicarlos? [s/N]").lower() not in ("s", "si", "sí", "y", "yes"):
            raise HarnessError("Actualización cancelada. No se ha aplicado nada.")
        self.git("merge", "--ff-only", target, cwd=repo)
        return True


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
    parser.add_argument("--allow-worktree", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.command == "update" and (args.yes or args.dry_run):
        parser.error("update siempre pide revisar los cambios: no admite --yes ni --dry-run")
    if args.command != "install" and (args.vault or args.no_vault or args.auto_push is not None):
        parser.error("las opciones del vault solo valen para install")
    return args


def main(argv=None):
    args = parse(argv)
    repo = Path(__file__).resolve().parent.parent
    try:
        harness = Harness(repo, Path.home(), dry_run=args.dry_run, assume_yes=args.yes)
        if args.command == "install":
            harness.install(args.vault, args.no_vault, args.auto_push, args.allow_worktree)
        elif args.command == "status":
            return harness.status()
        elif args.command == "uninstall":
            harness.uninstall()
        elif harness.update():
            # A new process, so that the updated installer runs.
            return subprocess.call([str(repo / "install.sh")])
    except HarnessError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
