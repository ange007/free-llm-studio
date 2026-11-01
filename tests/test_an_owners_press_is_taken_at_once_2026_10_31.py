"""An owner's press is taken at once and decisions of different projects run side by side (owner report 2026-10-31).

Measured on CT 109, 2026-10-31: four merges pressed at 20:30 landed 20:34, 20:38, 20:43 and later - `decisions_loop` carried the mailbox
out one file at a time, so a press waited behind every merge before it (3.5-5 min each). `rigcore.presses` serves it instead: a lane per
file, a room's files one at a time, a project's decisions in press order, different projects in parallel (`LANES`), the notes on a lane
of their own; the claim is the card's "taken" (`panel.decisions`). Tier 1, no network.
"""
import inspect
import os
import threading
import time

import pytest

import conftest  # noqa: F401
import rigcore.common.mailbox as mailbox
import rigcore.common.treelease as treelease
import rigcore.panel.decisions as decisions
from rigcore import decide, loop, presses

PROJECTS = {"c1": ["shop"], "c2": ["shop"], "c3": ["blog"], "c4": ["blog"], "c5": ["shop"]}


class Recorder:
    """A `take` that claims the file like `take_reviews`, says it started, and runs until the test releases it."""

    def __init__(self, folder, put_back=()):
        self.folder, self.put_back = folder, set(put_back)
        self.lock = threading.Lock()
        self.started, self.ended, self.go = [], [], {}

    def _gate(self, name):
        with self.lock:
            return self.go.setdefault(name, threading.Event())

    def take(self, name):
        mailbox.take(self.folder, name)
        with self.lock:
            self.started.append(name)
        self._gate(name).wait(10)
        with self.lock:
            self.ended.append(name)
        if name in self.put_back:
            mailbox.put_back(self.folder, name)
        else:
            mailbox.finish(self.folder, name)

    def release(self, name):
        self._gate(name).set()


def _post(folder, cid, ago, suffix=".decision.json"):
    name = cid + suffix
    if suffix == ".json":
        mailbox.post_note(folder, cid, {"cid": cid, "comments": [], "note": "n"})
    else:
        mailbox.post(folder, name, {"cid": cid, "id": cid, "action": "merge"})
    at = time.time() - ago
    os.utime(os.path.join(folder, name), (at, at))
    return name


def _lanes(folder, rec, **kw):
    kw.setdefault("lane_free", lambda cids: False)        # no canvas in a tier-1 test: the lane-free signal is off unless a test turns it on
    return presses.Lanes(folder, take=rec.take, keys=lambda n: presses.keys_of(n, goal_of=lambda cid: {"projects": PROJECTS.get(cid, [])}), **kw)


def _until(cond, timeout=5.0):
    deadline = time.time() + timeout
    while not cond():
        assert time.time() < deadline, "timed out"
        time.sleep(0.01)


def test_four_decisions_on_two_projects_both_projects_start_before_either_finishes_and_one_projects_run_in_press_order(tmp_path):
    folder = str(tmp_path)
    # press order c2, c1 (shop) then c3, c4 (blog); name order would be c1 first - the lane goes by the press
    for cid, ago in (("c2", 40), ("c1", 30), ("c3", 20), ("c4", 10)):
        _post(folder, cid, ago)
    rec = Recorder(folder)
    lanes = _lanes(folder, rec, lanes=2)
    assert lanes.pump() == ["c2.decision.json", "c3.decision.json"]
    _until(lambda: len(rec.started) == 2)
    assert sorted(rec.started) == ["c2.decision.json", "c3.decision.json"] and rec.ended == [], "both projects run before either finishes"
    assert lanes.pump() == [], "the second of each project waits for the first"
    rec.release("c2.decision.json")
    _until(lambda: "c2.decision.json" not in lanes.busy)
    assert lanes.pump() == ["c1.decision.json"], "shop's next one starts as soon as its first ends; blog's is still running"
    rec.release("c3.decision.json")
    _until(lambda: "c3.decision.json" not in lanes.busy)
    assert lanes.pump() == ["c4.decision.json"]
    rec.release("c1.decision.json")
    rec.release("c4.decision.json")
    _until(lambda: not lanes.busy)
    assert rec.started.index("c2.decision.json") < rec.started.index("c1.decision.json")
    assert rec.ended.index("c2.decision.json") < rec.started.index("c1.decision.json"), "one project's decisions never overlap"
    assert rec.started.index("c3.decision.json") < rec.started.index("c4.decision.json")
    assert sorted(os.listdir(folder)) == [], "every file settled, no lock file left"


def test_the_worker_wakes_when_a_lane_ends_not_on_the_next_scan(tmp_path, monkeypatch):
    monkeypatch.setattr(presses, "SCAN_S", 30)
    folder = str(tmp_path)
    _post(folder, "c2", 40)
    _post(folder, "c1", 30)
    rec = Recorder(folder)
    lanes = _lanes(folder, rec, lanes=2)
    worker = threading.Thread(target=lanes.serve, kwargs={"rounds": 2}, daemon=True)
    worker.start()
    _until(lambda: rec.started == ["c2.decision.json"])
    ended = time.time()
    rec.release("c2.decision.json")
    _until(lambda: "c1.decision.json" in rec.started, timeout=3)
    assert time.time() - ended < 3, "the next press of the project starts when the lane ends, not 30 s later"
    rec.release("c1.decision.json")
    worker.join(5)
    assert not worker.is_alive()


def test_a_file_being_carried_out_is_taken_once_shows_taken_and_a_scan_never_puts_it_back(tmp_path):
    folder = str(tmp_path)
    name = _post(folder, "c1", 5)
    assert decisions.pending(folder, "c1")["taken"] is False, "posted: the card says received, not taken"
    rec = Recorder(folder)
    lanes = _lanes(folder, rec)
    lanes.pump()
    _until(lambda: rec.started == [name])
    assert decisions.pending(folder, "c1")["taken"] is True and list(decisions.pending_all(folder)) == ["c1"]
    assert mailbox.waiting(folder) == [] and lanes.pump() == [], "a claimed file is never listed, never put back by a scan, never taken twice"
    _post(folder, "c1", 0)                                             # the owner presses again while the first runs
    assert lanes.pump() == [] and decisions.pending(folder, "c1")["taken"] is True, "the room's next press waits; the card shows the one taken"
    rec.release(name)
    _until(lambda: not lanes.busy)
    assert lanes.pump() == [name], "the second press is due at once, not after the retry wait"
    rec.release(name)
    _until(lambda: not lanes.busy)
    assert rec.started == [name, name]


def test_a_press_and_a_note_of_one_room_never_run_at_once_and_a_press_never_queues_behind_a_note(tmp_path):
    folder = str(tmp_path)
    note = _post(folder, "c1", 50, suffix=".json")
    press = _post(folder, "c1", 40)
    other = _post(folder, "c3", 30)
    rec = Recorder(folder)
    lanes = _lanes(folder, rec, lanes=2)
    assert lanes.pump() == [press, other], "presses first; the note waits for its room"
    _until(lambda: len(rec.started) == 2)
    rec.release(press)
    _until(lambda: press not in lanes.busy)
    assert lanes.pump() == [note]
    _post(folder, "c6", 0)
    assert lanes.pump() == ["c6.decision.json"], "a running note does not take a press's lane"
    for name in (note, other, "c6.decision.json"):
        rec.release(name)
    _until(lambda: not lanes.busy)


def test_a_note_put_back_waits_the_retry_unless_something_new_is_posted(tmp_path):
    folder = str(tmp_path)
    now = [1000.0]
    note = _post(folder, "c5", 5, suffix=".json")
    rec = Recorder(folder, put_back=[note])
    lanes = _lanes(folder, rec, clock=lambda: now[0])
    rec.release(note)
    assert lanes.pump() == [note]
    _until(lambda: not lanes.busy)
    assert os.path.exists(os.path.join(folder, note)) and lanes.pump() == [], "put back: not asked again at once"
    now[0] += presses.RETRY_S + 1
    assert lanes.pump() == [], "a note waits for a lane longer than a press does (2026-11-01: re-taken every 20 s for 40 min)"
    now[0] += presses.NOTE_RETRY_S
    assert lanes.pump() == [note], "asked again after the retry wait"
    _until(lambda: not lanes.busy)
    os.utime(os.path.join(folder, note), (time.time() + 5, time.time() + 5))  # the panel merged a new note into it
    assert lanes.pump() == [note], "something new: at once"
    _until(lambda: not lanes.busy)


@pytest.fixture()
def tree(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    (root / "shop" / ".git").mkdir(parents=True)
    monkeypatch.setenv("PROJECTS_ROOT", str(root))
    monkeypatch.setattr(treelease._source, "registry", lambda store=None: {"units": {}, "projects": {}})
    return root


def test_a_decision_lane_holds_the_projects_tree_lease_so_the_automatic_merge_waits_for_it(tree, tmp_path, monkeypatch):
    """The real `take_reviews` in a lane's own thread: the merge leases the tree (`merge.finish.git_finish_branch`) and the automatic merge,
    another thread, sees it busy (`decide._automerge_run_due` skips) and, as a writer, waits until the lane is done."""
    folder = str(tmp_path / "reviews")
    os.makedirs(folder)
    monkeypatch.setattr(decide._config, "REVIEW_DIR", folder)
    monkeypatch.setattr(decide._records, "recall_goal", lambda cid: {"projects": ["shop"], "branch": "task/x"})
    inside, release, acted = threading.Event(), threading.Event(), []

    def card_act(cid, action, source="panel", payload=None, message_id=None):
        with treelease.held(str(tree / "shop")):                       # what git_finish_branch takes for the whole merge
            acted.append((cid, action, source))
            inside.set()
            release.wait(10)
        return "merged", "ok"

    monkeypatch.setattr(decide, "card_act", card_act)
    name = _post(folder, "c1", 1)
    lanes = presses.Lanes(folder, keys=lambda n: presses.keys_of(n, goal_of=lambda cid: {"projects": ["shop"]}))
    assert lanes.pump() == [name]
    assert inside.wait(5) and acted == [("c1", "merge", "panel")]
    assert treelease.busy(str(tree / "shop")), "the automatic merge's check sees the tree leased"
    got = []

    def automatic_merge():
        with treelease.held(str(tree / "shop"), wait=10):
            got.append(True)

    auto = threading.Thread(target=automatic_merge)
    auto.start()
    auto.join(0.5)
    assert auto.is_alive() and not got, "the automatic merge's own write waits for the lane"
    release.set()
    auto.join(10)
    assert got == [True]
    _until(lambda: not lanes.busy)
    assert not os.path.exists(os.path.join(folder, name)) and not os.path.exists(os.path.join(folder, name + mailbox.CLAIMED))


def test_the_loop_no_longer_takes_decisions_and_starts_the_worker():
    source = inspect.getsource(loop)
    assert "take_reviews" not in source and not hasattr(loop, "decisions_loop"), "the mailbox has one consumer, the worker"
    assert "_presses.serve_forever" in inspect.getsource(loop.start_work_loops)
