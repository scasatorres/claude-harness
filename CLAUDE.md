# claude-harness

Instalador y configuración global de Claude Code. Lee `README.md` para la estructura.

- **Esta carpeta está activa:** la configuración del usuario enlaza a estos archivos. Mantenla siempre en `main`. Desarrolla en un worktree: `git worktree add .claude/worktrees/<tema> -b <tipo>/<tema>`, desde esta carpeta principal.
- **Código:** siempre mediante pull request. Excepción propia de este repositorio a la norma global: los cambios limitados a `guidelines/` pueden ir directos a `main`, con autorización para el commit y para el push.
- **Changelog:** todo cambio que note el usuario (`feat`, `fix`, `perf`, `revert` o incompatible) añade una versión a `CHANGELOG.md`, también en los commits directos de `guidelines/`. `feat` sube la segunda cifra, `fix` y `perf` la tercera, y un cambio incompatible la primera. Escríbelo para el usuario, sin nombres de funciones ni hashes, con las secciones `Novedades`, `Mejoras`, `Correcciones` y `Qué tienes que hacer` (solo las necesarias). La CI lo comprueba en los pull requests.
- **Datos personales:** nada de rutas, usuarios, remotos ni datos del vault. Eso va en `~/.config/claude-harness/`. Los tests lo comprueban.
- **Tests:** `python3 tests/run.py` (en paralelo; solo muestra los fallos y un resumen). Usan una carpeta de usuario temporal; nunca ejecutes el instalador contra la real para probar.
- **Topes de palabras:** los textos que carga Claude tienen uno (`tests/test_context_size.py`). Sin margen, mueve a otro archivo, sin reescribirlo, lo que solo necesitan algunos casos; no comprimas ni toques reglas ajenas. Subir un tope requiere permiso del usuario.
- **Compatibilidad:** Python 3.9, sin dependencias, macOS y Linux.
- **Textos con tope:** si un tope o un test impide añadir algo, no reescribas texto ajeno para que quepa: para y dilo.
- **Dos idiomas:** las dos versiones de un documento afirman lo mismo, también el significado de cada símbolo.
- **Hooks que leen comandos:** parten del análisis de shell de `claude/hooks/role_guard.py`, no de expresiones regulares nuevas.
- **`third_party/`:** no se edita. Consulta `third_party/README.md` para actualizar.
- Si hay un vault configurado, la ficha está en `Proyectos/claude-harness/Ficha.md`.

## Agent skills

### Issue tracker

Las tareas van en GitHub Issues. Ver `docs/agents/issue-tracker.md`.

### Triage labels

Etiquetas por defecto. Ver `docs/agents/triage-labels.md`.

### Domain docs

Contexto único (`single-context`). Ver `docs/agents/domain.md`.
