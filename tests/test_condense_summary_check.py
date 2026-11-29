"""rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers.

After a condensation the bridge judges the summary against the room's own records (`common.summarycheck`): the task id and the
DONE WHEN check verbatim, the task branch, the open plan items. What is missing goes back in the one message
`goal_after_condense` already sends (no second nudge). A room whose summary kept everything gets the reminder as before.
"""
import conftest  # noqa: F401
import rigcore.common.prompts as prompts
import rigcore.common.summarycheck as sc
from rigcore.supervise import nudges

CHECK = "npx vitest run src/__tests__/a.spec.js"
BLOCK = prompts.task_block({"task": "pie-js-32-s2-cache", "title": "Cache the lower stack", "check": CHECK, "acceptance": "x",
                            "files": ["src/document.ts"], "app": "pie-js", "worktree": "22514e8d"})
BRANCH = "task/pie-js-32-filter-entries-rec-22514e8d"
GOOD = ("USER_CONTEXT: see TASK_VERBATIM\nTASK_VERBATIM: TASK pie-js-32-s2-cache: Cache the lower stack\n"
        'DONE WHEN: run_unit_spec(app="pie-js", spec="src/__tests__/a.spec.js", worktree="22514e8d")\n'
        "BRANCH: %s\nPENDING: make the cache key change when the lower objects change; delete the trace test" % BRANCH)
ITEMS = ["Make the cache key change when lower objects change", "Delete the trace test"]


def _facts(**more):
    return sc.block_facts(BLOCK, more.pop("branch", BRANCH), more.pop("items", ITEMS))


def test_the_facts_are_read_from_the_task_block_the_rig_wrote():
    facts = _facts()
    assert facts["task"] == "pie-js-32-s2-cache" and facts["task_line"].startswith("TASK pie-js-32-s2-cache: Cache")
    assert facts["check"].startswith("DONE WHEN:") and "run_unit_spec(" in facts["check"]
    assert facts["anchors"] == ["src/__tests__/a.spec.js"], "the app and the tree are on every call, they identify nothing"
    assert facts["check"].count("\n") <= 2 and "FILES:" not in facts["check"]
    assert sc.block_facts("TASK: tidy the readme", "", [])["task"] == "", "a chat task has no id and no check to keep"


def test_a_summary_that_kept_everything_loses_nothing():
    assert sc.lost(GOOD, _facts()) == {}


def test_a_summary_that_rephrased_the_task_id_loses_the_id_and_gives_back_the_task_line():
    drifted = GOOD.replace("pie-js-32-s2-cache", "cache the paint stack")
    gone = sc.lost(drifted, _facts())
    assert list(gone) == ["task"] and gone["task"][0].startswith("TASK pie-js-32-s2-cache: Cache the lower stack")


def test_the_check_is_kept_when_its_spec_is_named_even_without_the_directories_and_lost_when_it_is_not():
    assert sc.lost(GOOD.replace("src/__tests__/a.spec.js", "a.spec.js"), _facts()) == {}
    gone = sc.lost(GOOD.replace("src/__tests__/a.spec.js", "the unit test"), _facts())
    assert list(gone) == ["check"] and "run_unit_spec(" in gone["check"][0]


def test_a_dropped_branch_is_lost_and_an_abbreviated_one_is_too():
    assert list(sc.lost(GOOD.replace(BRANCH, "task/pie-js-32"), _facts())) == ["branch"]


def test_open_items_count_as_kept_when_most_of_their_words_survive():
    reworded = GOOD.replace("delete the trace test", "remove trace test files")
    assert sc.lost(reworded, _facts()) == {}, "two of the three words of 'Delete the trace test' remain"
    gone = sc.lost(GOOD.replace("; delete the trace test", ""), _facts())
    assert gone == {"items": ["Delete the trace test"]}


def test_no_record_means_nothing_to_miss():
    assert sc.lost("", sc.block_facts("TASK: only words", "", [])) == {}
    assert sc.lost("anything", {}) == {}


def test_the_tracker_gives_the_items_that_are_not_done_from_the_last_plan_call():
    def call(*tasks):
        return {"kind": "ActionEvent", "tool_name": "task_tracker",
                "action": {"command": "plan", "task_list": [{"title": t, "status": s} for t, s in tasks]}}
    evs = [call(("old", "todo")), {"kind": "MessageEvent"}, call(("fix key", "done"), ("trace test", "in_progress"), ("run spec", "todo"))]
    assert sc.tracker_items(evs) == ["trace test", "run spec"]
    assert sc.tracker_items([{"kind": "MessageEvent"}]) == []
    assert sc.open_lines("- [x] a\n- [ ] b one\n  - [ ] c two\nnot a box") == ["b one", "c two"]


def test_the_message_names_what_is_lost_and_restores_it_in_the_order_of_the_task_block():
    gone = {"items": ["a b"], "task": ["TASK x: y"], "branch": [BRANCH]}
    assert sc.lost_names(gone) == "the task id, the task branch and open plan items"
    text = sc.restore_text(gone)
    assert text.index("TASK x: y") < text.index("Task branch: " + BRANCH) < text.index("- [ ] a b")
    assert sc.restore_text({}) == "" and sc.lost_names({}) == ""


# ---- goal_after_condense: one message, built from the room's records -------------------------------------------------------------

class Room:
    def __init__(self, monkeypatch, summary, row=None, items=None):
        self.sent, self.stage = [], {"task_text": BLOCK}
        row = {"task": "pie-js-32-s2-cache", "branch": BRANCH, "projects": ["components/pie-js"]} if row is None else row
        monkeypatch.setattr(nudges._records, "_stage", lambda key: self.stage)
        monkeypatch.setattr(nudges._records, "_set_stage", lambda key, **kw: self.stage.update(kw))
        monkeypatch.setattr(nudges._records, "recall_goal", lambda cid: row)
        monkeypatch.setattr(nudges._records, "row_projects", lambda r: ["components/pie-js"])
        monkeypatch.setattr(nudges._records, "task_root", lambda cid, project: "/workspace/.worktrees/22514e8d/pie-js")
        self.reads = []
        monkeypatch.setattr(nudges._records, "read_file", lambda cid, path: (self.reads.append(path), ("\n".join("- [ ] " + i for i in (items or [])), None))[1])
        monkeypatch.setattr(nudges._check, "task_block_for", lambda cid, r=None, worktree=None: BLOCK)
        monkeypatch.setattr(nudges._room, "inject", lambda key, cid, text: self.sent.append(text) or True)
        self.evs = [{"kind": "MessageEvent", "source": "user", "timestamp": "t0"},
                    {"kind": "Condensation", "timestamp": "t1", "summary": summary}]


def test_a_summary_that_lost_the_id_and_the_branch_is_corrected_in_the_one_message(monkeypatch):
    stage_goal = "Continue the task."                                   # the goal text has none of the facts
    room = Room(monkeypatch, "USER_CONTEXT: cache things\nPENDING: none", items=["Repair paint cache invalidation"])
    room.stage["task_text"] = stage_goal
    assert nudges.goal_after_condense("k", "c0ffee", room.evs) is True
    assert len(room.sent) == 1, "no second nudge"
    text = room.sent[0]
    assert stage_goal in text and "lost: the task id, the DONE WHEN check, the task branch and open plan items" in text
    assert "TASK pie-js-32-s2-cache: Cache the lower stack" in text and 'spec="src/__tests__/a.spec.js"' in text
    assert "Task branch: " + BRANCH in text and "- [ ] Repair paint cache invalidation" in text
    assert room.reads == ["/workspace/.worktrees/22514e8d/pie-js/%s" % prompts.plan_path("pie-js-32-s2-cache")]
    assert room.stage["goal_pin_at"] == "t1"
    assert nudges.goal_after_condense("k", "c0ffee", room.evs) is False, "once per condensation"


def test_a_good_summary_gets_the_plain_reminder(monkeypatch):
    room = Room(monkeypatch, GOOD, items=ITEMS)
    assert nudges.goal_after_condense("k", "c0ffee", room.evs) is True
    assert "lost:" not in room.sent[0] and "The task has not changed" in room.sent[0]


def test_what_the_reminder_already_carries_is_not_said_twice(monkeypatch):
    room = Room(monkeypatch, "USER_CONTEXT: x", items=[])
    nudges.goal_after_condense("k", "c0ffee", room.evs)                 # the goal is the whole task block
    text = room.sent[0]
    assert text.count("TASK pie-js-32-s2-cache: Cache the lower stack") == 1
    assert "lost: the task branch" in text and "the task id" not in text


def test_a_broken_record_does_not_stop_the_reminder(monkeypatch):
    room = Room(monkeypatch, "USER_CONTEXT: x")
    monkeypatch.setattr(nudges._check, "task_block_for", lambda *a, **k: 1 / 0)
    assert nudges.goal_after_condense("k", "c0ffee", room.evs) is True
    assert len(room.sent) == 1 and "lost:" not in room.sent[0]


# ---- rig/condense-summary-eval.py: the offline comparison, on a fixture conversation ----------------------------------------------

def _eval_module():
    import importlib.util
    import os
    path = os.path.join(conftest.REPO_ROOT, "rig", "condense-summary-eval.py")
    spec = importlib.util.spec_from_file_location("condense_summary_eval", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _view(path, call, stamp):
    return {"kind": "ActionEvent", "tool_name": "file_editor", "tool_call_id": call, "timestamp": stamp,
            "action": {"command": "view", "path": path}}


def _write_conversation(folder, summary):
    import json
    import os
    brief = "TASK: " + BLOCK + "\nTask branch: `task/old-one-aaaa1111`. Task branch: `%s`. It is checked out in your tree." % BRANCH
    plan = "Here is cat -n:\n     1\t# plan\n     2\t- [ ] Repair paint cache invalidation\n     3\t- [x] done thing"
    events = [
        {"kind": "MessageEvent", "source": "user", "timestamp": "2026-10-18T01:00:00",
         "llm_message": {"content": [{"type": "text", "text": brief}]}},
        _view("/w/src/document.ts", "c1", "2026-10-18T01:01:00"),
        _view("/w/docs/plans/PLAN-pie-js-32-s2-cache.md", "c2", "2026-10-18T01:02:00"),
        {"kind": "ObservationEvent", "tool_name": "file_editor", "tool_call_id": "c2", "timestamp": "2026-10-18T01:02:01",
         "observation": {"content": [{"text": plan}]}},
        _view("/w/src/helpers.ts", "c3", "2026-10-18T01:03:00"),
        {"timestamp": "2026-10-18T01:04:00", "summary": summary, "llm_response_id": "chatcmpl-1", "kind": "Condensation"},   # kind last, as on disk
        _view("/w/src/document.ts", "c4", "2026-10-18T01:05:00"),
        _view("/w/src/helpers.ts", "c5", "2026-10-18T01:06:00"),
    ]
    os.makedirs(os.path.join(folder, "events"))
    for n, e in enumerate(events):
        with open(os.path.join(folder, "events", "event-%05d-x.json" % n), "w") as fh:
            json.dump(e, fh)


def test_the_offline_comparison_scores_a_summary_by_model_against_what_the_room_did_next(tmp_path):
    ev = _eval_module()
    checker = ev.load_summarycheck(sc.__file__)
    folder = str(tmp_path / "abcdef12345")
    _write_conversation(folder, "USER_CONTEXT: cache things\nCURRENT_STATE: on %s, read document.ts" % BRANCH)
    assert ev.has_condensation(folder + "/events/event-00005-x.json") and not ev.has_condensation(folder + "/events/event-00001-x.json")
    models = tmp_path / "models.tsv"
    models.write_text("chatcmpl-1\tnvidia_nim/vendor/weak-model\tcondense\n")
    row, = ev.score_conversation(folder, ev.read_models(str(models)), checker, 25)
    assert row["model"] == "vendor/weak-model" and row["group"] == "condense" and row["conversation"] == "abcdef12"
    assert row["drift"] is True and row["check_lost"] is True, "no task id, no spec in that summary"
    assert row["branch_lost"] is False, "the summary names the current branch (an older one in the brief does not count against it)"
    assert row["items"] == 1 and row["items_kept"] < 1, "the plan file's one open item, as the room last saw it, is not in the summary"
    assert row["needed_files"] == 2 and row["files_lost"] == 1 and row["lost_names"] == ["helpers.ts"]
