---
tipo: pauta
ambito: vault
estado: activa
---

# Pautas del vault

Se cargan solo si hay un vault de Obsidian configurado. Su ruta está en el bloque `claude-harness` de `~/.claude/CLAUDE.md`.

## Qué se documenta

| Nota | Cuándo se escribe |
| --- | --- |
| `Proyectos/<nombre>/Ficha.md` | Al arrancar el proyecto y cuando cambie su estado. |
| `Proyectos/<nombre>/Decisiones.md` | Solo decisiones difíciles de revertir o con alternativas razonables. Incluir fecha, motivo y descartes. |
| `Proyectos/<nombre>/Diario.md` | Al terminar un bloque de trabajo con avances reales. Máximo cinco líneas: hecho, pendiente y bloqueos. |
| `Proyectos/<nombre>/Ideas.md` | Al proponer ideas de producto con `/pm`, al decidir sobre ellas y al avanzar de paso. No se borran. |
| `Proyectos/<nombre>/Diseño/<funcionalidad>/` | Copia de cada maqueta aprobada, sin capturas. |
| `Proyectos/<nombre>/Glosario.md` | Al fijar un término del proyecto. Sustituye a `GLOSSARY.md`. |
| `Proyectos/<nombre>/Specs/` | Specs y mapas de `wayfinder`. No van a GitHub Issues. |
| `Proyectos/<nombre>/Investigación/` | Resultados de `research`. |
| `Proyectos/claude-harness/Manual.md` | Cómo funciona el harness y cómo pedir las cosas en lenguaje normal. Al cambiar su funcionamiento. |
| `Proyectos/claude-harness/Roadmap.md` | Incrementos, mejoras propuestas y su estado. |
| `Aprendizajes/Enrutado.md` | Al terminar una tarea o corregir el usuario la ruta. Ver «Aprendizajes de enrutado». |
| `Proyectos/claude-harness/Informes/<AAAA-MM-DD>/<HHMM>-<proyecto>.md` | En cada sesión, en cualquier proyecto. Ver «Informe de sesión». |
| `Aprendizajes/<tema>.md` | Solo si sirve para otro proyecto y ha costado descubrirlo. Ampliar la nota existente antes de crear otra. |

- Al arrancar un proyecto, crear la ficha y las decisiones a partir de `Plantillas/` antes que el repositorio. Su `CLAUDE.md` apunta a la ficha.
- Las carpetas se crean solo cuando hagan falta. Los ADR van a `Decisiones.md`.
- Al retomarlo, leer primero la ficha y la última entrada del diario.

## Aprendizajes de enrutado

- Una tabla con las columnas Situación, Ruta, Resultado, Veces, Proyectos y Estado (`observado`, `confirmado`, `norma`, `descartado`), a partir de `Plantillas/Enrutado.md`.
- Máximo 40 filas: ampliar la fila existente antes de crear otra.
- Pasa a `confirmado` al repetirse en dos sesiones; entonces proponer convertirlo en norma del harness. Nunca cambiar el harness sin aprobación.

## Sin vault

Los aprendizajes de enrutado van a `~/.config/claude-harness/Enrutado.md`; el glosario, los ADR, las specs y las investigaciones, al repositorio.

## Informe de sesión

Sirve para mejorar el propio harness. Escribirlo siempre, sin que el usuario lo pida.

- **Cuándo:** al cerrar el trabajo de la sesión (pull request abierto o fusionado, tarea terminada o el usuario da la sesión por acabada). Si la sesión sigue, actualizar el mismo informe.
- **Dónde:** una carpeta por día y una nota por sesión, con la fecha y hora de inicio y el identificador de la sesión dentro.
- **Uso:** una fila por agente y otra para la sesión principal, con modelo, número de lanzamientos, tokens (entrada, escritura y lectura de caché, salida) y porcentaje sobre el total. Sacarlos de los registros de la sesión en `~/.claude/projects/<proyecto>/<sesión>.jsonl` y `<sesión>/subagents/`, sin estimarlos; contar cada mensaje una sola vez. Si algo no se puede medir, decirlo. Indicar que el informe no incluye lo gastado después de generarlo, ni lo que se ejecuta fuera de Claude, como Codex.
- **Mejoras:** puntos concretos sobre lo que se le pidió a Claude (los encargos y los mensajes del usuario) y sobre el reparto y uso del workflow. Decir cuáles tienen ahorro medible y cuáles no.
- **Decisiones no tangibles:** anotar también lo que se descartó y por qué, aunque no se pueda medir. Ejemplo: no hacer comandos sencillos de Git en la sesión principal, porque Sonnet cuesta más que Haiku.

## Permisos

- Crear y actualizar notas sin pedir permiso. Pedirlo para borrarlas.
- Después de cambiar notas, hacer commit en `main` si el vault es un repositorio de Git.
- Hacer push sin preguntar solo si el bloque `claude-harness` declara un repositorio con push automático y coincide con el remoto actual. En otro caso, pedir permiso.
