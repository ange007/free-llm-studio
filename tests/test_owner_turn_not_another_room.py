"""The owner's turn, not another room's (measured 2026-10-06, 48 h: 538M prompt tokens, 14k calls, zero merges).

1. A failing branch is not handed on: pie-js-24-s15 went through 11 heirs on one branch, every review said "restore
   sticker-object.ts to base", the red line "97 failed | 471 passed" repeated, nobody restored anything.
2. At most `MAX_HEIRS` handovers per task.
3. The heir's FIRST message is the brief (task, open findings with file:line, red line, branch state) - not an outbox note.
4. A task whose branch is green, review-approved and unmerged gets no new attempt; its merge card is raised once more.
5. A base that cannot run the task's check holds the task before a room is spent on it.
6. `project.level` of an unlisted project is `off`; the install step records `auto-review` for the two library projects.

The handover tests drive the real `maybe_auto_handover` against the scratch repository of
test_ceiling_handover_keeps_one_branch (real git, the stand-in for the canvas's bash).
"""
import importlib.util
import json
import os
import subprocess
import sys
import time

import conftest
import pytest
from rigcore.common import parked
from test_ceiling_handover_keeps_one_branch import _base_row, _env, _p, _scratch, _wire_common

RED_A = "Tests  97 failed | 471 passed (568) Duration 12.31s"
RED_B = "Tests  97 failed | 471 passed (568) Duration 9.80s"
FINDING = {"where": "src/sticker-object.ts:41", "what": "restore sticker-object.ts to the base", "severity": "blocker"}


# ------------------------------------------------------------------ the rules, with no I/O

def test_a_red_line_is_the_same_failure_when_only_its_clock_differs():
    assert parked.red_signature(RED_A) == parked.red_signature(RED_B) != ""
    assert parked.red_signature("Tests  96 failed | 472 passed (568)") != parked.red_signature(RED_A), "another failing set"


def test_two_last_rooms_with_one_red_line_or_one_blocker_park_and_two_that_differ_do_not():
    red = {"test_green": False, "test_line": RED_A, "test_head": "h1"}
    assert parked.should_park([dict(red), dict(red, test_line=RED_B)])[0] == "same_red"
    assert parked.should_park([dict(red), dict(red, test_line="Tests  3 failed | 5 passed")]) is None
    assert parked.should_park([dict(red, test_green=True), dict(red, test_green=True)]) is None, "green is not a red line"
    other = {"where": "src/other.ts:9", "what": "something else", "severity": "blocker"}
    own = {"review_verdict": "changes"}
    same = parked.should_park([{"review_findings": [FINDING]}, dict(own, review_findings=[dict(FINDING, where="src/sticker-object.ts:77")])])
    assert same and same[0] == "same_blocker", "the same file and finding, another line"
    assert parked.should_park([{"review_findings": [FINDING]}, dict(own, review_findings=[other])]) is None
    assert parked.should_park([{"review_findings": [FINDING]}, dict(own, review_findings=[dict(FINDING, severity="minor")])]) is None


def test_a_red_line_the_branch_head_moved_between_is_work_not_a_repeat():
    red = {"test_green": False, "test_line": RED_A}
    assert parked.should_park([dict(red, test_head="h1"), dict(red, test_head="h2")]) is None
    assert parked.should_park([dict(red), dict(red)]) is None, "no head recorded: not provably the same branch"


def test_the_red_line_of_the_base_itself_is_not_the_rooms_failure(monkeypatch):
    # 2026-11-03: the base's failures are the per-head base-failures store (`gate.basered.base_failures`), not `base-red.json` (nothing wrote it)
    basered = importlib.import_module("rigcore.gate.basered")
    line = "libs/@foundation: base-state: Tests: 1 passed (1) · 3 test files failed to load"
    said = importlib.import_module("test_gate_red_only_where_base_is_red")._vitest([("src/a.test.ts", "adds"), ("src/b.test.ts", "subs")])
    ids = importlib.import_module("rigcore.actions.result").failing_ids(said)
    assert ids, "a report the runner's parser reads"
    red = {"test_green": False, "test_line": line, "test_head": "h1", "test_fail_excerpt": said}
    assert parked.should_park([dict(red), dict(red)])[0] == "same_red", "with nothing known of the base it is a repeat"
    stores = {"broken": {"state": "red", "ids": {}, "broken": "base-state/x.ts:1 boom", "head": "b" * 40},
              "same": {"state": "red", "ids": dict(ids), "head": "b" * 40},
              "other": {"state": "red", "ids": {"src/c.test.ts > mul": 1}, "head": "b" * 40}, "green": {"state": "green", "ids": {}}}
    for name, expect in (("broken", None), ("same", None), ("other", "same_red"), ("green", "same_red")):
        monkeypatch.setattr(basered, "base_failures", lambda project, head="", n=name: stores[n])
        got = parked.should_park([dict(red), dict(red)], lambda row: basered.is_base_red("libs/@foundation", row))
        assert (got or [None])[0] == expect, name
    monkeypatch.setattr(basered, "base_failures", lambda project, head="": stores["broken"])
    assert not basered.is_base_red("libs/@foundation", dict(red, test_line="Tests 9 failed", test_fail_excerpt="")), "another red line is still the rooms' own"
    assert not hasattr(parked, "read_base_red") and not hasattr(parked, "BASE_FILE"), "the store nothing wrote is gone"


def test_findings_carried_to_a_clean_round_heir_are_not_its_own_review():
    heir = {"review_findings": [FINDING], "created": "2026-10-06T10:00:00.000000Z",
            "review_rounds_history": [{"round": 1, "at": 1000.0}]}
    before = {"review_findings": [FINDING], "review_verdict": "changes"}
    assert parked.has_own_review(heir) is False
    assert parked.should_park([before, heir]) is None, "the carried findings made 'the same blocker' by construction"
    assert parked.has_own_review(dict(heir, review_verdict="changes")) is True
    later = dict(heir, review_rounds_history=[{"round": 2, "at": 4102444800.0}])
    assert parked.has_own_review(later) is True and parked.should_park([before, later])[0] == "same_blocker"


def test_a_merge_gate_that_said_no_is_not_a_branch_waiting_for_the_owner():
    ready = {"test_green": True, "review_ok": True, "merge_asked": True}
    assert parked.waits_for_merge(dict(ready, merge_ok=True)) is True
    assert parked.waits_for_merge(dict(ready, merge_ok=False)) is False, "junk files, no green run, the room says blocked"
    assert parked.waits_for_merge(ready) is True, "no gate answer yet: the facts it is made of"


def test_the_handover_count_has_the_right_ukrainian_plural():
    assert [parked.handovers_word(n) for n in (1, 2, 4, 5, 11, 21, 22)] == [
        "передачу справ", "передачі справ", "передачі справ", "передач справ", "передач справ", "передачу справ", "передачі справ"]
    import rigcore.common.handover_note as note
    assert "-1" not in note.heir_sections([], "task/x", -1) and "missing" in note.heir_sections([], "task/x", -1)
    assert "3 commits ahead" in note.heir_sections([], "task/x", 3)


def test_the_fourth_room_of_a_task_is_not_an_heir_and_the_count_survives_a_swept_record():
    rooms = [{"test_green": False, "test_line": "Tests %d failed" % n} for n in range(4)]
    assert parked.should_park(rooms[:3]) is None, "two handovers so far"
    assert parked.should_park(rooms)[0] == "heir_cap", "three handovers already"
    assert parked.should_park([{"handovers": 3}])[0] == "heir_cap", "predecessors swept: the carried count still says so"


def test_the_chain_follows_inherit_of_oldest_first_and_stops_on_a_cycle_or_a_missing_record():
    rows = {"c": {"inherit_of": "b", "n": 3}, "b": {"inherit_of": "a", "n": 2}, "a": {"inherit_of": "c", "n": 1}}
    assert [r["n"] for r in parked.chain_of("c", rows.get)] == [1, 2, 3]
    assert parked.chain_of("zz", rows.get) == [] and parked.chain_of("", rows.get) == []


def test_a_park_is_written_once_and_the_owners_cleared_on_lifts_it(tmp_path):
    assert parked.park(str(tmp_path), "libs/x", "t-1", "same_red", "why", "abcd1234", "task/b", now=100.0) is True
    assert parked.park(str(tmp_path), "libs/x", "t-1", "same_red", "again", "abcd1234", "task/b", now=900.0) is False, "same room: first time kept"
    entry = parked.read_parks(str(tmp_path))["libs/x/t-1"]
    assert entry["at"] == 100.0 and entry["kind"] == "same_red"
    assert parked.lifted(entry, None) is False and parked.lifted(entry, 99.0) is False and parked.lifted(entry, 100.0) is True
    # another room parks the same task later: the owner's old cleared_on (dated 100.0) cannot lift the new park
    assert parked.park(str(tmp_path), "libs/x", "t-1", "heir_cap", "later", "zzzz1111", "task/b", now=900.0) is True
    again = parked.read_parks(str(tmp_path))["libs/x/t-1"]
    assert again["at"] == 900.0 and again["cid"] == "zzzz1111" and parked.lifted(again, 100.0) is False


def test_parks_written_at_once_are_all_kept(tmp_path):
    import threading
    threads = [threading.Thread(target=parked.park, args=(str(tmp_path), "p", "t-%d" % n, "same_red", "w", "cid%05d" % n, "b")) for n in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(parked.read_parks(str(tmp_path))) == 12, "a read-modify-write without a lock loses entries"


# ------------------------------------------------------------------ rules 1 and 2: the bridge does not hand a failing branch on

def _handover(tmp_path, chain, whole=False, **row_extra):
    """The real `maybe_auto_handover` for the newest room of `chain` (oldest first: each row's `inherit_of` is the one before).
    Returns (module, newest cid, scratch, the texts start_conversation was asked for). `whole`: the task file says `run_whole`, so the
    splitter cannot cut it (the owner's turn, as before 2026-10-24); otherwise the room stops when asked (the canvas says `paused`)."""
    scratch = _scratch(tmp_path)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    cids = ["room-%d" % i for i in range(len(chain))]
    cid = cids[-1]
    _wire_common(module, router, scratch, cid, "heir-1")
    router.routes["oh_get:/conversations/%s" % cid] = dict(router.routes["oh_get:/conversations/%s" % cid], execution_status="paused")
    if whole:
        task_file = scratch["canvas_root"] / scratch["project"] / "docs" / "TASKS" / "fix-thing.md"
        task_file.write_text("---\nid: fix-thing\nrun_whole: 2026-10-24 by owner\n---\n# a task\n", encoding="utf-8")
    asked = []

    def start(text, **kw):
        asked.append(text)
        return {"id": "heir-1"}

    module.start_conversation = start
    module.second_ceiling_reached = lambda c, row: ("600 головних викликів (>= 600)", "age")
    for i, extra in enumerate(chain):
        row = dict(_base_row(scratch), test_head="h1")
        row.update(extra)
        if i:
            row["inherit_of"] = cids[i - 1]
        if i == len(chain) - 1:
            row.update(row_extra)
        module.save_goal(cids[i], row)
    return module, cid, scratch, asked


def test_two_rooms_ending_on_the_same_red_line_are_not_followed_by_a_third_the_task_is_cut_smaller(tmp_path):
    module, cid, scratch, asked = _handover(tmp_path, [{"test_line": RED_A}, {"test_line": RED_B}])
    released = []
    module.release_claims = lambda c: released.append(c) or []
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert asked == [], "an heir was created on a branch that fails the same way"
    assert released == [cid], "the ended room lets go of its project claim"
    row = module.recall_goal(cid)
    state = row["ladder_state"]
    assert (state["rung"], state["by"]) == ("split", "repeat") and state.get("told"), "the dispatcher cuts it smaller: the owner is not asked"
    assert not row.get("task_parked") and not row.get("handed_over") and row.get("ceiling_cut"), "a failed attempt, not a park"
    assert parked.read_parks(module.SNAP_DIR) == {}
    # and the next pass does not try again
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None and asked == []


def test_two_rooms_ending_on_the_same_red_line_of_a_task_the_splitter_cannot_cut_park_it_for_the_owner(tmp_path):
    module, cid, scratch, asked = _handover(tmp_path, [{"test_line": RED_A}, {"test_line": RED_B}], whole=True)
    released = []
    module.release_claims = lambda c: released.append(c) or []
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert asked == [] and released == [cid]
    row = module.recall_goal(cid)
    assert row["task_parked"] == "same_red" and not row.get("handed_over")
    entry = parked.read_parks(module.SNAP_DIR)["%s/fix-thing" % scratch["project"]]
    assert entry["kind"] == "same_red" and entry["branch"] == scratch["branch"] and entry["cid"] == cid[:8]
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None and asked == []


def test_a_red_line_that_is_the_bases_own_does_not_park_the_task(tmp_path, monkeypatch):
    line = "demo-proj: base-state: Tests: 1 passed (1) · 3 test files failed to load"
    module, cid, scratch, asked = _handover(tmp_path, [{"test_line": line}, {"test_line": line}])
    basered = importlib.import_module("rigcore.gate.basered")
    monkeypatch.setattr(basered, "base_failures", lambda project, head="": {"state": "red", "ids": {}, "broken": "base-state/x.ts:1 boom"}
                        if project == scratch["project"] else {})
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") == "heir-1"
    assert not module.recall_goal(cid).get("task_parked")


def test_two_reviews_naming_the_same_blocker_park_the_task_whatever_the_red_line_says(tmp_path):
    module, cid, scratch, asked = _handover(
        tmp_path, [{"test_line": "Tests 5 failed", "review_findings": [FINDING]},
                   {"test_line": "Tests 9 failed", "review_verdict": "changes", "review_findings": [dict(FINDING, where="src/sticker-object.ts:50")],
                    # a landed verdict always writes its round: an heir's own review is a round made after the heir (a bare verdict is the predecessor's)
                    "review_rounds_history": [{"round": 1, "at": 4102444800.0, "verdict": "changes"}]}])
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    row = module.recall_goal(cid)
    assert asked == [] and row["ladder_state"]["rung"] == "split" and "src/sticker-object.ts" in row["ladder_state"]["why"] and not row.get("task_parked")


def test_a_task_that_already_had_three_handovers_gets_no_fourth(tmp_path):
    chain = [{"test_line": "Tests %d failed" % (n + 1)} for n in range(4)]
    module, cid, scratch, asked = _handover(tmp_path, chain, whole=True)
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert asked == [] and module.recall_goal(cid)["task_parked"] == "heir_cap"
    module, cid, scratch, asked = _handover(tmp_path / "cut", chain)
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert asked == [] and module.recall_goal(cid)["ladder_state"]["rung"] == "split", "a task that can be cut is cut smaller instead"


def test_a_failing_branch_that_changes_between_rooms_still_gets_its_heir(tmp_path):
    module, cid, scratch, asked = _handover(tmp_path, [{"test_line": "Tests 9 failed"}, {"test_line": "Tests 4 failed"}])
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") == "heir-1"
    assert len(asked) == 1 and not module.recall_goal(cid).get("task_parked")
    assert module.recall_goal("heir-1")["handovers"] == 1, "the count rides to the heir"


def test_a_parked_room_gets_no_fix_round_and_frees_its_place(tmp_path):
    import rigcore.common.handover_hold as hold
    assert hold.ready({"task_parked": "same_red"}, time.time()) == (False, "parked")
    module, router = conftest.load_bridge(tmp_path)
    import rigcore.review.escalate as escalate
    import rigcore.review.fixround as fixround
    assert fixround.auto_fix_round("x", {"task_parked": "same_red", "branch": "b", "projects": ["p"]}) is False
    assert escalate.escalate_implementer("x", {"task_parked": "same_red", "branch": "b", "test_green": False}) is False


# ------------------------------------------------------------------ rule 3: the heir's first message is the brief

def test_the_heirs_first_message_carries_the_task_the_findings_the_red_line_and_the_branch_state(tmp_path):
    module, cid, scratch, asked = _handover(
        tmp_path, [{"test_line": "Tests 9 failed", "review_findings": [FINDING]}],
        test_line="Tests  97 failed | 471 passed (568)", review_findings=[FINDING, dict(FINDING, where="src/sticker-tool.ts:7", what="restore sticker-tool.ts")])
    module.branch_load = lambda project, branch: 2          # the scratch project is not under the canvas root: say what git would
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") == "heir-1"
    (text,) = asked
    assert "fix the thing" in text, "the task"
    assert "src/sticker-object.ts:41 - restore sticker-object.ts to the base" in text and "src/sticker-tool.ts:7" in text, "the findings"
    assert "97 failed" in text, "the red line"
    assert scratch["branch"] in text and "ahead of the base" in text, "the branch state"
    assert text.index("fix the thing") < text.index("sticker-object.ts:41"), "the task comes first"


def _native_room(tmp_path, monkeypatch, projects, tools_profile=None):
    """`start_conversation` for a person's room in a native tree, with every call it makes recorded in order."""
    module, router = conftest.load_bridge(tmp_path)
    calls = []
    router.routes["oh_get:/agent-profiles"] = {"profiles": []}
    router.routes["oh_post:/conversations"] = lambda body: calls.append(("create", body)) or {"id": body["conversation_id"]}
    module.canvas_agent_settings = lambda *a, **kw: {"llm": {}}
    module.canvas_hooks = lambda: {"pre_tool_use": []}
    module.oh_patch = lambda path, body: None
    module.canvas_working_dir = lambda p: "/workspace"
    module.worktree_rebase_to_local = lambda *a, **kw: (False, "")
    module.worktree_brief = lambda *a, **kw: "BRIEF"
    module.main_chat = lambda: None
    module.send_message = lambda cid, text: calls.append(("message", text))
    for name in ("push_secrets", "arm_conversation", "snapshot_tree", "set_goal", "remember_goal"):
        setattr(module, name, lambda *a, **kw: None)
    module.room_key_for = lambda cid: ""
    import rigcore.common.config as config
    monkeypatch.setattr(config, "NATIVE_WORKTREE", True, raising=False)
    return module, calls


def test_the_outbox_hint_never_reaches_a_native_room_before_its_assignment(tmp_path, monkeypatch):
    module, calls = _native_room(tmp_path, monkeypatch, ["demo"])
    module.start_conversation("THE ASSIGNMENT", title="t", projects=["demo"], force=True, needs_claim=False)
    messages = [c[1] for c in calls if c[0] == "message"]
    assert messages, "no message at all"
    assert "THE ASSIGNMENT" in messages[0], "the first message is the assignment, not the outbox note: %r" % messages[0][:80]
    assert "outbox" in messages[0], "the hint rides along in the same message"
    assert len(messages) == 1, "and is not a second message that starts a second run"


# ------------------------------------------------------------------ rule 4: a green, reviewed, unmerged branch gets no new attempt

def _goals(tmp_path, *rows):
    folder = tmp_path / "goals"
    folder.mkdir(exist_ok=True)
    for i, row in enumerate(rows):
        (folder / ("room%d.goal.json" % i)).write_text(json.dumps(row), encoding="utf-8")
    return str(folder)


READY = {"task": "poster-gen-01", "project": "components/poster-gen", "branch": "task/poster-gen-01-aa11", "test_green": True,
         "review_ok": True, "merge_asked": True, "merge_ok": True}
TASK_ROW = {"id": "poster-gen-01", "boxes": 0, "todo": 0, "words": 50, "severity": "major", "room": None, "age": 1}


def _task_file(tmp_path, project, task, extra=""):
    path = tmp_path / "projects" / project / "docs" / "TASKS"
    path.mkdir(parents=True, exist_ok=True)
    (path / (task + ".md")).write_text("---\nid: %s\nseverity: major\n%sacceptance: \"it works\"\n---\n\n# t\n" % (task, extra), encoding="utf-8")


def _dispatcher(autodispatch, tmp_path, *rows):
    ad = autodispatch
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    ad.GOAL_DIR = _goals(tmp_path, *rows)
    ad._RUN_READ.clear()
    _task_file(tmp_path, "components/poster-gen", "poster-gen-01")
    return ad


def test_the_dispatcher_holds_a_task_whose_branch_is_green_reviewed_and_unmerged(autodispatch, tmp_path):
    ad = _dispatcher(autodispatch, tmp_path, READY)
    ok, why, category = ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})
    assert ok is False and category == "other" and "waits for the owner's merge" in why
    assert ad.hold_code(why) == "ready_unmerged"
    import rigcore.panel.holds as holds
    assert holds.line("ready_unmerged", why) and "ready_unmerged" in holds.UNBLOCK


@pytest.mark.parametrize("change", [{"merged": True}, {"review_ok": False, "merge_ok": False}, {"parked": "task/poster-gen-01-aa11"},
                                    {"merge_ok": False}, {"handed_over": "heir"}, {"task_parked": "same_red"},
                                    {"superseded_by": "x"}, {"task": "another-task"}])
def test_a_branch_that_is_merged_unreviewed_declined_or_another_tasks_holds_nothing(autodispatch, tmp_path, change):
    ad = _dispatcher(autodispatch, tmp_path, dict(READY, **change))
    assert ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})[0] is True


def test_a_merge_recorded_on_a_sibling_room_of_the_branch_ends_the_wait(autodispatch, tmp_path):
    ad = _dispatcher(autodispatch, tmp_path, READY, dict(READY, merged=True, merge_ok=False))
    assert ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})[0] is True


def test_the_dispatcher_holds_a_parked_task_until_the_owner_dates_a_cleared_on(autodispatch, tmp_path):
    ad = _dispatcher(autodispatch, tmp_path)
    parked.park(ad.GOAL_DIR, "components/poster-gen", "poster-gen-01", "same_red", "same red", "abcd1234", "task/b", now=time.time() - 3600)
    ad._RUN_READ.clear()
    ok, why, _category = ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})
    assert ok is False and "parked for the owner" in why and ad.hold_code(why) == "task_parked"
    import rigcore.panel.holds as holds
    assert holds.line("task_parked", why) and "task_parked" in holds.UNBLOCK
    _task_file(tmp_path, "components/poster-gen", "poster-gen-01", "cleared_on: %s\n" % time.strftime("%Y-%m-%d", time.gmtime()))
    assert ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})[0] is True


def test_a_parked_room_stops_holding_its_project(autodispatch, tmp_path):
    ad = autodispatch
    ad.GOAL_DIR = _goals(tmp_path, {"task_parked": "same_red"})
    assert ad.room_still_holds({"cid": "room0", "status": "paused", "last_step": time.time()}) is False


def test_the_merge_card_is_raised_once_more_after_the_owner_stayed_silent(tmp_path):
    module, router = conftest.load_bridge(tmp_path)
    asked = []
    module.ask_merge = lambda cid, projects, branch, title: asked.append((cid, branch))
    gate = [True]
    module.publish_merge_gate = lambda cid: gate[0]
    row = dict(READY, projects=["components/poster-gen"], title="t", merge_asked_at=time.time() - 7 * 3600)
    module.save_goal("roomaaaa-1", row)
    gate[0] = False
    assert module.maybe_reraise_merge_card("roomaaaa-1") is False and asked == [], "the gate, asked afresh, says no: no card"
    gate[0] = True
    module.save_goal("roomhand-9", dict(row, branch="task/h", handed_over="heir"))
    module.save_goal("roompark-8", dict(row, branch="task/p", task_parked="same_red"))
    assert not module.maybe_reraise_merge_card("roomhand-9") and not module.maybe_reraise_merge_card("roompark-8")
    assert module.maybe_reraise_merge_card("roomaaaa-1") is True and asked == [("roomaaaa-1", READY["branch"])]
    assert module.maybe_reraise_merge_card("roomaaaa-1") is False, "once per branch"
    module.save_goal("roombbbb-2", dict(row, branch="task/other", merge_asked_at=time.time() - 3600))
    assert module.maybe_reraise_merge_card("roombbbb-2") is False and len(asked) == 1, "asked an hour ago: the owner has not been silent"
    module.save_goal("roomcccc-3", dict(row, branch="task/third", merged=True))
    assert module.maybe_reraise_merge_card("roomcccc-3") is False


# ------------------------------------------------------------------ rule 5: a base that cannot run the check holds the task

SUITE_RED = {"exit_code": 1, "output": " FAIL base-state/a.test.ts\n FAIL base-state/b.test.ts\n FAIL base-state/c.test.ts\n"
                                       " Test Files  3 failed (3)\n      Tests  no tests"}
SUITE_GREEN = {"exit_code": 0, "output": " Test Files  9 passed (9)\n      Tests  40 passed (40)"}


class _Sk:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, tool, args, timeout=0):
        self.calls.append((tool, args))
        return self.answers[min(len(self.calls) - 1, len(self.answers) - 1)] if self.answers else None


def _suite_repo(tmp_path, project="libs/@foundation"):
    root = tmp_path / "projects" / project
    root.mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({"scripts": {"test": "vitest run", "build": "vite build"}, "devDependencies": {"vitest": "1"}}), encoding="utf-8")
    (root / "vitest.config.ts").write_text("export default {}\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "a.ts").write_text("x\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
        subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + args, check=True, capture_output=True)
    return str(root)


def _onbase():
    import importlib
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module("rigcore.onbase")


TASK_TEXT = "---\nid: s1\nproject: x\nseverity: major\nfiles: src/a.ts\ncheck: npm test\nacceptance: \"it works\"\n---\n\n# s1\n"


def test_a_bare_suite_that_is_red_on_the_base_holds_the_task_and_a_green_one_does_not(tmp_path):
    onbase = _onbase()
    root = _suite_repo(tmp_path)
    onbase._serverkit.sk_call = _Sk(SUITE_RED)
    cache = {}
    code, why, mark = onbase.dispatch_verdict("libs/@foundation", root, TASK_TEXT, cache, True)
    assert code == "check_base_unrunnable" and "cannot run on the base" in why and "3 test files failed" in why and mark == ""
    again = onbase.dispatch_verdict("libs/@foundation", root, TASK_TEXT, cache, False)
    assert again[0] == "check_base_unrunnable", "a dry pass reads the cached verdict"
    onbase._serverkit.sk_call = _Sk(SUITE_GREEN)
    assert onbase.dispatch_verdict("libs/@foundation", root, TASK_TEXT, {}, True) == ("", "", "regression")
    unreachable = _Sk(None)
    onbase._serverkit.sk_call = unreachable
    assert onbase.dispatch_verdict("libs/@foundation", root, TASK_TEXT, {}, True)[0] == "", "a run the rig could not make holds nothing"


def test_a_task_that_fixes_the_red_base_is_not_held_by_it(tmp_path):
    onbase = _onbase()
    root = _suite_repo(tmp_path)
    sk = _Sk(SUITE_RED)
    onbase._serverkit.sk_call = sk
    fixing = TASK_TEXT.replace("check: npm test\n", "check: npm test\ncheck_expect: red\n")
    assert onbase.dispatch_verdict("libs/@foundation", root, fixing, {}, True) == ("", "", "regression")
    assert sk.calls == [], "no run is spent on a base the task declares red"


def test_a_base_suite_run_is_cut_below_the_unit_timeout_and_one_a_tick(tmp_path):
    onbase = _onbase()
    root = _suite_repo(tmp_path)
    sk = _Sk(SUITE_GREEN)
    onbase._serverkit.sk_call = sk
    assert onbase.SUITE_TIMEOUT_S < 420, "rig-autodispatch.service TimeoutStartSec=420"
    onbase.limit_suite_runs(1)
    other = TASK_TEXT.replace("check: npm test", "check: npm run build")
    onbase.dispatch_verdict("libs/@foundation", root, TASK_TEXT, {}, True)
    onbase.dispatch_verdict("libs/@foundation", root, other, {}, True)
    assert len(sk.calls) == 1, "the second suite waits for the next tick"
    assert sk.calls[0][1]["timeout"] == onbase.SUITE_TIMEOUT_S


def test_the_dispatcher_names_the_unrunnable_base_with_a_code_the_panel_words(autodispatch, tmp_path):
    ad = autodispatch
    root = _suite_repo(tmp_path)
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    ad.GOAL_DIR = _goals(tmp_path)
    ad._RUN_READ.clear()
    (tmp_path / "projects" / "libs/@foundation" / "docs" / "TASKS").mkdir(parents=True)
    (tmp_path / "projects" / "libs/@foundation" / "docs" / "TASKS" / "s1.md").write_text(TASK_TEXT, encoding="utf-8")
    ad.rig_onbase._serverkit.sk_call = _Sk(SUITE_RED)
    state = {}
    entry = (0, "libs/@foundation", {"id": "s1"})
    ad._LAST.clear()
    assert ad.check_on_base(entry, state, True) is False
    held = ad._LAST["held"][0]
    assert held["code"] == "check_base_unrunnable"
    import rigcore.panel.holds as holds
    assert holds.line("check_base_unrunnable", held["why"]) and "check_base_unrunnable" in holds.UNBLOCK


# ------------------------------------------------------------------ rule 6: the owner's projects only

def test_an_unlisted_project_is_off_for_the_dispatcher_only_and_a_listed_one_keeps_its_level():
    settings = conftest.registry()
    assert settings.dispatch_level("components/poster-gen", {}) == "off", "unlisted: the dispatcher starts nothing there"
    assert settings.dispatch_level("vicus", {"vicus": "auto-merge", "libs/@foundation": "auto-review"}) == "auto-merge"
    assert settings.dispatch_level("libs/@foundation", {"vicus": "auto-merge", "libs/@foundation": "auto-review"}) == "auto-review"
    assert settings.dispatch_level("x", {"x": {"parallel_rooms": 2}}) == "auto-review", "listed with no level of its own: the default"
    assert settings.dispatch_level("components/poster-gen", {"components/poster-gen": "off"}) == "off"
    # everything else about a room someone started by hand is as it always was
    assert settings.BY_KEY["project.level"].default == "auto-review"
    assert settings.get("project.level", "components/poster-gen") == "auto-review"
    assert settings.project_entry("nobody-listed", {})[0] == "auto-review"


def test_a_room_started_by_hand_in_an_unlisted_project_keeps_its_fix_rounds_and_sweeps(tmp_path):
    module, router = conftest.load_bridge(tmp_path)
    assert module.project_policy(["components/poster-gen"]) == "auto-review"
    assert module.project_policy([]) == "auto-review", "a chat room with no project too"


def test_the_dispatcher_opens_no_room_in_a_project_that_is_off_and_still_serves_a_listed_one(autodispatch, tmp_path, monkeypatch):
    ad = autodispatch
    # The projects root is the test's own, not the host's /mnt/mega: components/poster-gen is a real one-commit repository here, so the gate under
    # test (`project.level`) is reached on any machine (rig/local-test has no /mnt/mega); libs/php-foundation is absent, as it always was in this test.
    import rigcore.dispatcher.knobs as knobs
    root = tmp_path / "projects"
    poster = root / "components" / "poster-gen"
    poster.mkdir(parents=True)
    for cmd in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"]):
        subprocess.run(["git", "-C", str(poster)] + cmd, check=True, capture_output=True)
    monkeypatch.setattr(knobs, "PROJECTS_ROOT", str(root))
    why = ad.project_usable("components/poster-gen", {}, {}, {}, {})
    assert why[0] is False and "automation is off" in why[1] and ad.hold_code(why[1]) == "project_off"
    import rigcore.panel.holds as holds
    assert holds.line("project_off", why[1]) and "project_off" in holds.UNBLOCK
    listed = ad.project_usable("libs/php-foundation", {}, {}, {}, {"libs/php-foundation": "auto-review"})
    assert "automation is off" not in listed[1], "a listed project passes that gate (here it stops at its missing git repository)"


INSTALL = os.path.join(conftest.REPO_ROOT, "rig", "owner-projects-level-2026-10-06.py")


def _install(tmp_path, store, *args):
    return subprocess.run([sys.executable, INSTALL, "--store", str(store)] + list(args), capture_output=True, text=True)


def test_the_install_step_records_auto_review_for_the_two_libraries_idempotently(tmp_path):
    store = tmp_path / "settings.json"
    live = {"projects": {"components/pie-js": "auto-merge", "kontrl": "auto-merge", "vicus": "auto-merge", "components/poster-gen": "off"},
            "dispatch.mode": "on"}
    store.write_text(json.dumps(live), encoding="utf-8")
    dry = _install(tmp_path, store)
    assert dry.returncode == 0 and "dry run" in dry.stdout and json.loads(store.read_text(encoding="utf-8")) == live, "a dry run writes nothing"
    done = _install(tmp_path, store, "--apply")
    assert done.returncode == 0 and "written" in done.stdout
    after = json.loads(store.read_text(encoding="utf-8"))
    assert after["projects"]["libs/@foundation"] == "auto-review" and after["projects"]["libs/php-foundation"] == "auto-review"
    assert {k: v for k, v in after["projects"].items() if k not in ("libs/@foundation", "libs/php-foundation")} == live["projects"]
    assert after["dispatch.mode"] == "on", "nothing else in the store moves"
    assert (tmp_path / "settings.json.bak-owner-projects-level-2026-10-06").exists()
    again = _install(tmp_path, store, "--apply")
    assert "already installed" in again.stdout and json.loads(store.read_text(encoding="utf-8")) == after
    store.write_text(json.dumps({"projects": {"libs/@foundation": {"level": "auto-merge", "parallel_rooms": 2}}}), encoding="utf-8")
    kept = _install(tmp_path, store, "--apply")
    assert json.loads(store.read_text(encoding="utf-8"))["projects"]["libs/@foundation"] == {"level": "auto-merge", "parallel_rooms": 2}
    assert json.loads(store.read_text(encoding="utf-8"))["projects"]["libs/php-foundation"] == "auto-review" and kept.returncode == 0
