"""The owner's cards offer only actions that work, and rooms whose task moved on close themselves (owner, 2026-10-25: "I see 'no branch' and 'no
room' and it does not let me do anything").

Measured on CT 109 that night, shaped into the fixtures below:
- efi-api-server-errors-channel: room bbb2fe7b green, strongly approved, unmerged for 36 h (the task's `ready_unmerged` hold named it); the card was a
  given-up card on the newer d793857c (out of steps, tree gone) whose "continue" was greyed out - the one decision that worked was never offered.
- pie-js-30-s4: the merge card named the OLD attempt 3059ae98 while the hold named 2e79ccc0, whose branch conflicts with the base and whose reconcile
  round (4fa5fd90) waited for a place: the card said "merge".
- vbb-editor-responsive / pie-js-text-styles-s2: `check_green_on_base` parks with no room; "from a clean base" answered "no branch, nothing to reset",
  "clear" wrote a `cleared_on` that lifts nothing, "continue" was greyed out "no room".
- 47b80640: `task_parked: held`, set when a park refused its heir, outlived the park; its reconcile round never came.
- room-superseded-close skipped 34 of 34 rooms as "uncommitted work": `git status` without `safe.directory` answers 128 on every canvas-owned tree.
"""
import os
import subprocess

import conftest
from rigcore import superseded as sup
from rigcore.common import parked
from rigcore.common import treekeep
from rigcore.panel import inbox as ib
from rigcore.panel import now as pn
from rigcore.panel import states as st

from test_panel_inbox import NOW, iso, row, tasks_of

PIE, EFI, VBB = "components/pie-js", "components/vue-edit-form-inputs", "components/vue-block-builder"
OLD = "3059ae98-cd0c-49e3-b676-f167330b0735"
READY = "2e79ccc0-cb90-4bf9-afc3-e0500c9d9b8b"
APPROVED = "bbb2fe7b-676a-45f3-97ff-09e3b3f226f0"
OUT_OF_STEPS = "d793857c-e2db-42a7-b997-0033d04b69eb"
HERE = os.path.dirname(os.path.abspath(__file__))
HOSTS = os.path.join(HERE, "..", "devtools-stacks", "host-scripts")


def room_row(cid, task, project, status="finished", minutes_ago=600, **fields):
    """A room as `/api/dash/rooms` gives it."""
    return dict({"cid": cid, "room_id": cid, "kind": "task", "review_of": "", "status": status, "task": task, "project": project,
                 "queue": "code", "updated": iso(minutes_ago), "outcome": "", "outcome_note": "", "merge_why": "", "review_verdict": "",
                 "review_rounds": 0, "merged": False, "held": False, "fail_code": "", "auto_fix_rounds": 0}, **fields)


def acts(card):
    return {a["key"]: (a["on"], a["off"]) for a in card["actions"]}


def gates(room_run=None):
    return {"task_closed": lambda project, task: "", "room_run": room_run or (lambda cid: ("", "")), "dispatch_hold": lambda project, task: ""}


GONE = ("no_tree", "its tree /mnt/mega/.worktrees/d793857c/vue-edit-form-inputs is gone - nothing here can run")


# ------------------------------------------------------------------ 1. the attempt whose branch waits for its merge speaks for the task

def _efi():
    task = "efi-api-server-errors-channel"
    rooms = [room_row(OUT_OF_STEPS, task, EFI, status="error", minutes_ago=1430, fail_code="max_steps", review_verdict="changes",
                      merge_why="рев'ю просило правки (кіл: 1) і схвалення не давало"),
             room_row(APPROVED, task, EFI, minutes_ago=1550, merge_ok=True, review_verdict="ok", merge_why="Tests: 609 passed | 8 skipped (617)")]
    hold = {"kind": parked.READY, "reason": "room bbb2fe7b's branch ... is green and review-approved but not merged", "cid": APPROVED}
    tasks = tasks_of(row(task, owner_hold=hold, cause={"gate": "ok", "why": ""}), project=EFI)
    return task, tasks, rooms


def test_a_green_approved_branch_is_the_owners_merge_card_not_a_given_up_newer_attempt_whose_tree_is_gone():
    task, tasks, rooms = _efi()
    out = ib.inbox_answer(tasks, rooms=rooms, now=NOW, gates=gates(lambda cid: GONE if cid == OUT_OF_STEPS else ("", "")))
    card = {c["task"]: c for c in out["cards"]}[task]
    assert (card["kind"], card["room"], card["reason"]["code"]) == ("merge", APPROVED, "merge_ok")
    assert acts(card) == {"merge": (True, None), "park": (True, None), "reviewer": (True, None)}
    assert out["gaveup"] == 0, "no given-up card for the attempt that ran out of steps"


def test_now_shows_the_approved_attempt_and_leaves_the_newer_failed_one_to_its_task():
    task, tasks, rooms = _efi()
    shown = [r["cid"] for r in pn.room_rows(rooms, NOW, None, tasks)]
    assert shown == [APPROVED[:8]]


def test_a_hold_that_names_no_room_the_page_knows_changes_nothing():
    task, tasks, rooms = _efi()
    assert st.ready_room(tasks[EFI]["open"][0], rooms[:1]) is None
    other = dict(tasks[EFI]["open"][0], owner_hold={"kind": "empty", "reason": "x", "cid": APPROVED})
    assert st.ready_room(other, rooms) is None, "only the ready_unmerged hold names the attempt that waits for a merge"


# ------------------------------------------------------------------ 2. a branch that conflicts with the base names the path that works

def _pie(reconcile_due):
    task = "pie-js-30-a-mixed-selection-has-a-style-panel-s4-tool-fields-in-the-panel"
    rooms = [room_row(OLD, task, PIE, status="error", minutes_ago=200, fail_code="max_steps", review_verdict="ok"),
             room_row(READY, task, PIE, minutes_ago=1500, merge_ok=True, review_verdict="ok")]
    hold = {"kind": parked.READY, "reason": "room 2e79ccc0's branch ... is green and review-approved but not merged", "cid": READY}
    cause = {"gate": "merge_refused_other", "why": "git merge-tree: components/pie-js: злиття в базу дасть конфлікт",
             "conflict": ["packages/element/src/pie-editor/tool-panel.ts"], "reconcile_due": reconcile_due}
    return task, tasks_of(row(task, owner_hold=hold, cause=cause), project=PIE), rooms


def test_a_conflict_the_rig_reconciles_itself_is_the_rigs_line_on_the_newest_attempt_not_a_merge_card_on_an_old_one():
    task, tasks, rooms = _pie(True)
    out = ib.inbox_answer(tasks, rooms=rooms, now=NOW, gates=gates())
    assert out["cards"] == []
    line = {r["task"]: r for r in out["rig"]}[task]
    assert (line["state"], line["reason"]["code"], line["room"]) == ("queued", "reconcile_pending", READY)
    assert "tool-panel.ts" in line["reason"]["vars"]["files"]


def test_a_conflict_nobody_reconciles_is_a_conflict_card_whose_merge_starts_the_resolver():
    task, tasks, rooms = _pie(False)
    card = {c["task"]: c for c in ib.inbox_answer(tasks, rooms=rooms, now=NOW, gates=gates())["cards"]}[task]
    assert (card["kind"], card["group"], card["room"], card["reason"]["code"]) == ("conflict", "merge", READY, "merge_conflict")
    assert acts(card) == {"merge": (True, None), "park": (True, None), "scratch": (True, None)}


def test_the_page_has_the_words_of_the_conflict_card_and_the_reconcile_line():
    page = open(os.path.join(HERE, "..", "devtools-stacks", "review-panel", "cards.js"), encoding="utf-8").read()
    for key in ("i_k_conflict", "r_merge_conflict", "tr_reconcile_pending"):
        assert page.count(key + ":") == 2, key


# ------------------------------------------------------------------ 3. a given-up card offers only what works

def test_a_check_green_park_with_no_room_offers_a_clean_start_a_split_an_edit_or_a_close_and_nothing_dead():
    hold = {"kind": parked.CHECK_GREEN, "reason": "its check is green on the base before any work"}
    out = ib.inbox_answer(tasks_of(row("vbb-editor-responsive-remap-hits-custom-bucket", owner_hold=hold), project=VBB), now=NOW, gates=gates())
    card = out["cards"][0]
    assert card["kind"] == "gaveup" and acts(card) == {"scratch": (True, None), "split": (True, None), "open": (True, None), "close": (True, None)}


def test_clear_is_offered_for_a_park_a_cleared_on_lifts_and_never_for_one_it_does_not():
    for kind in sorted(parked.NO_CLEAR - {"held", "carried", parked.READY}):
        out = ib.inbox_answer(tasks_of(row("t", owner_hold={"kind": kind, "reason": "x"})), now=NOW, gates=gates())
        assert out["cards"] and "clear" not in acts(out["cards"][0]), kind
    out = ib.inbox_answer(tasks_of(row("t", owner_hold={"kind": "empty", "reason": "x"})), now=NOW, gates=gates())
    assert acts(out["cards"][0])["clear"] == (True, None)


def test_a_question_no_room_can_take_on_a_task_with_no_open_file_is_not_a_card():
    from test_panel_inbox import CID_A, ask_of
    rooms = [{"cid": CID_A, "project": "demo", "task": "gone-task", "status": "finished"}]
    out = ib.inbox_answer({}, {CID_A: ask_of()}, rooms, now=NOW, gates=gates(lambda cid: GONE))
    assert out["cards"] == [] and [i["kind"] for i in out["info"]] == ["ask_stale"]


def test_from_a_clean_base_on_a_task_with_no_branch_is_the_plain_start_not_a_refusal(tmp_path):
    projects = tmp_path / "projects"
    (projects / "demo-proj").mkdir(parents=True)
    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects)})
    ok, note = rs.reset_task_branch("demo-proj", "never-had-a-room")
    assert ok is True and "no branch yet" in note


# ------------------------------------------------------------------ 4. the stale mark of a refused heir and the reconcile round

def test_a_merge_conflict_is_owed_a_round_unless_the_room_is_parked_spent_or_answered(monkeypatch):
    from rigcore.review import redgate
    head = "220a48d1e5061424123b448ecd0469c63c2e400f"
    record = {"branch": "task/x-7da63aad", "task": "t", "projects": [PIE], "check_head": head, "test_head": head, "review_verdict": "ok",
              "conflicts": {PIE: {"key": "220a48d:b658c27", "files": ["packages/element/src/pie-editor/tool-panel.ts"], "state": "pending"}}}
    monkeypatch.setattr(redgate._fixbudget, "spent", lambda row, kind: bool(row.get("_spent")))
    assert redgate.round_due(record) is True, "2e79ccc0: a pending entry with no resolver is nobody's"
    assert redgate.round_due(dict(record, task_parked="held")) is False, "47b80640 until its held mark is lifted"
    # 2026-11-03: a round that only reconciles is bounded by redgate.RECONCILE_ROUNDS and its one card, not by the check budget
    assert redgate.round_due(dict(record, _spent=True)) is True
    red = dict(record, check_cmd="npx vitest run x.test.ts", check_green=False, check_line="1 failed", check_excerpt="FAIL x")
    assert redgate.round_due(dict(red, _spent=True)) is False, "a round that also fixes a red check spends the check budget"
    assert redgate.round_due(dict(record, red_gate_told=redgate.red_gate_key(record))) is False
    in_hand = dict(record, conflicts={PIE: dict(record["conflicts"][PIE], rcid="ffff0000")})
    assert redgate.round_due(in_hand) is False, "a resolver works on it"


def test_a_held_mark_is_lifted_once_nothing_holds_a_room_continuing_it(monkeypatch):
    import rigcore.admission as admission
    record = {"task": "vbb-history-undo-orphans-selected-element", "projects": [VBB], "task_parked": admission.HELD_MARK}
    saved = {}
    monkeypatch.setattr(admission, "task_file_state", lambda project, task: ({"id": task}, "---\nid: x\n---\n", False))
    monkeypatch.setattr(admission._parked, "read_parks", lambda folder: {})
    monkeypatch.setattr(admission._parked, "load_rows", lambda folder: [])
    monkeypatch.setattr(admission._records, "update_goal", lambda cid, fn: saved.update(fn(dict(record))))
    asked = []
    monkeypatch.setattr(admission, "task_hold_detail", lambda *a, **k: (asked.append(k.get("continuing")), ("check_green_on_base", "green"))[1])
    assert admission.held_mark_lifted("47b80640", record) is False and saved == {}, "still held: the mark stays"
    assert asked == ["47b80640"], "asked for a room continuing this one, as an heir is"
    monkeypatch.setattr(admission, "task_hold_detail", lambda *a, **k: ("", ""))
    assert admission.held_mark_lifted("47b80640", record) is True and "task_parked" not in saved
    assert admission.held_mark_lifted("47b80640", dict(record, task_parked="ladder")) is False, "only the refused-heir mark"


# ------------------------------------------------------------------ 5. rooms whose task moved on close themselves

def _git(root, *args):
    done = subprocess.run(("git", "-C", str(root)) + args, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _repo(path):
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    _git(path, "config", "user.email", "t@example.com")
    _git(path, "config", "user.name", "t")
    (path / "a.txt").write_text("a\n", encoding="utf-8")
    _git(path, "add", "a.txt")
    _git(path, "commit", "-q", "-m", "a")
    return path


def test_a_tree_holds_work_only_when_a_removal_could_lose_some(tmp_path):
    tree = _repo(tmp_path / "clean")
    assert treekeep.holds_work(str(tree)) is False
    (tree / "node_modules").mkdir()
    (tree / "node_modules" / "x.js").write_text("1", encoding="utf-8")
    assert treekeep.holds_work(str(tree)) is False, "an install is not work"
    (tree / "a.txt").write_text("changed\n", encoding="utf-8")
    assert treekeep.holds_work(str(tree)) is True
    assert treekeep.holds_work(str(tmp_path / "gone")) is False
    bare = tmp_path / "no-git"
    (bare / "node_modules").mkdir(parents=True)
    assert treekeep.holds_work(str(bare)) is False, "4c60b4f4: a project dir with no .git and nothing in it but an install"
    (bare / "notes.md").write_text("n", encoding="utf-8")
    assert treekeep.holds_work(str(bare)) is True, "files git cannot vouch for are kept"
    assert treekeep.holds_work(str(tree), status=lambda t: (128, "")) is True, "unreadable is work"


def test_the_tree_is_read_with_safe_directory_so_a_tree_of_another_user_is_not_unreadable(tmp_path, monkeypatch):
    tree = _repo(tmp_path / "t")
    seen = []
    real = subprocess.run

    def run(args, **kw):
        seen.append(list(args))
        return real(args, **kw)
    monkeypatch.setattr(subprocess, "run", run)
    assert treekeep.holds_work(str(tree)) is False
    assert seen and seen[0][:3] == ["git", "-c", "safe.directory=*"]


def _closer():
    return conftest._load_module_from_path(os.path.join(HOSTS, "room-superseded-close"), "room_superseded_close_1025", {})


def test_the_sweep_reads_a_rooms_own_tree_through_the_one_rule(tmp_path):
    module = _closer()
    module.PROJECTS_ROOT, module.SEEN = str(tmp_path), "/workspace"
    _repo(tmp_path / ".worktrees" / OLD / "pie-js")
    room = {"tags": {"workdir": "/workspace/.worktrees/%s/pie-js" % OLD}}
    assert module.holds_work(room) is False
    (tmp_path / ".worktrees" / OLD / "pie-js" / "a.txt").write_text("b\n", encoding="utf-8")
    assert module.holds_work(room) is True
    assert module.holds_work({"tags": {"workdir": "/workspace/pie-js"}}) is False, "not a tree of its own"


def test_a_room_whose_task_was_split_into_stages_holds_nothing(tmp_path):
    module = _closer()
    module.PROJECTS_ROOT = str(tmp_path)
    tasks = tmp_path / "components" / "pie-js" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    (tasks / "pie-js-40.md").write_text("---\nid: pie-js-40\nblocked_on: \"split into pie-js-40-s1-a, pie-js-40-s2-b\"\n---\n# x\n", encoding="utf-8")
    (tasks / "pie-js-41.md").write_text("---\nid: pie-js-41\n---\n# x\n", encoding="utf-8")
    room = {"tags": {"project": PIE, "task": "pie-js-40"}}
    assert module.split_why(room) == "the task was split into stages"
    assert module.split_why({"tags": {"project": PIE, "task": "pie-js-41"}}) == ""


def _canvas_room(cid, task, project, status="paused", idle_h=48, created_h=100):
    import datetime
    stamp = lambda h: datetime.datetime.fromtimestamp(NOW - h * 3600, datetime.timezone.utc).isoformat()      # noqa: E731
    return {"id": cid, "execution_status": status, "created_at": stamp(created_h), "updated_at": stamp(idle_h),
            "tags": {"task": task, "project": project, "branch": "task/%s-%s" % (task, cid[:8])}}


def test_rooms_of_a_paused_project_are_left_alone_unless_their_task_is_done(monkeypatch):
    rooms = [_canvas_room("a1fa90f1-0000-4000-8000-000000000001", "kontrl-api-41", "kontrl", created_h=170),
             _canvas_room("fb821caa-0000-4000-8000-000000000002", "kontrl-api-41", "kontrl", created_h=150),
             _canvas_room("cd6f0ac8-0000-4000-8000-000000000003", "pie-js-32-s2", PIE, created_h=120),
             _canvas_room("60a051e6-0000-4000-8000-000000000004", "pie-js-32-s2", PIE, created_h=110)]
    paused = lambda project: project == "kontrl"                                                               # noqa: E731
    closed, _skipped = sup.run(rooms, {}, NOW, 24, lambda r: False, lambda cid: [], paused=paused)
    assert [c[0] for c in closed] == ["cd6f0ac8"], "the older kontrl attempt waits for the owner's resume"
    notes, gone = [], []
    monkeypatch.setattr(sup._records, "card_record_outcome", lambda cid, *a: notes.append((cid, a)))
    done = lambda room: "the task file is under docs/TASKS/done/" if room["tags"]["task"] == "kontrl-api-41" else ""   # noqa: E731
    ended, _skipped = sup.run_stale(rooms, {}, NOW, 24, done, {"pie-js-32-s2": "60a051e6"}, set(), lambda r: False, gone.append, apply=True,
                                    paused=paused)
    assert {e[0] for e in ended} == {"a1fa90f1", "fb821caa", "cd6f0ac8"}, "a done task has nothing to resume; an open one is superseded"
    note = dict(notes)["cd6f0ac8-0000-4000-8000-000000000003"][2]
    assert "task/pie-js-32-s2-cd6f0ac8" in note, "the note names the branch the room leaves"


def test_continue_reads_the_tree_of_a_component_room_where_it_stands(tmp_path, monkeypatch):
    """d793857c / 6d1c6ec6: the panel read `<tree>/components/vue-edit-form-inputs` (the project) instead of `<tree>/vue-edit-form-inputs` (its
    leaf), so "continue" said "its tree ... is gone" on rooms whose tree stood."""
    import types
    from rigcore.panel import roomadmission as ra
    held = {"worktree": "/workspace/.worktrees/" + OUT_OF_STEPS, "projects": [EFI], "task": "efi-api-server-errors-channel"}
    monkeypatch.setattr(ra, "_legacy_panel", types.SimpleNamespace(_rigcore_records=types.SimpleNamespace(peek_goal=lambda cid, folder: held),
                                                                   SNAP_DIR=str(tmp_path / "snap"), PROJECTS_ROOT=str(tmp_path)))
    monkeypatch.setattr(ra._config, "canvas_to_host", lambda path, root=None: str(tmp_path) + path[len("/workspace"):])
    leaf = tmp_path / ".worktrees" / OUT_OF_STEPS / "vue-edit-form-inputs"
    leaf.mkdir(parents=True)
    assert ra.room_run_check(OUT_OF_STEPS, {}, False)[0] == "no_tree", "no .git link: really gone"
    (leaf / ".git").write_text("gitdir: /x\n", encoding="utf-8")
    assert ra.room_run_check(OUT_OF_STEPS, {}, False) == ("", ""), "the leaf holds the checkout: the room may run"
