"""One goal-watch pass took 15-40 minutes (docs/TASKS/rig-core-2026-10-13-one-goal-watch-pass-takes-thirty-minutes.md).

It walked the rooms one after another and ran each room's gate (tests, hygiene, validate, lint, the task's check) inline,
so every room waited behind the slowest and every install waited for the pass (goal-watch-quiesce). Now:

  - `goal-watch.py --list` names the work (`pass`, then every room not merged) and `GOAL_WATCH_ONLY=<room>` serves one;
  - `goal-watch-run` (host) starts the `pass` job, then a `goal-watch-job@<room>.service` per room without a job
    running, at most GOAL_WATCH_JOBS room jobs at once, the room served longest ago first, and hands a place freed by a
    job that ended to the next room until every room has been started once (D1);
  - a run with no room set takes each room's lock without waiting and skips a room whose job holds it; the work no
    room owns is under one shared lock; the bridge's wake-ups run only the room that woke them (D2);
  - the reviewer limit is a slot reserved under a file lock BEFORE the reviewer starts, a window of 1200 s (D3);
  - the admission grants are in a file every process sees (D4);
  - `goal-watch-quiesce` waits for the pass and for the jobs, the jobs only for a bounded time, and names the rooms
    still running.
The host scripts are driven with fake `docker`/`systemctl` executables (Linux only, like the rest of the host scripts).
"""
import json
import os
import pathlib
import re
import stat
import subprocess
import sys
import time

import pytest

import conftest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = os.path.join(ROOT, "devtools-stacks", "host-scripts")
GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")
linux = pytest.mark.skipif(sys.platform == "win32", reason="fake docker/systemctl are shell scripts")


def _run_script(module, capsys=None):
    """Execute the real goal-watch.py once against `module` (the test's bridge); the SystemExit of --list or of a
    busy lock is returned, not raised."""
    src = open(GOAL_WATCH, encoding="utf-8").read()
    src = re.sub(r"loader = .*?loader\.exec_module\(b\)\n", "", src, flags=re.S)
    ns = {"b": module, "__name__": "goal_watch_under_test"}
    try:
        exec(compile(src, GOAL_WATCH, "exec"), ns)
    except SystemExit:
        pass
    if ns.get("_lock") is not None:
        ns["_lock"].close()
    return ns


def _running_room(bridge, cid):
    m = bridge.module
    m.save_goal(cid, {"objective": "do the thing", "projects": ["kontrl"], "branch": "task/x", "title": "x"})
    bridge.router.routes["oh_get:/conversations/%s" % cid] = {"execution_status": "running"}
    m.checkpoint_commit = lambda c: []


def test_list_names_the_pass_and_every_unsettled_room_not_merged(bridge, capsys, monkeypatch):
    m = bridge.module
    _running_room(bridge, "aaaaaaa1-room")
    _running_room(bridge, "bbbbbbb2-room")
    m.save_goal("ccccccc3-room", {"objective": "done", "projects": ["kontrl"], "merged": True})
    monkeypatch.setattr(sys, "argv", ["goal-watch.py", "--list"])
    _run_script(m)
    out = capsys.readouterr().out.split()
    assert out[0] == "pass" and sorted(out[1:]) == ["aaaaaaa1-room", "bbbbbbb2-room"]


def test_list_defers_recently_settled_rooms_until_a_wake_or_safety_recheck(bridge, capsys, monkeypatch):
    import rigcore.common.due as due
    m = bridge.module
    _running_room(bridge, "settled-1")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py", "--list"])
    ns = _run_script(m)
    capsys.readouterr()
    row = m.recall_goal("settled-1")
    row.update({"test_green": False, "test_head": "head1", "check_green": False, "check_head": "head1"})
    m.save_goal("settled-1", row)
    ns["settle"]("settled-1", row, "head1")

    _run_script(m)
    assert "settled-1" not in capsys.readouterr().out.split()

    due.mark_due("settled-1")
    _run_script(m)
    assert "settled-1 due" in capsys.readouterr().out.splitlines()
    due.clear_due("settled-1")

    row = m.recall_goal("settled-1")
    row["settled_at"] -= ns["SETTLE_SECONDS"]
    m.save_goal("settled-1", row)
    _run_script(m)
    assert "settled-1" in capsys.readouterr().out.split()


def test_a_changed_measured_gate_result_invalidates_a_settled_head(bridge, capsys, monkeypatch):
    m = bridge.module
    _running_room(bridge, "settled-red")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py", "--list"])
    ns = _run_script(m)
    row = m.recall_goal("settled-red")
    row.update({"test_green": False, "test_head": "head1", "check_green": False, "check_head": "head1"})
    ns["settle"]("settled-red", row, "head1")

    row = m.recall_goal("settled-red")
    row["check_green"] = True
    m.save_goal("settled-red", row)
    assert not ns["is_recently_settled"](row)
    _run_script(m)
    assert "settled-red" in capsys.readouterr().out.split()


def test_a_job_serves_only_its_own_room(bridge, capsys, monkeypatch):
    _running_room(bridge, "aaaaaaa1-room")
    _running_room(bridge, "bbbbbbb2-room")
    monkeypatch.setenv("GOAL_WATCH_ONLY", "bbbbbbb2-room")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    _run_script(bridge.module)
    out = capsys.readouterr().out
    assert "bbbbbbb2" in out and "aaaaaaa1" not in out


def test_the_pass_job_walks_no_room(bridge, capsys, monkeypatch):
    _running_room(bridge, "aaaaaaa1-room")
    monkeypatch.setenv("GOAL_WATCH_ONLY", "pass")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    _run_script(bridge.module)
    assert "aaaaaaa1" not in capsys.readouterr().out


def test_the_reviewer_window_is_the_named_constant_that_keeps_todays_rate(bridge):
    assert _run_script(bridge.module)["REVIEW_WINDOW_S"] == 1200


def test_the_reviewer_limit_is_shared_between_jobs(bridge, tmp_path):
    reviews = pathlib.Path(os.environ["GOAL_WATCH_REVIEWS_FILE"])
    first = _run_script(bridge.module)
    assert first["reviews_started"]() == 0
    assert first["reserve_review"]() is not None
    second = _run_script(bridge.module)                    # another job, another process: it sees the first's slot
    assert second["reviews_started"]() == 1 and second["reserve_review"]() is None
    stamps = json.loads(reviews.read_text())
    stamps[0] -= 1201                                      # a reviewer from an earlier window no longer counts
    reviews.write_text(json.dumps(stamps))
    assert second["reviews_started"]() == 0


def test_a_slot_given_back_when_no_reviewer_started_is_free_again(bridge):
    ns = _run_script(bridge.module)
    stamp = ns["reserve_review"]()
    assert ns["reserve_review"]() is None
    ns["release_review"](stamp)
    assert ns["reviews_started"]() == 0 and ns["reserve_review"]() is not None


@linux
def test_four_jobs_racing_for_the_last_reviewer_slot_get_one_between_them(bridge, tmp_path):
    """Four real processes reserve at once: the check and the count are one step under the file's lock."""
    code = (
        "import os, sys, time\n"
        "sys.path.insert(0, %r)\n"
        "import rigcore.common.filestore as fs\n"
        "path, window, cap = sys.argv[1], 1200, 1\n"
        "while not os.path.exists(sys.argv[2]):\n"
        "    time.sleep(0.001)\n"
        "with fs.path_lock(path, wait=30):\n"
        "    rows = [t for t in fs.read_json(path, default=[], want=list) if time.time() - t < window]\n"
        "    got = len(rows) < cap\n"
        "    time.sleep(0.05)\n"
        "    if got:\n"
        "        fs.write_json(path, rows + [time.time()])\n"
        "print('1' if got else '0')\n" % os.path.join(ROOT, "devtools-stacks", "rig-core"))
    go = tmp_path / "go"
    path = str(tmp_path / "race-reviews.json")
    procs = [subprocess.Popen([sys.executable, "-c", code, path, str(go)], stdout=subprocess.PIPE, text=True)
             for _ in range(4)]
    go.write_text("1")
    got = [p.communicate()[0].strip() for p in procs]
    assert sorted(got) == ["0", "0", "0", "1"]


def test_the_reserve_function_is_that_same_step(bridge, tmp_path):
    """reserve_review holds the file's lock from its check to its write (the pattern the race test proves)."""
    src = open(GOAL_WATCH, encoding="utf-8").read()
    body = src[src.index("def reserve_review"):src.index("def release_review")]
    assert body.index("path_lock") < body.index("len(stamps) >= REVIEWS_PER_PASS") < body.index("write_json")
    start = src.index("slot = reserve_review()")
    assert start < src.index("b.start_reviewer(cid", start)                  # taken BEFORE the reviewer starts
    assert "release_review(slot)" in src[start:start + 900]                  # and given back when none started


# ------------------------------------------------------------------------------------ D2: who serves a room

def _hold(path):
    import fcntl
    handle = open(path, "w")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


@linux
def test_a_full_run_skips_a_room_whose_job_holds_its_lock(bridge, capsys, tmp_path, monkeypatch):
    _running_room(bridge, "aaaaaaa1-room")
    _running_room(bridge, "bbbbbbb2-room")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    held = _hold(os.path.join(os.environ["GOAL_WATCH_LOCK_DIR"], "goal-watch-aaaaaaa1-room.lock"))   # the job of room a is running
    try:
        _run_script(bridge.module)
    finally:
        held.close()
    out = capsys.readouterr().out
    assert "bbbbbbb2" in out
    assert out.count("aaaaaaa1") == 1 and "свій job" in out                      # one line: it was skipped


@linux
def test_a_job_whose_room_is_already_served_exits_at_once(bridge, capsys, tmp_path, monkeypatch):
    _running_room(bridge, "aaaaaaa1-room")
    monkeypatch.setenv("GOAL_WATCH_ONLY", "aaaaaaa1-room")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    held = _hold(os.path.join(os.environ["GOAL_WATCH_LOCK_DIR"], "goal-watch-aaaaaaa1-room.lock"))
    try:
        _run_script(bridge.module)
    finally:
        held.close()
    out = capsys.readouterr().out
    assert "уже йде" in out and "aaaaaaa1" not in out


@linux
def test_the_work_no_room_owns_has_one_lock_for_the_pass_job_and_a_full_run(bridge, capsys, tmp_path, monkeypatch):
    _running_room(bridge, "aaaaaaa1-room")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    held = _hold(os.path.join(os.environ["GOAL_WATCH_LOCK_DIR"], "goal-watch-shared.lock"))             # the `pass` job is running
    try:
        _run_script(bridge.module)                                                  # a full run: the rooms, not the queue
        full = capsys.readouterr().out
        monkeypatch.setenv("GOAL_WATCH_ONLY", "pass")                               # a second pass job: refused
        _run_script(bridge.module)
        second = capsys.readouterr().out
    finally:
        held.close()
    assert "aaaaaaa1" in full and "спільну роботу" in full
    assert "уже йде" in second


def test_a_wake_up_names_a_room_by_its_first_eight_characters(bridge, capsys, monkeypatch):
    _running_room(bridge, "aaaaaaa1-room")
    _running_room(bridge, "bbbbbbb2-room")
    monkeypatch.setenv("GOAL_WATCH_ONLY", "bbbbbbb2")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    _run_script(bridge.module)
    out = capsys.readouterr().out
    assert "bbbbbbb2" in out and "aaaaaaa1" not in out


def _no_process(monkeypatch):
    """A wake-up that starts any process fails the test."""
    def boom(*a, **kw):
        raise AssertionError("a wake-up started a process: %r" % (a,))
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)


def test_wake_watcher_starts_no_process_and_marks_the_room_due(bridge, monkeypatch):
    import rigcore.common.due as due
    m = bridge.module
    _no_process(monkeypatch)
    m._WATCH_WOKE.clear()
    assert m.wake_watcher("aaaaaaa1 finished") is True
    assert due.due_names() == ["aaaaaaa1"]


def test_new_activity_wakes_a_previously_settled_room(bridge, monkeypatch):
    import threading
    import rigcore.loop as loop
    calls = []
    class _ImmediateThread:
        def __init__(self, target, **_kw):
            self.target = target
        def start(self):
            self.target()
    monkeypatch.setattr(threading, "Thread", _ImmediateThread)
    monkeypatch.setattr(loop._notify, "conv_target", lambda cid: (None, None))
    monkeypatch.setattr(loop._common, "wake_poller", lambda: None)
    monkeypatch.setattr(loop._canvas, "oh_get", lambda path: {"execution_status": "running"})
    monkeypatch.setattr(loop._records, "recall_goal", lambda cid: {"settled_head": "old-head"})
    monkeypatch.setattr(loop, "wake_watcher", lambda why: calls.append(why) or True)
    loop.hook_touch("settled-1", "new event")
    assert calls == ["settled- running"]                    # wake_watcher names a room by the first eight characters


def test_new_activity_does_not_wake_an_unsettled_room_twice(bridge, monkeypatch):
    import threading
    import rigcore.loop as loop
    calls = []
    class _ImmediateThread:
        def __init__(self, target, **_kw):
            self.target = target
        def start(self):
            self.target()
    monkeypatch.setattr(threading, "Thread", _ImmediateThread)
    monkeypatch.setattr(loop._notify, "conv_target", lambda cid: (None, None))
    monkeypatch.setattr(loop._common, "wake_poller", lambda: None)
    monkeypatch.setattr(loop._canvas, "oh_get", lambda path: {"execution_status": "running"})
    monkeypatch.setattr(loop._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(loop, "wake_watcher", lambda why: calls.append(why) or True)
    loop.hook_touch("unsettled-1", "new event")
    assert calls == []


def test_kick_watchdog_starts_no_process_and_marks_the_room_due(bridge, monkeypatch):
    import rigcore.common.due as due
    import rigcore.handover as handover
    _no_process(monkeypatch)
    handover._WATCH_KICK.clear()
    assert handover.kick_watchdog("aaaaaaa1 завершила хід") is True
    assert due.due_names() == ["aaaaaaa1"]


def test_a_burst_of_wake_ups_is_forty_marks_at_most_and_no_processes(bridge, monkeypatch):
    import rigcore.common.due as due
    m = bridge.module
    _no_process(monkeypatch)
    m._WATCH_WOKE.clear()
    for n in range(40):
        m.wake_watcher("room%04d went idle" % n)
        m.wake_watcher("room%04d went idle" % n)                  # the same room again: debounced
    assert len(due.due_names()) == 40


def test_the_debounce_is_per_room_in_both_wake_paths(bridge, monkeypatch):
    import rigcore.handover as handover
    import rigcore.common.due as due
    m = bridge.module
    _no_process(monkeypatch)
    m._WATCH_WOKE.clear()
    handover._WATCH_KICK.clear()
    assert m.wake_watcher("aaaaaaa1 a") is True
    assert m.wake_watcher("aaaaaaa1 again") is False              # the same room inside the window
    assert m.wake_watcher("bbbbbbb2 b") is True                   # another room is not swallowed by it
    assert handover.kick_watchdog("aaaaaaa1 a") is True
    assert handover.kick_watchdog("aaaaaaa1 again") is False
    assert handover.kick_watchdog("bbbbbbb2 b") is True
    assert sorted(due.due_names()) == ["aaaaaaa1", "bbbbbbb2"]


def test_the_debounce_constant_is_defined_once_in_the_handover_module():
    with open(os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "handover.py"), encoding="utf-8") as fh:
        assert len(re.findall(r"^WATCH_DEBOUNCE\s*=", fh.read(), re.M)) == 1


def test_list_marks_a_due_room_and_a_job_clears_its_mark(bridge, capsys, monkeypatch):
    import rigcore.common.due as due
    _running_room(bridge, "aaaaaaa1-room")
    _running_room(bridge, "bbbbbbb2-room")
    due.mark_due("bbbbbbb2")                                          # a wake names the first eight characters
    monkeypatch.setattr(sys, "argv", ["goal-watch.py", "--list"])
    _run_script(bridge.module)
    lines = capsys.readouterr().out.splitlines()
    assert "bbbbbbb2-room due" in lines and "aaaaaaa1-room" in lines
    monkeypatch.setenv("GOAL_WATCH_ONLY", "bbbbbbb2")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    _run_script(bridge.module)
    assert due.due_names() == []


def test_a_job_with_a_newer_rigcore_release_than_it_loaded_exits_before_acting(bridge, capsys, monkeypatch):
    import rigcore
    _running_room(bridge, "aaaaaaa1-room")
    monkeypatch.setenv("GOAL_WATCH_ONLY", "aaaaaaa1-room")
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    monkeypatch.setattr(rigcore, "_read_version", lambda: "newerrelease")
    _run_script(bridge.module)
    out = capsys.readouterr().out
    assert "замінено" in out and "aaaaaaa1" not in out


# ------------------------------------------------------------------------------ D4: grants shared between processes

def test_admission_grants_are_in_a_file_another_process_sees(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)          # the real gate, not the free one the `bridge` fixture installs
    import rigcore.admission as admission
    monkeypatch.setenv("RIG_ADMISSION_GRANTS", str(tmp_path / "grants.json"))
    admission._GRANTS.clear()
    monkeypatch.setattr(admission._canvas, "conversations", lambda limit=10: [])
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(admission._settings, "get", lambda key, project=None: {
        "rooms.max_running": 1, "rooms.count_reviewers": True}[key])
    assert admission.may_start(["kontrl"], "task-one")[0] is True
    # a second process (a fresh interpreter, no memory of the first) reads the same file
    code = ("import json,sys,time; rows=json.load(open(sys.argv[1])); "
            "print(len([g for g in rows if g['until']>time.time() and g['task']=='task-one']))")
    out = subprocess.run([sys.executable, "-c", code, str(tmp_path / "grants.json")], capture_output=True, text=True)
    assert out.stdout.strip() == "1"
    assert admission.may_start(["kontrl"], "task-two")[0] is False        # the one lane is granted to task-one


@linux
def test_four_processes_asking_for_the_last_lane_get_one_between_them(tmp_path):
    """Four real processes call may_start for the one free lane: the check and the grant are one step in the file."""
    grants = tmp_path / "grants.json"
    code = (
        "import os, sys, time\n"
        "sys.path.insert(0, %r)\n"
        "import rigcore.admission as a\n"
        "a._canvas.conversations = lambda limit=10: []\n"
        "a._records.project_policy_all = lambda: {}\n"
        "a._records.recall_goal = lambda cid: {}\n"
        "a._settings.get = lambda key, project=None: {'rooms.max_running': 1, 'rooms.count_reviewers': True}[key]\n"
        "while not os.path.exists(sys.argv[2]):\n"
        "    time.sleep(0.001)\n"
        "print('1' if a.may_start(['kontrl'], 'task-' + sys.argv[3])[0] else '0')\n"
        % os.path.join(ROOT, "devtools-stacks", "rig-core"))
    go = tmp_path / "go"
    env = dict(os.environ, RIG_ADMISSION_GRANTS=str(grants), STATE_PATH=str(tmp_path / "state.json"))
    procs = [subprocess.Popen([sys.executable, "-c", code, str(grants), str(go), str(n)], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, env=env) for n in range(4)]
    go.write_text("1")
    results = [p.communicate() for p in procs]
    got = sorted(out.strip() for out, _err in results)
    assert got == ["0", "0", "0", "1"], results


# ------------------------------------------------------------------------------------------ host side

FAKE_DOCKER = """#!/bin/sh
d="$FAKE_DIR"
case "$1" in
  inspect) echo "true t1"; exit 0 ;;
  exec) echo "$*" >> "$d/exec"; cat "$d/rooms"; exit 0 ;;
esac
"""
FAKE_SYSTEMCTL = """#!/bin/sh
d="$FAKE_DIR"
echo "$*" >> "$d/log"
case "$1" in
  list-units) cat "$d/jobs" ;;
  is-active) if [ "$2" = goal-watch.timer ]; then echo active; else echo inactive; fi ;;
esac
exit 0
"""


# A systemctl whose jobs end: each `list-units` shows the running jobs, then one of them ends. `start` adds a job and
# records the most room jobs (not `pass`) ever running at once in `peak`.
FAKE_SYSTEMCTL_ENDING = """#!/bin/sh
d="$FAKE_DIR"
echo "$*" >> "$d/log"
case "$1" in
  list-units) cat "$d/jobs"; sed -i 1d "$d/jobs" ;;
  start)
    echo "$3 loaded active running goal-watch room" >> "$d/jobs"
    n=$(grep -v '@pass.service' "$d/jobs" | wc -l)
    [ "$n" -gt "$(cat "$d/peak" 2>/dev/null || echo 0)" ] && echo "$n" > "$d/peak" ;;
esac
exit 0
"""


def _fakes(tmp_path, rooms, jobs="", ending=False):
    b, d = tmp_path / "bin", tmp_path / "fake"
    b.mkdir()
    d.mkdir()
    for name, body in (("docker", FAKE_DOCKER), ("systemctl", FAKE_SYSTEMCTL_ENDING if ending else FAKE_SYSTEMCTL)):
        (b / name).write_text(body)
        (b / name).chmod((b / name).stat().st_mode | stat.S_IXUSR)
    (d / "rooms").write_text("".join(r + "\n" for r in rooms))
    (d / "jobs").write_text(jobs)
    (d / "log").write_text("")
    return d


def _host(script, args, tmp_path, **extra):
    env = dict(os.environ, PATH="%s:%s" % (tmp_path / "bin", os.environ["PATH"]), FAKE_DIR=str(tmp_path / "fake"),
               GOAL_WATCH_START_WAIT="0", GOAL_WATCH_QUIESCE_POLL="0", GOAL_WATCH_QUIESCE_STATE=str(tmp_path / "state"),
               GOAL_WATCH_SERVED=str(tmp_path / "served.json"), GOAL_WATCH_FILL_MAX="0", GOAL_WATCH_FILL_POLL="0")
    env.update(extra)
    return subprocess.run([sys.executable, os.path.join(HOST, script), *args], capture_output=True, text=True, env=env)


def _started(d):
    return [ln.split()[-1] for ln in (d / "log").read_text().splitlines() if ln.startswith("start --no-block")]


@linux
def test_the_pass_starts_one_job_per_room_up_to_the_job_limit(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1", "r2", "r3", "r4", "r5"])
    r = _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="3")
    assert r.returncode == 0, r.stderr
    assert _started(d) == ["goal-watch-job@%s.service" % n for n in ("pass", "r1", "r2", "r3")]   # the pass, then 3 rooms
    assert "--list" in (d / "exec").read_text()


@linux
def test_a_room_with_a_job_running_is_not_started_again_and_the_longest_waiting_goes_first(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1", "r2", "r3"],
               jobs="goal-watch-job@r1.service loaded active running goal-watch room\n")
    (tmp_path / "served.json").write_text(json.dumps({"pass": 300, "r2": 200, "r3": 100}))
    assert _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="2").returncode == 0
    # r1 is running (one of the two places); the one free place goes to the longest-unserved: r3 (100), not r2 (200)
    assert _started(d) == ["goal-watch-job@pass.service", "goal-watch-job@r3.service"]


@linux
def test_a_freed_place_goes_to_the_next_room_until_every_room_is_started(tmp_path):
    """D1: 12 rooms, 2 places, two jobs already running that end one per poll: one tick starts every room."""
    rooms = ["r%d" % n for n in range(1, 13)]
    d = _fakes(tmp_path, ["pass"] + rooms, ending=True,
               jobs="goal-watch-job@x1.service loaded active running a\ngoal-watch-job@x2.service loaded active running a\n")
    r = _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="2", GOAL_WATCH_FILL_MAX="60")
    assert r.returncode == 0, r.stderr
    started = _started(d)
    assert started[0] == "goal-watch-job@pass.service"
    assert sorted(started[1:]) == sorted("goal-watch-job@%s.service" % n for n in rooms)       # every room, once
    assert int((d / "peak").read_text()) <= 2                                                 # never above the limit
    assert "0 rooms not reached" in r.stdout


@linux
def test_a_tick_stops_handing_out_places_after_its_time(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1", "r2", "r3"],
               jobs="goal-watch-job@x1.service loaded active running a\n")
    r = _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="1", GOAL_WATCH_FILL_MAX="0")
    assert r.returncode == 0 and _started(d) == ["goal-watch-job@pass.service"]
    assert "3 rooms not reached" in r.stdout            # the next tick goes on from the longest-waiting


@linux
def test_the_pass_entry_starts_every_tick_even_when_every_room_place_is_taken(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1"],
               jobs="goal-watch-job@r8.service loaded active running a\ngoal-watch-job@r9.service loaded active running a\n")
    assert _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="2").returncode == 0
    assert _started(d) == ["goal-watch-job@pass.service"]


@linux
def test_when_every_place_and_the_pass_are_busy_the_tick_does_not_even_list_the_rooms(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1"],
               jobs="goal-watch-job@pass.service loaded active running a\ngoal-watch-job@r9.service loaded active running a\n")
    r = _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="1")
    assert r.returncode == 0 and not (d / "exec").exists() and _started(d) == []


@linux
def test_an_install_holding_goal_watch_stops_the_hand_out(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1", "r2"])
    (tmp_path / "state").write_text("1\n")                # what goal-watch-quiesce pause leaves while it holds
    r = _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="2")
    assert r.returncode == 0 and _started(d) == [] and "install holds" in r.stdout


@linux
def test_a_woken_room_is_started_before_the_longest_waiting_one_and_within_the_limit(tmp_path):
    """R1: the wake marked r3 due (`--list` prints `r3 due`); it goes first in the refill, still as one of JOBS places."""
    d = _fakes(tmp_path, ["pass", "r1", "r2", "r3 due", "r4"])
    (tmp_path / "served.json").write_text(json.dumps({"r1": 100, "r2": 200, "r3": 900, "r4": 300}))
    r = _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="2")
    assert r.returncode == 0, r.stderr
    assert _started(d) == ["goal-watch-job@pass.service", "goal-watch-job@r3.service", "goal-watch-job@r1.service"]


@linux
def test_a_woken_room_still_waits_for_a_free_place(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1 due"],
               jobs="goal-watch-job@r8.service loaded active running a\n")
    assert _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="1").returncode == 0
    assert _started(d) == ["goal-watch-job@pass.service"]         # no extra process beyond the limit


@linux
def test_a_job_runs_one_room_in_the_container(tmp_path):
    d = _fakes(tmp_path, [])
    assert _host("goal-watch-run", ["--room", "r1"], tmp_path).returncode == 0
    assert "GOAL_WATCH_ONLY=r1" in (d / "exec").read_text()


@linux
def test_quiesce_waits_for_room_jobs_but_only_for_the_bound(tmp_path):
    d = _fakes(tmp_path, [], jobs="goal-watch-job@r1.service loaded active running goal-watch room\n")
    r = _host("goal-watch-quiesce", ["run", "--", "true"], tmp_path, GOAL_WATCH_QUIESCE_JOBS_WAIT="0")
    assert r.returncode == 0
    assert "room jobs still running" in r.stderr and "rooms: r1" in r.stderr         # named by room
    assert "list-units" in (d / "log").read_text()


@linux
def test_quiesce_goes_straight_on_when_no_job_runs(tmp_path):
    _fakes(tmp_path, [])
    r = _host("goal-watch-quiesce", ["run", "--", "true"], tmp_path)
    assert r.returncode == 0 and "room jobs" not in r.stderr


def test_the_job_unit_runs_through_the_wrapper():
    with open(os.path.join(ROOT, "devtools-stacks", "systemd", "goal-watch-job@.service"), encoding="utf-8") as fh:
        text = fh.read()
    assert "ExecStart=/usr/local/bin/goal-watch-run --room %i" in text and "Type=oneshot" in text


def test_the_job_unit_has_the_failure_hook_like_the_pass_unit():
    """D5: the hook goes to goal-watch.service and to the job template as well. Both installs are data-driven now (every unit
    the repo ships): oh-provision asks the mirror, rig-ship reads its own tables (rig-host-2026-10-03)."""
    with open(os.path.join(HOST, "oh-provision"), encoding="utf-8") as fh:
        text = fh.read()
    assert '[ -f "$MIRROR/systemd/$n" ]' in text and "*@*) continue" not in text
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("rig_ship_for_goal_watch", os.path.join(ROOT, "rig", "rig-ship"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    ship = importlib.util.module_from_spec(spec)
    loader.exec_module(ship)
    live = {t.live for t in ship.resolve(ship.ONFAILURE_SHARED).targets if t.host == "109"}
    assert "/etc/systemd/system/goal-watch-job@.service.d/10-rig-onfailure.conf" in live
    with open(os.path.join(ROOT, "devtools-stacks", "systemd", "rig-dropins", "rig-onfailure.conf"), encoding="utf-8") as fh:
        assert "OnFailure=rig-notify@%n.service" in fh.read()


@linux
def test_a_room_served_a_moment_ago_waits_unless_it_was_woken(tmp_path):
    """The tick is every few seconds (no 240 s fill): a room started less than MIN_GAP ago is not started again."""
    d = _fakes(tmp_path, ["pass", "r1", "r2", "r3"])
    now = time.time()
    (tmp_path / "served.json").write_text(json.dumps({"pass": now - 5, "r1": now - 5, "r2": now - 5, "r3": now - 500}))
    assert _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="4").returncode == 0
    assert _started(d) == ["goal-watch-job@r3.service"]                  # pass, r1 and r2 were served seconds ago


def test_the_timer_refills_places_within_half_a_minute():
    with open(os.path.join(ROOT, "devtools-stacks", "systemd", "goal-watch.timer"), encoding="utf-8") as fh:
        text = fh.read()
    live = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    assert "OnUnitInactiveSec=5s" in live and not any(ln.startswith("OnUnitActiveSec") and "5min" in ln for ln in live)


# ------------------------------------------------------------------ R2: a leftover quiesce state file

def _fake_notify(tmp_path, body):
    (tmp_path / "bin" / "rig-notify").write_text("#!/bin/sh\n" + body + "\n")
    (tmp_path / "bin" / "rig-notify").chmod(0o755)


@linux
def test_a_stale_quiesce_state_file_is_ignored_with_one_notice(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1"])
    state = tmp_path / "state"
    state.write_text("1\n")
    old = time.time() - (900 + 90 + 900 + 60)                    # older than WAIT + JOBS_WAIT + 15 min
    os.utime(state, (old, old))
    _fake_notify(tmp_path, 'echo "$*" >> "$FAKE_DIR/notify"')
    r = _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="2")
    assert r.returncode == 0, r.stderr
    assert _started(d) == ["goal-watch-job@pass.service", "goal-watch-job@r1.service"]       # it ran
    assert len((d / "notify").read_text().splitlines()) == 1
    _host("goal-watch-run", [], tmp_path, GOAL_WATCH_JOBS="2")                               # the next tick: no second notice
    assert len((d / "notify").read_text().splitlines()) == 1


@linux
def test_a_fresh_quiesce_state_file_still_holds(tmp_path):
    d = _fakes(tmp_path, ["pass", "r1"])
    (tmp_path / "state").write_text("1\n")
    _fake_notify(tmp_path, 'echo x >> "$FAKE_DIR/notify"')
    r = _host("goal-watch-run", [], tmp_path)
    assert _started(d) == [] and "install holds" in r.stdout and not (d / "notify").exists()


# ------------------------------------------------------------------ R3: the command is bounded inside the container

@linux
def test_a_job_command_runs_under_timeout_inside_the_container_below_the_unit_timeout(tmp_path):
    d = _fakes(tmp_path, [])
    assert _host("goal-watch-run", ["--room", "r1"], tmp_path).returncode == 0
    assert "studio-bridge timeout -k 30 10500 python3" in (d / "exec").read_text()
    with open(os.path.join(ROOT, "devtools-stacks", "systemd", "goal-watch-job@.service"), encoding="utf-8") as fh:
        assert "TimeoutStartSec=3h" in fh.read()                  # 10800 s > 10500 s


# ------------------------------------------------------------------ R5: a read-only admission question takes no lock

def test_a_read_only_question_takes_no_grants_lock_and_reads_the_canvas_before_it(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as admission
    monkeypatch.setenv("RIG_ADMISSION_GRANTS", str(tmp_path / "grants.json"))
    admission._GRANTS.clear()
    order = []
    monkeypatch.setattr(admission._canvas, "conversations", lambda limit=10: order.append("canvas") or [])
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(admission._settings, "get", lambda key, project=None: {
        "rooms.max_running": 1, "rooms.count_reviewers": True}[key])

    class Spy:
        def __enter__(self):
            order.append("lock")

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(type(admission._GRANTS), "lock", lambda self: Spy())
    assert admission.may_start(["kontrl"], "t1", grant=False)[0] is True
    assert order == ["canvas"]                                    # no lock for a read-only question
    order.clear()
    assert admission.may_start(["kontrl"], "t2")[0] is True
    assert order == ["canvas", "lock"]                            # the canvas is read before the lock is taken
