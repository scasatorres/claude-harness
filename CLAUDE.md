# claude-harness

Instalador y configuración global de Claude Code. Lee `README.md` para la estructura.

- **Esta carpeta está activa:** la configuración del usuario enlaza a estos archivos. Mantenla siempre en `main`. Desarrolla en un worktree: `git worktree add ../claude-harness-<tema> -b <tipo>/<tema>`.
- **Código:** siempre mediante pull request. Solo los cambios limitados a `guidelines/` pueden ir directos a `main`.
- **Datos personales:** nada de rutas, usuarios, remotos ni datos del vault. Eso va en `~/.config/claude-harness/`. Los tests lo comprueban.
- **Tests:** `python3 -m unittest discover -s tests`. Usan una carpeta de usuario temporal; nunca ejecutes el instalador contra la real para probar.
- **Compatibilidad:** Python 3.9, sin dependencias, macOS y Linux.
- **`third_party/`:** no se edita. Consulta `third_party/README.md` para actualizar.
- Si hay un vault configurado, la ficha está en `Proyectos/claude-harness/Ficha.md`.
