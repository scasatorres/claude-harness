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
3. Add `AUTHORIZED: push` or `AUTHORIZED: pr` when the user typed `push` or `pr` here, or when section 5 of the guidelines authorizes it (an approved plan or a requested fix). Where section 5 says to ask, ask first; add `AUTHORIZED: workflows` only with the user's yes to that push.
4. If the subagent stops on a conflict, an error or a doubt, handle it in the main conversation.
5. Relay the result in one or two lines.
