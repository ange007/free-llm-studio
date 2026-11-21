"""`rigcore.common.budgets` - the one table of the COUNTS that bound how often the rig tries (docs/research/2026-10-22-every-rule-that-decides-when-work-happens.md, rows D08-D11, F07, F16-F17).

A count stops a loop by what was spent, not by how long ago: it is what makes it safe for the dispatcher to hold no clock after a failed attempt (`common.cooloff`).
The clocks that stay are in `waits.py`. Pure data (HOST_SAFE). The reader keeps its own name where a test, a script or a setting reads that name (`cause.ATTEMPTS_PER_DAY`,
`config.NUDGE_LIMIT`): that name is an alias of the entry here, and an environment override reads the entry as its default. Values moved from where they were; none changed.

Not here, and why: `rooms.decide_after` (the settings registry owns it; `attempts.backstop()` derives from it), `INFRA_RESUME_LIMIT` (3 per 24 h, `canvas-lane-follow` is a script that may run without
rigcore), `HOLD_LIMIT` (20, `audit.hold`: the panel reads it from there), `BUDGET_RUNGS` and the stall rungs (liveness of a running room, not a bound on attempts).
"""

# ---------------------------------------------------------------------------------------------------- per task: rooms opened (D08, `common.cause`, `common.parked._cap_hold`)
EMPTIES_PER_SIG = 2               # rooms that left nothing, per version of the task file, before the owner is asked
ATTEMPTS_PER_SIG = 6              # rooms opened per version of the task file
ATTEMPTS_PER_DAY = 4              # rooms opened per task per day (never lifted by an edit)

# ---------------------------------------------------------------------------------------------------- per task: stop trying (D09-D11)
MAX_REJECTED = 3                  # rooms of one task its own review rejected; the next would be a fourth try at the same work (`common.parked`)
MAX_FAILED = 3                    # failed rooms with no way left: the owner; `attempts.backstop` raises it with the setting `rooms.decide_after` (`common.attempts`)
MAX_HEIRS = 3                     # handovers of one task in its lifetime; the 4th would be the 4th inheritor of one branch (`common.parked`)

# ---------------------------------------------------------------------------------------------------- fix rounds (F07)
AUTO_FIX_ROUNDS_MAX = 2           # automatic fix rounds the review's changes get (setting `AUTO_FIX_ROUNDS_MAX` overrides)
REVIEW_ROUNDS_MAX = 10            # review rounds of one record before no reviewer starts and the task is the owner's (setting `REVIEW_ROUNDS_MAX` overrides; `review.start.rounds_cap_why`)
AUTOFIX_SAME_FILE_MAX = 2         # autofix commits in a row on one branch that changed the same file; the next such change is reverted and reported (`gate.validate`)
SIDE_CAP = 2                      # rounds of each side kind (hygiene, regression, prereview, check, done_refused, build, patch - the rig applying a reviewer's patch); a round that did not move the head is refunded at most this often (`common.fixbudget`)

# ---------------------------------------------------------------------------------------------------- "N tries, then a person" (F16)
RECOVERY_LIMIT = 4                # times per assignment the rig changes the model itself (`supervise.stall`)
STALL_REVIVE_TRIES = 2            # revives of a stalled running room (setting `STALL_REVIVE_TRIES` overrides)
NUDGE_LIMIT = 3                   # nudges of one room before it is the owner's (setting `NUDGE_LIMIT` overrides)
GOAL_REDRIVES = 6                 # re-drives of a goal (setting `GOAL_REDRIVES` overrides)
REFUSAL_SWITCH_LIMIT = 2          # lane switches on a refusal streak (setting `REFUSAL_SWITCH_LIMIT` overrides)
RESUME_ITERATION_LIMIT = 3        # resumes of a room whose branch still holds nothing: each `/run` hands it a fresh step budget (`audit.hold`)

# ---------------------------------------------------------------------------------------------------- resumes of an errored room (F17, F19)
RESUME_LIMIT = 3                  # resumes of an errored or stuck room per window before it is noticed (`audit.resume`, `common.stale.TRANSIENT_RESUMES`)
TG_CONNECT_RETRIES = 2            # times a Telegram call that did not connect is made again before it is reported lost (`telegram.transport._tg_post`); a call that connected is never repeated
GOVERNOR_RESUME_TRIES = 3         # refused resumes of a room the load governor paused before it is left to the rig's other rules, paused with its record (`common.loadgov`)
DONE_COPY_REMOVE_TRIES = 3         # passes that try to remove an open task copy its done/ copy already holds, when git refuses for a reason that may pass (a race with another commit), before it is said once and left (`panel.taskwrite`)
DEMO_PROBE_PAGES_MAX = 12               # html pages of a built demo the files probe fetches (the entry page and the pages it links to) before it stops (`demo_probe`)
DEMO_PROBE_ASSETS_MAX = 80             # files (scripts, styles, images, import-map targets) of those pages the probe fetches before it stops (`demo_probe`)
CATCH_UP_HISTORY = 300                # first-parent commits of HEAD a canonical index is compared with before a stale checkout is caught up to HEAD (`common.basebranch.catch_up`)

# ---------------------------------------------------------------------------------------------------- "give up and say so" (sweeps that retried a failure that cannot change)
RESULT_CAPTURE_TRIES = 5          # failed captures of one finished room (at one status and updated time) before the agent-work sweep gives up on it and says so once (setting `rooms.result_capture_tries` overrides)
STALE_DELETE_TRIES = 3            # refusals of one room delete, for the same cause and the same record, before the stale-room sweep lists the room as undeletable and tells the owner once (setting `rooms.stale_delete_tries` overrides)

# ---------------------------------------------------------------------------------------------------- the action budget of a task room (`common.actionbudget`, `handover.end_over_action_budget`)
ACTION_BUDGET_PERCENT = 90        # the rank, in percent, of the merged rooms the budget is read at: the actions the room at that rank needed (setting `ACTION_BUDGET_PERCENT` overrides)
ACTION_BUDGET_FLOOR = 100         # the budget never falls below this many actions: a few quick merges must not cut an honest attempt on a larger task (setting `ACTION_BUDGET_FLOOR` overrides)
ACTION_BUDGET_MIN_ROOMS = 8       # fewer merged rooms than this say nothing: the step limit (`config.TASK_ITERATIONS`, the budget's ceiling) stands (setting `ACTION_BUDGET_MIN_ROOMS` overrides)
ACTION_BUDGET_MARGIN = 10        # percent added on top of that rank, so a room a few actions short of green is not cut (the owner, 2026-10-24: p90 + 10%; setting `ACTION_BUDGET_MARGIN` overrides)
ACTION_BUDGET_DAYS = 14           # days of merged rooms the budget is read from (setting `ACTION_BUDGET_DAYS` overrides)
ACTION_BUDGET_NO_PROGRESS_PERCENT = 60   # a room with no progress in its last third is cut at this share of the budget, not at all of it (docs/research/2026-11-01-calls-per-merge.md; setting `ACTION_BUDGET_NO_PROGRESS_PERCENT` overrides)
ACTION_BUDGET_PROGRESS_WINDOW_PERCENT = 33   # "the last third": the share of its actions taken so far in which a room must have edited (the diff changed) or run green (setting `ACTION_BUDGET_PROGRESS_WINDOW_PERCENT` overrides)

# name -> (kind, value, reason). The test reads this: every entry has the kind "count" and a reason.
TABLE = {
    "ACTION_BUDGET_PERCENT": ("count", ACTION_BUDGET_PERCENT, "rank in percent of the merged rooms the action budget is read at"),
    "ACTION_BUDGET_FLOOR": ("count", ACTION_BUDGET_FLOOR, "the least actions the budget of a task room may be"),
    "ACTION_BUDGET_MIN_ROOMS": ("count", ACTION_BUDGET_MIN_ROOMS, "merged rooms needed before the action budget is derived from them"),
    "ACTION_BUDGET_MARGIN": ("count", ACTION_BUDGET_MARGIN, "percent added on top of the rank of the merged rooms"),
    "ACTION_BUDGET_DAYS": ("count", ACTION_BUDGET_DAYS, "days of merged rooms the action budget is derived from"),
    "ACTION_BUDGET_NO_PROGRESS_PERCENT": ("count", ACTION_BUDGET_NO_PROGRESS_PERCENT, "share in percent of the action budget at which a room with no progress is cut"),
    "ACTION_BUDGET_PROGRESS_WINDOW_PERCENT": ("count", ACTION_BUDGET_PROGRESS_WINDOW_PERCENT, "share in percent of a room's actions in which it must have made progress"),
    "EMPTIES_PER_SIG": ("count", EMPTIES_PER_SIG, "rooms that left nothing per version of the task file, then the owner"),
    "ATTEMPTS_PER_SIG": ("count", ATTEMPTS_PER_SIG, "rooms opened per version of the task file"),
    "ATTEMPTS_PER_DAY": ("count", ATTEMPTS_PER_DAY, "rooms opened per task per day"),
    "MAX_REJECTED": ("count", MAX_REJECTED, "rooms of one task its own review rejected before the owner"),
    "MAX_FAILED": ("count", MAX_FAILED, "failed rooms with no way left before the owner"),
    "MAX_HEIRS": ("count", MAX_HEIRS, "handovers of one task in its lifetime"),
    "AUTO_FIX_ROUNDS_MAX": ("count", AUTO_FIX_ROUNDS_MAX, "automatic fix rounds of the review's changes"),
    "REVIEW_ROUNDS_MAX": ("count", REVIEW_ROUNDS_MAX, "review rounds of one record before the owner decides"),
    "AUTOFIX_SAME_FILE_MAX": ("count", AUTOFIX_SAME_FILE_MAX, "autofix commits in a row that changed the same file before the fixer stops"),
    "SIDE_CAP": ("count", SIDE_CAP, "rounds of each side kind of a fix round"),
    "RECOVERY_LIMIT": ("count", RECOVERY_LIMIT, "model changes per assignment before a person sees it"),
    "STALL_REVIVE_TRIES": ("count", STALL_REVIVE_TRIES, "revives of a stalled running room"),
    "NUDGE_LIMIT": ("count", NUDGE_LIMIT, "nudges of one room before it is the owner's"),
    "GOAL_REDRIVES": ("count", GOAL_REDRIVES, "re-drives of one goal"),
    "REFUSAL_SWITCH_LIMIT": ("count", REFUSAL_SWITCH_LIMIT, "lane switches on a refusal streak"),
    "RESUME_ITERATION_LIMIT": ("count", RESUME_ITERATION_LIMIT, "resumes of a room whose branch holds nothing"),
    "RESUME_LIMIT": ("count", RESUME_LIMIT, "resumes of an errored room per window"),
    "TG_CONNECT_RETRIES": ("count", TG_CONNECT_RETRIES, "times a Telegram call that did not connect is made again before it is reported lost"),
    "GOVERNOR_RESUME_TRIES": ("count", GOVERNOR_RESUME_TRIES, "refused resumes of a room the load governor paused before it is left paused"),
    "DONE_COPY_REMOVE_TRIES": ("count", DONE_COPY_REMOVE_TRIES, "transient refusals of removing an open task copy a done/ copy already holds before it is said once and left"),
    "DEMO_PROBE_PAGES_MAX": ("count", DEMO_PROBE_PAGES_MAX, "html pages of a built demo whose files are fetched"),
    "DEMO_PROBE_ASSETS_MAX": ("count", DEMO_PROBE_ASSETS_MAX, "files of a built demo fetched to see that each loads"),
    "CATCH_UP_HISTORY": ("count", CATCH_UP_HISTORY, "older commits of the base a canonical index may equal to be caught up to HEAD"),
    "RESULT_CAPTURE_TRIES": ("count", RESULT_CAPTURE_TRIES, "failed result captures of one room before the sweep gives up on it"),
    "STALE_DELETE_TRIES": ("count", STALE_DELETE_TRIES, "refused deletes of one stale room before it is listed as undeletable"),
}
