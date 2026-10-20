"""rig-room-2026-10-19-a-room-loses-its-worktree-while-it-runs.

Room d6eb44ce (2026-10-14) failed with `Stale file handle`: the auto-merge of its branch (04:16:22, merge ledger) removed its tree while the
conversation, in `error`, was woken again three minutes later (04:19). No scheduled remover took it: rig-worktree-gc kept it ("room is
error") at 04:01 and did not list it again until 12:05, room-superseded-close closed 0 rooms, rig-stale-holds only reports.

The rule these tests pin, one group per remover: a remover that JUDGES a room gone or idle asks the canvas for the room's status NOW (running
or paused with its heir pending keeps the tree; an answer with no status is not "gone"; only a 404 is), and every removal of a tree a
conversation still references is said in one `tree-removal:` line. A remover that acts on a decision (merge, handover, a person's click)
stops the room first and KEEPS the tree when the canvas does not confirm the stop. Tier 1, no network."""
import datetime
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import types

import pytest

import conftest

REPO = conftest.REPO_ROOT
HOSTS = os.path.join(REPO, "devtools-stacks", "host-scripts")
APPHOST = os.path.join(REPO, "devtools-stacks", "app-host-scripts")
NOW = 1_800_000_000.0
CID = "d6eb44ce-9aea-4d8b-b29a-02e3964f588d"


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    """These tests exercise THIS checkout's rigcore. A chunk run on a host (`--affected`, a hundred modules in one process) can start a test with
    /usr/local/lib/free-llm ahead of the checkout on `sys.path` (tests/test_rigcore_move_tool.py puts it there when it is collected), and an
    installed rigcore older than this change would answer."""
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    yield


def _src(*parts):
    return conftest.read_source(os.path.join(REPO, *parts))


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, "git %s: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")


# ------------------------------------------------------------------------------------------------ 0. the one reading
def test_treekeep_reads_the_live_status_and_only_a_404_is_gone():
    import rigcore.common.treekeep as K
    assert K.keep_why(K.GONE) == "", "the canvas says there is no such room: nothing references the tree"
    assert "no status" in K.keep_why(""), "an answer with no status is not gone"
    for status in ("running", "idle", "stuck", "waiting_for_confirmation"):
        assert status in K.keep_why(status)
    for status in ("finished", "error", "paused", "stopped"):
        assert K.keep_why(status) == "", status
    assert K.keep_why("running", "", ("running",)) and K.keep_why("idle", "", ("running",)) == "", "a sweep names the states it never ends"
    assert "heir ab12cd34" in K.keep_why("paused", "ab12cd34")
    assert K.keep_why("finished", "ab12cd34") == "", "only a paused room waits for its heir"


def test_a_pending_heir_is_a_live_room_whose_record_names_the_predecessor_and_the_predecessor_is_not_handed_over():
    import rigcore.common.treekeep as K
    old, heir = "aaaaaaaa-1111", "bbbbbbbb-2222"
    rooms = [{"id": old, "execution_status": "paused"}, {"id": heir, "execution_status": "paused"}]
    goals = {heir: {"inherit_of": old}, old: {}}
    assert K.pending_heir(old, rooms, goals) == "bbbbbbbb"
    assert K.pending_heir(old, rooms, dict(goals, **{old: {"handed_over": heir}})) == "", "the hand-over is done"
    assert K.pending_heir(old, rooms, dict(goals, **{old: {"merged": True}})) == "", "a merged room waits for nobody"
    assert K.pending_heir(old, [rooms[0], {"id": heir, "execution_status": "finished"}], goals) == "", "an heir that is over is not pending"
    assert K.pending_heir(old, [rooms[0]], goals) == "", "an heir the canvas does not list was dropped"
    assert K.pending_heir(heir, rooms, goals) == ""


def test_a_removal_line_names_the_remover_the_room_its_state_and_the_tree():
    import rigcore.common.treekeep as K
    line = K.removal_line("rig-worktree-gc", CID, "finished", "/mnt/mega/.worktrees/x/kontrl", "it is not working")
    assert line.startswith("tree-removal: rig-worktree-gc room d6eb44ce (finished) - /mnt/mega/.worktrees/x/kontrl - it is not working")
    assert "no status" in K.removal_line("x", CID, "", "p")


# ------------------------------------------------------------------------------------------------ 1. rig-worktree-gc
def _gc(tmp_path, statuses):
    """The real module; `conversation_status` answers from `statuses` (a list: each read takes the next, the last one repeats)."""
    gc = conftest.load_worktree_gc(tmp_path)
    reads = []

    def status(cid):
        reads.append(cid)
        item = statuses[min(len(reads), len(statuses)) - 1]
        if isinstance(item, Exception):
            raise item
        return item
    gc.conversation_status = status
    gc.stop_before_remove = lambda cid, apply_, status_: None
    gc.reads = reads
    return gc


def _orphan(tmp_path, cid=CID, leaf="kontrl"):
    """A tree with no git registration (the shape the gc salvages and removes) under the gc's own `.worktrees` root."""
    tree = tmp_path / "projects" / ".worktrees" / cid / leaf
    tree.mkdir(parents=True)
    (tree / "work.txt").write_text("a room's file\n", encoding="utf-8")
    return tree


@pytest.mark.parametrize("status", ["running", "idle", "paused", "stuck", "waiting_for_confirmation", "error", ""])
def test_the_gc_leaves_the_tree_of_a_room_that_works_or_whose_status_is_blank(tmp_path, status):
    gc = _gc(tmp_path, [status])
    tree = _orphan(tmp_path)
    rows = gc.run(apply_=True)
    assert [r["decision"] for r in rows] == ["skip"] and tree.is_dir() and (tree / "work.txt").is_file()
    assert (status or "no status") in rows[0]["why"]


def test_the_gc_reads_the_status_again_right_before_the_removal_and_a_room_woken_meanwhile_keeps_its_tree(tmp_path, capsys):
    gc = _gc(tmp_path, ["finished", "running"])                  # the salvage took time: the room was woken in between
    tree = _orphan(tmp_path)
    rows = gc.run(apply_=True)
    assert rows[0]["decision"] == "skip" and "second look" in rows[0]["why"] and "running" in rows[0]["why"]
    assert tree.is_dir() and (tree / "work.txt").is_file() and len(gc.reads) == 2
    assert "tree-removal:" not in capsys.readouterr().out


def test_the_gc_keeps_the_tree_when_the_canvas_cannot_be_asked_the_second_time(tmp_path):
    gc = _gc(tmp_path, ["finished", OSError("canvas down")])
    tree = _orphan(tmp_path)
    rows = gc.run(apply_=True)
    assert rows[0]["decision"] == "skip" and "unreachable" in rows[0]["why"] and tree.is_dir()


def test_the_gc_says_the_removal_of_a_tree_its_conversation_still_references(tmp_path, capsys):
    gc = _gc(tmp_path, ["finished", "finished"])
    tree = _orphan(tmp_path)
    rows = gc.run(apply_=True)
    out = capsys.readouterr().out
    assert rows[0]["removed"] is True and not tree.exists()
    line = [ln for ln in out.splitlines() if ln.startswith("tree-removal:")]
    assert len(line) == 1 and "rig-worktree-gc room d6eb44ce (finished)" in line[0] and str(tree) in line[0]
    import rigcore.common.treekeep as K
    assert line[0].startswith(K.PREFIX), "one prefix over every remover"


def test_the_gc_does_not_ask_twice_or_say_anything_for_a_room_the_canvas_says_is_gone_or_in_a_dry_run(tmp_path, capsys):
    gc = _gc(tmp_path, [None])
    tree = _orphan(tmp_path)
    assert gc.run(apply_=True)[0]["removed"] is True and not tree.exists() and len(gc.reads) == 1
    assert "tree-removal:" not in capsys.readouterr().out
    gc = _gc(tmp_path, ["finished"])
    tree = _orphan(tmp_path, cid="e" * 32)
    gc.run(apply_=False)
    assert tree.is_dir() and len(gc.reads) == 1 and "tree-removal:" not in capsys.readouterr().out


def test_a_registered_clean_tree_of_a_room_woken_between_the_looks_is_not_removed(tmp_path):
    project = tmp_path / "projects" / "demo"
    _repo(project)
    tree = tmp_path / "projects" / ".worktrees" / CID / "demo"
    tree.parent.mkdir(parents=True)
    _git(project, "worktree", "add", "-q", "-b", "task/demo-x", str(tree), "master")
    gc = _gc(tmp_path, ["finished", "running"])                  # the `git status` took time: the room was woken in between
    rows = gc.run(apply_=True)
    assert rows[0]["decision"] == "skip" and "second look" in rows[0]["why"] and tree.is_dir()
    assert "task/demo-x" in _git(project, "worktree", "list", "--porcelain"), "the registration stays too"


# ------------------------------------------------------------------------------------------------ 2. sk-worktree gc (VM 105)
DOCKER_STUB = "#!/bin/bash\necho \"$*\" >> \"$DOCKER_LOG\"\nexit 0\n"


def _sk_world(tmp_path, live_ids, asof_shift=120):
    canon = tmp_path / "Domains"
    proj = canon / "kontrl"
    _repo(proj)
    root = canon / ".worktrees"
    trees = {}
    for key in ("running1111", "gone22222"):
        tree = root / key / "kontrl"
        tree.parent.mkdir(parents=True)
        _git(proj, "worktree", "add", "-q", "-b", "room-" + key, str(tree), "master")
        trees[key] = tree
    stacks = tmp_path / "stacks" / "kontrl"
    stacks.mkdir(parents=True)
    (stacks / "docker-compose.yml").write_text("services: {}\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(DOCKER_STUB, newline="\n")
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    roster = root / ".live-rooms"
    roster.write_text("asof=%d\n%s" % (int(time.time()) + asof_shift, "".join(k + "\n" for k in live_ids)), newline="\n")
    return canon, root, proj, tmp_path / "stacks", bin_dir, trees


def _sk_gc(tmp_path, live_ids, args=""):
    canon, root, proj, stacks, bin_dir, trees = _sk_world(tmp_path, live_ids)
    log = tmp_path / "docker.log"
    log.write_text("")
    env = dict(os.environ)
    env.update({"PATH": str(bin_dir) + os.pathsep + env.get("PATH", ""), "DOCKER_LOG": str(log), "SK_ROOT": str(root), "SK_CANON": str(canon),
                "SK_STACKS": str(stacks), "SK_KEPT": str(root / ".kept-trees"), "SK_ROSTER": str(root / ".live-rooms"),
                "WORKTREE_PATH_ALIASES": str(tmp_path / "noalias")})
    script = os.path.join(APPHOST, "sk-worktree").replace("\\", "/")
    out = subprocess.run(conftest.bash_argv("bash %s gc %s" % (script, args)), env=env, capture_output=True, text=True, timeout=120)
    return out, trees


def test_the_app_host_gc_keeps_the_tree_of_a_room_on_the_roster_and_takes_a_clean_one_that_is_not(tmp_path):
    out, trees = _sk_gc(tmp_path, ["running1111"])
    assert trees["running1111"].is_dir(), out.stdout + out.stderr
    assert not trees["gone22222"].exists() and "gone22222" in out.stdout, out.stdout + out.stderr


def test_the_app_host_gc_collects_nothing_without_a_fresh_roster(tmp_path):
    canon, root, proj, stacks, bin_dir, trees = _sk_world(tmp_path, [])
    (root / ".live-rooms").write_text("asof=%d\n" % (int(time.time()) - 5 * 3600), newline="\n")
    log = tmp_path / "docker.log"
    log.write_text("")
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ.get("PATH", ""), DOCKER_LOG=str(log), SK_ROOT=str(root), SK_CANON=str(canon),
               SK_STACKS=str(stacks), SK_KEPT=str(root / ".kept-trees"), SK_ROSTER=str(root / ".live-rooms"), WORKTREE_PATH_ALIASES=str(tmp_path / "x"))
    script = os.path.join(APPHOST, "sk-worktree").replace("\\", "/")
    out = subprocess.run(conftest.bash_argv("bash %s gc" % script), env=env, capture_output=True, text=True, timeout=120)
    assert all(t.is_dir() for t in trees.values()) and "no fresh roster" in out.stdout


class _Page:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        import json
        return json.dumps(self.body).encode()


def _rooms_module(monkeypatch, pages, seen):
    module = conftest._load_module_from_path(os.path.join(HOSTS, "sk-worktree-rooms"), "sk_worktree_rooms", {})

    def urlopen(url, timeout=0):
        seen.append(url)
        return _Page(pages[len(seen) - 1])
    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    return module


def test_the_roster_lists_every_page_of_the_canvas_so_the_hundred_and_first_room_is_not_read_as_gone(monkeypatch):
    seen = []
    module = _rooms_module(monkeypatch, [{"items": [{"id": "r%d" % i} for i in range(100)], "next_page_id": "p2"},
                                      {"items": [{"id": "the-101st"}], "next_page_id": None}], seen)
    ids = module.rooms()
    assert len(ids) == 101 and "the-101st" in ids and "page_id=p2" in seen[1] and "page_id" not in seen[0]


def test_a_canvas_list_that_never_ends_is_an_error_and_never_a_shorter_roster(monkeypatch):
    seen = []
    forever = [{"items": [{"id": "r%d" % i}], "next_page_id": "more"} for i in range(60)]
    module = _rooms_module(monkeypatch, forever, seen)
    with pytest.raises(ValueError):
        module.rooms()
    module = _rooms_module(monkeypatch, [{}], [])
    with pytest.raises(ValueError):
        module.rooms()                                           # no `items` list at all: a failed read, never "no room exists"


# ------------------------------------------------------------------------------------------------ 3. rig-apphost-gc
def test_the_apphost_gc_removes_slots_only_and_a_slot_that_links_a_room_tree_loses_the_link_not_the_tree(tmp_path, monkeypatch):
    import slotenv
    root, cache = tmp_path / "slots", tmp_path / "cache"
    root.mkdir()
    cache.mkdir()
    for name, value in (("SLOTENV_ROOT", root), ("SLOTENV_CACHE", cache), ("SLOTENV_PORT_LOW", "27500"), ("SLOTENV_PORT_HIGH", "27599"),
                        ("SLOTENV_DEP_MIN_FREE_GB", "0")):
        monkeypatch.setenv(name, str(value))
    monkeypatch.setattr(slotenv, "setting", lambda key, fallback: fallback)
    room_tree = tmp_path / "projects" / ".worktrees" / CID / "kontrl"
    room_tree.mkdir(parents=True)
    (room_tree / "work.txt").write_text("a running room's file\n", encoding="utf-8")
    slotenv.create_from_worktree("kontrl", "wrap", str(room_tree))
    gone = slotenv.gc(ttl_hours=1, now=time.time() + 30 * 3600)
    assert any("kontrl" in name for name, _why in gone), "the idle slot goes"
    assert not os.path.lexists(slotenv.slot_dir("kontrl", "wrap"))
    assert (room_tree / "work.txt").is_file(), "the room's tree is never the slot's to remove"
    script = open(os.path.join(APPHOST, "rig-apphost-gc"), encoding="utf-8").read()
    assert ".worktrees" not in script.split('"""', 2)[2] and "worktree remove" not in script, "the app host's gc has no door to a room tree"


# ------------------------------------------------------------------------------------------------ 4. rig-stale-holds
def test_rig_stale_holds_reports_and_never_removes_a_tree_or_a_room():
    text = open(os.path.join(HOSTS, "rig-stale-holds"), encoding="utf-8").read()
    code = "\n".join(line for line in text.splitlines() if not line.strip().startswith("#"))
    for door in ("rmtree", "worktree remove", "worktree\", \"remove", "os.remove", "unlink", "stop_before_removal", "\"DELETE\"", "'DELETE'",
                 "abandon(", "action\": \"abandon", "rm -rf"):
        assert door not in code, "a stale hold is reported, never a reason to take a room's tree: %s" % door


# ------------------------------------------------------------------------------------------------ 5. room-superseded-close
def _stamp(hours_ago):
    return datetime.datetime.fromtimestamp(NOW - hours_ago * 3600, datetime.timezone.utc).isoformat()


def _room(cid, status, idle_h, task="t1", **tags):
    return {"id": cid, "execution_status": status, "created_at": _stamp(idle_h + 5), "updated_at": _stamp(idle_h),
            "tags": dict({"task": task, "project": "p"}, **tags)}


def test_a_running_room_is_never_a_candidate_of_the_task_done_sweep_and_a_paused_one_with_its_heir_pending_is_not_either():
    import rigcore.superseded as sup
    rooms = [_room("run11111", "running", 9), _room("pau22222", "paused", 9), _room("hei33333", "paused", 0.1, task="t1"), _room("oth44444", "paused", 9)]
    goals = {"hei33333": {"inherit_of": "pau22222"}}
    got = [r["id"] for r, _why in sup.done_candidates(rooms, goals, NOW, 1.0, lambda r: "done")]
    assert got == ["oth44444"], "run11111 works, pau22222 waits for its heir, hei33333 moved a few minutes ago"


def test_the_superseded_close_and_the_stale_sweep_skip_a_paused_room_whose_heir_is_pending():
    import rigcore.superseded as sup
    rooms = [_room("old11111", "paused", 48), _room("new22222", "paused", 40)]
    goals = {"new22222": {"inherit_of": "old11111"}}
    assert [r["id"] for r, _n in sup.candidates(rooms, goals, NOW, 24.0)] == []
    assert [r["id"] for r, _n in sup.candidates(rooms, {}, NOW, 24.0)] == ["old11111"], "without a pending heir it is closed as before"
    stale = sup.stale_candidates([_room("old11111", "paused", 48, task="t9"), _room("new22222", "paused", 40, task="t9")], goals, NOW, 24.0,
                                 lambda r: "done", {}, set())
    assert "old11111" not in [r["id"] for r, _rule, _why in stale]


def test_a_live_reading_that_says_running_stops_the_room_being_ended_even_though_the_list_said_paused():
    import rigcore.superseded as sup
    rooms = [_room("woke1111", "paused", 9), _room("calm2222", "paused", 9)]
    ended, kept = [], []
    closed, skipped = sup.run_done(rooms, {}, NOW, 1.0, lambda r: "done", lambda r: False, ended.append, apply=True,
                                   live=lambda r: "the room is running" if r["id"] == "woke1111" else "", kept=kept)
    assert ended == ["calm2222"] and [c[0] for c in closed] == ["calm2222"] and [(k[0], k[-1]) for k in kept] == [("woke1111", "the room is running")]
    ended, kept = [], []
    done, _ = sup.run_stale([_room("woke1111", "paused", 48), _room("calm2222", "paused", 48, task="t2")], {}, NOW, 24.0, lambda r: "in done/", {}, set(),
                            lambda r: False, ended.append, apply=True, live=lambda r: "the room is running" if r["id"] == "woke1111" else "", kept=kept)
    assert ended == ["calm2222"] and [k[0] for k in kept] == ["woke1111"]


def test_the_supersede_close_does_not_revoke_the_key_of_a_room_that_woke():
    import rigcore.superseded as sup
    rooms = [_room("old11111", "paused", 48), _room("new22222", "running", 0.1)]
    revoked, kept = [], []
    closed, _ = sup.run(rooms, {}, NOW, 24.0, lambda r: False, revoked.append, apply=False, live=lambda r: "the room is running", kept=kept)
    assert closed == [] and [k[0] for k in kept] == ["old11111"]


def test_an_unexplained_pause_is_not_ended_when_the_canvas_now_says_the_room_is_running(monkeypatch):
    from rigcore import unexplained
    records = unexplained._records
    monkeypatch.setattr(records, "mark_pause_sweep", lambda *a, **k: None)
    monkeypatch.setattr(records, "card_record_outcome", lambda *a, **k: None)
    ended, row = [], {"cid": "aaaa1111-x", "status": "paused", "last_step": NOW - 25 * 3600, "task": "t1", "project": "p", "created": "2026-10-19T01:00:00Z",
                      "review_of": "", "merged": "", "workdir": "/workspace/.worktrees/aaaa1111-x/p"}
    done, skipped = unexplained.run_unexplained([row], {}, NOW, lambda cid: "", ended.append, lambda r: False, lambda *a: None, apply=True,
                                                live=lambda r: "the room is running")
    assert ended == [] and [s[3:] for s in skipped] == [("close", "the room is running")]
    done, skipped = unexplained.run_unexplained([row], {}, NOW, lambda cid: "", ended.append, lambda r: False, lambda *a: None, apply=True,
                                                live=lambda r: "")
    assert ended == ["aaaa1111-x"]


def _closer(tmp_path):
    return conftest._load_module_from_path(os.path.join(HOSTS, "room-superseded-close"), "room_superseded_close", {})


def test_the_script_reads_the_live_status_per_room_and_says_each_removal(tmp_path, capsys):
    module = _closer(tmp_path)
    live = {"woke1111": "running", "calm2222": "finished", "gone3333": None, "blank444": ""}
    module.live_status = lambda cid: live[cid]
    module.PASS.update(rooms=[], goals={})
    assert "running" in module.live_keep({"id": "woke1111"}) and module.live_keep({"cid": "calm2222"}) == ""
    assert module.live_keep({"id": "gone3333"}) == "" and "no status" in module.live_keep({"id": "blank444"})
    module.panel_room = lambda action, cid: ""
    module.panel_abandon("calm2222")
    module.panel_abandon("gone3333")
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.startswith("tree-removal:")]
    assert len(lines) == 1 and "room-superseded-close room calm2222 (finished)" in lines[0], "only a room the canvas still knows is said"


def test_the_script_keeps_a_paused_room_whose_heir_is_pending_and_the_task_done_pass_ends_only_the_rest(tmp_path, capsys, monkeypatch):
    module = _closer(tmp_path)
    rooms = [_room("pau11111", "paused", 9, task="t1"), _room("hei22222", "paused", 0.1, task="t1"), _room("woke3333", "paused", 9, task="t2"),
             _room("calm4444", "paused", 9, task="t3")]
    goals = {"hei22222": {"inherit_of": "pau11111"}}
    live = {"pau11111": "paused", "hei22222": "paused", "woke3333": "running", "calm4444": "paused"}
    module.PASS.update(rooms=rooms, goals=goals)
    module.live_status = lambda cid: live[cid]
    module.task_done_probe = lambda cache: (lambda room: "done")
    module.holds_work = lambda room: False
    module.tell_done = lambda *a: None
    abandoned = []
    module.panel_room = lambda action, cid: abandoned.append(cid) or ""
    monkeypatch.setattr(module.time, "time", lambda: NOW)
    module.close_done_tasks(rooms, goals, True)
    out = capsys.readouterr().out
    assert abandoned == ["calm4444"], out                       # pau11111 waits for its heir, hei22222 moved a few minutes ago, woke3333 works
    assert "kept woke3333" in out and "running" in out, out


# ------------------------------------------------------------------------------------------------ 6. the bridge's removers
def test_the_stop_before_a_removal_says_what_the_room_was_doing(monkeypatch):
    import rigcore.canvas as C
    said = []
    monkeypatch.setattr(C._common, "log", lambda *a: said.append(" ".join(str(x) for x in a)))
    monkeypatch.setattr(C, "agent_control", lambda cid, action: None)
    states = iter(["running", "paused", "paused"])
    monkeypatch.setattr(C, "oh_get", lambda path, **kw: {"execution_status": next(states)})
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    assert C.stop_before_removal(CID, children=False, who="merge") is True
    assert said[0].startswith("tree-removal:") and "merge room d6eb44ce (running)" in said[0]


def test_the_merge_teardown_keeps_the_tree_when_the_stop_is_not_confirmed(bridge, monkeypatch):
    import rigcore.git as G
    calls, cards = [], []
    monkeypatch.setattr(G._canvas, "stop_before_removal", lambda cid, wait_s=10.0, children=True, who="": calls.append(who) or False)
    monkeypatch.setattr(G._canvas, "oh_post", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("a bash command ran: the tree was touched")))
    monkeypatch.setattr(G._records, "card_teardown_record", lambda cid, state, text: cards.append(state))
    text = G.tree_teardown(CID, "demo", G._config.CANON_ROOT + "/.worktrees/" + CID)
    assert calls == ["merge-teardown"] and "tree kept" in text and cards == ["kept"]


def test_the_empty_branch_drop_keeps_the_tree_when_the_stop_is_not_confirmed(bridge, monkeypatch):
    import rigcore.git as G
    bash = []
    monkeypatch.setattr(G._records, "recall_goal", lambda cid: {"branch": "task/demo-x"})
    monkeypatch.setattr(G, "branch_is_empty", lambda cid, apps, branch: True)
    monkeypatch.setattr(G._canvas, "oh_post", lambda path, body=None, **kw: bash.append(body["command"]) or {"stdout": "0"})
    monkeypatch.setattr(G._canvas, "stop_before_removal", lambda cid, wait_s=10.0, children=True, who="": False)
    got = G.drop_empty_branch(CID, projects=["demo"])
    assert got.startswith("not removed") and not any("worktree remove" in c or "branch -d" in c for c in bash), bash


def test_the_handover_does_not_release_the_predecessors_tree_when_the_stop_is_not_confirmed(bridge, monkeypatch):
    import rigcore.handover as H
    monkeypatch.setattr(H._records, "worktree_here", lambda path: path)
    monkeypatch.setattr(H._records, "worktree_on_host", lambda path: path)
    monkeypatch.setattr(H._canvas, "stop_before_removal", lambda cid, wait_s=10.0, children=True, who="": False)
    monkeypatch.setattr(H._canvas, "oh_post", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("the tree was touched")))
    assert H.release_task_worktree(CID, {"worktree": "/workspace/.worktrees/" + CID}, ["demo"]) is False


@pytest.mark.parametrize("rel,asks,removal", [
    (("devtools-stacks", "rig-core", "rigcore", "merge", "finish.py"), 'room_stopped = _canvas.stop_before_removal(cid, who="merge")',
     'cleanup.append("git -C %s worktree remove --force %s 2>&1 | tail -1"'),
    (("devtools-stacks", "rig-core", "rigcore", "merge", "conflicts.py"), 'not _canvas.stop_before_removal(cid, who="merge-conflict-cleanup")',
     'cleanup.append("git -C %s worktree remove --force %s 2>&1 | tail -1"'),
])
def test_the_merge_cleanups_drop_the_tree_from_their_commands_when_the_stop_is_not_confirmed(rel, asks, removal):
    src = _src(*rel)
    assert asks in src and removal in src
    window = src[src.index(asks):src.index(removal)]
    assert re.search(r'home = ""', window), "a stop that is not confirmed empties `home`, so no removal command is built for the tree"


# ------------------------------------------------------------------------------------------------ 7. the panel's removers
def test_the_panel_release_keeps_the_tree_when_the_stop_is_not_confirmed(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    order = []
    monkeypatch.setattr(rs, "stop_room_before_removal", lambda cid, **kw: order.append(("stop", cid, kw.get("who"))) or False)
    monkeypatch.setattr(rs.subprocess, "run", lambda argv, **kw: order.append(("git", argv)) or types.SimpleNamespace(returncode=0, stdout="", stderr=""))
    root = str(tmp_path / "projects" / "kontrl")
    path = os.path.join(str(tmp_path / "projects"), ".worktrees", "abcdef123456", "kontrl")
    ok, why = rs._release_worktree(root, path)
    assert ok is False and "still running" in why and order == [("stop", "abcdef123456", "panel-release")]


def test_the_leaked_tree_sweep_keeps_a_tree_whose_room_will_not_stop(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    calls = []
    path = os.path.join(rs.PROJECTS_ROOT, ".worktrees", "abcdef123456", "kontrl")
    listing = "worktree %s\nHEAD 0\nbranch refs/heads/x\n\nworktree %s\nHEAD 0\nlocked initializing\n\n" % (os.path.join(rs.PROJECTS_ROOT, "kontrl"), path)
    monkeypatch.setattr(rs, "git_in", lambda root, *args, **kw: calls.append(args) or (listing if args[:1] == ("worktree",) and "list" in args else ""))
    monkeypatch.setattr(rs, "stop_room_before_removal", lambda cid, **kw: False)
    assert rs.sweep_initializing_worktrees("kontrl") == []
    assert not any("remove" in args for args in calls), calls
    monkeypatch.setattr(rs, "stop_room_before_removal", lambda cid, **kw: True)
    assert rs.sweep_initializing_worktrees("kontrl") == [path], "a room that stops is removed as before"


def test_a_rig_timer_may_not_remove_a_room_the_canvas_says_is_running_but_a_person_may(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    stops = []
    monkeypatch.setattr(rs, "canvas", lambda path, timeout=0: {"execution_status": "running"})
    monkeypatch.setattr(rs, "stop_room_before_removal", lambda cid, **kw: stops.append(kw.get("who")) or True)
    monkeypatch.setattr(rs, "_operator_mark", lambda *a, **kw: [])
    monkeypatch.setattr(rs.urllib.request, "urlopen", lambda *a, **kw: (_ for _ in ()).throw(OSError("stop here")))
    with pytest.raises(RuntimeError, match="nothing automatic removes it"):
        rs._release_stuck_room(CID, caller={"ua": "free-llm/room-superseded-close"})
    assert stops == [], "refused before anything was stopped or removed"
    with pytest.raises(OSError):
        rs._release_stuck_room(CID, caller={"ua": "Mozilla/5.0"})
    assert stops == ["panel-abandon"], "a person's click stops the room first and goes on"
    monkeypatch.setattr(rs, "canvas", lambda path, timeout=0: {"execution_status": "paused"})
    with pytest.raises(OSError):
        rs._release_stuck_room(CID, caller={"ua": "free-llm/room-superseded-close"})
    assert stops[-1] == "panel-abandon (a rig timer)", "a quiet room is ended by the timer as before"


def test_the_panel_says_the_removal_of_a_tree_a_conversation_references(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    noted = []
    monkeypatch.setattr(rs, "canvas", lambda path, timeout=0: {"execution_status": "paused"})
    monkeypatch.setattr(rs, "note_action", lambda what, target, result, caller=None: noted.append((what, target, result)))
    monkeypatch.setattr(rs, "interrupt_room", lambda cid, timeout=0: 200)
    monkeypatch.setattr(rs, "child_room_ids", lambda cid: [])
    assert rs.stop_room_before_removal(CID, who="panel-delete") is True
    assert noted and noted[0][0] == "tree-removal:" and "panel-delete room d6eb44ce (paused)" in noted[0][2]
