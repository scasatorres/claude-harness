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
| `Proyectos/claude-harness/Roadmap.md` | Incrementos, mejoras propuestas y su estado. Al terminar una revisión periódica del harness, actualizar su línea `Última revisión: AAAA-MM-DD`. |
| `Proyectos/claude-harness/Seguimiento del router.md` | Si en la sesión se ha usado el router, en cualquier proyecto: lo observado de sus puntos. |
| `Aprendizajes/Enrutado.md` | Al terminar una tarea o corregir el usuario la ruta. Ver «Aprendizajes de enrutado». |
| `Proyectos/claude-harness/Informes/<AAAA-MM-DD>/<HHMM>-<proyecto>.md` | En cada sesión, en cualquier proyecto. Ver «Informe de sesión». |
| `Aprendizajes/Agentes/<agente>.md` | Al confirmar un fallo de `coder` o `qa`, con las reglas de la skill `router`. |
| `Aprendizajes/Agentes/Defectos.md` | Una fila por pull request con `coder` o `qa`, al acabar su revisión, con las reglas de la skill `router`. |
| `Aprendizajes/<tema>.md` | Solo si sirve para otro proyecto y ha costado descubrirlo. Ampliar la nota existente antes de crear otra. |

- Al arrancar un proyecto, crear la ficha y las decisiones a partir de `Plantillas/` antes que el repositorio. Su `CLAUDE.md` apunta a la ficha.
- Las carpetas se crean solo cuando hagan falta. Los ADR van a `Decisiones.md`.
- Al retomarlo, leer primero la ficha y la última entrada del diario.

## Aprendizajes de enrutado

Se anotan sin preguntar, a partir de `Plantillas/Enrutado.md`, con las reglas de la skill `router`. Nunca cambiar el harness sin aprobación.

## Informe de sesión

Sirve para mejorar el propio harness. Escribirlo siempre, sin que el usuario lo pida.

- **Cuándo:** al cerrar el trabajo de la sesión (pull request abierto o fusionado, tarea terminada o el usuario da la sesión por acabada). Si la sesión sigue, actualizar el mismo informe.
- **Dónde:** una carpeta por día y una nota por sesión, con la fecha y hora de inicio y el identificador de la sesión dentro.
- **Uso:** una fila por agente y otra para la sesión principal, con modelo, número de lanzamientos, tokens (entrada, escritura y lectura de caché, salida) y porcentaje sobre el total. Sacarlos de los registros de la sesión en `~/.claude/projects/<proyecto>/<sesión>.jsonl` y `<sesión>/subagents/`, sin estimarlos; contar cada mensaje una sola vez. Si algo no se puede medir, decirlo. Indicar que el informe no incluye lo gastado después de generarlo, ni lo que se ejecuta fuera de Claude, como Codex.
- **Lecciones:** cuáles se han añadido y cuáles se han repetido, o «ninguna».
- **Mejoras:** puntos concretos sobre lo que se le pidió a Claude (los encargos y los mensajes del usuario) y sobre el reparto y uso del workflow. Decir cuáles tienen ahorro medible y cuáles no.
- **Errores:** por cada error de la sesión, proponer un test, hook o comprobación si es mecánico, y una norma solo si exige criterio. Anotar además las instrucciones que no cambiaron nada y los datos que costó encontrar.
- **Prueba, en los 10 informes que sigan al 2026-12-23:** anotar las correcciones de `coder` que `qa` vuelva a rechazar y las decisiones o términos del glosario contradichos, o «ninguno». En el décimo, proponer al usuario un método de bugs para `coder` o pasarle glosario y decisiones, según lo anotado, y retirar este punto.
- **Decisiones no tangibles:** anotar también lo que se descartó y por qué, aunque no se pueda medir. Ejemplo: no hacer comandos sencillos de Git en la sesión principal, porque Sonnet cuesta más que Haiku.

## Permisos

- Crear y actualizar notas sin pedir permiso. Pedirlo para borrarlas.
- Después de cambiar notas, hacer commit en `main` si el vault es un repositorio de Git.
- Hacer push sin preguntar solo si el bloque `claude-harness` declara un repositorio con push automático y coincide con el remoto actual. En otro caso, pedir permiso.
