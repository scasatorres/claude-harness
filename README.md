# claude-harness

Configuración personal de Claude Code, instalable en cualquier ordenador: pautas globales, subagentes, skills y hooks.

## Requisitos

macOS o Linux, Claude Code, Git y Python 3.9 o posterior. En Windows, usar WSL.

## Instalación

```bash
git clone <url-del-repositorio> ~/git/claude-harness
cd ~/git/claude-harness
./install.sh --dry-run   # muestra qué cambiará
./install.sh
```

Después, abre una sesión nueva de Claude Code. Se aplica a todos los proyectos de tu usuario.

El instalador crea enlaces hacia esta carpeta. Si la mueves, ejecuta `./install.sh` de nuevo. Si un archivo tuyo coincide con uno del harness, pregunta antes de sustituirlo y guarda una copia.

## Comandos

| Comando | Qué hace |
| --- | --- |
| `./install.sh` | Instala o repara. Se puede repetir sin duplicar nada. |
| `./install.sh status` | Comprueba la instalación. |
| `./install.sh update` | Muestra los cambios nuevos y los aplica si los apruebas. |
| `./install.sh uninstall` | Quita el harness y restaura las copias. |

Para actualizar, usa `update` en lugar de `git pull`: con enlaces, `git pull` activa el código nuevo sin que lo revises.

## Qué instala

| Pieza | Función |
| --- | --- |
| `guidelines/` | Pautas que Claude carga en cada sesión. |
| `claude/agents/git.md` | Subagente con Haiku para ramas, commits, push y pull requests. |
| `claude/agents/pr-reviewer.md` | Subagente con Sonnet que revisa pull requests sin modificar nada. |
| `claude/hooks/review_guard.py` | Solo deja a ese subagente ejecutar comandos de lectura de una lista cerrada. |
| `claude/skills/pr-review/` | Skill `/pr-review`, para pedir una revisión a mano. |
| `claude/hooks/git_guard.py` | Bloquea en ese subagente las formas habituales de operaciones destructivas. |
| `claude/hooks/caveman_reminder.sh` | Recuerda activar `caveman` al iniciar cada sesión. |
| `"model": "opusplan"` en `settings.json` | Usa Opus en modo plan y Sonnet en el resto. |
| `claude/skills/git/` | Skill `/git`, para lanzar el subagente a mano. |
| `claude/skills/git/pull_request_template.md` | Plantilla común de pull request, para proyectos sin una propia. |
| `git/hooks/commit-msg` | Rechaza commits que no sigan Conventional Commits. |
| `third_party/` | Skills `caveman`, `grilling`, `grill-me` y `find-skills`, con versión fija. |

El hook `commit-msg` se instala solo en los repositorios que crees o clones después. En uno existente, ejecuta `git init` dentro: no borra nada. No actúa en proyectos que usen `core.hooksPath`, como los que tienen Husky.

## Modelo

El instalador solo añade `opusplan` si no tienes un modelo configurado, y `uninstall` solo lo quita si lo añadió él; si después cambias de modelo y vuelves a instalar, deja de considerarlo suyo. Si falta `model` (por ejemplo, porque lo has borrado), al reinstalar lo añade de nuevo. Para usar otro, cambia `model` en `~/.claude/settings.json` o usa `/model`: el instalador lo respetará y avisará de que la política de modelos de las pautas necesita `opusplan`.

## Vault de Obsidian (opcional)

```bash
./install.sh --vault "~/Mi vault"
./install.sh --vault-auto-push      # permite push sin preguntar a su remoto actual
./install.sh --no-vault-auto-push
./install.sh --no-vault             # lo desconecta, sin borrarlo
```

Añade al vault las carpetas y plantillas que falten y enlaces a las pautas, que puedes editar desde Obsidian. Los cambios se guardan en este repositorio, no en el del vault.

## Seguridad

- La ruta y el remoto del vault se guardan solo en `~/.config/claude-harness/config.json`, fuera del repositorio. Un fork no los recibe ni obtiene acceso al vault.
- El push automático está desactivado por defecto. Al activarlo, un hook `pre-push` rechaza cualquier remoto distinto del configurado.
- Los hooks y las pautas actúan con acceso a tus archivos. Revisa cada pull request como código, también los que solo cambian Markdown.

## Desarrollo

```bash
python3 -m unittest discover -s tests
```

Los tests usan una carpeta de usuario temporal. Las normas para contribuir están en `CLAUDE.md`.
