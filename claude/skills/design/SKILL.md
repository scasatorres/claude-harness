---
name: design
description: Delegate a design or a comparison with the mockup to the designer subagent. Use for new screens or flows before coding them, to compare what was built with the approved mockup, and before delegating to `designer`.
argument-hint: "[screen or flow]"
---

Design requested by the user: $ARGUMENTS

Delegate it to the `designer` subagent with the Agent tool. Do not design it yourself.

1. If nothing was given, take the agreed plan from the conversation. Ask only if it is still unclear.
2. Include in the prompt: absolute project path, mode (design or compare), feature, verifiable acceptance criteria, the user's choices so far and, to compare, the mockup and screenshot paths and, with several slices, the screens and states this slice covers. The subagent does not see this conversation.
3. Relay its questions and directions, and delegate again with the answers.
4. Open the mockups in the user's browser (`open` on macOS, `xdg-open` on Linux) and, if the project has Playwright, open too the screenshots at 375 and 1280 px from `docs/design/<feature>/.screens/`.
5. The user approves the mockup before `coder` starts. Give `coder` and `qa` the path of the approved mockup, and `coder` also `DESIGN.md`.
6. After comparing: serious differences (they break the design or the use) go to `coder` without asking, within the two `coder`-`qa` rounds; list the minor ones in the pull request, without stopping.

## Where mockups live

`DESIGN.md` is always versioned in the repository.

- **With a vault:** add `docs/design/` to the project's `.gitignore`. Once the user approves a mockup, copy it, without `.screens/`, to `Proyectos/<name>/Diseño/<feature>/` in the vault and commit the vault as usual. If the local copy is missing, copy it back.
- **Without a vault:** `docs/design/` is versioned; add `docs/design/**/.screens/` to `.gitignore`.

Before the pull request and before every later push of fixes, delete `e2e/.screens/` and `docs/design/**/.screens/`, and with a vault also the local `docs/design/` if Git ignores it: ignored files keep the worktree from being cleaned up.
