"""Acceptance tests: protection of main against gh writes and vault pushes."""

import unittest

from test_harness import HarnessCase
from test_main_branch_guard import GuardCase

MERGE = "repos/o/r/pulls/1/merge"
REF = "repos/o/r/git/refs/heads/main"


def graphql(query, flag="-f query="):
    return f"gh api graphql {flag}'{query}'"


class ApiSpellingTest(GuardCase):
    def test_method_spellings(self):
        self.expect("ask", (
            f"gh api -X put {MERGE}", f"gh api --method put {MERGE}", f"gh api -X=PUT {MERGE}",
            f"gh api -XPUT {MERGE}", f"gh api --method=put {MERGE}", f"gh api -iX PUT {MERGE}",
            f"gh api {MERGE} -X PUT", f"gh api {MERGE} --method=PUT", f"gh api -X 'PUT' {MERGE}",
            f"gh api -X PATCH {REF} -f sha=a", f"gh api {REF} -X DELETE",
        ), cwd=self.feat)

    def test_implicit_post_spellings(self):
        endpoint = "repos/o/r/merges"
        self.expect("ask", (
            f"gh api {endpoint} -f base=main", f"gh api -f base=main {endpoint}", f"gh api {endpoint} -F base=main",
            f"gh api {endpoint} -fbase=main", f"gh api {endpoint} -Fbase=main", f"gh api {endpoint} -f=base=main",
            f"gh api {endpoint} --field base=main", f"gh api {endpoint} --field=base=main",
            f"gh api {endpoint} --raw-field base=main", f"gh api {endpoint} --raw-field=base=main",
            f"gh api {endpoint} --input body.json", f"gh api {endpoint} --input=body.json",
            f"gh api --input - {endpoint} < body.json", f"cat body.json | gh api {endpoint} --input -",
            f"gh api -if base=main {endpoint}",
        ), cwd=self.feat)

    def test_flags_with_values_before_the_endpoint(self):
        self.expect("ask", (
            f"gh api -H 'Accept: application/vnd.github+json' -X PUT {MERGE}",
            f"gh api --header 'X-GitHub-Api-Version: 2022-11-28' -X PUT {MERGE}",
            f"gh api --jq .sha -X PUT {MERGE}", f"gh api -q .sha -X PUT {MERGE}",
            f"gh api -t '{{{{.sha}}}}' -X PUT {MERGE}", f"gh api --hostname github.com -X PUT {MERGE}",
            f"gh api -p nebula --silent -X PUT {MERGE}", f"gh api --cache 1h --verbose -X PUT {MERGE}",
            "gh api -H 'A: b' --hostname github.com repos/o/r/merges -f base=main",
        ), cwd=self.feat)

    def test_endpoint_spellings(self):
        self.expect("ask", (
            f"gh api -X PUT /{MERGE}", f"gh api -X PUT {MERGE}/", f"gh api -X PUT '{MERGE}?x=1'",
            f"gh api -X PUT https://api.github.com/{MERGE}", f"gh api -X PUT '{MERGE}'", f'gh api -X PUT "{MERGE}"',
            "gh api -X PUT repos/{owner}/{repo}/pulls/1/merge",
            "gh api -X PUT repos/o/r/branches/develop/protection --input p.json",
            "gh api -X DELETE repos/o/r/branches/master/protection/required_pull_request_reviews",
            "gh api -X POST repos/o/r/branches/main/protection/enforce_admins",
            "gh api -X PUT repos/o/r/rulesets/5 --input r.json", "gh api -X DELETE orgs/o/rulesets/5",
            "gh api repos/o/r/git/refs --raw-field ref=refs/heads/master --raw-field sha=a",
            "gh api repos/o/r/git/refs --field=ref=refs/heads/main -f sha=a",
            "gh api repos/o/r/contents/dir/a.txt -X PUT -f message=x", "gh api -X PATCH repos/o/r -f private=false",
            "gh api -X delete repos/o/r",
        ), cwd=self.feat)

    def test_shell_wrappers_and_layout(self):
        write = f"gh api -X PUT {MERGE}"
        self.expect("ask", (
            f"/opt/homebrew/bin/{write}", f"\\{write}", f'"gh" api -X PUT {MERGE}', f"command {write}",
            f"env {write}", f"sudo {write}", f"nohup {write} &", f"time {write}", f"timeout 5 {write}",
            f"exec {write}", f"GH_TOKEN=x {write}", f"GH_HOST=github.com {write}", f"! {write}",
            f"{{ {write}; }}", f"if true; then {write}; fi", f"for i in 1; do {write}; done", f"({write})",
            f"{write} >/dev/null 2>&1", f"2>/dev/null {write}", f"{write} | jq .", f"true && {write}",
            f"false || {write}", f"cd /tmp\n{write}", f"gh api \\\n  -X PUT \\\n  {MERGE}",
            f"gh \\\n api -X PUT {MERGE}", f"sh -c '{write}'", f"zsh -c '{write}'", f"bash -lc '{write}'",
            f"eval '{write}'", f"bash <<'EOF'\n{write}\nEOF", f"echo '{write}' | sh", f"OUT=$({write})",
            f"echo `{write}`",
        ), cwd=self.feat)

    def test_unanalysable_writes(self):
        self.expect("ask", (
            'gh api -X PUT "repos/o/r/pulls/$N/merge"', 'gh api -f base=main "repos/$O/$R/merges"',
            f'gh api -X "$M" {MERGE}', f"gh api --method=$M {MERGE}", 'gh $SUB api -X PUT repos/o/r/merges',
            f"gh api $FLAGS {MERGE}", 'gh api -X DELETE "$REF_URL"', 'gh repo $ACTION o/r',
        ), cwd=self.feat)

    def test_one_write_with_a_substitution_asks_and_is_not_denied(self):
        contents = "gh api -X PUT repos/o/r/contents/a.txt -f message=x"
        self.expect("ask", (
            f'{contents} -f content="$(base64 < a.txt)"',
            f"{contents} -f content=$(base64 < a.txt)",
            f"{contents} -f sha=$(git rev-parse HEAD:a.txt)",
            f"gh api -X PATCH {REF} -f sha=$(git rev-parse HEAD)",
            f"gh api -X PATCH {REF} -f sha=`git rev-parse HEAD`",
            f"gh api -X PUT {MERGE} -f sha=$(git rev-parse HEAD)",
        ), cwd=self.feat)

    def test_the_documented_ruleset_command_asks(self):
        self.expect("ask", (
            "gh api -X POST repos/o/r/rulesets --input - <<'JSON'\n{\"name\": \"protect-default-branch\",\n"
            " \"rules\": [{\"type\": \"deletion\"}]}\nJSON",
        ), cwd=self.feat)

    def test_graphql_spellings(self):
        merge = "mutation { mergePullRequest(input: {}) { clientMutationId } }"
        self.expect("ask", (
            graphql("mutation{mergePullRequest(input:{}){clientMutationId}}"),
            graphql("mutation M { a: mergePullRequest(input: {}) { clientMutationId } }"),
            graphql("mutation { a: addComment(input: {}) { clientMutationId } "
                    "b: deleteRef(input: {}) { clientMutationId } }"),
            graphql("# change\nmutation {\n  updateBranchProtectionRule\n  (input: {}) { clientMutationId }\n}"),
            graphql(merge, "--raw-field query="), graphql(merge, "--field=query="), graphql(merge, "-fquery="),
            graphql(merge, "-F query="),
            f"gh api /graphql -f query='{merge}'", f"gh api https://api.github.com/graphql -f query='{merge}'",
            f"gh api -X POST graphql -f query='{merge}'", f"gh api -f query='{merge}' graphql",
        ), cwd=self.feat)

    def test_reads_do_not_ask(self):
        self.expect(None, (
            f"gh api {MERGE}", f"gh api -X GET {MERGE}", f"gh api -X get {REF}", f"gh api --method=GET {REF} -f a=b",
            f"gh api {REF} --jq .object.sha", "gh api -H 'Accept: x' repos/o/r", "gh api --paginate --slurp repos/o/r/rulesets",
            "gh api repos/o/r/branches/main/protection -q .required_status_checks",
            "gh api --hostname github.com repos/o/r/rulesets/1", "gh api repos/o/r/contents/a.txt",
            "gh api user", "gh api repos/o/r 2>/dev/null | jq .private", "gh api /repos/o/r/",
            graphql("{ viewer { login } }"), graphql("query { repository(owner: \"o\", name: \"r\") { id } }"),
            graphql("query($n: Int!) { viewer { login } }") + " -F n=1",
            "gh repo view o/r", "gh repo list", "gh repo clone o/r", "gh pr view 1", "gh pr list", "gh ruleset list",
            "gh ruleset view 1", "gh ruleset check main",
        ), cwd=self.feat)

    def test_repo_delete_and_edit_spellings(self):
        self.expect("ask", (
            "gh repo delete", "gh repo delete --yes o/r", "gh repo edit --visibility public o/r",
            "gh repo edit o/r --visibility=public", "gh repo edit --default-branch=dev",
            "gh repo edit o/r --description x --default-branch dev", "env gh repo delete o/r --yes",
            "bash -c 'gh repo delete o/r --yes'", "echo o/r | xargs gh repo delete --yes",
        ), cwd=self.feat)

    def test_several_protected_operations_are_denied(self):
        write = f"gh api -X PUT {MERGE}"
        self.expect("deny", (
            f"{write}; {write}", f"{write} && git push origin main", f"{write}\ngh pr merge 2",
            "gh repo delete o/r --yes && gh repo delete o/s --yes",
            "gh repo edit o/r --visibility public; gh api -X DELETE repos/o/r/branches/main/protection",
            f"bash -c '{write} && {write}'",
        ), cwd=self.feat)


class VaultPushTest(HarnessCase):
    def setUp(self):
        super().setUp()
        self.vault = self.make_repo("vault")
        self.install(("y",), vault=str(self.vault), auto_push=True)
        self.bare = self.root / "vault.git"

    def commit(self, message):
        self.git("commit", "-q", "--allow-empty", "-m", f"docs: {message}", cwd=self.vault)

    def head(self, ref, cwd=None):
        return self.git("rev-parse", ref, cwd=cwd or self.vault).stdout.strip()

    def push(self, *args):
        return self.git("push", *args, cwd=self.vault, check=False)

    def assert_rejected(self, branch, *args):
        before = self.head(branch, self.bare)
        result = self.push(*args)
        self.assertNotEqual(result.returncode, 0, args)
        self.assertIn("Push rechazado", result.stderr, args)
        self.assertEqual(self.head(branch, self.bare), before, args)

    def assert_allowed(self, *args):
        result = self.push(*args)
        self.assertEqual(result.returncode, 0, f"{args}: {result.stderr}")

    def test_rewrites_and_deletions_are_rejected(self):
        for branch in ("main", "master"):
            with self.subTest(branch=branch):
                self.git("switch", "-q", "-C", branch, cwd=self.vault)
                self.commit("one")
                self.commit("two")
                self.assert_allowed("origin", branch)
                self.git("reset", "-q", "--hard", "HEAD~1", cwd=self.vault)
                self.commit("other")
                for args in (("-f", "origin", branch), ("--force-with-lease", "origin", branch),
                             ("origin", f"+{branch}"), ("origin", f"+HEAD:refs/heads/{branch}"),
                             ("origin", "--delete", branch), ("origin", "-d", branch),
                             ("--mirror", "--force", "origin")):
                    self.assert_rejected(branch, *args)

    def test_one_bad_ref_rejects_the_whole_push(self):
        self.commit("one")
        self.assert_allowed("origin", "main")
        self.git("branch", "feat/x", cwd=self.vault)
        self.git("commit", "-q", "--amend", "--allow-empty", "-m", "docs: rewritten", cwd=self.vault)
        self.assert_rejected("main", "--force", "origin", "feat/x", "main")

    def test_fast_forwards_are_allowed(self):
        self.commit("one")
        self.assert_allowed("origin", "main")
        self.commit("two")
        self.assert_allowed("origin", "main")
        self.git("switch", "-q", "-c", "feat/x", cwd=self.vault)
        self.commit("three")
        self.assert_allowed("origin", "feat/x:main")
        self.assertEqual(self.head("main", self.bare), self.head("feat/x"))
        self.git("tag", "v1", cwd=self.vault)
        self.assert_allowed("origin", "v1")

    def test_an_unconfigured_remote_is_rejected(self):
        self.commit("one")
        other = self.root / "other.git"
        self.git("init", "-q", "--bare", str(other), cwd=self.root)
        result = self.push(str(other), "main")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Push rechazado", result.stderr)


if __name__ == "__main__":
    unittest.main()
