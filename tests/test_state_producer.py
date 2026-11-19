"""The unit that builds the snapshot (design 2026-10-22 step 3): one build published, the build number and the findings carried from build to build, the
watchdog pinged after each build and not after a failed one, a poke starting a build early but not too early, the rigcore release moving ending the unit, the
shadow against the pages, and the dry act and close plans. Tier 1: a real directory tree and git repository (`test_state_inputs`), a stub canvas, a fake clock."""
import json
import os

import conftest  # noqa: F401  - puts this checkout's rigcore on the path
import rigcore.state.act as act
import rigcore.state.inputs as inputs_module
import rigcore.state.model as model
import rigcore.state.producer as producer
import rigcore.state.publish as publish
import rigcore.state.shadow as shadow
import state_world as w
from test_state_inputs import CID, NOW, OPEN, PROJECT, Canvas, env_for, items

KEY = "%s/%s" % (PROJECT, OPEN)


class Clock:
    """A clock that only moves when the producer sleeps, so a test counts the seconds a wait takes."""
    def __init__(self, start=NOW):
        self.now, self.slept = start, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def folder_of(tmp_path):
    return str(tmp_path / "rig-state")


def test_a_build_is_published_with_its_number_its_rules_and_what_it_cost(tmp_path):
    env, folder, memory = env_for(tmp_path, Canvas(items())), folder_of(tmp_path), {"rules": producer.rules_sha()}
    first = producer.build_once(env, folder, memory)
    assert first["build"] == 1 and first["rules"] == memory["rules"] and first["built_ms"] >= 0 and first["inputs_ok"] and KEY in first["tasks"]
    assert publish.load_snapshot(folder)["build"] == 1 and json.load(open(os.path.join(folder, "state.json")))["tasks"].keys() == first["tasks"].keys()
    second = producer.build_once(env, folder, memory)
    assert second["build"] == 2 and publish.load_snapshot(folder)["build"] == 2
    assert second["tasks"][KEY]["since"] == first["tasks"][KEY]["since"]                  # carried from the previous snapshot


def test_a_finding_is_tracked_across_builds_and_counts_from_the_second(tmp_path):
    env, folder, memory = env_for(tmp_path, Canvas(items())), folder_of(tmp_path), {"rules": "x"}
    env.canvas_get = Canvas([], broken=True)                                              # no canvas: input_stale from the first build
    one = producer.build_once(env, folder, memory)
    two = producer.build_once(env, folder, memory)
    stale = lambda snap: [v for v in snap["violations"] if v["code"] == "input_stale" and v["key"] == "canvas"][0]
    assert (stale(one)["first_build"], stale(one)["builds"]) == (1, 1) and (stale(two)["first_build"], stale(two)["builds"]) == (1, 2)


def test_the_snapshot_is_never_half_written_and_a_wait_returns_when_the_build_is_there(tmp_path):
    folder, clock = folder_of(tmp_path), Clock()
    assert publish.load_snapshot(folder) is None
    assert publish.wait_for_build(folder, 1, timeout=2, sleep=clock.sleep, clock=clock) is None and sum(clock.slept) >= 2        # nothing published: the wait ends
    publish.publish_snapshot({"tasks": {}, "rooms": {}, "build": 4}, folder)
    clock = Clock()
    assert publish.wait_for_build(folder, 4, timeout=5, sleep=clock.sleep, clock=clock)["build"] == 4 and clock.slept == []
    got = publish.wait_for_build(folder, 9, timeout=1, sleep=clock.sleep, clock=clock)
    assert got["build"] == 4                                                              # a wait that times out answers with what there is


def test_the_unit_pings_after_each_build_waits_the_interval_and_a_poke_shortens_it(tmp_path):
    env, folder, clock, sent = env_for(tmp_path, Canvas(items())), folder_of(tmp_path), Clock(), []
    producer.run_producer(env, folder, interval=20, gap=5, limit=2, clock=clock, sleep=clock.sleep, notify=lambda text: sent.append(text.split("\n")[0]), say=lambda t: None,
                          pages=lambda: {"inbox": {}, "tasks": {}})
    assert sent == ["READY=1", "WATCHDOG=1", "WATCHDOG=1"] and 19 < sum(clock.slept) <= 21 and publish.load_snapshot(folder)["build"] == 2
    clock, sent = Clock(), []

    def poked_sleep(seconds):                                                             # somebody pokes 1 s into the wait: the next build is not before 5 s
        clock.sleep(seconds)
        if len(clock.slept) == 1:
            publish.poke_producer(folder)
            os.utime(os.path.join(folder, "poke"), (clock.now, clock.now))
    producer.run_producer(env, folder, interval=20, gap=5, limit=2, clock=clock, sleep=poked_sleep, notify=lambda text: sent.append(text), say=lambda t: None,
                          pages=lambda: {"inbox": {}, "tasks": {}})
    assert sum(clock.slept) < 10 and len(sent) == 3


def test_a_failed_build_says_so_once_keeps_the_last_file_and_sends_no_ping(tmp_path, monkeypatch):
    env, folder, clock, sent, said = env_for(tmp_path, Canvas(items())), folder_of(tmp_path), Clock(), [], []
    producer.build_once(env, folder, {})
    env.root = str(tmp_path / "no-such-root")
    env.snap = str(tmp_path / "no-such-snap")                                             # the goal-record folder is gone: gather says so, the build still runs
    producer.run_producer(env, folder, interval=1, gap=1, limit=1, clock=clock, sleep=clock.sleep, notify=lambda text: sent.append(text), say=said.append,
                          pages=lambda: {"inbox": {}, "tasks": {}})
    assert publish.load_snapshot(folder)["build"] >= 1 and sent[0] == "READY=1"
    monkeypatch.setattr(model, "build_state", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    clock, sent, said = Clock(), [], []
    producer.run_producer(env, folder, interval=1, gap=1, limit=3, clock=clock, sleep=clock.sleep, notify=lambda text: sent.append(text), say=said.append,
                          pages=lambda: {"inbox": {}, "tasks": {}})
    assert sent == ["READY=1"] and len(said) == 1 and "the build failed (RuntimeError: boom)" in said[0] and publish.load_snapshot(folder) is not None


def test_a_new_rigcore_release_ends_the_unit_so_systemd_starts_it_on_the_new_code(tmp_path, monkeypatch):
    env, folder, clock, said = env_for(tmp_path, Canvas(items())), folder_of(tmp_path), Clock(), []
    releases = iter(["/releases/a", "/releases/b", "/releases/b"])
    monkeypatch.setattr(producer, "release_of", lambda: next(releases))
    assert producer.run_producer(env, folder, interval=20, limit=5, clock=clock, sleep=clock.sleep, notify=lambda t: None, say=said.append,
                                 pages=lambda: {"inbox": {}, "tasks": {}}) == 0
    assert publish.load_snapshot(folder)["build"] == 1 and any("moved to a new release" in line for line in said)


def test_systemd_is_told_through_its_socket_and_only_when_there_is_one():
    import shutil
    import socket
    import tempfile
    assert producer.tell_systemd("READY=1", {}) is False
    # A short directory, not tmp_path: a socket path is capped at 108 bytes, and tmp_path grows with the slot's name.
    folder = tempfile.mkdtemp(prefix="sd", dir="/tmp")
    path = os.path.join(folder, "notify.sock")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    server.bind(path)
    try:
        assert producer.tell_systemd("WATCHDOG=1", {"NOTIFY_SOCKET": path}) is True and server.recv(64) == b"WATCHDOG=1"
    finally:
        server.close()
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------------- the shadow


def pages_for(inbox_lines=(), inbox_cards=(), dash=None):
    return {"inbox": {"cards": list(inbox_cards), "rig": list(inbox_lines), "stopped": []}, "tasks": dash or {}}


def line(state="working", code="room", room="", project=PROJECT, task=OPEN, actor="rig"):
    return {"project": project, "task": task, "state": state, "next_actor": actor, "reason": {"code": code, "vars": {}}, "room": room}


def snapshot_of(tmp_path, canvas_items=None):
    env, folder = env_for(tmp_path, Canvas(items() if canvas_items is None else canvas_items)), folder_of(tmp_path)
    return producer.build_once(env, folder, {"rules": "x"}), folder


def test_the_shadow_names_every_task_on_which_the_pages_answer_otherwise_once(tmp_path):
    snapshot, folder = snapshot_of(tmp_path)
    task = snapshot["tasks"][KEY]
    same = pages_for([line(task["state"], task["reason"]["code"], task["holder"], actor=task["next_actor"])], dash={PROJECT: {"open": [{"id": OPEN, "room": {"room_id": task["holder"]}}]}})
    assert shadow.diff_answers(snapshot, shadow.page_answers(same)) == []
    other = pages_for([line("queued", "queued", "")], dash={PROJECT: {"open": [{"id": OPEN, "room": {"room_id": "ffffffff-0000"}}]}})
    diffs = shadow.diff_answers(snapshot, shadow.page_answers(other))
    assert [d["key"] for d in diffs] == [KEY] and set(diffs[0]["what"]) >= {"dash_room"} and diffs[0]["old"]["state"] == "queued"
    said, last = [], {}
    assert shadow.log_new_differences(folder, diffs, last, snapshot["at"], 1, said.append) == 1
    shadow.log_new_differences(folder, diffs, last, snapshot["at"], 2, said.append)
    assert len(said) == 1 and "differs" in said[0]                                          # told when it appears, not at every pass
    rows = [json.loads(row) for row in open(os.path.join(folder, "shadow.jsonl"))]
    assert len(rows) == 1 and rows[0]["key"] == KEY and rows[0]["build"] == 1
    assert [d["key"] for d in shadow.diff_answers(snapshot, {})] == [KEY]                    # a task no page lists is a difference too


def test_the_shadow_pass_reads_the_pages_and_says_how_many_differ(tmp_path):
    snapshot, folder = snapshot_of(tmp_path)
    said, memory = [], {}
    assert producer.shadow_pass(folder, snapshot, memory, lambda: pages_for(), said.append) == 1
    assert any(text.startswith("shadow: 1 of 1 open tasks differ") for text in said)
    said.clear()
    producer.shadow_pass(folder, snapshot, memory, lambda: pages_for(), said.append)
    assert said == []


# ------------------------------------------------------------------------------------------------- the dry acts and closes


def test_the_acts_a_snapshot_asks_for_are_planned_and_never_run(tmp_path):
    snapshot = {"tasks": {KEY: {"holder": w.uid(1), "holder_rule": "a", "task": OPEN, "outranked_newer": False, "reason": {"code": "merged"}, "card": None}}, "rooms": {}}
    assert act.plan_acts(snapshot, {}, {}) == [{"kind": "close_task_file", "key": KEY, "cid": w.uid(1)}]
    assert act.plan_acts(snapshot, {}, {"%s:%s" % (w.uid(1), OPEN): 1}) == []                  # once per (room, task): the ledger
    before = {"tasks": {KEY: {"holder": w.uid(2), "card": {"room": w.uid(2)}}}}
    moved = {"tasks": {KEY: {"holder": w.uid(1), "holder_rule": "d", "task": OPEN, "outranked_newer": False, "reason": {"code": "queued"}, "card": None}}, "rooms": {}}
    assert act.plan_acts(moved, before, {}) == [{"kind": "resolve_card", "key": KEY, "cid": w.uid(2), "why": "superseded", "new_holder": w.uid(1)}]
    waiting = {"tasks": {KEY: {"holder": w.uid(1), "holder_rule": "d", "task": OPEN, "outranked_newer": True, "reason": {"code": "regate_on_base"}, "card": None}}, "rooms": {}}
    assert act.plan_acts(waiting, {}, {}) == [{"kind": "regate", "key": KEY, "cid": w.uid(1)}]
    closing = {"rooms": {w.uid(3): {"close": {"rule": "orphan", "due_at": NOW - 5, "blocked": []}}, w.uid(4): {"close": {"rule": "orphan", "due_at": NOW - 5, "blocked": ["open_card"]}},
                         w.uid(5): {"close": None}}}
    assert act.plan_closes(closing, NOW) == [{"kind": "close_room", "key": w.uid(3), "rule": "orphan", "due_at": NOW - 5}]


def test_a_plan_is_said_when_it_first_appears_and_only_after_a_build_whose_inputs_were_all_read(tmp_path):
    snapshot, folder = snapshot_of(tmp_path)
    snapshot["tasks"][KEY].update(holder_rule="a", holder=CID)
    said, memory = [], {}
    assert producer.log_dry_acts(folder, dict(snapshot, build=1), {}, memory, said.append)[0]["kind"] == "close_task_file"
    assert producer.log_dry_acts(folder, dict(snapshot, build=2), {}, memory, said.append) == []          # already said
    assert said[0] == "dry: would close_task_file %s" % KEY
    assert producer.log_dry_acts(folder, dict(snapshot, inputs_ok=False), {}, {}, said.append) == []
    assert not os.path.exists(os.path.join(folder, "acted.json"))                                       # nothing wrote the ledger

def test_a_build_that_is_slow_but_moving_keeps_the_watchdog_alive(tmp_path, monkeypatch):
    """rig-state was killed by its 90 s watchdog (06:30 on 11-18 and 11-19, 19:44 on 11-19) in a pass that was only slow: the ping came after the whole build.
    Each source, room and project that ends is a sign of life (a ping when the last is 45 s old); a fast build still sends only its one."""
    env, folder, clock, sent = env_for(tmp_path, Canvas(items())), folder_of(tmp_path), Clock(), []
    real = inputs_module._source

    def slow_source(*args, **kwargs):                                                     # every source takes 40 s of the fake clock
        clock.now += 40
        return real(*args, **kwargs)
    monkeypatch.setattr(inputs_module, "_source", slow_source)
    producer.run_producer(env, folder, interval=20, gap=5, limit=1, clock=clock, sleep=clock.sleep, notify=lambda text: sent.append((clock.now, text.split("\n")[0])), say=lambda t: None,
                          pages=lambda: {"inbox": {}, "tasks": {}})
    times = [at for at, text in sent if text == "WATCHDOG=1"]
    assert len(times) >= 4 and max(b - a for a, b in zip(times, times[1:])) < 90          # 10+ sources ended 40 s apart: no gap between pings reaches the 90 s watchdog
