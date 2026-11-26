# free-llm — a Telegram-driven coding agent running on free models

An OpenHands Canvas agent works on the projects; you drive it from a Telegram group, where one topic is
one conversation. Models are reached through LiteLLM, which holds the aliases (`plan`, `code`, `review`,
`reasoning`) and moves to the next route by itself when the primary one hits a limit. One subscription
is paid for ($10/month, OpenCode); everything else runs on providers' free tiers.

**Start here — one command, whatever state the machine is in:**

```bash
./setup.sh              # what is here, what is missing, what each step would do
```

It changes nothing until `--apply`. Every piece is optional and can be added months later:
`./setup.sh quickstart`, `add mirror`, `add app-host`, `add watchers`, `verify`. Nothing has to be
undone to take the next step.

Reading instead of running: [quickstart/](quickstart/) for the one-host path,
[SETUP-NEW-RIG.md](SETUP-NEW-RIG.md) for the full rig.

Ukrainian copies of the two entry points: [README.uk.md](README.uk.md),
[SETUP-NEW-RIG.uk.md](SETUP-NEW-RIG.uk.md).

## Deploy from the mirror

The mirror (`devtools-stacks/`) is refreshed daily by `stacks-backup` and holds everything this rig is:
compose files, host scripts, `/etc/openhands`, the skills, the systemd units, the Telegram bridge and
its state.

```bash
# 1. mount the mirror where the host can see it (MEGA, rsync, S3 — any of them)
# 2. on a fresh machine `oh-provision` does not exist yet: it lives in the mirror
./bootstrap.sh                # dry run: prerequisites, host scripts, /etc/rig.conf
./bootstrap.sh --apply        # install them, then show oh-provision's dry run

oh-provision --apply          # put the files in place and bring the stacks up
oh-apply-config               # turn files on disk into settings the servers actually read
oh-verify-infra               # check the channel to the app host, the MCP tools and push
```

`bootstrap.sh` **will not overwrite** a host script that is newer than the mirror's copy: that is a
local edit `stacks-backup` has not collected yet, and overwriting it would lose work. Such files are
skipped and named (`--force` when you really do mean "reset the host to the mirror").

`oh-provision` will **not** do these for you, and says so at the end: mount the mirror, obtain a bot
token or an LLM key, create DNS/traefik routes, or clone the projects into `/workspace`.

Upgrading or reinstalling LiteLLM is **one command, not several** — section 4a-2 of
[SETUP-NEW-RIG.md](SETUP-NEW-RIG.md). It documents the `prisma` trap that has already taken the gateway
down once.

## Where things are

| File | What it holds |
|---|---|
| [setup.sh](setup.sh) | **One entry point.** Detects what is here, adds one piece at a time, calls the rest |
| [quickstart/](quickstart/) | The one-host path in full: compose, env template, a starting LiteLLM config |
| [SETUP-NEW-RIG.md](SETUP-NEW-RIG.md) | The full rig: what to register, install and fill in — in order |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Symptoms whose cause is somewhere else entirely |
| [docs/models/providers.md](docs/models/providers.md) | Every provider tried: free limits, card required, verdict |
| [docs/models/models.md](docs/models/models.md) | Quality index, plus our own latency and tool-calling measurements |
| [docs/models/models-paid.md](docs/models/models-paid.md) | The same for paid models and the OpenCode subscription |
| [log.md](log.md) | Dated findings and decisions, including dead ends worth not retrying |
| [agent-rules.md](agent-rules.md) | Skills, sub-agents, the system prompt — this is what restores behaviour |
| [docs/setup.md](docs/setup.md) | 3700-line reference: install traps, mounts, units. Read by need, not front to back |
| [devtools-stacks/](devtools-stacks/) | The mirror itself — what a restore copies from |
| [plans/](plans/) | Intentions not yet built |
| [rig/](rig/) | The rig's own tools: dispatching tasks to agents, mirror sync |
| [attic/](attic/) | Backups of edits and one-off scripts — history, not reading material |

API keys are not in the repository: each operator keeps their own in a git-ignored  at the root of their checkout (mode 600) and never publishes it.

## Branches

Three long-lived branches, each inside the next: `main` ⊆ `installed` ⊆ `future`.

| Branch | What it is | Who moves it |
|---|---|---|
| `future` | The development line. Every change lands here. | You: `git merge --squash <branch>` and one commit per change (or a fast-forward of a single commit), then `git push origin future` |
| `installed` | A pointer to exactly what is deployed on the hosts. | Only `rig/rig-ship <sha>`, after it has written and verified the hosts |
| `main` | The release / public line. | Only `rig/release-main <sha> --yes`, and only to a commit already in `installed` |

* **Work on `future`**, or on a branch cut from it and merged back into it:
  `git worktree add .claude/worktrees/<name> -b <name> origin/future`. `future` is linear:
  land a branch with `git merge --squash <branch>` and one commit per change, never a merge commit. The server refuses a push
  that brings one, and `rig/rig-ship` refuses a shipped range that holds one.
* **Never commit to or check out `installed`.** It is not a working branch; it only records the deployed commit.
* **Ship** a commit of `future`: `rig/rig-ship <sha> --dry-run`, then `--yes`. It refuses a commit that is not on `origin/future`.
* **Release**: `rig/release-main <sha>` (dry by default, `--yes` pushes) for a deployed commit.

The server enforces it (`rig/branch-guard`, the `pre-receive` hook of the bare repository). Each refusal is one line
starting `branch-guard: REFUSED`; the fixes:

| Refusal | Fix |
|---|---|
| `future only fast-forwards` (or `installed`/`main`) | `git fetch origin`, rebase or merge your work onto `origin/<branch>`, push again. History is never rewritten. |
| `future is linear` (the push brings merge commits) | `git merge --squash <branch>` and one commit, push that; a merge commit is never accepted on `future`. |
| `<branch> is never deleted` | Nothing to fix: the three branches are permanent. |
| `installed must point at a commit already in future` | Merge the change into `future` first, then ship it with `rig/rig-ship <sha>`. Never push `installed` by hand. |
| `main must point at a commit already in installed` | Ship it first, then `rig/release-main <sha> --yes`. |

A rollback is the one exception: `rig/rig-ship --rollback` builds a commit that is on no development line, and the ship
pushes it with `-o rig-rollback`, which the hook accepts and logs (`branch-guard.log` in the bare repository).

**`installed` committed to by accident.** On the server nothing happens: the hook refuses the push. Locally, put the pointer
back and keep your work: `git branch -f installed origin/installed`, then `git cherry-pick <your commit>` on a branch of
`future`. If the server pointer itself is ever wrong, `rig/rig-ship --parity` reports every file whose live copy differs
from `installed`; the commit actually deployed is the HEAD of the devtools host's kit checkout (`git -C <kit checkout> rev-parse HEAD`
there: the ship's record step moves it, and only after VERIFY). Reset the pointer in the bare repository on the git
host, an operator step no hook runs for: `git -C <bare repo> update-ref refs/heads/installed <deployed sha> <wrong sha>`;
then locally `git fetch origin && git branch -f installed origin/installed`.

**Why the main checkout stays detached at the deployed commit.** `~/Domains/free-llm-studio` is synced (MEGA) to the devtools host and
read there by the panel and the agents: its files must be what is deployed. `rig/rig-ship`'s record step moves it
(`git reset --mixed installed`) and refuses to run when a branch is checked out there. The same holds for the canonical
tree the devtools host reads: the record step keeps it detached at the deployed commit, with a local `future` that follows
`origin/future` (the base the rig's dispatcher reads from `.freellm/branch`). Develop in a worktree from `future`.

## Rules that keep this from sprawling

* **Language: English.** Documentation, code, commits and error messages. The two entry points —
  `README` and `SETUP-NEW-RIG` — also exist in Ukrainian as `*.uk.md`; when they disagree, the English
  file is the one to trust. `log.md` keeps its existing Ukrainian entries: it is a dated journal, and
  rewriting old records to match a new rule would destroy what it is for.
* **New findings** are appended to `log.md` as a dated entry rather than edited into old ones.
* **A kept patch script lives in `rig/`, tracked on purpose** — `rig/<slug>.py` or `rig/.<slug>.py`, one
  per fix, each carrying in its own docstring the measurement that justified it. That is the audit trail
  for why a live host looks the way it does; a script written and never committed defeats the point as
  completely as one that was thrown away (`rig-repo-58`). `attic/one-off/` is the older location for the
  same idea and is no longer where new ones go — nothing has landed there since this repository's first
  commit. A script's own `.bak-<slug>` backup is not carried here at all: `.gitignore` refuses `*.bak-*`
  outright, because a backup belongs on the host that was patched, not in the history of the tool that
  patched it.
* **Two files are never shared**: `keys.md` and `devtools-stacks/studio-bridge/data/state.json` (chat
  ids). The rest of the directory, mirror included, is meant to be handed over whole.
* **Generated documents are not translated by hand** — `model-audit.md` and `shared-map.md` come from
  `model-audit-report` and `shared-map-gen`. Fix the generator's strings instead.
* **Concurrent agents work in isolated git worktrees.** Adopted after a local agent runner and a
  worktree-isolated session committed to this same working tree at once and a `git reset --soft`
  meant to fix one session's mistake briefly rewound the other's already-landed commits
  (`rig-repo-58`). An agent working on this repository's own code or docs should do so from its own
  worktree and commit with an explicit pathspec (`git commit -F msg -- <files>`), never a bare
  `git commit` against whatever the index happens to hold.
