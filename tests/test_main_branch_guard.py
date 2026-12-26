import json
import os
import subprocess
import sys
import time
import unittest

from test_harness import REPO, HarnessCase, module

HOOK = REPO / "claude" / "hooks" / "main_branch_guard.py"


class GuardCase(HarnessCase):
    def setUp(self):
        super().setUp()
        self.main = self.new_repo("main-repo")
        self.feat = self.new_repo("feat-repo")
        self.git("switch", "-q", "-c", "feat/x", cwd=self.feat)

    def new_repo(self, name):
        path = self.make_repo(name)
        self.git("commit", "-q", "--allow-empty", "-m", "chore: start", cwd=path)
        self.git("push", "-q", "-u", "origin", "main", cwd=path)
        return path

    def run_hook(self, stdin, script=HOOK):
        return subprocess.run([sys.executable, "-I", str(script)], env=self.env, input=stdin,
                              text=True, capture_output=True)

    def decide(self, command, cwd=None):
        payload = {"cwd": str(cwd or self.main), "tool_name": "Bash", "tool_input": {"command": command}}
        result = self.run_hook(json.dumps(payload))
        self.assertEqual((result.returncode, result.stderr), (0, ""), command)
        if not result.stdout:
            return None
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        return output["permissionDecision"]

    def expect(self, decision, commands, cwd=None):
        for command in commands:
            with self.subTest(command=command, cwd=str(cwd or self.main)):
                self.assertEqual(self.decide(command, cwd), decision)


class CommitTest(GuardCase):
    def test_commits_on_main_ask(self):
        self.expect("ask", (
            "git commit -m 'feat: x'", "git commit --amend --no-edit", "/usr/bin/git commit -m x",
            "git cherry-pick abc", "git revert HEAD", "git am x.patch", "git merge feat/x", "git pull",
            "git merge --continue", "git merge -m '--abort' feat/x", "git pull --ff-only --rebase",
            "env git commit -m x", "bash -c 'git commit -m x'", "eval 'git commit -m x'",
            'echo "$(git commit -m x)"', "git status; git commit -m x", "bash <<'E'\ngit commit -m x\nE",
        ))

    def test_master_and_the_first_commit_ask(self):
        self.git("switch", "-q", "-c", "master", cwd=self.feat)
        self.expect("ask", ["git commit -m x"], cwd=self.feat)
        empty = self.make_repo("empty", remote=False)
        self.expect("ask", ["git commit -m 'chore: start'"], cwd=empty)
        plain = self.root / "plain"
        plain.mkdir()
        self.expect("ask", ["git init && git commit -m x", "git commit -m x"], cwd=plain)

    def test_guidelines_commits_ask(self):
        (self.main / "guidelines").mkdir()
        self.expect("ask", ["git commit -m 'docs: x' -- global.md"], cwd=self.main / "guidelines")

    def test_commands_without_new_commits_pass(self):
        self.expect(None, (
            "ls", "git status", "git log --grep=commit", "echo git commit", "git merge --abort",
            "git cherry-pick --abort", "git merge --ff-only origin/main", "git pull --ff-only",
            "git commit --help", "git fetch origin", "gh pr view 3",
        ))

    def test_work_branches_pass(self):
        self.expect(None, (
            "git commit -m 'feat: x'", "git commit -m 'docs: run git push origin main'",
            "git commit -m \"$(cat <<'EOF'\nfix: x\n\ngit push origin main\nEOF\n)\"",
            "git add a && git commit -m x", "git push", "git push -u origin feat/x",
            "git commit -m x && git push", "git merge main", "git pull origin main",
        ), cwd=self.feat)

    def test_monitor_commands_are_checked(self):
        payload = {"cwd": str(self.main), "tool_name": "Monitor", "tool_input": {"command": "git commit -m x"}}
        self.assertIn('"ask"', self.run_hook(json.dumps(payload)).stdout)
        payload["tool_input"] = {"ws": {"url": "wss://github.example"}}
        self.assertEqual(self.run_hook(json.dumps(payload)).stdout, "")

    def test_the_first_commit_asks_on_any_branch(self):
        path = self.root / "trunk"
        path.mkdir()
        self.git("init", "-q", "-b", "trunk", cwd=path)
        self.expect("ask", ["git commit -m x"], cwd=path)

    def test_hidden_programs_and_fed_shells_ask(self):
        self.expect("ask", (
            "$(which git) commit -m x", "`which git` push", "git $SUB", "git `echo push` origin x",
            "echo 'git push origin main' | sh", "bash <<< 'git commit -m x'", "git symbolic-ref HEAD refs/heads/main && git commit -m x",
        ), cwd=self.feat)

    def test_detached_head_passes(self):
        self.git("switch", "-q", "--detach", cwd=self.main)
        self.expect(None, ["git commit -m x"])


class PushTest(GuardCase):
    def test_pushes_to_main_ask_from_any_branch(self):
        self.expect("ask", (
            "git push origin main", "git push origin master", "git push origin HEAD:main",
            "git push origin x:refs/heads/main", "git push origin +main", "git push origin :main",
            "git push origin --delete main", "git push -d origin master", "git push --all",
            "git push --mirror origin", "git push origin feat/x main", "git push -o ci.skip origin main",
            "git push origin 'refs/heads/*:refs/heads/*'", "git push origin :",
            "gh pr merge 3 --squash", "gh -R a/b pr merge 3",
        ), cwd=self.feat)

    def test_pushes_elsewhere_pass(self):
        self.expect(None, (
            "git push origin feat/x", "git push origin main:feat/y", "git push --tags",
            "git push origin tag v1.0", "git push origin feat/x:refs/heads/feat/x",
        ))

    def test_push_without_refspec_uses_the_push_destination(self):
        self.expect("ask", ["git push", "git push origin", "git push -u origin HEAD"])
        self.git("branch", "-q", "-u", "origin/main", cwd=self.feat)
        self.expect(None, ["git push"], cwd=self.feat)  # `simple` refuses a different name.
        self.git("config", "push.default", "upstream", cwd=self.feat)
        self.expect("ask", ["git push"], cwd=self.feat)
        self.git("config", "push.default", "matching", cwd=self.feat)
        self.expect("ask", ["git push"], cwd=self.feat)

    def test_destinations_hidden_in_arguments_or_configuration_ask(self):
        self.expect("ask", (
            "git push --al", "git push --mirr origin", "git push --rep=origin main", "git push origin {main,feat/x}",
            "git push origin ${B:-main}", "echo main | xargs git push origin",
            "git -c remote.origin.push=HEAD:main push", "git config remote.origin.mirror true && git push",
            "git branch -u origin/main && git push",
            f"git -C {self.main} push origin \"$(git branch --show-current)\"",
        ), cwd=self.feat)
        self.expect(None, (
            "git push -u origin \"$(git branch --show-current)\"", "git -c user.name=x push origin feat/x",
            "git config user.name x && git push",
        ), cwd=self.feat)
        self.git("config", "remote.origin.push", "refs/heads/feat/x:refs/heads/main", cwd=self.feat)
        self.expect("ask", ["git push", "git push origin feat/x"], cwd=self.feat)

    def test_several_protected_operations_are_denied(self):
        self.expect("deny", (
            "git commit -m x && git push", "git commit -m x; git push origin main",
            "git push origin main && gh pr merge 3", "bash -c 'git commit -m x && git push'",
            "git init && git commit -m x && git push -u origin main",
        ))


class GhTest(GuardCase):
    def test_api_writes_ask(self):
        self.expect("ask", (
            "gh api -X PUT repos/o/r/branches/main/protection --input p.json",
            "gh api -XDELETE repos/o/r/branches/main/protection",
            "gh api --method=DELETE /repos/{owner}/{repo}/branches/main/protection/enforce_admins",
            "gh api -X POST repos/o/r/branches/main/rename -f new_name=old",
            "gh api repos/o/r/rulesets -f name=x", "gh api --method DELETE repos/o/r/rulesets/1",
            "gh api -X PUT orgs/o/rulesets/1 -f enforcement=disabled",
            "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc -F force=true",
            "gh api -iXDELETE repos/o/r/git/refs/heads/master",
            "gh api -X DELETE repos/o/r/git/refs/heads%2Fmain",
            "gh api repos/o/r/git/refs -f ref=refs/heads/main -f sha=abc",
            "gh api repos/o/r/git/refs --input ref.json", 'gh api repos/o/r/git/refs -f ref="$REF" -f sha=a',
            "gh api repos/o/r/merges -f base=main -f head=x", "gh api repos/o/r/merge-upstream -fbranch=main",
            "gh api --method PUT repos/o/r/pulls/3/merge", "gh api https://api.github.com/repos/o/r/merges -F base=main",
            "gh api -X PUT repos/o/r/contents/a.txt -f message=x -f content=eA==",
            "gh api repos/o/r/contents/a.txt --method=DELETE -f sha=a",
            "gh api -X GET -X PUT repos/o/r/pulls/3/merge", "gh api repositories/1/merges -f base=main",
        ))

    def test_graphql_mutations_ask(self):
        self.expect("ask", (
            *(f"gh api graphql -f query='mutation {{ {name}(input: {{}}) {{ clientMutationId }} }}'" for name in (
                "createBranchProtectionRule", "updateBranchProtectionRule", "deleteBranchProtectionRule",
                "createRepositoryRuleset", "updateRepositoryRuleset", "deleteRepositoryRuleset", "createRef",
                "updateRef", "updateRefs", "deleteRef", "mergePullRequest", "mergeBranch", "createCommitOnBranch",
                "enablePullRequestAutoMerge", "enqueuePullRequest")),
            "gh api graphql -f query='\nmutation($id: ID!) {\n mergePullRequest(input: {pullRequestId: $id}) "
            "{ clientMutationId } }' -f id=x",
            "gh api graphql -F query=@q.graphql", "gh api graphql --input body.json",
            'gh api graphql -f query="$QUERY"', 'gh api graphql -f query="$(cat q.graphql)"',
            "gh api graphql --input - <<'EOF'\n{}\nEOF",
        ))

    def test_what_cannot_be_analysed_asks(self):
        self.expect("ask", (
            "gh api -X $METHOD repos/o/r/merges", 'gh api -X DELETE "repos/o/r/git/refs/heads/$B"',
            "gh api -X DELETE repos/o/r/git/refs/heads/{branch}", 'gh api "$URL"', "gh api $OPTS repos/o/r",
            "gh api repos/o/r/pulls/$(cat n)/merge -X PUT", "gh api repos/o/r/pulls/`cat n`/merge -X PUT",
            "echo x | xargs gh api -X DELETE", "bash -c 'gh api -X PUT repos/o/r/pulls/1/merge'",
            "env gh api repos/o/r/merges -f base=main", "echo \"$(gh api -X PUT repos/o/r/pulls/1/merge)\"",
            "gh api -X PUT repos/o/r/pulls/1/merge 'unterminated",
        ))

    def test_api_writes_to_the_repository_itself_ask(self):
        self.expect("ask", (
            "gh api -X PATCH repos/o/r -f visibility=public", "gh api --method=PATCH /repos/o/r/ -f default_branch=x",
            "gh api -X PATCH repos/{owner}/{repo} -F has_wiki=false", "gh api repos/o/r -X DELETE",
            "gh api -XDELETE https://api.github.com/repos/o/r", "gh api repos/o/r -f private=false",
            "gh api -X PATCH repositories/1 --input body.json",
        ))
        self.expect(None, (
            "gh api repos/o/r", "gh api repos/{owner}/{repo} --jq .default_branch",
            "gh api -X GET repos/o/r -f x=1", "gh api -X DELETE repos/o/r/subscription",
        ))

    def test_api_reads_and_other_writes_pass(self):
        self.expect(None, (
            "gh api repos/o/r/branches/main/protection", "gh api repos/o/r/rulesets --paginate --jq '.[].id'",
            "gh api -X GET repos/o/r/contents/a.txt -f ref=main", "gh api repos/o/r/git/refs/heads/main",
            "gh api 'repos/o/r/contents/a.py?ref=abc' -H 'Accept: application/vnd.github.raw'",
            'gh api "repos/$OWNER/$REPO/pulls"', "gh api repos/{owner}/{repo}/pulls/3/merge -i",
            "SHA=$(gh api repos/o/r/git/refs/heads/main --jq .object.sha)",
            "gh api graphql -f query='query($o: String!) { repository(owner: $o, name: \"r\") "
            "{ branchProtectionRules(first: 5) { nodes { pattern } } } }' -f o=x",
            "gh api graphql -f query='mutation { addComment(input: {}) { clientMutationId } }'",
            "gh api repos/o/r/issues/1/comments -f body='use gh api -X PUT repos/o/r/merges'",
            "gh api -X DELETE repos/o/r/git/refs/heads/feat/x",
            "gh api repos/o/r/git/refs -f ref=refs/heads/feat/x -f sha=a", "gh api --help",
        ))

    def test_repository_changes_ask(self):
        self.expect("ask", (
            "gh repo delete o/r --yes", "gh repo edit o/r --visibility public",
            "gh repo edit --visibility=private --accept-visibility-change-consequences",
            "gh repo edit o/r --default-branch dev", "gh repo edit o/r $FLAGS",
        ))
        self.expect(None, (
            "gh repo view o/r", "gh repo edit o/r --enable-squash-merge --enable-merge-commit=false "
            "--enable-rebase-merge=false --delete-branch-on-merge", "gh repo delete --help",
        ))

    def test_a_hidden_subcommand_asks(self):
        self.expect("ask", (
            "gh repo $ACTION o/r", "gh $SUB api -X PUT repos/o/r/pulls/1/merge", 'gh pr "$ACTION" 1',
            "gh $(echo api) -X PUT repos/o/r/merges", "gh repo `echo delete` o/r",
        ))
        self.expect(None, ('gh pr view "$N"', 'gh repo view "$REPO"', 'gh --repo "$REPO" pr list'))

    def test_one_write_with_a_substitution_is_recorded_once(self):
        self.expect("ask", (
            "gh api -X PUT repos/o/r/merges -f sha=$(git rev-parse HEAD)",
            "gh api -X PUT repos/o/r/merges -f sha=`git rev-parse HEAD`",
        ))
        self.expect("deny", [
            "gh api -X PUT repos/o/r/merges -f sha=$(gh api -X PUT repos/o/r/pulls/1/merge)"])

    def test_reads_with_a_substitution_pass(self):
        read = "gh api repos/o/r/commits/$(git rev-parse HEAD)/check-runs"
        self.expect(None, (
            read, f"{read}; {read}", "gh api repos/o/r/commits/`git rev-parse HEAD`/check-runs",
            'gh api "repos/o/r/commits/$(git rev-parse HEAD)/check-runs"', f"OUT=$({read})",
            "gh api repos/o/r/pulls --jq $(cat filter)", "echo 1 | xargs -I{} gh api repos/o/r/pulls/{}",
            "echo 1 | xargs -I N gh api repos/o/r/pulls/N",
        ))
        self.expect("ask", (
            "gh api repos/o/r/pulls/$(cat n) -X PUT", "gh api repos/o/r $(cat flags)", "gh api $(cat url)",
            "gh api -X $(cat method) repos/o/r/issues", "gh api graphql -f query=$(cat q)",
            "gh api repos/o/r/merges -f base=$(cat base)", "echo 1 | xargs -I{} gh api -X PUT repos/o/r/pulls/{}/merge",
            "echo -XDELETE | xargs -I{} gh api repos/o/r {}", "echo x | xargs gh api repos/o/r",
        ))

    def test_transferring_the_repository_asks(self):
        self.expect("ask", ["gh api -X POST repos/o/r/transfer -f new_owner=x"])

    def test_a_variable_that_may_be_an_option_of_repo_edit_asks(self):
        self.expect("ask", (
            "V=--visibility=public; gh repo edit $V", "gh repo edit $(cat flags)", "gh repo edit `cat flags`",
            "gh repo edit o/r --$NAME public",
        ))
        self.expect(None, ["gh repo edit o/r --homepage=$URL"])

    def test_a_quoted_parenthesis_does_not_end_a_substitution(self):
        self.expect(None, (
            'n=$(grep -c ")" notes.txt); git push origin feat/x', "n=$(grep -c ')' notes.txt); gh pr view 1",
            'n=$(echo "a)b" \\)); gh api repos/o/r',
        ), cwd=self.feat)
        self.expect("deny", ['gh pr merge 1; gh pr merge 2; echo $(grep -c ")" f)'], cwd=self.feat)
        self.expect("ask", ['echo $(echo ")"; gh api -X PUT repos/o/r/pulls/1/merge)'], cwd=self.feat)

    def test_a_heredoc_in_a_substitution_is_not_read_as_quotes(self):
        message = "\"$(cat <<'EOF'\nfeat: don't break\nEOF\n)\""
        self.expect(None, (f"git commit -m {message}", f"OUT=$(git commit -m {message})"), cwd=self.feat)

    def test_a_merge_after_a_substituted_repository_asks(self):
        self.expect("ask", (
            "gh -R $(cat repo) pr merge 1", "gh --repo $(cat repo) pr merge 1", "gh -R `cat repo` pr merge 1",
            "gh pr -R $(cat repo) merge 1", 'gh -R "$(cat repo)" pr merge 1',
        ))
        self.expect("deny", ["gh -R $(cat repo) pr merge 1; gh pr merge 2"])
        self.expect(None, ["gh -R $(cat repo) pr view 1"])

    def test_several_writes_are_denied(self):
        self.expect("deny", [
            "gh api -X DELETE repos/o/r/rulesets/1 && gh api -X PUT repos/o/r/pulls/1/merge"])


class ResolutionTest(GuardCase):
    def test_folders_are_followed(self):
        feat, main = self.feat, self.main
        self.expect(None, (
            f"cd {feat} && git commit -m x", f"cd '{feat}'\ngit commit -m x", f"git -C {feat} commit -m x",
            "cd ../feat-repo && git commit -m x", f"(cd {feat} && git commit -m x)",
        ))
        self.expect("ask", (
            f"cd {main} && git commit -m x", f"git -C {main} commit -m x", f"cd {main}; git push",
            f"(cd {feat} && git status); git commit -m x", f"cd {feat} | cat; git commit -m x",
            f"false && cd {feat}; git commit -m x", f"true || cd {feat}; git commit -m x",
            f"if false; then cd {feat}; fi; git commit -m x",
        ), cwd=main)
        self.expect("ask", [f"git -C {main} commit -m x"], cwd=feat)

    def test_tracking_a_remote_main_is_followed(self):
        self.expect("ask", (
            "git switch -t origin/main && git commit -m x", "git switch --track origin/main && git commit -m x",
            "git checkout --track origin/main && git commit -m x",
        ), self.feat)

    def test_commands_that_create_no_commit_add_no_prompt(self):
        self.expect(None, (
            "git merge --squash feat/x", "git merge --no-ff --no-commit feat/x", "git cherry-pick -n HEAD",
            "git revert --no-commit HEAD",
        ), self.main)
        self.expect("ask", (
            "git merge --squash feat/x && git commit -m x", "git merge --no-commit feat/x",
            "git pull --no-commit", "git cherry-pick -Xignore-space-change HEAD",
            "git cherry-pick -Xpatience HEAD", "git revert -Xrenormalize HEAD",
        ), self.main)

    def test_branch_switches_are_followed(self):
        self.expect(None, (
            "git switch -c feat/y && git commit -m x", "git checkout -b feat/y && git commit -m x",
            "git switch -c feat/y && git add a && git commit -m x",
            "git switch -c feat/y && git push -u origin HEAD", "git switch -c feat/y && git push",
        ))
        self.expect("ask", (
            "git switch main && git commit -m x", "git checkout main && git commit -m x",
            "git switch main; git commit -m x",
            "git branch -M main && git push -u origin main", "git branch -m main && git commit -m x",
            "(git switch main) && git commit -m x",
        ), cwd=self.feat)
        self.expect("ask", ["git switch -c feat/y || git commit -m x", "git switch -c feat/y; git commit -m x"])
        (self.main / "README").write_text("x")
        self.expect("ask", ["git checkout README && git commit -m x"])  # Restores a file.

    def test_what_cannot_be_analysed_asks(self):
        self.expect("ask", (
            "git commit -m 'unterminated", "cd $DIR && git commit -m x", "cd /does/not/exist && git commit -m x",
            "git -C \"$REPO\" commit -m x", "GIT_DIR=/x git commit -m x", "git --git-dir=/x/.git commit -m x",
            "git push origin \"$BRANCH\"", "$G commit -m git", "cd - && git push",
            "git switch \"$B\" && git commit -m x",
        ), cwd=self.feat)
        self.expect("ask", ["git push origin 'main"], cwd=self.feat)
        self.expect(None, ["git log 'unterminated"], cwd=self.feat)

    def test_unreadable_payloads(self):
        result = self.run_hook("not json: git push origin main")
        self.assertIn('"ask"', result.stdout)
        self.assertEqual(self.run_hook("not json").stdout, "")

    def test_a_missing_repository_folder_asks(self):
        self.assertEqual(self.decide("git commit -m x", cwd=self.root / "gone"), "ask")

    def test_commands_without_git_are_fast(self):
        started = time.monotonic()
        self.expect(None, ["ls -la"])
        self.assertLess(time.monotonic() - started, 0.5)


class VaultTest(GuardCase):
    def setUp(self):
        super().setUp()
        self.vault = self.new_repo("my vault")
        self.remote = str(self.root / "my vault.git")
        self.configure(self.remote)

    def configure(self, remote):
        data = self.home / ".config" / "claude-harness"
        data.mkdir(parents=True, exist_ok=True)
        (data / "config.json").write_text(json.dumps(
            {"vault": {"path": str(self.vault), "auto_push_remote": remote}}))

    def test_commit_and_push_pass(self):
        self.expect(None, (
            "git commit -m x", "git push", "git push origin main", "git commit -m x && git push",
        ), cwd=self.vault)
        self.expect(None, [f"git -C '{self.vault}' push"])

    def test_a_literal_variable_keeps_the_vault_exemption(self):
        path = str(self.vault)
        use = 'git -C "$V" add -A && git -C "$V" commit -m x'
        self.expect(None, (
            f'V="{path}"; {use}', f"V='{path}'\n{use}", f'V="{path}"; git -C "${{V}}" push',
            f'V="{path}"; cd "$V" && git commit -m x && git push',
            f'V="{path}"; git -C "$V" commit -m "fix(a): x" -m "Why (long):\n- it\'s <so>"',
            f"""V="{path}"; git -C "$V" commit -m 'docs: V costs 5 # not \\ a comment' 2>&1 | tail -1""",
            f'A=/nowhere; VAULT="{path}"; git -C "$VAULT" status | head -3; git -C "$VAULT" commit -m x',
        ))

    def test_a_literal_variable_does_not_hide_main(self):
        self.expect("ask", (
            f'V="{self.main}"; git -C "$V" commit -m x', f'V="{self.main}"; cd "$V" && git commit -m x',
            f'V="{self.vault}"; git -C "$V" push --force origin main',
        ), cwd=self.feat)

    def test_variables_that_are_not_surely_literal_ask(self):
        path, main = str(self.vault), str(self.main)
        commit = 'git -C "$V" commit -m x'
        self.expect("ask", (
            f'V="$(pwd)"; {commit}', f'V="$OTHER"; {commit}', f'V=`pwd`; {commit}', f'V="my vault"; {commit}',
            f'V=~/x; {commit}', commit,
            f'V="{path}"; V="{main}"; {commit}', f'V="{path}"; git -C "$V" status; V="{main}"; {commit}',
            f'V="{path}"; V+=x; {commit}', f'V="{path}"; read V <<< "{main}"; {commit}',
            f'V="{path}"; for V in "{main}"; do {commit}; done', f'V="{path}"; unset V; {commit}',
            f'V="{path}"; export "$N={main}"; {commit}', f'V="{path}"; printf -v "$N" %s x; {commit}',
            f'V="{path}"; eval "$X"; {commit}', f'V="{path}"; source ./env; {commit}',
            f'V="{path}"; . ./env; {commit}', f'V="{path}"; echo $((N)); {commit}',
            f'V="{path}" && true & {commit}', f'V="{path}" && {commit}', f'V="{path}"; git -C ""$V"" commit -m x',
            f'V="{path}"; echo "${{(P)${{(U):-v}}::=/m}}"; {commit}', f'V="{path}"; echo <<E\n${{(P)N::=/m}}\nE\n{commit}',
            f'V="{path}"; echo "$OTHER"; {commit}',
            f'V="{path}"; true # note \\\nsource ./env\n{commit}', f'V="{path}"; echo <<E\'x\'\nEx\nsource ./env\nE\n{commit}',
            f'V="{path}"; git -C "$V" commit -m "$(cat <<\'E\'\nE\nsource ./env\nE\n)"',
            f'V="{path}"; true "$(cat <<\'E\'\n)"; V="{main}"; echo "\nE\n)"\n{commit}',
            f'V="{path}"; git -C "$V" commit -m "$(cat <<\'EOF\'\nfix: x\nEOF\n)"',
            f'DIRSTACK="{path}"; git -C "$DIRSTACK" commit -m x',
            f'V="{path}" {commit}', f'V="{path}" | true; {commit}', f'V="{path}" & {commit}',
            f'false && V="{path}"; {commit}', f'(V="{path}"); {commit}', f'true; V="{path}"; {commit}',
            f'V="{path}"; git() {{ :; }}; {commit}', f'V="{path}"; if true; then {commit}; fi',
            f'V="{path}"; git -C $V commit -m x', f"""V="{path}"; git -C '$V' commit -m x""",
            f"""V="{path}"; bash -c 'git -C "$V" commit -m x'""",
            f'V="{path}"; echo "$(bash -c \'git -C "$V" commit -m x\')"',
            f'PWD="{path}"; cd "{main}"; git -C "$PWD" commit -m x',
            f'HOME="{path}"; git -C "$HOME" commit -m x',
        ))

    def test_single_quotes_keep_a_backslash_newline(self):
        work = str(self.feat)  # Joining the lines would give a real work branch.
        self.expect("ask", [f"V='{work[:-2]}\\\n{work[-2:]}'; cd \"$V\"; git commit -m x"])

    def test_other_remotes_and_destructive_pushes_ask(self):
        self.git("remote", "add", "other", str(self.root / "main-repo.git"), cwd=self.vault)
        self.expect("ask", (
            "git push other main", "git push --force origin main", "git push origin :main",
            "git remote set-url origin /x && git push", "git -c remote.origin.pushurl=/x push",
        ), cwd=self.vault)
        self.configure(None)
        self.expect("ask", ["git push"], cwd=self.vault)
        self.expect(None, ["git commit -m x"], cwd=self.vault)
        self.configure("/elsewhere.git")
        self.expect("ask", ["git push"], cwd=self.vault)


class InstallTest(GuardCase):
    def groups(self):
        return json.loads(self.settings.read_text()).get("hooks", {}).get("PreToolUse", [])

    def ours(self):
        return [g for g in self.groups()
                if any(h["command"] == module.MAIN_GUARD_COMMAND for h in g["hooks"])]

    def test_install_status_and_uninstall_keep_foreign_hooks(self):
        foreign = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
        self.claude.mkdir()
        self.settings.write_text(json.dumps({"hooks": {"PreToolUse": [foreign]}}))
        self.assertEqual(self.harness().status(), 1)
        self.install()
        self.install(())
        self.assertEqual(self.groups()[0], foreign)
        self.assertEqual(self.ours(), [{"matcher": "Bash|Monitor", "hooks": [
            {"type": "command", "command": module.MAIN_GUARD_COMMAND, "timeout": 10}]}])
        added = [h for h in module.HOOKS.values() if h.event == "PreToolUse"]
        self.assertEqual(len(self.groups()), 1 + len(added))
        self.assertEqual(self.harness().status(), 0)
        self.harness(("y",)).uninstall()
        self.assertEqual(self.groups(), [foreign])

    def test_a_wrong_matcher_is_repaired(self):
        self.install()
        settings = json.loads(self.settings.read_text())
        settings["hooks"]["PreToolUse"][0]["matcher"] = "Edit"
        self.settings.write_text(json.dumps(settings))
        self.assertEqual(self.harness().status(), 1)
        self.install(())
        self.assertEqual([g["matcher"] for g in self.ours()], ["Bash|Monitor"])
        self.assertNotIn("Edit", [g["matcher"] for g in self.groups()])

    def test_the_installed_wait_loop_guard_denies(self):
        self.install()
        payload = {"tool_name": "Bash", "tool_input": {"command": "while pgrep -f x; do sleep 1; done"}}
        result = subprocess.run(module.WAIT_GUARD_COMMAND, shell=True, env=self.env, text=True,
                                capture_output=True, input=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_installed_command_runs_and_asks_if_the_script_fails(self):
        self.install()

        def run():
            payload = {"cwd": str(self.main), "tool_input": {"command": "git commit -m x"}}
            return subprocess.run(module.MAIN_GUARD_COMMAND, shell=True, env=self.env, text=True,
                                  capture_output=True, input=json.dumps(payload))

        def decision(result):
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"]

        self.assertEqual(decision(run()), "ask")
        link = self.claude / "hooks" / "main_branch_guard.py"
        self.assertEqual(link.resolve(), HOOK)
        link.unlink()
        self.assertEqual(decision(run()), "ask")  # Missing: Python exits with 2.
        link.write_text("raise RuntimeError")
        self.assertEqual(decision(run()), "ask")


if __name__ == "__main__":
    unittest.main()
