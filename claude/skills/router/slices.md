# Slices

For work with two or more slices. Two modes. **Merge by merge** is the default. **Stacked** only when the user says yes: to run autonomously, without waiting for their merges.

## Both modes

Keep the pending ones, with their criteria and seams, in `Próximos pasos` of the project's `Ficha.md`, or in GitHub Issues without a vault.

A mechanical change across the whole codebase goes in another order: add the new form, migrate in batches, remove the old one.

## Merge by merge

Work one slice at a time: start the next from updated `main` once the user has merged the previous one.

## Stacked

Before starting, the user has approved the mockups of every slice.

- Slice 1 branches from `main`; each next one from the previous slice's branch, and its pull request has that branch as base. Its description names the pull request it depends on and says to merge that one first.
- Each slice keeps its full cycle: `coder`, `qa`, `git`, review and, when it applies, security review, which also covers the slices below: say so. The next slice starts once the previous one is reviewed and fixed.
- A fix on a lower branch is merged into each branch above, bottom up; rerun the affected tests.
- Before each slice and before reporting, check every open pull request of the stack (`gh pr view <n> --json state,baseRefName,mergeable,statusCheckRollup`). No polling.

### After the user merges the bottom one

1. Check that the next pull request's base is now `main`; if not, `gh pr edit <n> --base main`.
2. Bring `origin/main` into the next branch with a merge, never a rebase or a forced push. A squash causes false conflicts, so take the merged pull request's head (`gh pr view <n> --json headRefOid`): if `git diff --quiet <head> origin/main` and `git merge-base --is-ancestor <head> HEAD` both succeed, `git merge -s ours origin/main`; otherwise `git merge --no-edit origin/main`, resolving conflicts with Sonnet.
3. Push, which starts CI against `main` (a change of base alone does not), and merge the branch into those above.

### Questions

Ask only about what changes the approved scope or criteria, is hard to reverse, costs money, deploys, touches real data or already needs permission. Decide the rest, carry on and note it in the pull request. While an answer is pending, do what does not depend on it.

### Ready to merge

Only the lowest open pull request can be ready: base `main`, CI green, review finished and no conflicts. Say so in the conversation and with `PushNotification` (load it with ToolSearch) when available, and list the others as «en espera de #n». The user merges.
