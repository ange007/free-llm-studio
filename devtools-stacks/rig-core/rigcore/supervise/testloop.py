"""`rigcore.supervise.testloop` - the loop nudge for a room (or a reviewer) that runs the same test again with nothing changed.

The SDK's stuck detector and `stall.loop_evidence` see a loop only as one action repeated back to back, and only once the canvas says
`stuck`. Reviewer 180df90e ran `run_tests` 22 times, 13 of them for one filter, with other calls in between and different timeouts, and was never
`stuck`. `common.testruns.repeated_run` reads the room's own events for it: the same test call (arguments apart from where and how long) made
`REPEAT_TEST_AT` times since the last change to the tree. The message is the existing loop advice (`stall.loop_advice`), sent through the one
door (`room.inject`); it is said again only after another `REPEAT_TEST_AT` runs of the same call."""
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.testruns as _testruns
from rigcore import common as _common
from rigcore import notify as _notify
from rigcore import room as _room
import rigcore.supervise.nudges as _nudges
import rigcore.supervise.stall as _stall


def nudge_repeated_tests(key, cid, chat_id, thread, evs, role=None):
    """Tell a room that ran the same test `REPEAT_TEST_AT` times without changing anything to use the result it has. True when it said so.

    `evs` are the room's recent events (chronological, actions and observations). A rung that could not speak (cool-down) is tried
    again on the next cycle."""
    need = int(_config.REPEAT_TEST_AT or 0)
    if need < 2:
        return False
    found = _testruns.repeated_run(evs, need)
    if not found:
        return False
    stage = _nudges.stage_of(key, cid, role)
    told_sig, _sep, told_count = str(stage.get("testloop_told") or "").rpartition("#")
    told = int(told_count or 0) if told_count.isdigit() else 0
    if told_sig == found["signature"] and told <= found["count"] < told + need:      # a lower count means a change came between: a new loop
        return False
    if not _room.inject(key, cid, _stall.loop_advice(found, role)):
        return False
    _nudges.stage_set(key, cid, role, testloop_told="%s#%d" % (found["signature"], found["count"]))
    _common.log("testloop:", "%s: %s ran %d times with no change between - told" % (str(cid)[:8], found["what"][:60], found["count"]))
    if chat_id is not None:
        _notify.say(chat_id, _i18n.t("nudge.tests_repeated", count=found["count"]), thread=thread)
    return True


__all__ = ["nudge_repeated_tests"]
