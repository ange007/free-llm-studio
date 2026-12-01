# free-llm and free-llm-studio update themselves from release tags (design, rev. 2, 2026-10-25)

Status: DESIGN ONLY, read-only on code and hosts. Task:
`docs/TASKS/proposed/rig-repo-2026-10-25-free-llm-and-free-llm-studio-update-themselves-from-release-tags.md`.

- **Rev. 2** takes in the independent review's verdict, "revise; the core architecture stands". Every finding is answered in the last
  section, "Review 1 (2026-10-25) and answers".
- **The main change: ONE execution host.** Every install, the operator's and the updater's, runs on serv1 under one lock, one journal and
  one record. WSL `rig-ship` becomes a thin client.
- **The scope of v1 is cut.** What is deferred is listed in section 11.

This design waits for the rename (`rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm`).
- **studio** is this repo: today `free-rig.git` / `~/Domains/free-llm`.
- **core** is the gateway repo: today `free-llm.git` / `~/Domains/free-llm-core`.
- Paths and mirror names come from rig.conf keys.

*Measured* means read on the hosts or in the code on 2026-10-25, at `installed` = `33b93331`. *Estimate* means the step that names it
measures it.

Owner answers that bind this design (2026-10-25):
- **Source:** GitHub releases for everyone, plus the rig's own mirror in `/srv/git` on VM 105, so an update works offline.
- **Default:** a card says "an update is ready". The rig fetches and verifies a new tag itself, and installs only when the owner presses
  the button, or in a window the owner set, with no live room.

## 0. What exists (measured)

| piece | where | what it already does | what it lacks |
|---|---|---|---|
| `rig/rig-ship` (2935 lines) | WSL checkout | Ships a **diff** `base..sha` of `devtools-stacks/` and `core/` through one table to 4 hosts, in 6 phases: plan, check, stage, write, verify, record. Has a journal, a flock, a dead-man for dispatch, and `--rollback` (builds the commit; files it created are removed by hand) | It runs from a workstation and assumes a person reads its output (section 5.4). It has no versions |
| `rig-update` (2541 lines) | serv1 | For litellm, images, ollama and the OS: backup, wait for idle, update, verify, automatic rollback, notify. Has `Lock` (`/run/rig-update.lock`), `wait_idle`, `history.tsv`, `--force-fail`, and `Host` (pct, qemu guest agent) | No studio or core component |
| `rig-hv-pull` | serv1, every 30 min | Pulls `installed` with `git archive --remote`. Installs 1 file, `litellm-usage-push`, which rig-ship's serv1 table also owns | It is a second installer, retired first (s0) |
| rigcore / modelplan installers | CT 109, LXC 104 | Release directories (5 kept), an atomic symlink, `--rollback`. Live: rigcore -> `f41f41d5cc60`, modelplan -> `97efbc51959c` | — |
| `rig/rig-layout` | WSL -> hosts | Per-host journal of steps, each with its undo. `run_steps` **records after acting** (171-183). Quiesce and unquiesce | Must take the install lock (section 5.3) |
| `rig-backup` | every host, restic | `run`, `restore --in-place`, manifests. `forget --group-by host,tags` (838, 1091); `stale_groups` (1003) flags a (host, tags) group older than 36 h | A fixed `pre-update` tag (finding 5) |
| `rig-stack-env` | CT 109 kit checkout | Every ship runs it to make each stack's `.env` follow rig.conf. It **never recreates agent-canvas** | Runs from the MEGA-synced checkout |
| panel cards | `rigcore/panel/inbox.py` | `inbox_answer(extra=)` takes non-task cards (`pack_ready`) | Card kinds `update_*` |

**Hosts (measured, read-only):**

| host | git | python | root free | RAM available | reaches |
|---|---|---|---|---|---|
| serv1 | 2.47.3 | 3.13.5 | 71 GB | 8 GB of 30 | 109 and 104 by `pct exec`; 105 by the qemu guest agent (`qm guest exec 105 -- hostname` answered). Its ssh key on 105, `free-rig-pull`, is forced to `git-upload-archive /srv/git/free-rig.git`. The operator reaches serv1 by ssh from WSL (used for this design's reads) |
| CT 109 | 2.47.3 | 3.13.5 | 24 GB | 9.5 of 12 | nothing it can install on |
| LXC 104 | 2.47.3 | 3.13.5 | 16 GB | 3.5 of 6 | nothing |
| VM 105 | 2.47.3 | 3.13.5 | 17 GB | 7.8 of 10.6 | holds the mirrors: `free-rig.git` 150 MB (branches `installed`, `main`); `free-llm.git` 11 MB, 0 tags |

Facts that shape the design:
- **No version tags.** The repos have no version tag, and no host knows its version.
- **serv1 is the only machine that reaches every guest.**
- **Nothing installs from CT 109's kit checkout.** It is MEGA-synced and dirty (62 porcelain lines).
- **The contract has no single version.** It is per file, and the rig's and the core's `docs/contract.md` disagree: usage.json is v2 in one
  and v1 in the other.
- **rig-ship's table names about 490 targets** (serv1 ~61, 109 ~188, 104 ~162, 105 ~82), plus about 60 drop-ins, the panel assets, two
  installer releases, the baked stacks and CORE_PIN.
- **Only 3 of rig-ship's 32 remote call sites carry bulk data:** two tar pipes into the stage directory, and the bundle to CT 109. Every
  write reads the staged copy on the target host.

## 1. Versioning

**Tags.** Annotated, SSH-signed tags `vMAJOR.MINOR.PATCH`, one channel (stable).
- **Resolved once.** A tag resolves **once** to one 40-hex commit. Every later step uses that sha, never the name.
- **Immutable.** The fetch never force-updates a tag. A tag that moved upstream is reported as an attack signal.

**What each part of the number means:**
- **MAJOR:** the contract level changes, or the topology changes.
- **MINOR:** features and additive contract fields.
- **PATCH:** fixes only.
- v1 carries no migrations: `cut` refuses a release that has any (section 6).

**Release manifest:** `release.toml` at each repo root, written in the release commit.

```toml
product  = "free-llm-studio"           # or "free-llm"
version  = "0.4.0"
contract = 1                            # core: the level it serves; studio: the level of the core it pins (checked at cut)
core     = "v0.3.2"                     # studio: the core tag core/ is pinned to (core.pin gains a `tag` line)
engine   = { writes = 1, reads = [1] }  # host-mode journal/CLI schema this release's rig-ship writes and can read (finding 4)

[[post]]                                # steps rig-ship only prints today; the updater runs them inside quiesce (finding 1)
role = "devtools"                                    # one key per line: TOML has no `;`
enable = "room-tool-audit.timer"
[[post]]
role = "devtools"
recreate = "agent-canvas"                             # between rooms: quiesce guarantees none is live
[[post]]
role = "devtools"
restart = "some-daemon.service"

side_effects = ["rig-apphost-gc-deep"]   # RUN_ON_WRITE / KEY_PAIRS jobs this release triggers, acknowledged (section 5.2, table)
```

**Release notes:** the annotated tag's message, which is the `CHANGELOG.md` section since the previous tag. An offline mirror carries the
notes. The core keeps `core/CHANGELOG.md`; studio gets one.

**Cutting a tag.** `rig/rig-release` in studio and `tools/release` in core. The shared code (semver, describe, verify, the version-file
schema) lives in `core/lib/release.py`.

```
rig-release cut --candidate [patch|minor|major]      sign a tag on a suite-green, UNSHIPPED descendant of installed (or on installed)
rig-release publish vX.Y.Z                           after the candidate was installed here through the updater: push to GitHub + release notes
rig-release withdraw vX.Y.Z                          a candidate that failed: refs/rig/withdrawn/vX.Y.Z on the mirror; never offered; its number is skipped
```

`cut --candidate` runs these checks and refuses on any one:
1. **Tree and suite.** The tree is clean. HEAD is `installed` or a descendant of it. The operator's last full suite for this tree is green.
2. **No migrations.** `migrations/` is empty, as v1 requires.
3. **The plan (finding 1).**
   - It runs `rig-ship --plan-only <candidate> --from <previous tag>`: a new pure mode with no host. It gives the plan's refusals, and the
     `post_actions` hints with every planned write assumed done.
   - Any refusal fails the cut. That covers a baked Dockerfile or compose file, an unknown file, a data file in bin, and a
     `MANUAL_PREFIXES` row.
   - Any hint fails the cut unless a `[[post]]` entry covers it: "enable this unit", "needs --restart-units", or "agent-canvas needs
     `up -d --force-recreate`".
   - Any `RUN_ON_WRITE` / `KEY_PAIRS` trigger fails the cut unless `side_effects` lists it.
4. **Contract (studio only).** `core.pin` names the commit of a verified core tag, and that tag's `contract` equals the release's
   `contract`.
5. **Two versions (finding 11).** The two-version test passes (s4).
6. **Engine.** `engine.writes` is in the previous tag's `engine.reads` (finding 4).

Then it writes `release.toml` and the CHANGELOG, commits `release 0.4.0`, runs `git tag -s`, verifies the tag against the installed
allowed-signers file, and pushes the tag to the mirror only. Order when both repos change: the core first, then `rig/core-pin v0.3.2`, then
the studio.

**The dogfood path (finding 2).** A candidate is installed on this rig **through the updater**: a real diff, not a record-only run. Only
then is it published to GitHub. A failed candidate is withdrawn and its number is skipped. Users see only published tags, which have
already been installed by this path once.

## 2. A version file on each host

**Where.**
- **The truth is serv1's record:** `/var/lib/rig-release/installed.json`. It is written atomically by the one engine. Its fields:
  - `commit`, the 40-hex sha;
  - `tree`;
  - `tag`, or null for an operator commit;
  - `applied_as`, the rollback commit when one was shipped;
  - `previous`;
  - the engine;
  - `pre_update_snapshots`.
- **Guests get a copy for display:** `/var/lib/free-llm/version/<product>.json` on every host the product installs to. It holds the same
  fields plus `role` and `installed_at`.
- **A guest file is never an input to an install** (finding 6). The base of every ship comes from serv1's record, or from a verified tag.

**How it relates to `installed`.** The record step does all of the following, and only after VERIFY:
- writes serv1's record first;
- writes the guests' version files;
- moves the mirror's `installed`, and `main` (fast-forward only, as `record()` does today), over the guest agent:
  `git update-ref refs/heads/installed <new> <old>`, which compares against the old value;
- moves CT 109's kit checkout.

The record names the **tag's commit, or the old commit after a rollback** (tree-equal to `applied_as`), never the rollback commit itself.
`--parity` compares **trees**: `record.tree == installed^{tree} == every version file's tree`.

**An operator commit** records `describe` = `0.4.0+5.g1a2b3c4d`. The updater offers no tag older than the record's commit.

**Bootstrap.** There is no tag before s8 has proven the path. The first published tag is `v0.1.0`, cut after s8 (finding 4).

## 3. Compatibility (v1: one number, checked at cut)

- The core's `release.toml` carries `contract = N`.
- `core/docs/contract.md` gets a table: "level N = usage.json v?, guard.json v1, health.json v2, model-watch v2, these endpoints". s1 fixes
  this table once, which also settles the usage.json v1/v2 disagreement.
- The studio's copy of `contract.md` becomes a pointer to `core/docs/contract.md`.
- **Who refuses.** `rig-release cut` refuses a studio release whose pinned core has another level. That is the only check in v1. On a
  studio rig the core arrives with the studio release that pins it (Q1). Runtime readers keep the per-file `version` checks they already
  have.
- **Deferred.** A `reads` range and consumer registration (for split installs) are deferred; see section 11.

## 4. Fetching and tag verification

```
GitHub (published tags) ──release-fetch (VM 105)──> /srv/git/<repo>.git ──git fetch (serv1, read-only key)──> /var/lib/rig-release/src/*.git
                                                    ▲
                    this rig: rig-release pushes candidate tags here; the thin client pushes operator commits to refs/rig/candidate
```

**`release-fetch` on VM 105.**
- A timer with `OnActiveSec=` + `OnUnitActiveSec=6h` (finding 10), plus on demand.
- It runs `git fetch upstream 'refs/tags/v*:refs/tags/v*'`: tags only, no `+`.
- The upstream is rig.conf `RELEASE_UPSTREAM_<PRODUCT>`. Empty means mirror-only, which is this rig until publication.
- Offline, everything after this works from the mirror.

**serv1's work clones** are bare clones of studio and core, about 160 MB.
- A fetch needs `git-upload-pack`.
- 105 gets a forced-command wrapper, `rig-git-read`: read-only, `git-upload-pack` / `git-upload-archive`, for the listed release mirrors
  only.
- This **reverses the decision written in `rig-hv-pull`'s docstring**: "never `git-upload-pack` ... for no benefit over `archive`". The
  benefit now exists: tag objects and their signatures, plus the history that the diff and the ancestry check need. It is still read-only
  and still one key. This is open question Q2.

**Verification.**
- **The command:** `git -c gpg.format=ssh -c gpg.ssh.allowedSignersFile=/etc/free-llm/allowed_signers verify-tag <tag>` on serv1.
- **What it requires:**
  - an annotated tag;
  - the tag name equals `release.toml`'s version;
  - the tag resolves to one 40-hex sha;
  - for studio, `core.pin` is the commit of a verified core tag;
  - the tag is not under `refs/rig/withdrawn/`.
- **The trust root.** `/etc/free-llm/allowed_signers` is laid on serv1 by a host installer, never through rig-ship. rig-ship refuses any
  table row that maps into `/etc/free-llm/` (finding 6), with the same kind of guard as `data_in_bin`.
- **Key rotation** is deferred: the owner re-runs `rig-release trust add` by hand.

**What the owner does once:**
1. Create a signing key on the workstation (`ssh-keygen -t ed25519 -f ~/.ssh/free-llm-release`), not on MEGA.
2. Add it to GitHub as a signing key.
3. Run `rig-release trust add <pub>`, which lays allowed_signers on serv1 through the host installer and prints the fingerprint to
   confirm.
4. Keep an offline copy of the private key.

## 5. The update flow

### 5.1 One execution host

**Everything that installs runs on serv1 (finding 3):**

| who | how |
|---|---|
| updater | `rig-update studio <tag>` on serv1, from the panel request or by the operator over ssh |
| operator ship | WSL `rig/rig-ship <sha>` is a **thin client**. (1) The local self-check, as today. (2) `git push origin <sha>:refs/rig/candidate`. (3) `ssh root@serv1 rig-ship-host <sha40> --from-record [--dry-run\|--yes] [--json]`: output streams back, the exit code passes through. (4) On 0 or 8, the workstation half: `git fetch`, the main checkout's `reset --mixed installed`, refresh and heal. These are the functions that exist today, moved into `rig/rig-sync-local` |
| `rig-ship-host` (serv1, a table target) | Validates a 40-hex sha. Fetches `refs/rig/candidate` and checks that it **is** that sha. Adds a detached worktree at the sha in the work clone. Runs **that worktree's** `rig/rig-ship` in host mode under the one lock. This matches today's trust: WSL runs the shipped commit's own rig-ship with root reach. The operator's ssh key is the authentication |
| rig-layout, rig-mega-repoint (when it lands), rig-update's other components | Take the same lock. A WSL tool holds it through `ssh root@serv1 rig-lock hold <who>`, which keeps an `flock` open for as long as the ssh session lives |

**The lock.**
- One file, `/run/rig-update.lock`: rig-update's existing `Lock`, now taken by rig-ship-host too.
- `flock` dies with its holder. That is a natural lease: no TTL, no stale unit, no `--collect` problem. This **drops rev. 1's
  `systemd-run` lock**.
- `rig-lock status` names the holder: pid, who, and since when.

**One journal:** `RIG_SHIP_STATE_DIR=/var/lib/rig-release/ship` on serv1. Pending files of a failed ship live there, and only there.

**One base:** serv1's record (section 2). A WSL clone's local `installed` is a cache. The thin client fetches `origin` before and after,
and refuses when its HEAD lacks `origin/installed`.

### 5.2 Steps of `rig-update studio <tag>`

```
check -> preflight -> quiesce -> backup -> install -> post list -> verify + scoped soak -> record
                         │  (dead-man re-armed per phase)          │
                         └──────── on failure after the first write: undo post list, ship the old tree (old engine), verify, record old
```

1. **check.**
   - Fetch and verify the tag (section 4), and resolve it to its sha.
   - The tag is newer than the record's version, and its commit descends from the record's commit.
   - The engine rule: the record's `engine.reads` contains the tag's `engine.writes`.
2. **preflight.** Read-only:
   - every host answers;
   - free disk on `/`: at least 2 GB, or 3x the stage size;
   - serv1 memory pressure;
   - `rig-ship --dry-run` from the record (live md5 == base blob, pending files): drift refuses with the list;
   - the lock is free;
   - **an unfinished record** from an exit 8 is completed first (record-only).
3. **quiesce.**
   - **Stop new rooms.** `rig-autodispatch.timer` is stopped behind the dispatch dead-man, as rig-ship does today.
   - **Re-arm per phase (finding 7).** The updater re-arms the dead-man at the start of every phase, and every 10 min inside `wait_idle`,
     with the helpers in `rigship_journal`.
   - **Hand-started rooms.** A marker `/run/rig-update/installing` (with a deadline) on 109. The bridge's room start and the panel's start
     endpoints refuse while it is present; that code is s8.
   - **Wait for idle.** `wait_idle`: no running room, then one gateway drain, bounded by `--wait` (default 60 min). On timeout: dispatch
     starts again, nothing is written, and the card says "waiting for N rooms" (Q4).
   - **Why not `dispatch.mode`:** the owner's setting has no dead-man.
4. **backup (finding 5).**
   - `rig-backup run --tag pre-update` on each host in the release's roles. **One fixed tag**, so one (host, tags) group per host, kept by
     the existing `--keep-daily 2`.
   - `stale_groups` exempts `pre-update`.
   - The snapshot ids go into `history.tsv` and serv1's record.
5. **install.**
   - The tag worktree's `rig-ship <sha> --from <record commit> --yes --json`, in host mode (5.4). Its phases are logged and copied to the
     panel's status block.
   - In-process, the rig-ship that runs is the tag's. **The updater itself** (`rig-update`, `rigguests.py`, serv1 targets) may be replaced
     by the ship. The running process keeps its loaded code, and the rollback runs the old worktree's rig-ship (finding 8).
6. **post list.** The tag's `[[post]]` entries run in order, inside quiesce. Each one is journaled with its undo:
   - enable / disable;
   - restart / restart;
   - recreate / recreate.
7. **verify.**
   - rig-ship's VERIFY, unchanged: md5 read-back, baked containers, Tracebacks, the panel's `/api/now`, gateway liveliness, CORE_PIN, the
     release links.
   - The version files are read back.
   - **`rig-update status --json` exits 0 and parses (finding 8).** It proves the updater still runs after it was replaced.
8. **soak (finding 9).** `updates.soak_min` (default 10) watches:
   - **only** the units whose files the ship wrote (from its `written` list), and those restarted by the post list;
   - plus the panel `/api/now` and gateway readiness;
   - no new failed state and no new Traceback in those units.
   - It is **not** rig-wide: an unrelated failing unit neither blocks nor rolls back an update.
9. **record** (section 2).
   - Then dispatch starts again and the marker is removed. A history row is written, and the card is resolved silently; the daily summary
     says it.

**Exit 8** (VERIFY passed, the record failed), as an explicit policy (finding 1):
- **No rollback:** the code is proven.
- **Retry:** the record is idempotent and is retried 3 times, 30 s apart.
- **Still failing:**
  - serv1's record already holds the new commit, because it is written first;
  - the card `update_record_failed` names the failed steps (mirror `installed`, CT 109 checkout, stack-env, a version file) and rings once;
  - the next updater run, or the next thin-client ship, finishes the record in preflight before anything else.
- **Never "finish by hand".**

### 5.3 Automatic rollback (finding 4)

**Where `ship()` stops today (measured, `rig-ship` ~2363-2480).**
- It rolls back by itself only a **write failure that printed a STAMP**, and only on that host (~2396-2410).
- A write failure with no STAMP leaves the files written.
- So does a failure of the modelplan or rigcore installer, `baked-files sync`, the CORE_PIN write, `daemon-reload`, a restart,
  `litellm-reload`, a detached run, or a key pair: the files stay written, and the journal lists them.

**The updater's rule:** any failure after the first write (ship exit 1 or 7, a post-list failure, verify, soak) runs these steps.

1. **Undo the post list** in reverse, from its journal.
2. **Build `rb`.** `rig-ship --rollback` builds `rb`: tree = the old commit's tree, parent = the failed sha. It runs in the **old** commit's
   worktree.
3. **Remove what the failed run created.** The updater removes, automatically, exactly the files the serv1 journal says the failed run
   *created* (`host_begin.targets[].created`, only those that are on a host). This is the step rig-ship leaves to a person today.
4. **Ship `rb --from <failed sha>`** with the **old engine**: the old commit's rig-ship, which has host mode, because tags exist only after
   s8.
   - Each target is either written (live == failed blob -> `ok`) or never reached (live == old == rb blob -> `already`). So a stop at any
     point in `ship()` is covered by the same plan.
   - The installers are re-laid at `rb` (content equal to old), CORE_PIN goes back to the old pin, and the baked context `.bak` is restored
     and synced again.
   - The restarts follow rig-ship's own rules.
5. **Verify** with the same VERIFY, then a short soak of the same units.
6. **Record the old commit, not `rb`.**
   - serv1's record and the version files name the **old commit**, with `applied_as: rb` and `rolled_back_from: <tag>`.
   - The mirror's `installed` was never moved.
   - Parity compares trees, so `rb` and the old commit are equal.
   - The rigcore and modelplan release links carry `rb`'s sha12. Their content is the old one, and the record lists the label.
7. **Mark the tag.** It is marked failed on this rig; on the owner's rig it is withdrawn. The card is `update_failed` and rings once.
8. **If the rollback's verify fails:** stop. Dispatch stays off behind the dead-man; the card is `update_stuck` and rings urgently. It gives
   the `pre-update` snapshot ids and `rig-backup restore --in-place` per component, and nothing more is automatic.

**The engine rule.** `engine.writes` / `engine.reads` in `release.toml`. An engine change is expand/contract:
1. One release learns to read journal v2 while still writing v1.
2. The next release writes v2.

The updater refuses A -> B when A cannot read what B writes. `cut` refuses the same. The first tag is cut after s8, so every tag has host
mode.

**What cannot be rolled back, and how it is handled:**

| state | why not | handling |
|---|---|---|
| LiteLLM's Postgres schema | prisma migrations run forward only | not in studio or core tags. `rig-update litellm` owns it, with its own dump and restore |
| gateway policy files written by the new planner (`config.yaml`, `providers.yaml`) | the new code writes them as it runs | expand/contract, proven by the two-version test (s4); `pre-update` snapshot |
| settings store, bridge `state.json`, task store refs | written by running code | same |
| contract files on 104 | consumers read them at once | a level change is MAJOR; `cut` checks the pair |
| rebuilt baked images | the old image is gone | the rollback ship restores the context `.bak` and runs `baked-files sync`: slow, but reversible |
| `RUN_ON_WRITE` rig-apphost-gc `--deep` | it deleted caches, images and retired files on 105 | not undone; rebuilt on demand (time, not data). Must be listed in `side_effects`; the card names it |
| `RUN_ON_WRITE` rigpack-validate | it built pack images | leftovers, collected by the next gc |
| `RUN_ON_WRITE` canvas-worker-profiles, oh-hooks-apply | they regenerate canvas files from the trigger file | **undone by re-run**: the rollback ship writes the trigger file back, and the job runs again with the old input |
| `RUN_ON_WRITE` rig-projects access apply | it applies the SFTP account, mounts and the sshd drop-in | re-run by the rollback with the old code. **Whatever the old code does not know** (a new mount, a new account) **stays**. Listed in `side_effects`; the card names it |
| `KEY_PAIRS` (rig-projects key + `authorize`) | a key made on 109, a forced-command line on 105 | **stays**. The old code ignores an extra authorized line; the rollback removes nothing there. Listed in `side_effects` |
| `[[post]]` recreate of agent-canvas | containers recreated | undone by a recreate with the old `.env`, inside quiesce |
| migrations | — | none in v1: `cut` refuses them |

### 5.4 rig-ship host mode (the hard part)

**Run the tag's own rig-ship, from a verified worktree on serv1.** No new installer program. It already has:
- `Transport.on_hv`, which runs serv1, 109 and 104 locally;
- `RIG_SHIP_STATE_DIR`;
- `CORE_PIN_REPO` / `CORE_PIN_MAIN`.

**Seams:**

| # | today (measured) | host mode |
|---|---|---|
| a | source: the checkout rig-ship sits in; `self_check` | a detached worktree of the verified sha in serv1's work clone; the self-check passes as it is |
| b | base: the local `installed` branch | `--from-record`: serv1's record commit (finding 6: never a guest file). `base_table_resolver` (1065-1078) `exec`s **the base commit's rig-ship as root**. That base is now always a commit serv1 itself recorded after a VERIFY, or a verified tag, so it was already trusted to run as root |
| c | lock and journal on the operator machine | serv1's `flock` and journal (5.1) |
| d | core check against `~/Domains/free-llm-core` | `CORE_PIN_REPO` = the verified core work clone, `CORE_PIN_MAIN` = the verified core tag's sha |
| e | `HOSTS` hardcodes 109, 104, 105 and serv1 | roles from rig.conf through `rigguests.ROLES`. The table has **no hypervisor role** today, so s5 adds one (`local`). Each role gets a route: local, pct, qm or ssh |
| f | VM 105 by ssh with the operator's key | the guest agent for the short scripts (29 of the 32 call sites). **Staging on 105 reads its own mirror:** `git -C /srv/git/<repo>.git archive <sha> -- <paths> \| tar x -C $S`. The stage md5 check against the blob stays |
| g | record: branch, push, `main`, the main checkout (`record_refusal`, which **refuses in a bare work clone**), bundle, stack-env from MEGA | `--record hosts`: serv1's record, the version files, `update-ref` of `installed` and `main` (fast-forward only) in the 105 mirror over the guest agent, the bundle to CT 109 from the work clone, `rig-stack-env` fed from the worktree. `record_refusal` and the main-checkout code are **not called** in host mode: they move to the thin client's local half |
| h | `confirmed()` | the thin client asks locally, then passes `--yes`; the updater always passes `--yes --json` |
| i | — | `--plan-only` (for `cut`): pure plan + hints, no host |
| j | — | a guard that refuses any table row into `/etc/free-llm/` |

Size: *estimate* ~350 changed lines in rig-ship; the plan, check, stage and write logic is untouched. The thin client and `rig-ship-host`
are small new files.

## 6. Migrations (v1: none)

`cut` refuses a release whose `migrations/` holds a step. State changes in v1 must be **expand-only**: the new code reads old state, and the
old code tolerates the new state. The two-version test (s4) enforces this.

The journaled runner is deferred, along with the `rigjournal.py` extraction. When it comes it must **record before acting**. That is new
behaviour: `rig-layout.run_steps` (171-183) acts, then records.

## 7. Surfaces (v1)

**Console (serv1).**
- `rig-update studio status|check|notes [vX]|update vX [--dry-run]|rollback`.
- `rollback` goes to `previous` through the same flow. On the console only, `previous` may be an untagged operator commit.

**Panel: a card and a status block** (the full Updates page is deferred).
- **Status block** on the Now page:
  - installed, from serv1's record, plus per-host agreement;
  - latest verified;
  - the last run and its phase;
  - **the watcher's heartbeat** (finding 10): stale after 5 min is shown red.
- **Card:**
  - `update_ready` (group `decide`, silent; actions `install_now`, `skip_version`, `later`), fed through `inbox_answer(extra=)` like
    `pack_ready`;
  - `update_failed` rings once;
  - `update_stuck` rings urgently;
  - `update_record_failed` rings once.

**Transport, with no inbound key.**
- serv1 writes `/var/lib/review-server/updates.json` into 109 through `pct exec` stdin. It includes `watch_at` for the heartbeat.
- The panel writes `/var/lib/review-server/update-request.json`.
- `rig-update-watch.timer` on serv1 reads the request every minute. The timer uses `OnActiveSec=` + `OnUnitActiveSec=1min`, not
  `OnCalendar` alone (finding 10).

**What a request may ask (finding 6):**
- `check`;
- `install <tag>`, only for a **verified, published, non-withdrawn tag newer than the record**;
- `rollback`, only when `previous` is a **verified tag**. An untagged previous commit is never offered from the panel.
- No downgrade, no force flag, no free arguments.
- Each request carries a nonce, which serv1 keeps in `/var/lib/rig-release/nonces` and refuses to use twice. The panel's own auth guards
  the endpoint that writes the file.

**Owner window (kept, minimal; Q3).**
- The setting `updates.window` (owner TZ through `rigcore.common.clock`).
- The watcher runs the same `install` path when:
  - it is inside the window;
  - a card `update_ready` is pending;
  - the version change is not MAJOR;
  - **no room is live at that moment**.
- There is no drain. A busy window is skipped silently.

## 8. Channels

Stable only in v1. Edge, as signed pre-release tags, is deferred.

## 9. The operator's flow afterwards

- **Iterate.** `rig/rig-ship <sha>` from a WSL worktree, the same command and options. It is now a thin client to serv1, with the same
  output and exit codes.
- **Release.**
  1. `rig-release cut --candidate minor` on a suite-green, unshipped descendant of `installed`.
  2. `rig-update studio vX` on serv1. This exercises the real user path with a real diff.
  3. `rig-release publish vX`.
  4. On failure, the updater has already rolled back; then `rig-release withdraw vX`, fix, and cut the next number.
- **rig-ship does not become "cut a tag + update" for every change.** That would add signing, the backup and the soak to every fix. The
  owner asked for a faster loop.

## 10. Implementation steps (v1)

Proof budget: a cheap proof per step, heavy live proofs only in s6 and s8.

| step | what | files | cheapest convincing proof | risks |
|---|---|---|---|---|
| s0 | **Retire `rig-hv-pull` now.** Its one file is already a serv1 row of rig-ship's table | `host-scripts/rig-hv-pull*`, `rig-retired.conf`, table | `--parity` clean; no `rig-hv-pull` timer on serv1; `litellm-usage-push` md5 == installed | none: the file's other installer exists |
| s1 | **DONE 2026-10-26 (rig side; core copy filed as task `free-llm-core-2026-10-26-contract-md-carries-the-level-table`).** One contract level + its table; the usage.json v1/v2 disagreement settled; the studio's copy becomes a pointer | core `docs/contract.md`, `release.toml`; studio `docs/contract.md` | a test: every producer's `version` matches the level table | a reader that checked the wrong number shows up |
| s2 | **DONE 2026-10-26 (rig side: `rig/releaselib.py` stands in for `core/lib/release.py`, task `free-llm-core-2026-10-26-release-lib-and-tools-release`).** `release.toml` + record/version schema + `core/lib/release.py` + `rig-release describe`; `rig-ship --plan-only` | `core/lib/release.py`, `rig/rig-release`, `rig/rig-ship`, tests | fixture repo: semver, describe, a moved tag refused; `--plan-only` on a commit that adds a unit prints the enable hint, and on a baked Dockerfile the refusal | none on hosts |
| s3 | **DONE 2026-10-26 (`rig/rig-release`, `rig/releasecut.py`; core `tools/release` in the same task; `trust add` writes the local allowed-signers file, laying it on serv1 waits for the host installer; no tag cut; `cut` refuses until s4 exists).** Signing: `trust add`, `cut --candidate` with every refusal of section 1, `withdraw`, `publish` (GitHub part inert until publication) | `rig/rig-release`, core `tools/release`, the allowed-signers host installer | fixture: each refusal fires (dirty, not a descendant, migrations, an uncovered hint, an unlisted side effect, contract mismatch, engine); a signed tag verifies on serv1, an unsigned one fails. **No real tag is cut** | the owner's key handling |
| s4 | **The two-version test** (finding 11): the previous tag's state readers (settings store, bridge state, gateway policy files, contract files) run against fixtures the candidate wrote, and the candidate's readers against the previous fixtures | `tests/two-version/` + `tests/mutation/`, each in a slot run of its own by `cut` | a planted field removal fails it, and the other version's reader must refuse what the writer stopped writing; an additive field passes; a producer whose own source stops writing its artifact (or never runs) leaves the other version's reader reporting that it could not read - `tests/mutation/` | the fixture coverage decides its worth |
| s5 | serv1's read access (`rig-git-read` on 105), the work clones, a `hypervisor` role in `rigguests.ROLES`, `rig-ship-host`, `rig-lock` | `app-host-scripts/rig-git-read`, `host-scripts/rigguests.py`, `host-scripts/rig-ship-host`, `host-scripts/rig-lock` | from serv1, `git fetch` of the mirror works; push and shell are refused; `rig-lock hold` then a second hold is refused, and killing the ssh releases it | reverses rig-hv-pull's key decision (Q2) |
| s6 | **rig-ship host mode + thin client** (seams a-j), the shared flock, the serv1 journal, `rig-sync-local`; rig-layout takes the lock | `rig/rig-ship`, `rig/rigship_journal.py`, `rig/rig-sync-local`, `rig/rig-layout`, tests | (1) from serv1, `--dry-run` and `--parity` equal WSL's. (2) **One real ship through the thin client** that writes on **105 over the guest agent with local-mirror staging**, plus **104** and **109**, with `--record hosts`: version files, the mirror's `installed` and `main`, CT 109's checkout. (3) A **forced write failure on 105**: its host rollback and the pending list on serv1 | the biggest step: a wrong seam half-ships. Dry-run equality comes first, and the journal names every file |
| s7 | `rig-backup run --tag pre-update`, `stale_groups` exemption, snapshot ids returned | `host-scripts/rig-backup` | one tagged run per host; `forget` keeps one group; `stale_groups` silent for it | none |
| s8 | `rig-update studio`: check, preflight (engine, drift, unfinished record), quiesce (per-phase re-arm, marker with bridge and panel code), backup, install, post list, verify (+ `rig-update status --json`), scoped soak, automatic rollback (`rb`, old engine, created-file removal, tree-equal record), exit-8 policy | `host-scripts/rig-update`, `oh-telegram/bridge.py` (marker), `rigcore/panel/...` (marker), `rigship_journal.py` | **heavy, once, on the live rig, with two proof tags that are withdrawn afterwards.** The release must be **non-trivial**: one modified file per host (serv1, 109, 104, 105), a created file, a **new unit** enabled by `[[post]]`, one **rigcore module**. Run 1: **force-fail at install after the second host** -> the rollback ships `rb`, the created file is gone, the parity trees are equal, the record names the old commit. Run 2: **force-fail at verify**, the same. Run 3: the clean install; the soak passes | a new tool installing live. Quiet hour, operator watching, proof tags never published |
| s9 | Panel: `update_*` cards, the status block with the heartbeat, the request file with allowed actions and the nonce store, `rig-update-watch.timer` (OnActiveSec) | `rigcore/panel/updates.py`, `inbox.py`, the Now page, `host-scripts/rig-update-watch.*` | panel-smoke on a fixture `updates.json`; a press writes a request that the watcher picks up within 1 min; a replayed nonce and a downgrade request are refused; a stopped watcher shows red within 5 min | the request file is a control surface: the allowlist + nonce + panel auth |
| s10 | The owner window (minimal) | `rig-update-watch`, `settings.py` | a window 5 min ahead with a pending proof tag installs; with a live room it is skipped and silent | — |
| s11 | First published release: `v0.1.0` of the core, then studio, cut as candidates and installed through the updater; OPERATOR.md rules (release, record, one execution host, lock) | `docs/OPERATOR.md`, `CHANGELOG.md` | `rig-update studio status` shows `v0.1.0` agreed on every host; `--parity` clean | — |

s0-s4 do not touch the engine and can go first. s5 and s6 make the one execution host. s7 and s8 make the flow. s9 and s10 add the
surfaces. s11 releases.

## 11. Deferred from v1 (the review's cut list, accepted)

- The edge channel.
- Key rotation.
- The migrations runner and the `rigjournal.py` extraction (v1: `cut` refuses migrations).
- `from_min`, `irreversible`, the security ring.
- Window auto-install **with a drain**. The minimal window stays because the owner asked for a window explicitly; see Q3.
- The core-only `free-llm update`: it belongs in the core repo, with a task there.
- The console wrappers on 109.
- The full Updates page.
- The contract `reads` range and consumer registration.

## 12. Open questions for the owner

| # | question | options | recommendation |
|---|---|---|---|
| Q1 | On a studio rig, does the core update only through studio releases? | **yes, studio pins the core** / the core updates by itself within the contract | **yes**: one engine and one drift check; a core fix reaches the rig as a studio PATCH within minutes |
| Q2 | May serv1's read key fetch (`git-upload-pack`), not only archive? This reverses the "never upload-pack" choice in `rig-hv-pull`'s docstring | **yes, read-only, the release mirrors only** / bundles over the guest agent | **yes**: tag signatures and the history the diff needs come only through a fetch; still read-only, still one key |
| Q3 | Does v1 keep the owner window? The review proposed cutting it, but your answer names it | **keep it minimal: a window, no drain, skipped when a room is live, never MAJOR** / press-only in v1 | **keep it minimal**: it is your stated default, and it costs one small step (s10) |
| Q4 | "Install now" while rooms run? | **wait, bounded (60 min), then postpone with a card line** / pause the rooms and install / refuse | **wait**: never cut a live room |
| Q5 | Every install, including the operator's, runs on serv1, reached from WSL over the operator's existing ssh. Is that route acceptable as the standing install path? | **yes, the operator's interactive key, no key stored on a rig host** / keep WSL as a second execution host behind a leased lock | **yes**: one lock, one journal, one base; the alternative needs leases, heartbeats and three-way ref checks |
| Q6 | Signing key | **SSH ed25519, one key, on GitHub as a signing key** / GPG | **SSH**. Once: create the key, add it to GitHub, confirm the fingerprint |
| Q7 | First version number | **v0.1.0 for both, after s8** / v1.0.0 | **v0.1.0** |
| Q8 | GitHub releases from `rig-release publish` | **yes, after the repos are public** / tags only | **yes, after publication** |

## 13. Owner answers (2026-10-25)

- **serv1's read key:** it may fetch from the release mirrors, read-only (`git-upload-pack` on those repositories only). This reverses the
  "never upload-pack" choice in `rig-hv-pull`'s docstring, which goes away at s0.
- **One execution host:** yes. Every install runs on the rig's own updater (serv1 here).
- **No thin client program.** The owner asked why a thin client exists at all and whether it works for every user and OS. Answer and decision:
  - A user never needs one. A user updates from the panel's card, or with `rig-update studio` on the server. The panel is a browser page,
    so the user side is the same on every OS.
  - A developer's ship of an unreleased commit is two standard commands, available wherever git and ssh are (Linux, macOS, Windows):
    `git push <mirror> HEAD:refs/rig/candidate` and `ssh <updater host> rig-update studio --candidate <sha40>`. The updater does the
    verify, install, verify and rollback, and the record. A candidate install is the same flow as a release install, minus the signature
    check (owner-only, console-only).
  - So what section 5 calls the thin client shrinks to these two commands; `rig/rig-ship` on a workstation keeps only `--plan-only`
    and `--dry-run` (read-only previews) plus the workstation's own refresh after a ship (`rig/rig-sync-local`).
  - Nothing in the user path depends on WSL or on the operator's checkout.
- **Signing:** one SSH ed25519 key, added to GitHub as a signing key.
- **Core on a studio rig:** only together with studio (the release pins it). `free-llm update` is for core-only installs and belongs in the
  core repository.
- **Live rooms during an update (2026-10-26):** every update first sets the rig-wide room hold (the one `rig-layout quiesce` sets, task
  rig-host-2026-10-26-a-quiesce-waits-for-rooms-the-bridge-keeps-starting): no new room of any kind starts. An update that restarts the canvas
  or CT 109 then pauses the live rooms at their next step boundary and continues exactly those rooms after verify (or after the rollback);
  an update that touches neither leaves the live rooms running. This replaces "wait up to 60 min, then postpone" (Q4 of rev. 2).

## Review 1 (2026-10-25) and answers

The verdict was "revise". The core architecture stands: one engine on serv1, the tag's own rig-ship in host mode, signed tags, the mirror
on VM 105. The operator checked the live facts.

**HIGH**

1. **rig-ship assumes a person reads its output.** Accepted.
   - `cut --candidate` runs `rig-ship --plan-only` from the previous tag to the candidate. It refuses any refusal, and any human hint
     (enable, `--restart-units`, recreate agent-canvas) that a `[[post]]` entry does not cover.
   - The updater runs `[[post]]` inside quiesce, journaled with undo.
   - `RUN_ON_WRITE` / `KEY_PAIRS` triggers must be listed in `side_effects`. Each one is in the "cannot be rolled back" table, with what
     stays.
   - Exit 8 has an explicit policy: no rollback, 3 retries, a card, and completion in the next preflight; never "by hand" (sections 1,
     5.2, 5.3).
2. **Tagging only `HEAD == installed` makes the updater do record-only runs.** Accepted.
   - `cut --candidate` signs a suite-green, **unshipped** descendant of `installed`.
   - Candidates are installed here through the updater, then published; a failed candidate is withdrawn and its number skipped.
   - s8's proof release is non-trivial (a file per host, a created file, a new unit through `[[post]]`, a rigcore module). It force-fails
     at install after the second host, and again at verify (sections 1, 9, s8).
3. **Two installing machines share no journal or base.** Took the preferred fix: **one execution host.**
   - WSL `rig-ship` becomes a thin client: push to `refs/rig/candidate`, `ssh serv1 rig-ship-host <sha40>`, then the local half.
   - One `flock`. It dies with its holder, which replaces the `systemd-run` lock and its expiry and `--collect` problems.
   - One journal on serv1, which holds the pending list. One base, serv1's record.
   - rig-layout and rig-mega-repoint take the lock through `rig-lock hold` over ssh (section 5.1).
4. **Rollback is under-specified.** Accepted.
   - Measured where `ship()` stops: only a write failure with a STAMP rolls back, and only that host.
   - The rollback is `rb --from failed` for any failure after the first write. The classify rule makes every stop point one plan.
     Created files are removed from the journal; the installers, CORE_PIN and the baked context come back.
   - The record names the old commit (tree-equal), never `rb`; parity compares trees.
   - The old engine runs it. `engine = {writes, reads}` in `release.toml`, with expand/contract for engine changes; the updater and `cut`
     refuse an unreadable pair.
   - The first tag is cut after s8 (section 5.3).

**MEDIUM**

5. **A restic tag per update makes a group kept forever and a nightly stale notice.** Accepted. One fixed `pre-update` tag, exempt from
   `stale_groups`, with the snapshot ids recorded in `history.tsv` and serv1's record (s7).
6. **Trust gaps.** Accepted.
   - The base comes only from serv1's record or a verified tag. `base_table_resolver`'s `exec` therefore runs only code serv1 itself
     verified or recorded.
   - The tag is resolved once to 40-hex.
   - The request allowlist: a verified, published, newer tag, or a rollback to a tagged `previous`. No downgrade, no force, a used-nonce
     store.
   - A guard refuses any table row into `/etc/free-llm/`.
   - An untagged rollback is console-only (sections 2, 4, 5.4, 7).
7. **The dead-man is re-armed only inside `ship()`.** Accepted. The updater re-arms it at every phase, and every 10 min in `wait_idle`
   (5.2 step 3).
8. **The updater replaces itself.** Accepted. VERIFY runs `rig-update status --json`. The running process keeps its loaded code, and the
   rollback uses the old worktree's rig-ship (5.2 steps 5, 7).
9. **The soak must not be rig-wide.** Accepted. It watches only the units whose files were written, those the post list restarted, the
   panel and the gateway (5.2 step 8).
10. **Timer stall.** Accepted.
    - Every new timer (`release-fetch`, `rig-update-watch`) uses `OnActiveSec=` + `OnUnitActiveSec=`. The separate fix in progress covers
      the existing ones.
    - The watcher writes a heartbeat, `watch_at`, that the panel shows red after 5 min (sections 4, 7).
11. **The two-version test had no step.** Added as s4, run by `cut`.

**LOW**

- **No hypervisor role in `rigguests.ROLES`.** Added in s5 (seam e).
- **rig-layout records after acting.** True. Rev. 1 described it wrongly. The migration runner is deferred; when it comes, recording before
  acting is called out as new behaviour (section 6).
- **`record_refusal` refuses in a bare work clone.** Host mode does not call it; it moves to the thin client's local half (seam g).
- **`record()` also moves `main`.** Host mode fast-forwards `main` in the mirror too, through `update-ref` over the guest agent (section 2,
  seam g).
- **The marker needs bridge and panel code.** Named in s8, with its files.
- **s6's proof.** It now covers 105 over the guest agent with local-mirror staging, 104, 109, `--record hosts`, and a forced write failure
  on 105.
- **Q4 reverses the owner decision in rig-hv-pull's docstring.** Said in section 4 and Q2.
- **Retire rig-hv-pull now.** It is s0.

**CUT FROM V1.** All accepted (section 11), except the owner window: it is kept minimal (no drain, no MAJOR, skipped when a room is live),
because the owner's answer names it. Q3 asks the owner to confirm. The console verb stays as `rig-update studio` on serv1; the wrappers on
109 are cut.

## Appendix: sources

- `rig/rig-ship`: docstring 1-150; `TARGET_LISTS` 202-307; `RUN_ON_WRITE` / `KEY_PAIRS` 458-474; `classify` 985; `base_table_resolver`
  1065; `Transport` 1587; `ship_flow` 1883; `confirmed` 2213; `ship` 2279 (write rollback 2396-2410); `verify_and_record` 2491; `record`
  2632.
- `host-scripts/rig-update`: `Host` 129, `Lock` 1522, `wait_idle` 1575, `cmd_status` 1749, `cmd_litellm` 1820.
- `host-scripts/rig-backup`: 838, 1003, 1091.
- `host-scripts/rig-hv-pull`: docstring, `REF` 127.
- `host-scripts/rigguests.py`: `ROLES` 14-19.
- `rig/rig-layout`: `run_steps` 171-183.
- `rigcore/panel/inbox.py`, `packforms.py`; `rigcore/common/settings.py`.
- `docs/contract.md` and `core/docs/contract.md`.
- Hosts, read-only, 2026-10-25:
  - git, python, df and free on all four;
  - the `/srv/git` refs and sizes;
  - 105 `authorized_keys` (comments and forced commands only);
  - `qm guest exec 105`;
  - the release symlinks and CORE_PIN;
  - CT 109 checkout status;
  - `rig-update` history and timers.
