#!/bin/sh
# SessionStart hook: its output is added to Claude's context.
echo 'Pauta global del usuario: antes de tu primera respuesta, invoca la skill caveman con la herramienta Skill, salvo que ya esté cargada en esta conversación. Mantenla activa toda la sesión, hasta que el usuario pida desactivarla.'
echo 'Con cada tarea nueva o cambio de fase, invoca la skill router antes de actuar, también si el usuario la pide con palabras normales. No en preguntas sencillas; que te pidan investigar o consultar documentación externa no lo es.'
