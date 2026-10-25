---
id: rig-host-2026-10-05-back-up-what-cannot-be-rebuilt-not-the-whole-guest
project: free-llm-studio
source: owner
severity: important
evidence:
  - "Owner 2026-10-05: 1 or 2 backups of only the important files are enough; do not back up everything. pve/data
    is at 72 to 91% and the backup LV (150 G, 54 G used) sits in the same pool."
  - "Measured 2026-10-05: full vzdump set 52.0 GB (100 9.0, 101 7.2, 104 7.2, 105 13.4, 109 6.0, 110 9.2). State that
    cannot be rebuilt: about 31 MB raw (62 MB with optional items, 1.8 GB with every history item). Postgres litellm:
    595 MB on disk, dump 4.6 MB without LiteLLM_SpendLogs, 51.6 MB with it."
  - "Only .env copies today: /root/env-backups on the same disk (stacks-backup refuses .env), so a lost disk loses
    every key file but what vzdump holds."
  - "Design and measurements: docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md"
acceptance: "(1) rig-backup (devtools-stacks/host-scripts) reads manifests from /etc/rig-backup.d/*.toml in the schema of
  the research doc, with no host name, guest id, project or table name in its code; unit tests cover include and
  exclude, secret class, history class, dumps (postgres, sqlite, command) and refusal of a key file, staging directory
  or repository under a synced mount. (2) Manifests ship with each component (hypervisor, gateway, bridge, panel,
  canvas, notify, ollama, app-host); `rig-backup --dry-run` on each host prints a size within 10% of the research doc's
  section 1. (3) restic repository on serv1 /mnt/backup/restic, reached by guests through an append-only rest-server;
  encrypted with an owner passphrase that is on no host, plus one revocable key slot per host in /etc/rig-backup/key
  (0600); grep finds no key, token, password or chat id in the repo, the logs or any MEGA path. (4) Nightly state run
  (before 03:30), weekly history run, hypervisor-side `forget --keep-last 2 --prune` and `restic check`; the first
  nightly's size and elapsed time per host are written in the task file next to the estimates. (5) Databases are
  consistent: postgres by dump, sqlite by the backup API, never a live file copy. (6) Monthly `rig-backup verify`
  restores the latest snapshot to scratch, checks files, loads every dump into a scratch database and compares row
  counts, runs the undeclared-state guard, writes last-verify.json. (7) A failed nightly, a failed verify and a
  missing verify record after 40 days each call rig-notify with --severity critical (the path merged on origin/main
  by the parallel agent; names re-read first); proven by a deliberately broken manifest. (8) One full drill: gateway
  and bridge rebuilt from nothing on a scratch container (pool under 80%), restored from restic, services pass the
  `check` commands; elapsed times recorded. (9) The owner picks the vzdump option (A drop, B weekly all six, B2 weekly
  104/105/109; research doc section 4), the chosen change is applied together with rig-backup-stale-check's age limit
  (192 h for a weekly job), fstrim is run, and the pool percentage before and after is recorded; no archive is
  deleted before the drill in (8) passed and the owner says so. (10) SETUP-NEW-RIG.md and SETUP-NEW-RIG.uk.md gain a
  short Backups step: which manifest to edit, where the key lives, how to restore."
generated_by: owner request, design by research agent
proposed_on: 2026-10-05
priority: P2
estimate_h: 3
triage: "narrowed to acceptance 8-9: restic rebuild drill not repeated; rig-nightly still vzdumps 110,104,109,105 next to rig-weekly; pool at 69.8% (2026-10-13)"
---

# Back up what cannot be rebuilt, not the whole guest

The nightly vzdump jobs write 52 GB of operating systems, images, caches and model files to a disk that shares its
pool with the guests. The state that cannot be recreated is about 31 MB. The research document measures it per
guest, compares restic, borg, PBS file-level and vzdump, recommends restic with per-component manifests, defines
the restore drill and the monthly automatic check, and lists the ten implementation steps with a rollback each.

Notes for whoever implements it:

- The tool must stay universal: this rig's hosts are one instance. Everything specific goes in manifests that
  the component's own install drops in `/etc/rig-backup.d/`. User data (kontrl, vicus) is an optional `user-*.toml`
  the owner adds, never shipped.
- HA and runtipi (100 and 101) are not rig components and keep their own plan.
- Related: `rig-host-2026-10-03-backups-share-the-thin-pool-with-every-guest` owns the off-pool target; this task
  only needs `RESTIC_REPOSITORY` to change when it arrives.
- Open measurements are listed at the end of the research document.

## Gateway manifest: corrections from the rebuild drill (2026-10-05)

The gateway was rebuilt on a scratch container from `SETUP-NEW-RIG.md` section 4a-3, `install.sh --rebuild` and
restored state only (`docs/research/2026-10-05-rebuild-drill-gateway.md`). It matched the live gateway
(125 model groups, identical `model-plan --check`, 22 virtual keys, a free completion answered). What the drill needed
that the first inventory did not list, now added to the gateway manifest in the research document:

- the LiteLLM release (`uv-receipt.toml`: 1.99.0), because `install.sh` installed 1.104.0 on its own and the dump
  belongs to 1.99.0; the two local fixes come back from `litellm-local-fixes` (in the repo, not state);
- the sign-in tokens (`/root/.config/litellm`, `/var/lib/litellm-signin`): four lanes in `config.yaml` use them;
- `opencode-session`, `provider-request.pub`, and the learned state in `/var/lib/litellm`, `/var/lib/model-*`;
- the Postgres role: needs no dump, `install.sh` recreates it with the password in `.env`'s `DATABASE_URL`, so
  the `.env` must be restored before `install.sh --rebuild`;
- restore order for the gateway's `[restore]` block: `.env` and `/etc/litellm`, install, local fixes, other state,
  `dropdb`/`createdb -O litellm`, load the dump, start. The manifest's `check` must be `/health/liveliness` plus a
  `/v1/models` count, not only readiness.
Acceptance (8) is met for the gateway as a hand-run drill; it still has to be repeated with restic as the source.

## Devtools (109) manifests: corrections from the rebuild drill (2026-10-05)

The devtools host was rebuilt on a scratch container from `SETUP-NEW-RIG.md` section 4a-4, `bootstrap.sh`,
`oh-provision --apply --force` and the declared state only (`docs/research/2026-10-05-rebuild-drill-devtools.md`).
Panel, canvas and bridge came up; rigcore matched the live one file for file (76 files, empty diff). The
research document's section 3 now has the `panel`, `bridge`, `canvas` and `devtools-sqlite` manifests; what the
drill added to the first inventory:

- `/etc/ssl/review-panel/` (`panel.key`, secret class): without it the panel has no operator port;
- `/root/keys.md`, `/root/.bridge-hook-token` (restore 0600), `serverkit-mcp/id_sk`;
- the three SQLite files as dumps (`automations.db`, ntfy `user.db`, homarr), not paths;
- `/etc/docker/daemon.json`, `/root/.ssh/authorized_keys`;
- `secrets.json` and `agent-canvas/.env` in one component, one snapshot;
- `state.json` binds topics to rooms that are history class: restored alone it releases every binding on the first
  poll. The owner's rule (rooms survive, or bindings are cleared) is still to be chosen;
- the repo carries a stale `oh-telegram/data/state.json`; `oh-provision` now never overwrites a host's own.

Not state and not in the repo, so a rebuild lacks them: 11 units and 10 scripts listed in the research document
(`container-limits`, `goal-watch`, `mcp-health`, `oh-context-meter`, `project-map`, `project-notes`,
`rig-mirror-drift`, `rig-overseer`, `state-backup`, `conv-retire`, `oh-skills-sync`), the `rig-onfailure.conf`
drop-ins on 18 units, and the `code-server` and `homarr` compose files. Acceptance (8) is met for the devtools host
as a hand-run drill; it still has to be repeated with restic as the source.

## Implementation, 2026-10-05 (built and tested, NOT installed on any host)

Branch `state-backup`. The owner's decisions override the research document where they differ: only state that changes (no history class, no
shadow-git, no spend log rows), live canvas rooms only and without `bash_events`, B2 for vzdump, keys never on MEGA in clear, the owner passphrase never on a host.

- Tool: `devtools-stacks/host-scripts/rig-backup` (one file, Python 3.11+, restic underneath). Manifests: `devtools-stacks/rig-backup.d/`
  (`hypervisor`, `gateway`, `panel`, `canvas`, `canvas-rooms`, `bridge`, `stacks`, `notify`, `app-host`; `user-kontrl.toml.example` is disabled). Units:
  `rig-backup{,-verify,-store}.{service,timer}`, `rig-rest-server.service`, `rig-backup-offsite-watch.{service,timer}` (the sync host). The stale check keeps its nightly limit until the drop step writes `--vmids <rig-weekly guests> --max-age-hours 192` as a drop-in.
- Installers, one per host, idempotent, `--apply` to write, `--rollback`: `rig/state-backup-{hypervisor,gateway,devtools,apphost}.py` (assembled by
  `rig/state-backup/build.sh`). The final step that drops `rig-nightly` only (`home-nightly`, HA and runtipi, stays): `rig/state-backup-drop-nightly-vzdump.py` (guarded, not run).
- Review's changes applied: one repository per host on `rest-server --private-repos --append-only --htpasswd-file` (0.14.0, SHA-256 pinned), the owner's passphrase as a
  second key slot (added by the owner, interactively), a nightly ciphertext copy to a MEGA-synced folder, synced destinations found by a parent-directory marker walk plus
  configured roots plus mount type, whole directories minus exclusions, `forget --group-by host,tags --keep-daily 2` behind a guard that compares the newest snapshot
  with the LARGEST kept one, the gateway restore order (recorded release, local patches, role, dump), a monthly restore check, critical notices.
- Measured on the live hosts (read-only dry runs): raw 3.8 MB hypervisor, 5.4 MB gateway files + 7.4 MB database dump, 2.6 + 55.5 + 1.5 + 0.5 MB on 109 (55 MB of it the
  live rooms) + 7.3 MB of sqlite dumps, 422 MB on the app host (403 MB of it `/srv/git`). About 0.5 GB raw, about 0.45 GB stored, against 52 GB.
  The research estimate (20 to 40 MB) left out the git mirrors and the live rooms.
- Old copies, keep or retire (not changed here; retire each in the install that replaces it): `state-backup` (109) retire once the `bridge` component has passed a restore
  check; `env-backup` retire with it (its `/root/env-backups` copies are world-readable); the state part of `stacks-backup` retire; `litellm-config-backup` and
  `/etc/litellm/.git` (10-minute snapshots) KEEP: they answer "I broke a file", restic does not.
- Not done, by design: install, vzdump job changes, deleting any archive, the owner's passphrase.

## Pre-install review fixes (2026-10-05, branch state-backup-fixes)

Review: `docs/research/2026-10-05-state-backup-preinstall-review.md` (GO with fixes). All seven MUST items and the five SHOULD items asked for are done.

- Off-site copy: its own MEGA sync on 105 (`/opt/data/cloud/mega/Domains/.rig-backup-offsite` to `/rig-backup-offsite`, created by `rig/state-backup-apphost.py` after its `.megaignore`), an hourly `rig-backup offsite-watch` on 105 that writes the upload proof into the folder, and `offsite` / `check` on serv1 that read it (skip with a critical notice when space is under twice the copy, or the copy is over `offsite_budget_bytes`).
- rest-server `--max-size` is ONE quota for the whole store in 0.14.0 (read from its source), not per repository: set to 10 GiB for the whole store.
- Decision for guest 110 (read-only check on 2026-10-05): `rebuildable`. It holds ollama's models (6.3 GB, re-pulled), two systemd drop-ins that `install-local-model.sh` writes, and ollama's own `id_ed25519` key pair, which nothing in this rig uses (no `ollama signin` or push anywhere in the repo). The operator records it with `python3 rig/state-backup-drop-nightly-vzdump.py --record-decision 110 --decision rebuildable --reason "..."`; the drop step refuses without it.

## Triage note (2026-10-13)

Scope narrowed by the verifier (2026-10-13): rig-backup is installed and runs nightly on hypervisor, gateway and apphost; snapshots exist, offsite-watch runs on apphost, SETUP-NEW-RIG.md section 4a-5 is written. Still open: (8) repeat the rebuild drill with restic as the source; (9) the vzdump change - `rig-nightly` still dumps 110,104,109,105 every night next to the new `rig-weekly`, the drop step (guarded, not run) was never run, the 192 h stale-check limit is not set, and the thin pool is at 69.8% (the 52 GB this task exists to remove).
