# Backups of what cannot be rebuilt

Date: 2026-10-05. Read-only design; nothing on any host was changed. Every size below was read with `du`, `lvs`,
`df`, `pg_dump | wc -c` or `ls` on the live hosts on 2026-10-05, unless it says "estimate".

## Decision this answers

Owner, 2026-10-05: "1 or 2 backups of only the important files, within the changes, are enough. We probably should
not back up everything." Constraint added by the operator: the rig is a product other people install, so the backup
must be universal: each component declares its own state in a manifest, and the backup tool never names our hosts,
guest ids or projects.

## Summary

| | Size |
|---|---|
| Full vzdump set on disk now (6 archives, 100/101/104/105/109/110) | 52.0 GB (`/mnt/backup` 51G) |
| Rig state that cannot be rebuilt (state + secrets), raw | about 31 MB |
| Same, plus the optional items the owner may switch on (homarr, user DB dumps) | about 62 MB |
| Same, plus every "history" item (conversations, trajectories, spend log, salvage tarballs) | about 1.8 GB |
| Stored after dedup and compression, 2 snapshots, core only | 20 to 40 MB (estimate) |

The core is about 0.06% of the full set. Even with all history it is about 3.5%.

Recommendation: restic, one agent per host reading manifests, a repository on the hypervisor behind an append-only
`rest-server`, a key the owner holds. Keep a weekly vzdump of the three guests that are slow to rebuild (see
section 4), or drop vzdump after the first verified restore (owner chooses).

Measured state of the pool today: `pve/data` is at 72.4% of 337.9 GB (the task text says 86 to 91%; that was before
the 2026-10-04 cleanups, re-measure before acting). The `backup` thin LV is 150 GB and 36% used (about 54 GB) inside
that pool. Dropping the dumps and running `fstrim /mnt/backup` returns about 51 GB, 15 points of the pool.

## 1. Inventory

Sizes are raw bytes on disk. "Rebuilt from" says where the copy lives if the guest is lost.

### Hypervisor serv1 (Proxmox 9.1, Debian 13)

Cannot be rebuilt:

| Item | Size | Note |
|---|---|---|
| `/var/lib/pve-cluster/config.db` (guest configs, `jobs.cfg`, `storage.cfg`, users, ACLs) | 4.1 MB | restore by copying the text files out of `/etc/pve` |
| `/etc/fstab`, `/etc/network/interfaces`, `/etc/rig.conf`, `/etc/rig-notify.conf`, `/etc/systemd/system/rig-*` overrides | under 0.5 MB | host-local |
| `/var/lib/rig*` (notify feed, guard state) | under 1 MB | small, regenerates, low value |
| `/root/.config`, the NFS/MEGA mount definition | 0.3 MB | |

Can be rebuilt: the OS, packages, `/usr/local/bin/rig-*` (20 MB, deployed from the repo), `/root/go`, `/root/proxmox-service-discovery`, `/root/mega-domains-local-2026-08-26` (223 MB, a stale copy of MEGA).

### LXC 104 gateway (LiteLLM and local postgres), disk 20 GB used

Cannot be rebuilt:

| Item | Size | Note |
|---|---|---|
| `/etc/litellm` state files: `model-catalog.json`, `bench-big.json`, `quality-index.json`, `model-limits.json`, `providers.yaml`, `providers-registry.json`, `providers-state.json`, `usage.json`, `health.json`, `guard.json`, `probe*.json`, `reliability.json`, `tokens.json`, `quota-replan.json`, `copilot-quota.json`, `*-credits.json`, `opencode-usage*`, `ratings/`, `config.yaml` | 7.2 MB (measured over that list) | the learned limits, verdicts and ratings are weeks of probing, which is the cost of redoing them |
| Secrets: `/etc/litellm/.env`, `provider-request.key`, `room-keys.token`, `rig-api-token`, `/etc/default/*` | under 20 KB | encrypted, never plain on a synced path |
| Added by the 2026-10-05 rebuild drill: sign-in tokens `/root/.config/litellm/{chatgpt,github_copilot}` and `/var/lib/litellm-signin`; `/etc/litellm/opencode-session`, `provider-request.pub`; learned state in `/var/lib/litellm`, `/var/lib/model-*`, `litellm-unpin`, `litellm-reload`, `provider-requests`; the LiteLLM release (`/root/.local/share/uv/tools/litellm/uv-receipt.toml`, 1.99.0 on 104) | about 0.2 MB | the sign-ins and the version are the ones a rebuild cannot do without: see the drill report. The Postgres role `litellm` needs no dump: it is recreated from the password in `.env`'s `DATABASE_URL` |
| Postgres `litellm` (595 MB on disk) | dump without the spend log: 4.6 MB; without spend log, tool index and health table: 1.7 MB; full dump `-Fc`: 51.6 MB | virtual keys, teams, budgets and daily spend tables are in the small part |
| `/var/lib/rig*`, `/etc/rig*.conf` | under 1 MB | |

Postgres spend log decision: `LiteLLM_SpendLogs` is 534 MB of the 595 MB database, 145,919 rows from 2026-08-03 to
2026-10-04. It is accounting history, and the day, user and team aggregates (`LiteLLM_Daily*Spend`) are in the
small dump. Not worth a nightly. Put it in the weekly "history" class (47 MB compressed dump, two snapshots about
94 MB), or leave it out. The owner decides; the default manifest ships it as `class = "history"`, off.

Already protected on the same disk only: `/etc/litellm/.git`, a snapshot commit every 10 minutes (pack 50 MB), and
`/var/backups/rig-update` (16 MB, a pre-update dump). They are good for "I broke a file", useless for a lost disk.
Keep them.

Can be rebuilt: OS, `/root/.local` litellm install (240 MB), `/root/.cache` (14 GB: uv 12 GB, huggingface 0.9 GB, prisma 0.6 GB), `/opt/free-llm-ratings` (153 MB, a Python venv), `/etc/litellm/cache` (7.8 MB), every `*.bak*` and `__pycache__`, the code in `/etc/litellm/*.py` (in the repo), `/root/litellm-before-1.99.sql` (127 MB, an old dump the owner can delete).

### LXC 109 devtools (bridge, canvas, panel, rig state), disk 52 GB used

Cannot be rebuilt:

| Item | Size | Note |
|---|---|---|
| `/var/lib/review-server` (actions log, model-outcomes, notices, plans, panel-token, rig-api-token) | 2.4 MB | the panel's own record |
| `/var/lib/rig-autodispatch`, `rig-notify`, `rig-overseer`, `rig-stale-holds`, `rig`, `canvas-watch`, `model-watch`, `sk-worktree-rooms`, `stack-update` | 0.9 MB together | `/var/lib/rig` holds `settings.json`, the owner's panel settings |
| Bridge data `/opt/stacks/oh-telegram/data`: `state.json` (topic to conversation bindings, pairing), `notices-bridge.jsonl`, `held-notices.json`, `project-*.json`, `panel-settings.json`, `reviews/`, `tools/`, `keys/` | about 4.8 MB | `state.json` "is rebuilt by hand when lost" per `state-backup` |
| Canvas config `/root/.openhands-canvas`: `settings.json`, `secrets.json`, `agent-profiles`, `agents`, `profiles`, `automation`, `hooks`, `hooks-state`, `memory`, `provider-connections`, `workspaces.json`, `outbox` | about 5.3 MB | goal records and conversation links are in `agent-canvas/conversations` (history class) |
| `.env` of 5 stacks (`oh-telegram`, `agent-canvas`, `conversation-mcp`, `serverkit-mcp`, `snippet-mcp`) | 3 KB | `stacks-backup` refuses them, so MEGA has none; only `/root/env-backups` (17 MB, same disk) and vzdump hold them |
| `ntfy/etc`, `proxy/certs`, `proxy/dynamic.yml`, `/etc/rig*.conf` | 0.2 MB | |
| **Added by the rebuild drill of 2026-10-05** (`docs/research/2026-10-05-rebuild-drill-devtools.md`): `/etc/ssl/review-panel/` (`panel.key` 0600, `panel.crt`, `homelab-ca.crt`) | 6 KB | without them the panel serves no operator port 8100 and `/settings` is a full page on 8099, not the hand-over stub. Secret class |
| `/root/keys.md`, `/root/.bridge-hook-token` (0644, must be 0600), `/opt/stacks/serverkit-mcp/id_sk` | 5 KB | restored by the drill with modes 0600. Secret class |
| `/root/.openhands-canvas/settings.json` | 153 KB | already listed; the drill proved it is needed (the active agent profile comes from it). `secrets.json` must come from the same snapshot as `agent-canvas/.env` |
| the three live SQLite files (`automation/automations.db`, ntfy `user.db`, homarr `db.sqlite`) | 11 + 8 + 41 tables | restored as `iterdump` into a new file, `integrity_check` ok on all three. Dumps, never paths |
| `/etc/docker/daemon.json`, `/root/.ssh/authorized_keys` | 1 KB | on 109 and in no repo: add as state |
| `/etc/systemd/system/*.service.d/rig-onfailure.conf` (18 units), `rig-notify@.service` | 2 KB | made by `rig/.a-failed-unit-on-devtools-tells-nobody.py`, in no repo and no state list. Not restored by `oh-provision` |
| units and scripts with no repo source: `container-limits`, `conv-retire`, `goal-watch`, `mcp-health`, `oh-context-meter`, `oh-skills-sync`, `project-map`, `project-notes`, `rig-mirror-drift`, `rig-overseer`, `state-backup` (units) and `bridge-apply`, `container-limits`, `kit-export`, `oh-context-meter`, `pilot-room-flag`, `plan-coverage`, `project-notes-publish`, `rig-mirror-drift`, `state-backup`, `task-forge` (`/usr/local/bin`) | 0.2 MB | the drill's inventory GAP list; either put them in the repo or declare them as state. The compose files of `code-server` and `homarr` likewise |
| `devtools-stacks/oh-telegram/data/state.json` in the **repo** is a stale copy (165 KB against 916 KB live) | | the repo is not a backup of it; `oh-provision` no longer overwrites a host's own `state.json` |

History class (valuable, large, not rebuildable, owner switches on):

| Item | Size |
|---|---|
| `agent-canvas/conversations` (155 room records) | 674 MB |
| bridge `trajectories` 104 MB, `run-snapshots` 29 MB, `backups` 8.5 MB | 142 MB |
| `/root/salvage-*.tgz` (147 tarballs of unmerged room work) | 861 MB, incompressible |

Optional: `homarr/appdata` 27 MB (dashboard layout).

Can be rebuilt: OS, docker images (13 GB `/var/lib/docker`, 27 GB `/var/lib/containerd`, both can be re-pulled), `agent-canvas/bash_events` (14 GB, 1.76 million event files, a log), `/root/.cache` 1.3 GB, `/var/lib/rig-slots` (4.0 GB test slots) and `rig-cache` (480 MB), `code-server/data` 323 MB, `oh-telegram/data` caches, `/root/shadow-git` (864 MB, a derived copy of the MEGA trees), `/usr/local/bin` 165 MB and `/usr/local/lib/free-llm` 18 MB (deployed from the repo), `/etc/systemd/system` 0.5 MB (repo), `/root/.openhands.retired-2026-08-23` (242 MB, retired, delete), every `*.bak-*`.

### VM 105 app host, disk 41 GB used

Rig part:

| Item | Size | Note |
|---|---|---|
| `/opt/stacks/*/` compose, `.env`, `traefik/dynamic.yml`, `traefik/certs` | about 0.4 MB (excluding `serverkit`, `lampac`) | `.env` is secret |
| `/srv/git/*.git` mirrors | 423 MB (free-rig 147, vicus 169, kontrl 94, pie-js 6, free-llm 3, php-foundation 1.6) | see below |

Git mirrors: they are a push target for the rig. The working source is MEGA (`/mnt/pve/mega-domains`, each repo's
`origin` is `/srv/git/free-rig.git`). They are derived, with one exception: the mirror holds branches that exist
nowhere else if a room pushed and was then deleted. `vicus.git` has 104 refs (88 `task/*`, 13 `openhands/*`)
against 282 refs in the MEGA repo; `free-rig.git` has 6. Measure per mirror with a `git for-each-ref` diff, and
back up only `refs` not reachable from the MEGA repo, as a `git bundle`. Not worth the whole 423 MB. Declared as a
`kind = "command"` dump in the manifest of whichever component owns the mirrors, default off.

User data on 105 (outside the rig, optional "user data" entries the owner adds):

| Item | Size | Note |
|---|---|---|
| `kontrl-db-1` postgres volume | 397 MB on disk, dump 2.9 MB | measured `pg_dump -Fc` through `docker exec` |
| `vicus-db-1` postgres volume | 137 MB on disk, dump 0.2 MB | |
| `postgresql` (shared, `postgres:16-alpine`) | 39 MB | |
| `/opt/stacks/serverkit/data/serverkit.db` | 1.1 GB sqlite | not measured further; owner decides if it is state |

Can be rebuilt: OS, the images, `nodedeps_*` and `*_playwright_browsers` volumes (2.5 GB), `rig-cache` 300 MB, `rig-slots` 310 MB, the project sources (git or MEGA), `lampac` 20 MB, `/root/snapshots`.

### LXC 110 llm-local (Ollama), disk 13 GB used

Cannot be rebuilt: `/usr/share/ollama/.ollama/id_ed25519` (the node identity, 4 KB, only matters if it is
registered somewhere), the systemd drop-in `ollama.service.d` (12 KB), `/root` 84 KB. Total about 0.1 MB.
Can be rebuilt: the models, 6.3 GB, by `ollama pull`; the list is saved by a `command` dump (`ollama list`).

### VM 100 hass and LXC 101 runtipi: the owner's separate concern

These are not rig components. They stay on their own job. For the record:

- HA `/mnt/data/supervisor/homeassistant` 501 MB, of which the recorder database is 348 MB and `.storage` 6.4 MB.
  HA's own backups sit in `/mnt/data/supervisor/backup` (1.0 GB), on the same disk.
- runtipi `/opt/runtipi`: `app-data` 216 MB (emulatorjs), `data` 51 MB, `user-config` 56 KB, `repos` 81 MB (re-cloned).
- vzdump of these: 100 is 9.0 GB, 101 is 7.2 GB. If `home-nightly` is dropped, HA needs its own backup
  (the HA app's backup to a path off the pool, or a restic entry run by the owner with a manifest as below).

## 2. Tool choice

Constraints from the owner: deduplicated incremental snapshots, 2 kept, encrypted with a key the owner holds, key
never in clear on MEGA, `/mnt/backup` now and an off-pool target later. Constraints from the rig: the host that
runs it has 12 cores and 31 GB of which 24 GB is used, so memory matters; the guests are four LXC and one VM.

| | restic 0.18 | borg 1.4 | PBS file-level | vzdump |
|---|---|---|---|---|
| Packaged on serv1 (Debian 13) | yes, `apt install restic` | yes | client 4.2.1 already installed; needs a PBS server, which is another daemon and datastore | built in |
| Dedup, incremental | content-defined chunks, per file | same | same (pxar chunks) | none |
| Encryption | mandatory, AES-256, several key slots (`restic key add/remove`) | optional (repokey/keyfile) | client-side AES-256-GCM key file | none (zstd only) |
| Dump from stdin | `--stdin` | `--stdin-name` | no | no |
| Retention `keep-last 2` | `forget --keep-last 2 --prune` | `prune --keep-last 2` | prune job | `prune-backups keep-last=2` |
| Include list | `--files-from` | patterns | excludes only (no include list) | `exclude-path` only |
| Remote targets later | local path, sftp, rest-server, S3, B2, rclone | ssh only (borg on the far side) | PBS only | PVE storage |
| Append-only protection | `rest-server --append-only` | `borg serve --append-only` | permission-based | no |
| Runs inside a guest | static Go binary, trivial | needs python deps, or a binary | the client works | n/a (host only) |
| Cost of use | one binary | one binary, ssh server for remote | a second product to run, patch and back up | none |

Recommendation: restic. It is the only one that gives mandatory encryption with revocable key slots, a stdin
path for database dumps, an include list, and a target that can move from a directory to S3 or SFTP by changing
one URL, with no daemon on the far side. Borg is equally good at dedup but is ssh-only for remote targets and has
optional encryption. PBS is the best product for whole guests and is the right tool if the owner ever wants the
guests themselves deduplicated; it cannot take an include list, so it does not fit "only the important files",
and it is another system to keep alive. Plain vzdump is the baseline: no dedup, 52 GB per set.

### Where it runs

An agent per host, not a pull from the hypervisor. Reasons: VM 105 cannot be mounted from the hypervisor, `pct
exec` cannot give restic a file tree (a stdin tar loses per-file dedup and per-file restore), and the manifests
must live with the component that owns the state. So the same `rig-backup` script is installed on every rig host,
reads its manifests, stages the dumps, and calls `restic backup`.

Repository: on the hypervisor, `/mnt/backup/restic` today. Guests reach it through `restic-rest-server --append-only
--path /mnt/backup/restic` listening on the internal bridge only (the binary is not in Debian: it comes from the
upstream release, checksum pinned in the install step). Append-only means a compromised room or a mistaken
`rm -rf` on a guest cannot delete history; retention (`forget --prune`) and `restic check` run on the hypervisor
against the local path. If the owner does not want the extra daemon, the fallback is the `sftp:` backend to
serv1 with a dedicated user; it works the same but the guest can delete snapshots. When an off-pool target
arrives, only `RESTIC_REPOSITORY` and the hypervisor's copy job change (`restic copy` to the second repository).

### Key handling

- The repository is created with an owner passphrase that the owner types once and keeps in a password manager
  and on paper. It is never written to any host.
- `rig-backup init` runs `restic key add` per host with a random 32-byte key, saved as `/etc/rig-backup/key`,
  mode 0600, on that host only. A lost or leaked host is revoked with `restic key remove`.
- The tool refuses to run when its key file, staging directory or repository path is under `PROJECTS_ROOT` or on
  an `nfs`, `fuse` or `9p` mount (it checks `findmnt -T`), which covers MEGA. Nothing the manifests mark as a
  secret is ever written outside the repository and the root-only staging directory.
- The key file is not in any manifest: it cannot be in the repository it opens, and the owner passphrase
  restores everything.
- Limit to know: on a rig where rooms run with root in the guest, the host key is readable by them. Append-only
  repository keeps them from deleting history; it does not keep them from reading it. Same exposure the `.env`
  files already have.

### Consistency of databases

Before the snapshot the agent writes dumps into `/var/lib/rig-backup/staging/<component>/` (0700) and backs that
directory up as ordinary files:

- postgres: `pg_dump` (custom format keeps restore flexible, but compressed output dedups badly, so the manifest
  default is plain format `-Fp`, which restic compresses and dedups well; the 4.6 MB measured is `-Fc`).
- sqlite: the `sqlite3` backup API (`Connection.backup`), never a file copy of a live database.
- JSON and text state files: copied as they are; the rig writers use write-then-rename, and the verify step
  parses every one.
- `command`: any argv that writes to stdout, for the cases above and for `ollama list`.

### Size and runtime (estimates, to be measured in the first run)

- First snapshot, core set: about 31 MB raw, 8 to 15 MB stored. Daily change: `usage.json`, `health.json`,
  `state.json` and the bridge notice feed are rewritten constantly: 1 to 3 MB per day. Two snapshots plus the
  daily delta: 20 to 40 MB.
- With the history class: add 1.7 GB raw (mostly incompressible tarballs and compressed dumps), about 1.9 GB for
  two snapshots.
- Nightly runtime: about 1 to 2 minutes per host (a few thousand files and two small dumps), staggered, under
  10 minutes in total. Weekly history run: 5 to 10 minutes. Monthly verify: about 10 minutes. Not measured, the
  acceptance criteria measure them.
- Memory: restic holds the index in RAM, a few hundred MB for this file count. The hypervisor has 2 GB free and 7
  GB of cache; run the hypervisor-side prune and check at 05:30, after the guests, one process at a time.

## 3. The manifest

One TOML file per component in `/etc/rig-backup.d/<component>.toml`, installed by the component's own install
step next to its units. TOML because Python 3.11+ reads it with no dependency, and it takes comments. The tool
loads every file in that directory; a host with only the gateway has only the gateway manifest.

Schema (version 1):

```
schema      = 1                      # integer, required
component   = "gateway"              # unique name, becomes the restic tag, required
description = "text"                 # shown in reports

[[path]]                             # zero or more
path    = "/etc/litellm"             # absolute, required
include = ["*.json", "*.yaml"]       # globs relative to path; empty = everything under it
exclude = ["*.bak*", "cache/**"]     # globs, always win
class   = "state"                    # state | history | secret   (default state)

[[dump]]                             # zero or more, run before the snapshot
name   = "litellm-db"                # staged as <staging>/<component>/<name>.<ext>
kind   = "postgres"                  # postgres | sqlite | command
class  = "state"
# postgres:  database, user (default postgres), via = "local" | "docker:<container>",
#            format = "plain" | "custom", exclude_table_data = ["LiteLLM_SpendLogs"],
#            only_table = ["..."]   (dump just these tables)
# sqlite:    path
# command:   argv = ["ollama", "list"]    # stdout is the dump; never a shell string

[restore]                            # used by the restore and verify steps
order  = 10                          # rebuild order across components (gateway before bridge)
stop   = ["litellm"]                 # services to stop before restoring
start  = ["litellm"]                 # services to start after
check  = ["systemctl is-active litellm"]   # argv or command, exit 0 = good
```

Rules the tool enforces, in code, for every manifest:

- `class = "secret"` paths and dumps are restored mode 0600, never printed, never copied outside the repository
  and the staging directory, and the tool aborts if a secret path or the staging directory resolves under a synced
  mount.
- `class = "history"` runs in the weekly pass only; `state` and `secret` run nightly.
- A `path` that does not exist is a warning on a component's first run and an error afterwards (a vanished state
  directory is the thing to notice).
- Nothing in the tool's code names a host, a guest id, a project, a table or a path; all of that is in manifests.
- User data is the same format. The owner adds `/etc/rig-backup.d/user-<name>.toml` entries, for example:

One example entry (gateway, ships with the gateway install; user data entries look the same):

```toml
schema = 1
component = "gateway"
description = "LiteLLM proxy: learned limits, provider state, keys, spend aggregates"

[[path]]
path = "/etc/litellm"
include = ["*.json", "*.jsonl", "providers.yaml", "quarantine.yaml", "config.yaml", "ratings/**", "opencode-session", "*.pub"]
exclude = ["*.bak*", "*.proposed", "*.corrupt", "cache/**", "__pycache__/**", ".git/**", "*.py"]

[[path]]
path = "/etc/litellm"
include = [".env", "*.key", "room-keys.token", "rig-api-token"]
class = "secret"

# Added by the rebuild drill of 2026-10-05 (docs/research/2026-10-05-rebuild-drill-gateway.md): without these
# a rebuilt gateway loses the Copilot and ChatGPT sign-ins, the learned refusals and notify state, and does not
# know which LiteLLM release the dump was written by.
[[path]]
path = "/root/.config/litellm"          # chatgpt/ and github_copilot/ sign-in tokens
class = "secret"

[[path]]
path = "/var/lib/litellm-signin"        # the same two sign-ins, the copy the sign-in tool keeps
class = "secret"

[[path]]
path = "/var/lib"
include = ["litellm/**", "model-health/**", "model-prune/**", "model-refusals/**", "model-repair/**",
           "model-watch/**", "litellm-unpin/**", "litellm-reload/**", "provider-requests/**"]
exclude = ["*.bak*"]

[[path]]
path = "/root/.local/share/uv/tools/litellm"   # the installed release: LITELLM_VERSION for install.sh --rebuild
include = ["uv-receipt.toml"]

[[dump]]
name = "litellm-db"
kind = "postgres"
database = "litellm"
via = "local"
format = "plain"
exclude_table_data = ["LiteLLM_SpendLogs"]

[[dump]]
name = "litellm-spend-log"
kind = "postgres"
database = "litellm"
via = "local"
format = "custom"
only_table = ["LiteLLM_SpendLogs"]
class = "history"          # weekly, 47 MB compressed; delete this block to drop it

[restore]
order = 10
stop = ["litellm"]
start = ["litellm"]
check = ["curl -fsS http://127.0.0.1:4000/health/readiness"]
```

Devtools manifests (109), as the rebuild drill of 2026-10-05 restored them (one file per component in
`/etc/rig-backup.d/`; shown together, abbreviated to the paths the drill needed):

```toml
# panel.toml
schema = 1
component = "panel"
[[path]]
path = "/var/lib"
include = ["review-server/**", "rig/**", "rig-autodispatch/**", "rig-notify/**", "rig-overseer/**",
           "rig-stale-holds/**", "canvas-watch/**", "model-watch/**", "sk-worktree-rooms/**", "stack-update/**"]
exclude = ["*.bak*", "rig-slots/**", "rig-cache/**"]
[[path]]
path = "/var/lib/review-server"
include = ["panel-token", "rig-api-token", "room-keys-token"]
class = "secret"
[[path]]
path = "/etc/ssl/review-panel"          # drill: not in the first inventory
include = ["panel.key"]
class = "secret"
[[path]]
path = "/etc"
include = ["rig.conf", "rig-notify.conf", "docker/daemon.json"]
[restore]
order = 20
start = ["review-server"]
check = ["curl -fsS http://127.0.0.1:8099/api/now"]

# bridge.toml
schema = 1
component = "bridge"
[[path]]
path = "/opt/stacks/oh-telegram/data"
include = ["state.json", "notices-bridge.jsonl", "held-notices.json", "project-*.json", "panel-settings.json",
           "reviews/**", "tools/**", "keys/**"]
exclude = ["*.bak*", "state.json.prev", "state.json.broken*"]
[[path]]
path = "/opt/stacks"
include = ["oh-telegram/.env", "serverkit-mcp/.env", "serverkit-mcp/id_sk", "conversation-mcp/.env", "snippet-mcp/.env"]
class = "secret"
[[path]]
path = "/root"
include = ["keys.md", ".bridge-hook-token"]    # drill: the second is 0644 today, restored 0600
class = "secret"
[restore]
order = 30
start = ["docker:oh-telegram"]
check = ["docker exec oh-telegram python3 -c 'import rigcore'"]   # and 0 Traceback in the first 40 s of the log

# canvas.toml: settings, secrets and the key that opens them travel together, from one snapshot
schema = 1
component = "canvas"
[[path]]
path = "/root/.openhands-canvas"
include = ["settings.json", "workspaces.json", "agent-profiles/**", "agents/**", "profiles/**", "memory/**",
           "provider-connections/**", "hooks-state/**", "outbox/**", "inbox/**", "storage/**", "gitconfig"]
exclude = ["*.bak*", "agent-canvas/**", "cache/**", "skills/**", "hooks/**"]
[[path]]
path = "/root/.openhands-canvas"
include = ["secrets.json"]
class = "secret"
[[path]]
path = "/opt/stacks/agent-canvas"
include = [".env"]                       # holds OH_SECRET_KEY, the key secrets.json is encrypted with
class = "secret"
[[dump]]
name = "automations"
kind = "sqlite"
path = "/root/.openhands-canvas/automation/automations.db"
[restore]
order = 25
check = ["curl -fsS http://127.0.0.1:8000/health"]

# devtools-sqlite.toml
schema = 1
component = "devtools-sqlite"
[[dump]]
name = "ntfy-users"
kind = "sqlite"
path = "/opt/stacks/ntfy/etc/user.db"
class = "secret"
[[dump]]
name = "homarr"
kind = "sqlite"
path = "/opt/stacks/homarr/appdata/db/db.sqlite"
```

What the drill left out of these on purpose: `agent-canvas/conversations` (history class; without it a restored
`state.json` releases every room binding on the first poll, `зникла: <id> немає`, which is the second of the two
rules in `docs/research/2026-10-05-backup-design-review.md` and should be chosen by the owner), `bash_events`
(14 GB log), the docker images (the canvas image is pinned by digest and was pulled again without trouble) and
`code-server`, whose compose file exists in no repo.

User data example (a user's own app, added by the owner, never shipped by the rig):

```toml
schema = 1
component = "user-kontrl"
[[dump]]
name = "kontrl-db"
kind = "postgres"
database = "kontrl"
via = "docker:kontrl-db-1"
[restore]
order = 40
```

Registry alternative considered: one central file. Rejected: a component installed on a different host from the
others would have to edit a file that is not on its host, and removing a component would leave dead entries.

Undeclared-state guard (the universal safety net): the monthly verify lists files changed in the last 30 days
under every `path` root and under `/var/lib`, `/etc` and each component's data directories that no manifest
includes and no manifest excludes. It reports them as a warning ("state nobody declared"), which is how a new
component that forgot its manifest is caught.

For this rig the per-component manifests are: `hypervisor`, `gateway`, `bridge`, `panel` (review-server and
autodispatch), `canvas`, `notify` (rig-notify state), `ollama`, `app-host`, plus optional `user-*`.

### SETUP-NEW-RIG.md, new step (text to add when the task is implemented)

> **Backups.** Install `restic`, run `rig-backup init --repo <path-or-url>` on the host that stores the
> repository, and type the owner passphrase when asked; write it down, it is the only way back in if every host is
> lost. Run `rig-backup enroll` on every other rig host: it adds a per-host key to `/etc/rig-backup/key` (root only,
> never on a synced path). Each component's install drops a manifest in `/etc/rig-backup.d/`; edit those, or add
> `user-*.toml`, to change what is kept. To restore: reinstall the host, `rig-backup enroll`, then `rig-backup
> restore --component <name>` in the order the manifests give (gateway, bridge, ...).

This file is not edited by this research branch, so it does not collide with the uncommitted edits to
`SETUP-NEW-RIG.md` in the main checkout; the implementation task makes the edit.

## 4. The vzdump decision (owner chooses)

Measured archives: 100 = 9.0 GB, 101 = 7.2 GB, 104 = 7.2 GB, 105 = 13.4 GB, 109 = 6.0 GB (10-03), 110 = 9.2 GB;
total 52.0 GB. One archive per guest is the current state (keep-last=1).

| Option | Steady space on `/mnt/backup` | Peak during a run | Writes per week | What it buys |
|---|---|---|---|---|
| A. Drop vzdump after the first verified restore, restic only | about 0.04 GB core, up to about 2 GB with history | n/a | a few MB nightly | pool back to about 57% (244 to 193 GB used, after `fstrim`); the backup LV can shrink from 150 GB to 10 GB |
| B. Weekly vzdump keep-last=1 of all six guests, plus restic | 52 GB plus restic | about 65 GB (one extra archive of 13.4 GB while the new one is written before the old is pruned) | 52 GB, once, versus 364 GB now | full-guest restore in minutes instead of a rebuild |
| B2. Weekly vzdump of 104, 105, 109 only, plus restic | 26.6 GB (7.2 + 13.4 + 6.0) plus restic | about 40 GB | 26.6 GB | the same fast restore for the three guests that are slow to rebuild; 110 is a model re-pull, 100/101 are the owner's |

Notes for the choice:

- Option A is only safe after the restore test of section 5 has passed once for every guest; until then keep what
  exists. A restic restore rebuilds state, not the guest: the OS, packages, images and the install are redone
  from the repo and `SETUP-NEW-RIG.md`. The first drill records how long that takes per guest (not measured here).
- B and B2 change `rig-backup-stale-check`: it fails the nightly freshness limit of 26 hours. For a weekly job the
  limit must become 8 days (`--max-age-hours 192`); change both in the same step or it will alert every day.
- 100 and 101 are outside the rig. In A and B2 they need their own plan (a restic manifest the owner adds, or
  keeping `home-nightly` weekly: 16.2 GB).
- The off-pool target the owner may add later changes B most: a weekly vzdump to another disk costs nothing from
  `pve/data`.

My lean, for the owner to overrule: B2 for the first two months (fast recovery for the three slow guests, 26.6 GB,
about half of today), then A for whatever the monthly restore check has proved.

## 5. Restore test

### What a rebuild means

For each guest: reinstall from scratch, restore files, start services. Order follows dependencies: the gateway
first (every room needs the proxy), then devtools, then the app host, then the local model.

| Step | Guest | Rebuild | Restore | Start and prove |
|---|---|---|---|---|
| 0 | serv1 | install Proxmox, mount `/mnt/backup`, install restic | restore the `hypervisor` component: copy guest configs back into `/etc/pve`, `jobs.cfg`, `storage.cfg`, `/etc/fstab` | `pct list` shows the guests |
| 1 | 104 | new LXC from template, install postgres, litellm per `SETUP-NEW-RIG.md` | `rig-backup restore --component gateway`: files, then `psql -f` the plain dump into a fresh `litellm` database | `curl /health/readiness`; count of virtual keys equals the manifest's recorded count; one completion on a lane |
| 2 | 109 | new LXC, docker, `bootstrap.sh`, deploy host-scripts from the repo | restore `bridge`, `panel`, `canvas`, `notify`: state dirs, `.env`, `settings.json` | bridge `/health`; the panel lists the same number of rooms as the restored `state.json`; `held-notices.json` loads; a test notice reaches the feed |
| 3 | 105 | VM from the cloud image, docker, `sk-*` scripts | `.env` files; user manifests: `pg_restore` into fresh volumes | each stack's `docker compose up -d`; `kontrl` and `vicus` answer; `/srv/git` mirrors re-pushed from MEGA |
| 4 | 110 | new LXC, install Ollama | `ollama.service.d`, the identity key; `ollama pull` each model in the saved list | `ollama list` equals the saved list; one generation |

### Per-component acceptance of a restore

A restored component passes when: every file declared in the manifest exists with the recorded size within the
snapshot's age; every JSON and TOML file parses; every dump loads into a scratch database with row counts within
5% of the live table (dumps lag the live one by up to a day); the manifest's `check` commands exit 0.

### The first full drill (once, gate for option A)

On a scratch container on the same pool (id 190, 10 GB, only while the pool is under 80%) rebuild the gateway
from nothing, restore `gateway`, start litellm on a port other than 4000, run the checks, destroy it. Then the
same for the bridge on a scratch devtools container with the notify leg switched off. Record the elapsed time for
each step in the task file. The gateway and the bridge together hold nearly all of the important state, so these
two prove the principle for the rest.

### Monthly automated check (`rig-backup verify`, systemd timer, 1st of the month, 06:30)

Runs on each host, against the real repository, changing nothing in production:

1. `restic check --read-data-subset=10%` on the hypervisor (data integrity), on another 10% each month so the
   whole repository is read about once a year.
2. Restore the latest `state` and `secret` snapshot of the host's components into
   `/var/lib/rig-backup/verify/<date>/` (0700, deleted at the end).
3. Files: files not modified in the last 24 hours must match the live file byte for byte; every JSON and TOML
   parses; every secret file has mode 0600.
4. Dumps: postgres dumps load into a scratch database `rig_verify_<date>` on the local server (or a throwaway
   container of the same image) and row counts are compared with the live ones; sqlite files pass
   `PRAGMA integrity_check`; `command` dumps are non-empty. The scratch database is dropped.
5. Manifest completeness: every declared path is present in the snapshot; the undeclared-state guard of section 3
   runs.
6. Freshness: the newest snapshot per component is not older than 36 hours (nightly) or 8 days (history).
7. Writes `/var/lib/rig-backup/last-verify.json` (host, date, per-component result, restore seconds, bytes), so
   the panel can show it.

Failure (any step) or no verify record in 40 days: `rig-notify --severity critical --source rig-backup --category
infra --kind backup-verify "<host>: restore check failed: <component>: <reason>"`. A failed nightly backup uses the
same call with `--kind backup-<host>`. `rig-notify` already supports `--severity critical` (the severity bypasses
a muted category and quiet hours); a parallel agent is extending that path, so the first implementation step reads
the merged flag names and adjusts the one wrapper that calls it, nothing else. The text carries names and sizes,
never a key, token or chat id.

## 6. Implementation plan

Small steps; each one has its rollback. Nothing here deletes a vzdump until step 9.

1. **Critical-notice check.** Read the merged `rig-notify` on origin/main; write `rig-backup-notify-wrapper` (a
   function inside `rig-backup`) that calls it. Rollback: remove the function. Proof: a dry run
   (`rig-notify --self-test`) prints a notice with severity critical.
2. **Install restic on serv1 and create the repository** in `/mnt/backup/restic` with the owner passphrase typed by
   the owner. No cron yet. Rollback: `apt remove restic`, `rm -r /mnt/backup/restic`. Proof: `restic snapshots`
   (empty) with the passphrase and not without.
3. **`rig-backup` script and the manifest loader**, in `devtools-stacks/host-scripts/rig-backup`, with `--dry-run`
   that prints what would be backed up and the total size. No host named in the code. Rollback: delete the script.
   Proof: unit tests on a sample manifest (include and exclude, secret class, synced-path refusal).
4. **Manifests** for hypervisor, gateway, bridge, panel, canvas, notify, ollama, app-host, in the repo next to each
   component's install. Dry run on each host must print the sizes of section 1 within 10%. Rollback: remove
   `/etc/rig-backup.d/`.
5. **First real backup, by hand, one host at a time** (104 first), with `rest-server --append-only` on the bridge
   interface of serv1 only. Compare size and time with the estimates; record them in the task file. Rollback:
   `restic forget` the snapshots from the hypervisor side, stop `rest-server`.
6. **Timers**: nightly (02:40 to 03:20 staggered per host, before the vzdump jobs at 03:30), weekly history,
   hypervisor-side `forget --keep-last 2 --prune` and `check` at 05:30. Failure calls the critical notice.
   Rollback: `systemctl disable --now rig-backup.timer` on each host.
7. **Verify**: the monthly timer and `last-verify.json`; run it once by hand and once with a manifest broken on
   purpose (a missing path) to prove the critical notice fires and says what was missing.
8. **The full drill** of section 5 for the gateway and the bridge. Rollback: destroy the scratch container.
9. **The vzdump decision.** Owner picks A, B or B2. For B and B2: change `rig-nightly`/`home-nightly` to the weekly
   schedule and the listed vmids, set `--max-age-hours 192` in `rig-backup-stale-check`, run `fstrim /mnt/backup`
   and `pct fstrim`. For A: after the drill, delete the jobs, `fstrim`, then optionally shrink the `backup` LV.
   Rollback before deleting archives: re-create the job with `pvesh create /cluster/backup` using the saved job
   text in the task file; archives are not deleted until the owner says so.
10. **Docs**: the `SETUP-NEW-RIG.md` and `.uk.md` backups step (section 3), and a line in `README` of the host
    scripts. Update `docs/research` with the measured numbers replacing the estimates.

Out of scope here: choosing an off-pool target (the existing task `rig-host-2026-10-03-backups-share-the-thin-pool-
with-every-guest` owns it), HA and runtipi, and deleting the old `.bak` and `/root/litellm-before-1.99.sql` files.

## What was not measured

Elapsed times (backup, restore, rebuild); compressed size of the history class beyond the dumps; the content of
`serverkit.db`; whether `/etc/pve` text files alone are enough to rebuild guest configs (checked by the drill);
the per-mirror list of branches that exist only on `/srv/git`; the pool percentage the owner quoted (86 to 91%)
against today's 72.4%.
