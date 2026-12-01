"""rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes.

Every fix round used to set `objective = previous objective + "---" + this round`, and a panel room's record
started empty, so 54 of 54 fix-round records on 109 began with `---` and held 4 stacked rounds (median; max 22,821
chars) and no task. The hand-over heir, the clean-round note and the unclosed-items goal were built from it too.

Now the goal is the task block (TASK / task file / DONE WHEN as ServerKit calls / FILES / plan file) plus this
round's items, replacing the last goal. The tests drive the real `take_reviews` through the bridge.
"""
import json
import os

import conftest
import pytest
from rigcore.common.prompts import plan_path

TASK = "vicus-prod-47"
CID = "8d7a5ef7-d7cf-431d-a7a5-5ecb77d351b4"
TREE = "/workspace/.worktrees/%s/vicus" % CID
TASK_FILE = ("---\nid: vicus-prod-47\nacceptance: \"the tariff page shows the yearly price\"\n"
             "check: php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php\n"
             "files: app/Http/Controllers/TariffController.php, resources/views/tariff.blade.php\n---\n\n"
             "# The tariff page shows the yearly price\n\nBody.\n")
OLD_STACK = ("\n\n---\n\nThe review has looked at this branch and is asking for changes. This is not a new task - "
             "the same one, plus:\n\nROUND-ONE-ITEM app/a.php:3\n\nOrder: first a reply...\n\n---\n\n"
             "Рев'ю подивилось цю гілку й просить правок. Це не нова задача - те саме, плюс:\n\n"
             "ROUND-TWO-ITEM app/b.php:9 `git rm` PLAN.md\n")


@pytest.fixture
def room(tmp_path):
    b, router = conftest.load_bridge(tmp_path, env={"REVIEW_DIR": str(tmp_path / "reviews")})
    sent = {"goals": [], "messages": [], "bash": []}

    def bash(body):
        sent["bash"].append(body["command"])
        if "docs/TASKS/%s.md" % TASK in body["command"]:
            return {"stdout": TASK_FILE}
        return {"stdout": ""}
    router.routes["oh_post:/bash/execute_bash_command"] = bash
    router.routes["oh_get:/conversations/" + CID] = lambda **kw: {"workspace": {"working_dir": TREE},
                                                                 "tags": {"source": "panel-dispatch"},
                                                                 "hook_config": {"pre_tool_use": [{"matcher": "*"}]}}
    b.set_goal = lambda cid, objective, iterations=None: sent["goals"].append(objective) or True
    b.send_message = lambda cid, text: sent["messages"].append(text)
    b.say_conv = lambda cid, text: None
    return b, sent, tmp_path


def _deliver(b, tmp_path, note, branch="task/vicus-vicus-prod-47-8d7a5ef7"):
    os.makedirs(str(tmp_path / "reviews"), exist_ok=True)
    with open(str(tmp_path / "reviews" / ("%s.json" % CID)), "w", encoding="utf-8") as handle:
        json.dump({"cid": CID, "branch": branch, "comments": [], "note": note}, handle)
    assert b.take_reviews() == 1


def test_round_three_states_the_task_and_holds_neither_earlier_round(room):
    b, sent, tmp_path = room
    b.save_goal(CID, {"objective": OLD_STACK.strip(), "task": TASK, "projects": ["vicus"],
                      "branch": "task/vicus-vicus-prod-47-8d7a5ef7", "worktree": "/workspace/.worktrees/%s" % CID})
    _deliver(b, tmp_path, "1. major app/c.php:12 - ROUND-THREE-ITEM -> fix it")
    goal = sent["goals"][-1]
    assert goal.startswith("TASK vicus-prod-47: The tariff page shows the yearly price.")
    assert "Task file: %s/docs/TASKS/vicus-prod-47.md." % TREE in goal
    assert ('DONE WHEN: these calls are green:\n  run_tests(app="vicus", filter="TariffCheckoutContractTest", '
            'worktree="8d7a5ef7")') in goal
    assert "FILES: app/Http/Controllers/TariffController.php, resources/views/tariff.blade.php" in goal
    assert "Plan file: %s." % plan_path(TASK) in goal
    assert "ROUND-THREE-ITEM" in goal
    assert "ROUND-ONE-ITEM" not in goal and "ROUND-TWO-ITEM" not in goal and "---" not in goal
    assert goal.rstrip().endswith("Then run DONE WHEN, then call submit_task_outcome_v2.")
    assert len(goal) <= 3000
    row = b.recall_goal(CID)
    assert row["objective"] == goal and row["task_block"].startswith("TASK vicus-prod-47")


def test_each_round_replaces_the_last_one(room):
    b, sent, tmp_path = room
    # `auto_fix_round` counts the review round when it writes the file, before `take_reviews` consumes it.
    b.save_goal(CID, {"task": TASK, "projects": ["vicus"], "branch": "task/x", "worktree": "/w/%s" % CID,
                      "rounds_split": 1, "auto_fix_rounds": 1})
    _deliver(b, tmp_path, "1. major a.php:1 - FIRST")
    b.update_goal(CID, lambda row: row.update(auto_fix_rounds=2) or row)
    _deliver(b, tmp_path, "1. major b.php:2 - SECOND")
    first, second = sent["goals"][-2:]
    assert "FIRST" in first and "FIRST" not in second and "SECOND" in second
    assert "Round 1 of" in first and "Round 2 of" in second
    assert b.recall_goal(CID)["fix_goals"] == 2


def test_an_old_stacked_record_with_no_task_finds_it_through_its_branch(room):
    """Migration: 54 of 54 records began with `---` and only 4 named the task."""
    b, sent, tmp_path = room
    b.save_goal(CID, {"objective": OLD_STACK.strip(), "projects": ["vicus"], "worktree": "/w/%s" % CID,
                      "branch": "task/vicus-vicus-prod-47-8d7a5ef7"})
    _deliver(b, tmp_path, "1. major a.php:1 - NOW")
    goal = sent["goals"][-1]
    assert goal.startswith("TASK vicus-prod-47:") and "ROUND-TWO-ITEM" not in goal
    assert b.recall_goal(CID)["task"] == TASK


def test_a_chat_task_with_no_task_file_keeps_its_own_text_across_rounds(room):
    b, sent, tmp_path = room
    b.save_goal(CID, {"objective": "Make the export button download a CSV", "projects": ["kontrl"],
                      "branch": "task/kontrl-export-8d7a5ef7"})
    _deliver(b, tmp_path, "1. major a.php:1 - ITEM-ONE")
    _deliver(b, tmp_path, "1. major a.php:2 - ITEM-TWO")
    goal = sent["goals"][-1]
    assert goal.startswith("TASK: Make the export button download a CSV")
    assert "ITEM-ONE" not in goal and "ITEM-TWO" in goal
    assert b.recall_goal(CID)["task_text"] == "Make the export button download a CSV"


def test_the_panel_line_comments_are_numbered_items(room):
    b, sent, tmp_path = room
    b.save_goal(CID, {"task": TASK, "projects": ["vicus"], "branch": "task/x", "worktree": "/w/%s" % CID})
    with open(_mk(tmp_path), "w", encoding="utf-8") as handle:
        json.dump({"cid": CID, "branch": "task/x", "note": "",
                   "comments": [{"file": "app/a.php", "line": 3, "text": "wrong   total"},
                                {"file": "app/b.php", "line": 9, "side": "old", "text": "restore it"}]}, handle)
    b.take_reviews()
    goal = sent["goals"][-1]
    assert "1. app/a.php:3 - wrong total\n2. app/b.php:9 (deleted line) - restore it" in goal


def _mk(tmp_path):
    os.makedirs(str(tmp_path / "reviews"), exist_ok=True)
    return str(tmp_path / "reviews" / ("%s.json" % CID))


def test_the_fix_round_is_the_cycles_one_message(room):
    b, sent, tmp_path = room
    b.save_goal(CID, {"task": TASK, "projects": ["vicus"], "branch": "task/x", "worktree": "/w/%s" % CID})
    _deliver(b, tmp_path, "1. major a.php:1 - X")
    assert b.spoke_recently(b.binding_key_for(CID), CID)
    assert b.inject(b.binding_key_for(CID) or "", CID, "a hint") is False


def test_successor_texts_start_from_the_task_block_not_the_objective(room):
    b, sent, tmp_path = room
    import rigcore.common.handover_note as N
    import rigcore.common.prompts as P
    import rigcore.gate.check as C
    row = {"objective": OLD_STACK.strip(), "task": TASK, "projects": ["vicus"], "branch": "task/x",
           "worktree": "/w/%s" % CID}
    b.save_goal(CID, row)
    block = C.task_block_for(CID, b.recall_goal(CID), worktree=P.WORKTREE_SLOT)
    assert 'worktree="%s"' % P.WORKTREE_SLOT in block and "Task file: docs/TASKS/vicus-prod-47.md." in block
    note = N.render_note(dict(row, task_block=block), [], branch="task/x")
    assert "## Task\nTASK vicus-prod-47:" in note and "ROUND-ONE-ITEM" not in note
    system, user = N.build_prompt(dict(row, task_block=block), [])
    assert user.startswith("TASK vicus-prod-47:") and "ROUND-TWO-ITEM" not in user
    assert b.task_objective(row) == ""                       # nothing but stacked rounds: no task text
    assert b.task_objective({"objective": "Do X" + OLD_STACK}) == "Do X"
    note = b.tr("unclosed_items_note", b.task_objective(dict(row, task_block=block)), "\n\n", 2)
    assert note.startswith("TASK vicus-prod-47:") and "ROUND-ONE-ITEM" not in note


def test_a_heirs_slot_becomes_its_own_tree_key_when_it_is_created(tmp_path):
    """`dispatch.start_conversation` fills `WORKTREE_SLOT` with the new room's own key before anything is sent."""
    b, router = conftest.load_bridge(tmp_path)
    import rigcore.common.prompts as P
    created = []
    router.routes["oh_post:/conversations"] = lambda body: created.append(body) or {}
    b.canvas_agent_settings = lambda *a, **kw: {}
    b.canvas_hooks = lambda: {"pre_tool_use": [{"matcher": "*", "hooks": [{"type": "command", "command": "x"}]}]}
    b.start_conversation("DONE WHEN: run_tests(app=\"vicus\", worktree=\"%s\")" % P.WORKTREE_SLOT,
                         title="t", force=True, needs_claim=False)
    (body,) = created
    text = body["initial_message"]["content"][0]["text"]
    assert P.WORKTREE_SLOT not in text and 'worktree="%s")' % body["conversation_id"][:8] in text
