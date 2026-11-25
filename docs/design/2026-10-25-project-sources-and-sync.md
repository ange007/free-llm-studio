# Project sources and sync: `/opt/data/projects`, rclone + git, SFTP/WebDAV (design rev. 2, 2026-10-25)

Status: v1 built 2026-10-25 (s1-s8 of section 9: the window, the panel's door `rig-projects serve`, git and upload sources, MEGA folders,
the global ignore list, SFTP, the projects' backup; rules in `docs/OPERATOR.md`, "Project sources, MEGA folders, SFTP ..."); v2 (s9-s10) built
2026-10-25, not shipped (Storages page, OAuth through the app host, sources "from a storage", pull/push/backup/bisync jobs as transient units,
the schedule on VM 105 and its notices, conflict cards, WebDAV, bisync limited to ONE canary unit for 7 clean days, `rig/rig-mega-repoint` for
8.6 prepared and NOT applied; rules in `docs/OPERATOR.md`, "Storages, rclone jobs, bisync and WebDAV ..."). Built within the owner's decisions of 2026-10-25: rename the server projects root;
project sources and optional sync on rclone + git from the panel; SFTP + WebDAV access; one global sync ignore list. Also built
within the owner's rule "everything installs through the repo's scripts" (`docs/OPERATOR.md:30-37`): a manual host step here is a
defect. Live facts were measured read-only on 2026-10-24/25.

**Rev. 2** takes in the independent review (section 10 answers each finding). The main changes:
- The window stops and masks serv1's tree timers and the mount unit, and the rollback is fixed.
- The model has sync units (MEGA pairs are per container).
- The canonical tree is guarded by a lease that every rig writer enters; the full writer list is in 4.3.
- No network rc: transfers are CLI transient units, and config goes over an on-demand unix socket.
- SFTP/WebDAV write through bindfs.
- WebDAV is a container on the traefik `proxy` network.
- The ignore translator works by meaning.
- Secrets are hard-excluded for third-party storages.
- bisync is configured with backup dirs.
- New section 7 names the installer of every piece.
- The v1 scope is an open question (Q1).

## 1. Measured facts

**Layout**
- VM 105 (Debian 13, kernel 6.12, util-linux 2.41.5, systemd 257): the tree is `/opt/data/cloud/mega/Domains` on `/dev/sda1`
  (71G, 50G used, 18G free). `/opt/data/projects` exists, empty, root 0755, on the same filesystem, so the move is a
  `rename(2)`. The root is `drwxr-xrwx+` with default ACL `other::rwx`. `bindfs` is not installed; `/dev/fuse` exists.
- Export: `/etc/exports` = `/opt/data/cloud/mega/Domains 192.168.1.152(rw,no_subtree_check,no_root_squash)`.
- serv1: fstab NFS `vers=3,soft,...` at `/mnt/pve/mega-domains` (unit `mnt-pve-mega\x2ddomains.mount`); `109.conf`
  `mp0: /mnt/pve/mega-domains,mp=/mnt/mega`; `rig-mega-mount-guard.timer` checks every minute and `systemctl start`s the mount unit
  when it is absent (`/usr/local/bin/rig-mega-mount-guard:12,325`). Thin pool `pve/data` 71.54 % of 337.86G, VG free 16G.
- CT 109 (192.168.1.232): mp0 `/mnt/mega` plus fstab bind `/mnt/mega /opt/data/cloud/mega/Domains`. The app-host spelling exists
  because a git worktree stores absolute paths (`rigcore/common/config.py:300-308`). `rig.conf`: `PROJECTS_ROOT=WORKSPACE_ROOT=/mnt/mega`,
  `APP_HOST_PROJECTS_ROOT=/opt/data/cloud/mega/Domains`. The canvas binds `/workspace` (`agent-canvas/compose.yaml:76`), `/projects`
  (:85) and the app-host path at itself (:89, `rig-stack-env:209-235`). `code-server` binds `/mnt/mega` read-write.
- MEGAcmd 2.5.2.1 (root, `mega-cmd.service`), 10 pairs, all `Running`. Units: components, libs (both **containers**), vicus, kontrl,
  free-llm, auctia, piaro-online -> `/Domains/<same>`; `.shadow-git -> /Domains/.shadow-git`;
  `.rig-backup-offsite -> /rig-backup-offsite` (restic repository); `kontrl-mobile -> /Develop/Flatter/kontrl`. One open issue
  (vicus: symlink `php-foundation`). `mega-sync` cannot change a pair's local path. Restoring the MEGA login is a manual step today
  (`/etc/rig-backup.d/app-host.toml:51-52,95`).
- `.megaignore`: **15 files** at depth <= 3. 12 sit at unit or directory roots: the 10 pairs plus free-llm-core and
  `.stacks-devtools`, which are not pairs. 3 are nested inside pairs: `free-llm/devtools-stacks`, `libs/@foundation`,
  `libs/php-foundation`. 4 start with a UTF-8 BOM (auctia, free-llm-core, piaro-online, kontrl-mobile). kontrl = vicus = components
  (same 64 rules), including `-fnG:.env` and over-broad names (`-dnG:cache`, `-dnG:framework`, `-dnG:build`).
- `/opt/stacks/rclone` (stopped): `sync.sh` loops `rclone sync mega:/Domains /data/cloud/mega/Domains` every 30 min. That is a
  one-way mirror with deletes onto the live tree. Its `.env` holds `MEGA_USER`/`MEGA_PASS` in clear (0600). It is backed up as a secret
  (`app-host.toml:27-36`).
- sshd: `passwordauthentication yes`, root key-only, `subsystem sftp /usr/lib/openssh/sftp-server`, no `Match`. Nothing listens
  on :21. Traefik: :80/:443, network `proxy`, file provider `dynamic.yml` (with a writer lock), `*.local` hosts, homelab cert.
- Containers on 105 binding the old root: **12**. These are kontrl app/web/ssr/queue/scheduler/reverb, vicus app/web/queue/reverb/scheduler,
  and one stray `stupefied_franklin` from a bare `docker run`, to be identified before the window.
- Rig writers into canonical trees, from 109: the merge pass (`rigcore/merge/finish.py:503`), the task-file commit
  (`panel/taskclose.py:158`), the panel task write (`panel/taskwrite.py:174-181`, raw `subprocess` git), the task edit
  (`panel/pageactions.py:343` -> `taskfile.edit`), the split advance (`split.py:842`, `_git` at `:748`), scout's commit (`scout.py:899`).
  There are **four git runners**, not one: `common/taskstore.py:66`, `common/endfacts.py:15`, `split.py:748`, and raw subprocess.
  Writers into the rig's own repo: serv1's `litellm-usage-push`, `rig-carry-tools`, `provider-request-carry` (via `pct push`), and
  `rig/rig-ship:178` (`MEGA_CHECKOUT`).
- Secret-shaped files readable by others (names and modes only):
  - `kontrl/storage/oauth-private.key` 0777, `vicus/storage/oauth-private.key` 0777, `kontrl/storage/oauth-public.key` 0777;
  - `free-llm/devtools-stacks/etc-openhands/app-server.env` 0644;
  - `free-llm/.debris/{2026-10-18,2026-10-21,2026-10-22}/hooks.env` (5 copies).
  `free-llm/keys.md` was 0644 at the first read and is 0640 now.
- Installers: `rig/rig-ship` writes files per its table but never enables a new unit (it prints the command,
  `rig/rig-ship:1113-1117`) and never removes a live file (`:777`). `app-stacks/` is a manual prefix (`:372`).
  `setup.sh add app-host` asks the user to copy sk-run and make a key (`setup.sh:92-100`). Nothing installs `/usr/local/bin/rclone`.
  The sister design `docs/design/2026-10-25-toolchain-packs.md` section 10 already names gaps G1-G5 and a `RUN_ON_WRITE` post-action.

## 2. Blast radius of the rename

Repo (`git grep`, `attic/` excluded): `/opt/data/cloud/mega` 500 lines / 199 files, `/mnt/mega` 581 / 237. History stays as written
(docs/TASKS, docs/research, log.md, `rig/.*` applied patches, `rig/applied/INDEX.tsv`).

| Where | Count | Places |
|---|---|---|
| repo live code | 172 lines / 85 files | rigcore `config.py:94,308,313`, `git.py:59`, `records.py:1622`; 13 `rigconf.get("PROJECTS_ROOT","/mnt/mega")` defaults (list in `docs/TASKS/proposed/rig-host-2026-10-22-canvas-and-projects-root-literals-kept-by-hosts-without-rigcore.md`); app-host `sk-run:25`, `sk-worktree:20-21,609`, `mirror-sync:39`, `proj-test:61`, `rig-publish:19`, `rig-apphost-gc:299`, `project-dir-perms-guard:34-35`, `shared-perms-guard:33`, `sk-demo.py:54`, `sk-validate.py:42`, `rig-test-env:55`; 8 canvas hook defaults; `rig-worktree-gc:82-104`; `rig-tree-skeletons:33`; `mega-revert-watch:101`; `rig.conf:9,49,53`; units `openhands-serve.service:52`, `project-map.service:9`, `docker.service.d/10-wait-for-mega.conf:10`; app-stacks compose (25); `oh-telegram/compose.yaml:99-106`; `litellm/hooks.env:6` |
| repo rig tools | 21 files | `rig/rig-ship:178`, `make-rig.sh`, `make-public.sh`, `parameterise-compose.py`, `state-backup*`, `secret-files-are-narrow.py`, `publish-audit.*`, `mcp/hosts.toml`, `mcp/rig_ops.py` |
| records | `oh-telegram/data/state.json` 60 | old spellings, read through VIEW_ROOTS, never rewritten |
| VM 105 | 13 scripts (18 lines), 9 compose files (36), 12 containers | `/etc/exports`, `/etc/rig-notify.conf:4`, `/etc/rig-backup/config.toml`, `/var/lib/rig/secret-files-are-narrow.json`, `/root/.gitconfig` (11 `safe.directory`), 10 MEGAcmd pairs; git: 90 `.git/worktrees/*/gitdir` spelled old-root, 2 spelled `/workspace/.worktrees`, 9 under `/var/lib/rig-slots`; worktree `.git` files: 26 old-root, 6 `/mnt/mega`; root symlinks `AGENTS.md`, `PLAN-MASTER.md`, `PLAN-billing-tariff-complete.md`, `README-mega-sync.md` -> `free-llm/rig/...` (break in phase B) |
| serv1 | 12 scripts (24 lines), fstab, mp0, 4 units + the mount unit | `rig-mega-mount-guard.*`, `openhands-web.service`, `pve-container@109.service.d/10-wait-for-mega.conf` |
| CT 109 | 31 scripts (62 lines), 5 units, fstab, `rig.conf`, 3 stacks, `/root/.openhands-canvas/gitconfig` (4), installed rigcore (48 files) | |

After s2, every host reads the root from one place, so the window changes configuration, not code.

## 3. Data model

### 3.1 Sync units and projects (one owner: `rigcore.common.projectsource`, stored in `settings.json`)
`settings.json` (CT 109, 0644, bind-mounted read-only into containers, `rigcore/common/settings.py:3-4,28,378`) holds configuration
only, never a secret. Two members:

```json
"sync_units": { "libs": {"kind": "megacmd", "remote": "", "path": "/Domains/libs", "mode": "bisync", "every": "",
                         "ignore_add": [], "ignore_remove": [], "max_delete_pct": 10, "timeout_min": 60, "rig_owned": false},
                ".shadow-git": {"kind": "megacmd", "path": "/Domains/.shadow-git", "rig_owned": true, "...": "..."} },
"projects":   { "libs/@foundation": {"unit": "libs", "source": {"kind": "git", "url": "...", "branch": "main"}} }
```
- A **unit** is keyed by its path under the projects root: a project (`kontrl`), a container (`libs`, `components`), or a rig
  directory (`.shadow-git`, `.rig-backup-offsite`, `.stacks-devtools`). It is what MEGA pairs, rclone jobs, filters and leases act on.
  `kind`: `none` | `megacmd` (the pair lives in MEGAcmd) | `rclone` (`remote` = a storage name, `path` in it). `mode`: `none` | `pull`
  (copy far->here, no deletes) | `push` (copy here->far, no deletes) | `bisync` | `backup` (mirror here->`target`, versions kept).
  `every`: `manual` | `15m` | `1h` | `6h` | `daily HH:MM`.
- A **project** (the `projectlist` definition) points to its unit and keeps how it was **initialised** (`source.kind`:
  `none` | `git` (URL without userinfo + branch) | `rclone` | `megacmd` | `upload`). No absolute path is stored: the directory is
  `projects_root()/<id>`.
- `rig_owned` units are read-only in the panel. Their mode, filters and pair are those of today. The rig's own repository unit
  (`free-llm`, later `free-llm-studio`) is `rig_owned` and **never bisync by rclone**: serv1's pushers and rig-ship write it without a lease.
- Import (s4): every MEGAcmd pair becomes a unit, from the `mega-sync` list. Directories with a `.megaignore` but no pair (free-llm-core,
  `.stacks-devtools`) become units with `kind: none` and their imported list.

### 3.2 Runtime state (owner `rigcore.projsync`, `/var/lib/rig/projsync/<unit>.json` on CT 109)
`{state: idle|queued|running|failed|conflict|needs_resync|blocked, run, started, finished, transferred, deleted, conflicts,
error, fails_in_row, last_ok, filters_md5, megaignore_written_set}`. `megaignore_written_set` is the hash of the rule set the rig last
wrote (3.4).

### 3.3 The global ignore list
**What is in it**: regenerable things only (dependency trees, build output, caches, test reports, OS/IDE junk). There are no
secrets and no local config: `.env` is in `.gitignore`, but a sync must carry it to keep the server copy working. Secrets travelling
to third-party storages are a separate hard rule (3.5).

**Format** (`devtools-stacks/sync/ignore.default`, being compiled separately; the owner's list uses the same format). One pattern a
line, `#` comments. A BOM and CRLF are stripped on read. Accepted shapes and their translation:

| Line | Meaning | MEGAcmd | rclone filter |
|---|---|---|---|
| `x` (no `/`; `*`, `?` allowed) | name, any type, any depth | `-:x` | `- x` and `- x/**` |
| `x/` | directory name, any depth | `-dnG:x` | `- x/**` |
| `a/b` (inner `/`) | path from the unit root, any type | `-pG:a/b` | `- /a/b` and `- /a/b/**` |
| `a/b/` | directory path from the unit root | `-dpG:a/b` | `- /a/b/**` |
| `!line` | re-include (unit lists only) | `+` with the same shape | `+ ...` |
| `[when <file>]` header | the lines below apply only to a unit (or, in a container, to each child project) holding `<file>` at its root | per child: anchored `-dpG:<child>/x` | `- /<child>/x/**` |

- `**/x` normalises to `x` and `x/**` to `x/`.
- Refused with a reason shown in the panel: mid-path `**`, character classes `[...]`, escapes, and a `!` whose parent directory is
  excluded (no engine can re-include under an excluded parent).
- rclone takes the first match and gitignore the last, so the rclone file is emitted in reverse order of the merged list.
- Imported MEGA rules with no shape (`-fnG:` file-only, regex) are kept as `mega:<rule>` and listed as "MEGA only".
- `-fnG:x` imports as `x` (widened to any type) only when no directory named `x` exists in the unit (checked on disk). The import
  report lists each widening.
- `[when ...]` carries the per-ecosystem rules: `[when pubspec.yaml]` `.dart_tool/`, `build/`; `[when composer.json]` `vendor/`;
  `[when artisan]` `storage/framework/`, `storage/logs/`, `bootstrap/cache/`.

**Precedence** (`projectsource.effective_ignore(unit)`):
1. Hard, not removable:
   - `.git/` for rclone;
   - the control files (`RCLONE_TEST`, `*.conflict*`, `.rig-sync-backup/`);
   - the rig-written paths (`.debris/`, `.agents_tmp/`, `.openhands/`, `conversations/`, `bash_events/`);
   - for a third-party storage, the secret shapes of 3.5.
2. The global `sync_ignore` (a new `lines` kind; the `text` kind caps at 4000 chars), seeded from `ignore.default`.
3. The unit's `ignore_remove`, then `ignore_add`.

**Translation outputs**
- `<unit>/.megaignore`, with a header saying it is generated and must be edited in the panel.
- `/var/lib/rig-projsync/filters/<unit>.rules` on VM 105.
- The control files and `*.conflict*` in each project's `.git/info/exclude`. `.gitignore` stays the project's own.

### 3.4 `.megaignore` ownership and migration (without re-syncing)
- **Write rule**: the rig writes `<unit>/.megaignore` when the effective set changes, and only if the file's current set still equals
  `megaignore_written_set`. A file that differs from that hash was edited elsewhere: on the PC (MEGA carries it back) or by hand.
  It is not overwritten. One card offers "adopt into this unit's list" or "overwrite".
- **Migration** (s4, no write): parse the 12 root files and the 3 nested ones; nested lines become anchored lines of their unit. Then
  `ignore_add`/`ignore_remove` are taken per unit as the difference against `ignore.default`.
- **Check**: `--check` rebuilds every file in memory and compares the two lists **by meaning** (normalised shape tuples, BOM
  stripped). All 12 units must be equal, apart from the listed widenings. `megaignore_written_set` = the current file's set, so
  nothing is written and MEGA moves nothing.
- **Rollout of a change**: a change of the global list later rolls out **one unit at a time**. The next unit waits until the previous
  one is `Synced` with no new transfers beyond the expected ones (MEGA) or its resync went clean (rclone). The 3 nested files are
  removed by their unit's first write.
- `rig/README-mega-sync.md` steps 2-4 are replaced by the panel; its node_modules section moves to `docs/OPERATOR.md`.

### 3.5 Secrets
**Hard exclude for third-party storages**: every rclone storage added from the panel is third-party; the owner's existing MEGA via
MEGAcmd is not. A rclone unit never carries a name matching the secret registry's shapes (`rigcore.common.secretmask` names and
`/var/lib/rig/secret-files-are-narrow.json`): `.env`, `.env.*`, `*.env`, `*.key`, `*.pem`, `id_*`, `keys.md`. A unit may opt in per
pattern. The opt-in shows in red on the Sync tab and is recorded in `actions.log`.

**Where every secret lives**

| Secret | Where | Protected by | Read by | Backup (`rig-backup.d/app-host.toml`, class secret) |
|---|---|---|---|---|
| storage credentials, OAuth tokens | `/etc/rig/rclone/rclone.conf` (105) | rclone config encryption | transient rclone units | yes (replaces the `/opt/stacks/rclone`, `/root/.config/rclone` rows) |
| rclone config password | `/etc/credstore.encrypted/rclone-config` (105) | `systemd-creds` host key | `LoadCredentialEncrypted=` of the transient units only | yes |
| systemd-creds host key | `/var/lib/systemd/credential.secret` (105, 0400) | file mode | PID 1 | yes (restic seals it; restoring needs both) |
| git tokens | `/etc/credstore.encrypted/git-<host>-<user>` (105) | `systemd-creds` | `GIT_ASKPASS` helper of `rig-projects clone/fetch` | yes |
| files-access password | `/etc/credstore.encrypted/files-access` (105); derived: shadow of `projects`, `/etc/rig/files.htpasswd` (bcrypt) | `systemd-creds` / hashes | `access-show`, sshd, the WebDAV container (htpasswd ro) | yes |
| MEGAcmd session | `/root/.megaCmd` (105) | file mode | `mega-cmd-server` | no (as today); restored by the panel's MEGA login (G10) |
| the verb's ssh key | `/var/lib/review-server/rig-projects-key` (109, 0600) | file mode | review-server | `rig-backup.d/panel.toml` secret list |

A secret travels browser -> panel only on the TLS listener (:8100), RSA-encrypted when it fits one block (`docs/OPERATOR.md:43-49`).
Panel -> VM 105 goes on the **stdin** of the forced-command ssh session, never argv. Each new door adds its case to
`tests/tier2/test_settings_secret_clear.py`. Transfer units get `InaccessiblePaths=/etc/credstore.encrypted /etc/rig/files.htpasswd
/root /var/lib/systemd/credential.secret`.

## 4. The sync service

### 4.1 No network rc
- **Transfers** (copy, sync, bisync, size) run as **CLI jobs in transient units**:
  `systemd-run --unit=rig-projsync-<unit>-<n> -p RuntimeMaxSec=<timeout> -p MemoryMax=1G -p LoadCredentialEncrypted=rclone-config:...`
  `-p ProtectSystem=strict -p ReadWritePaths=<unit dir> /var/lib/rig-projsync /var/cache/rig-rclone -p InaccessiblePaths=...`
  `rclone <op> --config /etc/rig/rclone/rclone.conf --password-command "cat $CREDENTIALS_DIRECTORY/rclone-config"`
  `--cache-dir /var/cache/rig-rclone --use-json-log --stats 10s --stats-log-level NOTICE --log-file /var/lib/rig-projsync/runs/<unit>/<n>.jsonl`.
  Every path is explicit (`--config`, `--cache-dir`, bisync `--workdir /var/lib/rig-projsync/bisync/<unit>`), so `ProtectHome` and
  `$HOME` do not matter.
- **Config** (the Storages form): an `rclone rcd` started on demand as a transient unit, on a **unix socket**
  (`--rc-addr unix:///run/rig-projsync/rc.sock`, directory 0700 root, `RuntimeMaxSec=900`), so a secret goes in a request body, not
  argv. It is reached only by the verb, which allows a fixed method list: `config/providers`, `config/create`, `config/update`,
  `config/delete`, `config/listremotes`, `operations/fsinfo`, `operations/about`, `operations/list`. Nothing listens on the network.
  Whether rcd accepts a unix-socket `--rc-addr` on v1.75 is checked in s6. If it does not, `rclone config create|update
  --non-interactive --continue --state --result` runs with `/proc` `hidepid=invisible` for the unit (`ProtectProc=invisible`), and the
  secret is passed by the verb only.
- **The verb** `rig-projects` (VM 105, forced command on its own key, separate from sk-run's):
  - `clone`, `fetch`, `init-git`;
  - `secret-set` (stdin);
  - `storage-*` (the socket session);
  - `job-start`, `job-status`, `job-stop` (`systemctl show/stop` + the last stats line);
  - `megacmd-list`, `megacmd-add`, `megacmd-pause`, `megacmd-enable`, `mega-login` (stdin);
  - `megaignore-write`, `perms <unit>`;
  - `oauth-start`, `oauth-relay`;
  - `access-apply`, `access-rotate`, `access-show`.
- **The scheduler** is `rigcore.projsync` on CT 109 (`rig-projsync.timer`, 5 min). It keeps a queue: one job per unit, 2 at once.

### 4.2 Operations
- pull/push = `copy --update` (never deletes); backup = `sync` to the target with `--backup-dir <target>/.versions/<date>`.
- bisync =
  - `--check-access` (an `RCLONE_TEST` placed on both sides at init: an empty or unmounted side aborts);
  - `--max-delete <max_delete_pct>` (10; rclone's default is 50);
  - `--resilient --recover`;
  - `--resync-mode newer` (a resync keeps the newer copy, never a blind side);
  - `--backup-dir1 <root>/.rig-sync-backup/<unit>/<date>` and `--backup-dir2 <far parent>/.rig-sync-backup/<unit>/<date>`
    (every overwritten or deleted file is kept; pruned after `sync_backup_days`, default 14);
  - `--conflict-resolve path1 --conflict-loser num` (path1 = the server tree keeps the name; only the far side's copy is renamed `.conflictN`);
  - `--compare` from `operations/fsinfo`;
  - `--filters-file`.
  A changed filters file sets `needs_resync`, and the Sync tab shows the resync dry-run before the owner presses it.
- bisync is offered only when `fsinfo` shows modtime precision or a hash shared with the local disk. rclone's MEGA backend has
  neither, so MEGA two-way stays on MEGAcmd. That follows from data, with no provider names in code.
- Init preflight: `size` of the far path with filters must fit in VM 105's free space minus `sync_disk_reserve_gb` (10), and the
  refusal names both numbers. After each inbound run comes `rig-projects perms <unit>`.

### 4.3 The canonical tree: a lease
- **Lease** = `<root>/.rig-leases/<unit>.json`. The dot-directory is shared by both hosts, never a project, never synced. It is created
  with `O_EXCL` (safe on NFS v3) and holds `{holder, host, run, taken, expires}`.
  - A sync takes it for its whole run (`expires` = `timeout_min` + 5 min, `run` = the transient unit).
  - A rig writer takes it for its write (10 min).
  - It is broken only when expired or, for a sync holder, when `job-status` says the run is gone.
- **Who takes it**: every writer above enters one context manager, `rigcore.common.treelease.held(project)`. The writers are
  `merge/finish.py:503`, `taskclose.py:158`, `taskwrite.py:174-181`, `pageactions.py:343`, `split.py:842` and `scout.py:899`
  (via `split.commit_files`). There is no single git runner to put it in (four exist, 1). A test greps for git
  `add|commit|merge|checkout|reset` against a canonical root outside the context manager.
- **Waits**:
  - A writer that meets a sync lease does not wait. The merge pass retries on its next pass; a panel write answers 409 with the
    seconds left.
  - A sync that meets a writer lease waits up to 2 min, then requeues.
- **Writers that cannot take a lease**: code-server's read-write bind, the app containers (`storage/`, `bootstrap/cache/`), a room
  whose worktree is gone (hooks fail open, `memory: room-outlives-its-tree`), and serv1's pushers and rig-ship (rig repo only).
  They are covered three ways:
  - their paths are in the hard or `[when artisan]` excludes;
  - the rig repo is never bisynced;
  - anything else is a change bisync sees: next run, or a conflict whose loser is renamed and whose overwritten version is in the
    backup dir.
- Rooms write only `.worktrees/` (outside every unit), so a live room never blocks a sync. A sync never runs git; inbound edits
  land as uncommitted changes, as MEGA's do today.

### 4.4 Conflicts and notices
- New `.conflictN` files make one card per unit (`send_card:sync_conflict`, `ring: sound`): keep server / keep far side / keep both.
  The answer runs a move or delete through the verb and is carried out by the next run.
- `projsync_failed` rings after 3 failed runs in a row or 24 h without success. Success and progress are silent; the morning summary
  gets one line per unit in trouble. MEGAcmd units feed the same rules from `mega-sync`/`mega-sync-issues`.
- Both keys are added to `rigcore.common.noticerules.RULES` (`docs/OPERATOR.md:329-351`).

## 5. Panel pages

- **Add project** (extends `projectnew`; preview, then create with the confirm digest):
  - *From git* (`clone`; optional mirror line in `mirror-sync.conf`).
  - *Upload*: an empty project plus its SFTP/WebDAV path; "Done" runs `perms` and `init-git`.
  - *From a storage*: preflight, `copy`, `init-git`.
  - *MEGA folder*: `mega-mkdir`, then the generated `.megaignore` first, then `mega-sync`.
  - A project inside `libs/`/`components/` joins the container's unit.
- **Storages**:
  - Types and fields come from `config/providers`. The renderer honours `Hide`, `Advanced` (folded), `Required`, `IsPassword`/`Sensitive`
    (through the secret door), `Examples`, `Exclusive`, and each option's `Provider` filter (comma list, `!` negation) against the
    chosen provider.
  - `config/create {nonInteractive, obscure}`. Each returned `State`/`Option` question is rendered by the same renderer and answered
    with `config/update {continue, state, result}`. No per-provider code; a test asserts no provider name in the module.
  - **OAuth**: when the state machine asks for `config_token`, its help names the exact command, `rclone authorize "<type>" "<base64
    options>"`. `oauth-start` runs exactly that, with `--auth-no-open-browser`, as a transient unit with `RuntimeMaxSec=600`. The panel
    shows the URL; the owner signs in; the browser fails on `127.0.0.1:53682/?...`; the owner pastes that address. `oauth-relay`
    replays it to the listener on 105, and the printed token goes into `config/update` unseen. If the owner uses his own Google client,
    it must be "In production": an app in "Testing" gets refresh tokens that expire after 7 days.
  - MEGA via rclone: user + password (no OAuth), used for pull/backup only.
  - "Test" runs `list` depth 1 + `fsinfo`. "Delete" is refused while a unit uses the storage.
- **Unit Sync tab**: kind, mode, schedule, target; the list with its effective result and three translations; the secret opt-ins
  (red); Run now / Dry run / Resync; last result; conflicts; progress. MEGAcmd units: pair state and issues, Pause/Enable.
  `rig_owned` units are read-only.
- **Settings > Sync ignore**: the global list, its diff against `ignore.default`, reset, and the rollout state.
- **Settings > MEGA account**: `mega-login` through the secret door (G10).
- **Access**: SFTP `sftp://projects@192.168.1.247/`, WebDAV `https://files.local/`, the username, "Show" and "Rotate".
  - "Show" reuses the IDE key's reveal door: :8100 only, uncached, the one answer `mask_known` leaves alone (`docs/OPERATOR.md:1693-1710`).
  - `actions.log` records "shown" without the value. Owner decision 2026-11-25 (replacing Q8b): "Show" needs https only, no panel password.
  - Client notes: WinSCP; a Windows WebDAV drive needs the homelab CA trusted.

## 6. SFTP + WebDAV

- **Account and sshd**: account `projects` (system uid, `nologin`, home `/srv/files`).
  `/etc/ssh/sshd_config.d/50-projects.conf` holds `Match User projects`:
  `ChrootDirectory /srv/files`, `ForceCommand internal-sftp`, `PasswordAuthentication yes`, and no TCP forwarding, agent, X11 or
  tunnel. `sshd -t` runs before the reload.
- **The chroot and bindfs**: `/srv/files` is root:root 0755. Each exposed project `<id>` is a **bindfs** mount
  `/opt/data/projects/<id> -> /srv/files/<id>` with `--force-user=projects --force-group=projects --create-for-user=root
  --create-for-group=root --chmod-ignore --chown-ignore -o allow_other`.
  - Every file appears owned by the account, so it is writable whoever owns it on disk (root, 10001, 33).
  - New files land root-owned with the tree's default ACL.
  - A client's chmod is ignored, so uploads cannot create the 0600 trap.
  - An idmapped bind was considered (util-linux 2.41 supports it) and rejected: a mapping is one-to-one, so files of 10001 or 33 would
    stay other-only.
  - Rig directories, the rig repository and `.worktrees` are never mounted (Q6). The mounts are `.mount` units that
    `access-apply` writes from the registry.
- **WebDAV**: a compose stack `files` (image `rclone/rclone` pinned by digest) on the traefik `proxy` network, **no published port**.
  It runs `serve webdav /data --htpasswd /htpasswd --vfs-cache-mode writes --vfs-cache-max-size 2G --cache-dir /cache`.
  - Binds: `/srv/files:/data:rslave` (bindfs mounts made later are visible), `/etc/rig/files.htpasswd:/htpasswd:ro`, and a volume for
    `/cache`.
  - The route `Host(files.local)` on :443 with the homelab cert goes through the writer that owns `dynamic.yml`.
- **Exposure**: LAN only. No FTP. A VPN later if ever (Q7).
- **Rotate** (one verb call): 24 random chars to credstore, shadow (`chpasswd -e`) and htpasswd, then the WebDAV container is
  restarted.
- `project-dir-perms-guard` and `shared-perms-guard` take their project list from `projectlist` (not the tuple at
  `project-dir-perms-guard:35`).

## 7. Who installs what

| Piece | Installed by | A fresh install gets it by |
|---|---|---|
| rigcore modules (`projectsource`, `projsync`, `treelease`, panel pages, settings keys) | rigcore installer via rig-ship (`rig/rig-ship:479-481`) | rigcore install |
| `rig-projsync.timer/.service` (109) | rig-ship 109 list; enabled by **G6** | oh-provision (units from the mirror) |
| `rig-projects` verb, transfer and oauth helpers, perms guards (105) | rig-ship 105 list | app-host installer (**G4**) |
| the verb's key and `authorized_keys` line | app-host installer (**G4**) | same |
| rclone binary (pinned version, sha256) | `rig-update rclone <ver>` (**G8**, same backup/verify/rollback as other components) | app-host installer calls it |
| `bindfs` package | app-host installer apt list (**G8**) | same |
| sshd drop-in, `/srv/files` | rig-ship 105 list (`/etc/ssh/sshd_config.d/`); `RUN_ON_WRITE` runs `sshd -t` + reload | app-host installer |
| `projects` account, bindfs mounts, htpasswd, credstore entries | `rig-projects access-apply`, run by `RUN_ON_WRITE` after a ship and by the panel's Access "Enable" | app-host installer runs `access-apply --if-enabled` |
| `files` WebDAV stack | rig-ship rule for rig-owned stacks on 105 (**G7**); `RUN_ON_WRITE`: `docker compose up -d`; digest moved by `rig-update image files` | app-host installer |
| traefik route | the `dynamic.yml` writer, called by `access-apply` | same |
| `sync/ignore.default` | rig-ship (data, 109 rigcore package data) | rigcore install |
| storages, units, schedules, MEGAcmd pairs, MEGA login | the panel through the verb (owner's choice) | the panel |
| projects-root layout (exports, serv1 NFS mount unit, mp0, CT 109 binds, `mega-cmd.service` `RequiresMountsFor=`) | `rig/rig-layout` (**G9**): `install` for a fresh rig, `move`/`rollback` for this migration | `setup.sh add projects-root --apply` calls `rig-layout install` |
| kontrl/vicus/other compose files reading `${PROJECTS_ROOT}` | `app-stacks/` via **G7**; sk-run writes each stack's `.env` | app-host installer + sk-run |
| removals (`/opt/stacks/rclone`, its backup rows, `rclone/*` keep, aliases later) | the `retired` list (**G5**) + `rig-backup.d` change via rig-ship | - |
| backup rows for the new secrets | `rig-backup.d/app-host.toml` via rig-ship | same |

Gaps from the sister design: **G4** (`setup.sh add app-host` is manual) and **G5** (rig-ship never removes), plus its `RUN_ON_WRITE`.
New here:
- **G6**: rig-ship enables a new unit listed in an `ENABLE_ON_CREATE` table (today it prints the command, `rig/rig-ship:1113-1117`).
- **G7**: rig-ship ships `app-stacks/<stack>/` to `/opt/stacks/<stack>/` on 105 (today a manual prefix, `:372`).
- **G8**: a `rig-update rclone` component and the app-host package list.
- **G9**: `rig/rig-layout`.
- **G10**: MEGA login from the panel (today a manual restore step, `app-host.toml:95`).
Each gap is a step shipped before the step that needs it.

## 8. The rename window (with the kit rename)

### 8.1 Together or apart
Phase A (the root) and phase B (this repo `free-llm` -> `free-llm-studio`, step 1 of
`docs/TASKS/proposed/rig-repo-2026-10-23-...`) go in **one window**, with gate A between them. Both stop MEGAcmd, restart CT 109,
regenerate `rig.conf` and recreate the canvas, so doing them together pays for that once. The core's rename (`free-llm-core` ->
`free-llm`, step 2) is a **later window**: during the alias release `free-llm` still resolves to the agent repo (Q3).

### 8.2 Target layout
- VM 105: `/opt/data/projects`; for one release, bind `/opt/data/projects -> /opt/data/cloud/mega/Domains`. A bind, not a symlink:
  same inodes, so MEGAcmd's pairs and `realpath` see no change. The alias is a `.mount` unit; `mega-cmd.service` gets
  `RequiresMountsFor=/opt/data/cloud/mega/Domains`, so MEGAcmd never starts against an empty alias directory (an empty sync root is
  how deletions spread).
- Export `/opt/data/projects` to 192.168.1.152.
- serv1: `/mnt/pve/projects` (same options), `mp0: /mnt/pve/projects,mp=/mnt/projects`.
- CT 109: `/mnt/projects`; binds `/mnt/projects -> /opt/data/projects` and, for one release, `/mnt/mega` and
  `/opt/data/cloud/mega/Domains`. `rig.conf`: `PROJECTS_ROOT=WORKSPACE_ROOT=/mnt/projects`,
  `APP_HOST_PROJECTS_ROOT=/opt/data/projects`.
- rigcore: defaults switched, plus `PROJECTS_ROOT_WAS = ("/mnt/mega", "/opt/data/cloud/mega/Domains")`, read by VIEW_ROOTS and
  `WORKTREE_ROOT_WAS`. A prune never drops a tree registered under an old spelling (`rig-worktree-gc:285`: 9 of 13 were rejected
  that way). (Q2 offers one spelling instead.)

### 8.3 Steps (`rig/rig-layout move`, idempotent, journaled; `--check` / `--apply` / `--rollback`)
Before the window: G4-G10 and s1-s4 shipped. `--check` on three hosts changes nothing. A fresh `rig-backup`. `qm snapshot 105` and
`pct snapshot 109` (thin; ~96G free in the pool). The stray `stupefied_franklin` identified. Baselines recorded: `mega-sync`,
`git worktree list --porcelain` per project, md5 of 20 files, `docker ps` on 105/109.

Phase A:
1. **Quiesce.** Autodispatch off and wait for 0 live rooms. Then **stop and mask, recorded in the journal**:
   - 109: `oh-telegram`, `agent-canvas`, `review-server`, `code-server`, `rig-autodispatch.timer`, rig timers that read the tree;
   - 105: `mirror-sync`, `projects-root-watch`, `app-vendor-guard`, `shared-perms-guard`, `project-dir-perms-guard`,
     `mega-revert-watch`, `sk-worktree-gc`, `rig-apphost-gc`, `app-stacks-backup`, `rig-backup`, `sk-follow-demos`, `sk-serve-expire`
     timers, the 12 containers, then `mega-cmd`;
   - serv1: `rig-mega-mount-guard`, `rig-vhost-nfs-guard`, `rig-nfs-stall-proof`, `rig-apphost-guard`, `rig-guest-trim`,
     `litellm-usage-push`, `rig-carry-tools`, `provider-request-carry`, `litellm-config-backup`, `model-audit`, `rig-health-daily`,
     `rig-health-morning`, `rig-hv-pull`, `rig-backup` timers;
   - `pct shutdown 109`, then **stop + mask** the mount unit (no bare `umount`: the guard would start it again within 60 s).
2. **VM 105.**
   - Assert `/opt/data/projects` is empty and on the same device as the old root.
   - `rmdir /opt/data/projects && mv -T /opt/data/cloud/mega/Domains /opt/data/projects`.
   - Create the alias mount point and its mount unit, and the `mega-cmd` drop-in.
   - Exports, then `exportfs -ra`.
   - Rewrite `rig-notify.conf`, `rig-backup/config.toml`, `secret-files-are-narrow.json` and `.gitconfig` `safe.directory`
     (old entries kept for the release).
   - Stacks' `.env`.
   - Start `mega-cmd`: 10 pairs `Running` at the old paths.
3. **serv1.**
   - The new mount unit replaces the old one, which stays masked until s11.
   - `pct set 109 -mp0 ...`.
   - The pve drop-in, `rig-mega-mount-guard` and `rig-vhost-nfs-guard` baseline (`vers=3`): their targets come from `rig.conf`
     after s2.
   - `pct start 109`.
4. **CT 109.** Binds, `rig.conf`, `rig-stack-env`, recreate `agent-canvas`, `oh-telegram`, `code-server`; units; canvas `gitconfig`.
5. **Git.** Per project, `git worktree repair` over every registered path in the new spelling: 90 old-root and 6 `/mnt/mega` `.git`
   files. The 2 `/workspace` and 9 slot registrations are untouched. Gate: no old-root path in any `git worktree list --porcelain`,
   and no new `prunable`.
6. **Gate A** (8.4), then unmask and start everything stopped in step 1, from the journal.

Phase B (its own task, same window): rename the kit directory and the MEGA remote folder. **The `free-llm` pair is re-pointed once**:
`mega-sync --delete`, `mega-mv /Domains/free-llm /Domains/free-llm-studio`, then `mega-sync /opt/data/projects/free-llm-studio
/Domains/free-llm-studio`, with the 8.6 proof. The root symlinks `AGENTS.md`, `PLAN-*.md` and `README-mega-sync.md` are re-pointed
(data in `rig-layout`). `KIT_DIR` is set everywhere. Gate B, then autodispatch on.

### 8.4 Gate A checklist
- MEGA:
  - `mega-sync`: 10 `Running`/`Synced`, issues = baseline;
  - `mega-transfers` empty after 10 min;
  - sample md5 equal.
- Mounts: the canvas is healthy (`/workspace/.keepme`); `findmnt` shows `/mnt/projects` and `/opt/data/projects` on 109.
- Services:
  - `rig-root-sane` passes;
  - the panel (`https://127.0.0.1:8100`) lists every project;
  - `sk-run` brings up kontrl and vicus at `*.local`.
- One room end to end on a small project: a worktree under `/opt/data/projects/.worktrees`, a slot, a merge under the lease.
- `rig-worktree-gc --dry-run` deregisters nothing.
- The grep test finds no old literal outside the alias list.
- Every masked unit is unmasked (journal empty).

### 8.5 Rollback (`rig-layout rollback`, from the journal)
Data is never copied, so a rollback is renames and config.
1. Stop and mask as in step 1.
2. Stop the alias mount unit and **`rmdir` the alias mount point**.
3. `mv -T /opt/data/projects /opt/data/cloud/mega/Domains`, then `mkdir /opt/data/projects`.
4. Restore every `.bak` (exports, mount units, `109.conf`, `rig.conf`, units).
5. Unmask and start.
After step 5 of 8.3, a reverse alias (`/opt/data/projects` bound over the old root) keeps the repaired registrations valid until
`git worktree repair` runs again. The s3 fixture test runs `apply` then `rollback` and asserts the fixture tree and config are
identical. Last resort: the two snapshots.

### 8.6 MEGAcmd pairs to the new path (s10, after the window)
Per pair, smallest first (auctia), while it is `Synced` with no issues: `mega-sync --delete <ID>` (files untouched), then
`mega-sync /opt/data/projects/<unit> <remote>`. Files should pair by fingerprint (size + mtime + CRC; `mv -T` kept mtimes).
**Proof per pair**: `mega-transfers` stays empty, no new debris, and the remote file count is unchanged. A pair that transfers
stops the step, and that unit stays on the alias. When all have moved, s11 drops the aliases.

## 9. Steps

v1/v2 split per Q1. The recommended v1 is marked v1. The proof budget is cheap checks per step and one heavy proof per batch; tests
run in the 109/105 slots only.

| Step | v | Ships | Installed by | Tests / proof |
|---|---|---|---|---|
| g | v1 | G4, G5, G6, G7, G8, G9, G10 (G4/G5 shared with the toolchain design) | rig-ship, setup.sh | per-gap tests; `--parity` |
| s1 | v1 | retire `/opt/stacks/rclone` + its backup rows + `rclone/*` keep; permission fixes for the secret-shaped files (task line in the report) | G5 `retired`, rig-ship | `docker ps -a`; modes |
| s2 | v1 | one reader per host for the root (absorbs the 2026-10-22 literals task); `PROJECTS_ROOT_WAS`; compose files read `${PROJECTS_ROOT}` | rig-ship, rigcore, G7 | `test_one_place_per_path` over host scripts and compose; md5 parity |
| s3 | v1 | `rig/rig-layout` install/move/rollback | repo tool, `setup.sh add projects-root` | fixture apply + rollback identity; `--check` on 3 hosts |
| s4 | v1 | units + projects model, import, ignore format + translators + `--check`, `lines` kind, Settings > Sync ignore | rigcore | per-shape fixtures (MEGA scratch pair, rclone `--dry-run`), BOM, refusals; 12/12 equal by meaning |
| s5 | v1 | **window**: phase A + phase B | `rig-layout move` | 8.4 |
| s6 | v1 | verb + key, credstore, `treelease` in all six writers, sources *git* and *upload*, MEGA folder, MEGA login | rig-ship, G4, rigcore | lease tests + grep test; secret-clear cases; one clone, one upload |
| s7 | v1 | backup: `rig-backup` (restic) to a repository on an rclone remote, configured in the panel | rig-backup.d, rig-ship | one backup + restore-verify |
| s8 | v1 | Access: SFTP (account, bindfs, chroot), Access page, rotate/show | rig-ship, `access-apply` | upload: the container reads the file; root/10001-owned file editable; dot-dirs invisible; client chmod ignored |
| s9 | v2 | Storages page, OAuth (spike first), sources *from a storage*, pull/push/backup jobs, scheduler, Sync tab, notices | rigcore, rig-ship, G8 | form from a recorded providers JSON; no provider names; one Drive + one SFTP storage. **Built 2026-10-25** (`projstore.py`, `projjobs.py`, `rigcore.panel.storages`, `/storages`): tests on a recorded providers JSON; live on VM 105 with a scratch `local` storage only (encrypted config, rcd on a unix socket, one pull as a transient unit); Drive + SFTP left to the owner (task `rig-panel-2026-10-25-storages-live-proof-...`). Deviations: the scheduler is `rig-projsync.timer` on VM 105, not CT 109 (the jobs, the registry copy and the clock are there; no 5-minute ssh poll); its notices go through VM 105's rig-notify, so `noticerules.RULES` gets no key; the rcd is per verb call, not a 15-minute unit |
| s10 | v2 | WebDAV stack + route; bisync on one canary unit (non-MEGA), then 7 clean days; MEGAcmd pairs to the new path (8.6) | G7, rig-ship | conflict -> card -> resolution; max-delete abort; per-pair zero transfers. **Built 2026-10-25**: WebDAV is written by `access apply` (`projwebdav.py`, no G7 needed), LAN allow-list on the TLS route; bisync with `BISYNC_CANARY = 1`; conflict -> card -> resolution and the max-delete abort proven by tests, one live resync dry run on the scratch storage; 8.6 is `rig/rig-mega-repoint` (`check` run live: 10 pairs, 9 to re-point, the kit's left to rig-rename-kit), NOT applied. The writers' side of the lease (4.3) is a task (`rig-core-2026-10-25-rig-writers-take-the-tree-lease`), required before a second bisync unit |
| s11 | - | next release: drop aliases and old mount units; then the core rename window | G5, `rig-layout` | grep: zero old literals outside history |

Each rule this introduces goes into `docs/OPERATOR.md` in the step that ships it: the lease, `.git` never synced, no secrets in the
ignore list, the secret hard-exclude, and `rig_owned` units.

## 10. Review answers

| Finding | Answer |
|---|---|
| B1 serv1 timers, mount guard | Taken (8.3 step 1); confirmed at `rig-mega-mount-guard:12,325`. Wider list from the live timer table: `rig-vhost-nfs-guard`, `rig-nfs-stall-proof`, `rig-apphost-guard`, `rig-guest-trim`, `rig-hv-pull`, `rig-health-morning` added. |
| B2 rollback | Taken (8.5); the s3 fixture runs rollback. |
| B3 sync units | Taken (3.1). Measured **15** files, not 12: 12 at roots (incl. `.stacks-devtools`) + 3 nested inside pairs; all imported. |
| M1 lease in the one git runner | Taken as a lease, but **there is no single runner**: `taskstore.py:66`, `endfacts.py:15`, `split.py:748`, raw subprocess in `taskwrite.py:174-181`. The lease is one context manager every writer enters, and a grep test enforces it (4.3). The full writer list and the writers that cannot take it are handled in 4.3. |
| M2+M3 no network rc | Taken: transfers as CLI transient units. Config over an on-demand **unix-socket** rcd with a fixed method list rather than `config create` argv, because argv shows a secret in `/proc`; the CLI path is the fallback. Secrets table in 3.5. |
| M4 explicit dirs | Taken (4.1). |
| M5 write rights | Taken: **bindfs** over an idmapped bind, because an idmap is one-to-one and files owned by 10001/33 would stay other-only (6). |
| M6 WebDAV container | Taken (6). |
| M7 translator | Taken (3.3): any-type shape, normalisation, refusals, `!` check, BOM, comparison by meaning, `[when <file>]` sections. |
| M8 last-written hash | Taken (3.4). |
| M9 secrets | Taken (3.5). Live findings confirmed; keys.md is now 0640. |
| M10 bisync | Taken (4.2, 3.4). |
| M11 backup | Taken (3.5 table). |
| M12 OAuth | Taken (5). |
| Minor: inventory | Taken (2). The containers are **12**, including a stray `stupefied_franklin`. |
| Minor: `RequiresMountsFor`, phase B pair once, reveal door, wait times | Taken (8.2, 8.3, 5, 4.3). |
| v1 scope | As an open question (Q1); the owner's WebDAV and rclone sources stay planned as v2 (9). |

## 11. Відкриті питання власнику

1. **Обсяг першої версії.**
   - (a) Усе одразу, як вирішено: rclone-джерела, Storages, WebDAV, bisync.
   - (b) v1 = перейменування, джерела «з git» і «завантажити», MEGA-папки через панель, SFTP і бекап через restic у сховище rclone.
     Потім v2 = Storages і rclone-джерела, WebDAV, bisync.
   **Рекомендую (b).** v1 закриває переїзд і доступ до файлів із найменшим ризиком. v2 лишається в плані (s9-s10), а в панелі
   видно, що він буде.
2. **Одна назва кореня на 109.**
   - (a) Як вирішено: `/mnt/projects` + bind `/opt/data/projects`.
   - (b) Лише `/opt/data/projects` на обох хостах.
   **Рекомендую (b):** зникнуть дві назви, через які prune відкидав реєстрації. `/mnt/projects` можна лишити як зручний bind.
3. **Одне вікно для кореня і `free-llm` -> `free-llm-studio`**, а ядро -> `free-llm` окремим пізнішим вікном. **Рекомендую так**
   (причина в 8.1).
4. **`.env` у синхронізації з MEGA.**
   - (a) Нести всюди: `.env` з ПК перепише серверний.
   - (b) Лишити теперішні винятки kontrl/vicus/components як доповнення юнітів, видимі в панелі.
   **Рекомендую (b)** на міграції, далі перемикаєте по юніту.
5. **Секрети в сторонніх сховищах** (Google Drive, S3...).
   - (a) Жорстко не передавати ключі й `.env`, з дозволом по юніту (червоним).
   - (b) Передавати все.
   **Рекомендую (a).**
6. **Що відкривати через SFTP/WebDAV.**
   - (a) Увесь корінь.
   - (b) Лише зареєстровані проєкти, без `.worktrees`, `.shadow-git`, бекапів і репозиторію рига.
   **Рекомендую (b).**
7. **Доступ ззовні.**
   - (a) Лише LAN.
   - (b) VPN пізніше.
   **Рекомендую (a).** Порти назовні не відкривати.
8. **Кнопка «показати пароль».**
   - (a) Як ключ IDE: без пароля панелі вона відкрита всій LAN.
   - (b) Вимкнена, доки в панелі не встановлено пароль.
   **Рекомендую (b).**
9. **Хто перемагає в конфлікті bisync.**
   - (a) Сервер лишає ім'я, копія з далекої сторони перейменовується в `.conflictN`, і приходить картка.
   - (b) Новіша версія.
   **Рекомендую (a):** злиті роботи кімнат ніколи не затираються мовчки, а ваша правка лежить поруч і в backup-dir.
10. **Старі облікові дані MEGA для rclone** (`.env` відкритим текстом і сесія в `rclone.conf`). Видалити в s1, а MEGA за
    потреби додати через панель. **Рекомендую так.**
11. **Типові налаштування:** bisync кожні 15 хв, бекап щодня о 03:30, `max_delete` 10 %, резервні копії перезаписаних файлів 14 днів.
    **Рекомендую так**, усе змінюється в панелі.

## 12. Owner's answers (2026-10-25)

1. Scope: the smaller v1 (b) - the root rename, sources "from git" and "upload", MEGA folders from the panel, SFTP, the global ignore list, backup through
   restic into an rclone storage; v2 right after: rclone sources and Storages, WebDAV, bisync.
2. One root name: `/opt/data/projects` on both hosts (b).
3. One window for the root and `free-llm` -> `free-llm-studio`; the core -> `free-llm` in a later window.
4. `.env` with MEGA: today's exclusions stay, visible in the panel, switchable per unit (b).
5. Secrets never go to third-party storages; a per-unit opt-in shown in red (a).
6. SFTP/WebDAV expose registered projects only (b), LAN only (a); the "show password" button works over https only; no panel password is needed (owner decision 2026-11-25, replacing b).
9. Conflicts: the server copy keeps its name, the far side's copy is renamed and a card is raised (a).
10. The old rclone MEGA credentials are deleted in s1.
11. Defaults accepted: bisync every 15 min, backup daily 03:30, max_delete 10 %, overwritten files kept 14 days.
Implementation starts after the toolchain-packs s0-s5 land (both touch sk-run/proj-test and the host scripts' root literals).
