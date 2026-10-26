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
| [providers.md](providers.md) | Every provider tried: free limits, card required, verdict |
| [models.md](models.md) | Quality index, plus our own latency and tool-calling measurements |
| [models-paid.md](models-paid.md) | The same for paid models and the OpenCode subscription |
| [log.md](log.md) | Dated findings and decisions, including dead ends worth not retrying |
| [agent-rules.md](agent-rules.md) | Skills, sub-agents, the system prompt — this is what restores behaviour |
| [setup.md](setup.md) | 3700-line reference: install traps, mounts, units. Read by need, not front to back |
| [keys.md](keys.md) | API keys. Mode 600, never published anywhere |
| [devtools-stacks/](devtools-stacks/) | The mirror itself — what a restore copies from |
| [plans/](plans/) | Intentions not yet built |
| [rig/](rig/) | The rig's own tools: dispatching tasks to agents, mirror sync |
| [attic/](attic/) | Backups of edits and one-off scripts — history, not reading material |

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
