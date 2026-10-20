"""`unit-failed:rig-autodispatch.service` fired 6 times in 6 days and all of them were false: "Start request repeated too quickly" - the unit
was asked to start more than five times in ten seconds, so no pass ran at all and OnFailure= still told the owner a pass had failed.

Measured 2026-10-20 on CT 109, not guessed:
  * 79 refusals in 6 days (journalctl -u rig-autodispatch), in bursts of 8-13 starts about 3 s apart, never at a rig-ship: the ship that
    stopped and started the dispatch timer at 20:37:19 UTC left no burst, and the 19:56 burst came before that ship's first write;
  * the burst starts are not the timer (`LastTriggerUSec` stayed at the last 3-minute tick) and not the panel's nudge (its journal line
    `dispatch-nudge: started` and the pass's `triggered by:` line are both absent);
  * sampling /proc during a full run caught them: `systemctl start --no-block rig-autodispatch.service`, parent a pytest worker running
    tests/tier2 (the real review-server in-process), grandparent `pt.py <slot> bundle --full`. Every full run on 109 - the agents' and the
    operator's, before every ship - asked the LIVE dispatcher for passes, because `dispatchnudge` starts the unit as soon as the timer is
    active, and on 109 it is.

So the cause is the suite, not rig-ship's stop/start (resetting the failed state there would not have prevented one alarm: the OnFailure
fires at the refusal). Two fixes: the suite names units that do not exist (tests/conftest.py), and the unit has no start limit.
"""
import os
import re

import conftest

ROOT = conftest.REPO_ROOT
UNIT = os.path.join(ROOT, "devtools-stacks", "systemd", "rig-autodispatch.service")


def _unit():
    with open(UNIT, encoding="utf-8") as fh:
        return fh.read()


def test_the_suite_names_units_that_do_not_exist_for_the_dispatch_nudge():
    import rigcore.common.dispatchnudge as dn
    assert dn.TIMER != "rig-autodispatch.timer" and dn.SERVICE != "rig-autodispatch.service"
    assert os.environ["NUDGE_TIMER"] == dn.TIMER and os.environ["NUDGE_SERVICE"] == dn.SERVICE


def test_a_nudge_in_a_test_is_dropped_because_its_timer_is_not_active():
    """What `fire()` does with the suite's names against a systemd that knows only the live units: the timer is not active, nothing starts."""
    import rigcore.common.dispatchnudge as dn
    asked = []

    def systemctl(argv):
        asked.append(list(argv))
        return (0 if argv[1] in ("rig-autodispatch.timer", "rig-autodispatch.service") else 3, "active" if argv[1] in
                ("rig-autodispatch.timer", "rig-autodispatch.service") else "inactive")
    nudger = dn.Nudger(run=systemctl, clock=lambda: 100.0, state_dir="/nonexistent-tests-never-write-here", debounce_s=0, spacing_s=0)
    nudger.schedule("task added")
    assert nudger.fire() == "timer-off"
    assert asked == [["is-active", dn.TIMER]] and not [a for a in asked if a[0] == "start"]


def test_the_dispatcher_unit_has_no_start_limit_and_still_has_no_restart():
    unit = _unit()
    head = unit.split("[Service]")[0]
    assert re.search(r"^StartLimitIntervalSec=0$", head, re.M), "StartLimitIntervalSec is a [Unit] option"
    assert re.search(r"^Type=oneshot$", unit, re.M)
    assert not re.search(r"^\s*Restart\s*=", unit, re.M), "a refusal is the normal outcome and a retry loop the failure shape this unit exists to avoid"
    assert "StartLimitBurst" not in unit and "StartLimitAction" not in unit


def test_the_rig_ship_timer_scripts_never_start_the_service_so_they_cannot_cause_the_burst():
    import test_rig_ship as ts
    j = ts.rs.jr()
    timer, dead = ts.rs.AUTODISPATCH_TIMER, j.deadman_unit(ts.NEW_SHA)
    for script in (j.script_timer_stop(timer, dead), j.script_timer_start(timer, dead), j.script_timer_recover(timer, dead),
                   j.script_deadman_rearm(timer, dead)):
        assert not re.search(r"systemctl\s+(start|restart)[^\n]*rig-autodispatch\.service", script)
        assert "systemctl start \"$T\"" in script or "systemctl stop \"$T\"" in script or "systemd-run" in script
