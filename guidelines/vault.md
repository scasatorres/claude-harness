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
| `Aprendizajes/<tema>.md` | Solo si sirve para otro proyecto y ha costado descubrirlo. Ampliar la nota existente antes de crear otra. |

- Al arrancar un proyecto, crear la ficha y las decisiones a partir de `Plantillas/` antes que el repositorio. Su `CLAUDE.md` apunta a la ficha.
- Al retomarlo, leer primero la ficha y la última entrada del diario.

## Permisos

- Crear y actualizar notas sin pedir permiso. Pedirlo para borrarlas.
- Después de cambiar notas, hacer commit en `main` si el vault es un repositorio de Git.
- Hacer push sin preguntar solo si el bloque `claude-harness` declara un repositorio con push automático y coincide con el remoto actual. En otro caso, pedir permiso.
