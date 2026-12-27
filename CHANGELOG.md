# Cambios

Qué trae cada versión de claude-harness y qué tienes que hacer. La primera de la lista es la actual.

## 1.36.0 - 2026-12-27

### Mejoras

- Un subagente ya no puede quedarse horas esperando en un bucle sin fin: Claude Code le rechaza los bucles con esperas que no tengan límite y le indica cómo esperar. Tu sesión principal no cambia.

### Qué tienes que hacer

- Nada.

## 1.35.0 - 2026-12-27

### Mejoras

- Si pides una funcionalidad pendiente cuyo plan y criterios de aceptación ya aprobaste, Claude no vuelve a planificarla contigo. Las pantallas nuevas siguen necesitando tu aprobación de la maqueta.

### Qué tienes que hacer

- Nada.

## 1.34.0 - 2026-12-27

### Mejoras

- Claude Code compacta ahora la conversación antes de que llegue a 250.000 tokens de contexto: se gastan menos tokens a cambio de compactar más veces. Si ya habías elegido otro valor, se respeta y se te avisa.
- Desaparece el aviso que, al pasar de 200.000 tokens, pedía guardar el estado y seguir en una conversación limpia. La instalación quita lo que dejó en tu ordenador.

### Qué tienes que hacer

- Al actualizar con `./install.sh update` no hace falta nada más: el cambio se aplica solo. Si has descargado la versión con `git pull`, ejecuta `./install.sh`. Después, abre una sesión nueva de Claude Code.
- Si notas que se pierden detalles al compactar, cambia `autoCompactWindow` en `~/.claude/settings.json`, por ejemplo a 300000. Un valor guardado con `/autocompact` o la variable `CLAUDE_CODE_AUTO_COMPACT_WINDOW` tienen prioridad.

## 1.33.0 - 2026-12-26

### Mejoras

- Claude crea los worktrees dentro de `.claude/worktrees/` del propio proyecto, donde puede entrar en ellos sin detenerse a pedir permiso. Si hace falta, ignora esa carpeta en Git y la excluye de las herramientas del proyecto.

### Qué tienes que hacer

- Nada. Los worktrees que ya tengas fuera de esa carpeta siguen funcionando, pero entrar en ellos sigue pidiendo permiso.

## 1.32.0 - 2026-12-26

### Novedades

- Modo autónomo para trabajos con varios cortes: al planificar, Claude pregunta si debe encadenar los pull requests sin esperar a que fusiones cada uno. Solo te pregunta las decisiones importantes y te avisa, en la conversación y por notificación, de cuál está listo para fusionar. La fusión sigue siendo tuya.

### Qué tienes que hacer

- Nada. Sin pedirlo, todo funciona como hasta ahora.

## 1.31.2 - 2026-12-26

### Correcciones

- El commit del vault ya no detiene un trabajo desatendido cuando la ruta va en una variable escrita en la misma orden, como `V="/ruta"; git -C "$V" commit`. Solo en órdenes sencillas: con un heredoc, un `$` en el mensaje, un comentario u otro programa en la misma orden, se sigue pidiendo autorización. La ruta escrita directamente en `git -C` no tiene estos límites, y el subagente `git` la escribe así siempre.

### Qué tienes que hacer

- Nada.

## 1.31.1 - 2026-12-25

### Correcciones

- `qa` ya no mete comprobaciones dentro de un `if`: una prueba así pasa sin comprobar nada cuando el caso no se da.
- Una lección reforzada que vuelve a fallar pasa otra vez a activa, para que se vea que el refuerzo no ha bastado.

### Qué tienes que hacer

- Nada.

## 1.31.0 - 2026-12-25

### Novedades

- Al planificar o tocar un despliegue, una API, una base de datos, un login, entradas externas o un servicio de pago, Claude repasa una lista de seguridad: permisos de la base de datos, límite de peticiones, DDoS, gasto, tamaño de las peticiones, contraseñas y secretos. Lo que aplique entra en los criterios de aceptación del plan.

### Qué tienes que hacer

- Nada. Los proyectos que ya tienes no cambian hasta que vuelvas a planificar o tocar algo de eso en ellos.

## 1.30.0 - 2026-12-25

### Novedades

- Cada lección de los agentes guarda ahora cuándo se añadió y cuándo se repitió por última vez, para ver si siguen cometiendo el mismo fallo.
- El registro de defectos apunta, además, quién encontró los defectos graves del código (las pruebas, la revisión, el diseñador, la CI o tú) y cuántas rondas de revisión hizo falta en cada pull request.

### Mejoras

- Cada tarea carga menos instrucciones: las reglas para anotar lecciones y defectos se leen solo cuando Claude va a anotar algo.
- Cuando algo sale mal o casi, Claude lo anota sin que se lo pidas, en tu vault o, si no tienes, en el `CLAUDE.md` de un proyecto tuyo, y lo convierte en norma solo si se repite.

### Qué tienes que hacer

- Nada. Tus notas actuales siguen funcionando y Claude les añade las columnas nuevas la próxima vez que escriba en ellas; lo que no se sepa queda como «—».

## 1.29.0 - 2026-12-25

### Mejoras

- Menos paradas: al aprobar un plan o pedir un arreglo, Claude sube la rama de la tarea y abre el pull request sin preguntar. La fusión sigue siendo tuya. Pregunta antes si el cambio toca la carpeta `.github/`, subirlo despliega algo, el repositorio no es tuyo o no tiene activa la protección de secretos al subir.
- La revisión de seguridad se lanza sola cuando el pull request toca una zona sensible.
- Las diferencias menores con la maqueta se listan en el pull request, sin detener el trabajo.

### Qué tienes que hacer

- Para que no pregunte, activa la protección de secretos al subir (push protection) en los ajustes de seguridad de cada repositorio. En repositorios privados esa protección puede no estar disponible: ahí seguirá preguntando. Si prefieres decidir cada push, dilo en el `CLAUDE.md` del proyecto.

## 1.28.0 - 2026-12-25

### Mejoras

- Las tareas automáticas de GitHub que prepare Claude se cortan a los 10 minutos en vez de poder seguir colgadas durante horas. Si una necesita más, llevará su propio límite con el motivo.

## 1.27.0 - 2026-12-25

### Novedades

- Cuando una conversación se hace muy larga (más de 200.000 tokens de contexto), Claude te propone guardar el estado del proyecto y seguir en una conversación limpia con `/clear`, con la frase para retomar. Si queda poco trabajo, sigue sin reiniciar.

### Mejoras

- Los informes de sesión ya no incluyen la tabla de uso, que costaba tokens calcular.
- La ficha de cada proyecto se mantiene corta, para retomar gastando menos.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.
- Si quieres seguir viendo el uso por sesión, míralo en los registros de Claude Code o en un panel como `harness-dashboard`.

## 1.26.0 - 2026-12-25

### Novedades

- Al pedir que retome un trabajo anterior, el asistente lee la ficha, el diario, los registros de aquella sesión y el estado del pull request, comprueba qué llegó a hacerse y sigue desde el primer paso pendiente.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.25.2 - 2026-12-25

### Correcciones

- El asistente de programación acepta las formas válidas en que escribes o pegas un dato, como un enlace copiado de una subpágina, y las prueba.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.25.1 - 2026-12-25

### Correcciones

- El asistente de programación identifica cada elemento por un dato que no se repite, para no confundir dos que comparten nombre o fecha.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.25.0 - 2026-12-25

### Novedades

- Claude anota, en cada pull request en el que trabajan los asistentes de programación o de pruebas, cuántos defectos han tenido, para ver si mejoran con el tiempo. Solo números, sin pedirte permiso, en `Aprendizajes/Agentes/Defectos.md` de tu vault o, sin vault, en `~/.config/claude-harness/agentes/`.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.24.0 - 2026-12-24

### Novedades

- En tus proyectos, Claude mantiene el README al día con los cambios relevantes y lo escribe como un CV técnico. Si un proyecto no tiene README, lo crea.
- En los cambios de solo documentación, Claude no ejecuta tests.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.23.0 - 2026-12-24

### Novedades

- Los asistentes de programación y de pruebas aprenden de sus fallos: cada fallo confirmado se anota como una lección de una frase, sin pedirte permiso y avisándote, y la reciben cada vez que arrancan, en todos tus proyectos.
- Las lecciones son tuyas: se guardan en tu vault (`Aprendizajes/Agentes/`) o, sin vault, en `~/.config/claude-harness/agentes/`, nunca en el repositorio del harness. Puedes editarlas o retirarlas.
- Si un fallo se repite, Claude te propone un refuerzo (un test, un control o una norma) y lo aplica solo si lo apruebas.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.22.0 - 2026-12-24

### Novedades

- Los asistentes de despliegue que Claude prepare guardan las claves de API en el llavero del sistema y no las piden en cada ejecución.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.21.0 - 2026-12-24

### Novedades

- En todos tus proyectos, los cambios llegan a `main` solo con un pull request fusionado, salvo que autorices la operación, sea el vault o el proyecto tenga su propia excepción escrita. Al arrancar un proyecto, Claude te pregunta si la quiere.
- Claude te pide autorización antes de quitar la protección de una rama, fusionar o escribir en `main` a través de la API de GitHub, borrar un repositorio o cambiar su visibilidad o su rama por defecto.
- Los repositorios nuevos de GitHub se crean con la rama principal protegida. En el plan gratuito solo es posible en los públicos.
- El harness tiene licencia MIT: puedes hacer un fork y usarlo.

### Mejoras

- El push automático del vault rechaza los pushes forzados y el borrado de `main`.
- Las pautas ya no permiten en general los commits directos cuando solo cambian las pautas: es una excepción propia del repositorio del harness.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.
- Los repositorios que ya existen no cambian: protege su rama principal si lo necesitas.

## 1.20.0 - 2026-12-24

### Mejoras

- Los proyectos que se despliegan en producción definen su infraestructura con Terraform desde el principio, para poder repetirla o moverla a otro proveedor.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.19.0 - 2026-12-24

### Correcciones

- Claude ya no puede dejar un agente abierto esperando a un proceso con un bucle que nunca termina: el bucle se bloquea antes de ejecutarse.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.18.0 - 2026-12-23

### Mejoras

- El informe de cada sesión propone cómo evitar que se repita cada error, con una comprobación automática cuando se puede.
- Durante diez informes, anota además las correcciones que fallan y las decisiones del proyecto que se contradicen, para decidir con datos si hacen falta más mejoras.

## 1.17.0 - 2026-12-23

### Novedades

- Claude parte las funcionalidades grandes en entregas que funcionan de principio a fin, cada una con su pull request. La siguiente empieza cuando fusionas la anterior.
- Los pull requests incluyen los criterios de aceptación acordados, y la revisión comprueba que se cumplen.

### Mejoras

- Los tests que escribe Claude comprueban mejor el comportamiento real, y al corregir un fallo parten de un test que lo reproduce.
- En las pantallas, las pruebas cambian también de filtro, periodo o pestaña con la pantalla ya abierta.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.16.0 - 2026-12-23

### Novedades

- Claude lleva un changelog en todos tus proyectos: lo crea al arrancarlos y anota en él cada cambio que notes.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.15.0 - 2026-12-23

### Novedades

- Con un vault, Claude te recuerda al abrir una sesión que toca revisar el harness: cuando pasan 14 días desde la última revisión o se acumulan 10 informes de sesión. Sale como mucho una vez al día y la revisión solo empieza si la pides.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.
- Para activar el recordatorio, añade la línea `Última revisión: AAAA-MM-DD` en `Proyectos/claude-harness/Roadmap.md` de tu vault, si aún no la tienes.

## 1.14.0 - 2026-12-23

### Mejoras

- Con un vault, Claude anota cómo se comporta la elección de ruta en tus proyectos, para poder mejorarla.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.13.1 - 2026-12-23

### Correcciones

- Al pedir que Claude consulte documentación externa, investiga y guarda el resultado también cuando parece una lectura corta.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.13.0 - 2026-12-23

### Novedades

- Claude sabe también proponer mejoras tras una sesión difícil, preparar el traspaso del trabajo a otra herramienta, proyecto o persona, y enseñarte un tema en varias sesiones.

### Mejoras

- Las rutas siguen la documentación de las habilidades: antes de dividir un trabajo grande te entrevista, y ante una situación nueva elige la habilidad y lo recuerda.

### Correcciones

- Al pedir que Claude investigue o consulte documentación externa, investiga y guarda el resultado, aunque lo pidas como una pregunta.
- Al pedir que mejore código enredado, propone los cambios antes de tocarlo.
- Si dices que algo va raro sin contar qué, Claude pregunta qué ves y qué esperabas antes de investigar.
- La ruta elegida se anuncia siempre antes de empezar.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.12.0 - 2026-12-23

### Novedades

- Ya no necesitas comandos: pide las cosas con palabras normales y Claude elige las habilidades y los agentes, lo anuncia en una línea y sigue. Solo se detiene para tus aprobaciones o si tiene dudas. Los arreglos pequeños se hacen directamente.
- Claude anota qué camino funcionó en cada tarea y lo que le corrijas, y lo aplica en las siguientes sesiones. Antes de convertirlo en una norma fija te pide permiso.
- Con un vault, el glosario, las especificaciones y las investigaciones de cada proyecto se guardan en él; en GitHub quedan solo las tareas ejecutables. Sin vault se guardan en el repositorio.

### Mejoras

- Las ideas de producto y los diseños se activan también sin escribir sus comandos.
- Claude te pide permiso antes de descargar o ejecutar código de un pull request o una incidencia de otra persona, y sus aprendizajes nunca le permiten saltarse pruebas, revisiones ni aprobaciones.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.
- Para aprovechar todas las rutas, instala el plugin escribiendo en Claude Code `/plugin install mattpocock-skills@claude-plugins-official`. Sin él, Claude sigue con sus propias piezas y te avisa.

## 1.11.0 - 2026-12-23

### Novedades

- Si usas un vault, Claude guarda en cada sesión un informe con los agentes usados, su modelo, los tokens y porcentaje de cada uno y propuestas de mejora. Están en `Proyectos/claude-harness/Informes/`, ordenados por día y sesión.

## 1.10.0 - 2026-12-23

### Novedades

- Con `/pm`, Claude investiga ideas para tu producto sin que tengas que plantear un problema y te las presenta puntuadas por valor, esfuerzo y confianza. Solo las que elijas pasan a una crítica independiente. No se planifica ni se construye nada sin tu aprobación, y las ideas descartadas quedan registradas con el motivo.
- Aprobada una idea, Claude encadena el plan, el diseño, la programación y las pruebas hasta el pull request, y solo se detiene para tus aprobaciones. Las ideas que traigas tú no pasan por `/pm`.
- Con `/design`, Claude hace maquetas pensadas primero para el móvil antes de programar pantallas nuevas, y después las compara una vez con lo construido: las diferencias graves se corrigen solas y las menores las decides tú. Con un vault, las maquetas aprobadas se guardan en él. En el primer diseño de un proyecto eliges entre dos o tres estilos.
- Se incluyen tres habilidades de terceros sobre diseño visual, buenas prácticas de interfaz y animaciones.
- Tras dos revisiones de un pull request, Claude lanza otra sin preguntarte solo si es muy probable que haga falta, y lo valora después de cada una, hasta un máximo de cinco. Las correcciones de una revisión también se suben solas a tu pull request ya abierto; para todo lo demás sigue pidiendo permiso.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.
- Si ya tenías habilidades propias con el mismo nombre que las nuevas, el instalador te preguntará antes de sustituirlas y guardará una copia.

## 1.9.0 - 2026-12-22

### Novedades

- En los pull requests que tocan zonas delicadas, como inicio de sesión, permisos, datos personales o dependencias, Claude te ofrece una revisión de seguridad. Solo la ejecuta si la apruebas.
- Puedes pedirla a mano con `/pr-review --security`.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.8.0 - 2026-12-22

### Novedades

- Claude te pide autorización antes de cada commit o push a `main` o `master`, también en los cambios de pautas y en el primer commit de un repositorio. Si intenta los dos a la vez, se rechaza para que los autorices por separado.
- El vault mantiene su commit y push automáticos.

### Qué tienes que hacer

- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.7.2 - 2026-12-22

### Mejoras

- Claude solo ejecuta las pruebas que un cambio puede romper, y ninguna si solo cambia texto que nada lee.

## 1.7.1 - 2026-12-22

### Mejoras

- Los ayudantes que programan, prueban y revisan cargan menos texto al empezar, así que gastan menos.

### Qué tienes que hacer

- Si has escrito instrucciones propias para Claude en tu carpeta personal, fuera de las del harness, estos ayudantes ya no las reciben. Ponlas en las de cada proyecto si las necesitan.
- Actualiza con `./install.sh update` y abre una sesión nueva de Claude Code.

## 1.7.0 - 2026-12-22

### Novedades

- Hay una lista de cambios por versiones, escrita para quien usa el harness.
- Al abrir o retomar una sesión, Claude te avisa si hay una versión nueva sin instalar y te pregunta si la instala o lo dejas para otro día.

### Mejoras

- Al actualizar ves qué cambia en lenguaje normal. El código solo se muestra si lo pides.
- La instalación resume lo que ha hecho. El detalle archivo por archivo se ve con `./install.sh --verbose`.
- Si descargas cambios a mano y olvidas instalarlos, el harness lo detecta y te lo dice.

### Qué tienes que hacer

- Actualiza con `./install.sh update`. Esta primera vez todavía verás el código de los cambios, porque se ejecuta la versión anterior.
- Cuando termine, abre una sesión nueva de Claude Code.

## 1.6.0 - 2026-12-22

### Novedades

- Dos ayudantes nuevos para programar: uno escribe el código y sus pruebas, y otro lo comprueba por separado, también en el navegador. Puedes llamarlos con `/code` y `/qa`.
- Las pruebas de navegador usan usuarios inventados y no acceden al tuyo.

## 1.5.0 - 2026-12-22

### Novedades

- Los cambios que propone Claude los revisa Codex, si lo tienes instalado, para que no revise el mismo que ha programado. Antes de enviar el código de un proyecto a OpenAI te pide permiso.

### Mejoras

- El revisor de Claude, que queda como alternativa, ya no puede leer tus archivos privados.

### Qué tienes que hacer

- Si quieres usar Codex, instálalo e inicia sesión con `codex login`. Sin él todo sigue funcionando.

## 1.4.0 - 2026-12-22

### Novedades

- Al iniciar una sesión se borran solas las ramas de trabajo ya fusionadas en GitHub. Ante cualquier duda, se conservan.

### Qué tienes que hacer

- Para que funcione, necesitas la herramienta `gh` de GitHub con la sesión iniciada.

## 1.3.0 - 2026-12-22

### Mejoras

- Los pull requests siguen la plantilla de cada proyecto o, si no tiene, una común del harness.

## 1.2.0 - 2026-12-22

### Novedades

- Un revisor independiente comprueba los pull requests sin modificar nada. También puedes pedirlo con `/pr-review`.

## 1.1.0 - 2026-12-22

### Mejoras

- Claude usa un modelo más potente para planificar y uno más económico para el resto, según la tarea.
- Si ya habías elegido un modelo, el instalador lo respeta y te avisa. Al desinstalar solo quita lo que añadió él.

## 1.0.0 - 2026-12-22

### Novedades

- Primera versión, instalable en cualquier ordenador con `./install.sh`: pautas comunes para todos tus proyectos y skills para ahorrar texto, pensar ideas antes de construir y buscar skills nuevas.
- Un ayudante que se ocupa de Git, con protección contra operaciones destructivas, y control del formato de los mensajes de commit.
- Conexión opcional con un vault de Obsidian.
- Puedes comprobar la instalación, actualizarla y desinstalarla recuperando lo que tenías.
