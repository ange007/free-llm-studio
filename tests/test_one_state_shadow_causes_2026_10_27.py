"""The rig-state shadow's standing differences of 2026-10-27 (22 of 184 open tasks), each fixed where its rule was wrong:

A. One room list (`places.every_room`): the canvas held 126 rooms; the model read every page, the task list the newest 40, admission 100. Fifteen open
   tasks whose only attempt was an older paused room had no room on the pages (the model was right).
B. A hand-over's heir holds the branch (`roles.branch_tips`): the model named the reviewed predecessor of four hand-overs and read a fix round as
   pending that the heir already was (the pages were right).
C. A helper never speaks for a task, nor does a room whose task moved on (`places.speaks_for_task`): the task list named reviewer ac04d4c6 as
   efi-i18n's room, and a room the rig stopped for a park as efi-dx's (the model was right). Narrowed 2026-10-31 (owner): the task's CURRENT
   attempt parked for the owner speaks, on the pages and in the model.
D. The cause is the record of the room the row speaks for (`rooms.task_cause_fields`), not the task's newest record (the model was right).
E. One ranking of attempts (`attemptrank.pick_recommended_attempt`): the model's copy had lost `replaced_by_newer`.
"""
import json
import os
import re
import time

import conftest  # noqa: F401  - puts this checkout's rigcore on the path
import rigcore.common.attemptrank as attempts
import rigcore.common.places as places
import rigcore.state.roles as roles
import state_world as w

T = "proj-1-the-task"
KEY = "%s/%s" % (w.PROJECT, T)


# ----------------------------------------------------------------------------------------------------- A. one room list

def test_every_room_reads_every_page_and_stops_at_the_last():
    pages = {"": {"items": [{"id": "a"}, {"id": "b"}], "next_page_id": "p2"}, "p2": {"items": [{"id": "c"}, "junk"], "next_page_id": None}}
    asked = []

    def get_page(params):
        asked.append(dict(params))
        return pages[params.get("page_id", "")]
    assert [r["id"] for r in places.every_room(get_page)] == ["a", "b", "c"]
    assert asked == [{"limit": places.ROOM_PAGE}, {"limit": places.ROOM_PAGE, "page_id": "p2"}]


def test_every_room_raises_when_the_canvas_does():
    def broken(params):
        raise OSError("canvas down")
    try:
        places.every_room(broken)
    except OSError:
        return
    raise AssertionError("an unreadable canvas must not read as no rooms")


# ------------------------------------------------------------------------------------------- C. who may speak for a task

def test_a_helper_and_a_room_whose_task_moved_on_never_speak_for_the_task():
    task = {"task": T, "project": w.PROJECT}
    assert places.room_kind(task, {}) == "attempt" and places.speaks_for_task(task, {})
    assert places.room_kind(dict(task, reviewof="abcd1234"), {}) == "reviewer"
    assert places.room_kind(task, {"review_of": "abcd1234"}) == "reviewer"
    assert places.room_kind(task, {"conflict_of": "abcd1234"}) == "resolver"
    assert places.room_kind({}, {}) == "service"
    assert not places.speaks_for_task(dict(task, reviewof="abcd1234"), {})
    assert not places.speaks_for_task(task, {"operator_stopped": {"at": 1, "why": "parked split_person"}})
    assert places.speaks_for_task(task, {"operator_stopped": {"at": 1, "why": "panel stop"}}), "a person's pause is not a task that moved on"
    # owner decision 2026-10-31: the task's CURRENT attempt parked for the owner speaks (its card names it); one the owner abandoned never does
    assert places.speaks_for_task(task, {"operator_stopped": {"at": 1, "why": "parked split_person"}}, current=True)
    assert not places.speaks_for_task(task, {"operator_stopped": {"at": 1, "why": "abandoned 12345678"}}, current=True)
    assert not places.speaks_for_task(dict(task, reviewof="abcd1234"), {}, current=True)


def test_a_quiet_room_the_rig_stopped_because_its_task_moved_on_is_not_working_but_a_parked_one_may_hold_by_rank():
    stopped = w.room(w.uid(1), T, status="paused", ago=60, created_ago=600)
    goals = {w.uid(1): w.goal(task=T, operator_stopped={"at": 1, "why": "parked split_person"})}
    rooms, holders, _absent = roles.classify_rooms(w.world([stopped], [T], goals), {}, w.NOW)
    assert holders[KEY]["cid"] == w.uid(1) and holders[KEY]["rule"] == "d", "parked for the owner: the current attempt by rank (2026-10-31)"
    assert rooms[w.uid(1)]["holds_place"] is False, "it holds no place: its task moved on"
    goals = {w.uid(1): w.goal(task=T, operator_stopped={"at": 1, "why": "abandoned 12345678"})}
    assert roles.classify_rooms(w.world([stopped], [T], goals), {}, w.NOW)[1] == {}, "an attempt the owner abandoned never holds"


# --------------------------------------------------------------------------------------- B. the heir holds the branch

def test_a_hand_overs_heir_holds_the_branch_not_its_reviewed_predecessor():
    branch = "task/proj-1-the-task-11111111"
    first = w.room(w.uid(1), T, status="error", ago=5 * 3600, created_ago=6 * 3600, branch=branch, reviewed=True, review_verdict="changes")
    heir = w.room(w.uid(2), T, status="paused", ago=4 * 3600, created_ago=5 * 3600, branch=branch, inherit_of=w.uid(1))
    goals = {w.uid(1): w.goal(task=T, branch=branch, review_verdict="changes", test_green=True, handed_over=w.uid(2)),
             w.uid(2): w.goal(task=T, branch=branch, test_green=True, inherit_of=w.uid(1))}
    assert roles.classify_rooms(w.world([first, heir], [T], goals), {}, w.NOW)[1][KEY] == {"cid": w.uid(2), "rule": "d", "outranked_newer": False}


def test_a_continuation_on_the_branch_holds_it_without_a_lineage_and_another_branch_is_still_ranked():
    branch = "task/proj-1-the-task-11111111"
    first = w.room(w.uid(1), T, status="finished", ago=9000, created_ago=20000, branch=branch, reviewed=True, review_verdict="changes")
    again = w.room(w.uid(2), T, status="finished", ago=3000, created_ago=8000, branch=branch)
    assert [r["cid"] for r in roles.branch_tips([first, again])] == [w.uid(2)]
    other = w.room(w.uid(3), T, status="finished", ago=100, created_ago=7000, branch="task/proj-1-the-task-33333333")
    assert sorted(r["cid"] for r in roles.branch_tips([first, again, other])) == [w.uid(2), w.uid(3)]


# ------------------------------------------------------------------------------------------- E. one ranking of attempts

def test_the_model_ranks_attempts_by_the_panels_one_rule_a_replaced_attempt_is_out():
    old = dict(w.room(w.uid(1), T, status="finished", ago=3 * 86400, created_ago=4 * 86400, reviewed=True, review_verdict="ok"), test_green=False, ahead=1)
    new = dict(w.room(w.uid(2), T, status="finished", ago=3600, created_ago=2 * 86400, review_verdict="changes"), test_green=False, ahead=1)
    assert roles.recommend([old, new])["cid"] == w.uid(2)
    card = lambda a: {"cid": a["cid"], "execution_status": a["status"], "test_green": False, "reviewed": a["reviewed"], "review_verdict": a["review_verdict"],  # noqa: E731
                      "started": attempts.started_of(a), "active": roles.at_of(a["updated"]), "updated": roles.at_of(a["updated"])}
    assert attempts.pick_recommended_attempt([card(old), card(new)])["cid"] == w.uid(2)


def test_the_models_recency_is_when_the_record_was_written_as_the_panel_reads_it():
    """pie-js-untrack-example-bundles, 2026-10-27: two green attempts on two branches, both 'changes'; the panel ranked 26a4895e (record written
    11:32) over 0e114731 (11:15) and the model, reading the canvas stamp, 0e114731 (03:16 against 12:07 the day before)."""
    a = w.room(w.uid(1), T, status="finished", ago=600, created_ago=90000, branch="task/a", review_verdict="changes")
    b = w.room(w.uid(2), T, status="finished", ago=80000, created_ago=86000, branch="task/b", review_verdict="changes")
    goals = {w.uid(1): w.goal(task=T, branch="task/a", review_verdict="changes", test_green=True, written_at=w.NOW - 3000),
             w.uid(2): w.goal(task=T, branch="task/b", review_verdict="changes", test_green=True, written_at=w.NOW - 2000)}
    assert roles.classify_rooms(w.world([a, b], [T], goals), {}, w.NOW)[1][KEY]["cid"] == w.uid(2)


# ------------------------------------------------------------------------- D. the cause of the room the row speaks for

def test_the_cause_is_the_record_of_the_room_the_row_speaks_for(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    rs.SNAP_DIR = str(snaps)
    root = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS"
    root.mkdir(parents=True)
    (root / "t.md").write_text("---\nid: t\nseverity: minor\nacceptance: \"it works\"\n---\n# t\n\nDo it.\n", encoding="utf-8")
    rs.PROJECTS_ROOT = str(tmp_path / "projects")
    spoken, newer = "aaaaaaaa-0000-4000-8000-000000000001", "bbbbbbbb-0000-4000-8000-000000000002"
    base = {"task": "t", "projects": ["demo-proj"], "check_cmd": "pytest t"}
    (snaps / ("%s.goal.json" % spoken)).write_text(json.dumps(dict(base, created="2026-10-26T11:00:00Z", branch="task/a", check_green=False)), encoding="utf-8")
    (snaps / ("%s.goal.json" % newer)).write_text(json.dumps(dict(base, created="2026-10-26T12:00:00Z", branch="task/b", check_green=True, review_verdict="ok",
                                                                   merge_ok=False, merge_why="junk files in the diff")), encoding="utf-8")
    rs._stores.room_audit = lambda: {}
    rs._CACHE.clear()
    _hold, cause = rs.task_cause_fields("demo-proj", "t", "", {"room_id": spoken, "status": "finished", "updated": "2026-10-26T11:30:00Z"})
    assert cause["gate"] == "red", "the row speaks for %s: its red run is the cause, not the newer record's refusal" % spoken[:8]
    rs._CACHE.clear()
    _hold, cause = rs.task_cause_fields("demo-proj", "t", "", {})
    assert cause["gate"] == "merge_refused_other", "a row with no room still reads the newest record"


# ------------------------------------------------------------------------------- A + C. the task list's room, live shape

def _conv(cid, task, status, updated, **tags):
    return {"id": cid, "execution_status": status, "updated_at": updated, "created_at": updated,
            "tags": dict({"project": "demo-proj", "task": task, "source": "panel-dispatch", "outcome": "done"}, **tags)}


def test_the_task_list_sees_a_room_past_the_first_page_and_never_names_a_reviewer_or_a_moved_on_room(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    rs.SNAP_DIR = str(snaps)
    tasks = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    for task in ("old-one", "reviewed", "parked"):
        (tasks / (task + ".md")).write_text("---\nid: %s\nseverity: minor\nacceptance: \"x\"\n---\n# %s\n\n- [ ] do it\n" % (task, task), encoding="utf-8")
    rs.PROJECTS_ROOT = str(tmp_path / "projects")
    stamp = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - s))   # noqa: E731
    old, attempt, reviewer, moved = ("%08x-0000-4000-8000-000000000000" % n for n in (1, 2, 3, 4))
    (snaps / ("%s.goal.json" % moved)).write_text(json.dumps({"task": "parked", "projects": ["demo-proj"],
                                                               "operator_stopped": {"at": 1, "why": "parked split_person"}}), encoding="utf-8")
    first = {"items": [_conv(attempt, "reviewed", "paused", stamp(60)), _conv(reviewer, "reviewed", "paused", stamp(30), reviewof=attempt[:8]),
                       _conv(moved, "parked", "paused", stamp(90))], "next_page_id": "p2"}
    second = {"items": [_conv(old, "old-one", "paused", stamp(5 * 86400))], "next_page_id": None}
    rs.canvas = lambda path, timeout=60: (second if "page_id=p2" in path else first) if path.startswith("/api/conversations/search") else {}
    rs.room_last_step = lambda cid, created="": time.time() - 60
    rs._CACHE.clear()
    rows = {r["id"]: r for r in rs.dash_tasks()["demo-proj"]["open"]}
    assert rows["old-one"]["room"].get("room_id") == old, "a room on the second page of the canvas list is the task's room"
    assert rows["reviewed"]["room"].get("room_id") == attempt, "a reviewer is never the task's room"
    assert rows["parked"]["room"].get("room_id") == moved, "the current attempt parked for the owner is the task's room (owner decision 2026-10-31)"


# ------------------------------------------------------------------------------------------ the shadow's standing count

def test_only_a_difference_that_stands_unchanged_for_three_passes_is_standing():
    import rigcore.state.shadow as shadow
    diff = {"key": KEY, "new": {"state": "paused"}, "old": {"state": "queued"}}
    age = {}
    assert [shadow.standing_count([diff], age) for _n in range(3)] == [0, 0, 1]
    moved = dict(diff, old={"state": "working"})
    assert shadow.standing_count([moved], age) == 0, "a changed answer starts again"
    assert shadow.standing_count([], age) == 0 and age == {}


# ------------------------------------------------------------------------------------------------ one page of rooms (2026-11-10)
# rig-canvas-2026-10-27-bridge-and-host-readers-still-read-one-page-of-rooms: a reader that needs ALL rooms reads `places.every_room`
# (in rigcore `canvas.conversations(None)`); one that reads a single page says why. Every one-page read of the canvas list left in the
# code is named here with its reason; a new one fails until it is named (or reads every page).
ONE_PAGE_READS = {
    "devtools-stacks/host-scripts/canvas-watch": (2, "a liveness probe of 2, and the RUNNING rooms (newest first)"),
    "devtools-stacks/host-scripts/canvas-lane-follow": (2, "resumes rooms that just stopped, and the RUNNING rooms on a dead lane"),
    "devtools-stacks/host-scripts/room-outcome-audit": (1, "30 rooms that just ended, in a 900 s budget; older ends are the mark store's"),
    "devtools-stacks/host-scripts/oh-provision": (1, "the RUNNING rooms before a recreate"),
    "devtools-stacks/host-scripts/oh-pending-flush": (1, "no timer on any host (retired with the canvas configuration task)"),
    "devtools-stacks/host-scripts/oh-sandbox-reap": (1, "no timer on any host (retired with the canvas configuration task)"),
    "devtools-stacks/host-scripts/oh-conversation-monitor": (2, "no timer on any host (retired with the canvas configuration task)"),
    "devtools-stacks/rig-core/rigcore/panel/throughput.py": (1, "a liveness probe of 1"),
    "devtools-stacks/host-scripts/room_keys.py": (1, "pages: `live_rooms` adds `page_id` on the next line (SWEEP_PAGES)"),
    "devtools-stacks/host-scripts/rig-backup": (1, "the manifest example in the docstring; the live list pages (next_page/page_param)"),
    "devtools-stacks/conversation-mcp/server.py": (2, "the RUNNING room that called the tool (baked image)"),
    "devtools-stacks/snippet-mcp/server.py": (1, "the RUNNING room that called the tool (baked image)"),
}
_PAGED = re.compile(r"page_id|next_page|every_room")
_ONE_PAGE = re.compile(r"""conversations/search(?:\?limit=|["']\s*,\s*limit=)""")


def _one_page_reads():
    found = {}
    for base in ("devtools-stacks", "rig/mcp"):
        for folder, dirs, names in os.walk(os.path.join(conftest.REPO_ROOT, base)):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", ".git")]
            for name in names:
                if ".bak" in name or name.endswith((".md", ".json", ".toml", ".html", ".js")):
                    continue
                path = os.path.join(folder, name)
                try:
                    with open(path, encoding="utf-8") as handle:
                        lines = handle.read().splitlines()
                except (OSError, UnicodeDecodeError):
                    continue
                n = sum(1 for line in lines if _ONE_PAGE.search(line) and not _PAGED.search(line))
                if n:
                    found[os.path.relpath(path, conftest.REPO_ROOT).replace(os.sep, "/")] = n
    return found


def test_a_one_page_read_of_the_room_list_is_named_with_its_reason():
    found = _one_page_reads()
    extra = {f: n for f, n in found.items() if n > ONE_PAGE_READS.get(f, (0, ""))[0]}
    assert not extra, "a reader of one page of rooms - read places.every_room (canvas.conversations(None)) or name it here: %s" % extra
    fell = {f: (n, found.get(f, 0)) for f, (n, _why) in ONE_PAGE_READS.items() if found.get(f, 0) < n}
    assert not fell, "fewer one-page reads than named - lower ONE_PAGE_READS: %s" % fell


def test_rigcore_readers_of_all_rooms_ask_for_every_page(monkeypatch):
    import rigcore.canvas as canvas
    pages = {"": {"items": [{"id": "a"}], "next_page_id": "p2"}, "p2": {"items": [{"id": "b"}]}}
    monkeypatch.setattr(canvas, "oh_get", lambda path, **params: pages[params.get("page_id", "")])
    monkeypatch.setattr(canvas._common, "cached", lambda key, ttl, fn: fn())
    assert [c["id"] for c in canvas.conversations(None)] == ["a", "b"]
