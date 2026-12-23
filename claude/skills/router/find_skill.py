"""Print the SKILL.md path of a mattpocock-skills skill, or list the skills.

The router reads this file to follow skills that Claude cannot invoke.
"""
import json
import re
import sys
from pathlib import Path

PLUGIN = "mattpocock-skills"
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


class SkillError(Exception):
    """An expected problem, shown to the user without a traceback."""


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SkillError(f"No existe {path}.")
    except (OSError, ValueError, RecursionError) as error:
        raise SkillError(f"No se puede leer {path}: {error}")
    if not isinstance(value, dict):
        raise SkillError(f"{path} debe contener un objeto JSON.")
    return value


def disabled(home, cwd, key):
    """Whether the settings that apply in cwd turn the plugin off."""
    enabled = True
    files = [home / ".claude" / "settings.json"]
    root = next((folder for folder in (cwd, *cwd.parents) if (folder / ".git").exists()), cwd)
    for folder in dict.fromkeys((root, cwd)):
        files += [folder / ".claude" / name for name in ("settings.json", "settings.local.json")]
    for path in files:  # Later files win.
        try:
            enabled = read_json(path).get("enabledPlugins", {}).get(key, enabled)
        except (SkillError, AttributeError):
            continue
    return enabled is False


def applies(entry, cwd):
    """Whether an installation reaches cwd: project and local ones only reach their project."""
    if entry.get("scope") not in ("project", "local"):
        return True
    project = entry.get("projectPath")
    if not isinstance(project, str):
        return False
    project = Path(project).resolve()
    return project == cwd or project in cwd.parents


def plugin_folder(home, cwd):
    registry = home / ".claude" / "plugins" / "installed_plugins.json"
    missing = f"El plugin {PLUGIN} no está instalado."
    if not registry.exists():
        raise SkillError(f"{missing} No existe {registry}.")
    plugins = read_json(registry).get("plugins")
    if not isinstance(plugins, dict):
        raise SkillError(f"{registry} no tiene el formato esperado.")
    entries = [(key, entry) for key, value in plugins.items()
               if key.split("@")[0] == PLUGIN and isinstance(value, list)
               for entry in value
               if isinstance(entry, dict) and isinstance(entry.get("installPath"), str)
               and applies(entry, cwd)]
    if not entries:
        raise SkillError(missing)
    entries = [entry for key, entry in entries if not disabled(home, cwd, key)]
    if not entries:
        raise SkillError(f"El plugin {PLUGIN} está desactivado.")
    entries.sort(key=lambda entry: entry.get("scope") != "user")
    for entry in entries:
        folder = Path(entry["installPath"])
        if folder.is_absolute() and folder.is_dir():
            return folder.resolve()
    raise SkillError(f"Falta la carpeta del plugin {PLUGIN}: {entries[0]['installPath']}")


def skills(folder):
    """Published skills of the plugin: name to folder, as its manifest declares them."""
    manifest = folder / ".claude-plugin" / "plugin.json"
    paths = read_json(manifest).get("skills")
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        raise SkillError(f"{manifest} no tiene una lista de skills.")
    return {Path(path).name: folder / path for path in paths}


def find(folder, name):
    if not NAME.fullmatch(name):
        raise SkillError(f"Nombre de skill no válido: {name!r}")
    available = skills(folder)
    if name not in available:
        raise SkillError(f"El plugin {PLUGIN} no tiene la skill {name}.")
    path = (available[name] / "SKILL.md").resolve()
    if folder not in path.parents:
        raise SkillError(f"La skill {name} apunta fuera de la carpeta del plugin.")
    if not path.is_file():
        raise SkillError(f"Falta el archivo {path}.")
    return path


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) > 1:
        print("Uso: find_skill.py [nombre]", file=sys.stderr)
        return 2
    try:
        folder = plugin_folder(Path.home(), Path.cwd().resolve())
        if argv:
            print(find(folder, argv[0]))
        else:
            print("\n".join(sorted(skills(folder))))
    except SkillError as error:
        print(error, file=sys.stderr)
        return 1
    except OSError as error:  # The plugin folder itself may be unreadable.
        print(f"No se puede leer el plugin {PLUGIN}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
