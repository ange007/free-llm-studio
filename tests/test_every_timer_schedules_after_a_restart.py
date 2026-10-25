# -*- coding: utf-8 -*-
"""rig-host-2026-10-25-a-timer-restarted-mid-uptime-never-fires-again: every timer unit in the repo that counts from its own service
(OnUnitActiveSec= / OnUnitInactiveSec=) also carries OnActiveSec=, so any (re)start of the timer schedules the next run.

systemd.timer(5), read on CT 109 (`pct exec 109 -- man systemd.timer | col -b`), 2026-10-25:
  * "OnActiveSec=  Defines a timer relative to the moment the timer unit itself is activated."
  * "OnUnitActiveSec= ... relative to when the unit the timer unit is activating was last activated."
  * "If a timer configured with OnBootSec= or OnStartupSec= is already in the past when the timer unit is activated, it will immediately
    elapse and the configured unit is started. This is not the case for timers defined in the other directives."
A timer started mid-uptime (rig-layout quiesce/unquiesce, a ship that restarts it) therefore has its boot point behind it and, when its
service has not run since, no activation to count OnUnitActiveSec from: SubState=elapsed, no next elapse, never fires again (measured
2026-10-25 on rig-gateway-watch, rig-hv-pull and mega-revert-watch). OnActiveSec= is relative to the timer's own activation, so the
restart itself is always a usable base. Its value is the unit's OnBootSec (the delay it already has for its first run), or 1min.
"""
import os
import re
import subprocess

import conftest

ROOT = conftest.REPO_ROOT
RELATIVE = ("OnUnitActiveSec", "OnUnitInactiveSec")
DEFAULT = 60.0
CORE_PENDING = {                                    # pinned core timers that still lack OnActiveSec= (fixed in free-llm-core, then re-pinned)
    "core/litellm/last-chance-scrub.timer", "core/litellm/litellm-reload-recheck.timer", "core/litellm/quota-replan.timer",
    "core/systemd/model-daily-cap.timer", "core/systemd/model-guard.timer", "core/systemd/model-health.timer",
    "core/systemd/model-refusals.timer", "core/systemd/model-repair.timer", "core/systemd/ollama-watchdog.timer",
    "core/systemd/quota-watch.timer",
}
# Rig copies of a core unit that rig-ship never installs (no row: the core manifest owns them, `no` = installed by hand). They follow the core fix.
UNSHIPPED_COPIES = {"devtools-stacks/systemd/ollama-watchdog.timer"}
UNITS = {"us": 1e-6, "usec": 1e-6, "ms": 1e-3, "msec": 1e-3, "s": 1.0, "sec": 1.0, "second": 1.0, "seconds": 1.0, "": 1.0,
         "m": 60.0, "min": 60.0, "minute": 60.0, "minutes": 60.0, "h": 3600.0, "hr": 3600.0, "hour": 3600.0, "hours": 3600.0,
         "d": 86400.0, "day": 86400.0, "days": 86400.0}


def _timers():
    done = subprocess.run(["git", "ls-files", "-z", "--", "*.timer"], cwd=ROOT, capture_output=True, check=True)
    return sorted(p for p in done.stdout.decode("utf-8").split("\0") if p)


def _timer_section(path):
    """{key: [values]} of the [Timer] section of a unit file."""
    keys, inside = {}, False
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith(("#", ";")):
                continue
            if line.startswith("["):
                inside = line == "[Timer]"
            elif inside and "=" in line:
                key, value = line.split("=", 1)
                keys.setdefault(key.strip(), []).append(value.strip())
    return keys


def _seconds(text):
    """A systemd time span ("5min", "1h 30min", "90s", "45") in seconds."""
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]*)", text)
    assert parts and all(unit in UNITS for _n, unit in parts), "unreadable time span %r" % text
    return sum(float(n) * UNITS[unit] for n, unit in parts)


def test_the_repo_has_timers_and_most_count_from_their_own_service():
    timers = _timers()
    assert len(timers) > 50
    assert sum(1 for t in timers if any(k in _timer_section(t) for k in RELATIVE)) > 40


def _bare():
    """The timers that count from their own service and have no OnActiveSec=."""
    return sorted(p for p in _timers() if any(k in _timer_section(p) for k in RELATIVE) and not _timer_section(p).get("OnActiveSec"))


def test_every_timer_that_counts_from_its_own_service_also_counts_from_its_own_start():
    bare = [p for p in _bare() if p not in CORE_PENDING and p not in UNSHIPPED_COPIES]
    assert not bare, "no OnActiveSec= (a restart mid-uptime schedules nothing): " + " ".join(bare)


def test_the_core_timers_still_owed_the_line_are_exactly_the_ones_listed():
    """core/ is the pinned copy of the free-llm-core repo and is never edited here (tests/test_core_pin.py): its timers get the line in
    the core repository and arrive with the next `rig/core-pin`. The list is a ratchet: it may only shrink, and it must say what is true."""
    assert [p for p in _bare() if p.startswith("core/")] == sorted(CORE_PENDING)
    assert UNSHIPPED_COPIES <= set(_bare()), "a copy that has the line now is no longer owed: drop it from the list"
    assert all(p.startswith("core/") for p in CORE_PENDING)


def test_the_first_run_after_a_restart_is_no_later_than_the_first_run_after_a_boot():
    late = []
    for path in _timers():
        section = _timer_section(path)
        if not any(k in section for k in RELATIVE) or not section.get("OnActiveSec"):
            continue                                                  # (a pending core timer is the other test's)
        boot = min([_seconds(v) for v in section.get("OnBootSec", [])] or [DEFAULT])
        if min(_seconds(v) for v in section["OnActiveSec"]) > boot:
            late.append(path)
    assert not late, "OnActiveSec= is later than OnBootSec= (or 1min): " + " ".join(late)


def test_the_time_span_reader_agrees_with_systemd_on_the_forms_the_repo_uses():
    assert _seconds("5min") == 300 and _seconds("1h") == 3600 and _seconds("90s") == 90 and _seconds("1h 30min") == 5400
    assert _seconds("30s") == 30 and _seconds("2h") == 7200 and _seconds("45") == 45
