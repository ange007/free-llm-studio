"""`rigcore.common.clock` - the one place the rig decides which time zone the owner lives in, and what "a day" is to him.

Before this module a fixed `DISPLAY_OFFSET_HOURS=3` stood beside a zone name, `Europe/Kyiv` was written as a literal in three more
places, and `time.strftime("%Y-%m-%d")` took the day of whichever machine it ran on (the bridge container is UTC, the gateway is Kyiv).
Kyiv leaves summer time on 2026-10-25: a fixed offset then shows every time an hour late, and a "day" counted by a literal 86400 s
is 25 h long on that date. Everything that shows the owner a clock time, or counts something per his day, asks here.

The zone is DATA, an IANA name, never an offset: `RIG_TZ` (environment, then `/etc/rig.conf`), then the legacy `DISPLAY_TZ`, then the
zone of the machine itself (`TZ`, `/etc/timezone`, the `/etc/localtime` link), then UTC. `zoneinfo` knows when each offset applies, so
the code holds no hour count of its own. A name that does not load (a typo, an image with no tz tables) is reported once on stderr and
skipped for the next source: the answer is a real zone or UTC, never a guessed offset.

    clock.hm(stamp)            "14:05" in the owner's zone ("" for a stamp that is not one); no stamp = now
    clock.display(when)        the aware datetime in the owner's zone (when: epoch, ISO string, datetime or None for now)
    clock.owner_day(when)      "YYYY-MM-DD" of that instant in the owner's zone
    clock.day_bounds(when)     (start, end) epochs of the owner's day holding `when` - 23 h or 25 h on the two days a clock moves
    clock.zone_name()          the resolved IANA name, what a page is told (`panel_defaults()["tz"]`)

A provider's own day (the quota a gateway counts) is NOT this: that is the gateway core's `day_window`, by the provider's zone.
"""
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import rigcore.common.config as _config

_REFRESH_SECONDS = 30.0
_ENV_SOURCES = ("RIG_TZ", "DISPLAY_TZ", "TZ")             # the environment values a change of which drops the remembered answer at once
_MEMO = {}
_WARNED = set()


def _load(name):
    """The `ZoneInfo` for `name`, or None when the name is empty, unknown or there are no tz tables."""
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:                                             # noqa: BLE001 - a bad name must not take a message down with it
        if name not in _WARNED:
            _WARNED.add(name)
            print("rigcore.common.clock: time zone %r does not load (unknown name, or no tz tables); trying the next source" % name,
                  file=sys.stderr)
        return None


def _host_zone_name():
    """The zone of this machine as an IANA name: `TZ`, `/etc/timezone`, the `/etc/localtime` link; "" when none says."""
    named = os.environ.get("TZ", "").strip().lstrip(":")
    if named:
        return named
    try:
        with open("/etc/timezone", encoding="utf-8") as handle:
            named = handle.read().strip()
        if named:
            return named
    except OSError:
        pass
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return ""


def _resolve():
    """(name, tzinfo) of the owner's zone: the first source that names a zone that loads, else UTC."""
    for name in (_config.rig_setting("RIG_TZ"), _config.rig_setting("DISPLAY_TZ"), _host_zone_name()):
        found = _load((name or "").strip())
        if found is not None:
            return name.strip(), found
    return "UTC", timezone.utc


def _zone():
    """`_resolve()`, remembered for a few seconds per set of environment values: `/etc/rig.conf` is read at most that often."""
    key = tuple(os.environ.get(name) for name in _ENV_SOURCES)
    held = _MEMO.get("zone")
    if held and held[0] == key and time.monotonic() - held[1] < _REFRESH_SECONDS:
        return held[2]
    found = _resolve()
    _MEMO["zone"] = (key, time.monotonic(), found)
    return found


def zone_name():
    """The owner's zone as an IANA name ("UTC" when nothing named one that loads)."""
    return _zone()[0]


def _instant(when):
    """`when` as an aware UTC datetime: an epoch, an ISO stamp (a naive one is UTC, as every stamp the rig writes), a datetime, or None = now.
    None for a value that is none of those."""
    try:
        if when is None or when == "":
            return datetime.now(timezone.utc)
        if isinstance(when, datetime):
            return when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        if isinstance(when, (int, float)) and not isinstance(when, bool):
            return datetime.fromtimestamp(float(when), timezone.utc)
        parsed = datetime.fromisoformat(str(when)[:26].replace("Z", ""))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def display(when=None):
    """`when` in the owner's zone, an aware datetime; None when `when` is not a time."""
    instant = _instant(when)
    return None if instant is None else instant.astimezone(_zone()[1])


def hm(when=None):
    """`HH:MM` in the owner's zone; "" when `when` is not a time. No argument = now."""
    shown = display(when)
    return "" if shown is None else shown.strftime("%H:%M")


def owner_day(when=None):
    """`YYYY-MM-DD` of `when` in the owner's zone; "" when `when` is not a time. No argument = today."""
    shown = display(when)
    return "" if shown is None else shown.strftime("%Y-%m-%d")


def day_bounds(when=None):
    """`(start, end)` epochs of the owner's day that holds `when`: from its midnight to the next one. Found on the calendar (the date, then
    the next date), never by adding 86400 s: the day a clock goes forward is 23 h and the day it goes back is 25 h. None for a non-time."""
    shown = display(when)
    if shown is None:
        return None
    zone = _zone()[1]
    first = shown.date()
    following = first + timedelta(days=1)
    start = datetime(first.year, first.month, first.day, tzinfo=zone)
    end = datetime(following.year, following.month, following.day, tzinfo=zone)
    return start.timestamp(), end.timestamp()
