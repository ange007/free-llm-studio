# -*- coding: utf-8 -*-
"""The day a provider counts its daily allowance in - ONE helper for every counter and every reset.

A provider's "day" does not start at 00:00 UTC for everyone. Google's AI Studio says «Requests per day (RPD) quotas reset at midnight
Pacific time» (https://ai.google.dev/gemini-api/docs/rate-limits); the spend log, the quota gate and the planner counted from 00:00
UTC, so the calls made between 00:00 UTC and Pacific midnight were counted against a day they did not belong to. Measured on one
gateway 2026-10-20: 34 calls to one model counted "today" (170% of its 20 a day) while 21 of them were in the provider's day.

The zone is DATA: the registry entry's `adapter.day_zone` (an IANA name; absent = UTC, the default), with the page that says so in
the entry's `source`. Nothing here names a provider.

  * `window_in(zone, now, at)` `(start, end)` epochs of the day of `now` in an IANA zone (None = UTC); DST-safe, a day is 23, 24 or 25 h;
                              `at` (`HH:MM`) is a day that starts at that clock instead of midnight (a credit refill clock);
                              the zone `rolling:<hours>` is a rolling window: the last `<hours>` up to the next `<hours>`;
  * `day_window(provider, now)` the same for the zone of the registry entry `provider` names (a basket, id, host or route);
  * `day_key(provider, now)`  the provider's local date as `YYYY-MM-DD` (what a dated record means by "today");
  * `day_after(key)`, `starts_at(provider, key)`, `arrived(provider, key, now)`  the date arithmetic of a dated record (a pause that
                              lasts "until 2026-10-26", a ban that lifts "the day after"): the next date, the epoch a date starts at
                              in the provider's zone, and whether the provider's own calendar has reached it;
  * `next_reset(providers, now)` the earliest end of the days of several providers (what a pause that waits for any of them ends at);
  * `since_sql(epoch)`        a spend-log bound: `startTime` is naive UTC and the database session is not UTC, so a bare
                              `to_timestamp()` comparison shifts the bound by the session's offset;
  * `by_day(fetch, provider_of, now)` run a spend-log query once per distinct day start and keep, per row, the run of its own provider.

A zone that cannot be read (no tz database, a typo in a registry overlay) is the UTC day: the old behaviour, never a crash.
"""
import datetime
import os
import sys

for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-llm", "/etc/litellm"):
    if os.path.isfile(os.path.join(_base, "provider_map.py")):
        if _base not in sys.path:
            sys.path.insert(0, _base)
        break

DAY = 86400.0
UTC = datetime.timezone.utc


def _tz(zone):
    """The tzinfo of an IANA name, or UTC when there is none or it cannot be read."""
    if not zone:
        return UTC
    try:
        import zoneinfo
        return zoneinfo.ZoneInfo(str(zone))
    except Exception:                                          # noqa: BLE001 - no tz database, an unknown name: the UTC day
        return UTC


ROLLING = "rolling:"


def _rolling_hours(zone):
    """Hours of a `rolling:<hours>` window spec, else None (an IANA name, or nothing)."""
    if not isinstance(zone, str) or not zone.startswith(ROLLING):
        return None
    try:
        hours = float(zone[len(ROLLING):])
    except ValueError:
        return None
    return hours if hours > 0 else None


def _clock(at):
    """`(hour, minute)` of an `HH:MM` day-start clock; midnight when it is none or unreadable."""
    try:
        hour, minute = (int(part) for part in str(at).split(":")[:2])
        return (hour, minute) if 0 <= hour < 24 and 0 <= minute < 60 else (0, 0)
    except (TypeError, ValueError):
        return 0, 0


def zone_known(zone):
    """True when `zone` names a window this module can compute: an IANA name the tz database reads, or `rolling:<hours>`. (`window_in`
    reads anything else as UTC; a caller that must not guess - a refill clock whose zone is unknown has no clock - asks first.)"""
    if _rolling_hours(zone):
        return True
    if not zone or not isinstance(zone, str):
        return False
    try:
        import zoneinfo
        zoneinfo.ZoneInfo(zone)
    except Exception:                                          # noqa: BLE001 - no tz database, an unknown name
        return False
    return True


def window_in(zone, now, at=None):
    """`(start, end)` epochs of the day `now` falls in, in the IANA zone `zone` (None or unreadable = UTC).

    Midnight is found on the local calendar (the date, then the next date), never by adding 86400 s: the day a clock goes
    forward is 23 h and the day it goes back is 25 h. `at` (`HH:MM`, local) moves the start of the day from midnight to that clock.
    A `rolling:<hours>` zone has no calendar: the window is the last `<hours>` up to the next `<hours>` (everything counted at `now` has
    left it by its end)."""
    now = float(now)
    hours = _rolling_hours(zone)
    if hours:
        return now - hours * 3600.0, now + hours * 3600.0
    tz = _tz(zone)
    hour, minute = _clock(at)
    first = datetime.datetime.fromtimestamp(now, tz).date()

    def opens(date):
        return datetime.datetime(date.year, date.month, date.day, hour, minute, tzinfo=tz).timestamp()
    if opens(first) > now:                                   # before today's start clock: still in the day that opened yesterday
        first -= datetime.timedelta(days=1)
    return opens(first), opens(first + datetime.timedelta(days=1))


def zone_of(provider):
    """The registry's `adapter.day_zone` of the entry `provider` names (a name the registry resolves, or the entry itself, a dict); None (UTC)
    when it states none or the registry cannot be read."""
    if not provider:
        return None
    try:
        if isinstance(provider, dict):
            adapter = provider.get("adapter")
            zone = adapter.get("day_zone") if isinstance(adapter, dict) else None
        else:
            import provider_map
            zone = provider_map.adapter(provider).get("day_zone")
    except Exception:                                          # noqa: BLE001 - no registry: every day is the UTC day
        return None
    return str(zone) if zone else None


def day_window(provider, now):
    """`(start, end)` epochs of the provider's current day: where its allowance counts from and when it is renewed."""
    return window_in(zone_of(provider), now)


def day_key(provider, now):
    """The provider's local date for `now` as `YYYY-MM-DD`."""
    return datetime.datetime.fromtimestamp(float(now), _tz(zone_of(provider))).date().isoformat()


def key_in(zone, now, at=None):
    """`day_key` for an IANA zone given directly (None = UTC; a `rolling:` zone has no calendar and reads as UTC). With `at` the date of the
    day that opened at that clock, so the hours before it still belong to yesterday's date."""
    tz = _tz(zone)
    instant = window_in(zone, now, at)[0] if at and not _rolling_hours(zone) else float(now)
    return datetime.datetime.fromtimestamp(instant, tz).date().isoformat()


def day_after(key):
    """The date after an ISO date (`YYYY-MM-DD`): when a daily allowance counted under `key` is renewed. A date is a label of the
    provider's own calendar, so the next one is a plain calendar step, whatever the length of the day between them."""
    first = datetime.date.fromisoformat(str(key)[:10])
    return (first + datetime.timedelta(days=1)).isoformat()


def starts_at(provider, key):
    """Epoch the provider's local date `key` begins at (00:00 of that date in its zone; UTC for none)."""
    first = datetime.date.fromisoformat(str(key)[:10])
    return datetime.datetime(first.year, first.month, first.day, tzinfo=_tz(zone_of(provider))).timestamp()


def arrived(provider, key, now):
    """True when the provider's own calendar has reached the date `key`: a pause that lasts "until `key`" is over."""
    return day_key(provider, now) >= str(key)[:10]


def next_reset(providers, now):
    """Epoch the first of `providers` (names the registry resolves; none = the UTC day) is renewed: what a pause that waits for ANY of
    them to answer again ends at."""
    ends = [day_window(name, now)[1] for name in providers or ()]
    return min(ends) if ends else window_in(None, now)[1]


def label(provider, now):
    """What a person reads of the boundary: `00:00 <zone> (07:00 UTC)`, or `00:00 UTC` for the default."""
    zone = zone_of(provider)
    if not zone:
        return "00:00 UTC"
    end = window_in(zone, now)[1]
    return "00:00 %s (%s UTC)" % (zone, datetime.datetime.fromtimestamp(end, UTC).strftime("%H:%M"))


def since_sql(epoch):
    """A spend-log lower bound for `epoch`: `startTime` is naive UTC, and a `timestamp` compared with a `timestamptz` is read in the
    SESSION's zone (measured: +03 on the gateway's database, so the bound sat three hours late)."""
    return "(to_timestamp(%d) AT TIME ZONE 'UTC')" % int(epoch)


def by_day(fetch, provider_of, now):
    """Rows of a spend-log query counted in each row's OWN provider's day.

    `fetch(since_epoch)` runs the query for one day start and returns its rows (dicts); `provider_of(row)` names the provider of a
    row (any name the registry resolves, or None = UTC). The query runs once per distinct day start among `zones()` (two on a
    host whose registry names one zone), and from each run a row is kept only when its provider's day starts there. Returns
    `(rows, ok)`: `ok` is False when any run could not be read (a run returns None for that), and the rows of the runs that were."""
    starts = {}
    for zone in zones():
        starts.setdefault(window_in(zone, now)[0], zone)
    rows, ok = [], True
    for start in sorted(starts):
        got = fetch(start)
        if got is None:
            ok = False
            continue
        for row in got:
            if day_window(provider_of(row), now)[0] == start:
                rows.append(row)
    return rows, ok


def zones():
    """Every distinct day zone the registry names, with None (UTC) always in: the day starts a counter has to query."""
    out = {None}
    try:
        import provider_map
        for entry in provider_map.load().entries:
            zone = zone_of(entry)
            if zone:
                out.add(zone)
    except Exception:                                          # noqa: BLE001
        pass
    return out
