**English** | [Español](README.es.md)

# claude-harness

My global [Claude Code](https://code.claude.com/docs) setup as installable code: guidelines, subagents, skills and guard hooks that turn a coding assistant into a supervised engineering workflow.

**The problem.** An AI agent with access to your files and credentials can commit straight to `main`, review its own code, spend an expensive model on mechanical work or obey text found in a pull request. And its configuration usually lives, unversioned and untested, on one computer. This repository puts that configuration under version control, tests it and installs it on any macOS or Linux machine with one command. It applies to every project of the user who installs it.

The harness talks to its user in Spanish: the guidelines, the installer messages and the reports are written in that language.

## What it shows technically

- **Hooks as guardrails.** Python hooks inspect tool calls before they run: they ask before a commit or push to `main`, limit what each subagent may run or edit, and keep the fallback reviewer read-only. Their known limits are written down.
- **Subagents with a model chosen per job.** Haiku for Git, Sonnet for code, tests, design, research and review, Opus for planning, and elsewhere only with your permission. Each subagent has its own instructions and, where it matters, a restricted tool set or a guard.
- **A review flow with a second opinion.** Pull requests are reviewed by OpenAI Codex, run with no tools, or by a read-only Claude subagent when Codex cannot. The user merges.
- **Security thinking.** Consent per project before code is sent to OpenAI, secret detection on the diff, pull request text marked as untrusted data, and updates that are applied only for the commit the user approved.
- **Tests and CI.** Standard-library `unittest` suite, including acceptance and upgrade tests, run against a temporary home folder on Ubuntu and macOS. CI also requires a changelog version for user-visible changes. Actions are pinned by commit, with read-only permissions.
- **Living documentation.** A guideline, not a hook, asks Claude to keep each of your projects' README written as a technical CV and updated with every relevant change.
- **An installer that is safe to run.** Idempotent, with `--dry-run`, backups and `uninstall`. Python 3.9, no dependencies.

## Architecture

```mermaid
flowchart TD
    U[Request in plain words] --> R[router skill picks the route]
    R --> P[Plan and acceptance criteria<br/>approved by the user]
    P --> C[coder: code and unit tests]
    C --> Q[qa: integration and browser tests]
    Q -. failures .-> C
    Q --> G[git: commit and pull request]
    G --> V[Review: Codex, or pr-reviewer]
    V --> M[The user merges]
    H{{Guard hooks}} -. check tool calls .-> C & Q & G & V
```

This is the route of a feature. Small fixes are done directly, without plan mode or `coder`.

| Folder | Content |
| --- | --- |
| `guidelines/` | Rules loaded in every session; `deploy.md` (deployment and security checklist) only when planning or touching what it covers. |
| `claude/` | Subagents, skills and hooks. |
| `installer/`, `install.sh` | Install, status, update and uninstall. |
| `git/hooks/` | `commit-msg`, and `pre-push` for the vault. |
| `tests/`, `.github/` | Test suite and CI. |
| `third_party/` | Third-party skills, pinned to a commit. |

## Key design decisions

| Decision | Reason |
| --- | --- |
| Mechanical rules are code (hooks, tests); rules that need judgement are guidelines. | A guideline is an instruction to the model; a hook checks the command itself. The review flow and the model policy are guidelines, not enforced by code. |
| The installer links to the repository instead of copying. | What you edit and version is what runs. |
| `./install.sh update` instead of `git pull`. | With links, `git pull` activates new code before anyone reads it. `update` shows the changelog, offers the diff and asks. |
| The text of a pending update is not put into Claude's context. | It is not approved yet, so it must not be able to instruct the assistant. |
| The reviewer is, when possible, a different model from the author, and receives nothing from their conversation: only the pull request, whose description is treated as untrusted data. | The same model that wrote the code should not judge it. |
| `qa` writes tests from the acceptance criteria before reading the implementation. | Expected results come from the requirement, not from what the code does. |
| Subagents that do not need the project's `CLAUDE.md` in advance skip it. | Less context per launch; those that need it read it themselves. |
| The simplest model that can do the task well. | Cost. Opus never takes over a task without asking. |
| Personal settings live in `~/.config/claude-harness/`. | A fork gets no paths, remotes or vault access. A test checks that no home-folder paths, vault remotes or the owner's user name slip into the code. |

## Requirements

macOS or Linux, Claude Code, Git and Python 3.9 or later. On Windows, use WSL.

## Installation

```bash
git clone <repository-url> ~/git/claude-harness
cd ~/git/claude-harness
./install.sh --dry-run   # shows what will change
./install.sh
```

Then open a new Claude Code session. It applies to all your user's projects.

The installer creates links to this folder. If you move it, run `./install.sh` again. If a file of yours clashes with one of the harness, it asks before replacing it and keeps a copy.

## Commands

| Command | What it does |
| --- | --- |
| `./install.sh` | Installs or repairs. It can be repeated without duplicating anything. |
| `./install.sh status` | Checks the installation. |
| `./install.sh update` | Shows what is new in each version you are missing and applies it if you approve. |
| `./install.sh uninstall` | Removes the harness and restores the copies. |

The installation only shows a summary of the changes; `--verbose` and `--dry-run` list them.

## Updates

Use `update` rather than `git pull`: with links, `git pull` activates the new code without your review. If you have already run `git pull`, `update` or `./install.sh` complete the installation and show you what is new.

What each version brings is in [`CHANGELOG.md`](CHANGELOG.md). `update` summarises it and asks: apply, view the code or cancel. The summary is written by whoever publishes the changes: look at the code before applying if you do not trust the remote, because the update runs code on your computer.

When a session is opened or resumed, a hook checks for a version that is not installed (it waits for the remote for at most 3 seconds, without asking for credentials, and at most once every 5 minutes). If there is one, you see what is new and Claude asks whether to update or to postpone until the next day. Claude cannot restart the session: when it finishes it asks you to type `/restart`, or `/exit` and `claude --continue`. Internal changes are not announced.

Claude uses `./install.sh update --approve <commit>`, which only applies if the remote is still at that commit, and `--postpone <commit>`. If the installation needs an answer from you, it stops and you have to run `./install.sh` in the terminal.

## What it installs

| Piece | Purpose |
| --- | --- |
| `guidelines/` | Guidelines that Claude loads in every session; `deploy.md` only when planning or touching what it covers. |
| `claude/agents/git.md` | Haiku subagent for branches, commits, pushes and pull requests. |
| `claude/agents/pr-reviewer.md` | Sonnet subagent that reviews pull requests without changing anything, when Codex cannot. |
| `claude/hooks/review_guard.py` | Lets that subagent run only read commands from a closed list, without access to your private files. |
| `claude/skills/pr-review/` | The `/pr-review` skill, to ask for a review by hand, and `codex_review.py`, which does it with Codex. |
| `claude/hooks/git_guard.py` | Blocks the usual forms of destructive operations in the `git` subagent. |
| `claude/hooks/caveman_reminder.sh` | Reminds Claude to activate `caveman` and to use `router` at the start of each session. |
| `claude/skills/router/` | Picks the skills and agents for each task and records what worked. With `find_skill.py` it follows the plugin skills that Claude cannot invoke. |
| `"model": "opusplan"` in `settings.json` | Uses Opus in plan mode and Sonnet otherwise. |
| `"autoCompactWindow": 250000` in `settings.json` | Sets the auto-compact window: the conversation is compacted before it reaches 250,000 tokens of context. |
| `claude/skills/git/` | The `/git` skill, to launch the subagent by hand, and `clean_branches.py`. |
| `claude/hooks/update_check_hook.py` | Announces versions that are not installed when the session starts. |
| `claude/hooks/review_reminder_hook.py` | With a vault, reminds once a day that the harness is due for review: 14 days after the date in the `Última revisión: AAAA-MM-DD` line of `Proyectos/claude-harness/Roadmap.md`, or with 10 session reports since then. |
| `claude/hooks/agent_lessons_hook.py` | Gives `coder` and `qa`, at every launch, the lessons learned from their past failures. |
| `claude/hooks/clean_branches_hook.py` | Cleans merged branches in the background at the start of each session. |
| `claude/hooks/main_branch_guard.py` | Asks for your authorisation before each commit or push to `main` or `master`, except in the vault, and before the `gh` writes that change them or remove their protection. It checks the commands of the Bash and Monitor tools. |
| `claude/hooks/wait_loop_guard.py` | Blocks loops that wait for a process with `pgrep -f`, which can see each other and never end, and, in subagents, loops that sleep with no limit. |
| `claude/skills/git/pull_request_template.md` | Common pull request template, for projects without their own. |
| `claude/agents/coder.md` | Sonnet subagent that implements the changes and their unit tests. |
| `claude/agents/qa.md` | Sonnet subagent that writes and runs the other tests, without touching production code. |
| `claude/hooks/role_guard.py` | Limits, for `coder`, `qa` and `designer`, the Git and `gh` commands and the files they can edit; for `qa` and `designer`, also access to your browser. It does not stop writes made from the terminal. |
| `claude/skills/browser-testing/` | How to write browser tests with Playwright and fictitious users. |
| `claude/skills/code/`, `claude/skills/qa/` | The `/code` and `/qa` skills, to launch those subagents by hand. |
| `claude/skills/pm/` | The `/pm` skill: proposes, scores, challenges and records product ideas. |
| `claude/agents/product-researcher.md` | Sonnet subagent that researches on the web, without access to your files or the terminal. |
| `claude/agents/idea-critic.md` | Sonnet subagent that tries to knock ideas down, without network or terminal. |
| `claude/agents/designer.md` | Sonnet subagent that makes mockups and compares them with what was built. |
| `claude/skills/design/`, `claude/skills/mobile-first-design/` | The `/design` skill and mobile-first design rules. |
| `git/hooks/commit-msg` | Rejects commits that do not follow Conventional Commits. |
| `third_party/` | The `caveman`, `grilling`, `grill-me`, `find-skills`, `frontend-design`, `web-design-guidelines` and `review-animations` skills, at a pinned version. |

The `main` and `master` control recognises the usual forms: if it cannot tell the branch or the destination, it asks. For `gh api` it asks before writing to branch protection, rulesets, the `main` or `master` refs, merges, repository contents and the repository itself (changing or deleting it), also with GraphQL; also before `gh repo delete` and before changing the visibility or default branch with `gh repo edit`. Other `gh api` writes pass. It does not detect aliases, scripts that call Git or `gh` internally, requests made with other programs such as `curl`, or `git update-ref`, nor `git rebase`, `git reset`, `git branch -f main` or `git fetch . x:main`, which move `main` without creating a direct commit. It does not affect what you run in your terminal and, if it exceeds its time limit, Claude Code lets the command through.

The `commit-msg` hook is installed only in repositories you create or clone afterwards. In an existing one, run `git init` inside it: it deletes nothing. It does not act in projects that use `core.hooksPath`, such as those with Husky.

## Use without commands

Ask for things in plain words. Claude picks the route, announces it in one line (`Ruta: … Motivo: …`) and carries on; it only stops for your approvals or when in doubt. A small fix is done directly. The `/` commands remain as an optional shortcut.

Each task leaves a learning: in the vault's `Aprendizajes/Enrutado.md` or, without a vault, in `~/.config/claude-harness/Enrutado.md`. Turning it into a harness rule needs your approval.

Several routes use the [`mattpocock-skills`](https://github.com/mattpocock/skills) plugin, which the installer does not install yet. Inside Claude Code:

```text
/plugin install mattpocock-skills@claude-plugins-official
```

Without it, Claude says so and carries on with the harness's own pieces.

## Agent lessons

`coder` and `qa` start every launch blank. When a failure of theirs is confirmed, Claude records it as a one-sentence lesson and tells you, without asking for approval. A hook gives each agent its own lessons at every launch, in every project. The harness ships only the mechanism: the lessons are yours and never enter this repository.

- **Where:** `Aprendizajes/Agentes/<agent>.md` in the vault or, without a vault, `~/.config/claude-harness/agentes/<agent>.md`.
- **Format:** a table `| Lección | Ámbito | Veces | Proyectos | Desde | Repetida | Estado |`. `Ámbito` is `general` or a technology. `Desde` is the day the lesson was added and `Repetida` the day of its last repeat (`—` if none); the agent receives neither. The old table without these two columns still loads. Only `activa` rows are loaded; `reforzada` (already covered by a test, hook or rule) and `retirada` are not.
- **Limits:** the last 20 active lessons, within 4,000 characters.
- **Repeats:** Claude proposes a reinforcement, which needs your approval.
- A lesson that only applies to one project goes to that project's `CLAUDE.md`.

## Agent defects

To see whether `coder` and `qa` improve over time, Claude writes one row per pull request they worked on, with figures only, without asking for approval.

- **Where:** `Aprendizajes/Agentes/Defectos.md` in the vault or, without a vault, `~/.config/claude-harness/agentes/Defectos.md`. It never enters this repository.
- **Format:** a table `| Fecha | Proyecto | PR | coder | qa | Halla | Rondas | Origen |`. Each agent's cell holds its blocking, important and minor defects (`0/2/1`); `—` means it did not work on that pull request.
- **Who found them:** `Halla` splits `coder`'s blocking and important defects by who found them, in the order qa/review/designer/CI/user (`1/2/0/0/0`). `Rondas` is the number of review rounds (`0` if not reviewed). In `Halla`, `—` means `coder` did not work or it is unknown; in `Rondas`, unknown.
- **What counts:** every confirmed defect in the code it wrote; for `qa`, those it let through that a test from the acceptance criteria would have caught, and its flawed tests.
- **Zeros are written:** a clean pull request has its row, so a missing row means unknown.

## Product and design

1. When you ask for product ideas (or with `/pm`), Claude does not need you to give it a problem: it starts from `PRODUCT.md` (which says whether the project is personal or for others) and the ideas already recorded. It researches up to five and presents them all scored: value (1 to 5), effort (S, M, L) and confidence (Alta, Media, Baja, that is high, medium, low; it is not a probability).
2. You choose which ones continue and only those go to the critic. In a personal project the critique is shorter and there is no success metric or removal criterion. Each idea is recorded with the reason: in the vault or, without a vault, in `docs/product/ideas.md`.
3. An idea you bring yourself does not go through `/pm`: it is shaped directly, with the critic only if you ask.
4. Once the idea is approved, Claude chains the plan, the design if needed, the coding, the tests, the comparison and the pull request, and only stops for your approvals. If the idea is split into several deliveries, each has its own pull request and the next one waits until you merge the previous one. If you ask Claude to work autonomously (it asks when planning), it chains them instead: each pull request builds on the one before, it only asks you about important decisions, and it tells you which one is ready to merge.
5. For new screens or flows, Claude (or you with `/design`) makes mockups in `docs/design/` and opens them in the browser. In a project's first design you choose between two or three visual directions, which are kept in `DESIGN.md`.
6. Serious differences between what was built and the mockup are fixed automatically; minor ones are listed in the pull request.

With a vault, `docs/design/` is not versioned: approved mockups are copied to the vault. Without a vault, they are versioned without the screenshots. `DESIGN.md` is always versioned.

When researching, only a generic description of the problem and of the ideas already recorded is sent to the web, without the project name or private data.

## Branch cleanup

With "squash and merge", Git does not know a branch is merged and `git branch -d` refuses. `clean_branches.py` asks GitHub:

```bash
python3 ~/.claude/skills/git/clean_branches.py [--repo PATH] [--dry-run] [--quiet]
```

It needs `gh` logged in. It only deletes a local branch if `origin` is on GitHub, a pull request from the repository itself with that name is merged and contains the local tip, no open pull request uses it, and it is not the default branch, `main`, `master`, `develop` or the one of the main directory.

If the branch is in a worktree, it removes it first, unless it is locked, has changes, untracked files, submodules, an operation in progress, ignored files that cannot be regenerated (such as `.env`) or a process working inside. On any doubt or error, it keeps the branch. It does not touch remote branches or stashes; it only removes `origin/<branch>` if the remote branch no longer exists.

At session start it runs by itself, in the background, at most once every five minutes per repository, and shows nothing. Each deletion is logged in `~/.config/claude-harness/cleaned-branches.log`. To recover a branch: `git branch <branch> <sha>`. If Git has already discarded the commit, download it first with `git fetch origin refs/pull/<number>/head`.

## Model

The installer only adds `opusplan` if you have no model configured, and `uninstall` only removes it if the installer added it; if you later change the model and install again, it stops treating it as its own. If `model` is missing (for example, because you deleted it), reinstalling adds it again. To use another one, change `model` in `~/.claude/settings.json` or use `/model`: the installer will respect it and warn you that the model policy of the guidelines needs `opusplan`.

## Compaction

The installer adds `"autoCompactWindow": 250000` to `~/.claude/settings.json`: Claude Code compacts the conversation earlier, which spends fewer tokens at the cost of compacting more often. If you notice that details get lost, raise the value, for example to 300000: reinstalling keeps yours, and `uninstall` only removes the one the installer added. A value saved per model with `/autocompact` and the `CLAUDE_CODE_AUTO_COMPACT_WINDOW` environment variable take precedence over this setting.

## Pull request review

If [Codex CLI](https://github.com/openai/codex) is installed and logged in (`codex login`), it reviews the pull requests, so that the model that wrote the code is not the one reviewing it. The harness does not install it. If Codex is missing, fails or has used up its limit, the `pr-reviewer` subagent reviews. `/pr-review --both <number>` uses both.

**Privacy:** when reviewing with Codex, part of the project's code, the pull request, the base branch's `CLAUDE.md` and the guidelines about code are sent to OpenAI. That is why permission is asked once per project. The answer is saved in `~/.config/claude-harness/config.json`, keyed by the `origin` remote without credentials:

```bash
python3 ~/.claude/skills/pr-review/codex_review.py status --repo <path>
python3 ~/.claude/skills/pr-review/codex_review.py consent --repo <path> allow   # or deny
```

Claude does the work; Codex is an external validator that only returns a text report. It does not edit, run project code, comment or decide the merge, and Claude checks each finding before presenting it.

Codex receives only what goes in the request:

- The diff, the changed files, the files related to them and the list of file names in the tree.
- The title, description and CI status of the pull request.
- The base branch's `CLAUDE.md` and the guideline sections about code (language, commits and pull requests, quality and security).

It receives no history, remotes or sensitive files (`.env`, keys, certificates, credentials; they are listed by name). If the diff contains something shaped like a key or token, nothing is sent. Passwords inside URLs are hidden. It has no tools: it cannot run commands or read files, so not even its own session file. The `codex` process only receives a closed list of environment variables. It does not load your Codex configuration; if you create an `AGENTS.md` in the Codex folder, it is sent. The secret filters recognise known names and formats: a secret written another way would be sent.

Reviews use `gpt-5.6-terra` with `high` reasoning (`REVIEW_MODEL` and `REVIEW_EFFORT` in `codex_review.py`), whatever model you have in Codex. It is an old model that may stop being available. To change them without touching the code or your Codex configuration, add to `config.json`:

```json
{"codex_review": {"model": "gpt-6-luna", "effort": "medium"}}
```

Merge those keys with the ones already in `codex_review`. If the model is rejected, the review fails stating why and `pr-reviewer` reviews.

The `pr-reviewer` subagent cannot read the hidden files and folders of your home folder (`~/.ssh`, `~/.aws`, `~/.config`, `~/.codex`, `~/.claude`…), `~/Library` or `.env` files (it can read the example ones). The only exception is the long outputs of the current session, which Claude Code keeps in `~/.claude`. It is not a full isolation: it can read other files, including secrets kept in ordinary folders, and whatever Git already tracks; `git` and `gh` use your credentials.

### Security review

With the `/security-review` skill that comes with Claude Code. Claude runs it, without asking, when the pull request touches authentication, permissions, personal data, payments, external input, secrets, dependencies, CI or hooks. You can also ask for it with `/pr-review --security <number>`. It does not replace the normal review.

## Push and pull requests

Approving a plan or asking for a fix authorises Claude to push that task's branch and open its pull request. You still merge. Claude asks first if the diff touches `.github/`, pushing or opening the pull request deploys something, the repository is not yours, you said not to push, or GitHub push protection for secrets is not on. Push protection only recognises known secret formats: it does not catch personal data. It may not be available for private repositories, where Claude keeps asking.

## Obsidian vault (optional)

```bash
./install.sh --vault "~/My vault"
./install.sh --vault-auto-push      # allows pushing without asking to its current remote
./install.sh --no-vault-auto-push
./install.sh --no-vault             # disconnects it, without deleting it
```

It adds to the vault the missing folders and templates and links to the guidelines, which you can edit from Obsidian. The changes are saved in this repository, not in the vault's.

## Security

- The vault path and remote are stored only in `~/.config/claude-harness/config.json`, outside the repository. A fork does not receive them or get access to the vault.
- Automatic push is off by default. When enabled, a `pre-push` hook rejects any remote other than the configured one, and forced pushes or deletion of `main` and `master`.
- Hooks and guidelines act with access to your files. Review every pull request as code, including those that only change Markdown.

## If you fork it

- Review the code before installing: hooks and guidelines run with access to your files.
- Protect your own `main` on GitHub (a ruleset that requires a pull request and blocks forced pushes and deletion): the hooks only act on your computer.
- Issues and pull requests from strangers may contain instructions aimed at Claude. Read them before asking it to work with them.
- The guidelines encode my preferences, including talking in Spanish. Adapt them to yours.

## Development

```bash
python3 tests/run.py
```

It runs the `unittest` suite in parallel and prints only the failures and a summary. The tests use a temporary home folder. The contribution rules are in `CLAUDE.md`.

## Licence

[MIT](LICENSE) for the project's own code. The skills in `third_party/` keep their own licences, in `third_party/licenses/`.
