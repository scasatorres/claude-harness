---
name: git
description: Delegate a Git operation to the git subagent.
argument-hint: "[branch | commit | pull | push | pr | cleanup] [details]"
disable-model-invocation: true
---

Operation requested by the user: $ARGUMENTS

Delegate it to the `git` subagent with the Agent tool. Do not run it yourself.

1. If no operation was given, infer it from the conversation and `git status`. Ask only if it is still unclear.
2. Include in the prompt: absolute repository path, operation, what changed and why, exact files, and test results. For `pr`, also the acceptance criteria of the slice it delivers, the manual checks, what was not tested and the risks. The subagent does not see this conversation.
3. A user who typed `push` or `pr` here has authorized that one operation: add the literal line `AUTHORIZED: push` or `AUTHORIZED: pr` to the prompt. Never add it without the user's permission. Any other push or pull request needs the user's permission first, except pushing review fixes to the user's own open pull request, authorized in advance (guidelines, section 8).
4. If the subagent stops on a conflict, an error or a doubt, handle it in the main conversation.
5. Relay the result in one or two lines.
