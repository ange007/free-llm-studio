"""The rules of the one quota state (`quota_state.py`): when a window forbids use, what a reader may believe, and the small
helpers that read a provider's answer. Pure rules over plain dicts and a clock; the only file touched is a tmp one."""
import calendar
import json
import os

import conftest

LITELLM = conftest.GATEWAY_DIR
NOW = float(calendar.timegm((2026, 9, 21, 12, 0, 0)))
DAY = 86400.0


def _qs():
    return conftest._load_module_from_path(os.path.join(LITELLM, "quota_state.py"), "quota_state_t", {})


def _w(**over):
    base = {"kind": "monthly", "unit": "percent", "percent": 10.0, "left": None, "limit": None, "used": None,
            "reset": NOW + 5 * DAY, "status": None, "free_only": False, "hold": True, "stop_percent": 100.0,
            "floor_share": 0.0}
    base.update(over)
    return base


def _row(*windows):
    return {"basket": "x", "billing": "flat", "read_at": NOW, "windows": list(windows)}


def test_a_window_with_room_is_not_spent():
    assert _qs().spent(_row(_w()), NOW) is None


def test_the_providers_own_status_spends_a_window_until_its_reset():
    qs = _qs()
    until, why, free_only = qs.spent(_row(_w(percent=100.0, status="rate-limited")), NOW)[:3]
    assert until == NOW + 5 * DAY and "rate-limited" in why and free_only is False


def test_the_used_share_reaching_the_stop_mark_spends_it():
    qs = _qs()
    assert qs.spent(_row(_w(percent=84.9, stop_percent=85.0)), NOW) is None
    assert qs.spent(_row(_w(percent=85.0, stop_percent=85.0)), NOW)[0] == NOW + 5 * DAY


def test_nothing_left_spends_a_counted_window_and_floor_share_spends_it_earlier():
    qs = _qs()
    counted = dict(percent=None, unit="requests", limit=1000.0, left=0.0)
    assert qs.spent(_row(_w(**counted)), NOW)
    assert qs.spent(_row(_w(**dict(counted, left=50.0))), NOW) is None
    assert qs.spent(_row(_w(**dict(counted, left=100.0, floor_share=0.1))), NOW)
    assert qs.spent(_row(_w(**dict(counted, left=101.0, floor_share=0.1))), NOW) is None


def test_a_window_with_hold_false_is_shown_but_never_holds():
    assert _qs().spent(_row(_w(percent=100.0, status="exhausted", hold=False)), NOW) is None


def test_a_hold_the_watcher_derived_wins_while_it_lasts_and_is_forgotten_after():
    qs = _qs()
    held = _w(percent=1.0, hold_until=NOW + 3600, hold_why="today's share is used")
    until, why, _free = qs.spent(_row(held), NOW)[:3]
    assert until == NOW + 3600 and "today" in why
    assert qs.spent(_row(held), NOW + 7200) is None


def test_a_reading_whose_own_reset_has_passed_is_not_believed():
    qs = _qs()
    over = _w(percent=100.0, status="rate-limited", reset=NOW - 60)
    assert qs.spent(_row(over), NOW) is None
    assert qs.spent(_row(_w(percent=100.0, reset=None)), NOW) is None


def test_the_latest_end_among_spent_windows_wins_and_free_only_needs_all_of_them():
    qs = _qs()
    band = _w(kind="free band", percent=100.0, reset=NOW + DAY, free_only=True)
    month = _w(percent=100.0, reset=NOW + 9 * DAY)
    assert qs.spent(_row(band), NOW)[2] is True
    until, _why, free_only = qs.spent(_row(band, month), NOW)[:3]
    assert until == NOW + 9 * DAY and free_only is False


def test_spent_all_lists_only_the_spent_baskets(tmp_path):
    qs = _qs()
    rows = {"a": _row(_w(percent=100.0)), "b": _row(_w())}
    assert set(qs.spent_all(NOW, rows)) == {"a"}


def test_a_missing_or_broken_file_gives_no_verdict(tmp_path):
    qs = _qs()
    assert qs.load(str(tmp_path / "none.json")) == {}
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert qs.load(str(broken)) == {}
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"baskets": [1, 2]}), encoding="utf-8")
    assert qs.load(str(wrong)) == {}
    qs.FILE = str(tmp_path / "none.json")
    assert qs.spent_all(NOW) == {}


def test_load_reads_a_good_file_and_drops_rows_that_are_not_objects(tmp_path):
    qs = _qs()
    good = tmp_path / "s.json"
    good.write_text(json.dumps({"version": 1, "baskets": {"a": _row(_w()), "b": 3}}), encoding="utf-8")
    assert set(qs.load(str(good))) == {"a"}


def test_reading_age():
    qs = _qs()
    assert qs.reading_age({"read_at": NOW - 90}, NOW) == 90
    assert qs.reading_age({}, NOW) is None


def test_scarce_means_a_small_monthly_count_of_requests():
    qs = _qs()
    scarce = _w(unit="requests", percent=None, limit=200.0, left=100.0)
    assert qs.is_scarce(_row(scarce), now=NOW) is True
    assert qs.is_scarce(_row(dict(scarce, limit=5000.0)), now=NOW) is False          # a big allowance is not scarce
    assert qs.is_scarce(_row(dict(scarce, limit=5000.0)), threshold=10000, now=NOW) is True
    assert qs.is_scarce(_row(dict(scarce, unit="usd")), now=NOW) is False
    assert qs.is_scarce(_row(dict(scarce, reset=NOW - 1)), now=NOW) is False         # a finished period says nothing
    assert qs.is_scarce(_row(dict(scarce, period_days=7)), now=NOW) is False
    assert qs.is_scarce({}, now=NOW) is False


def test_per_day_and_percent_windows():
    qs = _qs()
    assert qs.per_day(_row(_w(per_day=7))) == 7
    assert qs.per_day(_row(_w())) is None
    assert qs.percent_windows(_row(_w(percent=40.0, usd=60.0), _w(percent=None))) == [
        ("monthly", 40.0, 100.0, NOW + 5 * DAY, 60.0)]


def test_purse_capacity_is_the_smallest_daily_budget_over_the_dollar_windows():
    qs = _qs()
    five_hours = _w(kind="rolling", percent=50.0, usd=12.0, hours=5.0, reset=NOW + 3600)
    month = _w(percent=50.0, usd=60.0, hours=720.0, reset=NOW + 10 * DAY)
    per_step = 1.0 * 100000 / 1e6 + 1.0 * 1500 / 1e6
    # the month leaves $30 over 10 days = $3 a day; the five-hour window refills (12 * 24 / 5 = $57.6 a day)
    assert qs.purse_capacity(_row(five_hours, month), 1.0, 1.0, now=NOW) == int(3.0 / per_step)
    assert qs.purse_capacity(_row(five_hours), 1.0, 1.0, now=NOW) == int(57.6 / per_step)


def test_purse_capacity_is_none_without_a_price_or_a_dollar_window():
    qs = _qs()
    assert qs.purse_capacity(_row(_w(percent=50.0, usd=60.0)), 0, 0, now=NOW) is None
    assert qs.purse_capacity(_row(_w(percent=50.0)), 1.0, 1.0, now=NOW) is None


def test_dig_follows_dotted_paths_indexes_and_fans_out():
    qs = _qs()
    data = {"a": {"b": [{"c": 1}, {"c": 2}]}, "m": {"x": {"v": 3}, "y": {"v": 4}}}
    assert qs.dig(data, "a.b.1.c") == 2
    assert qs.dig(data, "a.b.*.c") == [1, 2]
    assert qs.dig(data, "m.*.v") == [3, 4]
    assert qs.dig(data, "a.b.5.c") is None
    assert qs.dig(data, "a.zzz") is None
    assert qs.dig(data, "a.b.c") is None
    assert qs.dig({"a": 1}, "a.*") is None
    assert qs.dig(data, "") == data


def test_total_adds_a_fan_out_and_skips_what_is_no_number():
    qs = _qs()
    assert qs.total([1, 2.5, None, "x", "4"]) == 7.5
    assert qs.total([]) is None
    assert qs.total([None]) is None
    assert qs.total("12") == 12.0
    assert qs.total(True) is None
    assert qs.total(None) is None
    assert qs.total([[1, 2], [3]]) == 6.0


def test_epoch_of_takes_iso_seconds_and_milliseconds():
    qs = _qs()
    stamp = float(calendar.timegm((2026, 10, 1, 0, 0, 0)))
    assert qs.epoch_of("2026-10-01T00:00:00Z") == stamp
    assert qs.epoch_of("2026-10-01") == stamp
    assert qs.epoch_of(stamp) == stamp
    assert qs.epoch_of(int(stamp * 1000)) == stamp
    assert qs.epoch_of("not a date") is None
    assert qs.epoch_of("") is None and qs.epoch_of(None) is None


def test_calendar_resets_roll_over_the_year():
    qs = _qs()
    assert qs.calendar_reset("day", NOW) == float(calendar.timegm((2026, 9, 22, 0, 0, 0)))
    assert qs.calendar_reset("month", NOW) == float(calendar.timegm((2026, 10, 1, 0, 0, 0)))
    december = float(calendar.timegm((2026, 12, 15, 0, 0, 0)))
    assert qs.calendar_reset("month", december) == float(calendar.timegm((2027, 1, 1, 0, 0, 0)))


def test_add_month_clamps_the_day():
    qs = _qs()
    assert qs.add_month(float(calendar.timegm((2027, 1, 31, 6, 0, 0)))) == float(calendar.timegm((2027, 2, 28, 6, 0, 0)))
    assert qs.add_month(float(calendar.timegm((2026, 12, 5, 0, 0, 0)))) == float(calendar.timegm((2027, 1, 5, 0, 0, 0)))
