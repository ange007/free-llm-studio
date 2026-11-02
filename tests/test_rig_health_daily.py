"""rig-health-daily: the day's numbers from the readers' own output, on fixtures shaped like the live output
(2026-10-04: `llm-stats --stall`, /api/dash/rooms, the rig-autodispatch journal, usage.json, df, lvs)."""
import calendar
import json
import time

import conftest

PATH = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-health-daily"
NOW = calendar.timegm(time.strptime("2026-10-04 22:00:00", "%Y-%m-%d %H:%M:%S"))


def load():
    return conftest._load_module_from_path(PATH, "rig_health_daily", {})


def iso(hours_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - hours_ago * 3600))


STALL = """-- 1+3. caller-visible 429 per hour (access log) and lane_wait --
hour              posts    429   share   waited   gave up  holds  released router 6538 (per fallback level)
2026-10-04T01       100     80   80.0%        0         2      0         0 842
2026-10-04T02       300     20    6.7%        5         1      0         0 474
2026-10-04T03         0      0 no lines        0         0      0         0 0
window: 400 completions, 100 answered 429 (25.0%)
"""
ROOMS = json.dumps({"rows": [
    {"created": iso(2), "updated": iso(1), "status": "running"},
    {"created": iso(30), "updated": iso(3), "status": "finished"},
    {"created": iso(5), "updated": iso(4), "status": "error"},
    {"created": iso(50), "updated": iso(40), "status": "error"},        # both outside the day
    {"created": iso(6), "updated": iso(5), "status": "stuck"}]})
BURN = "\n".join(json.dumps(e) for e in (
    {"at": NOW - 3600, "event": "opened"}, {"at": NOW - 3500, "event": "empty"},
    {"at": NOW - 90000, "event": "empty"}, {"at": NOW - 10, "event": "empty"})) + "\nnot json\n"
USAGE = json.dumps({"day": {"totals": {"calls": 1000, "failed": 300, "tok_in": 5_000_000, "tok_out": 50_000, "spend": 0}}})
JOURNAL = """Starting rig-autodispatch.service
mode: on (settings: dispatch.mode = on)
refusing: every lane this may use is taken (7 of 2)
refusing: a second line of the same tick
Finished.
mode: on
refusing: every lane this may use is taken (3 of 2)
mode: on
refusing: no provider behind lane code has 5% of its day left - nim has 1.2% of its day left
mode: on
nothing to dispatch as it is: every eligible task was just split
mode: on
dispatched: room d26bb8f8 on vicus/some-task
"""
MERGES = "vicus\t2\nkontrl\t0\nlibs/@foundation\t1\n"
DF = "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/x 71933256 53953336 14587152 79% /\n"
LVS = "  backup           36.07\n  data             72.39\n  root\n  vm-109-disk-0    78.66\n"
SLOTS = '{"used_bytes": 4141907448, "cap_bytes": 8000000000, "slots": 4}'
RAW = {"merges": MERGES, "rooms": ROOMS, "burn": BURN, "stall": STALL, "usage": USAGE, "journal": JOURNAL,
       "root": DF, "slots": SLOTS, "pool": LVS}


def test_the_stall_rows_are_summed_and_an_empty_hour_counts_as_nothing():
    assert load().parse_stall(STALL) == {"posts": 400, "answered_429": 100, "share_429": 25.0,
                                         "lane_waited": 5, "lane_gave_up": 3}


def test_a_stall_output_with_no_rows_is_unknown_not_zero():
    assert load().parse_stall("-- 1+3 --\n   no lines\n") is None


def test_rooms_are_counted_by_the_day_they_were_created_or_last_touched():
    assert load().parse_rooms(ROOMS, NOW) == {"listed": 5, "opened": 3, "finished": 1, "errored": 1, "stuck": 1}


def test_empty_rooms_come_from_the_ledger_inside_the_window_only():
    assert load().parse_burn(BURN, NOW) == 2


def test_the_dispatcher_journal_gives_ticks_dispatches_and_the_first_refusal_by_folded_reason():
    got = load().parse_dispatch(JOURNAL)
    assert (got["ticks"], got["dispatched"], got["idle"]) == (5, 1, 1)
    assert got["refused"] == {"every lane this may use is taken": 2,
                              "no provider behind lane code has N% of its day left": 1}


def test_merges_per_project_drop_the_projects_with_none():
    assert load().parse_merges(MERGES) == {"vicus": 2, "libs/@foundation": 1}


def test_the_record_adds_the_per_merge_figures_and_the_disk():
    record = load().compute(RAW, NOW, "2026-10-04")
    assert record["merges_total"] == 3
    assert record["model"]["calls_per_merge"] == 333 and record["model"]["tokens_per_merge"] == round(5_050_000 / 3)
    assert record["disk"] == {"root_109_pct": 79.0, "pool_pct": 72.39, "slots_gb": 4.1, "slots_cap_gb": 8.0}
    assert record["rooms"]["empty"] == 2 and record["missing"] == []
    assert record["gateway"]["share_429"] == 25.0


def test_a_source_that_could_not_be_read_is_named_and_never_written_as_zero():
    mod = load()
    record = mod.compute(dict(RAW, stall=None, merges=None, pool=None), NOW, "2026-10-04")
    assert record["gateway"] is None and record["merges"] is None and record["merges_total"] is None
    assert record["model"]["calls_per_merge"] is None           # no merge count, so no per-merge figure
    assert record["missing"] == ["gateway", "merges", "pool"]
    assert any("Не прочиталось: gateway, merges, pool" == line for line in record["summary"])


def test_zero_merges_is_a_real_zero_and_has_no_per_merge_figure():
    record = load().compute(dict(RAW, merges="vicus\t0\n"), NOW, "2026-10-04")
    assert record["merges"] == {} and record["merges_total"] == 0 and record["model"]["calls_per_merge"] is None
    assert record["summary"][0] == "Злито: 0"


def test_the_summary_is_short_ukrainian_lines_that_carry_the_numbers():
    lines = load().compute(RAW, NOW, "2026-10-04")["summary"]
    assert lines[0] == "Злито: 3 (libs/@foundation 1, vicus 2)"
    assert "відкрито 3, завершено 1, з помилкою 1, застрягло 1, порожніх 2" in lines[1]
    assert "429 для викликів 25.0% (100 із 400), lane_wait здався 3 разів" in lines[2]
    assert "тиків 5, запущено 1, відмов 3" in lines[4]
    assert lines[5] == "Диск: корінь 109 — 79.0%, пул — 72.39%, слоти — 4.1 ГБ із 8.0"


def test_a_second_run_the_same_day_replaces_that_days_line_and_keeps_the_order():
    mod = load()
    first = mod.merge_log("", {"day": "2026-10-03", "n": 1})
    second = mod.merge_log(first, {"day": "2026-10-04", "n": 1})
    third = mod.merge_log(second, {"day": "2026-10-04", "n": 2})
    rows = [json.loads(line) for line in third.splitlines()]
    assert rows == [{"day": "2026-10-03", "n": 1}, {"day": "2026-10-04", "n": 2}]


def test_the_file_is_cut_to_the_newest_days():
    mod = load()
    text = ""
    for day in range(1, 6):
        text = mod.merge_log(text, {"day": "2026-10-0%d" % day}, keep=3)
    assert [json.loads(line)["day"] for line in text.splitlines()] == ["2026-10-03", "2026-10-04", "2026-10-05"]


def test_the_now_page_reads_the_newest_summary_line(tmp_path):
    import rigcore.panel.now as now
    path = tmp_path / "health-daily.jsonl"
    path.write_text(json.dumps({"day": "2026-10-03", "summary": ["a"]}) + "\n" +
                    json.dumps({"day": "2026-10-04", "summary": ["b", "c"]}) + "\nnot json\n")
    assert now.last_day(str(path)) == {"day": "2026-10-04", "summary": ["b", "c"]}
    assert now.last_day(str(tmp_path / "missing")) == {}


def test_a_squashed_merge_is_counted_by_its_close_line(tmp_path):
    # 2026-11-02: the day said "Злито: 0" while 11 tasks merged - a merge is one squashed commit since 2026-10-31, not a merge commit
    import subprocess
    from rigcore.merge import squash
    module = load()
    assert module.MERGED_MARK in squash.MERGED_LINE % "x"
    repo = tmp_path / "components" / "demo"
    repo.mkdir(parents=True)
    git = lambda *a, who="agent": subprocess.run(["git", "-C", str(repo), "-c", "user.name=" + who, "-c",
                                                  "user.email=%s@local" % who, *a], check=True, capture_output=True)
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "start", who="owner")
    git("commit", "-q", "--allow-empty", "-m", "demo-task\n\n" + squash.MERGED_LINE % "demo-task")
    git("commit", "-q", "--allow-empty", "-m", "route: demo-task planned on strong")
    out = subprocess.run(["sh", "-c", module.MERGES_SH.replace(module.PROJECTS_ROOT, str(tmp_path), 1)],
                         capture_output=True, text=True).stdout
    assert module.parse_merges(out) == {"components/demo": 1}
