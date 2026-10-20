# Review: backups of what cannot be rebuilt

Date: 2026-10-05. An independent review of `docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md` and
of the task `docs/TASKS/proposed/rig-host-2026-10-05-back-up-what-cannot-be-rebuilt-not-the-whole-guest.md`.
Nothing was changed on any host. Each fact below was read on 2026-10-05 with `ls`, `stat`, `du`, `findmnt`,
`lvs`, `systemctl cat` or `docker ps`. On the hypervisor `serv1` the reads were direct. On 104, 109 and 110 they went
through `pct exec`. On VM 105 they went through a direct ssh. No key value was printed: `.env` files were read
with their values replaced by `<x>`.

## Verdict: GO-with-changes

The core of the design is right. It backs up state, not guests. Each component declares its state in a manifest.
It uses restic and dumps databases instead of copying them. The tool's code names no host. The measured sizes
hold up: 104 at 71.7 % of the pool, the archives, postgres 624 MB, SpendLogs dominant.

The design is not ready to build as written, for five reasons:

1. **The inventory misses irreplaceable items on every host.** They are listed below. The worst gap is the git
   history: it is classed as derived from MEGA, but MEGA excludes `.git`.
2. **One shared repository lets every guest decrypt every other guest's secrets.** "Revoke a leaked host with
   `restic key remove`" does not revoke anything. Append-only combined with an automatic `forget --keep-last 2`
   does not protect history against a compromised guest.
3. **The synced-mount refusal does not see MEGA on the host where MEGA syncs.** On 105 the sync root
   `/opt/data/cloud/mega/Domains` is plain ext4, and `/etc/rig.conf` does not exist there.
4. **Disk failure, the first threat on the list, is not covered.** The repository is on `/mnt/backup`, a thin LV
   in the same `pve/data` pool on the same disk as every guest. An encrypted restic repository is exactly the
   kind of thing the rule allows on MEGA, yet the design forbids putting it there.
5. **The restore path for the gateway would fail.** Three things are missing: the postgres role, the LiteLLM
   version with its two local patches, and the migration-ledger caveat that `SETUP-NEW-RIG.md` itself warns
   about. The monthly verify never proves that a restored component starts.

## 1. Missed items (verified on the live hosts)

"Rebuild cost" is what losing the item costs. Every item is small: all of them together come to under 2 MB, apart
from `/srv/git` (423 MB, low churn).

### Hypervisor serv1

| Item | Found | Rebuild cost |
|---|---|---|
| `/root/homelab-ca/` (`ca.crt`, `certs/homelab.key`, `panel.key` 0600, `*.crt`, `ca.srl`) | yes | The CA private key behind the TLS certificates on 109 `proxy/certs` and 105 `traefik/certs`. Losing it means re-issuing every certificate and re-trusting the CA on every client device. **Secret class.** |
| `/root/.ssh/id_rsa`, `/root/.ssh/free-rig-pull` (deploy key used by `rig-hv-pull`), `config` | yes | Can be re-issued, but each one must be re-authorised by hand on 105 or the mirrors. Secret class. |
| `/etc/pve/priv/` (`authkey.key`, `pve-root-ca.key`, `tfa.cfg`, `token.cfg`, `acme/`) | inside `config.db` | The design covers it only through `config.db`. See the sqlite note below. Secret class. |
| Root crontab (`update-lxcs-cron.sh`), `/usr/local/sbin/{update-lxcs-cron.sh,server-mcp-gate,guest-fstrim}` | yes; none of the three is in the repo | Small, host-local. |
| Units with no source in the repo: `filebrowser.service` (+ `/usr/local/community-scripts/fq-config.yaml`), `openhands-web.service`, `proxmox-service-discovery.service` | yes | The design does not list them. |
| `/var/lib/pve-cluster/config.db` is a **live sqlite** | listed as a file | The design's own rule says sqlite is copied through the backup API, never as a file. Back up the `/etc/pve` tree as files, which also captures `priv/` for restore, or dump `config.db` with `kind = "sqlite"`. |

### LXC 104 gateway

| Item | Found | Rebuild cost |
|---|---|---|
| **Copilot OAuth**: `/root/.config/litellm/github_copilot/{access-token, api-key.json}` (0600) | yes | Restoring them needs the owner to sign in again through a device flow. Secret class. |
| ChatGPT sign-in: `/root/.config/litellm/chatgpt/`, `/var/lib/litellm-signin/{chatgpt,github_copilot}/last.json` | yes | Same as above. |
| `/etc/litellm/opencode-session` (41 B, token-shaped, **0644**) | yes | **The example manifest misses it**: it is not `*.json` and it is not in the secret include list. This is a live demonstration that include lists drop state. |
| `/etc/litellm/stepped-off.json` (0600) | yes | Covered by `*.json` but would be classed as state. Fine. |
| `/etc/default/{litellm-engine-watch, litellm-memory-watch, ollama-remote}` | yes | Mentioned as `/etc/default/*` in the text but absent from the example manifest. |
| `/var/lib/litellm/{lead-refusals.jsonl, last-chance-refusals.jsonl}`, `/var/lib/model-{refusals,repair,watch,health,prune}/`, `/var/lib/litellm-{reload,unpin}`, `/var/lib/provider-requests/` | yes, about 120 KB | Learned state. The design lists only `/var/lib/rig*`. |
| **Postgres role `litellm`** (the `DATABASE_URL` user) | yes | `pg_dump` does not carry roles, so a restore into a fresh cluster cannot connect. Needs `pg_dumpall --globals-only`, or a documented `CREATE ROLE` with the password taken from `.env`. |
| **LiteLLM version (1.99.0) and its two local patches** (`litellm-local-fixes`) | yes | A plain dump holds the schema of 1.99. Installing whatever version is current and loading that dump hits the ledger trap in `SETUP-NEW-RIG.md` §"The migration ledger" (P3005; the live schema is "not a prefix of the history"). Record `uv tool list --show-with` and the version in a `command` dump, and restore that exact version. |

### LXC 109 devtools

| Item | Found | Rebuild cost |
|---|---|---|
| **`/root/keys.md`** (0600, 2.6 KB) | yes | The owner's key notes, moved off MEGA on 2026-09-09. **No other copy exists.** Secret class. |
| **`/opt/stacks/serverkit-mcp/id_sk`** (0600) | yes | A key authorised as root on the app host under a forced command. The design lists only the stacks' `.env` files. It can be re-issued, but that is a manual round trip. Secret class. |
| `/root/.bridge-hook-token` (0644) | yes | Not listed. Secret class (and should be 0600). |
| `/opt/stacks/ntfy/etc/user.db` is a **live sqlite** (0644: users, ACLs, tokens) | listed as the path `ntfy/etc` | Must be a sqlite dump, secret class. |
| `/root/.openhands-canvas/automation/automations.db` is a **live sqlite** | listed as the path `automation` | Must be a sqlite dump. |
| `/opt/stacks/homarr/appdata/db/db.sqlite` | listed as an optional path | Must be a sqlite dump. |
| `/root/.openhands-canvas/profiles/roomkey-*.json` (0600) | covered by `profiles` | Must be secret class. |
| The pairing of `secrets.json` with `agent-canvas/.env` | both listed, in different places | `secrets.json` is encrypted with a key held in the canvas `.env`. They must be restored together, from the same snapshot, by one component, or the secrets cannot be decrypted. |
| **Rooms vs conversations** | `state.json` is nightly; `conversations/` (674 MB) is "history", off by default | The restored `state.json` binds topics to conversation ids that would not exist. The drill check "the panel lists the same number of rooms as `state.json`" would pass while every room is dead. The owner must choose one of two rules. Either rooms survive a restore, in which case `conversations/` (without `bash_events`) is state, dedups well, and is about 674 MB once plus a small daily delta. Or they do not, in which case restore clears the bindings, and the check proves that the bindings are empty. |
| Units with no source in the repo: `conv-retire.{service,timer}`, `container-limits.{service,timer}`, `state-backup.{service,timer}` | yes; no file of those names in `devtools-stacks/` | Refutes "`/etc/systemd/system` 0.5 MB (repo)". The cheap fix is to back up `/etc/systemd/system` on every host (under 1 MB). |
| `/root/shadow-git` (864 MB) | classed as "derived" | These are snapshots over time of the project trees, the local recovery path after a truncation crash. Their history cannot be rebuilt. History class, not rebuildable. |
| `/root/env-backups` | classed as "same disk", not backed up | This is the only copy of the **user projects'** `.env` files (`kontrl`, `vicus`, `piaro-online`, `shopapp`) outside 105. The files are mode **0647** (2842 of them). A `user-*` entry should take the originals on 105 instead (see below). Keep this tree out. |

### VM 105 app host

| Item | Found | Rebuild cost |
|---|---|---|
| **The git history**: `/srv/git/*.git` (423 MB) and the working `.git` directories under `/opt/data/cloud/mega/Domains/{free-llm,free-llm-core,kontrl,vicus}/.git` | yes | **Refutes "derived from MEGA".** The project `.megaignore` files exclude `.git` with `-dnG:.git` (read on `kontrl`; the git-mirror note says every project does this), so MEGA holds no history. Copies of the history exist only on 105's disk, which is the serv1 pool, and on the owner's PC clones. The design's restore step "`/srv/git` mirrors re-pushed from MEGA" cannot work. |
| User projects' `.env` (`kontrl/.env`, `vicus/.env`, `.env.testing`, ...) inside the sync root, megaignored | yes, mode **0647/0757** | The user-data example covers only the database. These files are the real user secrets. They are also world-readable and world-writable today. |
| `/opt/stacks/rclone/.env` (`MEGA_USER`, `MEGA_PASS`, **0644**) and `config/rclone.conf` (0600) | yes | The MEGA account password, readable by any local user. Secret class, and a pre-existing exposure (see §3). |
| `/opt/stacks/{proxmox-mcp-http, server-mcp, pie-js-demo, serverkit}/.env`, `proxmox-mcp-auth` nginx config, `dnsmasq/` config, `dockge` data | yes | The design says ".env" without listing which. Secret class for the `.env` files. |
| `/root/.megaCmd/session` (80 B, 0644 in a 0700 `/root`) | yes | A full-account MEGA credential. Recommend **not** backing it up and documenting `mega-login` as a restore step. A backup that holds it is a MEGA-account key. |
| `serverkit.db` 1.1 GB live sqlite; `rustdesk_rustdesk-data` volume (`db/`, no container running) | yes | Both still unclassified. The owner should classify them, through the sqlite API if serverkit is kept. |

### LXC 110 llm-local

`ollama.service.d/10-free-llm.conf` and `20-gpu.conf` are written by `install-local-model.sh` (lines 99 to 101), so
they **can be rebuilt**. The design classes them as not rebuildable. The identity key and the `ollama list` dump stand.

### Not rig, recorded only

LXC 106 `pihole` is running and is in **no** backup job. 102, 103 and 107 are stopped and are in no job either. Those are the
owner's call.

### Asked about and found fine

- The bridge's Telegram side has no session file: it is a bot token in `oh-telegram/.env`, which is covered.
- `rig-ops` MCP: `.mcp.json` only launches `rig/mcp/rig_ops.py` on the PC. That script holds no secret and reads
  `panel-token` on 109 at call time, and `panel-token` is covered by `/var/lib/review-server`. Nothing on a rig host
  to add. The PC's own ssh keys are outside the rig.
- `/etc/litellm/.env` (0600), virtual keys in postgres (in the small dump), `proxy/certs` and `traefik/certs`:
  covered.

## 2. Refuted or weakened claims

| Claim in the design | Finding |
|---|---|
| Git mirrors are derived from MEGA and only orphan refs need a `git bundle` | MEGA excludes `.git` (`-dnG:.git`). The history lives on 105's disk and on the PC. Back up `/srv/git` as plain files: 423 MB once, and the packs dedup, so the daily delta is small. Drop the bundle mechanism. |
| The tool refuses a key, staging directory or repository "on an nfs, fuse or 9p mount (`findmnt -T`), which covers MEGA" | On 105, `findmnt -T /opt/data/cloud/mega/Domains` returns `ext4 /dev/sda1`, and 105 has no `/etc/rig.conf`, so `PROJECTS_ROOT` is unset there. The check passes inside the MEGA sync root. |
| "A lost or leaked host is revoked with `restic key remove`" | Every restic key slot unwraps the same master key. A leaked host key plus read access to the repository (which append-only allows) gives the master key, permanently. Removing the slot only stops a client that never saved it. A real revocation needs a new repository. |
| "Append-only means a compromised room ... cannot delete history" | The hypervisor runs `forget --keep-last 2 --prune` automatically. A compromised guest can append two empty snapshots with the same host and tags, and the next prune removes the good ones. Append-only protects history only if prune refuses suspicious snapshots, or if retention is not purely count-based. |
| Host key exposure is the "same exposure the `.env` files already have" | No. With one shared repository, a guest that can read its own key can read **every** host's secrets: 104's provider keys, `/etc/pve/priv` and the CA key from serv1, the MEGA password from 105. That widens what any one guest exposes today. |
| rest-server "listening on the internal bridge only" | serv1 has a single bridge, `vmbr0`, which is the home LAN (192.168.1.0/24), and the guests use DHCP on it. No internal bridge exists. The design specifies no rest-server authentication (`--htpasswd-file`, `--private-repos`), so any LAN device or room container could append data until the shared thin pool fills. |
| `/etc/systemd/system` on 109 is "repo" | `conv-retire`, `container-limits` and `state-backup` units have no source in the repo. The hypervisor's `filebrowser`, `openhands-web` and `proxmox-service-discovery` have none either. |
| The sqlite rule ("never a live file copy") is applied | Four live sqlite files are listed as plain paths: `config.db`, ntfy `user.db`, `automations.db` and homarr `db.sqlite`. |
| Restore step 1: "install postgres, litellm per SETUP, `psql -f` the dump" | Not enough. The role is missing, and the version must be pinned and patched. Loading the data before the first start of LiteLLM is the safe order. Otherwise SETUP's ledger warning applies. |
| `ollama.service.d` cannot be rebuilt | `install-local-model.sh` writes both drop-ins. |
| "6 archives, 52 GB, one per guest is the current state" | Mostly right. But 109's newest archive is from 10-03: the 10-04 run failed with "CT is locked (fstrim)", because `rig-guest-trim` collides with the vzdump window. A weekly B/B2 job that hits this lock is a two-week gap. |
| PBS "cannot take an include list" | Weak: `proxmox-backup-client` takes several `name.pxar:/dir` archives. The conclusion stands anyway, because PBS needs its own server. |

## 3. Key handling and the threat model

Paths where a secret is in clear today or would be. Most of these are pre-existing, but the new tool must not copy
them as they are.

- **World-readable secrets on 105**:
  - `/opt/stacks/rclone/.env` holds the MEGA username and password, mode 0644.
  - The `kontrl` and `vicus` `.env` files are 0647/0757.
  - `serverkit/.env` is 0644.
- **World-readable secrets on 109**:
  - `/root/.bridge-hook-token` is 0644.
  - ntfy `user.db` is 0644.
  - `/root/env-backups/*` files are 0647 (inside a 0700 `/root`).
- **Modes on restore**: restic preserves modes, so a restore elsewhere carries 0647 along. The rule "restored
  0600" must apply to **every** file in a secret-class entry, not only to files that were 0600 at backup time.
- **systemd `Environment=RESTIC_PASSWORD=...`** is readable by any local user through `systemctl show`. The
  acceptance must require `RESTIC_PASSWORD_FILE` only, and a test that `systemctl show rig-backup` contains no
  secret.
- `stacks-backup` (04:10) already copies the bridge's `state.json` to MEGA in clear (pairing and chat bindings,
  not a key). Once `rig-backup` covers the bridge, `state-backup`, the state copy in `stacks-backup` and `env-backup`
  should be removed or reduced to what is still needed. That follows the owner's rule that a replacement deletes
  what it replaces. Their roles are not listed in the design.
- `/root/.megaCmd/session`: exclude it (see §1).

Where the owner keeps the passphrase: a password manager plus paper, typed only at the prompt. That is sound. Add
that it must be typed at `restic`'s own prompt, never as an argument or an exported variable, and that shell
history is not written for it.

Threat model, for a home lab:

| Threat | Covered by the design? |
|---|---|
| Disk failure (one physical disk: the guests and `/mnt/backup` share `pve/data`) | **No.** It is deferred to another task. This is the top risk, and the state is about 30 MB. |
| Bad change | Partly. `keep-last 2` nightly means a mistake noticed on day 3 is gone. `/etc/litellm/.git` covers only the gateway. Use `--keep-daily 2`, so manual runs do not push out a nightly, and accept the window knowingly. |
| Compromised guest | Not really, until per-host repositories and a prune guard exist (see §2). |

## 4. Simplicity

restic plus manifests is the right weight. The product's minimum install is "one machine with Docker"
(`SETUP-NEW-RIG.md` §2), so an agent per host is correct. A hypervisor-side pull (through `/proc/<pid>/root`)
would be lighter here but would tie the product to Proxmox. A `vzdump` of a data-only volume would mean
relocating state that is spread over `/etc`, `/var/lib`, `/root/.config` and `/opt/stacks` on every guest. It is
heavier, and it gives neither encryption nor dedup.

Changes:

- **One repository per host**, on the same rest-server, with `--private-repos --append-only --htpasswd-file`. Each
  host has its own password file. The owner passphrase goes into each repository as a second slot. The store host
  keeps each repository's key (0600) for prune and check: it is the trusted host. On a one-machine rig the
  repository is a local path and no rest-server runs.
- **Off-site copy now**, not later: a nightly `restic copy` (or a second repository through the `rclone:`
  backend; an rclone stack with MEGA credentials already runs on 105, though its remote's type was not read) to
  MEGA. The rule forbids **keys** in clear on MEGA,
  and a restic repository is ciphertext with scrypt-wrapped keys. The refusal should cover the key file, staging,
  verify and restore targets on a synced path, and **not** the repository.
- **Drop the `git bundle` of unreachable refs.** Back up the mirror directory as files.
- **Drop include-list-first.** For state directories, use "the whole directory minus excludes" (`*.py`, `*.bak*`,
  `cache/`, `__pycache__/`, `.git/`). Include lists silently missed `opencode-session`.
- **Prune guard instead of blind `keep-last`**: refuse to forget a snapshot when the newest one for that
  component is under 50 % of the previous size or misses declared paths, and send a notice instead.
- **Retire the old copies**: `state-backup`, `env-backup`, the state part of `stacks-backup`, and
  `litellm-config-backup` if it overlaps. List each one with a keep or retire decision in the task.

## 5. The vzdump option: B2, with two fixes, then A per guest

Recommend **B2**: a weekly vzdump, keep-last=1, of 104, 105 and 109. Reasons:

- restic restores state, not a guest, and no drill has measured a rebuild yet.
- The gateway rebuild has known traps: the pinned version, the patches, the ledger.
- 109 runs a canvas image pinned by digest (`agent-canvas 37575e4ece41`) that a re-pull may not return.

B2 costs half of today's space and a seventh of today's writes. Two fixes come with it:

- **Move `rig-guest-trim` out of the vzdump window.** The lock collision lost 109's 10-04 archive. Change
  `rig-backup-stale-check` in the same step, to `--max-age-hours 192` **and** `--vmids 104,109,105`.
- **Exclude `/root/.openhands-canvas/agent-canvas/bash_events`** (14 GB of event logs) from 109's job, alongside
  `/var/lib/containerd`.

Move a guest to A (no vzdump) only after both of these have happened for that guest:

- its restic restore drill has passed **twice**, once just after a LiteLLM or canvas upgrade;
- the off-site restic copy exists.

Option A while the restic repository shares the guests' disk would leave no copy that survives a disk failure,
apart from MEGA project files and the PC.

## 6. Restore and verify

The declared order (hypervisor, gateway, devtools, app host, local model) is right, with these additions:

- **Gateway**:
  1. Install the **recorded** LiteLLM version.
  2. Apply `litellm-local-fixes`.
  3. Create the role from the globals dump.
  4. Load the dump before the first start.
  5. Start and run the checks.
- **Devtools**: restore `secrets.json` with the canvas `.env` from the same snapshot, apply the rooms rule from
  §1, and record the image digests (`docker images --digests` as a `command` dump).
- **App host**: restore `/srv/git` from restic, not "from MEGA", and run `mega-login` by hand.
- **Hypervisor**: restore `/etc/pve` as files; `priv/` is secret class.

The monthly verify as written proves data integrity (`restic check`, file match, JSON parse, dump loads with row
counts). That part is meaningful. But its `check` commands, such as `curl 127.0.0.1:4000/health/readiness`, hit
**production**, so it never proves that a **restored** component starts. Either add an isolated start for the
gateway once a month (litellm on another port against `rig_verify_<date>`, readiness only, no completions), or
repeat the full drill each quarter and after every LiteLLM or canvas upgrade. The design runs it once. Also:

- skip row-count comparison for tables dumped without data;
- delete the verify directory with a `trap`, so it goes even on failure;
- run the undeclared-state guard against declared `ignore` entries (see §7), or it reports `/var/lib/docker`,
  apt and postgres churn every month.

## 7. Universality of the manifest

The schema is a good start. Changes, still with no host names in the code:

- `[[ignore]] path = ..., reason = "rebuilt by install-x.sh"`. This declares what is deliberately not backed up,
  so the guard stays quiet and a reviewer can see the decision.
- `after = ["gateway"]` (component names) instead of a global integer `order`. Components written by different
  authors would collide on integers.
- A `restore` field for each dump. Defaults: `psql`/`pg_restore` for postgres, copy-back for sqlite. A `command`
  dump must either give a `restore_argv` or say `restore = "manual"` with text.
- postgres: `globals = true`, which dumps roles through `pg_dumpall --globals-only` (secret class).
- `versions = [["litellm", "--version"], ...]`: what a reinstall must match, recorded in every snapshot.
- `stop`, `start`, `check` as argv lists, not only systemd names, because a user's apps are compose stacks.
  `verify_check` runs against the restored copy; `check` runs against the live service after a real restore.
- Synced-root detection that does not depend on the mount type:
  - `SYNCED_ROOTS` in `rig.conf`;
  - plus a parent walk for sync markers (`.megaignore`/`.debris` for MEGA, `.stfolder` for Syncthing,
    `.dropbox`);
  - applied to destinations only.
- The user-data opt-in is well bounded: `user-*.toml`, never shipped. Its example should show the whole set, as one
  `user-kontrl` example:
  - the database (with `globals`);
  - the project `.env` (secret class);
  - the uploads directory if one exists.

  A `rig-backup suggest` that **prints** candidates (docker volumes on a database image, `.env` files under
  `PROJECTS_ROOT`) would help another user without writing anything.
- Python 3.11+ for `tomllib`: state it in SETUP. 105 and serv1 qualify, but a minimal Docker host may not.

## 8. Changes to the task's acceptance criteria

The numbers refer to the task's `acceptance` items.

- **(1)** Add:
  - unit tests for the parent-walk synced-root check, with a MEGA root on plain ext4;
  - a test that a secret-class entry is restored 0600 whatever its source mode;
  - a test that `RESTIC_PASSWORD` never appears in a unit or the environment, only `RESTIC_PASSWORD_FILE`;
  - tests for the `ignore`, `after`, `globals`, `versions` and `restore` fields.
- **(2)** Replace "size within 10 % of section 1" with: the dry run on each host lists every item in §1 of this
  review (or its `ignore` entry with a reason). Section 1 of the design was incomplete, so matching its sizes
  proves nothing. Add manifests for `/etc/systemd/system` on every host, `/srv/git`, the CA, the Copilot and
  ChatGPT tokens, and `keys.md`.
- **(3)** Replace "one revocable key slot per host" with:
  - one repository per host on `rest-server --private-repos --append-only --htpasswd-file`;
  - the owner passphrase as the second slot in each repository;
  - a test that host A's credentials cannot list host B's snapshots;
  - a nightly `restic copy` to an off-site repository (MEGA is allowed: ciphertext), with `restic check` on it
    monthly.

  Keep the grep for secrets, and extend it to the journal of every `rig-backup` unit.
- **(4)** Replace `forget --keep-last 2` with `forget --group-by host,tags --keep-daily 2` behind the prune guard.
  `--group-by` keeps weekly history snapshots from being dropped by nightly ones. Prove the guard with an empty
  snapshot injected on a scratch repository.
- **(5)** Add: `config.db` (or `/etc/pve` as files), ntfy `user.db`, `automations.db` and homarr are dumps, not paths.
  Add postgres globals.
- **(6)** Add:
  - an isolated start of the restored gateway (other port, scratch database), or a quarterly drill;
  - skip row counts for tables dumped without data;
  - a `trap` cleanup of the verify directory.
- **(7)** Unchanged.
- **(8)** The drill installs the **recorded** LiteLLM version with `litellm-local-fixes` and restores the role
  first. For the bridge, it proves the owner's rooms rule: rooms open, or bindings cleared. It is repeated after the
  next LiteLLM upgrade, before any guest moves to option A.
- **(9)** For B2: move `rig-guest-trim` out of the window, change the stale check's `--vmids` together with its
  age limit, and exclude `bash_events` from 109's job.
- **(10)** SETUP also states:
  - Python 3.11+;
  - `mega-login` is a manual restore step;
  - the passphrase is typed only at restic's own prompt.
- **New (11)**: list `state-backup`, `env-backup`, `stacks-backup` (its state part) and `litellm-config-backup`,
  each with keep or retire and a reason. Retired ones are removed in the same change.
- **New (12)**: file the pre-existing world-readable secrets as their own task, without printing values:
  - on 105: `rclone/.env` 0644, the project `.env` files 0647/0757, `serverkit/.env` 0644;
  - on 109: `.bridge-hook-token` 0644, ntfy `user.db` 0644, `env-backups` 0647.
