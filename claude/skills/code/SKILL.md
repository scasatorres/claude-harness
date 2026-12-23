---
name: code
description: Delegate an implementation to the coder subagent.
argument-hint: "[task or plan]"
disable-model-invocation: true
---

Task requested by the user: $ARGUMENTS

Delegate it to the `coder` subagent with the Agent tool. Do not implement it yourself.

1. If no task was given, take the agreed plan from the conversation. Ask only if it is still unclear.
2. Include in the prompt: absolute project path, plan, test seams, the verifiable acceptance criteria of the current slice only and, on a second round, the failing tests from `qa`. If there are no criteria, write them and show them first. The subagent does not see this conversation.
3. Check its result. Next comes `qa`: at most two coder and `qa` rounds, then stop and consult the user.
4. After two failed attempts, explain what was tried and ask the user. Never move to Opus without their permission.
