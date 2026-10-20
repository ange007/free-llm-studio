---
id: rig-bridge-65-a-room-with-no-branch-in-its-own-record-never-gets-reviewed
project: free-llm
source: measurement
severity: major
evidence:
  - "Owner's own report, 2026-09-14: a finished room gave a result with no merge-related buttons at all -
    not a gate-rendering problem (rig-panel-49/52/53, already closed), the room itself never reached the
    point of having anything to gate."
  - "Confirmed live on room 93547f2e (task vicus-e2e-60-twenty-eight-red-after-yesterdays-work, finished
    2026-09-13 21:55 with a real, verified outcome: 61 passed, 18 skipped, 0 failed): its own goal record
    (/data/run-snapshots/93547f2e....goal.json) is `{outcome, outcome_note, outcome_quote, outcome_said,
    committed: true}` - no `branch` key at all, though the same room's own canvas conversation tags do
    carry `branch: task/vicus-vicus-e2e-60-twenty-eight-re-93547f2e` (visible via
    dash_rooms()/the panel, which reads it from conv tags, not from this file)."
  - "goal-watch.py (the /data/tools/goal-watch.py script the bridge's watchdog runs on a timer) reads
    `branch = row.get('branch')` at line 211 and gates its entire commit+review+merge-ask block on
    `if branch or not row.get('committed'):` (around line 218). With `branch` absent and `committed`
    already `true` from an earlier pass, that condition is false on every subsequent pass, permanently -
    confirmed live by re-running goal-watch.py manually and watching it print only 'план закритий (-)'
    for this cid and nothing else, the exact same as the timer's own recorded passes going back to
    21:57:43 on 2026-09-13, roughly every 3 minutes, all silent past that one line."
  - "goal-watch.py never writes row['branch'] anywhere in the file (grepped) - it only ever reads it, three
    times (lines 119, 200, 211), so a room whose record never had that field set is stuck from the moment
    its plan first closes, not from anything that happens afterward."
acceptance: "a real finished room whose goal record lacks 'branch' still gets committed, reviewed and
  asked about (or correctly refused for a real reason, e.g. a red run) on the very next watchdog pass -
  proven on 93547f2e itself, which is real, currently stuck, and does not need to be reproduced
  synthetically: run goal-watch.py after the fix and confirm it proceeds past 'план закритий' for this
  exact cid."
generated_by: measurement
---

# The record that should carry the branch never got it, and only ever loses

`goal-watch.py` treats `row.get('branch')` as the thing that tells it whether there is real work to
commit and review - reasonable, since a room with no branch has nothing on disk to look at. What it
doesn't account for is a goal record that legitimately has no `branch` field (never written, for whatever
reason upstream) *while the room's own canvas conversation absolutely does carry one in its tags* - the
same duality this rig has already hit once tonight in a different function (`rig-bridge-64`, where
`announce_orphans()` trusted conv tags for its "is this ours" check while a completely different
mechanism removed Telegram bindings without updating them). Here it runs the other way: the watchdog
trusts its own file's field and never falls back to the tag the conversation itself carries, so a room
whose record is missing `branch` looks, forever after its first commit, exactly like a room with nothing
left to do - which for `vicus-e2e-60` is the opposite of true: it has a real, green, fully-described
outcome sitting uncommitted-for-review on a real branch nobody is looking at.

## What to check before fixing

Read `goal-watch.py` in full, and find where a room's goal record is *supposed* to get its `branch` field
written in the first place (this is not this file's job - it only reads the field, per the grep above -
so look at whatever writes the initial record at dispatch time, in `bridge.py`, and work out why this
room's record has everything else but that one field). Two things are worth fixing, not necessarily only
one: whatever writes the record at dispatch should not be able to omit `branch` when a room genuinely has
one (a worktree-dispatched room always does), and `goal-watch.py` itself should not treat an absent
`branch` field as equivalent to "no branch exists" when the conversation's own tags say otherwise - reading
the tag as a fallback, the same pattern already used in `announce_orphans()` and `dash_rooms()`.

## What "closed" means

`vicus-e2e-60`'s own room, `93547f2e`, is the live reproduction - it does not need a synthetic conflict or
a disposable test project. After the fix, the very next watchdog pass (or a manually triggered one) should
carry it past "план закритий" into the commit/review/merge-ask sequence, and the panel/Telegram should show
whatever that sequence produces (most likely an independent reviewer being dispatched, since the outcome
is real and green) rather than continued silence.

## Closed, 2026-09-14

### Why `93547f2e`'s record actually lacked `branch`

Read `bridge.py` fresh (fast-forwarded onto `main` after `rig-bridge-64` merged, per instructions) before
touching anything. The room's own conversation tags (`oh_get`'d live) carry `"source": "panel-dispatch"` -
this room was never created through `bridge.py`'s `start_conversation()` at all. It was dispatched by the
review panel (`host-scripts/review-server`, outside this container), whose own `record_outcome()` docstring
says plainly: *"The bridge does [write a goal record] for the rooms **it** creates. It cannot do it for
these, and not by oversight: ... a panel dispatch tags the conversation and writes no goal record."* So a
panel-dispatched room having no bridge-side `.goal.json` at all is the documented, deliberate design - not
itself a bug, and not something this task changed (changing `review-server`'s dispatch contract was out of
scope and not what broke here).

What *is* a bug, and what actually destroyed the field: `recall_goal()` falls back to the conversation's
tags only when its own file can't be read, and only tries that fallback **once per process**
(`_TAGS_TRIED`). Live container logs (`docker logs oh-telegram`, this container's uptime spans all of
2026-09-13) show `announce_orphans()`'s periodic sweep calling `recall_goal('93547f2e...')` repeatedly for
hours before the room finished, each time logging `запису немає, істотне взяв із теґів розмови (N полів)` -
the tag fallback succeeding, in memory, and being thrown away without being persisted, because nothing
before this fix ever did that. By the time the room actually finished and `capture_outcome()` called
`recall_goal(cid) or {}` to build the row it was about to write the outcome onto, `_TAGS_TRIED` already had
this cid marked "tried" from one of those earlier, unrelated sweep calls - so it got back `None`, not the
tag data, even though the tags were unchanged and still had `branch`. `capture_outcome()` wrote a brand new
`.goal.json` with only `outcome`/`outcome_note`/`outcome_quote`/`outcome_said`/`committed` - `branch` gone,
not because the tags ever lost it, but because the one in-process attempt to read them had already been
spent by a caller that never saved what it found.

This is a real gap in `recall_goal()`, not an artifact of an older code path: any panel-dispatched room,
dispatched today, hits it the same way, every time something reads its goal before it finishes.

### The two fixes

**1. `bridge.py`'s `recall_goal()` now persists a successful tag-recovery immediately** (`rig/.a-room-with
-no-branch-in-its-own-record.py`), instead of only holding it in memory for the one try `_TAGS_TRIED`
allows. The next reader - however soon, including one already in flight - finds a real file with `branch`
in it rather than an empty cache entry. This prevents a *future* panel-dispatched room from losing the
field this way; it does not repair a record that already exists (a file, once present, is trusted over tags
unconditionally - correctly, since a bridge-dispatched room's file is always the fuller source once
written).

**2. `goal-watch.py` (live at `/opt/stacks/oh-telegram/data/tools/goal-watch.py` on LXC 109, not
previously mirrored anywhere in this repo) now falls back to the conversation's own tags when
`row.get("branch")` is empty**, via `b.tags_recall(cid)` - the same fallback `announce_orphans()` and
`dash_rooms()` already use for the identical tags-vs-incomplete-record duality - and persists the recovered
branch back into the row so the lookup isn't repeated every pass (`rig/.goal-watch-branch-tag-fallback.py`).
This is the fix that actually unblocks `93547f2e`: `goal-watch.py` reads its `*.goal.json` files directly
(`glob` + `json.load`), never through `recall_goal()`, so fix 1 alone would never have reached an
already-existing, already-incomplete record.

**A neighbouring gap noticed, not folded in:** `goal-watch.py` had no repo mirror and no bind mount (unlike
`bridge.py`, which `compose.yaml` explicitly binds over the image for exactly this reason). A plain snapshot
was added at `devtools-stacks/oh-telegram/goal-watch.py` (md5-verified equal to the live file) so this fix
is at least visible in history, but it is not wired to stay in sync automatically. Filed separately:
`docs/TASKS/proposed/rig-bridge-2026-09-14-goal-watch-py-had-no-repo-mirror-or-bind-mount.md`.

### Verification

Both patch scripts (idempotent, `ast.parse`-checked, `.bak-<slug>`-backed with mode preserved via
`shutil.copystat`) were dry-run against copies on LXC 109 first, diffed to confirm exactly the intended
hunk, then installed for real against the live files (`/opt/stacks/oh-telegram/bridge.py` and
`/opt/stacks/oh-telegram/data/tools/goal-watch.py`), each backup confirmed present with matching mode.
`oh-telegram` was restarted (`docker compose restart oh-telegram`) since `bridge.py` changed; logs afterward
show a clean startup (bot line, webhook listening, no tracebacks) and the other real in-flight rooms
(`01638acd`, `6f21908a`, `2151c8b0`) still being served normally in subsequent passes - none of them were
deliberately touched by this task's testing, only advanced by `goal-watch.py`'s own normal per-pass sweep,
which processes every pending record regardless of who triggers the pass.

`goal-watch.py` was then run directly inside the container (`docker exec oh-telegram python3
/data/tools/goal-watch.py`), the same way the original investigation reproduced the stall. Output for
`93547f2e` no longer stops at "план закритий (-)": it proceeded to `прогін власним виміром: None | не знаю,
який проект міряти` (the gate's own run-measurement, inconclusive here - a separate, pre-existing concern,
not this task's) and then `рев'ю ще йде (21bf0ff2)` - **an independent reviewer was dispatched.**
`93547f2e`'s own `goal.json` afterward:

```
{"outcome": "done", ..., "committed": true,
 "branch": "task/vicus-vicus-e2e-60-twenty-eight-re-93547f2e",
 "review_cid": "21bf0ff2-6549-4d2c-815b-3b3c183e2937"}
```

`branch` is present (recovered from tags and persisted, exactly as designed) and `review_cid` names a real
reviewer conversation. Checked directly: that conversation (`21bf0ff2...`) is `running`, titled `рев'ю:
задача`, with its `working_dir` pointed at `93547f2e`'s own worktree
(`/workspace/.worktrees/93547f2e-bc20-4407-8e46-839e661a773b/vicus`) - a real, independent review of the
real branch, in progress. The room's own task conversation (`93547f2e` itself) remains `finished`, as
expected - it is the reviewer that is now doing the work this task was stuck waiting to start.

The repo's own mirrors were updated to match the live files exactly (md5-verified):
`devtools-stacks/oh-telegram/bridge.py` (existing mirror, patched) and the new
`devtools-stacks/oh-telegram/goal-watch.py` (first mirror of this file).
