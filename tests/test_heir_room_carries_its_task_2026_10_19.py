"""rig-merge-2026-10-19-a-heir-room-merges-with-no-task-and-the-task-stays-open.

pie-js-40, 2026-10-18: room 6a396b94, the heir of a4094f83, had `task_of` and `inherit_of` and no `task`. Its merge named no task, so the task file
was never moved to `done/`, the dispatcher kept the task open and two more rooms were spent on work already on the base. Proved here, against real
git repositories (the helpers of `test_git_finish_branch_safe_merge`):

* an heir resolves its task from the rooms it continues (`roomtask.of_room`), and the heir `_hand_over` makes carries it;
* a merge whose record has no `task` but whose ancestor has one moves that task file to `done/` and writes the task into the ledger line;
* a task room (branch `task/...`) that no record and no canvas tag names is refused by name, with the branch and the base untouched, on both doors;
* `merge-crosscheck --leftovers` (`rigcore.merge.leftovers`) lists merged rooms whose task file is still open, an heir's included.
"""
import json
import re

import conftest
import pytest
import rigcore.common.mergecode as mergecode
import test_git_finish_branch_safe_merge as base
from test_heir_own_ladder import rig  # noqa: F401  (the fixture: the real `_hand_over` with the canvas and git sides stubbed)

@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    """An earlier test of the same worker that ran a host tool can leave /usr/local/lib/free-llm at the front of `sys.path` (CT 109 holds an
    installed rigcore there), and `load_bridge` would import THAT rigcore, which has no `roomtask`: this checkout's path goes first again."""
    conftest._reassert_rigcore_path_priority()


SLUG = "demo-a-fix-the-thing"
ANCESTOR = "a4094f83-ab11-402a-b2f5-b56ac2e82d82"
HEIR = "6a396b94-1902-498d-8cb5-14643001f722"


def _heir_row(scratch, **extra):
    """What the live heir's record looked like: lineage keys, a branch, a project - and no `task`."""
    return dict(base._base_row(scratch), inherit_of=ANCESTOR, task_of=ANCESTOR, handovers=1, **extra)


def _commit_task_file(scratch, slug=SLUG):
    root = scratch["project_root"]
    path = root / "docs" / "TASKS" / (slug + ".md")
    path.parent.mkdir(parents=True, exist_ok=True)
    base._write(path, "---\nid: %s\nproject: demo-proj\nseverity: minor\nacceptance: \"it works\"\n---\n\n# %s\n" % (slug, slug))
    base._git(root, "add", "docs/TASKS/%s.md" % slug)
    base._git(root, "commit", "-q", "-m", "task: %s" % slug)


def _ledger(monkeypatch, tmp_path):
    import rigcore.merge.finish as finish
    monkeypatch.setattr(finish._config, "MERGE_LEDGER", str(tmp_path / "merges.jsonl"))
    return str(tmp_path / "merges.jsonl")


# ---------------------------------------------------------------------------------------------------- the lineage reads the task
def test_an_heir_with_no_task_reads_it_from_the_room_it_continues(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.roomtask as roomtask
    module.save_goal(ANCESTOR, {"task": SLUG, "projects": ["demo-proj"]})
    module.save_goal(HEIR, {"inherit_of": ANCESTOR, "task_of": ANCESTOR, "projects": ["demo-proj"]})
    assert roomtask.of_room(HEIR) == SLUG
    assert roomtask.of_room(HEIR, {"inherit_of": ANCESTOR}) == SLUG, "a record the caller holds is read as given"
    grandchild = "cccccccc-0000-0000-0000-000000000000"
    module.save_goal(grandchild, {"inherit_of": HEIR, "projects": ["demo-proj"]})
    assert roomtask.of_room(grandchild) == SLUG, "an heir of an heir: the whole lineage is read"


def test_a_lineage_with_no_task_or_with_a_cycle_ends_empty(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.roomtask as roomtask
    module.save_goal("aaaa0000", {"inherit_of": "bbbb0000"})
    module.save_goal("bbbb0000", {"inherit_of": "aaaa0000"})
    assert roomtask.of_room("aaaa0000") == "" and roomtask.of_room("") == "" and roomtask.of_room("no-such-room") == ""


def test_the_refusal_names_the_room_and_only_a_task_room_is_refused(tmp_path):
    module, router = conftest.load_bridge(tmp_path)
    import rigcore.roomtask as roomtask
    router.routes["oh_get:/conversations/" + HEIR] = {"tags": {}}
    row = {"branch": "task/demo-proj-x-6a396b94", "inherit_of": "gone0000"}
    text = roomtask.merge_refusal(HEIR, row, row["branch"])
    assert HEIR[:8] in text and row["branch"] in text and "task:" in text
    assert roomtask.merge_refusal(HEIR, {"branch": "feature/by-hand"}, "feature/by-hand") == "", "a room with no task file is no task room"
    router.routes["oh_get:/conversations/" + HEIR] = {"tags": {"task": SLUG}}
    assert roomtask.merge_refusal(HEIR, row, row["branch"]) == "", "the canvas tag still names it"


# ---------------------------------------------------------------------------------------------------- the heir record
def test_the_heir_a_hand_over_makes_carries_the_task_of_the_lineage(rig, monkeypatch):    # noqa: F811
    layers, store = rig
    import rigcore.handover as H
    store["rows"]["grand"] = {"task": SLUG, "projects": ["demo"], "branch": "task/x"}
    store["rows"]["pred"] = {"inherit_of": "grand", "projects": ["demo"], "branch": "task/x", "created": "2026-10-17T20:00:00Z"}
    monkeypatch.setattr(H._dispatch, "task_of_room", lambda cid, row: "")      # the start path found nothing: the heir record must still get it
    monkeypatch.setattr(H._roomtask._records, "peek_goal", lambda cid, snap_dir=None: store["rows"].get(cid))
    heir = store["hand"]("pred", "heir-1", "code")
    assert heir["task"] == SLUG and heir["inherit_of"] == "pred"


# ---------------------------------------------------------------------------------------------------- the merge
def test_an_heir_merge_moves_the_task_file_to_done_and_names_the_task(tmp_path, monkeypatch):
    scratch = base._scratch(tmp_path)
    _commit_task_file(scratch)
    module, router = conftest.load_bridge(tmp_path, env=base._env(scratch))
    ledger = _ledger(monkeypatch, tmp_path)
    base._wire(module, router, scratch, HEIR)
    router.routes["oh_get:/conversations/%s" % HEIR] = {"tags": {}}          # the canvas tag names nothing: only the records can
    module.save_goal(ANCESTOR, {"task": SLUG, "projects": [scratch["project"]]})
    module.save_goal(HEIR, _heir_row(scratch))

    results = module.git_finish_branch(HEIR, [scratch["project"]], scratch["branch"], "demo fix", source="auto")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    root = scratch["project_root"]
    assert (root / "docs" / "TASKS" / "done" / (SLUG + ".md")).exists(), "the task file is in done/"
    assert not (root / "docs" / "TASKS" / (SLUG + ".md")).exists()
    assert "file: %s merged, task moved to done/" % SLUG in base._git(root, "log", "-1", "--format=%B")      # the squashed commit carries the close line
    done_text = (root / "docs" / "TASKS" / "done" / (SLUG + ".md")).read_text(encoding="utf-8")
    assert HEIR[:8] in done_text and ANCESTOR[:8] in done_text, "the outcome note names the heir and the room it continues"
    [line] = [json.loads(ln) for ln in open(ledger, encoding="utf-8") if ln.strip()]
    assert line["task"] == SLUG and line["path"] == "auto"


def test_a_task_room_that_names_no_task_is_refused_by_name_and_nothing_moves(tmp_path, monkeypatch):
    scratch = base._scratch(tmp_path)
    _commit_task_file(scratch)
    module, router = conftest.load_bridge(tmp_path, env=base._env(scratch))
    _ledger(monkeypatch, tmp_path)
    base._wire(module, router, scratch, HEIR)
    router.routes["oh_get:/conversations/%s" % HEIR] = {"tags": {}}          # the canvas tag names nothing: only the records can
    module.save_goal(HEIR, _heir_row(scratch))                      # its ancestor's record is gone, and the canvas tag says nothing
    master_before = base._git(scratch["project_root"], "rev-parse", "master").strip()

    results = module.git_finish_branch(HEIR, [scratch["project"]], scratch["branch"], "demo fix", source="auto")

    import rigcore.roomtask as roomtask
    assert [(p, s) for p, s, _d in results] == [(scratch["project"], roomtask.NO_TASK)], results
    assert HEIR[:8] in results[0][2] and scratch["branch"] in results[0][2]
    assert base._git(scratch["project_root"], "rev-parse", "master").strip() == master_before
    assert scratch["branch"] in base._git(scratch["project_root"], "branch", "--list", "task/*")
    assert (scratch["project_root"] / "docs" / "TASKS" / (SLUG + ".md")).exists()
    import rigcore.decide as decide
    assert HEIR[:8] in decide.merge_unblock(scratch["project"], results[0][1], results[0][2]), "the owner's card names the room"


def test_the_conflict_patch_door_refuses_the_same_room(tmp_path, monkeypatch):
    scratch = base._scratch(tmp_path)
    module, router = conftest.load_bridge(tmp_path, env=base._env(scratch))
    base._wire(module, router, scratch, HEIR)
    router.routes["oh_get:/conversations/%s" % HEIR] = {"tags": {}}          # the canvas tag names nothing: only the records can
    import rigcore.merge.conflicts as conflicts
    monkeypatch.setattr(conflicts._policy, "merge_allowed", lambda cid: (True, "green"))
    module.save_goal(HEIR, _heir_row(scratch))
    ok, detail, sha = conflicts.apply_conflict_patch(HEIR, scratch["project"], scratch["branch"], {"key": "a:b"}, "demo")
    assert ok is False and sha is None and HEIR[:8] in detail


# ---------------------------------------------------------------------------------------------------- the sweep of what was left
def test_the_leftover_check_lists_merged_rooms_whose_task_file_is_still_open(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.merge.leftovers as leftovers
    store = {
        ANCESTOR: {"task": SLUG, "projects": ["demo"], "merged_git": True, "merged_commit": "e3344c3"},
        HEIR: {"inherit_of": ANCESTOR, "projects": ["demo"], "merged": True, "branch": "task/demo-x-6a396b94"},
        "dddd0000": {"task": "demo-closed", "projects": ["demo"], "merged": True},
        "eeee0000": {"projects": ["demo"], "merged": True, "branch": "task/demo-y-eeee0000"},         # a task room naming no task at all
        "ffff0000": {"task": "demo-unmerged", "projects": ["demo"]},
        "9999aaaa": {"task": "demo-review", "projects": ["demo"], "review_of": ANCESTOR, "merged": True},
    }
    monkeypatch.setattr(leftovers._records, "peek_goal", lambda cid, snap_dir=None: store.get(cid))
    opened = {SLUG, "demo-unmerged", "demo-review"}

    def run(script):
        slug = re.search(r"; S=(\S+)", script).group(1)
        return "TASKFILE:open\n" if slug in opened else "TASKFILE:done\n"

    ledger = [{"cid": HEIR[:8], "project": "demo", "task": "", "at": 1792319400.0}]
    found, unnamed = leftovers.leftovers(store, ledger, lambda project: "/r/" + project, run, lambda root: "BASE=main\n")
    assert [(f["project"], f["task"]) for f in found] == [("demo", SLUG)]
    assert sorted(found[0]["rooms"]) == sorted([ANCESTOR[:8], HEIR[:8]]) and found[0]["commit"] == "e3344c3" and found[0]["at"] == 1792319400.0
    assert unnamed == [{"cid": "eeee0000", "project": "demo", "branch": "task/demo-y-eeee0000"}]
