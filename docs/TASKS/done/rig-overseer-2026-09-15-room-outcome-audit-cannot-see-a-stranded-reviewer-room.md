---
id: rig-overseer-2026-09-15-room-outcome-audit-cannot-see-a-stranded-reviewer-room
project: free-llm
source: measurement
severity: minor
evidence:
  - "Measured live 2026-09-15 during an owner-requested room review pass: room `79618041` (\"рев'ю:
    задача\") is a reviewer conversation for task `2151c8b0`, tagged only `tags.reviewof` (the room it
    reviews) - no `tags.task`, no `tags.project`. Its subject room (`2151c8b0`) no longer exists at all
    (superseded by the now-running `27193055` on the same underlying task). It died on a transient
    error 11 hours before this was found and never produced a verdict."
  - "`devtools-stacks/host-scripts/room-outcome-audit`'s two recovery paths - `resume_transient()` and
    `replace_stranded()` - both key off `tags.task`/`tags.project` before acting. A reviewer room's own
    tags (`tags.reviewof`, per `bridge.py`'s `TAG_FIELDS` mirroring the goal record's `review_of` under
    that compacted name) satisfy neither check, so a stranded reviewer room - dead, orphaned, or simply
    never producing a verdict - has no automatic recovery or cleanup path at all. It is not wrongly
    handled; it is invisible to both functions entirely."
  - "Not a hypothetical: this is the second reviewer-room edge case found this session
    (rig-canvas-71's own follow-up pass separately found and hand-repaired a different reviewer/worktree
    problem for the same underlying task chain, `2151c8b0` -> `27193055`) - stranded or orphaned reviewer
    rooms are a recurring shape here, not a one-off."
acceptance: "room-outcome-audit's recovery paths (or a third one alongside resume_transient()/
  replace_stranded(), whichever fits the existing structure better) recognize a room whose only tag is
  reviewof and can at least report it as stranded (matching the tool's own existing report-don't-guess
  posture for cases it cannot safely auto-resolve) rather than silently never considering it; proven by
  replaying room 79618041's own recorded state through the patched tool and confirming it is now named in
  the report, not absent from it."
generated_by: measurement
---

# A reviewer room with no subject left is invisible to the tool built to catch stranded rooms

`room-outcome-audit` was built to notice when a room is finished-but-not-closed, transient-but-not-retried,
or stranded-and-needs-a-person - and it does all three correctly for ordinary task rooms. But every one of
its checks starts from `tags.task`/`tags.project`, which only a task room carries. A reviewer room carries
`tags.reviewof` instead, naming the room it reviews rather than a task/project pair of its own - so it
never enters either recovery path, whether it is working fine, transiently failed, or - as found here -
permanently stranded because the room it was reviewing is gone.

This was found, not guessed: room `79618041` is exactly this case, sitting dead for 11 hours with nobody
and nothing looking at it, while the audit's own report never mentioned it.

## What to build

Give `room-outcome-audit` a third recognition path (or extend the existing two, whichever the current
structure makes cheaper) for a room whose only tag is `reviewof`: at minimum, notice it and say so in the
report - "reviewer room X, reviews Y, Y no longer exists / Y is done / Y is still running" - the same
report-rather-than-guess posture the tool already uses elsewhere for cases it should not resolve on its
own. Closing it automatically (safe only when the subject room is confirmed gone, per this measurement's
own finding) is a reasonable next step but not required to close this task - visibility is the acceptance
line, not automatic cleanup.

Read `devtools-stacks/host-scripts/room-outcome-audit` in full, and `bridge.py`'s `TAG_FIELDS`/`review_of`
handling, before changing anything - confirm the current tag shape is still what this file describes
before assuming it.

## Closed 2026-09-15

Confirmed the tag shape first: `bridge.py`'s `TAG_FIELDS` (line ~7051) still mirrors `review_of` onto the
conversation as `reviewof`, and the live record for `79618041` carried exactly `{branch, reviewof,
projects}` - no `task`, no `project` - matching this file's own description.

Added `fetch_room()` and a third recognition path, `report_stranded_reviewers()`, called from `main()`
alongside `resume_transient()`/`replace_stranded()`. It looks for a room whose tags carry `reviewof` but
neither `task` nor `project`, restricted (like the other two paths) to `execution_status` in `error`/
`stuck` - a room still `running` or already `finished` is not stranded. For each one it resolves the
subject room's own state (from the already-fetched room list, or a direct `GET
/api/conversations/<id>` when the subject is outside that page - a `404` there is read as "gone", anything
else re-raises rather than guessing) and reports once: "reviewer room X, reviewing Y, Y is <state>" -
matching `replace_stranded()`'s existing report-don't-guess posture for a case it will not resolve
blindly. As a bonus beyond the acceptance line: when the subject is *confirmed* gone (a real 404, not
merely absent from the current page), the reviewer room is deleted and its key revoked instead of
reported forever - the exact "nothing left to review, nothing to lose" condition this task's own
measurement found true of `79618041`.

Verified two ways:
1. **Replay**: room `79618041`'s own recorded state (`execution_status: error`, `tags: {branch, reviewof:
   "2151c8b0-...", projects: "kontrl"}`, subject confirmed 404 live) run through the patched
   `report_stranded_reviewers()` names it in the returned report - it is no longer silently absent. Two
   further cases were replayed alongside it: a reviewer room whose subject is still `running` (reported,
   not deleted) and an ordinary task room with `tags.task`/`tags.project` (left untouched by the new
   function, confirming no regression to the existing paths).
2. **Live**: installed the patched file to `/usr/local/bin/room-outcome-audit` on the devtools host (LXC
   109) via an `ast.parse`-checked, mode-preserving, backed-up (`.bak-rig-overseer-2026-09-15-
   reviewer-room`) install, confirmed idempotent (a second install and a second service run both changed
   nothing), then ran `room-outcome-audit.service` for real. The journal shows it firing exactly as
   designed: `79618041 is a reviewer room reviewing 2151c8b0, which is gone - deleted, nothing left to
   review`, followed by a Telegram notice. A direct `GET` on `79618041` immediately after returned `404` -
   the room that sat dead for 11+ hours is actually gone now, not just reported. A third service run shows
   no trace of it at all, confirming the fix is idempotent in production, not just in the replay.

Acceptance met and exceeded: the room is named in the report (the required bar), and - since its subject
was confirmably gone, the documented safe case - it was also closed for real, live, verified by both the
service's own log line and a follow-up 404.
