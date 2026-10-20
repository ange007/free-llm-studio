---
id: rig-host-41-two-mega-clients-fight-over-the-same-folder
project: free-llm
source: measurement
severity: critical
evidence:
  - "Measured directly while proving rig-host-02 tonight: a commit was pushed to `origin/main`
    (`oh-provision` restored to its committed 600-line content after being found reverted to a stale
    169-line, 2026-09-05 copy). Minutes later the same file was reverted again on disk, on the same
    working copy, with 11 other code files reverted alongside it in the same event - `room_keys.py` among
    them, back to a hardcoded gateway address this same session had already fixed once."
  - "The agent's own words, in its report: 'Two MEGA clients sync the same folder and the hypervisor's copy
    re-uploads September files.' This was stated as an observed mechanism, not a guess - the revert happened
    a second time, live, during the same session, after the first restoration."
  - "This is a distinct failure from the already-known MEGA hazards on record: `crash-truncation-recovery`
    (an unclean stop empties a file, recover from MEGA versions) and `mega-file-permissions` (a synced file
    lands 0600). Neither of those explains a *live, running* sync client overwriting current content with
    months-old content while the rig is healthy and nothing has crashed."
acceptance: "the free-llm working copy on whichever host(s) this affects does not revert committed, current
  content back to a stale prior version while nothing has crashed - proven by making a real change, confirming
  it survives at least one full sync cycle of whichever second client is doing this, not just the moment
  immediately after the change."
generated_by: measurement
---

# Something keeps re-uploading September's files over tonight's

Found as a side effect of tonight's provisioning work, not sought out, and confirmed to recur within the same
session rather than being a one-off. A file committed and pushed to `origin/main` was found reverted to a
stale copy from 2026-09-05 - not corrupted, not truncated, a coherent older version, with ten-plus other files
reverted alongside it in the same event. It was restored from git. It reverted again, the same way, minutes
later.

The working theory, stated by the agent that caught it live rather than derived here: **two independent MEGA
clients are syncing the same cloud folder**, and one of them - described as "the hypervisor's copy" - holds
stale, months-old local state that it periodically re-uploads, overwriting whatever the other client (or a
direct git operation on the shared working copy) had just written. This needs to be confirmed and named
precisely before it can be fixed - do not assume the mechanism from this one report alone.

## What to check before touching anything

1. **Find every MEGA client actually running against this account/folder.** The established topology has
   `mega-cmd-server` on VM 105 (`ps aux | grep mega` there tonight showed it running), serving `/opt/data/cloud/mega/Domains`,
   which the hypervisor NFS-mounts and LXC 109 sees through that NFS mount - in that topology there should be
   **one** MEGA client, not two. Check the hypervisor (`serv1`) itself for a second, independent `mega-cmd-server`
   or any other sync client (`ps aux`, systemd units, cron) that talks to the MEGA account directly rather than
   through the NFS mount. Also check whether the owner's own local machine's MEGA desktop client (syncing to
   the `Domains/` folder this whole session's edits went through via a UNC path) could be racing the VM 105
   server-side client on the same cloud folder - two clients on the same account, one local to the owner, one
   on VM 105, is a second plausible shape of "two clients" distinct from "a rogue client on the hypervisor."
2. **Find why one side is stale.** "Re-uploads September files" implies a client with local state that never
   advanced past that date - check that client's own sync log/state for when it last actually synced versus
   when it's been running, and whether it was ever paused, disconnected, or pointed at a stale local cache.
3. **Confirm the folder scope.** Did this affect only `free-llm`, or every project under `Domains/`? The
   reverted files were all in `free-llm`, but check a couple of other projects' recent mtimes for the same
   September-dated pattern before concluding this is scoped narrowly.

## What "fixed" should mean

Whichever client holds stale state should either be resynced to current (if it's meant to keep running) or
stopped entirely (if it's a leftover nobody meant to still have running) - not silently left to keep winning
the occasional race against current work. Do not just make the correct content "stick" once by re-pushing
harder; find and remove the second client's ability to overwrite current state, or this recurs indefinitely.

## Why this is `critical`, not `major`

Every fix landed on this rig tonight lives in this same working copy. A mechanism that can silently revert
arbitrary files to a months-old state, unannounced, threatens all of it equally - not just the one file it
was caught doing this to.

## Resolved, 2026-09-13

Found and fixed directly, not by a dispatched agent - this needed local access to the owner's own machine.

**The two clients**: this exact Windows machine runs both native `MEGAsync.exe` (Desktop app) and a separate
`mega-cmd` sync job inside its WSL distribution (`/home/ange007/Domains ↔ /Domains`, the same cloud folder).
Not the hypervisor - the earlier report's "hypervisor's copy" was an approximation from a remote vantage
point; the actual second client is local to the operator's own machine.

**`mega-sync-issues` had already caught it and correctly refused to guess**: two real conflicts, both
resolved by inspection rather than by picking a side blindly -

* `oh-apply-config`: local copy (2026-09-13 13:11, today's real fix) vs. a stale cloud copy (2026-09-07,
  uploaded 2026-09-11) - kept local, force-uploaded over the cloud copy.
* `health.json`: cloud copy (2026-09-13 15:05) newer than the stale local one (2026-09-10) - this file is a
  rolling gateway-health snapshot, not code, so the newer copy is simply the more current telemetry; pulled
  cloud over local.

`mega-sync-issues` now reports none; the sync (`aQw1Hjvqatc`) is `Running`/`Synced`.

**Revised understanding of the mechanism**: not a standing, unfixable two-client war - a one-time stale
upload (most likely from a period this machine was offline or behind) parked wrong content in the cloud
around 2026-09-07/11, and VM 105's own `mega-cmd-server` had no reason to treat that as a conflict on its own
side (its local copy was equally old), so it kept re-syncing the same wrong content down every time an agent's
direct fix on 105 got superseded by the next cloud sync. Correcting the cloud's copy should be sufficient;
this is not necessarily a recurring architectural problem, but it can happen again the same way if this
machine goes offline for a stretch while other hosts' files change.

**Verified live on VM 105 after the cloud fix**: `git diff HEAD -- devtools-stacks/host-scripts/oh-apply-config`
and `...room_keys.py` (the two files most concretely reported reverted tonight) both return empty - zero
diff against the committed state, confirming the live host is not just correct right now but reconciled with
git, not merely coincidentally matching a still-wrong shared assumption.

## What's still owed

* ~~The other ~10 files the earlier report saw reverted in the same event were not individually checked
  here~~ - done below.
* ~~No standing prevention was added~~ - decided below: a small, targeted detector was built and installed.

## Full diff, 2026-09-13 (later the same night)

`/opt/data/cloud/mega/Domains/free-llm` on VM 105 has no `.git` of its own (it is a MEGA-synced plain
tree, not a checkout) - `origin` for this project is the bare mirror already on this same host,
`/srv/git/free-rig.git` (confirmed: it is the exact remote the operator's own working copy pushes to).
So the "fetch origin/main and diff" step was done as `git --git-dir=/srv/git/free-rig.git
--work-tree=/opt/data/cloud/mega/Domains/free-llm diff main` - the same bare-repo-plus-external-work-tree
technique this rig's own `shadow-diff` already uses, not a fresh clone.

Result: 62 tracked-file differences from `HEAD` (60 modified, 2 deleted), plus 108 untracked paths - every
one of them accounted for, none of them a stale-content revert:

* **34 files**: mode-only (`100644` -> `100755` on the live tree, one file the other direction). Zero
  content difference (`git diff --ignore-space-at-eol` and `--stat` both show `0`). Pre-existing, unrelated
  to MEGA - scripts made executable on Linux that were never `git update-index --chmod=+x`'d.
* **15 files** (the `compress` skill's scripts under both `openhands` and `openhands-canvas`, plus
  `local-runner/log/.running`): CRLF vs. LF only - confirmed with `file` (`with CRLF line terminators`)
  and with `git diff --ignore-space-at-eol` showing zero real change. Windows-side editing artifact, not a
  revert.
* **1 file** (`language-consistency/SKILL.md`): a real content diff, but checksum-identical to the
  operator's own local working copy - legitimate uncommitted WIP, correctly synced.
* **18 files** (`.gitignore`, `litellm/*.json|yaml` x8, `oh-telegram/data/state.json`, `review-panel/panel.js`,
  `docs/TASKS/done/rig-model-14-*.md`, `measurements/context-meter.tsv`, `rig/publish-audit.py`,
  `shared-map.md`, `sk-run`, `rig-stack-env`): every single one checksum-identical (`sha256sum`) to the
  operator's own local working copy - legitimate uncommitted WIP, byte-for-byte, not a third stale version.
* **2 deleted files**: match the operator's own local `git status` exactly (moved to `docs/TASKS/done/`,
  uncommitted) - not a revert.
* **108 untracked paths**: 105 match the operator's own local untracked list exactly (task files, `rig/.*`
  scratch scripts, `oh-provision`). The 3 that don't (`.debris/`, `.openhands/`, `devtools-stacks/.megaignore`)
  are host-local MEGA/runtime artifacts, not project content. `.debris/2026-09-11/*` in particular is MEGA's
  own conflict-quarantine folder holding *other* superseded copies from the same 09-11 window as the
  incident - consistent with, not contradicting, the "Resolved" account above.
* The two files already fixed (`oh-apply-config`, `room_keys.py`) remain clean against `HEAD` - the earlier
  fix held.

Every checksum comparison was against the operator's own machine (the actual other MEGA client, not a
guess), per file, not inferred from "looks similar." **No file on VM 105 shows the stale-revert pattern.**
The incident is fully closed, not just spot-checked.

## Standing prevention: built, not deferred again

Decision: build a small, narrowly-targeted detector, because the failure was as severe as it was rare -
it silently undid live-agent fixes mid-session, twice, in one night - and a *correctly scoped* check is
cheap. The task's own suggested shape ("periodic `git diff HEAD`, alert on drift") was checked against
tonight's own data first: a blind version of it would have fired on all 62 differences above, every night,
none of them real - training everyone to ignore it, which is worse than nothing. `git diff HEAD` cannot
tell an ordinary uncommitted edit from a stale revert; both look identical - "differs from HEAD."

What actually distinguishes them, confirmed against the real incident's own account ("reverted to a stale
copy from 2026-09-05"): an ordinary edit or commit always stamps the current time. A sync tool restoring
an old cloud copy carries *that copy's own, older* timestamp. So the detector installed
(`devtools-stacks/host-scripts/mega-revert-watch`, systemd timer every 15 min) tracks each git-tracked
file's `(mtime, sha256)` between runs and alerts only when a file's **content changes and its mtime moves
backward** past a 5-minute tolerance - a signature an ordinary edit cannot produce. Verified live on VM 105:
baseline run (954 files, no alert) -> atomically overwrote `README.uk.md` with different content and an
old mtime (`touch -d 2020-01-01`) -> next run caught it by name with both timestamps, wrote
`measurements/mega-revert-watch.json`, exit 1 -> file restored to its real byte-for-byte original -> next
run clean again, no false alarm from the legitimate restore. (First attempt at this test used a mtime that
was accidentally *later* than the original and correctly wasn't flagged - a reminder that the tolerance
logic does exactly what it says.)

**Residual, accepted gap, stated plainly rather than glossed over**: the detector cannot page a human
directly from VM 105 today. `rig-notify` needs `/etc/litellm/.env`, which lives on the gateway host
(`rig-stack-env`'s own docstring: "the live rig ... is LXC 104 and this is 109" - VM 105 is neither), and
VM 105 has no outbound SSH trust to reach it and no Telegram credential of its own. Copying the bot token
to a third host to make this alert live was rejected on purpose - that is the exact class of mistake
`keys-on-the-mega-mirror` already cost this rig once. Instead: every finding is written to
`measurements/mega-revert-watch.json` inside the MEGA-synced tree itself, so it reaches the operator's own
machine on its next ordinary sync cycle regardless of whether a chat message went out, and to the journal
(`journalctl -u mega-revert-watch.service`) for anyone checking the host directly. If `rig-notify` ever
becomes reachable from VM 105 (an `/etc/litellm/.env` deployed here, or `LITELLM_ENV` pointed at one), the
detector calls it with no code change needed - it already tries, gracefully, every run.
