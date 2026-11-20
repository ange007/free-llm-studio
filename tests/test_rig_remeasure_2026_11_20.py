"""`host-scripts/rig-remeasure` (CT 109): which dates are due in the rig's own clock, that a done date is not run again, that the state goes through filestore, the
summary text built from the two reports' JSON, the notice's argv (category rooms, never quiet), the retry cap, and the settings, units, ship row. Offline: no host,
no report, no notice is really run."""
import datetime
import importlib.machinery
import importlib.util
import json
import os

import conftest
import pytest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-remeasure")
HOST_SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")
D1, D2 = datetime.datetime(2026, 11, 23, 9, 0), datetime.datetime(2026, 11, 27, 9, 0)


@pytest.fixture(autouse=True)
def _english(monkeypatch):
    import rigcore.common.i18n as i18n
    monkeypatch.setattr(i18n, "lang", lambda: "en")


def load():
    loader = importlib.machinery.SourceFileLoader("rig_remeasure_t", SCRIPT)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_remeasure_t", loader))
    loader.exec_module(mod)
    return mod


def room(n, merged, share, actions=40.0, hours=3.0, cuts=None, rounds=1.2):
    return {"rooms": n, "merged": merged, "merged_share": share, "actions_median": actions, "hours_to_merge_median": hours, "cuts": cuts or {}, "review_rounds_mean": rounds}


SPLIT = {"periods": {
    "before": {"rooms": {"whole": room(10, 2, 0.2, cuts={"budget": 1, "stall": 2}), "stage": room(20, 8, 0.4), "deeper": room(5, 1, 0.2, hours=None)},
               "parents": {"whole": {"rooms_per_done_mean": 2.0}, "stage": {"rooms_per_done_mean": 5.5}, "deeper": {"rooms_per_done_mean": None}}},
    "after": {"rooms": {"whole": room(12, 6, 0.5), "stage": room(15, 9, 0.6, cuts={"no_change": 1}), "deeper": room(0, 0, None, actions=None, hours=None, rounds=None)},
              "parents": {"whole": {"rooms_per_done_mean": 1.5}, "stage": {"rooms_per_done_mean": 3.0}, "deeper": {}}}}}
MECH = {"periods": {"before": {"mechanisms": {"same_end": {"fired": 0, "rooms": 0, "merged": 0}}},
                    "after": {"mechanisms": {"same_end": {"fired": 3, "rooms": 2, "merged": 1}, "whole_first": {"fired": 4, "rooms": 4, "merged": 3},
                                             "stuck_switch": {"fired": 0, "rooms": 0, "merged": 0}}}}}


# ---------------------------------------------------------------- which dates are due

def test_dates_are_read_from_the_setting_sorted_and_junk_is_skipped():
    mod = load()
    assert mod.parse_dates("2026-11-27 09:00, 2026-11-23 09:00, nonsense, ") == [D1, D2]
    assert mod.parse_dates("") == []


def test_a_date_is_due_when_the_rig_clock_reaches_it_and_not_before():
    mod = load()
    assert mod.due_dates([D1, D2], {}, datetime.datetime(2026, 11, 23, 8, 59)) == []
    assert mod.due_dates([D1, D2], {}, datetime.datetime(2026, 11, 23, 9, 0)) == [D1]
    assert mod.due_dates([D1, D2], {}, datetime.datetime(2026, 11, 28, 1, 0)) == [D1, D2]


def test_the_clock_is_the_rigs_tz_not_the_hosts(monkeypatch):
    """CT 109 runs on UTC: 09:00 Kyiv on 2026-11-23 (UTC+2) is 07:00 UTC."""
    mod = load()
    monkeypatch.setattr(mod.rigconf, "get", lambda name, fallback="": "Europe/Kyiv" if name == "RIG_TZ" else fallback)
    here = mod.now_local()
    import zoneinfo
    assert abs((here - datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Kyiv")).replace(tzinfo=None)).total_seconds()) < 5


def test_a_done_or_failed_date_is_skipped_a_retrying_one_is_not_and_force_runs_anything():
    mod = load()
    late = datetime.datetime(2026, 11, 30, 12, 0)
    state = {mod.key_of(D1): {"status": "done"}, mod.key_of(D2): {"status": "retry", "tries": 1}}
    assert mod.due_dates([D1, D2], state, late) == [D2]
    state[mod.key_of(D2)] = {"status": "failed"}
    assert mod.due_dates([D1, D2], state, late) == []
    assert mod.due_dates([D1, D2], state, late, force=D1) == [D1]


def test_the_window_covers_the_span_since_the_date_twice_rounded_up():
    mod = load()
    since = datetime.datetime(2026, 11, 19)
    assert mod.window_days(since, D1) == 10            # 4.375 days -> 5, twice
    assert mod.window_days(since, D2) == 18            # 8.375 days -> 9, twice
    assert mod.window_days(since, since) == 2


def test_the_reports_are_asked_for_json_with_the_since_date(monkeypatch):
    mod = load()
    argv = mod.mech_argv(10, "2026-11-19")
    assert argv[1:] == ["--days", "10", "--date", "2026-11-19", "--json"]
    split = mod.split_argv(10, "2026-11-19")
    assert split[0] == "python3" and split[-5:] == ["--days", "10", "--date", "2026-11-19", "--json"] and split[2].endswith("rig/rig-split-report")


# ---------------------------------------------------------------- the text and the notice

def test_the_summary_is_built_from_both_reports_and_stays_short():
    mod = load()
    text = mod.summary_text("2026-11-23", "2026-11-19", 10, MECH, SPLIT)
    assert len(text) <= 1500
    assert "before whole: merged 2/10 (20%); rooms per done task 2; actions 40; hours to merge 3; cuts 3 (budget 1, stall 2); rounds 1.2" in text
    assert "after stage: merged 9/15 (60%); rooms per done task 3; actions 40; hours to merge 3; cuts 1 (no_change 1); rounds 1.2" in text
    assert "before deeper: merged 1/5 (20%); rooms per done task -; actions 40; hours to merge -" in text
    assert "after deeper: merged 0/0 (-)" in text
    assert "Mechanisms after (fired/rooms/merged): same_end 3/2/1, whole_first 4/4/3" in text
    assert "Mechanisms before (fired/rooms/merged): -" in text
    assert "stuck_switch" not in text


def test_the_summary_survives_empty_reports_and_is_cut_at_the_limit():
    mod = load()
    text = mod.summary_text("2026-11-23", "2026-11-19", 10, {}, {})
    assert "before whole: merged 0/0 (-)" in text
    many = {"periods": {"after": {"mechanisms": {"m%03d" % n: {"fired": 9, "rooms": 9, "merged": 9} for n in range(300)}}}}
    assert len(mod.summary_text("2026-11-23", "2026-11-19", 10, many, SPLIT)) <= 1500


def test_the_notice_is_category_rooms_and_neither_quiet_nor_silent():
    mod = load()
    argv = mod.notice_argv("2026-11-23", "the text")
    assert argv[0].endswith("rig-notify")
    assert argv[argv.index("--category") + 1] == "rooms"
    assert argv[argv.index("--kind") + 1] == "remeasure-2026-11-23" and argv[argv.index("--source") + 1] == "rig-remeasure"
    assert "--quiet" not in argv and "--silent" not in argv and argv[-1] == "the text"


# ---------------------------------------------------------------- one date: state, notice, retries

@pytest.fixture
def rig(monkeypatch, tmp_path):
    mod = load()
    path = str(tmp_path / "rr" / "state.json")
    sent, calls = [], {"reports": 0}
    mod.STATE = path
    monkeypatch.setattr(mod, "tell", lambda date, text: (sent.append((date, text)) or True))

    def reports(days, since):
        calls["reports"] += 1
        return MECH, SPLIT
    monkeypatch.setattr(mod, "reports", reports)
    mod.sent, mod.calls, mod.path = sent, calls, path
    return mod


NOW = datetime.datetime(2026, 11, 23, 9, 5)


def test_a_sent_notice_records_the_date_done_through_filestore_and_it_is_not_run_again(rig, monkeypatch):
    written = []
    real = rig.fs.update_json
    monkeypatch.setattr(rig.fs, "update_json", lambda path, fn, **kw: (written.append(path) or real(path, fn, **kw)))
    assert rig.run_date(D1, "2026-11-19", False, rig.path, NOW) == "done"
    assert written == [rig.path]
    row = json.load(open(rig.path, encoding="utf-8"))["2026-11-23 09:00"]
    assert row["status"] == "done" and row["notice"] == "sent" and row["days"] == 10
    assert len(rig.sent) == 1 and rig.sent[0][0] == "2026-11-23" and "Re-measurement 2026-11-23" in rig.sent[0][1]
    assert rig.due_dates([D1, D2], rig.load_state(rig.path), NOW) == []


def test_the_script_writes_no_file_itself():
    source = open(SCRIPT, encoding="utf-8").read()
    assert "open(" not in source and "json.dump(" not in source and "os.rename" not in source and "os.replace" not in source
    assert "fs.update_json" in source


def test_a_dry_run_prints_and_sends_and_records_nothing(rig, capsys):
    assert rig.run_date(D1, "2026-11-19", True, rig.path, NOW) == "printed"
    assert "Re-measurement 2026-11-23" in capsys.readouterr().out
    assert rig.sent == [] and not os.path.exists(rig.path)


def test_a_failed_report_is_retried_and_after_three_tries_recorded_failed_with_a_notice_that_says_so(rig, monkeypatch):
    def broken(days, since):
        rig.calls["reports"] += 1
        raise RuntimeError("rig-mech-report exited 1: boom")
    monkeypatch.setattr(rig, "reports", broken)
    assert rig.run_date(D1, "2026-11-19", False, rig.path, NOW) == "retry"
    assert rig.run_date(D1, "2026-11-19", False, rig.path, NOW) == "retry"
    assert rig.sent == [] and rig.load_state(rig.path)["2026-11-23 09:00"]["tries"] == 2
    assert rig.run_date(D1, "2026-11-19", False, rig.path, NOW) == "failed"
    row = rig.load_state(rig.path)["2026-11-23 09:00"]
    assert row["status"] == "failed" and row["tries"] == 3 and "boom" in row["why"]
    assert len(rig.sent) == 1 and "failed after 3 tries" in rig.sent[0][1] and "boom" in rig.sent[0][1]
    assert rig.calls["reports"] == 3
    assert rig.due_dates([D1], rig.load_state(rig.path), NOW) == []                # recorded: no fourth try


def test_a_notice_that_is_not_sent_does_not_record_the_date_done(rig, monkeypatch):
    monkeypatch.setattr(rig, "tell", lambda date, text: False)
    assert rig.run_date(D1, "2026-11-19", False, rig.path, NOW) == "retry"
    row = rig.load_state(rig.path)["2026-11-23 09:00"]
    assert row["status"] == "retry" and row["tries"] == 1 and "notice" in row["why"]
    assert rig.due_dates([D1], rig.load_state(rig.path), NOW) == [D1]


def test_the_failed_notice_that_cannot_be_sent_keeps_the_date_open_without_new_report_runs(rig, monkeypatch):
    monkeypatch.setattr(rig, "tell", lambda date, text: False)
    for _ in range(5):
        rig.run_date(D1, "2026-11-19", False, rig.path, NOW)
    row = rig.load_state(rig.path)["2026-11-23 09:00"]
    assert row["status"] == "retry" and row["tries"] == 3
    assert rig.calls["reports"] == 3                                               # the report is not run after the cap: only the notice is retried


# ---------------------------------------------------------------- the settings, the units, the ship row

def test_the_settings_have_the_owners_defaults_and_labels_in_both_languages():
    import rigcore.common.settings as settings
    assert settings.BY_KEY["remeasure.dates"].default == "2026-11-23 09:00, 2026-11-27 09:00"
    assert settings.BY_KEY["remeasure.since"].default == "2026-11-19"
    for key in ("remeasure.dates", "remeasure.since"):
        setting = settings.BY_KEY[key]
        assert setting.uk and setting.en and setting.hint_uk and setting.hint_en
    import rigcore.common.i18n as i18n
    for key in ("head", "class", "mech", "failed"):
        assert i18n.catalogue("en")["remeasure.notice." + key] and i18n.catalogue("uk")["remeasure.notice." + key]


def test_the_timer_is_hourly_and_persistent_the_service_oneshot_and_all_three_have_a_ship_row():
    timer = open(os.path.join(HOST_SCRIPTS, "rig-remeasure.timer"), encoding="utf-8").read()
    service = open(os.path.join(HOST_SCRIPTS, "rig-remeasure.service"), encoding="utf-8").read()
    assert "OnActiveSec=" in timer and "OnUnitActiveSec=1h" in timer and "Persistent=true" in timer and "WantedBy=timers.target" in timer
    assert "Type=oneshot" in service and "ExecStart=/usr/local/bin/rig-remeasure" in service
    assert open(SCRIPT, encoding="utf-8").readline().startswith("#!/usr/bin/env python3")
    from test_rig_ship import rs
    row = rs.TARGET_LISTS["host-scripts"]["109"].split()
    for name in ("rig-remeasure", "rig-remeasure.service", "rig-remeasure.timer"):
        assert name in row
