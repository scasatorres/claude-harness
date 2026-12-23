---
name: qa
description: Delegate testing to the qa subagent.
argument-hint: "[what to test, or a bug]"
disable-model-invocation: true
---

Testing requested by the user: $ARGUMENTS

Delegate it to the `qa` subagent with the Agent tool. Do not write the tests yourself.

1. Include in the prompt: absolute project path, the verifiable acceptance criteria of the current slice only, or the bug, how to run the project and, if there is one, the path of the approved mockup. If there are no criteria, write them and show them first. Do not describe the implementation: `qa` tests from the criteria. The subagent does not see this conversation.
2. If it is a web project without `@playwright/test`, ask the user before delegating and say in the prompt whether they permit installing it.
3. Relay the verdict and the bugs. Bugs go to `coder`: at most two coder and `qa` rounds, then stop and consult the user.
