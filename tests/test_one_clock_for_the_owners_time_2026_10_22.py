"""`rigcore.common.clock`: the owner's time zone is a zone name read through `zoneinfo`, never a fixed offset (audit F4, step 1).

Kyiv leaves summer time on 2026-10-25 at 04:00 EEST (01:00 UTC), when the clocks go back to 03:00 EET. The rig used to show times with a
fixed `DISPLAY_OFFSET_HOURS=3`, which is an hour late from that moment on, and to count its per-day caps by a literal `Europe/Kyiv`. What is
held here:
  - a clock time before and after 03:00 local on 2026-10-25 reads right (EEST, then EET); a fixed +3 would not;
  - the owner's day turns over at his midnight on both sides of the switch, and the day of the switch is 25 h long;
  - a per-day counter (auto-merge and arbiter caps) rolls at that midnight;
  - quiet hours are read in the same zone;
  - the zone is RIG_TZ, else the legacy DISPLAY_TZ, else the machine's own zone, else UTC - a name that does not load is skipped, not guessed.

The rigcore modules are imported inside the `m` fixture, not at the top: the suite drops `rigcore` from `sys.modules` between tests, and a module
imported at collection time would be patched while the one `notify` calls is another generation.
"""
import datetime
import types

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
import pytest

UTC = datetime.timezone.utc


@pytest.fixture
def m(monkeypatch):
    monkeypatch.setenv("RIG_TZ", "Europe/Kyiv")
    monkeypatch.delenv("DISPLAY_TZ", raising=False)
    import rigcore.common.clock as clock
    import rigcore.common.config as config
    import rigcore.common.counters as counters
    import rigcore.common.text as text
    import rigcore.notify as notify
    return types.SimpleNamespace(clock=clock, config=config, counters=counters, text=text, notify=notify)


class _Now(datetime.datetime):
    """`datetime` with a settable present, for the code that asks the clock what time it is."""
    present = None

    @classmethod
    def now(cls, tz=None):
        return cls.present.astimezone(tz) if tz else cls.present.replace(tzinfo=None)


def _at(monkeypatch, m, stamp):
    _Now.present = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    monkeypatch.setattr(m.clock, "datetime", _Now)


def test_no_fixed_offset_is_left_in_the_configuration(m):
    assert not hasattr(m.config, "DISPLAY_OFFSET")
    assert not hasattr(m.config, "DISPLAY_TZ")


@pytest.mark.parametrize("stamp, shown", [
    ("2026-10-24T20:00:00Z", "23:00"),     # summer time, UTC+3
    ("2026-10-25T00:59:00Z", "03:59"),     # the last minute of summer time
    ("2026-10-25T01:00:00Z", "03:00"),     # the clock goes back: 04:00 EEST is 03:00 EET
    ("2026-10-25T01:30:00Z", "03:30"),     # the hour 03:xx is lived twice
    ("2026-10-25T09:00:00Z", "11:00"),     # winter time, UTC+2: a fixed +3 would say 12:00
    ("2026-03-28T20:30:00Z", "22:30"),     # the spring change is the other way: UTC+2 ...
    ("2026-03-29T01:30:00Z", "04:30"),     # ... then UTC+3 after 01:00 UTC
])
def test_a_clock_time_reads_right_before_and_after_the_switch(m, stamp, shown):
    assert m.clock.hm(stamp) == shown
    assert m.text.local_hm(stamp) == shown                    # the Telegram stream's own helper is the same reading


def test_a_stamp_with_fractions_a_naive_stamp_an_epoch_and_a_bad_one(m):
    assert m.clock.hm("2026-10-25T09:00:00.123456Z") == "11:00"
    assert m.clock.hm("2026-10-25T09:00:00") == "11:00"        # a stamp the rig wrote without a zone is UTC
    assert m.clock.hm(datetime.datetime(2026, 10, 25, 9, 0, tzinfo=UTC).timestamp()) == "11:00"
    assert m.clock.hm("not a time") == ""
    assert m.text.local_hm("not a time") == ""


def test_the_owner_day_turns_over_at_his_midnight_on_both_sides_of_the_switch(m):
    assert m.clock.owner_day("2026-10-24T20:59:59Z") == "2026-10-24"      # 23:59:59 EEST
    assert m.clock.owner_day("2026-10-24T21:00:00Z") == "2026-10-25"      # 00:00 EEST
    assert m.clock.owner_day("2026-10-25T21:59:59Z") == "2026-10-25"      # 23:59:59 EET: the day of the switch lasts until here
    assert m.clock.owner_day("2026-10-25T22:00:00Z") == "2026-10-26"      # 00:00 EET


def test_the_day_of_the_switch_is_twenty_five_hours_and_the_day_it_goes_forward_twenty_three(m):
    start, end = m.clock.day_bounds("2026-10-25T12:00:00Z")
    assert (start, end) == (datetime.datetime(2026, 10, 24, 21, tzinfo=UTC).timestamp(), datetime.datetime(2026, 10, 25, 22, tzinfo=UTC).timestamp())
    assert end - start == 25 * 3600
    start, end = m.clock.day_bounds("2026-03-29T12:00:00Z")
    assert end - start == 23 * 3600
    start, end = m.clock.day_bounds("2026-10-26T12:00:00Z")
    assert end - start == 24 * 3600


def test_a_daily_counter_rolls_at_the_owners_midnight_across_the_switch(m, tmp_path, monkeypatch):
    path = str(tmp_path / "automerge-daily.json")
    for stamp, expect_after_bump in (("2026-10-24T20:30:00Z", 1), ("2026-10-24T20:59:59Z", 2)):
        _at(monkeypatch, m, stamp)
        assert m.counters.daily_bump(path) == expect_after_bump
    _at(monkeypatch, m, "2026-10-24T21:00:00Z")                           # 00:00 on the 25th: a new day, a count of 0
    assert m.counters.daily_count(path) == 0
    assert m.counters.daily_bump(path) == 1
    _at(monkeypatch, m, "2026-10-25T21:59:59Z")                           # 23:59:59 EET: still the 25th, which a 24 h day would have ended at 21:00Z
    assert m.counters.daily_count(path) == 1
    assert m.counters.daily_bump(path) == 2
    _at(monkeypatch, m, "2026-10-25T22:00:00Z")                           # 00:00 on the 26th
    assert m.counters.daily_count(path) == 0


def test_quiet_hours_are_read_in_the_owners_zone_across_the_switch(m, monkeypatch):
    monkeypatch.setattr(m.notify._settings, "quiet_window", lambda: ("03:30", "03:45"))
    for stamp, quiet in (("2026-10-25T00:35:00Z", True),                  # 03:35 EEST
                         ("2026-10-25T01:35:00Z", True),                  # 03:35 EET, an hour later in UTC
                         ("2026-10-25T01:50:00Z", False),                 # 03:50 EET
                         ("2026-10-25T00:50:00Z", False)):                # 03:50 EEST
        _at(monkeypatch, m, stamp)
        inside, said = m.notify.gate_quiet()
        assert inside is quiet, stamp
        assert said == "03:30-03:45 Europe/Kyiv"


def test_the_zone_is_rig_tz_then_the_legacy_name_then_the_machines_own_then_utc(m, monkeypatch):
    monkeypatch.setenv("RIG_TZ", "America/New_York")
    monkeypatch.setenv("DISPLAY_TZ", "Europe/Kyiv")
    assert m.clock.zone_name() == "America/New_York"
    assert m.clock.hm("2026-10-25T12:00:00Z") == "08:00"                  # New York is on summer time until 2026-11-01
    monkeypatch.delenv("RIG_TZ")
    assert m.clock.zone_name() == "Europe/Kyiv"                           # the name the old setting carried
    monkeypatch.delenv("DISPLAY_TZ")
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    assert m.clock.zone_name() == "Asia/Tokyo"
    assert m.clock.hm("2026-10-25T00:00:00Z") == "09:00"
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.setattr(m.clock, "_host_zone_name", lambda: "")
    assert m.clock.zone_name() == "UTC"
    assert m.clock.hm("2026-10-25T09:00:00Z") == "09:00"


def test_a_name_that_does_not_load_is_skipped_for_the_next_source_never_turned_into_an_offset(m, monkeypatch):
    monkeypatch.setenv("RIG_TZ", "Mars/Olympus_Mons")
    monkeypatch.setenv("TZ", "Europe/Kyiv")
    assert m.clock.zone_name() == "Europe/Kyiv"
    assert m.clock.hm("2026-10-25T09:00:00Z") == "11:00"
