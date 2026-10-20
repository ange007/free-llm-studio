# Notes from our own rig

This file is the journal of **one** installation: the owner's. It exists so that `SETUP-NEW-RIG.md` can be a
runbook that applies to any rig. Nothing here is a step; everything here is the "why" behind a step, with
the numbers we measured on our machines. Read it when you want to know what a rule cost, not to install.

Guest ids, addresses and project names below belong to this instance only. A rig gets its own from
`/etc/rig.conf` (see `devtools-stacks/host-scripts/rig.conf.example`).

## Our roles, in one table

| Role | What it is here |
|---|---|
| hypervisor | `serv1`, Proxmox |
| gateway host | LXC 104, hostname `gateway` |
| devtools host | LXC 109, hostname `devtools` (the canvas, the bridge and the panel) |
| local-model host | LXC 110, hostname `llm-local` (since 2026-09-22) |
| app host | VM 105, hostname `docker`, address `192.168.1.247`; LXC 102, 107 and 108 hold other things |

The projects the rig works on are `kontrl` and `vicus` (both registered in ServerKit as `php`), with the
shared library `libs/php-foundation`.

`devtools-stacks/host-scripts/rig.conf` is this rig's own `/etc/rig.conf` (gateway at `192.168.1.162`,
devtools host `192.168.1.232`, app host `192.168.1.247`, projects at `/mnt/mega`, app-host path
`/opt/data/cloud/mega/Domains`). The container ids above are what `rig-update` falls back to when the
`RIG_*_CT` keys are unset. A new rig starts from `devtools-stacks/host-scripts/rig.conf.example` instead.

## Section 2 of the setup doc: the local model

* The local model moved out of the gateway's container on 2026-09-22. The gateway reaches it through its
  old `localhost:11434`, forwarded by `ollama-remote.socket`.
* Ollama and open-webui were removed from the gateway's container on 2026-09-23. A small archive of
  open-webui's data and the old units is in `/root/attic-2026-09-23` there.
* The owner's uncommitted wording of the same paragraph (kept for the record) said Ollama in the gateway's
  container was "stopped but still installed, so going back is one command". The committed text is newer
  and says it was removed; the removal is what happened.

## Section 4a-2: upgrades

* **The migration ledger.** The gateway's Postgres had no `_prisma_migrations` table: the schema was pushed
  through 1.98 and 1.99, and the unit's PATH has no `prisma` CLI, so LiteLLM never migrated on boot there
  ("DATABASE_URL found in environment, but prisma package not found", 61 boots in two days). On a copy of the
  gateway's schema the tool resolved **152 of 157** migrations as applied: the live schema is not a prefix
  of the history, it lacked five migrations from 14-19 August.
* **Local patches.** Our gateway carries two patches to LiteLLM
  (`litellm/proxy/db/prisma_client.py`, `litellm/types/router.py`); their installer is
  `devtools-stacks/litellm/litellm-local-fixes`, put on the hypervisor as
  `/usr/local/lib/rig-update/litellm-local-fixes` by `rig/.rig-update.py`. Both bugs are still in 1.102.1
  and on LiteLLM's main (the Prisma one is BerriAI/litellm#39114 / PR #39117, open; the router one has no
  upstream report yet - the issue text is in
  `docs/TASKS/proposed/rig-model-2026-09-23-two-local-litellm-fixes-block-the-next-upgrade.md`).
* **The manual fallback.** Measured 05.09.2026: upgrading piecemeal took the gateway down for 12 minutes
  and killed two working agents. Both conversations went to `error` and needed
  `POST /conversations/<id>/run`; the work on disk survived.
* `rig-update-status.timer` runs daily at 09:10 here.
* `rig-update os` on the devtools host: it has a bind mount (`mp0: /mnt/pve/mega-domains,mp=/mnt/mega`).
  Measured 2026-09-24, `rig-update os 109` refused outright: pct/qm cannot take a named snapshot of a guest
  with any bind mount. `os` falls back to a vzdump; a bind mount's contents are never in the archive
  (proven on a throwaway of the same shape, 2026-09-26).

## Sections 4a-3 and 4a-4: the rebuild drills

Both were run on 2026-10-05; the records are `docs/research/2026-10-05-rebuild-drill-gateway.md` and
`docs/research/2026-10-05-rebuild-drill-devtools.md`.

* Gateway drill: a new Debian 13 LXC (2 cores, 3 GB, 10 GB disk) became a gateway with the same 125 model
  groups and the same `model-plan --check` output as the live one. The live gateway uses 20 GB of disk,
  mostly caches. The first attempt got LiteLLM 1.104.0 where the live gateway ran 1.99.0, which is why the
  installer takes `LITELLM_VERSION`.
* Devtools drill: a new Debian 13 container (16 GB disk, 6 GB RAM) became a devtools host whose panel,
  canvas and bridge matched the live one. The live host holds 52 GB of images, room records and logs.
* The bridge log line that shows a binding released after a rebuild is `зникла: <room> немає`.
* Not restored by the gateway rebuild, needed for a full copy: `ollama-remote.socket` (the forward to the
  local model), the `litellm-snapshot` and `model-bench-refresh` units and the `50-notify-on-failure.conf`
  drop-ins (made by rig patch scripts, not in the install), and `/etc/rig.conf`.
* Not restored by the devtools rebuild, needed for a full copy: the `container-limits`, `conv-retire`,
  `goal-watch`, `mcp-health`, `oh-context-meter`, `oh-skills-sync`, `project-map`, `project-notes`,
  `rig-mirror-drift`, `rig-overseer`, `state-backup` units and their scripts, the `rig-onfailure.conf`
  drop-ins and `rig-notify@.service` (rig patch scripts), `/etc/docker/daemon.json`,
  `/root/.ssh/authorized_keys`, and the `code-server` and `homarr` stacks: none has a source in the repo.

## Section 4c: model supervision

* Three models vanished from providers in two days (one went paid, two answered 404 and 410).
* The strongest free models here take 2-7 minutes to warm up, which is why a timeout never counts as a
  strike in `model-prune`.
* The canvas critic here is `critic` -> `gemini-3.5-flash-lite`.
* Schedules here: `model-watch` daily 09:20, `model-prune` 10:20, `rig-health` 06:10, `model-daily-cap`
  every 30 min, `model-widen` 03:20, `quota-watch` every few minutes,
  `goal-watch` every 20 min, `conv-retire` every 2 h, `mcp-health` hourly, `canvas-watch` every 15 min,
  `site-watch` every 5 min, `shared-perms-guard` every 5 min, `state-backup` every 6 h.
* `openrouter-watch` was added after the night $5.06 leaked away (above $0.30/day of spend or below $1 remaining
  the paid band was held); it and `opencode-usage` are now `quota-watch`, and the gateway's `quota_gate` holds a
  used-up provider until its window's reset. `paid:` stays the owner's switch.

### The commit at the end of a task

* A run that opened `git status` and saw a hundred and eighty modified files it did not write decided the
  tree was somebody else's and closed zero of nine items.
* Until 2026-09-23 no panel-dispatched room had any `pre_tool_use` hook attached (`hook_config: null` on all
  19 stored rooms; the canvas takes hooks only from the create body, and review-server never sent them), and
  room 16e641ba committed by itself.
* The baseline commit was made 2026-08-19: `vicus c8cf9b1` (193 files) and `kontrl 5a5db6c` (106) -
  sixteen days of agent work that had been lying uncommitted since 4 August. A trap found there: in
  `kontrl`, `git add` refused because of two names differing only in case (`PLAN-COMPREHENSIVE.md` next to
  `PLAN-comprehensive.md`, `core.ignorecase=true`). The older checklist-less draft was moved to
  `docs/archive/`.
* The ordering bug (2026-09-23): the ending asked the branch first and made the commit below that test;
  four trees with work, zero commits, no question to the owner.
* Terminal sudo: until 2026-09-28 the canvas image's uid 10001 had `NOPASSWD: ALL`. The owner's decision was
  to keep sudo but narrow it to package installation
  (`rig-canvas-2026-09-23-the-agent-has-passwordless-sudo-in-the-canvas`).

### Worktrees, reviewer, per-room key

* `rig-host-57` found `BRIDGE_TOKEN` in clear text in a git-tracked, MEGA-synced `compose.yaml`; fixed
  forward to `${BRIDGE_TOKEN}`, no rotation needed for a value both ends of this rig control.
* The independent reviewer: `rig-canvas-23` (no merge button in any panel view, by design);
  `rig-bridge-50` (two fast, empty reviews once read as objections nobody raised; real reviews here have
  never taken under a minute).
* A mismatch between `OH_CONVERSATION_WORKTREE_ROOT` and the app host's view of `.worktrees` reproduced the
  worktree-that-is-not-a-worktree bug early in the migration.

### Watching the agent's conversations

* `goal-watch`: 15 actions from two messages against 54 under a goal. The first version lived in the poller
  and could not see conversations without a topic - one sat idle for three hours with three open items. A
  watcher and a broken conversation once spun each other: 57 crashes and zero actions.
* `canvas-watch`: while three agents take a step the conversation-list request takes 60+ seconds, and
  between steps 0.04 s. `mcp-health`: empty screenshots turned out to be a server that answered the
  handshake and delivered nothing.

### Two model limits

* Gemini mid-chain: 57 crashes and zero actions in one conversation, 163 in its branch, none on NIM routes.
* Google counts 250k input tokens per minute and a step weighs 96k here: three steps and stop. A 70k
  condenser window produces a 96k request.

### Backups on the hypervisor

* `rig-nightly` is a `pvesh`-created `/cluster/backup` job, nightly 03:30, one guest at a time,
  `--mode snapshot --compress zstd --storage local`, covering guests 104, 109, 110 and 105. Until
  2026-09-23 nothing on the hypervisor was backed up
  (`rig-host-2026-09-23-nothing-on-the-hypervisor-is-backed-up`).
* Retention is `keep-last=1`: against `local`'s 93.9 GiB, `keep-last=2` alone would not leave 25% of the
  disk free. The pre-existing manual backup of the gateway (2026-09-23) lives in
  `/var/lib/vz/dump-preserved/`, outside the storage's managed content.
* `rig-backup-stale-check.timer` runs every 12 h and notifies if any of the four guests has no archive under
  36 h old.
* There is no second copy off this disk: MEGA (mounted on devtools at `/mnt/pve/mega-domains`) measured 97%
  full with about 1.1 GiB free, nowhere near the ~43 GiB per night this set runs, and every other machine
  here is a guest on the same NVMe. Full measurement and proof restore:
  `docs/TASKS/done/rig-host-2026-09-23-nothing-on-the-hypervisor-is-backed-up.md`.

### The state backup (`rig-backup`, section 4a-5)

* Built 2026-10-05, installed by hand, one script per host: `rig/state-backup-hypervisor.py` (the repository host, `/mnt/backup/restic/<host>`, the
  `rest-server` on `:8765`, the weekly job `rig-weekly` for guests 104, 109 and 105), then `-gateway` (104), `-devtools` (109) and `-apphost` (105).
  Enroll each guest from the hypervisor: `rig-backup enroll --host gateway --via "pct exec 104 --"`, `--host devtools --via "pct exec 109 --"`,
  `--host apphost --via "ssh root@192.168.1.247"`. The repositories are `hypervisor`, `gateway`, `devtools`, `apphost`.
* The owner's passphrase is added by the owner, interactively, once: `rig-backup owner-key-command` prints the command.
* The encrypted copy goes to `/mnt/pve/mega-domains/.rig-backup-offsite`. MEGA was 97% full on 2026-09-23 (about 1.1 GiB free): check the free space
  before the first copy; the copy is about 0.5 GB and grows with the git mirrors.
* `rig-nightly` and `home-nightly` are dropped by `rig/state-backup-drop-nightly-vzdump.py`, only after every host's first `rig-backup verify` has passed.

### The weekly container updater

* `update-lxcs-cron.sh` runs Sunday 00:00 and **skips 109, 104 and 110** (`EXCLUDE=109,104,110` in
  `/etc/update-lxcs.conf`). 104 is the gateway: a dist-upgrade restarts its Postgres and the proxy every
  room needs. 110 runs the local model.
* Since 2026-09-23 cron runs a pinned local copy, `/usr/local/sbin/update-lxcs-cron.sh`. Before that it ran
  `curl ... community-scripts/ProxmoxVE/main/... | bash`: whatever that branch held at midnight, as root.
* unattended-upgrades is not installed on those three, so without `rig-update os` they get no OS updates.
* Manual form: `pct exec 109 -- apt-get -o Dpkg::Options::=--force-confold dist-upgrade -y`.

### Sites, permissions, ServerKit

* `kontrl` and `vicus` were down for 28 hours after a package update restarted docker on the app host.
  That is why `site-watch` exists.
* `libs/php-foundation/config/billing.php` was saved through a temporary `0600` file and put both sites into
  a 500; that is why `shared-perms-guard` exists. The old `fix-mega-perms.sh` (cron on devtools) walked
  paths that no longer exist (`/mnt/mega/php-foundation` instead of `/mnt/mega/libs/php-foundation`) and
  handed out `o+rw` instead of `o+r`; it is disabled.
* ServerKit's `start`/`wake` call compose only for `app_type=docker`, and `kontrl` and `vicus` are registered
  as `php`: the API returned 200 having done nothing, and the agent called `start_app` three times with no
  effect. Hence the `up` and `restart` verbs in `sk-run`.
* Without `/etc/shared-perms-guard.conf` the guard uses this rig's project directory.

## Skill hygiene

* Eight plugin skills added 8.7 KB per request until somebody counted. 181 trigger words on one skill.
  `oh-skills-lint` here reports 50 `SKILL.md` checked, 0 problems.
* A rule injected at event 37 of 416 was gone from every summary after event 107, while the same
  conversation touched the files it was scoped to eight more times (`rig-canvas-47`).
* `model-tiering` once opened with "switch the tier yourself" while the defaults said the bridge switches.

## Choosing models, and triggers

* `TIER_HINTS` was 277 word stems in three languages. Measured consequence: `plan` held the weakest agentic
  model on the list (27.3) for ordinary edits, because they were phrased as questions.

## Steering a conversation

* The problem was measured live: 444 reads of 42 files, `Tariff.php` twenty-nine times, zero edits; the
  condensation summary described the task before last, and once came out empty.

## Sections 5 and 6

* 108 tool schemas are 39k tokens on every request, 45 schemas are 14k.
* `rig-inventory` found a second `model-watch` on the gateway host with no timer, and `fix-mega-perms.sh`,
  replaced by `shared-perms-guard`. Edits were going into a file nothing executed.
