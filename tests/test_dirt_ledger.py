"""The writer ledger of a project's main tree is fed at the real write points, and the merge reads it
(rig-canvas-2026-10-08-hooks-feed-the-dirty-tree-writer-ledger).

Measured 2026-10-11: nothing called `record_write`, host 109 had no ledger, so a room's leftover that differed from its
branch read "unknown" and blocked the merge. Here a real git repository and the real hook file stand in for the canvas
container: the hook is copied next to `filestore.py` exactly as `oh-provision` installs it, and the rows it appends are
read back by `rigcore.merge.dirt`, the only reader.
"""
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import time

import conftest
import rigcore.common.mergecode as mergecode
from test_dirty_tree_attribution import OTHER_EDIT, ROOM_EDIT, _leftovers, _setup
from test_git_finish_branch_safe_merge import _git, _write

HOOK = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "record-dirt.py")
FILESTORE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "common", "filestore.py")


def _hook(tmp_path, monkeypatch, projects_root, ledger=None):
    """The hook as a container would run it: installed beside filestore.py, pointed at a projects root and a ledger."""
    folder = tmp_path / "hooks"
    folder.mkdir(exist_ok=True)
    shutil.copy(HOOK, str(folder / "record-dirt.py"))
    shutil.copy(FILESTORE, str(folder / "filestore.py"))
    shutil.copy(os.path.join(os.path.dirname(HOOK), "canvasroots.py"), str(folder / "canvasroots.py"))   # the hook imports it from beside itself
    monkeypatch.setenv("SHARED_ROOTS", str(projects_root))
    monkeypatch.setenv("DIRT_LEDGER_DIR", str(ledger or tmp_path / "ledger"))
    monkeypatch.setenv("DIRT_STATE_DIR", str(tmp_path / "state"))
    spec = importlib.util.spec_from_file_location("record_dirt_under_test", str(folder / "record-dirt.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fire(module, monkeypatch, event):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(event)))
    assert module.main() == 0


def _rows(tmp_path):
    folder = tmp_path / "ledger"
    out = []
    for name in sorted(os.listdir(str(folder))) if folder.exists() else []:
        if name.endswith(".jsonl"):
            out += [(name, json.loads(line)) for line in (folder / name).read_text(encoding="utf-8").splitlines()]
    return out


def _tree(tmp_path):
    projects = tmp_path / "projects"
    tree = projects / "demo"
    tree.mkdir(parents=True)
    _git(tree, "init", "-q", "-b", "master")
    _write(tree / "a.txt", "one\n")
    _write(tree / "b.txt", "two\n")
    _git(tree, "add", "-A")
    _git(tree, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
    return projects, tree


SESSION = "11111111-2222-3333-4444-555555555555"


# ---- the hook ---------------------------------------------------------------------------------------------

def test_an_editor_write_into_a_main_tree_is_recorded_and_one_into_a_room_tree_is_not(tmp_path, monkeypatch):
    projects, tree = _tree(tmp_path)
    own = projects / ".worktrees" / "roomx" / "demo"
    own.mkdir(parents=True)
    (own / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    hook = _hook(tmp_path, monkeypatch, projects)
    for path, command in ((tree / "a.txt", "str_replace"), (own / "a.txt", "str_replace"), (tree / "b.txt", "view")):
        _fire(hook, monkeypatch, {"event_type": "PreToolUse", "tool_name": "file_editor", "session_id": SESSION,
                                  "tool_input": {"command": command, "path": str(path)}})
    got = _rows(tmp_path)
    assert [(n, r["project"], r["path"], r["kind"], r["cid"]) for n, r in got] == \
        [("room-%s.jsonl" % SESSION, "demo", "a.txt", "room", SESSION)]


def test_a_shell_command_records_only_what_it_changed_in_the_main_tree(tmp_path, monkeypatch):
    projects, tree = _tree(tmp_path)
    _write(tree / "b.txt", "two, edited by hand before the command\n")           # already dirty: not this command's
    hook = _hook(tmp_path, monkeypatch, projects)
    event = {"tool_name": "terminal", "session_id": SESSION, "working_dir": str(tree),
             "tool_input": {"command": "echo changed > a.txt && echo new > c.txt"}}
    _fire(hook, monkeypatch, dict(event, event_type="PreToolUse"))
    _write(tree / "a.txt", "changed\n")
    _write(tree / "c.txt", "new\n")
    _fire(hook, monkeypatch, dict(event, event_type="PostToolUse"))
    assert sorted(r["path"] for _n, r in _rows(tmp_path)) == ["a.txt", "c.txt"]

    quiet = dict(event, tool_input={"command": "ls"})                              # a command that changes nothing
    _fire(hook, monkeypatch, dict(quiet, event_type="PreToolUse"))
    _fire(hook, monkeypatch, dict(quiet, event_type="PostToolUse"))
    assert len(_rows(tmp_path)) == 2


def test_a_command_in_a_room_tree_is_not_fingerprinted_at_all(tmp_path, monkeypatch):
    projects, _tree_ = _tree(tmp_path)
    own = projects / ".worktrees" / "roomx" / "demo"
    own.mkdir(parents=True)
    hook = _hook(tmp_path, monkeypatch, projects)
    _fire(hook, monkeypatch, {"event_type": "PreToolUse", "tool_name": "terminal", "session_id": SESSION,
                              "working_dir": str(own), "tool_input": {"command": "echo hi > x"}})
    assert not (tmp_path / "state").exists()


def test_the_hook_fails_open_without_a_session_or_a_store(tmp_path, monkeypatch):
    projects, tree = _tree(tmp_path)
    hook = _hook(tmp_path, monkeypatch, projects)
    _fire(hook, monkeypatch, {"event_type": "PreToolUse", "tool_name": "file_editor",
                              "tool_input": {"command": "create", "path": str(tree / "z.txt")}})
    assert _rows(tmp_path) == []
    os.remove(str(tmp_path / "hooks" / "filestore.py"))
    _fire(hook, monkeypatch, {"event_type": "PreToolUse", "tool_name": "file_editor", "session_id": SESSION,
                              "tool_input": {"command": "create", "path": str(tree / "z.txt")}})
    assert _rows(tmp_path) == []


# ---- the ledger and its one reader ------------------------------------------------------------------------

def test_a_row_the_hook_wrote_names_the_room_and_the_merge_clears_it_saved(tmp_path, monkeypatch):
    cid = "dirt-ledger-hook"
    scratch, module, dirt = _setup(tmp_path, cid)
    root = scratch["project_root"]
    other_room = "99999999-aaaa-bbbb-cccc-dddddddddddd"
    _write(root / "shared.txt", OTHER_EDIT)                                       # differs from every branch
    hook = _hook(tmp_path, monkeypatch, scratch["projects_root"], ledger=dirt._ledger.ledger_dir())   # what the bridge reads
    _fire(hook, monkeypatch, {"event_type": "PreToolUse", "tool_name": "file_editor", "session_id": other_room,
                              "tool_input": {"command": "str_replace", "path": str(root / "shared.txt")}})

    got = dirt.attribute_dirt(scratch["project"], str(root).replace("\\", "/"), ["shared.txt"], cid, scratch["branch"])
    assert (got["shared.txt"]["kind"], got["shared.txt"]["cid"]) == ("room", other_room)

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    assert (root / "shared.txt").read_text(encoding="utf-8") == ROOM_EDIT
    assert len(_leftovers(tmp_path, cid)) == 1                                    # saved before it went


def test_one_file_per_writer_so_the_bridge_and_the_container_never_share_a_lock(tmp_path):
    _scratch_, _module, dirt = _setup(tmp_path, "dirt-ledger-files")
    dirt.record_write("vicus", "a.txt", "room", cid="room-one")
    dirt.record_write("vicus", "b.txt", "tool")
    dirt.record_write("vicus", "c.txt", "person")
    names = sorted(os.listdir(dirt._ledger.ledger_dir()))
    assert [n for n in names if n.endswith(".jsonl")] == ["person.jsonl", "room-room-one.jsonl", "tool.jsonl"]
    assert dirt._ledger.rows("vicus")["a.txt"]["cid"] == "room-one"
    assert dirt._ledger.rows("other-project") == {}


def test_the_newest_row_for_a_path_wins_across_writers(tmp_path):
    _scratch_, _module, dirt = _setup(tmp_path, "dirt-ledger-newest")
    dirt.record_write("vicus", "a.txt", "room", cid="room-one")
    time.sleep(0.01)
    dirt.record_write("vicus", "a.txt", "person")
    assert dirt._ledger.rows("vicus")["a.txt"]["kind"] == "person"


def test_project_of_names_a_tree_by_its_path_under_the_projects_root(tmp_path):
    scratch, _module, dirt = _setup(tmp_path, "dirt-ledger-project")
    base = str(scratch["projects_root"]).replace("\\", "/")
    assert dirt._ledger.project_of(base + "/vicus") == "vicus"
    assert dirt._ledger.project_of(base + "/libs/foundation") == "libs/foundation"
    assert dirt._ledger.project_of("/elsewhere/libs/foundation") == "libs/foundation"
    assert dirt._ledger.project_of("/elsewhere/vicus") == "vicus"


def test_rig_tools_that_write_a_main_tree_record_themselves(tmp_path):
    cid = "dirt-ledger-tool"
    scratch, module, dirt = _setup(tmp_path, cid)
    module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    rows = dirt._ledger.rows(scratch["project"])
    assert rows["shared.txt"]["kind"] == "tool" and rows["shared.txt"]["note"] == "merge fast-forward"


# ---- a refused advance clears what a room left, and a person's change still stops it -----------------------

def test_blocked_files_reads_gits_refusal_list():
    _scratch_ = importlib.import_module("rigcore.merge.dirt")
    text = ("error: Your local changes to the following files would be overwritten by merge:\n\ta.txt\n\tdir/b.txt\n"
            "Please commit your changes or stash them before you merge.\nAborting\n")
    assert _scratch_.blocked_files(text) == ["a.txt", "dir/b.txt"]
    assert _scratch_.blocked_files("Already up to date.") == []


def test_clear_blocked_frees_a_rooms_leftover_and_leaves_a_persons(tmp_path):
    cid = "dirt-clear-blocked"
    scratch, module, dirt = _setup(tmp_path, cid)
    root = str(scratch["project_root"]).replace("\\", "/")
    _write(scratch["project_root"] / "shared.txt", OTHER_EDIT)
    _write(scratch["project_root"] / "owner-notes.txt", "by hand\n")
    _git(scratch["project_root"], "add", "owner-notes.txt")
    _git(scratch["project_root"], "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "notes")
    _write(scratch["project_root"] / "owner-notes.txt", "by hand, edited\n")
    dirt.record_write(scratch["project"], "shared.txt", "room", cid="other-room", note="editor")
    dirt.record_write(scratch["project"], "owner-notes.txt", "person", note="rig-dirt mine")

    assert dirt.clear_blocked(scratch["project"], root, cid, scratch["branch"], ["shared.txt", "owner-notes.txt"]) is True

    status = _git(scratch["project_root"], "status", "--porcelain")
    assert "shared.txt" not in status and "owner-notes.txt" in status


# ---- a change nobody can name is reported once, saved, never deleted ----------------------------------------

def test_an_old_unnamed_change_is_reported_once_with_a_patch_and_stays(tmp_path):
    cid = "dirt-old-unknown"
    scratch, _module, dirt = _setup(tmp_path, cid)
    tree = scratch["project_root"]
    root = str(tree).replace("\\", "/")
    _write(tree / "shared.txt", OTHER_EDIT)
    _write(tree / "fresh.txt", "new today\n")
    _git(tree, "add", "fresh.txt")
    _write(tree / "mine.txt", "owner\n")
    old = time.time() - 10 * 86400
    for name in ("shared.txt", "mine.txt"):
        os.utime(str(tree / name), (old, old))
    dirt.record_write(scratch["project"], "mine.txt", "person", note="rig-dirt mine")

    found = dirt.report_old_unknown(scratch["project"], root)

    assert [p for p, _s in found] == ["shared.txt"]                               # fresh is too young, mine is named
    patch = found[0][1]
    assert patch and "+shared one, edited by somebody else" in open(patch, encoding="utf-8").read()
    assert (tree / "shared.txt").read_text(encoding="utf-8") == OTHER_EDIT          # never touched
    assert dirt.report_old_unknown(scratch["project"], root) == []                # once
    os.utime(str(tree / "shared.txt"), (old + 5, old + 5))
    assert [p for p, _s in dirt.report_old_unknown(scratch["project"], root)] == ["shared.txt"]   # changed: again


def test_rig_dirt_mine_records_a_person_and_never_touches_a_tree(tmp_path):
    ledger = tmp_path / "ledger"
    script = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-dirt")
    env = dict(os.environ, DIRT_LEDGER_DIR=str(ledger),
               PYTHONPATH=os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core"))
    done = subprocess.run(["python3", script, "mine", "vicus", "src/a.vue"], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    row = json.loads((ledger / "person.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert (row["project"], row["path"], row["kind"]) == ("vicus", "src/a.vue", "person")
    listed = subprocess.run(["python3", script, "list", "vicus"], env=env, capture_output=True, text=True)
    assert "src/a.vue" in listed.stdout
