---
id: rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel
project: free-llm-studio
source: owner-request
severity: minor
depends_on:
  - rig-canvas-2026-09-16-plan-make-a-large-refactor-survivable
evidence:
  - "Phase 3 of the parent plan, deliberately not built the same night as Phase 1/2: `resume_counts`
    (room-outcome-audit's new per-room resume tally, `/var/lib/review-server/room-audit.json`) is cheap
    to forward - `review-server`'s `dash_rooms()` already reads that file for `rig-panel-85`'s
    held/gave-up pills, so this is the same `room_holds()` read plus a couple more fields. The other
    half is not cheap: `commit_progress_recover()`'s own ladder state (`calls`, `rung` per conversation)
    lives in `oh-telegram`'s own `STATE`, persisted at `STATE_PATH` inside the bridge's container -
    confirmed at deploy time to default to `/data/state.json` (`bridge.py`, `STATE_PATH = os.environ.get(
    \"STATE_PATH\", \"/data/state.json\")`), and it was not confirmed during that session whether that
    path is bind-mounted anywhere `review-server` (a separate host process/container) can read it."
acceptance: "A room `commit_progress_recover()` has nudged shows which rung it is on (1/2/3), how many
  calls, and since when, on the panel's Rooms tab - distinguishable from a plain `running` row the same
  way `rig-panel-85` made a held room distinguishable from a plain `error` row. At minimum: (1) confirm
  whether oh-telegram's `STATE_PATH` file is host-visible to `review-server` as-is, or decide how the
  ladder state should reach it (a new small HTTP read from oh-telegram, a second state file written
  somewhere already shared, or similar - a real design decision, not assumed here); (2) `resume_counts`
  from `room-outcome-audit`'s state (already host-visible, already read by `review-server`) surfaced the
  same way as a lower-cost first step, independent of (1); (3) both in `uk` and `en`, following
  `heldBits()`'s pattern exactly rather than inventing a second one."
generated_by: claude-sonnet-5
proposed_on: 2026-09-16
priority: P2
estimate_h: 2
triage: "resume_counts only set in room-outcome-audit; not read by review-server or rigcore/panel (2026-10-13)"
---

# Forward the no-commit ladder's state to the panel

Phases 1 and 2 of the parent plan are built, tested (`.scratch/test_phase1_resume_limit.py`,
`.scratch/test_phase2_commit_guard.py` - both import the real shipped modules and monkeypatch only their
networked calls) and deployed live to 192.168.1.232 the night this was filed. Phase 3 - making the stall
visible on the panel, the same treatment `rig-panel-85` gave a held room - was explicitly left for a
separate pass: it is real design work, not a mechanical extension, because the two halves of the state
this would forward live in two different places with two different amounts of remaining work.

## The cheap half: `resume_counts`

`room-outcome-audit`'s new `RESUME_ITERATION_LIMIT` axis (this plan's Phase 1) keeps its count in
`known["resume_counts"][cid]`, inside the same `/var/lib/review-server/room-audit.json` that
`rig-panel-85` already taught `review-server`'s `room_holds()` to read for `held`/`held_gave_up`. Adding
`resume_counts.get(cid, 0)` to that same read and threading it through to `dash_rooms()` and `heldBits()`
(or a sibling function next to it) is close to mechanical - follow `rig-panel-85`'s own file
(`docs/TASKS/done/rig-panel-85-a-held-room-and-an-abandoned-one-say-the-same-word.md`) for the exact
pattern: read once per page load, add fields to the row, a pill with the explanation in `title`, `uk`
and `en` labels both.

## The open half: the ladder's own rung/calls state

`commit_progress_recover()` (Phase 2, `devtools-stacks/oh-telegram/bridge.py`) keeps its state in
`STATE["commit_guard"][cid] = {"calls": N, "rung": R}`, inside `oh-telegram`'s own `STATE`
(`STATE_PATH`, default `/data/state.json`, read by `load_state()`/written by `save_state()` - the same
state file every other per-conversation flag in that bridge already lives in). Whether `review-server`
can read this file directly depends on whether it is bind-mounted somewhere visible outside
`oh-telegram`'s own container - not confirmed during the session that built Phases 1/2. If it is not,
the options are (roughly, cheapest first): a small read-only HTTP endpoint on the bridge that
`review-server` polls, a periodic export of just the `commit_guard` sub-dict to a file `review-server`
already reads (mirroring how `room-audit.json` already crosses the room-outcome-audit/review-server
boundary), or accepting the two panels of information staying separate for now. Whichever is chosen
should be argued in the task that does this, not assumed here.

## What not to do

Do not duplicate `rig-panel-85`'s mechanism - extend `room_holds()`/`heldBits()` (or add one sibling
function following the identical shape) rather than inventing a second, parallel rendering path for
what is, from the operator's point of view, the same kind of fact: a room quietly not making progress,
and what this rig is already doing about it.
