"""rig-panel-2026-09-28-the-dashboard-shows-throughput: unit-level coverage for `dash_throughput()`'s
own computations (review-server) - each data source read and parsed on its own, with a fixture standing
in for the file/journal/git state it reads, before the wiring the tier-2 HTTP test proves end to end.
"""
import calendar
import json
import subprocess
import time

import conftest


def _git(root, *args, timeout=30, env=None):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout, env=env)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _iso_z(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _write_decision(review_dir, cid, state, at_epoch, text=""):
    (review_dir / (cid + ".decision.result")).write_text(json.dumps({
        "cid": cid, "id": "", "action": "merge" if state == "merged" else "park",
        "state": state, "text": text, "at": _iso_z(at_epoch), "results": [],
    }), encoding="utf-8")


# ───────────────────────────── throughput_merged_decisions() ─────────────────────────────

def test_merged_decision_is_parsed_with_project_branch_and_epoch(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    now = time.time()
    _write_decision(tmp_path / "reviews", "aaaa1111-0000-0000-0000-000000000001", "merged", now,
                    text="Злито в fix/crlf-drift-dev: components/JQueryFormStyler-Modern 762ba13. "
                         "Гілку видалено, проект відпущено.")
    merges = rs.throughput_merged_decisions()
    assert merges is not None and len(merges) == 1
    merge = merges[0]
    assert merge["cid"] == "aaaa1111-0000-0000-0000-000000000001"
    assert merge["branch"] == "fix/crlf-drift-dev"
    assert merge["projects"] == ["components/JQueryFormStyler-Modern"]
    assert abs(merge["at"] - now) < 2


def test_merged_decision_names_every_project_in_a_cross_project_merge(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    now = time.time()
    _write_decision(tmp_path / "reviews", "bbbb2222-0000-0000-0000-000000000002", "merged", now,
                    text="Злито в task/x: kontrl abc1234, vicus def5678. Гілку видалено, проект відпущено.")
    merges = rs.throughput_merged_decisions()
    assert merges[0]["projects"] == ["kontrl", "vicus"]


def test_non_merged_states_are_not_counted_as_merges(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    now = time.time()
    for state in ("done", "refused", "parked"):
        _write_decision(tmp_path / "reviews", "cid-" + state, state, now)
    assert rs.throughput_merged_decisions() == []


def test_unreadable_review_dir_reads_as_none_not_zero(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    import shutil
    shutil.rmtree(tmp_path / "reviews")
    assert rs.throughput_merged_decisions() is None


# ───────────────────────────── throughput_done_commits() ─────────────────────────────

def _init_project_with_done_commit(projects_root, project="demo-proj", slug="demo-task", when=None):
    root = projects_root / project
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    (root / "docs" / "TASKS" / "done").mkdir(parents=True)
    (root / "docs" / "TASKS" / "done" / (slug + ".md")).write_text("# done\n", encoding="utf-8")
    _git(root, "add", ".")
    import os
    env = dict(os.environ)
    if when is not None:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(when)) + " +0000"
        env["GIT_AUTHOR_DATE"] = stamp
        env["GIT_COMMITTER_DATE"] = stamp
    _git(root, "commit", "-q", "-m", "file: %s merged, task moved to done/" % slug, env=env)
    return root


def test_done_commit_is_found_with_project_and_slug(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    _init_project_with_done_commit(tmp_path / "projects", "demo-proj", "demo-task")
    commits = rs.throughput_done_commits(30)
    assert commits is not None
    matches = [c for c in commits if c["slug"] == "demo-task"]
    assert len(matches) == 1
    assert matches[0]["project"] == "demo-proj"


def test_done_commit_older_than_the_window_is_excluded(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    old = time.time() - 40 * 86400
    _init_project_with_done_commit(tmp_path / "projects", "demo-proj", "old-task", when=old)
    commits = rs.throughput_done_commits(30)
    assert commits is not None
    assert not [c for c in commits if c["slug"] == "old-task"]


def test_unreadable_projects_root_reads_as_none(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    import shutil
    shutil.rmtree(tmp_path / "projects")
    assert rs.throughput_done_commits(30) is None


# ───────────────────────────── journal parsing (dispatches, lane cycles) ─────────────────────────────

_SAMPLE_DISPATCH_JOURNAL = (
    "2026-09-27T01:59:55+00:00 devtools rig-autodispatch[1]: dispatched: room c40bb95f on "
    "kontrl/rig-model-01-head-ignores-ranking\n"
    "2026-09-27T17:42:12+00:00 devtools rig-autodispatch[2]: dispatched: room c6f187d3 on "
    "components/pie-js/pie-js-20-the-refactor\n"
)


def test_journal_dispatches_parses_cid8_project_and_task(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: _SAMPLE_DISPATCH_JOURNAL
    out = rs.throughput_journal_dispatches(30)
    assert out is not None and len(out) == 2
    assert out[0]["cid8"] == "c40bb95f"
    assert out[0]["project"] == "kontrl"
    assert out[0]["task"] == "rig-model-01-head-ignores-ranking"
    assert out[1]["project"] == "components/pie-js"
    assert out[1]["task"] == "pie-js-20-the-refactor"


def test_journal_unreadable_reads_as_none(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: None
    assert rs.throughput_journal_dispatches(30) is None


_SAMPLE_LANE_JOURNAL = (
    # cycle 1: 2 of 2 (fully busy) - never idle regardless of eligible.
    "2026-09-27T23:00:00+00:00 devtools rig-autodispatch[1]: lanes in use: 2 of 2 (a on x (running), b on y (running))\n"
    "2026-09-27T23:00:01+00:00 devtools rig-autodispatch[1]: not eligible (3):\n"
    # cycle 2, 6 minutes later: 0 of 2, 4 eligible - idle for the whole gap to the next cycle.
    "2026-09-27T23:06:00+00:00 devtools rig-autodispatch[2]: lanes in use: 0 of 2\n"
    "2026-09-27T23:06:01+00:00 devtools rig-autodispatch[2]: not eligible (1):\n"
    "2026-09-27T23:06:02+00:00 devtools rig-autodispatch[2]: eligible (4), best first:\n"
    # cycle 3, 3 minutes later: 1 of 2, but nothing eligible - not idle by this rule.
    "2026-09-27T23:09:00+00:00 devtools rig-autodispatch[3]: lanes in use: 1 of 2 (a on x (running))\n"
    "2026-09-27T23:09:01+00:00 devtools rig-autodispatch[3]: not eligible (5):\n"
)


def test_parse_lane_cycles_pairs_lanes_with_the_eligible_line_that_follows(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    cycles = rs._tp_parse_lane_cycles(_SAMPLE_LANE_JOURNAL)
    assert len(cycles) == 3
    assert cycles[0][1:] == (2, 2, 0)          # cycle 1: 2 of 2, no "eligible (" line at all -> 0
    assert cycles[1][1:] == (0, 2, 4)          # cycle 2: 0 of 2, eligible (4)
    assert cycles[2][1:] == (1, 2, 0)          # cycle 3: 1 of 2, no eligible line -> 0


def test_lane_idle_hours_counts_only_gaps_that_are_both_under_capacity_and_have_eligible_work(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: _SAMPLE_LANE_JOURNAL
    hours, cycles = rs.throughput_lane_idle_hours(24)
    assert cycles == 3
    # Only cycle 2 (0 of 2, eligible 4) counts idle, for the 3-minute gap to cycle 3: 180s = 0.05h.
    assert abs(hours - 0.05) < 0.001


def test_lane_idle_hours_is_none_when_journal_cannot_be_read(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: None
    hours, reason = rs.throughput_lane_idle_hours(24)
    assert hours is None
    assert reason


# ───────────────────────────── actions.log dispatches ─────────────────────────────

def test_actions_log_dispatches_counts_only_ok_true_lines_with_a_cid(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    now = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
    lines = [
        "%s dispatch vicus/vicus-web-50 -> {'ok': True, 'cid': 'aaaa1111-0000-0000-0000-000000000001', "
        "'url': 'x'} caller=127.0.0.1 shape=script ua=\"x\"" % now,
        "%s dispatch REFUSED kontrl/x -> {'ok': False, 'cid': 'bbbb2222', 'error': 'no'} "
        "caller=127.0.0.1 shape=script ua=\"x\"" % now,
    ]
    (tmp_path / "panel-state").mkdir(exist_ok=True)
    (tmp_path / "panel-state" / "actions.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = rs.throughput_actions_log_dispatches(30)
    assert out is not None and len(out) == 1
    assert out[0]["project"] == "vicus"
    assert out[0]["task"] == "vicus-web-50"


def test_actions_log_missing_reads_as_none(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    import os
    os.remove(tmp_path / "panel-state" / "actions.log") if (tmp_path / "panel-state" / "actions.log").exists() else None
    assert rs.throughput_actions_log_dispatches(30) is None


# ───────────────────────────── room-audit.json marks ─────────────────────────────

def test_audit_marks_flattens_told_retried_replaced_with_kind(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    now = time.time()
    (tmp_path / "panel-state" / "room-audit.json").write_text(json.dumps({
        "told": {"task-a": {"cid": "aaaa1111", "at": now, "kind": "empty"}},
        "retried": {"task-b": {"cid": "bbbb2222", "at": now, "kind": "committed_no_writeup"}},
        "replaced": {"task-c": {"cid": "cccc3333", "at": now, "kind": None}},
    }), encoding="utf-8")
    marks = rs.throughput_audit_marks()
    assert marks is not None and len(marks) == 3
    fields = {m["field"] for m in marks}
    assert fields == {"told", "retried", "replaced"}
    replaced = [m for m in marks if m["field"] == "replaced"][0]
    assert replaced["task"] == "task-c"


def test_audit_marks_unreadable_state_reads_as_none(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    (tmp_path / "panel-state" / "room-audit.json").write_text("not json", encoding="utf-8")
    assert rs.throughput_audit_marks() is None


# ───────────────────────────── median / dispatch-to-merge / fix rounds+calls ─────────────────────────────

def test_median_odd_even_and_empty(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    assert rs._tp_median([]) is None
    assert rs._tp_median([3]) == 3
    assert rs._tp_median([1, 2, 3]) == 2
    assert rs._tp_median([1, 2, 3, 4]) == 2.5


def test_dispatch_to_merge_minutes_matches_the_latest_dispatch_before_the_merge(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    now = time.time()
    merges = [{"cid": "aaaa1111-0000-0000-0000-000000000001", "at": now}]
    dispatches = [
        {"at": now - 3600, "cid8": "aaaa1111"},   # an earlier retry
        {"at": now - 600, "cid8": "aaaa1111"},    # the dispatch that actually ran last
        {"at": now + 100, "cid8": "aaaa1111"},    # after the merge - must not be picked
    ]
    median, matched, total = rs.throughput_dispatch_to_merge_minutes(merges, dispatches)
    assert matched == 1 and total == 1
    assert abs(median - 10.0) < 0.01


def test_dispatch_to_merge_minutes_unmatched_merge_is_excluded_not_zero(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    now = time.time()
    merges = [{"cid": "aaaa1111-0000-0000-0000-000000000001", "at": now}]
    median, matched, total = rs.throughput_dispatch_to_merge_minutes(merges, [])
    assert median is None
    assert matched == 0 and total == 1


def test_fix_rounds_and_calls_sums_and_medians_across_matched_rooms(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    merges = [{"cid": "r1", "at": 0}, {"cid": "r2", "at": 0}, {"cid": "unmatched", "at": 0}]
    rows = [
        {"cid": "r1", "auto_fix_rounds": 1, "calls": 10, "refusals": 1},
        {"cid": "r2", "auto_fix_rounds": 3, "calls": 20, "refusals": 0},
    ]
    fix_median, calls, refusals, matched, total = rs.throughput_fix_rounds_and_calls(merges, rows)
    assert fix_median == 2
    assert calls == 30
    assert refusals == 1
    assert matched == 2 and total == 3


def test_fix_rounds_and_calls_all_unmatched_reads_as_none(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    merges = [{"cid": "r1", "at": 0}]
    fix_median, calls, refusals, matched, total = rs.throughput_fix_rounds_and_calls(merges, [])
    assert fix_median is None and calls is None and refusals is None
    assert matched == 0 and total == 1


# ───────────────────────────── dash_throughput() end to end (no HTTP) ─────────────────────────────

def test_dash_throughput_reports_unmeasured_sources_honestly(tmp_path):
    """With no journal to ask (monkeypatched to None) and no room-audit.json at all, the whole rig-wide
    picture must say so per source rather than printing zeros - the rule this feature exists to keep."""
    rs = conftest.load_review_server(tmp_path)
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: None
    result = rs.dash_throughput()
    assert result["sources_unmeasured"]["rooms_started_journal"] is True
    assert result["sources_unmeasured"]["outcomes"] is True
    assert result["by_window"]["1"]["rooms_started"]["journal"] is None
    assert result["by_window"]["1"]["outcomes"] is None
    # No decision.result files at all is a legitimate zero, not an unmeasured source.
    assert result["sources_unmeasured"]["merged_decisions"] is False
    assert result["by_window"]["1"]["merged"]["decisions"] == 0


def test_dash_throughput_counts_a_real_merge_in_every_window_it_falls_in(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: None
    now = time.time()
    _write_decision(tmp_path / "reviews", "aaaa1111-0000-0000-0000-000000000009", "merged",
                    now - 3600, text="Злито в t: demo-proj abc1234. Гілку видалено, проект відпущено.")
    result = rs.dash_throughput()
    for window in ("1", "7", "30"):
        assert result["by_window"][window]["merged"]["decisions"] == 1
    assert "demo-proj" in result["projects"]
