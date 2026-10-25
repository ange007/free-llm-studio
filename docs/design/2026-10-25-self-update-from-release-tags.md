# free-llm and free-llm-studio update themselves from release tags (design, rev. 1, 2026-10-25)

Status: DESIGN ONLY, read-only on code and hosts, awaiting the independent review the task's acceptance asks for. Task:
`docs/TASKS/proposed/rig-repo-2026-10-25-free-llm-and-free-llm-studio-update-themselves-from-release-tags.md`. It waits for the rename
(`rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm`). Names below are the new ones: **studio** is this
repo (today `free-rig.git` / `~/Domains/free-llm`), **core** is the gateway repo (today `free-llm.git` / `~/Domains/free-llm-core`).
Every path and mirror name comes from rig.conf keys, so the rename changes configuration and leaves this design alone.

*Measured* means read on the hosts or in the code on 2026-10-25, at `installed` = `33b93331`. *Estimate* means the step that names it
measures it.

Owner answers that bind this design (2026-10-25):
- **Source:** GitHub releases for everyone, plus the rig's own mirror in `/srv/git` on VM 105, so an update works offline.
- **Default:** a card says "an update is ready". The rig fetches and verifies a new tag by itself. It installs only when the owner presses
  the button, or in a window the owner set, with no live room.

## 0. What exists (measured)

| piece | where | what it already does | what it lacks for self-update |
|---|---|---|---|
| `rig/rig-ship` (2935 lines) | WSL checkout | It ships a **diff** `base..sha` of `devtools-stacks/` and `core/` to 4 hosts through one table, in 6 phases: plan, check, stage, write, verify, record. It has a journal, a lock, a dead-man for dispatch and `--rollback` | It runs only from a workstation (section 5.3). It has no notion of a version |
| `rig-update` (2541 lines) | serv1 `/usr/local/bin`, daily `status` timer 09:10 | It updates litellm, images, ollama and the OS. Each update runs **backup, wait for idle, update, verify, automatic rollback, notify**. It has `Lock`, `wait_idle` (rooms gate, gateway drains), `history.tsv`, `--force-fail` to prove rollback, and reaches every guest through `Host` (pct exec, qemu guest agent) | It has no studio or core component |
| `rig-hv-pull` | serv1, timer every 30 min | It pulls `installed` from the mirror with `git archive --remote` and installs **1 file** (`litellm-usage-push`) | It is a **second installer** of a target that rig-ship's table also owns for serv1 |
| rigcore / modelplan installers | CT 109, LXC 104 | Each keeps release directories (5 kept) with an atomic symlink swap and `--rollback`. Measured: rigcore -> `f41f41d5cc60`, modelplan -> `97efbc51959c` | Nothing |
| `rig/rig-layout` | WSL -> hosts | Keeps a per-host journal (`/var/lib/rig-layout/journal.json`) in which every applied step carries its exact undo. Has quiesce and unquiesce. Its `Host` takes a `--prefix` and `--run` answers for fixture tests | Nothing; its journal is the migration pattern |
| `rig-backup` | every host, restic | `run [--component C]`, `restore --in-place`, manifests in `/etc/rig-backup.d/`. CT 109 has 7 manifests | It has no tag that marks a pre-update snapshot (small flag) |
| `rig/state-backup*` | per-host installers | Self-contained installers with embedded md5s | Not part of the update path |
| `rig-stack-env` | CT 109 kit checkout | Every ship runs it to make each stack's `.env` follow rig.conf | It runs from the **MEGA-synced** checkout |
| `setup.sh` / `install.sh` | repo root | Fresh install: `setup.sh` detects and calls scripts; `install.sh` lays the gateway idempotently | Not part of the update path (a core-only `free-llm update` reuses `install.sh`, section 7.3) |
| panel cards | `rigcore/panel/inbox.py` | `inbox_answer(..., extra=)` takes non-task cards (`pack_ready` from `packforms.pack_inbox_cards`, group `decide`) | Card kind `update` |
| `dispatch.mode` | `rigcore/common/settings.py` | off / dry / on, read by rig-autodispatch on every tick | See 5.2: the update does not flip it |

**Hosts (measured, read-only):**

| host | git | python | root free | RAM available | reaches |
|---|---|---|---|---|---|
| serv1 (hypervisor) | 2.47.3 | 3.13.5 | 71 GB (22% used) | 8 GB of 30 | 109, 104 by `pct exec`; 105 by the **qemu guest agent** (`qm guest exec 105 -- hostname` answered); 105 by ssh only with key `free-rig-pull`, forced to `git-upload-archive /srv/git/free-rig.git` |
| CT 109 devtools | 2.47.3 | 3.13.5 | 24 GB (65%) | 9.5 GB of 12 | nothing it can install on |
| LXC 104 gateway | 2.47.3 | 3.13.5 | 16 GB (59%) | 3.5 GB of 6 | nothing |
| VM 105 app host | 2.47.3 | 3.13.5 | 17 GB (76%) | 7.8 GB of 10.6 | holds the mirrors: `free-rig.git` 150 MB (branches `installed`, `main`; 7 archive tags), `free-llm.git` 11 MB (**0 tags**) |

Facts that shape the design:
- **No repo has a version tag.** Locally there are only 8 `archive/*` and `pre-drift-sync-*` tags. Nothing on a host knows its version: the only
  version-like records are `/etc/litellm/CORE_PIN` on 104 (`698dd978`) and the two release symlinks.
- **serv1 is the only machine that reaches every guest.** `rig-update` already runs there for the same reason. 109, 104 and 105 cannot
  install on each other.
- **No inbound key to serv1** (owner decision, task rig-host-33). serv1 reaches *out*: pct, the guest agent, the pull key.
- **CT 109's kit checkout is MEGA-synced and dirty.** Measured: 62 `git status --porcelain` lines at `33b93331`, so a host must never
  install from it.
- **The contract has no single version.** `docs/contract.md` versions each file separately (usage.json, guard.json, health.json, the
  model-watch report). The rig's copy and the core's copy **disagree**: the rig says usage.json is v2, the core says v1. A compatibility
  rule needs one number first (s0).
- **rig-ship's table names about 490 live targets:** serv1 ~61, CT 109 ~188, LXC 104 ~162, VM 105 ~82. On top of these come ~60
  OnFailure drop-ins, the panel assets, the two installer releases, the baked stacks and CORE_PIN. It has **32 remote call sites**. Only 3
  of them carry bulk data: two `tar` pipes into the stage directory, and the git bundle to CT 109 in the record step. Every write reads
  the staged copy on the target host (`script_write`).

## 1. Versioning

**Tags.** Each repo gets annotated, signed tags `vMAJOR.MINOR.PATCH`. A pre-release (the edge channel, section 8) is
`vMAJOR.MINOR.PATCH-edge.N`. Tags are immutable: the fetch never force-updates a tag, and a tag that moved upstream is reported as an
attack signal, never followed.

**What each part of the number means:**
- **MAJOR:** the contract level changes (consumers must move), an irreversible migration (section 6), or a host role or topology change
  (a new host, a moved root).
- **MINOR:** features, new contract fields (additive), reversible migrations.
- **PATCH:** fixes only. No migration, no contract change.

The window policy reads this. PATCH and MINOR may install in the owner's window. MAJOR always waits for a press.

**A release manifest** sits at each repo root as `release.toml`, committed in the release commit:

```toml
product  = "free-llm-studio"          # or "free-llm"
version  = "0.4.0"
contract = 1                           # core: the level it serves; studio: see `reads`
reads    = [1, 1]                      # studio only: the contract levels it reads (min, max)
core     = "v0.3.2"                    # studio only: the core tag core/ is pinned to (core.pin gains a `tag` line)
migrations = ["0007-settings-split-window"]   # ids under migrations/, in order (section 6)
irreversible = []                      # ids among them that cannot be undone
from_min = "0.3.0"                     # oldest version this release can update from directly
security = false                       # true: the card may ring (section 7.2)
```

**Release notes** live in the annotated tag's message, so an offline mirror carries them. They are the section of `CHANGELOG.md` since the
previous tag. The core already keeps `core/CHANGELOG.md` in dated sections. Studio gets a `CHANGELOG.md`, seeded from commit subjects since
the last tag; the one-commit-per-change rule makes those readable. The GitHub release body is the same text.

**How a tag is cut: `rig/rig-release` in studio, `tools/release` in core, one shared module.** The tag, signing and verify code lives in
**`core/lib/release.py`** (the core is the product, and the studio reads it through its pin; one place, like the identity layer).

```
rig-release cut [patch|minor|major] [--edge] [--dry-run]
```
1. It refuses unless the worktree is clean, HEAD is `installed` (studio) or on `origin/main` (core), and the operator's last full suite for
   this tree is green. For studio it also refuses unless `core.pin` names a commit that a **verified core tag** points at, and that core's
   `contract` is inside `reads`.
2. It computes the next version from the last tag and the argument. It refuses `patch` when `migrations/` gained a file, and `minor` when
   the core's contract level changed.
3. It writes `release.toml` and the CHANGELOG section, and commits `release 0.4.0`.
4. `git tag -s v0.4.0 -F notes` (SSH-signed, section 4), then `git verify-tag` against the installed allowed-signers file.
5. It pushes the tag to `origin` (the mirror). If `RELEASE_GITHUB_REMOTE` is set, it also pushes there and runs `gh release create
   --notes-file`.

Order for a release that touches both repos: core first, then `rig/core-pin v0.3.2` in studio, then the studio release.

## 2. A version file on each host

**Path:** `/var/lib/free-llm/version/<product>.json`. One file per product, so a core-only host has one and the two writers never share a
file. The record step writes it on **every** host that product installs to, for every install path (rig-ship from WSL, the updater, the
core's `install.sh`).

```json
{"schema": 1, "product": "free-llm-studio", "version": "0.4.0", "describe": "v0.4.0", "tag": "v0.4.0",
 "commit": "<40>", "tree": "<40>", "channel": "stable", "contract_reads": [1, 1],
 "core": {"version": "0.3.2", "commit": "<40>", "contract": 1},
 "role": "devtools", "installed_at": "2026-11-02T03:12:09+02:00", "by": "rig-update studio (u-20261102-0312)",
 "previous": {"version": "0.3.9", "commit": "<40>"}, "migrations": ["0007-settings-split-window"],
 "rolled_back_from": null}
```

An operator ship of an untagged commit writes `"version": "0.4.0+5.g1a2b3c4d"` (git describe) and `"channel": "operator"`. The updater
treats such a host as ahead of stable and shows no card for an older tag.

**How it relates to `installed`:**
- The version files are what a host *knows*.
- `installed` on the mirror is the rig's *record* of the same commit.
- The record step moves both, and only after VERIFY:
  - version files on every host;
  - `installed` in the mirror;
  - CT 109's kit checkout;
  - from WSL only, the main checkout as today.
- In host mode the updater moves `installed` in the 105 mirror over the guest agent: `git update-ref refs/heads/installed <new> <old>`.
  This compares with the old value and needs no push key.
- `rig-ship --parity` gains one check: every host's version file names the same commit, and that commit is `installed`. Any disagreement is
  drift.
- `/etc/litellm/CORE_PIN` stays as it is for v1, since VERIFY reads it. It is folded into the core's version file later.

**Bootstrap on this rig:** no host has a version file today. The first ship after s3 writes `0.0.0+N.g<sha>`. The first `v0.1.0` cut on
`installed` then needs no install: the updater sees the same tree and runs the record step only.

## 3. Compatibility through the contract level

**One number.** The core's `release.toml` gets `contract = N`. Its `docs/contract.md` gets a table, "level N = usage.json v?, guard.json
v1, health.json v2, model-watch v2, these HTTP endpoints", fixed once by s0, which also fixes the rig/core disagreement over usage.json.
The rules stay as the contract states them: an added field keeps N; a renamed or removed field, or a changed meaning, raises N.

**The consumer refuses; the producer warns.** This follows the contract's own "a consumer must refuse rather than guess":

| who | refuses what | when |
|---|---|---|
| `rig-release cut` (studio) | a studio release whose pinned core's `contract` is outside its `reads` | at tag time; the cheapest place |
| the updater | a studio tag whose `reads` excludes the core level installed on a core host the studio does not carry (a core-only gateway elsewhere) | in preflight; the card shows "needs core >= level N first" |
| `free-llm update` (core-only host) | a core tag whose level a registered consumer cannot read. A studio version file found on the same rig is the registration | in preflight. `--force` is the owner's override, never the window's |
| studio readers at runtime | a core file whose `version` they do not know | already: `model-watch-notify`, `canvas-lane-follow`, `room-outcome-audit` |
| the core | nothing | it states its level in its version file and in `health.json` (`contract`), which consumers read |

On a studio rig the core comes from `core/` at the pin, so the first row prevents an incompatible pair from ever reaching a host. The
other rows serve split installs, where the core runs alone and a studio elsewhere consumes it.

## 4. Fetching and tag verification

**Where tags come from:**

```
GitHub (everyone) ──release-fetch (VM 105, timer)──> /srv/git/<repo>.git (the rig's mirror) ──git fetch (serv1)──> serv1 work clones
                                                     ▲
              the owner's rig: rig-release pushes tags here directly (offline); GitHub is downstream
```

- **`release-fetch` on the mirror host.** It runs as a mirror-sync-like timer, every 6 h, plus on demand. It runs `git fetch upstream
  'refs/tags/v*:refs/tags/v*'` with no `+` and **tags only**: the mirror's branches stay the operator's. The upstream is rig.conf
  `RELEASE_UPSTREAM_<PRODUCT>`; empty means mirror-only, as on this rig until publication.
- **A rig with no mirror** (one-machine quickstart) clones from GitHub straight into the engine's work clone.
- **Offline:** the mirror holds tags, notes and objects, so everything after the fetch works with no network.
- **serv1's work clones:** `/var/lib/rig-release/src/{studio,core}.git` (bare, ~160 MB, 71 GB free). Today serv1's key may only run
  `git-upload-archive` on one repo. A fetch needs `git-upload-pack`, which is read-only. 105 gets a forced-command wrapper `rig-git-read` that
  allows `git-upload-pack` / `git-upload-archive` for the listed release mirrors only, installed by the repo's scripts (open question Q4).
  The alternative was git bundles over the guest agent: a VM-to-host file read through qga, with output and size caps (*estimate*). Rejected
  as fragile.

**Verification: SSH-signed tags plus an allowed-signers file (recommended).**
- How it works:
  - `git -c gpg.format=ssh -c gpg.ssh.allowedSignersFile=/etc/free-llm/allowed_signers verify-tag vX`.
  - git 2.47 runs on every host (measured; SSH signing needs git >= 2.34).
  - No GPG keyring or agent; GitHub shows SSH-signed tags as Verified.
- **The trust root is outside the repo.** `/etc/free-llm/allowed_signers` is laid by the installer (setup, or a state-backup-style host
  installer) on serv1 and the mirror host. It is never read from the tree being verified: a signer added by the very tag it signs counts
  for nothing.
- **Rotation.** A release may carry `release/allowed_signers`. The updater adopts it only when the tag that carries it verifies under the
  **current** file, and the card names the added and removed fingerprints.
- **What counts as "verified":**
  - the tag is signed by an allowed signer;
  - it is annotated;
  - its name matches `release.toml`'s version;
  - for studio, `core.pin`'s commit equals the commit of a verified core tag named in `release.toml`.
- **Anything unverified is never "latest":** it shows on the Updates page as "unverified tag vX (reason)".

**What the owner does once:**
1. `ssh-keygen -t ed25519 -f ~/.ssh/free-llm-release -C "free-llm release"`, on the workstation, not on MEGA.
2. Add the public key to GitHub as a *signing* key.
3. Run `rig-release trust add ~/.ssh/free-llm-release.pub` once. It installs `allowed_signers` through the repo's script and prints the
   fingerprint for the owner to confirm.
4. Keep an offline copy of the private key. If it is lost, the next release needs a new key, and the owner adds it by hand once more.

## 5. The update flow

### 5.1 Where it runs, and the verbs

The engine is **`rig-update studio [<tag>]`** and **`rig-update core [<tag>]`**: two new components of the existing `rig-update` on serv1. They
inherit its `Lock`, `wait_idle`, `notify`, `history.tsv`, `--dry-run`, `--force-fail` and the read-only `status`. The 30-minute
`rig-hv-pull` is retired in s12; its one file goes through the table like every other serv1 file.

On a studio rig, `rig-update core` installs nothing by itself: the core comes with the studio tag that pins it (Q1). It reports the core's
state and says which studio release carries the next core.

```
check -> preflight -> quiesce -> backup -> pre-migrations -> install -> post-migrations -> verify + soak -> record
                         │          │            │               │             │               │
                         └──────────┴────────────┴───── on failure: undo in reverse, then ship the old tree, verify again
```

### 5.2 Steps

1. **check.** Fetch the work clones from the mirror and verify the tag (section 4). Ordering: the target is newer than the hosts' version,
   unless it is a rollback; `from_min <= installed`, otherwise step through the intermediate tags one by one; contract (section 3);
   the channel. Each check refuses with a reason the card shows.
2. **preflight.** Read-only. Nothing is written before it passes:
   - each host answers;
   - free disk on `/`: 2 GB, or 3x the stage size, whichever is more. 105 is the tightest (17 GB free);
   - serv1 memory pressure (`memory_pressure()`, which already exists);
   - **rig-ship's check phase as a dry run** (live md5 == base blob, pending files of a failed ship). Live drift refuses and lists the
     files. The card says "update blocked: live drift on N files";
   - the rig-wide install lock is free (5.3 c).
3. **quiesce.**
   - (a) New rooms stop the way rig-ship stops them today: `rig-autodispatch.timer` stopped behind the 30-minute dead-man on 109, which is
     re-armed between hosts.
   - (b) Plus a marker `/run/rig-update/installing` on 109, which the bridge and the panel read to refuse a room started by hand.
     `/run` clears on reboot, and the marker carries a deadline.
   - (c) Then `wait_idle`: no running room, then one gateway drain. In window mode the drain is bounded by `updates.drain_max` (default
     60 min). Rooms still running at the end mean: dispatch restarted, the update postponed to the next window, the card says why, and
     nothing rings.
   - (d) Pressing "Install now" with live rooms waits the same way (Q6).
   - **Why not flip `dispatch.mode`:** it is the owner's setting, and a crash would leave it off with nothing to turn it back on.
     The dead-man exists for exactly this.
4. **backup.**
   - `rig-backup run --tag pre-update-<from>-<to>` on each host in the release's roles. The `--tag` flag is new; restic groups by tags, so
     the guard's `--keep-daily 2` keeps the pre-update snapshots in their own group.
   - The ship's per-file `.bak-<date>-<sha8>` and the installers' release directories come on top.
   - The duration of one run per host is an *estimate*, measured in s8.
5. **pre-migrations.** `phase = "pre"` steps: expand-only changes the old code tolerates (section 6), each journaled with its undo.
6. **install.** The tag's own `rig-ship`, run in host mode (5.3): `rig-ship <tag commit> --from <hosts' commit> --yes --json`. Its
   phases come back as JSON lines; the updater logs them and mirrors them to the Updates page.
7. **post-migrations.** `phase = "post"` steps, which need the new code in place.
8. **verify + soak.**
   - rig-ship's VERIFY, unchanged: md5 read-back, baked containers, Tracebacks since the start, the panel's `/api/now`, gateway liveliness,
     CORE_PIN, the release links.
   - The version files are read back.
   - `rig/panel-smoke`'s read-only checks.
   - A **soak** of `updates.soak_min` (default 10): no new failed units (`rig-failed-units`), no new Tracebacks, panel and gateway still
     200.
   - A failure anywhere here triggers the automatic rollback.
9. **record.** Version files, `installed` in the mirror, CT 109's kit checkout, `rig-stack-env --apply`. In host mode `rig-stack-env` is fed
   from the verified clone over `pct exec` stdin, not read from the MEGA checkout. After that: dispatch on again, the marker removed, a
   history row, the card resolved.
   - Telegram stays silent on success; the daily summary says it.

**Automatic rollback.** It runs on any failure after the first write, through the end of the soak:
1. **Undo the migrations** that ran, in reverse, from the per-host journals (section 6).
2. **Ship the old tree:**
   - `rig-ship --rollback` builds the commit (tree = the old version's, parent = the failed one), as today.
   - The step it leaves to a person today is automated: removing the files the failed run *created*, which the journal lists per host. It
     covers only those files.
   - The rollback commit then ships `--from <failed>`.
   - It runs **the old version's engine**: a broken new rig-ship cannot block its own rollback.
3. **Verify again**, with the same VERIFY, no soak.
4. **Record:**
   - version files with `"rolled_back_from": "0.4.0"`;
   - `installed` left at the old commit;
   - history: `rolled back: <why>`;
   - the card turns to "update to 0.4.0 failed and was rolled back (reason)", which rings once: a real failure.
5. **If the rollback does not verify:** stop, keep dispatch off behind the dead-man, ring urgently, and give the restic snapshot ids and
   `rig-backup restore --in-place` per component. The updater never improvises past this point.

A failure inside one host's writes is already rolled back for that host by `ship()` (`script_rollback`). The rollback ship covers the
hosts written before it.

**What cannot be rolled back, and how it is handled:**

| state | why not | handling |
|---|---|---|
| LiteLLM's Postgres schema (104) | prisma migrations run forward only | Not part of studio or core tags: `rig-update litellm` owns it, with its own dump and restore. A tag that needs a new LiteLLM declares `requires_litellm`, and preflight refuses until it is met |
| gateway policy files rewritten by the new planner (`config.yaml`, `providers.yaml`, live-owned, single writer `gateway_store`) | the new code writes them as it runs | **Expand/contract:** a release may only add fields the previous release ignores; removals ship one MINOR later. `rig-release cut` runs the previous version's readers on the new fixtures (a two-version test) |
| settings store `/var/lib/rig/settings.json`, bridge `state.json`, task store `refs/rig/tasks` | written by running code | same expand/contract rule; the pre-update restic snapshot is the restore path |
| contract files on 104 (`usage.json` ...) | a level bump is read by consumers immediately | a level bump is MAJOR and needs a press; studio is released first with `reads` covering both levels |
| rebuilt baked images | the old image was replaced | rebuild from the old context file: the rollback ship restores the `.bak` context file and `baked-files sync` runs again. Slow but reversible |
| a migration marked `irreversible` | by definition | the release is MAJOR. The card says "cannot be undone; restore point = snapshot X". It never runs in a window. Automatic rollback after that step **is** a restic restore of that component, offered on the card and not run alone |

### 5.3 rig-ship as a host-runnable installer (the hard part)

**Recommendation: do not split rig-ship into a new installer program. Make the same script runnable on the hypervisor, and run the tag's
own copy from a verified worktree.** One engine keeps one table, one drift check and one VERIFY. A second installer is exactly what produced
`rig-hv-pull`'s overlap. rig-ship already half-supports this: `Transport.on_hv` runs serv1, 109 and 104 locally when `pct` is on PATH;
`RIG_SHIP_STATE_DIR` moves the lock and journal; `CORE_PIN_REPO` / `CORE_PIN_MAIN` point the core check elsewhere; and
`--allow-unmerged-core` mentions "a ship from serv1".

What ties it to a workstation today, and the seam for each:

| # | today (measured in the code) | host mode |
|---|---|---|
| a | **source:** `repo_root()`, the checkout rig-ship sits in; `self_check` requires HEAD blobs and a non-MEGA tree | the updater makes a detached worktree of the **verified tag** in its work clone. The self-check passes as it is: the files are HEAD, and the tree is not MEGA |
| b | **ancestry:** the local `installed` branch must be an ancestor | new `--installed-ref <commit>`: the commit the hosts' version files agree on. Release tags lie on one line, so the ancestry check stays as it is |
| c | **lock:** an flock on the operator machine, so two machines would mean two locks | a **rig-wide install lock on CT 109**: a transient unit `systemd-run --unit=rig-install-lock -p RuntimeMaxSec=7200 sleep infinity`. A unit name is unique (an atomic mutex) and expires when its holder dies. Both modes take it, so a WSL ship and the serv1 updater can never interleave. The local flock stays for the journal |
| d | **core check:** `core_repo_facts` reads `~/Domains/free-llm-core`'s `origin/main` | `CORE_PIN_REPO=` the verified core work clone, `CORE_PIN_MAIN=` the verified core tag. No code change beyond passing them |
| e | **hosts:** `HOSTS` hardcodes `109`, `104`, `105`, `serv1` and two addresses | roles from rig.conf through `rigguests.ROLES` (already on serv1: gateway, devtools, local-model, apphost, hypervisor), each with a route: local, pct, qm (guest agent) or ssh. **This is also the universal-install fix:** a one-machine install maps every role to `local` |
| f | **VM 105 route:** `ssh root@105` with the operator's key; serv1 has none | the guest agent for the short scripts (29 of the 32 call sites are scripts of a few KB, every one through `Transport.run`). **Staging on 105 reads its own mirror:** `git -C /srv/git/<repo>.git archive <sha> -- <paths> \| tar x -C $S`, so no bulk crosses qga. The stage md5 check against the git blob stays and proves the result |
| g | **record:** branch move, `git push origin`, the main checkout's `reset --mixed`, refresh and heal, a git bundle to CT 109, `rig-stack-env` from the MEGA checkout | new `--record hosts`: version files on every host, `update-ref` of `installed` in the 105 mirror through qga, the bundle to CT 109 from the work clone (the pipe already exists), `rig-stack-env` fed from the worktree. The main checkout is the workstation's business: `rig/rig-sync-local` fetches and resets it when the operator next works (section 9) |
| h | **confirmation:** `--yes`, interactive otherwise | the updater always passes `--yes --json` |

Size: *estimate* ~300 changed lines in rig-ship, mostly in `Transport`, `record` and argument plumbing. The pure plan, check, stage and
write logic is untouched. Proof of equality before any write: from serv1, `rig-ship <installed> --from <installed> --dry-run` and
`--parity` must print the same as from WSL.

**Not chosen:**
- Running on CT 109: it cannot reach 104 or 105 to install.
- Running on VM 105: it has the mirrors but no route to the containers.
- Per-host pull agents, each host installing itself from the mirror: four installers, four drift checks, no single VERIFY or rollback
  across hosts, and the gateway and the panel would move at different moments.

**Two-host truth:** after the switch an install can start from WSL or from serv1. Both use the same engine, the same 109 lock and the same
record. The journal still lives on the machine that ran the ship. The updater's preflight reads the dead-man unit names on 109, and a live
`rig-ship-deadman-*` means a ship is in flight.

## 6. Migrations: journaled steps with undo (the rig-layout pattern)

**Files.** `migrations/NNNN-<slug>.py` in the repo that owns the state (studio or core), listed in `release.toml`. One step:

```python
ID = "0007-settings-split-window"
ROLE = "devtools"            # the host it runs on
PHASE = "pre"                # pre: before the new code (expand only), post: after it
REVERSIBLE = True

def due(h): ...              # read-only: is there anything to do here (idempotence)
def apply(h, j): ...         # j.save(path) / j.mv(a, b) / j.run(argv, undo=argv) record the exact undo BEFORE each change
def check(h): ...            # proves the step's result
```

**Runner.** It is `rig-layout`'s journal and `Host`, extracted into one shared module, `rigjournal.py`. rig-layout imports it; there is no
second copy.
- Journal: `/var/lib/rig-release/journal.json` per host, fsynced before each change, with the step id, the version pair and every undo
  entry.
- Undo is `mv -T`, a restore of a saved copy, or a recorded command. It is never a copy of data the step did not save.
- `--prefix` and `--run <answers>` give the same fixture test rig-layout has.
- The applied ids go into the version file.

**Rules:**
- (1) Idempotent through `due`.
- (2) A `pre` step must leave the state readable by the **old** code (expand).
- (3) A step that deletes or rewrites data in place is `REVERSIBLE = False`, which makes the release MAJOR (section 1). It runs right after
  its own restic snapshot of the component it touches.
- (4) Rollback undoes `post` steps in reverse, then the code, then `pre` steps in reverse.
- (5) A migration that fails rolls the update back; its own partial undo comes first.
- (6) Contract-style removals ship one release after the expand.

## 7. Console verbs, the Updates page, the card

### 7.1 Console

Two thin wrappers, `free-llm-studio` and `free-llm`, are installed through the table: on 109 and serv1 for studio, on 104 and serv1 for
core. On the engine host they call `rig-update <product> ...`. Elsewhere they write the same request the panel writes (7.2) and follow the
status until it is done.

```
free-llm-studio status            installed per host (and agreement), latest stable/edge, verified?, age, compatibility, window, last run
free-llm-studio check             fetch + verify now
free-llm-studio notes [vX]        the tag message
free-llm-studio update [vX] [--now | --in-window] [--dry-run]   --dry-run = check + preflight + rig-ship's plan, nothing written
free-llm-studio rollback          to `previous`, through the same engine (refused past an irreversible migration: the snapshot is named instead)
free-llm-studio channel stable|edge
free-llm-studio window "Sat 02:00-05:00" | off
```

On a core-only host, `free-llm` has the same verbs, run locally by the core's own engine (7.3).

### 7.2 Panel

**Transport with no inbound key.**
- serv1 writes `/var/lib/review-server/updates.json` (status, latest, notes, compatibility, the running step) into CT 109 through `pct
  exec` stdin.
- The panel writes `/var/lib/review-server/update-request.json`: `{action, tag, mode, by, at}` with a nonce.
- A new `rig-update-watch.timer` on serv1 runs every minute, reads the request through `pct exec 109 cat`, acts, and clears it.
- The latency is at most 1 minute. No key is added.

**Updates page (`/updates`):**
- One row per product: installed (per host; a mismatch is red), latest stable and edge, verified, release date, the compatibility verdict,
  MAJOR / irreversible / security flags.
- The notes, rendered from the tag message.
- **"Install now"**. It is off with a reason code (`drift`, `incompatible`, `unverified`, `running`), on the same `on`/`off` pattern as
  inbox actions. With live rooms it is labelled "Install when rooms finish".
- **"Install in my window"**.
- **Window editor:**
  - `updates.window` (day ranges in the owner's TZ through `rigcore.common.clock`);
  - `updates.auto`: `off` (cards only) or `window`;
  - `updates.channel`: stable or edge;
  - `updates.drain_max`, `updates.soak_min`.
  - All of them are settings in `rigcore.common.settings`, the one store.
- The last run's phase log, and history (studio and core rows of `history.tsv`).

**Card:**
- Kind `update`, group `decide`, reason `update_ready` (vars: product, from, to, flags, notes head), with actions `install_now`,
  `in_window`, `skip_version` and `later`.
- Fed through `inbox_answer(extra=)` like `pack_ready`.
- One card per product and target, replaced when a newer tag arrives.
- Kinds `update_failed` (rolled back) and `update_stuck` (the rollback did not verify) use the same route.

**Telegram** follows the standing rule. `update_ready` is quiet: in the panel and the daily summary, ringing only when `security = true`.
`update_failed` rings once; `update_stuck` rings urgently. A successful update is a line in the daily summary (Q7).

### 7.3 `free-llm update` on a core-only host

**Same check, preflight, backup, verify and rollback.** The install is the tag's own `install.sh --unattended` from a staged tree, plus
`modelplan-install` (its release directory is the rollback). The version file is written by `install.sh` itself. It lives in the core repo,
shares `core/lib/release.py`, and is out of this repo's code but in this design for the shared schema.

## 8. Channels

- **stable:** `vX.Y.Z` tags. The default.
- **edge:** signed pre-release tags `vX.Y.Z-edge.N`, cut by `rig-release cut --edge`. The operator's flow may cut one per batch for free
  (section 9).
- A raw `main` head is **not** a channel: it carries no signature, so it is unverifiable (Q3).
- Edge installs follow the same policy. A rig on edge also takes stable tags newer than its edge tag.
- Switching from edge to stable never downgrades. The rig waits until stable passes the installed version.

## 9. The operator's own flow afterwards

- **Iterate as today.** `rig-ship <sha>` from a WSL worktree keeps the fast loop the owner asked for. It now takes the 109 install lock and
  writes version files (`0.4.0+N.g<sha>`, channel `operator`).
- **Release:** `rig-release cut minor`. The hosts already run that commit, so the updater finds the same tree and only records the tag.
  The operator gains release notes and a tag, not a slower ship.
- **Dogfood the user path.** At least one stable release per week (or every MAJOR) is installed on this rig **through `rig-update studio`**
  from the previous tag, not shipped, so the path users take is exercised where it is watched (Q5).
- **rig-ship does not become "cut a tag + update" for every change.** Signing, the window and the soak would slow each fix by ~15 min with
  no gain on a rig the operator watches live.
- `rig/rig-sync-local` (new, small) does the workstation half of the record step after a host-mode install: `git fetch`, the main
  checkout's `reset --mixed installed`, refresh and heal. All of these exist in rig-ship today (`refresh_checkout_files`,
  `heal_empty_files`) and move into a function both call.

## 10. Implementation steps

Proof budget: a cheap proof per step, one heavy live proof per batch (s8 is the heavy one).

| step | what | files | cheapest convincing proof | risks |
|---|---|---|---|---|
| s0 | Contract level: one number, one table, the usage.json disagreement settled | core: `docs/contract.md`, `release.toml`; studio: `docs/contract.md` becomes a pointer to `core/docs/contract.md` | a test reads `contract` from the core's `release.toml` and every producer's `version` matches the level table; the two copies no longer differ | settling usage.json v1/v2 may expose a reader that checks the wrong number |
| s1 | `release.toml` + version-file schema + `core/lib/release.py` (describe, semver, verify) + `rig-release describe` | `core/lib/release.py`, `rig/rig-release`, `tests/test_release.py` | fixture repo: describe, ordering, a pre-release, a moved tag refused; `rig-release describe` on `installed` prints `0.0.0+N.g33b93331` | none on hosts |
| s2 | Signing: `rig-release trust add`, `cut` signs and verifies, first tags `v0.1.0` (core, then studio) | `rig/rig-release`, `tools/release` (core), the allowed-signers installer | `git verify-tag v0.1.0` passes on serv1 and VM 105; an unsigned and a wrongly signed tag fail (fixture) | owner key handling; a lost key blocks releases |
| s3 | rig-ship writes version files in its record step; `--parity` checks them | `rig/rig-ship`, `rig/rigship_journal.py`, `tests/test_rig_ship.py` | one docs-only ship writes 4 version files that agree with `installed`; `--parity` clean | the record step's existing refusals (main checkout) now also gate version files |
| s4 | Read access for serv1: `rig-git-read` forced command on 105 (upload-pack and upload-archive, listed repos) | `app-host-scripts/rig-git-read`, its authorized_keys line through the 105 installer | from serv1: `git fetch` of tags works; `git push` and a shell are refused | widens serv1's key from archive to fetch (still read-only) |
| s5 | `release-fetch` on the mirror host + `rig-update status` rows for studio and core (installed, latest verified, unverified tags) | `app-host-scripts/release-fetch` (+ timer), `host-scripts/rig-update` | `rig-update status --json` shows the rows; a planted unsigned tag in a scratch mirror shows "unverified" and never "latest" | GitHub not yet published: upstream empty means mirror-only |
| s6 | **rig-ship host mode:** roles from rig.conf, `--installed-ref`, core facts from the work clone, 105 through qga plus local-mirror staging, `--record hosts`, the 109 install lock (also in WSL mode) | `rig/rig-ship`, `rig/rigship_journal.py`, `tests/test_rig_ship*.py` | from serv1, `--dry-run` and `--parity` print the same as from WSL; then **one real 1-file ship from serv1** (a serv1 host-script), verified and recorded | the biggest step: a wrong seam can half-ship. Mitigated by dry-run equality first and the existing journal |
| s7 | `rigjournal.py` extracted from rig-layout + the migration runner + `migrations/` | `rig/rigjournal.py` (+ a host copy through the table), `rig/rig-layout`, `rig/rig-migrate` | fixture: apply, undo round trip with `--prefix`/`--run`; rig-layout's tests unchanged and green | regressing rig-layout. Mitigated: it only moves code, and its tests guard it |
| s8 | `rig-update studio\|core`: check, preflight, quiesce, `rig-backup --tag`, engine, migrations, verify, soak, auto-rollback, record | `host-scripts/rig-update`, `host-scripts/rig-backup` (`--tag`) | **heavy, once:** on the live rig in a quiet hour, `v0.1.0 -> v0.1.1` (a trivial release); then `v0.1.1 -> v0.1.2 --force-fail verify` rolls back to `v0.1.1` and verifies | a live install by a new tool. Mitigated: a trivial release, a quiet hour, the operator watching |
| s9 | Panel: `updates.json` push, request file, `rig-update-watch.timer`, `/updates`, card kinds, settings | `rigcore/panel/updates.py`, `pages/updates.html`, `inbox.py` (kinds), `settings.py`, `host-scripts/rig-update-watch.*` | panel-smoke on a fixture `updates.json`; a press writes the request; the watcher in `--dry-run` picks it up within 1 min | a request file is a control surface: the panel's auth guards it; the nonce stops replays |
| s10 | Window auto-install and drain | `rig-update`, `rig-update-watch` | a window 5 min ahead with a pending trivial tag installs; with a room running it is skipped, postponed and silent | a long room blocks every window (by design, said on the card) |
| s11 | Console wrappers `free-llm-studio` and `free-llm`; core-only `free-llm update` | `host-scripts/free-llm-studio`, core: `free-llm`, `install.sh` (version file) | `free-llm-studio status` on 109 equals the page; core-only on a throwaway CT from `install.sh`: `v0.1.0 -> v0.1.1`, then a forced rollback | the core-only path needs its own throwaway |
| s12 | Retire `rig-hv-pull` (delete, its timer removed through the retired list) and the studio/core part of `rig-update status --notify` (cards replace it) | `host-scripts/rig-hv-pull*`, `rig-retired.conf`, `rig/rig-ship` table | `--parity` clean; no `rig-hv-pull` timer on serv1 | none once s8 is proven |
| s13 | Docs: OPERATOR.md (release, version file, update, install lock), user setup page | `docs/OPERATOR.md`, `SETUP-*.md` | review | none |

Order: s0-s3 are independent of hosts and can go first. s4-s6 make the engine. s7-s8 make the flow. s9-s11 add the surfaces. s12-s13
clean up. s6 and s8 each get a dry-run proof before their single live proof.

## 11. Open questions for the owner

| # | question | options | recommendation |
|---|---|---|---|
| Q1 | On a studio rig, can the core update on its own? | **A** no: the core arrives with the studio release that pins it; `free-llm update` serves core-only installs. **B** yes, within the contract range: rig-ship then stops shipping `core/`, and a second engine owns the core on studio rigs | **A**: one engine, one drift check. A core fix reaches a studio rig with a studio PATCH cut in minutes |
| Q2 | How are tags trusted? | **SSH-signed tags** + allowed-signers / GPG-signed / no signature (trust the mirror) | **SSH**: git 2.47 everywhere, no keyring, GitHub-verified. Once: create the key, add it to GitHub, confirm the fingerprint |
| Q3 | What is edge? | **signed pre-release tags** / the raw `main` head / no edge for now | **signed pre-release tags**: `main` is unverifiable |
| Q4 | May serv1's read key fetch (git-upload-pack) and not only archive? | **yes, read-only, the release mirrors only** / git bundles over the guest agent | **yes**: still read-only. The bundle route has size caps and fragile parsing |
| Q5 | How does the operator install on this rig? | **rig-ship for iteration; every stable release (at least weekly) through the updater** / everything through tags / the updater only for other users | **the first**: fast fixes stay, and the user path is exercised where it is watched |
| Q6 | "Install now" while rooms run? | **wait until they finish (bounded), the card says so** / pause the rooms and install / refuse | **wait**: never cut a live room; pausing is a separate explicit action |
| Q7 | Telegram for "update ready"? | **quiet (panel + daily summary), ring only for security releases and failures** / ring for every release / never | **quiet**: it is a decision with no deadline |
| Q8 | Default window? | **none until you set one (cards only)** / nightly 03:00-05:00 in your TZ | **none**: matches "installs only on press or in an owner-set window" |
| Q9 | May an irreversible migration run in the window? | **never: always a press** / allowed in the window | **never** |
| Q10 | First version number? | **v0.1.0 for both after the rename** / v1.0.0 | **v0.1.0**: the contract and the update path are new; 1.0 when they have held one cycle |
| Q11 | Publish GitHub releases from `rig-release`? | **yes, once the repos are public** (`gh release create`, same notes) / tags only | **yes, after publication**; until then the mirror only |

## Appendix: sources

- `rig/rig-ship` (docstring 1-150; `TARGET_LISTS` 202-307; `Git` 1513; `Transport` 1587; `ship_flow` 1883; `ship` 2279;
  `verify_and_record` 2491; `record` 2632).
- `devtools-stacks/host-scripts/rig-update` (header 1-60; `Host` 129; `idle_now` / `wait_idle` 1549 / 1575; `cmd_status` 1749;
  `cmd_litellm` 1820).
- `devtools-stacks/host-scripts/rig-hv-pull` (`MANIFEST` 89; `REF = "installed"` 127).
- `rig/rig-layout` (header, journal 100-120).
- `devtools-stacks/host-scripts/rig-backup` (header).
- `devtools-stacks/rig-core/install` (header).
- `rigcore/panel/inbox.py` (`KIND_OF`, `inbox_answer(extra=)`); `rigcore/panel/packforms.py` (`pack_inbox_cards`);
  `rigcore/common/settings.py` (`dispatch.mode`).
- `docs/contract.md` and `core/docs/contract.md` (lines 1-13).
- `docs/TASKS/done/rig-host-33-a-pull-based-updater-for-the-two-hypervisor-only-tools.md`.
- Hosts, read-only, 2026-10-25:
  - git, python, `df`, `free` on serv1, 109, 104 and 105;
  - `/srv/git` tags, branches and sizes;
  - 105 `authorized_keys` (comments and forced commands only);
  - `qm guest exec 105 -- hostname`;
  - release symlinks on 109 and 104; `CORE_PIN`;
  - CT 109 kit checkout `git status`;
  - `rig-update` history and timers.
