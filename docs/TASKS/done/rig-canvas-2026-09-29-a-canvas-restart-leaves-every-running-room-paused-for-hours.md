---
id: rig-canvas-2026-09-29-a-canvas-restart-leaves-every-running-room-paused-for-hours
project: free-llm
source: owner
severity: major
evidence:
  - "agent-canvas was recreated at 04:26:39 UTC (docker `State.StartedAt`, `RestartCount` 0 - a
    recreate, not a crash), most likely by an `oh-provision` run during rig-core step 00."
  - "The four rooms running at that moment - `aa43442d` (kontrl-tariff-34), `819c0fc8` (pie-js-04),
    `53e766fa` (foundation-test-13), `479478ed` (vicus-prod-47) - were all left `paused` by OpenHands,
    and nothing resumed them for up to 6 hours."
  - "The bridge logged `events <cid> HTTPConnectionPool(host='agent-canvas', port=8000): Max retries
    exceeded` at 04:26:34-49 for all four - the exact moment of the recreate."
  - "The operator resumed three of the four by hand via `/api/dash/room` `action: run` at ~13:45 UTC.
    The fourth, `479478ed`, was by then superseded: `8d7a5ef7` already continues vicus-prod-47's own
    branch."
  - "`canvas-lane-follow` already has `resume_held_rooms()` (whose `RESUMABLE` tuple includes `paused`)
    and `resume_infra_error_rooms()` (for `error` rooms with an infra `ConversationErrorEvent`), but
    neither one fires here: `resume_held_rooms()` only runs from the branch where a systemic lane pause
    file was just lifted, which never happened this night, and `resume_infra_error_rooms()` only looks
    at rooms in `error`, never `paused`."
  - "`oh-provision` step 6 runs `docker compose up -d --build` for every stack whose directory exists,
    agent-canvas included, on every run, whether or not `--force` was given and whether or not a room
    is running under it - the only gate `--force` carries today is step 1's file-overwrite decision."
acceptance: "(1) `canvas-lane-follow` resumes a room that went `paused` within a short window of
  agent-canvas's own `State.StartedAt` and that no person stopped (no matching `room stop` in
  `actions.log` around that time), gated on the guard saying a lane is usable, at most once per
  canvas start per room, and leaves alone both a person-stopped room and a superseded attempt of the
  same task. (2) `oh-provision` refuses to recreate agent-canvas while any room is `running` unless
  `--force` is given, printing the running rooms, and triggers the same resume pass right after the
  canvas answers healthy whenever it did bring agent-canvas up. Both proven by tests that fail against
  the pre-fix files and pass against the fix, plus a live dry run of each."
generated_by: owner-measurement
proposed_on: 2026-09-29
---

# A canvas restart leaves every running room paused for hours, and nothing knows to look

`agent-canvas` is one container serving every open conversation. Recreating it (a redeployed image, a
rewritten `.env`, a re-run `oh-provision`) drops every open HTTP connection at once - the bridge sees
`HTTPConnectionPool(...): Max retries exceeded` on each one - and OpenHands settles every room that was
`running` at that instant into `paused`. That status is indistinguishable, in `execution_status` alone,
from a room a person stopped on purpose through the panel's own stop button. Nothing on this rig has
ever told the two apart, so nothing has ever auto-resumed the first kind, and a room the canvas itself
interrupted can sit `paused` - holding its whole project locked in `rig-autodispatch` - until a person
happens to notice and click "run" by hand. Measured 2026-09-29: four rooms, up to 6 hours, three
resumed by hand and the fourth already superseded by then.

## What changes

1. **`canvas-lane-follow`** gets a new pass, `resume_canvas_restart_paused_rooms()`, run alongside the
   existing `resume_infra_error_rooms()`: for each `paused` room whose `updated_at` falls within a
   short window of agent-canvas's own `docker inspect --format '{{.State.StartedAt}}'`, and which
   `actions.log` does not show a person stopping around that same moment, and which is still the
   latest attempt of its task (no newer room already tagged with the same task) - resume it through
   the panel's own `/api/dash/room` `run` path, the same one a person's click takes. At most once per
   canvas start per room (tracked in the existing state file), gated on the same "a lane actually
   answers" guard `resume_infra_error_rooms()` already checks, and said once as a single notice
   listing everything this pass resumed.
2. **`oh-provision`** step 6 (and any other rig script that brings `agent-canvas` up the same way)
   checks, before recreating it, whether any room is `running`; if one is and `--force` was not given,
   it leaves `agent-canvas` alone, prints the running rooms, and brings up every other stack as before.
   `--force` (already the flag for "overwrite a stack that exists") now also means "yes, recreate it
   anyway". Either way - forced through, or nothing was running to begin with - once the canvas
   answers healthy again, it runs `canvas-lane-follow` once so a room this exact run paused gets
   resumed straight away rather than waiting for the next timer tick.

## Out of scope

- Making the recreate itself not drop connections (a different container model, a proxy that queues
  requests across a restart) - out of scope; this only shortens how long a dropped room sits unnoticed.
- `stack-update.sh`'s own `docker compose up -d` loop touches agent-canvas too, but its images are
  pinned by digest there, so an unchanged pin does not recreate the container in practice - not
  re-guarded here unless a live case shows otherwise.
- Distinguishing "who paused it" from canvas's own event stream (`source: user/agent/environment`) in
  general - this only uses `actions.log`'s own `room stop` record, which is the one place a person's
  panel click is already written down.

## Outcome (2026-09-29)

Implemented in `devtools-stacks/host-scripts/canvas-lane-follow` (`resume_canvas_restart_paused_rooms()`,
`canvas_started_at()`, `_epoch()`, `_person_stopped_around()`, `ACTIONS_LOG`, wired into `main()` beside
`resume_infra_error_rooms()`) and `devtools-stacks/host-scripts/oh-provision` (`canvas_running_rooms()`
plus the guard in step 6, and the new step 7a that runs `canvas-lane-follow` once the canvas answers
healthy). Installed via an anchored, idempotent patch script,
`rig/.a-canvas-restart-leaves-every-running-room-paused-for-hours.py`.

- **Tests (failing first):** `tests/test_canvas_lane_follow_resumes_canvas_restart_paused_rooms.py` (12
  cases, including a pre-fix proof against origin/main's HEAD at the time, `640a4d2` (archive: «docs: move rig-core step 02 (common) to done»), showing the old
  file has no such function at all) and
  `tests/test_oh_provision_guards_agent_canvas_while_a_room_runs.py` (6 cases, executing the real
  `bash oh-provision` in its default dry run against a scratch mirror with `docker`/`curl` stubbed on
  `PATH`, plus the same pre-fix proof). Full tier-1 suite run on real Linux (LXC 109, a git clone of the
  bundled worktree so `git show <sha>:<path>` pre-fix proofs could resolve real history):
  **1241 passed, 4 skipped, 1 failed** - the one failure
  (`test_rigcore_common_canary.py::test_patching_bridge_log_reaches_the_unmoved_caller_through_rigcore_common`)
  is pre-existing, unrelated (rig-core module-forwarding canary, owned by a different task track),
  order-dependent (passes alone), and reproduces identically with none of this task's files touched.
- **Live install and parity:** `canvas-lane-follow` had exact parity with `origin/main` before this
  change (`e4e2ef08...`); after installing the patch script on 109, live md5 `3cb3cdfd5d71bc7a94a4db6036b65e0a`
  equals the repo copy exactly. `oh-provision` did **not** have parity beforehand: the live copy on 109
  (`1fb5f6f1...`) predates two unrelated changes already on `origin/main` (the rig-core step 00 install
  step, and the `deny-canonical-tree-writes.py`/`deny-npm-install.py`/`obs-cap-guard.py` hooks-list fix) -
  someone else's unfinished install, not this task's to carry. The patch script is anchored only on the
  regions this task changes, so it applied cleanly without touching that gap: live md5 after install is
  `63e0a8bbd5f5b6a0be14753b0e5a15b6`, and a diff against the repo's own `oh-provision` shows *only* that
  pre-existing, unrelated gap remains - nothing else differs. That gap is real and worth its own task
  (oh-provision has not been redeployed since two prior changes landed on `origin/main`) but is out of
  this task's scope.
- **Live dry-run proof, the resume pass:** with `_run_room` and `save()` stubbed (no POSTs, no state
  writes) and everything else real - the live `guard.json`, the live `/conversations/search`, the live
  `docker inspect agent-canvas` - `resume_canvas_restart_paused_rooms()` returned `[]`. The one room
  still `paused` from the incident, `479478ed` (vicus-prod-47-no-checkout), is correctly not resumed:
  it is superseded by `8d7a5ef7` (created 08:10:01, later than `479478ed`'s 2026-09-28). The other three
  measured rooms (`aa43442d`, `819c0fc8`, `53e766fa`) now read `finished` - already resolved by the
  operator's own by-hand resume, exactly as the incident described.
  - Noted, not fixed here (shared with the pre-existing `resume_held_rooms()`/`resume_infra_error_rooms()`,
    not introduced by this task): the conversations search this pass reads is `limit=20`, and on the live
    host right now that window does not include `479478ed` at all (48 conversations total, and the
    API's own ordering is not a plain recency sort) - so today it is excluded before either the
    superseded check or the timing check ever sees it. The acceptance's two allowed outcomes ("none, or
    only 479478ed skipped as superseded") are still met either way, but the `limit=20` window is worth
    its own task if the fleet grows.
- **Live dry-run proof, the oh-provision guard:** ran the real, installed `/usr/local/bin/oh-provision`
  on 109 with no arguments (its own default is a dry run - nothing was ever at risk of being applied).
  No room was `running` at the time, so the guard correctly found nothing to refuse: step 6 still lists
  `[would do] agent-canvas up -d --build`, and the new step 7a prints
  `[would do] canvas-lane-follow (resumes a room this restart left paused)`. The refusal branch itself
  (`--force` required, running rooms printed) is proven by the pytest suite above (real `bash` execution
  on 109, stubbed `docker`/`curl`), not by a second live run - deliberately: manufacturing a real
  `running` room on the live canvas to exercise the refusal message was judged not worth the disruption
  for a branch the test suite already proves against the real script.
- **Not exercised live:** an actual canvas recreate under a real running room (the `--force` acceptance
  path end-to-end against the real canvas), and a real person-stopped-room case for
  `_person_stopped_around()` (no live `actions.log` line happened to fall in a restart window during
  this task). Both are covered by the unit tests instead.

Commit: see the repo's own log for this task's commit hash (message starts `feat: a canvas restart no
longer leaves every running room paused for hours`).
