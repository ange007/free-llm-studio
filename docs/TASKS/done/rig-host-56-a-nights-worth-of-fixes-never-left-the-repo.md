---
id: rig-host-56-a-nights-worth-of-fixes-never-left-the-repo
project: free-llm
source: measurement
severity: major
evidence:
  - "Found by an independent review agent auditing provisioning/canvas config, verified live against
    LXC 109 and the mirror mount."
  - "oh-provision reads MIRROR=${PROJECTS_ROOT:-/mnt/mega}/.stacks-devtools; stacks-backup writes to
    ${PROJECTS_ROOT:-/mnt/mega}/free-llm/devtools-stacks - two different paths. /mnt/mega/
    .stacks-devtools exists (mtime Aug 23, a `.megaignore` and one stray `litellm/` dir) so oh-provision's
    own directory guard passes and every step reports 'skipped: ... (not in the mirror)' - the script
    exits 0 having provisioned nothing, on THIS rig. A genuinely fresh host has neither path and gets the
    misleading 'mount MEGA first' instead. oh-provision's own header names the *other*, correct path -
    code and its own doc disagree. bootstrap.sh hands off to oh-provision without ever setting MIRROR."
  - "Separately, and more broadly: comparing file sizes/dates, a whole range of already-committed fixes
    never reached LXC 109 at all - oh-provision (38630B mirror vs 7268B live, Sep 5), oh-verify-infra
    (6998 vs 6356, Sep 5, still hardcodes APPHOST=192.168.1.247 and the old MCP port literal this range
    removed), oh-apply-config (14265 vs 12008, Sep 7, live still prints stale text and never calls
    canvas-llm-profiles), canvas-llm-profiles/-verify/-lane-follow/room-outcome-audit (all Sep 8-10)."
  - "oh-provision's live copy also uses a single-line sed to read STACKS= from rig-stack-env
    (`sed -n 's/^STACKS=\"\\(.*\\)\"$/\\1/p'`) which cannot match the now-wrapped STACKS= value and
    silently drops conversation-mcp and playwright-mcp from provisioning - a second, independent reason
    a fresh install would come up short, on top of the MIRROR mismatch."
acceptance: "a) oh-provision and stacks-backup agree on one mirror path, checked by making one of them
  read the other's constant rather than a second literal; b) the eight named scripts on LXC 109 are
  brought up to date with the mirror version already committed for them, verified by checksum, not merely
  copied; c) a rerun of oh-provision on this rig no longer reports 'skipped (not in the mirror)' for steps
  whose live copy is now current."
generated_by: measurement
---

# The fixes were written, reviewed, committed - and stopped there

Two separate but compounding gaps. First, `oh-provision` and `stacks-backup` disagree about where the
mirror lives - one literal each, never reconciled - so `oh-provision`'s own safety check (only touch a
host if the mirror is actually mounted) passes for the wrong reason on this rig (an old, mostly-empty
directory happens to exist at the path it checks) and would fail for the *right* reason with a misleading
message on a genuinely fresh one. Second, and larger: a real batch of already-reviewed, already-committed
fixes to provisioning and canvas-configuration scripts - things this rig's own `rig-host-29`/`rig-repo-05`
work landed - were never actually installed onto LXC 109, so the live host is still running the versions
those commits were written to replace. The commits are not wrong; they just never left the repository.

## What to check before fixing

Confirm the two path literals (`oh-provision`'s `MIRROR` default, `stacks-backup`'s `DEST`) and make one
the source of truth for the other - a shared constant, not a second independently-maintained string.
Separately, for each of the eight named scripts: diff the committed mirror version against the live one
on LXC 109, confirm the committed version is what's intended (it already went through review once), and
install it the way this rig's other patches are installed - `.bak-<slug>` kept, mode preserved, service
restarted where the script is a daemon rather than a one-shot. Also fix the `sed` line reading `STACKS=`
in `oh-provision` so it tolerates the wrapped form `rig-stack-env` now uses.

This is deploy-hygiene work on already-approved content, not new design - the risk is in getting the
"already deployed, safe to skip" judgment wrong for any one of the eight, so diff and verify each rather
than bulk-copying the directory.

## Closed 2026-09-13

Both problems confirmed as described, with one correction to the review's own count and one correction to
where the STACKS= fix needed to happen.

### Correction: seven scripts, not eight

The task names exactly seven: `oh-provision`, `oh-verify-infra`, `oh-apply-config`, `canvas-llm-profiles`,
`canvas-verify`, `canvas-lane-follow`, `room-outcome-audit`. The evidence and acceptance both say "eight" -
that appears to be the review agent's own miscount; no eighth name is given anywhere in the file, and
nothing else in `devtools-stacks/host-scripts/` fit the pattern (committed fix + stale live copy). Treated
as seven throughout.

### Correction: the `sed` line was already fixed in the mirror

The task asked to "fix `oh-provision`'s `sed` line reading `STACKS=`... so it tolerates the wrapped form."
Checked `git log -S 'inside=1' -- devtools-stacks/host-scripts/oh-provision`: commit `72cf4c8` (archive: «rig-host-02: oh-provision was provisioning two fewer stacks than the…»)
(`rig-host-02`) already replaced the single-line `sed` with an `awk` scan that reads from the opening
`STACKS="` to the next `"` across lines, and it is already in the committed mirror - this is exactly the
gap between "committed" and "deployed" the task is about, not an unfixed bug in the mirror. The stale
single-line `sed` (`sed -n 's/^STACKS="\(.*\)"$/\1/p'`) was found only in the **live** copy on LXC 109, and
went away when the mirror's `oh-provision` was installed there (below). Also: the wrapped `STACKS=` value
lives in `stacks-backup`, not in `rig-stack-env` as the task's evidence suggested - `rig-stack-env` is an
unrelated tool that writes stack `.env` files; checked and left alone.

### 1. The path mismatch - confirmed, fixed with a shared constant

Confirmed on LXC 109: `/mnt/mega/.stacks-devtools` exists (Aug 23, `.megaignore` + one stray `litellm/`
dir, nothing else) and `/mnt/mega/free-llm/devtools-stacks` is the real, actively-synced mirror (host
scripts as fresh as today). `git log -p` on both literals showed each was written once and never touched
again since - `oh-provision`'s `MIRROR` in the commit that introduced the file, `stacks-backup`'s `DEST` in
its own - confirming they were two independently-typed literals from the start, not a regression.

Fixed by `rig/.rig-host-56-mirror-path-shared.py` (idempotent, backs up each file to
`<name>.bak-mirror-path-shared` before writing, re-run confirmed a no-op): both scripts now build the path
from `${KIT_DIR:-free-llm}`, the rig.conf-sourced variable `oh-provision` already used one screen down for
`RIG_NOTIFY_SRC` (and that `review-server`/`shared-map-gen` also use) - a shared env var both scripts read,
rather than a second hand-typed literal:

```
oh-provision:   MIRROR=${MIRROR:-${PROJECTS_ROOT:-/mnt/mega}/${KIT_DIR:-free-llm}/devtools-stacks}
stacks-backup:  DEST="${PROJECTS_ROOT:-/mnt/mega}/${KIT_DIR:-free-llm}/devtools-stacks"
```

`/etc/rig.conf` on LXC 109 already carries `KIT_DIR=free-llm`, so no rig.conf change was needed to make
this take effect there. Committed as `99d2f5b` (archive: «rig-host-56: oh-provision and stacks-backup agree on one mirror path»).

### 2. Committed-but-not-deployed - confirmed for all seven, all seven installed

Checksummed mirror vs. live for all seven (`sha256sum`, not size): all seven differed. For each, diffed the
two versions and read `git log -p` for the file to confirm the mirror side was an already-reviewed,
intentional fix with nothing valuable stranded only on the live copy:

- **oh-provision** (38630B mirror / 7268B live) - live still had the single-line `sed`, the short `KNOWN`
  fallback missing `conversation-mcp`/`playwright-mcp`, and no `proxy`/`searxng`-first ordering. `36d0fa0` (archive: «rig-repo-05: a drop-in that would have hung the notifier on itself…»),
  `ca79435` (archive: «rig-repo-05: the report reaches the notifier, and the notifier has a…»), `aa777c7` (archive: «rig-repo-05: the installer carries the five things that lived only on…»), `f9a1ca3` (archive: «rig-canvas-27: restore oh-provision's rig-host-02 content (lost to a…»), `fc52c79` (archive: «rig-canvas-27: install rig-notify on 109 instead of the ntfy/telegram…»), `72cf4c8` (archive: «rig-host-02: oh-provision was provisioning two fewer stacks than the…»).
- **oh-verify-infra** (6998 / 6356) - live still hardcoded `APPHOST=192.168.1.247` and
  `MCP=http://192.168.1.232:8933/mcp` exactly as the review claimed. `1a8757d` (archive: «rig-host-29: put back e0e9fe5's APPHOST guard, which da0f71a reverted»)/`da0f71a` (archive: «rig-host-29: four addresses a host can work out for itself»)/`e0e9fe5` (archive: «rig-host-29: oh-verify-infra stops guessing another rig's app host»)
  (`rig-host-29`) replaced both with `/etc/rig.conf` reads and a `localhost` derivation (this host
  publishes 8933 itself).
- **oh-apply-config** (14265 / 12008) - live still printed "there is no separate step here any more" for
  LLM profiles and never called `canvas-llm-profiles`, exactly as claimed. `a7ae6a2` (archive) (`rig-repo-05`) put the
  real step 3/3b back, ending in the call live never had.
- **canvas-llm-profiles** - live hardcoded `GATEWAY = rigconf.get("LITELLM_URL", "http://192.168.1.162:4000")`,
  this rig's own gateway as the fallback for a rig that never recorded one. `0738f6a` (archive: «canvas-llm-profiles: into git at last, with no other rig's gateway in…») replaced it with a
  same-host UDP-route derivation, matching `canvas-mcp-servers`'s own pattern.
- **canvas-verify**, **canvas-lane-follow** - live sent no session key; both now mint/read one from
  `agent-canvas/.env` or the api-key file and send `X-Session-API-Key`, needed once the canvas enforces
  auth by default (`efa8520` (archive: «Put back the six patches this working copy keeps losing to the MEGA…»), "the six patches this working copy keeps losing to the MEGA sync").
  `canvas-lane-follow` and `room-outcome-audit` also gained a `guard.json` contract-version check
  (`dd13a52` (archive: «rig-repo-05: the three tools that read a core file now name its…»)).
- **room-outcome-audit** - live was missing only the contract-version guard; no behavioural regression risk.

No file's live copy carried anything not superseded by the mirror (`diff` showed every live-only line was
strictly older logic the mirror commit replaced) - none of the seven needed the live version kept.

Installed via `pct push` into LXC 109 + a script run on the Proxmox host (192.168.1.152) that, per file:
backed up the live copy to `<name>.bak-rig-host-56` (skipped if already present - idempotent), installed
the mirror content preserving the live file's mode/owner (all were `755 root:root`), and printed
`sha256sum` of both the newly-installed file and the backup. Post-install `sha256sum` on LXC 109 matches
the mirror's checksum for all seven; `bash -n` / `python3 -m py_compile` all clean.

None of the seven is a long-running daemon - `oh-provision`/`oh-verify-infra`/`oh-apply-config`/
`canvas-llm-profiles`/`canvas-verify` are run by hand or from `oh-provision` itself, and
`canvas-lane-follow`/`room-outcome-audit` are `systemd` **oneshot** services fired by a timer
(`canvas-lane-follow.timer`, `room-outcome-audit.timer`, both already `active`/`waiting` on 109) - so no
restart was needed; the next timer tick uses the new binary. Nothing was run with `--apply`.

### Acceptance, verified

**(a)** `oh-provision` and `stacks-backup` now read the same `${KIT_DIR:-free-llm}` env var rather than two
independent literals - see the patch above.

**(b)** All seven named scripts brought to the mirror's checksum on LXC 109 - verified by `sha256sum`
before/after, not by size or mtime.

**(c)** `oh-provision` (no `--apply` - a safe dry run, nothing changed) on LXC 109, after the fix:

```
-- 0. prerequisites
  mirror: 8.9M, files 383
-- 1. stacks from the mirror into /opt/stacks
  [already here] proxy / searxng / agent-canvas / oh-telegram / serverkit-mcp /
                 conversation-mcp / websearch-mcp / ntfy / playwright-mcp — left alone
```

No "no mirror at ... - mount MEGA first", no "skipped: ... (not in the mirror)" - every stack the mirror
carries is found, including `conversation-mcp` and `playwright-mcp`, confirming the (already-mirror-side)
`STACKS=` parsing fix is now in effect live too. The run continued cleanly through step 8 with no errors.

### Left alone

- `bootstrap.sh` was not changed to pass `MIRROR` explicitly - unnecessary once `oh-provision` derives it
  from `/etc/rig.conf`'s `PROJECTS_ROOT`/`KIT_DIR`, which `oh-provision` already sources for itself.
- `rig-stack-env` - untouched; the task's reference to it for the `STACKS=` shape was a mix-up with
  `stacks-backup` (see correction above), and `rig-stack-env` itself needed no change.
- A pre-existing uncommitted `rig-stack-env` mode-only diff (100755 -> 100644), visible in `git status` at
  the start of this task, is unrelated (a WSL/exec-bit artifact predating this session) and was left as
  found, not folded into this task's commit.
- This working copy lost its first attempt at both the mirror-path patch and this section mid-task -
  uncommitted edits reverted to HEAD between one command and the next, the same "MEGA spreads it both
  ways" failure `efa8520` (archive: «Put back the six patches this working copy keeps losing to the MEGA…») names. Recovered by re-applying the (still-present) `.bak-mirror-path-shared`
  files and committing each piece immediately rather than batching, per that same lesson.
