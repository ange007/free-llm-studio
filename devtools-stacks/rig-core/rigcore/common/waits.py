"""`rigcore.common.waits` - the one table of the clocks that decide WHEN work happens (docs/research/2026-10-22-every-rule-that-decides-when-work-happens.md, section 9.2).

A time may stand between a task and its next attempt for five reasons only, and each is a `kind` here:

    lane_back    a lane or link that is dark answers again at a time the gateway knows; until then it is not asked
    measurement  something could not be measured (a base run, a check, a tree that did not come back, a refresh): it is asked again after this long, not on every tick
    look         the bridge's own look at a finished room's tree: how long it may take before the answer is `unknown`
    owner_veto   the owner's window to stop or answer something the rig would otherwise do alone
    spacing      two wakes of the same thing are not closer than this (a debounce): it only shortens a wait, never adds one

Everything else that decides what happens next is a CAUSE (`rigcore.common.cause`, `rigcore.common.ladder`) or a STATE (a park, a hold, a place), never a clock. A change that adds a
cause of "what next" names the clocks it retires; `tests/test_waits_registry_2026_10_23.py` checks this table, the counts in `budgets.py` and every other time constant of the code.

Pure data, no I/O (HOST_SAFE). The reader keeps its own name where a test, a script or a setting reads that name (`cause.LOOK_GRACE_S`, `onbase.RETRY_S`, `config.AUTOMERGE_DELAY_MINUTES`):
that name is an alias of the entry here, and an environment override reads the entry as its default. Values moved from where they were; none changed.
"""

LANE_BACK, MEASUREMENT, LOOK, OWNER_VETO, SPACING = "lane_back", "measurement", "look", "owner_veto", "spacing"

# ---------------------------------------------------------------------------------------------------- lane_back
UNKNOWN_PAUSE_S = 60              # a lane-pause file that cannot be read: starting into dead lanes is the costly mistake, so the pause is assumed for this long (`common.lanepause`)
SHORT_HOLD_S = 180                # a hold on a link shorter than this is waited out inside the room's own call (the gateway's chain deadline minus a link's minimum); a longer one is not a free link

# ---------------------------------------------------------------------------------------------------- measurement
MEASURE_AGAIN_S = 600             # a measurement the rig could not make is asked again after this long: a refused tree (`gate.tree`), a runner that could not start (`gate.check`), a base run
#                                   with no verdict (`onbase`), a held project's base (`dispatcher.eligibility`), a merge measured with no verdict (`merge.breaker`)
RESTORE_RETRY_S = 900             # a tree that did not come back (or was released again) is re-added after this long, not on every pass (`gate.check`)
REFRESH_RETRY_S = 300             # a base refresh that waited (the room was working, the tree had edits) is tried again after this long (`gate.refresh`)
MEASURE_UNKNOWN_AGAIN_S = 1800    # a merge-side measurement that said "unknown" is not repeated more often than this (`merge.policy`)
NOT_MEASURED_KEEP_S = 3600        # a library project's "not measured" is kept per head for this long, not asked again (`gate.tests`)
EDGE_MEASURE_DEADLINE_S = 30 * 60  # the one check the action-budget edge runs off the events loop: still not measured after this long, the room is cut as before (`handover`)
EDGE_MEASURE_POLL_S = 30          # that run waits for another rig step measuring the same room in steps of this long (`handover`)
LOAD_READING_STALE_S = 300        # a load-governor state older than this holds nothing: a governor that stopped keeps no dispatch off and no room paused (`common.loadgov`)
LOAD_PAUSE_SETTLE_S = 600         # a room the load governor paused may read `running` this long: `/pause` lands when the step in flight ends (`common.loadgov`)
TG_CONNECT_RETRY_S = 3            # a Telegram call that did not connect (network blip, DNS) is made again after this long, and after twice this long the next time (`telegram.transport`)
KEY_MINT_RETRY_S = 300            # a room key the panel did not mint is asked again after this long: no start that must have one is tried sooner, by any process of the
#                                   host (`dispatch.mint_refused_recently`), and a queued start that did not start waits as long before it is tried again (goal-watch)
DEMO_PROBE_TIMEOUT_S = 5              # one fetch of a built demo page or file: a demo that does not answer in this long is not read, never a failed preview (`demo_probe`)
DEMO_PROBE_TOTAL_S = 60                # the whole probe of one built demo: past this it stops and reports what it found (`demo_probe`)

# ---------------------------------------------------------------------------------------------------- look
LOOK_GRACE_S = 2 * 3600           # how long a finished room's tree may stay unlooked-at (the bridge's look) before the answer is `unknown` (`cause.LOOK_GRACE_S`, `records.LEFT_WORK_GRACE`)

# ---------------------------------------------------------------------------------------------------- owner_veto
AUTOMERGE_DELAY_MINUTES = 30      # auto-merge waits this long after it schedules a merge: the owner's window to press "stop" (setting `AUTOMERGE_DELAY_MINUTES` overrides)
RERAISE_MERGE_AFTER_S = 6 * 3600.0  # a merge card nobody answered is asked again after this long (`decide.maybe_reraise_merge_card`)
PAID_CONSENT_WAIT_S = 12 * 3600   # a first-level stage's paid-rung card nobody answered this long: the stage is parked as if the owner said no (`lanes.paid_consent_gate`)
CATCH_UP_SETTLE_S = 600           # a canonical checkout its base moved away from is caught up only after the same (HEAD, index) stood this long: a person at work changes it, the stale case lasts hours (`common.basebranch.catch_up`)

# ---------------------------------------------------------------------------------------------------- spacing
NUDGE_DEBOUNCE_S = 10             # the events of one ending arrive within seconds of each other: one dispatcher pass starts for them (`common.dispatchnudge`)
NUDGE_SPACING_S = 30              # two dispatcher passes the nudge started are never closer than this
NUDGE_BUSY_RECHECK_S = 5          # how often the nudge asks whether the running pass has ended
NUDGE_MAX_WAIT_S = 300            # past this a nudge is dropped; the timer is the fallback
NUDGE_STALE_S = 900               # a nudge file older than this was never consumed in time: said, not trusted
WATCH_DEBOUNCE_S = 45             # a room's early pass (`due` mark) is asked at most this often (`handover.kick_watchdog`, `loop.wake_watcher`)
NOFINISH_QUIET_S = 300            # a turn that ended without finishing is left to the bridge's own turn nudges this long before its one resume (`supervise.nofinish`)
START_REFUSED_KEEP_S = 6 * 3600   # a queued owner start its door refused when the lane came stays on the card this long (`common.ownerstarts`)

# name -> (kind, value, reason). The test reads this: every time constant defined above is here with a kind and a reason.
TABLE = {
    "UNKNOWN_PAUSE_S": (LANE_BACK, UNKNOWN_PAUSE_S, "an unreadable lane-pause file is read as a pause for this long"),
    "SHORT_HOLD_S": (LANE_BACK, SHORT_HOLD_S, "a link held shorter than a request waits is still free"),
    "MEASURE_AGAIN_S": (MEASUREMENT, MEASURE_AGAIN_S, "a measurement the rig could not make is asked again after this long"),
    "RESTORE_RETRY_S": (MEASUREMENT, RESTORE_RETRY_S, "a tree that did not come back is re-added after this long"),
    "REFRESH_RETRY_S": (MEASUREMENT, REFRESH_RETRY_S, "a base refresh that waited is tried again after this long"),
    "MEASURE_UNKNOWN_AGAIN_S": (MEASUREMENT, MEASURE_UNKNOWN_AGAIN_S, "a merge-side measurement that said unknown is not repeated sooner"),
    "NOT_MEASURED_KEEP_S": (MEASUREMENT, NOT_MEASURED_KEEP_S, "a library project's not-measured answer is kept per head"),
    "EDGE_MEASURE_DEADLINE_S": (MEASUREMENT, EDGE_MEASURE_DEADLINE_S, "the budget-edge check still pending this long: the room is cut as before"),
    "EDGE_MEASURE_POLL_S": (MEASUREMENT, EDGE_MEASURE_POLL_S, "the budget-edge check waits for another measurement of the room in these steps"),
    "LOAD_READING_STALE_S": (MEASUREMENT, LOAD_READING_STALE_S, "a load reading older than this holds no dispatch and no room"),
    "LOAD_PAUSE_SETTLE_S": (MEASUREMENT, LOAD_PAUSE_SETTLE_S, "a room the load governor paused may still finish its step this long"),
    "TG_CONNECT_RETRY_S": (MEASUREMENT, TG_CONNECT_RETRY_S, "a Telegram call that did not connect is made again after this long, doubling"),
    "KEY_MINT_RETRY_S": (MEASUREMENT, KEY_MINT_RETRY_S, "a room key the panel did not mint is asked again after this long, not on every pass"),
    "DEMO_PROBE_TIMEOUT_S": (MEASUREMENT, DEMO_PROBE_TIMEOUT_S, "one fetch of a built demo page or file; no answer in this long is no finding"),
    "DEMO_PROBE_TOTAL_S": (MEASUREMENT, DEMO_PROBE_TOTAL_S, "the whole probe of a built demo stops after this long and reports what it found"),
    "LOOK_GRACE_S": (LOOK, LOOK_GRACE_S, "how long the bridge's look at a finished tree may take before unknown"),
    "AUTOMERGE_DELAY_MINUTES": (OWNER_VETO, AUTOMERGE_DELAY_MINUTES, "the owner's window to stop an automatic merge"),
    "RERAISE_MERGE_AFTER_S": (OWNER_VETO, RERAISE_MERGE_AFTER_S, "a merge card nobody answered is asked again"),
    "PAID_CONSENT_WAIT_S": (OWNER_VETO, PAID_CONSENT_WAIT_S, "a stage's paid-rung card nobody answered: the stage is parked"),
    "CATCH_UP_SETTLE_S": (OWNER_VETO, CATCH_UP_SETTLE_S, "a stale canonical checkout stood unchanged this long before the rig catches it up"),
    "NUDGE_DEBOUNCE_S": (SPACING, NUDGE_DEBOUNCE_S, "the events of one ending start one dispatcher pass"),
    "NUDGE_SPACING_S": (SPACING, NUDGE_SPACING_S, "two nudged passes are never closer than this"),
    "NUDGE_BUSY_RECHECK_S": (SPACING, NUDGE_BUSY_RECHECK_S, "how often the nudge asks whether the pass has ended"),
    "NUDGE_MAX_WAIT_S": (SPACING, NUDGE_MAX_WAIT_S, "past this a nudge is dropped and the timer stands"),
    "NUDGE_STALE_S": (SPACING, NUDGE_STALE_S, "a nudge file older than this was not consumed in time"),
    "WATCH_DEBOUNCE_S": (SPACING, WATCH_DEBOUNCE_S, "a room's early pass is asked at most this often"),
    "NOFINISH_QUIET_S": (SPACING, NOFINISH_QUIET_S, "a turn that ended without finishing waits this long for the bridge's own nudges first"),
    "START_REFUSED_KEEP_S": (OWNER_VETO, START_REFUSED_KEEP_S, "a queued owner start the door refused stays on its card this long"),
}
