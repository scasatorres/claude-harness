---
name: mobile-first-design
description: How to design mobile-first mockups and write the project's DESIGN.md. Use when designing or reviewing screens.
---

# Mobile-first design

The project's rules and `DESIGN.md` win over third-party design skills: for example, sentence case in Spanish, not Title Case.

## Rules

- Design at 375 px first, then 1280 px. No horizontal scroll.
- Touch targets of 44 px or more. AA contrast. Visible focus. Labelled controls.
- Every screen shows its states: empty, loading, error and success.
- Realistic, invented content; no lorem ipsum, no personal data.
- Motion only with a purpose, and honouring `prefers-reduced-motion`.
- Mockups are static HTML without external dependencies (no CDN, web fonts or remote images): they open from disk.

## First design of a project

Without `DESIGN.md`, propose 2 or 3 visual directions that really differ (typography, color, density, layout), each as a mockup of the same main screen, and let the user choose. Only the chosen one goes into `DESIGN.md`.

## DESIGN.md

At the project root, short, in Spanish:

```markdown
# Diseño
## Dirección        <!-- intent and tone, 2 or 3 lines -->
## Color            <!-- tokens with value and use -->
## Tipografía       <!-- families and scale -->
## Espaciado y forma
## Componentes      <!-- variants and states -->
## Movimiento
## Voz              <!-- wording and capitalization -->
```
