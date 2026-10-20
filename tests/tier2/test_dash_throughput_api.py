"""Tier 2: `/api/dash/throughput` (dash_throughput(), review-server) against a fixture wide enough to
exercise every window boundary and every source at once - merges at 2 hours, 3 days and 20 days old (so
the 1/7/30-day windows each include a different count), a matching done/ commit, journal and
actions.log dispatch lines, room-outcome-audit marks spread the same three ways, and one live room the
merged cid can join to for fix rounds and calls/refusals.
"""
import json
import subprocess
import time

from conftest import add_conversation, get_json


def _git(root, *args, timeout=30, env=None):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout, env=env)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _iso_z(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _write_decision(review_dir, cid, at_epoch, projects, branch="task/x"):
    review_dir.mkdir(exist_ok=True, parents=True)
    text = ("Злито в %s: %s. Гілку видалено, проект відпущено."
           % (branch, ", ".join("%s abc%04d" % (p, i) for i, p in enumerate(projects))))
    (review_dir / (cid + ".decision.result")).write_text(json.dumps({
        "cid": cid, "id": "", "action": "merge", "state": "merged", "text": text,
        "at": _iso_z(at_epoch), "results": [],
    }), encoding="utf-8")


def _init_project_with_done_commit(projects_root, project, slug, when):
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
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(when)) + " +0000"
    env["GIT_AUTHOR_DATE"] = stamp
    env["GIT_COMMITTER_DATE"] = stamp
    _git(root, "commit", "-q", "-m", "file: %s merged, task moved to done/" % slug, env=env)


def test_throughput_windows_sources_and_join_to_a_live_room(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    now = time.time()

    merge1_cid = "11112222-3333-4444-5555-666677778888"
    merge2_cid = "22223333-4444-5555-6666-777788889999"
    merge3_cid = "33334444-5555-6666-7777-888899990000"
    merge1_at = now - 2 * 3600            # inside 1d, 7d, 30d
    merge2_at = now - 3 * 86400           # inside 7d, 30d only
    merge3_at = now - 20 * 86400          # inside 30d only

    _write_decision(tmp_path / "reviews", merge1_cid, merge1_at, ["demo-proj"])
    _write_decision(tmp_path / "reviews", merge2_cid, merge2_at, ["demo-proj"])
    _write_decision(tmp_path / "reviews", merge3_cid, merge3_at, ["demo-proj"])

    _init_project_with_done_commit(tmp_path / "projects", "demo-proj", "demo-task", now - 3600)

    dispatch_at = now - 2.5 * 3600
    journal_text = ("%s devtools rig-autodispatch[1]: dispatched: room 11112222 on demo-proj/demo-task\n"
                    % time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(dispatch_at)))
    lane_text = ""   # no lane-cycle lines fixtured -> idle hours reads as unmeasured, honestly
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: (
        lane_text if "hours ago" in since_arg else journal_text)

    log_line = ("%s dispatch demo-proj/demo-task -> {'ok': True, 'cid': '%s', 'url': 'x'} "
               "caller=127.0.0.1 shape=script ua=\"x\""
               % (time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(dispatch_at)), merge1_cid))
    (tmp_path / "panel-state" / "actions.log").write_text(log_line + "\n", encoding="utf-8")

    (tmp_path / "panel-state" / "room-audit.json").write_text(json.dumps({
        "told": {"demo-task": {"cid": "aaaa1111", "at": now - 3600, "kind": "empty"},
                "other-task": {"cid": "cccc3333", "at": now - 20 * 86400, "kind": None}},
        "retried": {"another-task": {"cid": "bbbb2222", "at": now - 3 * 86400 + 3600,
                                    "kind": "committed_no_writeup"}},
        "replaced": {"lane-fail-task": {"cid": "dddd4444", "at": now - 1800, "kind": None}},
    }), encoding="utf-8")

    add_conversation(merge1_cid, execution_status="finished",
                     tags={"autofixrounds": "2", "project": "demo-proj", "task": "demo-task"})

    status, body = get_json(base_url, "/api/dash/throughput", token)
    assert status == 200, body

    by_window = body["by_window"]
    assert by_window["1"]["merged"]["decisions"] == 1
    assert by_window["7"]["merged"]["decisions"] == 2
    assert by_window["30"]["merged"]["decisions"] == 3
    # The done/-commit cross-check is a *different* source and need not equal the decision count -
    # only one project has a done/ commit fixtured, and it lands in every window.
    assert by_window["1"]["merged"]["done_commits"] == 1
    assert by_window["30"]["merged"]["done_commits"] == 1

    assert by_window["1"]["rooms_started"]["journal"] == 1
    assert by_window["1"]["rooms_started"]["actions_log"] == 1
    assert by_window["30"]["rooms_started"]["journal"] == 1

    assert by_window["1"]["outcomes"] == {"empty": 1, "committed_no_writeup": 0, "unknown": 0, "replaced": 1}
    assert by_window["7"]["outcomes"] == {"empty": 1, "committed_no_writeup": 1, "unknown": 0, "replaced": 1}
    assert by_window["30"]["outcomes"] == {"empty": 1, "committed_no_writeup": 1, "unknown": 1, "replaced": 1}

    dtm1 = by_window["1"]["dispatch_to_merge_minutes"]
    assert dtm1["matched"] == 1 and dtm1["of"] == 1
    assert abs(dtm1["median"] - 30.0) < 0.5
    dtm30 = by_window["30"]["dispatch_to_merge_minutes"]
    assert dtm30["matched"] == 1 and dtm30["of"] == 3
    assert abs(dtm30["median"] - 30.0) < 0.5

    fr1 = by_window["1"]["fix_rounds"]
    assert fr1["matched"] == 1 and fr1["of"] == 1
    assert fr1["median"] == 2
    cr1 = by_window["1"]["calls_refusals"]
    assert cr1["matched"] == 1
    assert cr1["calls"] == 0 and cr1["refusals"] == 0   # no room_keys wired in the fixture - honest 0s

    # Lane idle hours: no lane-cycle lines were fixtured at all - this must read as unmeasured, not 0.
    assert body["lanes_idle_hours_24h"] is None
    assert body["lanes_idle_reason"]

    assert "demo-proj" in body["projects"]
    proj = body["projects"]["demo-proj"]["windows"]
    assert proj["1"]["merged_decisions"] == 1
    assert proj["30"]["merged_decisions"] == 3


def test_throughput_with_no_fixtures_reads_zero_merges_and_unmeasured_journal(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: None
    status, body = get_json(base_url, "/api/dash/throughput", token)
    assert status == 200
    assert body["by_window"]["1"]["merged"]["decisions"] == 0
    assert body["sources_unmeasured"]["rooms_started_journal"] is True
    assert body["by_window"]["1"]["rooms_started"]["journal"] is None
