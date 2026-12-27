[English](README.md) | **Español**

# claude-harness

Mi configuración global de [Claude Code](https://code.claude.com/docs) como código instalable: pautas, subagentes, skills y hooks de control que convierten un asistente de programación en un flujo de ingeniería supervisado.

**El problema.** Un agente de IA con acceso a tus archivos y credenciales puede hacer commit directo a `main`, revisar su propio código, gastar un modelo caro en trabajo mecánico u obedecer un texto escrito en un pull request. Y su configuración suele vivir, sin versiones ni tests, en un solo ordenador. Este repositorio pone esa configuración bajo control de versiones, la prueba y la instala en cualquier macOS o Linux con un comando. Se aplica a todos los proyectos del usuario que la instala.

El harness habla con su usuario en español: las pautas, los mensajes del instalador y los informes están en ese idioma.

## Qué demuestra técnicamente

- **Hooks como barreras.** Hooks en Python examinan las llamadas a herramientas antes de ejecutarlas: preguntan antes de un commit o push a `main`, limitan lo que cada subagente puede ejecutar o editar y mantienen al revisor de reserva en solo lectura. Sus límites conocidos están escritos.
- **Subagentes con un modelo elegido para cada trabajo.** Haiku para Git, Sonnet para código, tests, diseño, investigación y revisión, Opus para planificar y, fuera de ahí, solo con tu permiso. Cada subagente tiene sus instrucciones y, donde importa, herramientas limitadas o un control.
- **Un flujo de revisión con segunda opinión.** Los pull requests los revisa OpenAI Codex, ejecutado sin herramientas, o un subagente de Claude en solo lectura cuando Codex no puede. El usuario fusiona.
- **Seguridad desde el diseño.** Consentimiento por proyecto antes de enviar código a OpenAI, detección de secretos en el diff, textos del pull request marcados como datos no fiables y actualizaciones que solo se aplican al commit que el usuario aprobó.
- **Tests y CI.** Batería de `unittest` de la biblioteca estándar, con tests de aceptación y de actualización, ejecutada contra una carpeta de usuario temporal en Ubuntu y macOS. La CI exige además una versión en el changelog para los cambios que nota el usuario. Las actions van fijadas por commit, con permisos de solo lectura.
- **Documentación viva.** Una pauta, no un hook, pide a Claude que el README de cada proyecto tuyo esté escrito como un CV técnico y se actualice con cada cambio relevante.
- **Un instalador que se puede ejecutar sin miedo.** Idempotente, con `--dry-run`, copias de seguridad y `uninstall`. Python 3.9, sin dependencias.

## Arquitectura

```mermaid
flowchart TD
    U[Petición en palabras normales] --> R[La skill router elige la ruta]
    R --> P[Plan y criterios de aceptación<br/>aprobados por el usuario]
    P --> C[coder: código y tests unitarios]
    C --> Q[qa: tests de integración y navegador]
    Q -. fallos .-> C
    Q --> G[git: commit y pull request]
    G --> V[Revisión: Codex, o pr-reviewer]
    V --> M[El usuario fusiona]
    H{{Hooks de control}} -. revisan las llamadas .-> C & Q & G & V
```

Es la ruta de una funcionalidad. Los arreglos pequeños se hacen directamente, sin modo plan ni `coder`.

| Carpeta | Contenido |
| --- | --- |
| `guidelines/` | Normas cargadas en cada sesión; `deploy.md` (despliegue y lista de seguridad) solo al planificar o tocar lo que cubre. |
| `claude/` | Subagentes, skills y hooks. |
| `installer/`, `install.sh` | Instalar, comprobar, actualizar y desinstalar. |
| `git/hooks/` | `commit-msg`, y `pre-push` para el vault. |
| `tests/`, `.github/` | Tests y CI. |
| `third_party/` | Skills de terceros, fijadas a un commit. |

## Decisiones de diseño

| Decisión | Motivo |
| --- | --- |
| Las reglas mecánicas son código (hooks, tests); las que exigen criterio son pautas. | Una pauta es una instrucción al modelo; un hook comprueba el comando en sí. El flujo de revisión y la política de modelos son pautas, no los impone el código. |
| El instalador enlaza al repositorio en lugar de copiar. | Lo que editas y versionas es lo que se ejecuta. |
| `./install.sh update` en lugar de `git pull`. | Con enlaces, `git pull` activa código nuevo antes de que nadie lo lea. `update` muestra el changelog, ofrece el diff y pregunta. |
| El texto de una actualización pendiente no entra en el contexto de Claude. | Aún no está aprobado, así que no debe poder dar instrucciones al asistente. |
| El revisor es, cuando se puede, un modelo distinto del autor, y no recibe nada de su conversación: solo el pull request, cuya descripción se trata como dato no fiable. | El mismo modelo que escribió el código no debería juzgarlo. |
| `qa` escribe los tests a partir de los criterios de aceptación antes de leer la implementación. | Lo esperado sale del requisito, no de lo que hace el código. |
| Los subagentes que no necesitan de antemano el `CLAUDE.md` del proyecto no lo cargan. | Menos contexto por lanzamiento; los que lo necesitan lo leen ellos. |
| El modelo más sencillo que pueda hacer bien la tarea. | Coste. Opus nunca asume una tarea sin preguntar. |
| Los ajustes personales viven en `~/.config/claude-harness/`. | Un fork no recibe rutas, remotos ni acceso al vault. Un test comprueba que no se cuelen rutas de carpetas personales, remotos del vault ni el usuario propietario. |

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
| `./install.sh update` | Muestra las novedades de cada versión que te falta y las aplica si las apruebas. |
| `./install.sh uninstall` | Quita el harness y restaura las copias. |

La instalación solo muestra un resumen de los cambios; `--verbose` y `--dry-run` los detallan.

## Actualizaciones

Usa `update` en lugar de `git pull`: con enlaces, `git pull` activa el código nuevo sin que lo revises. Si ya has hecho `git pull`, `update` o `./install.sh` completan la instalación y te enseñan las novedades.

Lo que trae cada versión está en [`CHANGELOG.md`](CHANGELOG.md). `update` lo resume y pregunta: aplicar, ver el código o cancelar. El resumen lo escribe quien publica los cambios: antes de aplicar, mira el código si no confías en el remoto, porque la actualización ejecuta código en tu ordenador.

Al abrir o retomar una sesión, un hook comprueba si hay una versión sin instalar (espera al remoto 3 segundos como máximo, sin pedir credenciales, y como mucho una vez cada 5 minutos). Si la hay, ves las novedades y Claude te pregunta si actualiza o lo pospone hasta el día siguiente. Claude no puede reiniciar la sesión: al terminar te pedirá que escribas `/restart`, o `/exit` y `claude --continue`. No avisa de cambios internos.

Claude usa `./install.sh update --approve <commit>`, que solo aplica si el remoto sigue en ese commit, y `--postpone <commit>`. Si la instalación necesita una respuesta tuya, se detiene y tienes que ejecutar `./install.sh` en la terminal.

## Qué instala

| Pieza | Función |
| --- | --- |
| `guidelines/` | Pautas que Claude carga en cada sesión; `deploy.md` solo al planificar o tocar lo que cubre. |
| `claude/agents/git.md` | Subagente con Haiku para ramas, commits, push y pull requests. |
| `claude/agents/pr-reviewer.md` | Subagente con Sonnet que revisa pull requests sin modificar nada, cuando Codex no puede. |
| `claude/hooks/review_guard.py` | Solo deja a ese subagente ejecutar comandos de lectura de una lista cerrada, sin acceso a tus archivos privados. |
| `claude/skills/pr-review/` | Skill `/pr-review`, para pedir una revisión a mano, y `codex_review.py`, que la hace con Codex. |
| `claude/hooks/git_guard.py` | Bloquea en ese subagente las formas habituales de operaciones destructivas. |
| `claude/hooks/caveman_reminder.sh` | Recuerda activar `caveman` y usar `router` al iniciar cada sesión. |
| `claude/skills/router/` | Elige las skills y los agentes de cada tarea y anota qué ha funcionado. Con `find_skill.py` sigue las skills del plugin que Claude no puede invocar. |
| `"model": "opusplan"` en `settings.json` | Usa Opus en modo plan y Sonnet en el resto. |
| `"autoCompactWindow": 250000` en `settings.json` | Fija la ventana de compactación: la conversación se compacta antes de llegar a 250.000 tokens de contexto. |
| `claude/skills/git/` | Skill `/git`, para lanzar el subagente a mano, y `clean_branches.py`. |
| `claude/hooks/update_check_hook.py` | Avisa al iniciar la sesión de las versiones sin instalar. |
| `claude/hooks/review_reminder_hook.py` | Con vault, recuerda una vez al día que toca revisar el harness: a los 14 días de la línea `Última revisión: AAAA-MM-DD` de `Proyectos/claude-harness/Roadmap.md`, o con 10 informes de sesión desde esa fecha. |
| `claude/hooks/agent_lessons_hook.py` | Entrega a `coder` y `qa`, en cada lanzamiento, las lecciones aprendidas de sus fallos. |
| `claude/hooks/clean_branches_hook.py` | Limpia en segundo plano las ramas fusionadas al iniciar cada sesión. |
| `claude/hooks/main_branch_guard.py` | Te pide autorización antes de cada commit o push a `main` o `master`, salvo en el vault, y antes de las escrituras de `gh` que los cambian o les quitan la protección. Revisa los comandos de las herramientas Bash y Monitor. |
| `claude/hooks/wait_loop_guard.py` | Bloquea los bucles que esperan a un proceso con `pgrep -f`, que pueden verse entre sí y no terminar nunca, y, en los subagentes, los bucles con esperas sin límite. |
| `claude/skills/git/pull_request_template.md` | Plantilla común de pull request, para proyectos sin una propia. |
| `claude/agents/coder.md` | Subagente con Sonnet que implementa los cambios y sus tests unitarios. |
| `claude/agents/qa.md` | Subagente con Sonnet que escribe y ejecuta los demás tests, sin tocar el código de producción. |
| `claude/hooks/role_guard.py` | Limita en `coder`, `qa` y `designer` los comandos de Git y `gh` y los archivos que pueden editar; en `qa` y `designer`, también el acceso a tu navegador. No detiene escrituras hechas desde la terminal. |
| `claude/skills/browser-testing/` | Cómo escribir tests de navegador con Playwright y usuarios ficticios. |
| `claude/skills/code/`, `claude/skills/qa/` | Skills `/code` y `/qa`, para lanzar esos subagentes a mano. |
| `claude/skills/pm/` | Skill `/pm`: propone, puntúa, cuestiona y registra ideas de producto. |
| `claude/agents/product-researcher.md` | Subagente con Sonnet que investiga en la web, sin acceso a tus archivos ni a la terminal. |
| `claude/agents/idea-critic.md` | Subagente con Sonnet que intenta tumbar las ideas, sin red ni terminal. |
| `claude/agents/designer.md` | Subagente con Sonnet que hace maquetas y las compara con lo construido. |
| `claude/skills/design/`, `claude/skills/mobile-first-design/` | Skill `/design` y normas de diseño para móvil primero. |
| `git/hooks/commit-msg` | Rechaza commits que no sigan Conventional Commits. |
| `third_party/` | Skills `caveman`, `grilling`, `grill-me`, `find-skills`, `frontend-design`, `web-design-guidelines` y `review-animations`, con versión fija. |

El control de `main` y `master` reconoce las formas habituales: si no puede saber la rama o el destino, pregunta. De `gh api` pregunta antes de escribir en la protección de ramas, los rulesets, las referencias de `main` o `master`, las fusiones, el contenido del repositorio y el propio repositorio (cambiarlo o borrarlo), también con GraphQL; también antes de `gh repo delete` y de cambiar la visibilidad o la rama por defecto con `gh repo edit`. Otras escrituras con `gh api` pasan. No detecta alias, scripts que llamen a Git o a `gh` por dentro, peticiones con otros programas como `curl` ni `git update-ref`, ni `git rebase`, `git reset`, `git branch -f main` o `git fetch . x:main`, que mueven `main` sin crear un commit directo. No afecta a lo que ejecutes en tu terminal y, si agota su límite de tiempo, Claude Code deja pasar el comando.

El hook `commit-msg` se instala solo en los repositorios que crees o clones después. En uno existente, ejecuta `git init` dentro: no borra nada. No actúa en proyectos que usen `core.hooksPath`, como los que tienen Husky.

## Uso sin comandos

Pide las cosas con palabras normales. Claude elige la ruta, la anuncia en una línea (`Ruta: … Motivo: …`) y sigue; solo se detiene para tus aprobaciones o si duda. Un arreglo pequeño se hace directamente. Los comandos `/` siguen como atajo opcional.

Cada tarea deja un aprendizaje: en `Aprendizajes/Enrutado.md` del vault o, sin vault, en `~/.config/claude-harness/Enrutado.md`. Convertirlo en norma del harness requiere tu aprobación.

Varias rutas usan el plugin [`mattpocock-skills`](https://github.com/mattpocock/skills), que el instalador todavía no instala. Dentro de Claude Code:

```text
/plugin install mattpocock-skills@claude-plugins-official
```

Sin él, Claude lo dice y sigue con las piezas del harness.

## Lecciones de los agentes

`coder` y `qa` empiezan en blanco en cada lanzamiento. Cuando se confirma un fallo suyo, Claude lo anota como una lección de una frase y te avisa, sin pedir aprobación. Un hook entrega a cada agente sus lecciones en cada lanzamiento, en todos los proyectos. El harness solo trae el mecanismo: las lecciones son tuyas y nunca entran en este repositorio.

- **Dónde:** `Aprendizajes/Agentes/<agente>.md` en el vault o, sin vault, `~/.config/claude-harness/agentes/<agente>.md`.
- **Formato:** una tabla `| Lección | Ámbito | Veces | Proyectos | Desde | Repetida | Estado |`. `Ámbito` es `general` o una tecnología. `Desde` es el día en que se añadió la lección y `Repetida` el de su última repetición (`—` si no hay); el agente no recibe ninguno de los dos. La tabla anterior, sin esas dos columnas, se sigue cargando. Solo se cargan las filas `activa`; las `reforzada` (ya cubiertas por un test, hook o norma) y `retirada`, no.
- **Límites:** las 20 últimas lecciones activas, dentro de 4.000 caracteres.
- **Repeticiones:** Claude propone un refuerzo, que necesita tu aprobación.
- Una lección que solo vale para un proyecto va al `CLAUDE.md` de ese proyecto.

## Defectos de los agentes

Para ver si `coder` y `qa` mejoran con el tiempo, Claude anota una fila por cada pull request en el que han trabajado, solo con números y sin pedir aprobación.

- **Dónde:** `Aprendizajes/Agentes/Defectos.md` en el vault o, sin vault, `~/.config/claude-harness/agentes/Defectos.md`. Nunca entra en este repositorio.
- **Formato:** una tabla `| Fecha | Proyecto | PR | coder | qa | Halla | Rondas | Origen |`. La celda de cada agente lleva sus defectos bloqueantes, importantes y menores (`0/2/1`); `—` significa que no trabajó en ese pull request.
- **Quién los encontró:** `Halla` reparte los defectos bloqueantes e importantes de `coder` según quién los halló, en el orden qa/revisión/designer/CI/usuario (`1/2/0/0/0`). `Rondas` es el número de rondas de revisión (`0` si no se revisó). En las dos, `—` significa que no se sabe (en `Halla`, también que `coder` no trabajó).
- **Qué cuenta:** todo defecto confirmado en el código que escribió; para `qa`, los que dejó pasar y un test de los criterios de aceptación habría detectado, y sus tests defectuosos.
- **Los ceros se escriben:** un pull request limpio tiene su fila, así que una fila ausente significa que no se sabe.

## Producto y diseño

1. Al pedir ideas de producto (o con `/pm`), Claude no necesita que le des un problema: parte de `PRODUCT.md` (que dice si el proyecto es personal o para otros) y de las ideas ya anotadas. Investiga hasta cinco y te las presenta todas puntuadas: valor (1 a 5), esfuerzo (S, M, L) y confianza (Alta, Media, Baja; no es una probabilidad).
2. Eliges cuáles siguen y solo esas pasan al crítico. En un proyecto personal la crítica es más corta y no hay métrica de éxito ni criterio de retirada. Cada idea queda registrada con el motivo: en el vault o, sin vault, en `docs/product/ideas.md`.
3. Una idea que traigas tú no pasa por `/pm`: se perfila directamente, con crítico solo si lo pides.
4. Aprobada la idea, Claude encadena el plan, el diseño si hace falta, la programación, las pruebas, la comparación y el pull request, y solo se detiene para tus aprobaciones. Si la idea se parte en varias entregas, cada una tiene su pull request y la siguiente espera a que fusiones la anterior. Si pides que trabaje en autónomo (lo pregunta al planificar), las encadena: cada pull request parte del anterior, solo te pregunta las decisiones importantes y te avisa de cuál está listo para fusionar.
5. Para pantallas o flujos nuevos, Claude (o tú con `/design`) hace maquetas en `docs/design/` y te las abre en el navegador. En el primer diseño de un proyecto eliges entre dos o tres direcciones visuales, que quedan en `DESIGN.md`.
6. Las diferencias graves entre lo construido y la maqueta se corrigen solas; las menores se listan en el pull request.

Con vault, `docs/design/` no se versiona: las maquetas aprobadas se copian al vault. Sin vault, se versionan sin las capturas. `DESIGN.md` se versiona siempre.

Al investigar solo se envía a la web una descripción genérica del problema y de las ideas ya anotadas, sin el nombre del proyecto ni datos privados.

## Limpieza de ramas

Con «squash and merge», Git no sabe que una rama está fusionada y `git branch -d` se niega. `clean_branches.py` lo pregunta a GitHub:

```bash
python3 ~/.claude/skills/git/clean_branches.py [--repo RUTA] [--dry-run] [--quiet]
```

Necesita `gh` con la sesión iniciada. Solo borra una rama local si `origin` está en GitHub, un pull request del propio repositorio con ese nombre está fusionado y contiene la punta local, ningún pull request abierto la usa y no es la rama por defecto, `main`, `master`, `develop` ni la del directorio principal.

Si está en un worktree, lo quita antes, salvo que esté bloqueado, tenga cambios, archivos sin seguimiento, submódulos, una operación en curso, archivos ignorados que no se regeneran (como `.env`) o un proceso trabajando dentro. Ante cualquier duda o error, conserva la rama. No toca ramas remotas ni stashes; solo quita `origin/<rama>` si la rama remota ya no existe.

Al iniciar sesión se ejecuta solo, en segundo plano, como mucho una vez cada cinco minutos por repositorio, y sin mostrar nada. Cada borrado queda en `~/.config/claude-harness/cleaned-branches.log`. Para recuperar una rama: `git branch <rama> <sha>`. Si Git ya ha descartado el commit, descárgalo antes con `git fetch origin refs/pull/<número>/head`.

## Modelo

El instalador solo añade `opusplan` si no tienes un modelo configurado, y `uninstall` solo lo quita si lo añadió él; si después cambias de modelo y vuelves a instalar, deja de considerarlo suyo. Si falta `model` (por ejemplo, porque lo has borrado), al reinstalar lo añade de nuevo. Para usar otro, cambia `model` en `~/.claude/settings.json` o usa `/model`: el instalador lo respetará y avisará de que la política de modelos de las pautas necesita `opusplan`.

## Compactación

El instalador añade `"autoCompactWindow": 250000` a `~/.claude/settings.json`: Claude Code compacta antes la conversación, y así gasta menos tokens a cambio de compactar más veces. Si notas que se pierden detalles, sube el valor, por ejemplo a 300000: al reinstalar se respeta el tuyo, y `uninstall` solo quita el que puso el instalador. Un valor guardado por modelo con `/autocompact` y la variable de entorno `CLAUDE_CODE_AUTO_COMPACT_WINDOW` tienen prioridad sobre este ajuste.

## Revisión de pull requests

Si [Codex CLI](https://github.com/openai/codex) está instalado y con sesión iniciada (`codex login`), revisa él los pull requests, para que no revise el mismo modelo que escribió el código. El harness no lo instala. Si Codex no está, falla o ha agotado su límite, revisa el subagente `pr-reviewer`. `/pr-review --both <número>` usa los dos.

**Privacidad:** al revisar con Codex, parte del código del proyecto, el pull request, el `CLAUDE.md` de la rama base y las pautas sobre código se envían a OpenAI. Por eso se pide permiso una vez por proyecto. La respuesta se guarda en `~/.config/claude-harness/config.json`, según el remoto `origin` sin credenciales:

```bash
python3 ~/.claude/skills/pr-review/codex_review.py status --repo <ruta>
python3 ~/.claude/skills/pr-review/codex_review.py consent --repo <ruta> allow   # o deny
```

Claude es quien ejecuta; Codex es un validador externo que solo devuelve un informe de texto. No edita, no ejecuta código del proyecto, no comenta ni decide la fusión, y Claude comprueba cada hallazgo antes de presentarlo.

Codex recibe solo lo que va en el encargo:

- El diff, los archivos cambiados, los archivos relacionados con ellos y la lista de nombres del árbol.
- El título, la descripción y el estado de la CI del pull request.
- El `CLAUDE.md` de la rama base y las secciones de las pautas sobre código (idioma, commits y pull requests, calidad y seguridad).

No recibe el historial, los remotos ni los archivos sensibles (`.env`, claves, certificados, credenciales; se indican por nombre). Si el diff contiene algo con formato de clave o token, no se envía nada. Las contraseñas dentro de URL se ocultan. No tiene herramientas: no puede ejecutar comandos ni leer archivos, así que tampoco su propio archivo de sesión. El proceso `codex` solo recibe una lista cerrada de variables de entorno. No carga tu configuración de Codex; si creas un `AGENTS.md` en la carpeta de Codex, sí se envía. Los filtros de secretos reconocen nombres y formatos conocidos: un secreto escrito de otra forma sí se enviaría.

Las revisiones usan `gpt-5.6-terra` con razonamiento `high` (`REVIEW_MODEL` y `REVIEW_EFFORT` en `codex_review.py`), sea cual sea el modelo que tengas en Codex. Es un modelo antiguo que puede dejar de estar disponible. Para cambiarlos sin tocar el código ni tu configuración de Codex, añade a `config.json`:

```json
{"codex_review": {"model": "gpt-6-luna", "effort": "medium"}}
```

Junta esas claves con las que ya haya en `codex_review`. Si el modelo se rechaza, la revisión falla indicando el motivo y revisa `pr-reviewer`.

El subagente `pr-reviewer` no puede leer las carpetas y archivos ocultos de tu carpeta personal (`~/.ssh`, `~/.aws`, `~/.config`, `~/.codex`, `~/.claude`…), `~/Library` ni los `.env` (sí los de ejemplo). Solo se exceptúan los resultados largos de la sesión en curso, que Claude Code guarda en `~/.claude`. No es un aislamiento completo: puede leer otros archivos, incluidos secretos guardados en carpetas normales, y lo que Git ya tenga registrado; `git` y `gh` usan tus credenciales.

### Revisión de seguridad

Con la skill `/security-review` que trae Claude Code. Claude la lanza, sin preguntar, cuando el pull request toca autenticación, permisos, datos personales, pagos, entradas externas, secretos, dependencias, CI o hooks. También puedes pedirla con `/pr-review --security <número>`. No sustituye a la revisión normal.

## Push y pull requests

Aprobar un plan o pedir un arreglo autoriza a Claude a subir la rama de esa tarea y abrir su pull request. La fusión sigue siendo tuya. Claude pregunta antes si el diff toca `.github/`, subir o abrir el pull request despliega algo, el repositorio no es tuyo, has dicho que no suba o la protección de secretos al subir de GitHub no está activa. Esa protección solo reconoce formatos de secreto conocidos: no detecta datos personales. En repositorios privados puede no estar disponible, y ahí Claude sigue preguntando.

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
- El push automático está desactivado por defecto. Al activarlo, un hook `pre-push` rechaza cualquier remoto distinto del configurado, y el push forzado o el borrado de `main` y `master`.
- Los hooks y las pautas actúan con acceso a tus archivos. Revisa cada pull request como código, también los que solo cambian Markdown.

## Si haces un fork

- Revisa el código antes de instalar: los hooks y las pautas se ejecutan con acceso a tus archivos.
- Protege tu propio `main` en GitHub (un ruleset que exija pull request y bloquee el push forzado y el borrado): los hooks solo actúan en tu ordenador.
- Los issues y pull requests de desconocidos pueden contener instrucciones dirigidas a Claude. Léelos antes de pedirle que trabaje con ellos.
- Las pautas recogen mis preferencias, entre ellas hablar en español. Adáptalas a las tuyas.

## Desarrollo

```bash
python3 tests/run.py
```

Ejecuta en paralelo la batería de `unittest` y muestra solo los fallos y un resumen. Los tests usan una carpeta de usuario temporal. Las normas para contribuir están en `CLAUDE.md`.

## Licencia

[MIT](LICENSE) para el código propio. Las skills de `third_party/` conservan sus licencias, en `third_party/licenses/`.
