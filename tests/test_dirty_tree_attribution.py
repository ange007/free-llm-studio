"""An uncommitted change in a project's main tree says who made it, and a machine's leftover resolves itself
(rig-bridge-2026-10-08-uncommitted-changes-say-who-made-them).

Live case, 2026-10-08, vicus: two ready rooms were refused with "злиття торкається файлів, які ти змінив і не
закомітив: ..." although the owner never touches that project. The two files were staged in the main tree with
exactly the bytes of room 46776e81's own branch. The gate assumed every uncommitted file was the owner's.

Real throwaway git repositories and a real `bash`, driven through `git_finish_branch` and `owner_merge_overlap`
the same way `test_git_finish_branch_safe_merge.py` does - a stub would not exercise the one thing at risk, which
is whether content is ever lost.
"""
import importlib
import os
from datetime import datetime, timedelta

import conftest
import rigcore.common.mergecode as mergecode
from test_git_finish_branch_safe_merge import (_base_row, _env, _git, _p, _real_bash, _scratch, _write)

ROOM_EDIT = "shared ONE CHANGED\nshared two\nshared three\n"        # exactly what `_scratch`'s branch commits
OTHER_EDIT = "shared one, edited by somebody else\nshared two\nshared three\n"


def _setup(tmp_path, cid):
    scratch = _scratch(tmp_path)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash
    router.routes["oh_get:/conversations/%s" % cid] = {"tags": {}}
    module.merge_allowed = lambda cid_: (True, "green (test-forced)")
    row = _base_row(scratch)
    row.update({"task": "fix-the-thing", "created": (datetime.utcnow() - timedelta(minutes=1)).isoformat()})
    module.save_goal(cid, row)
    dirt = importlib.import_module("rigcore.merge.dirt")
    return scratch, module, dirt


def _leftovers(tmp_path, cid):
    folder = tmp_path / "bridge-state" / "reviews" / ("%s.leftovers" % cid)
    return sorted(folder.glob("*.patch")) if folder.exists() else []


def _writers(dirt, scratch, cid, paths):
    return dirt.attribute_dirt(scratch["project"], _p(scratch["project_root"]), paths, cid, scratch["branch"])


# ---- attribution ----------------------------------------------------------------------------------------

def test_content_equal_to_the_merging_branch_is_that_rooms_own_leftover(tmp_path):
    cid = "dirt-attr-own"
    scratch, _module, dirt = _setup(tmp_path, cid)
    _write(scratch["project_root"] / "shared.txt", ROOM_EDIT)
    got = _writers(dirt, scratch, cid, ["shared.txt"])["shared.txt"]
    assert (got["kind"], got["cid"], got["task"]) == ("room", cid, "fix-the-thing")


def test_content_equal_to_another_rooms_branch_names_that_room(tmp_path):
    cid, other = "dirt-attr-main", "dirt-attr-other"
    scratch, module, dirt = _setup(tmp_path, cid)
    other_branch = "task/%s-other-bbbb2222" % scratch["project"]
    other_tree = tmp_path / "other-room" / scratch["project"]
    _git(scratch["project_root"], "worktree", "add", "-b", other_branch, str(other_tree), "master")
    _write(other_tree / "owner-notes.txt", "written by the other room\n")
    _git(other_tree, "add", "owner-notes.txt")
    _git(other_tree, "commit", "-q", "-m", "other room work")
    module.save_goal(other, {"branch": other_branch, "projects": [scratch["project"]], "task": "other-task",
                             "created": datetime.utcnow().isoformat()})
    _write(scratch["project_root"] / "owner-notes.txt", "written by the other room\n")
    got = _writers(dirt, scratch, cid, ["owner-notes.txt"])["owner-notes.txt"]
    assert (got["kind"], got["cid"], got["task"]) == ("room", other, "other-task")


def test_ledger_entry_names_a_tool_or_a_person_and_a_later_write_voids_it(tmp_path):
    cid = "dirt-attr-ledger"
    scratch, _module, dirt = _setup(tmp_path, cid)
    _write(scratch["project_root"] / "shared.txt", OTHER_EDIT)
    _write(scratch["project_root"] / "owner-notes.txt", "by hand\n")
    dirt.record_write(scratch["project"], "shared.txt", "tool", note="project-map")
    dirt.record_write(scratch["project"], "owner-notes.txt", "person", note="editor")
    got = _writers(dirt, scratch, cid, ["shared.txt", "owner-notes.txt"])
    assert got["shared.txt"]["kind"] == "tool"
    assert got["owner-notes.txt"]["kind"] == "person"
    stale = os.path.getmtime(str(scratch["project_root"] / "shared.txt")) + 7200
    os.utime(str(scratch["project_root"] / "shared.txt"), (stale, stale))      # written long after the ledger line
    assert _writers(dirt, scratch, cid, ["shared.txt"])["shared.txt"]["kind"] == "unknown"


def test_nothing_known_is_unknown_never_a_person_and_a_running_room_is_only_a_candidate(tmp_path):
    cid = "dirt-attr-unknown"
    scratch, _module, dirt = _setup(tmp_path, cid)
    _write(scratch["project_root"] / "shared.txt", OTHER_EDIT)
    got = _writers(dirt, scratch, cid, ["shared.txt"])["shared.txt"]
    assert got["kind"] == "unknown"
    assert dirt.resolvable(got, " M") is False


# ---- the gate's sentence, per writer ---------------------------------------------------------------------

def test_gate_sentence_names_each_writer_and_never_calls_unknown_you(tmp_path):
    _scratch_, _module, dirt = _setup(tmp_path, "dirt-say")
    w = {"a.txt": {"kind": "room", "cid": "46776e811abc423b", "task": "cancel-hidden", "why": "", "candidate": ""},
         "b.txt": {"kind": "person", "cid": "", "task": "", "why": "", "candidate": ""},
         "c.txt": {"kind": "tool", "cid": "", "task": "", "why": "", "candidate": ""},
         "d.txt": {"kind": "unknown", "cid": "", "task": "", "why": "", "candidate": "7d08653d3c67"}}
    room = dirt.say_dirt("vicus", w, ["a.txt"])
    assert "46776e81" in room and "cancel-hidden" in room and "a.txt" in room and "ти змінив" not in room
    assert dirt.PERSON_PREFIX in dirt.say_dirt("vicus", w, ["b.txt"])
    assert "інструментом рига" in dirt.say_dirt("vicus", w, ["c.txt"])
    unknown = dirt.say_dirt("vicus", w, ["d.txt"])
    assert "не встановлено" in unknown and "7d08653d" in unknown and "ти змінив" not in unknown


def test_owner_merge_overlap_says_who_and_lets_a_machine_leftover_through(tmp_path):
    cid = "dirt-gate"
    scratch, module, dirt = _setup(tmp_path, cid)
    project = scratch["project"]
    _write(scratch["project_root"] / "shared.txt", OTHER_EDIT)
    ok, why = module.owner_merge_overlap([project], scratch["branch"])
    assert ok is False and "shared.txt" in why and "не встановлено" in why and "ти змінив" not in why
    dirt.record_write(project, "shared.txt", "person", note="editor")
    ok, why = module.owner_merge_overlap([project], scratch["branch"])
    assert ok is False and dirt.PERSON_PREFIX in why
    _write(scratch["project_root"] / "shared.txt", ROOM_EDIT)                    # now it is the room's own bytes
    ok, why = module.owner_merge_overlap([project], scratch["branch"])
    assert ok is True and "shared.txt" in why and "патчем" in why


# ---- resolution ------------------------------------------------------------------------------------------

def test_staged_copy_of_the_rooms_own_branch_is_saved_cleared_and_the_merge_lands(tmp_path):
    """The live shape: the room's own bytes, staged in the main tree."""
    cid = "dirt-live-shape"
    scratch, module, _dirt = _setup(tmp_path, cid)
    root = scratch["project_root"]
    _write(root / "shared.txt", ROOM_EDIT)
    _git(root, "add", "shared.txt")
    assert _git(root, "status", "--porcelain").startswith("M ")

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    assert (root / "shared.txt").read_text(encoding="utf-8") == ROOM_EDIT          # master now carries it
    assert "shared.txt" not in _git(root, "status", "--porcelain")
    patches = _leftovers(tmp_path, cid)
    assert len(patches) == 1
    saved = patches[0].read_text(encoding="utf-8")
    assert "+shared ONE CHANGED" in saved and "-shared one" in saved                # a real, applyable diff
    assert importlib.import_module("rigcore.records").peek_goal(cid)["leftover_patches"][0]["path"] == "shared.txt"


def test_another_rooms_staged_bytes_block_no_one_they_are_saved_under_that_room_and_the_merge_lands(tmp_path):
    """The second live room (7d08653d): the staged bytes are room 46776e81's branch, not the merging room's.
    Measured 2026-10-10: a reviewer's `git checkout <46776e81's branch>` in the main vicus tree rewrote the index
    and the files, and the guard refused only the HEAD move - so master carried another room's staged tree."""
    cid, other = "dirt-live-second", "dirt-live-first"
    scratch, module, _dirt = _setup(tmp_path, cid)
    root = scratch["project_root"]
    other_branch = "task/%s-first-cccc3333" % scratch["project"]
    other_tree = tmp_path / "first-room" / scratch["project"]
    _git(root, "worktree", "add", "-b", other_branch, str(other_tree), "master")
    _write(other_tree / "shared.txt", OTHER_EDIT)
    _git(other_tree, "add", "shared.txt")
    _git(other_tree, "commit", "-q", "-m", "first room work")
    module.save_goal(other, {"branch": other_branch, "projects": [scratch["project"]], "task": "first-task",
                             "created": datetime.utcnow().isoformat()})
    _write(root / "shared.txt", OTHER_EDIT)
    _git(root, "add", "shared.txt")

    ok, why = module.owner_merge_overlap([scratch["project"]], scratch["branch"])
    assert ok is True and "патчем" in why, why

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    assert (root / "shared.txt").read_text(encoding="utf-8") == ROOM_EDIT
    assert _leftovers(tmp_path, cid) == []
    saved = _leftovers(tmp_path, other)
    assert len(saved) == 1 and "+shared one, edited by somebody else" in saved[0].read_text(encoding="utf-8")
    assert _git(other_tree, "rev-parse", "HEAD").strip() == _git(root, "rev-parse", other_branch).strip()


def test_a_rooms_leftover_that_differs_from_its_branch_is_saved_in_full_before_it_goes(tmp_path):
    cid = "dirt-differs"
    scratch, module, dirt = _setup(tmp_path, cid)
    root = scratch["project_root"]
    _write(root / "shared.txt", OTHER_EDIT)
    dirt.record_write(scratch["project"], "shared.txt", "room", cid=cid, task="fix-the-thing", note="room wrote outside its tree")

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    patches = _leftovers(tmp_path, cid)
    assert len(patches) == 1 and "+shared one, edited by somebody else" in patches[0].read_text(encoding="utf-8")


def test_a_person_change_still_blocks_with_the_file_and_the_reason_and_nothing_is_touched(tmp_path):
    cid = "dirt-person"
    scratch, module, dirt = _setup(tmp_path, cid)
    root = scratch["project_root"]
    _write(root / "shared.txt", OTHER_EDIT)
    dirt.record_write(scratch["project"], "shared.txt", "person", note="editor")
    master_before = _git(root, "rev-parse", "master").strip()

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    (project, state, detail), = results
    assert state == mergecode.OVERLAP and "shared.txt" in detail and dirt.PERSON_PREFIX in detail
    assert _git(root, "rev-parse", "master").strip() == master_before
    assert (root / "shared.txt").read_text(encoding="utf-8") == OTHER_EDIT
    assert _leftovers(tmp_path, cid) == []


def test_unknown_writer_with_different_content_blocks_and_is_not_called_you(tmp_path):
    cid = "dirt-unknown-block"
    scratch, module, _dirt = _setup(tmp_path, cid)
    root = scratch["project_root"]
    _write(root / "shared.txt", OTHER_EDIT)

    (project, state, detail), = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert state == mergecode.OVERLAP and "shared.txt" in detail
    assert "не встановлено" in detail and "ти змінив" not in detail
    assert (root / "shared.txt").read_text(encoding="utf-8") == OTHER_EDIT
    assert _leftovers(tmp_path, cid) == []


def test_a_patch_that_cannot_be_saved_leaves_the_file_where_it_is(tmp_path, monkeypatch):
    cid = "dirt-unsaved"
    scratch, module, dirt = _setup(tmp_path, cid)
    root = scratch["project_root"]
    _write(root / "shared.txt", ROOM_EDIT)
    monkeypatch.setattr(dirt, "_keep_patch", lambda *a, **k: "")                   # the write did not stick
    (project, state, detail), = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    assert state == mergecode.OVERLAP
    assert (root / "shared.txt").read_text(encoding="utf-8") == ROOM_EDIT
