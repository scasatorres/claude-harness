---
name: pr-review
description: Review a pull request with the pr-reviewer subagent.
argument-hint: "[number]"
disable-model-invocation: true
---

Pull request requested by the user: $ARGUMENTS

Have the `pr-reviewer` subagent review it with the Agent tool. Do not review it yourself and do not use Opus.

1. Find the pull request. Without a number, take the current branch's one with `gh pr view`. If there is none, say so and stop.
2. Launch `pr-reviewer` giving only the repository (absolute path), the pull request number and, in a second round, the previously reviewed head SHA. Never pass the author's reasoning, a summary of the changes or a justification of the code.
3. Relay the findings to the user, in Spanish.
4. Do not publish anything on GitHub unless the user authorizes that specific comment. Then write it in English and post it with `gh pr review <n> --comment`. Never approve or request changes.
5. The reviewer does not fix anything. Fixes are made by the main session, with Sonnet.
