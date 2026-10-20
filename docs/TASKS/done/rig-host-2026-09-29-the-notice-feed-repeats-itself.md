---
id: rig-host-2026-09-29-the-notice-feed-repeats-itself
project: free-llm
source: owner
severity: important
evidence:
  - "109 /var/lib/rig-notify/notices.jsonl, 2026-09-29: 788 lines, the panel's own badge reading 244
    unread, before any fix in this task landed."
  - "~280 rows read '*A room finished with real commits, but never wrote up its task file.*' for the
    same few rooms - measured precisely on one of them: room `3e0b594c` (task
    `kontrl-tariff-34-benefits-not-editable`) alone accounts for 73 of 75 notices naming it over ~22 h
    (03:20-21:47 UTC), one on almost every 15-minute `room-outcome-audit.service` run, from source
    `room-outcome-audit`, kind `committed_no_writeup`. Root cause, read off the deployed code
    (devtools-stacks/host-scripts/room-outcome-audit, live md5 0e7695f6 == origin/main at the time of
    measurement): every notice from this source shared one static `--kind`
    (`room-outcome-audit/rooms`), and rig-notify's notices FILE had no dedup of its own at all - only the
    (separate) Telegram-repeat book did, and this source calls `--no-hold`, which explicitly skips that
    book. The in-script `told[task] == cid` guard is the only thing that was supposed to stop a repeat,
    and it measurably did not hold for this room across the full window."
  - "18 rows '*A room is running without a key of its own.*' - same source, already gated per-room in
    code (`told_keyless`); given no stable `--kind` at the rig-notify layer either, before this task."
  - "22 rows 'paused rooms released' from host `hypervisor`, source `rig-autodispatch`, in 24 h - despite
    `tell()` there already asking for `every_h=24`. Root cause, read off the deployed code
    (devtools-stacks/host-scripts/rig-autodispatch, live md5 d82b5180 == origin/main at measurement
    time): the throttle's own `kind` embedded the released rooms' own names
    (`\"released:\" + \",\".join(sorted(released_pauses))`), so it changed key on almost every call - the
    live state file (/var/lib/rig-autodispatch/state.json) held two different `released:...` keys for
    two overlapping-but-not-identical room lists at measurement time, proving the throttle compared a
    fresh key most of the time instead of the same one."
  - "Smaller, same shape, not separately root-caused here: 'free-llm: N task tree(s) kept because they
    hold work' (worktrees gc), 'Rooms on a lane that does not answer' (canvas-lane-follow)."
  - "review-server's own severity vocabulary (critical/urgent/warning/info/test) had no coarser read for
    the panel's unread badge - `dash_notices()`'s `summary['unread']` summed every underlying row's
    unread count with no severity floor, so a chatty warning-severity subject (or, before this fix,
    hundreds of undeduped rows) inflated the one number the owner reads first exactly as measured above."
acceptance: "notices.jsonl carries at most one row per (host, subject) pair inside a 24 h window with
  unmerged text, proven by a repeat call to rig-notify with the same --kind updating `repeats`/`last_at`
  on the existing row instead of adding one (tests/test_the_notice_feed_repeats_itself.py); the panel's
  unread badge counts only warn/action-tier subjects (test: an info-severity notice does not add to
  `dash_notices()['unread']`); committed_no_writeup reads info once its task carries a rig `## Outcome`
  section; the one-off cleanup collapsed the live notices.jsonl (611 -> 438 lines on 109,
  2026-09-29T23:05Z, backup at notices.jsonl.bak-dedup-20260929) without touching
  /var/lib/review-server/notices-read.json."
generated_by: owner
proposed_on: 2026-09-29
---

# The notice feed says a thing once

The owner's own words: "there are very many notices, outright spam." Measured on 109's
`/var/lib/rig-notify/notices.jsonl` at 788 lines with the panel's badge reading 244 unread, almost all of
it a handful of subjects repeating on every pass of whichever guard emits them - see Evidence for the
exact counts and the two root causes read directly off the deployed code.

## What changes

**rig-notify (devtools-stacks/litellm/rig-notify), the central fix.** A notice's dedup key is now the
caller's own `--kind` (a stable subject: a room, a task, a host) when it gives one, else the text's own
folded shape (`kind_of()`, unchanged) - not always the raw, ever-changing free text. A new
`merge_or_append()` folds a repeat of the same subject inside 24 h with unchanged content
(`fold` - the folded shape again, checked so a message that genuinely changed still starts a fresh row)
into the *existing* row (`repeats` + `last_at`) instead of appending a new one. This runs regardless of
`--no-hold` - that flag only ever meant "skip the *Telegram* repeat decision", and the notices FILE had no
dedup of its own to skip. `recent()`/`hold_kind()` (the Telegram leg) also now fold on the caller's
`--kind` when given, for the same reason: hashing raw text that changes every call never held either.

**The chatty emitters.**
- `room-outcome-audit`: every `tell()` now gets a stable, per-subject `--kind`
  (`committed_no_writeup:<task>:<cid8>`, `empty:...`, `unknown:...`, `no_key:<cid8>`) instead of the one
  static `SOURCE/event` string every notice from this file shared before. `save()` (the `told`/`retried`
  dedup state) is now atomic (temp + rename) rather than a bare write, closing the one way that state
  could be lost to a killed or overlapping run.
- `rig-autodispatch`: the "paused rooms released" `kind` now names the situation (`released_pauses`), not
  the varying list of rooms it happens to release this pass - `tell()`'s own `every_h=24` (already
  correct) can now actually hold. `kind` is also forwarded to rig-notify's own `--kind`.
- `committed_no_writeup`, item 2: since b964e40 (archive: «feat: a closed task says what was done, in its file and on /tasks») the rig itself writes a `## Outcome (rig, ...)` section
  into a task it closes at merge - `task_has_rig_outcome()` reads for that (open path or
  `docs/TASKS/done/`) and downgrades this specific notice to `severity=info` when it is there, since a
  room's own missing write-up is no longer the owner's problem to read about once the rig already closed
  the task out on its own account.

**The panel (devtools-stacks/host-scripts/review-server).** Every notice group gets a `tier`
(info/warn/action, off rig-notify's own five-value severity - that vocabulary is unchanged, this is only
how the panel counts). `dash_notices()`'s headline `unread` now counts *distinct unread subjects* of
warn/action tier, not summed occurrences and not info-tier chatter - both of which inflated the number
the owner reads first. Filter chips (host/category/severity) and per-row mark-read already existed
(`noticeSelect()`, `data-nread`) - checked, not added. The `/dash` notices *expander* markup was not
touched: `rig-panel-2026-09-29-nested-clickable-rows-trigger-the-wrong-action` is mid-flight on the same
file (live md5 differs from origin/main by exactly that fix plus two sibling UX fixes, all unrelated to
this task's Python-side change, verified by diff before installing); this task's patch was proven
anchor-compatible against the live file and installed without touching any of those lines. See also
`rig-panel-2026-09-29-the-notices-block-has-no-triage-only-a-count` (filed separately) - filter chips and
per-row read were, per this task's own audit, already implemented by the time that file's acceptance
would have been re-checked.

**One-off cleanup.** `rig/.rig-host-2026-09-29-the-notice-feed-repeats-itself-cleanup.py` replays
rig-notify's own fold-and-merge rule over the rows already on disk (oldest first), so the file reads as
if the fix had been running the whole time. Backup at `notices.jsonl.bak-dedup-20260929`, per the brief;
`/var/lib/review-server/notices-read.json` was not touched.

## Out of scope

- Porting this to `free-llm-core` - rig-notify lives in `devtools-stacks/litellm/` in the rig repo only;
  there is no gateway-side copy to port to (the core split's own gap, tracked separately).
- The notices-block filter-chip / per-row-read UX request and the nested-click fix - both filed and
  worked by other tasks/agents; this task only had to not collide with them, and verified it does not.
- Deduping `canvas-lane-follow`'s "Rooms on a lane that does not answer" or the worktree-gc "kept because
  they hold work" notices individually - both already carry their own per-kind throttle and were far
  smaller in the measured count; the central rig-notify fix covers them as a backstop the same way it
  covers everything else, but no source-specific fix was written for them here.

## Closed 2026-10-11

Fixed by 7193f5a7 (archive) ('the notice feed says a thing once'): rig-notify folds a repeat into the existing row (repeats / last_at), the unread badge counts only action/warn tiers, committed_no_writeup reads info once the task has an Outcome, and the one-off cleanup of notices.jsonl is idempotent with a backup. tests/test_the_notice_feed_repeats_itself.py (15 tests covering each clause).
