---
name: design
description: Delegate a design or a comparison with the mockup to the designer subagent.
argument-hint: "[screen or flow]"
disable-model-invocation: true
---

Design requested by the user: $ARGUMENTS

Delegate it to the `designer` subagent with the Agent tool. Do not design it yourself.

1. If nothing was given, take the agreed plan from the conversation. Ask only if it is still unclear.
2. Include in the prompt: absolute project path, mode (design or compare), feature, verifiable acceptance criteria, the user's choices so far and, to compare, the mockup and screenshot paths. The subagent does not see this conversation.
3. Relay its questions and directions, and delegate again with the answers.
4. The user approves the mockup before `coder` starts. Give `coder` the paths of the mockup and `DESIGN.md`.
