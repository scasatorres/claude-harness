---
tipo: aprendizaje
creado: {{date:YYYY-MM-DD}}
---

# Defectos

Las reglas están en `~/.claude/skills/router/agent-log.md`: léelas antes de escribir.

Defectos confirmados de `coder` y `qa`, una fila por pull request. Las celdas son bloqueantes/importantes/menores; «—» significa que el agente no trabajó en ese pull request. Halla: quién encontró los defectos graves (bloqueantes más importantes) de `coder`, cinco cifras en el orden qa/revisión/designer/CI/usuario que suman esos defectos; «0/0/0/0/0» si no tiene ninguno grave; «—» si `coder` no trabajó o no se sabe. Rondas: rondas de revisión del pull request; 0 si no se revisó, «—» si no se sabe. Origen: anotada o reconstruida.

| Fecha | Proyecto | PR | coder | qa | Halla | Rondas | Origen |
| --- | --- | --- | --- | --- | --- | --- | --- |
