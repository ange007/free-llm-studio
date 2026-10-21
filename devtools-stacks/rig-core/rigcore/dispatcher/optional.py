"""`rigcore.dispatcher.optional` - the parts of the dispatcher a host may lack, each bound to its module or to `None` and a sentence saying why.

A release installed before one of these modules (or a host without `infra_fault`) must leave the rest of the tick working, so each import
is guarded and the code that asks reads `_optional.<name>` and handles `None`: no splitter splits nothing, no scout plans nothing, no
`onbase` holds nothing, no `infra_fault` counts every `error` room against the breaker as before. Tests replace them by assigning on
the script's module (`ad.rig_split = stub`); `moves.json` forwards that assignment here.

The block was in `rig-autodispatch` itself, name for name; `SPLIT_WHY` and `SCOUT_WHY` are the import error, `""` when the import worked (the other two parts have no reader of a reason).
"""
import os

# Whether a room's `error` end was the gateway's fault or the project's - shared with canvas-lane-follow's auto-resume so the same room gets
# the same answer in both places (rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving). A host-scripts module, found on the
# path the script put first: not part of rigcore.
try:
    import infra_fault
except Exception:                                                # noqa: BLE001
    infra_fault = None

# rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts (parts 2-4): a large task with no stages is cut into stages
# by ONE completion on the `strong` lane before it is dispatched (rigcore.split holds the rules; the call site is `pick_after_split()`).
try:
    from rigcore import split as rig_split
except Exception as _split_error:                                  # noqa: BLE001
    rig_split = None
    SPLIT_WHY = str(_split_error)[:200]
    os.environ["AUTODISPATCH_SPLIT"] = "off"                       # `parked.cut_state` reads it: no splitter, so no decision says "split"
else:
    SPLIT_WHY = ""

# rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code: before the splitter, ONE completion on the `lead` lane plans the task
# (rigcore.scout holds the rules; the call site is `pick_after_split()`).
try:
    from rigcore import scout as rig_scout
except Exception as _scout_error:                                  # noqa: BLE001
    rig_scout = None
    SCOUT_WHY = str(_scout_error)[:200]
else:
    SCOUT_WHY = ""

# owner, 2026-10-22: a strong plan before the first room of a medium or high-complexity task (rigcore.roomplan; the call site is `scouting.before_room`).
try:
    from rigcore import roomplan as rig_plan
except Exception:                                                  # noqa: BLE001
    rig_plan = None

# rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after: a task whose `check:` cannot be measured, or is already green
# on the base, is held before a room is spent on it (rigcore.onbase decides; the dispatcher only asks and words the hold).
try:
    from rigcore import onbase as rig_onbase
except Exception:                                                 # noqa: BLE001
    rig_onbase = None

# A rig capability gap (sk-run refuses a verb for a project kind): told once per (project, verb), held while it lasts.
try:
    import rigcore.common.checkplan as _checkplan
    import rigcore.common.measure as rig_measure
except Exception:                                                  # noqa: BLE001
    _checkplan = rig_measure = None


__all__ = ["infra_fault", "rig_split", "SPLIT_WHY", "rig_scout", "SCOUT_WHY", "rig_plan", "rig_onbase", "_checkplan", "rig_measure"]
