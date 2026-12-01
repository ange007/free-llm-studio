"""The canonical `docs/TASKS/` copy is read-only for every room once the project reads the store (design C4 rule 3, steps 5 and 8).

Measured 2026-11-29 on the pilot project: the three canvas guards and the dispatcher each left exactly one hole open - a
room's write to ANOTHER project's `docs/TASKS/` - because that was the bookkeeping a room was allowed to touch. After the
cut-over the same path is the STORE's own copy: `git status` does not even see it (the project's `.gitignore` holds
`/docs/TASKS/`), so the one watchdog that would have noticed a room writing it, `shared-checkout-write-watch`, was blind to
it as well. Here the fact is read from the project's own `.gitignore` in one place (`canvasroots.tasks_copy_closed`, and the
same tuple in the watcher, so two tools that disagreed about what "cut over" means would leave a hole exactly where the room
writes), each guard judges that path like any other main-tree path, and the watcher asks git the design's own ignored
question. A project whose branch still tracks `docs/TASKS/` has no such line and behaves exactly as before.

Real git repositories and the hook files loaded from disk, never copied. Tier 1, no host.
"""
import ast
import importlib.util
import io
import itertools
import json
import os
import re
import subprocess
import sys
import time

import pytest

import conftest  # noqa: F401  (puts this checkout's rigcore first on sys.path)

REPO = conftest.REPO_ROOT
CANVAS = os.path.join(REPO, "devtools-stacks", "canvas-workspace")
WATCH_PATH = os.path.join(REPO, "devtools-stacks", "host-scripts", "shared-checkout-write-watch")
_n = itertools.count()

if CANVAS not in sys.path:                                  # the hooks look for their siblings beside themselves
    sys.path.insert(0, CANVAS)
import canvasroots                                        # noqa: E402


def _load(file_name):
    name = "tasks_copy_hook_%d" % next(_n)
    spec = importlib.util.spec_from_file_location(name, os.path.join(CANVAS, file_name))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _git(root, *args):
    got = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + list(args),
                         capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, "git %s: %s" % (" ".join(args), got.stderr)
    return got.stdout.strip()


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A projects root the way the pre-existing hook tests build one: `libs/php-room` is this room's own project (its
    shared checkout and the room's worktree on it), `components/vue-demo` is another project whose branch still tracks
    `docs/TASKS/`, and `components/vue-store` is another project cut over to the store (`/docs/TASKS/` in its own
    `.gitignore`, the files untracked but on disk)."""
    root = tmp_path / "ws"
    for rel in ("libs/php-room/.git", "components/vue-demo/.git", "components/vue-store/.git",
                ".worktrees/abc12345-room/php-room", "components/vue-demo/docs/TASKS", "components/vue-store/docs/TASKS"):
        (root / rel).mkdir(parents=True)
    _write(root / "components" / "vue-demo" / "docs" / "TASKS" / "open-1.md", "---\nid: open-1\n---\n\n# On the branch\n")
    _write(root / "components" / "vue-store" / "docs" / "TASKS" / "open-1.md", "---\nid: open-1\n---\n\n# In the store\n")
    _write(root / "components" / "vue-store" / ".gitignore", "vendor/\n/docs/TASKS/\n")
    monkeypatch.setenv("SHARED_ROOTS", str(root))
    return {"root": str(root), "own": str(root / ".worktrees/abc12345-room/php-room"),
            "branch": str(root / "components/vue-demo"), "cut": str(root / "components/vue-store")}


def _run(mod, event):
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin = io.StringIO(json.dumps(event))
    out = io.StringIO()
    sys.stdout = out
    try:
        code = mod.main()
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    text = out.getvalue().strip()
    return code, (json.loads(text) if text else None)


# `deny-canonical-tree-writes` judges only shell commands, the other two only editor events - each guard gets the event it
# actually reads in production.
GUARDS = (("deny-canonical-tree-writes.py", "shell"),
          ("deny-main-tree-writes.py", "editor"),
          ("deny-shared-checkout-writes.py", "editor"))


def _event(world, kind, place):
    if kind == "shell":
        return {"tool_name": "terminal", "working_dir": world["own"], "tool_input": {"command": "cd %s" % place}}
    return {"tool_name": "file_editor", "working_dir": world["own"],
            "tool_input": {"command": "create", "path": place}}


def _judge(world, hook, kind, place):
    return _run(_load(hook), _event(world, kind, place))[1] or {}


# ----------------------------------------------------------------------------------------------------- 1. the fact itself


def _watch_source():
    """The watcher's own text: it runs on the host, where `canvasroots` (inside the canvas stack) is not importable."""
    with io.open(WATCH_PATH, encoding="utf-8") as handle:
        return handle.read()


def test_the_one_line_in_the_projects_gitignore_is_the_fact_every_tool_reads():
    assert canvasroots.TASKS_IGNORE_LINES == ("/docs/TASKS/", "/docs/TASKS", "docs/TASKS/")
    assert canvasroots.tasks_copy_closed("") is False and canvasroots.tasks_copy_closed(None) is False
    assert canvasroots.tasks_copy_closed("/srv/projects/demo/src/x.py") is False, "not a task path at all"
    assert canvasroots.tasks_copy_closed("/srv/projects/demo/docs/TASKS/open-1.md") is False, "no .gitignore anywhere"

    # the watcher runs on the host, where canvasroots is not importable, so it holds its own copy of the tuple: two
    # tools that disagreed about what "cut over" means would leave a hole exactly where the room writes. Held equal
    # here, because nothing else can see both files at once.
    watch = _watch_source()
    assert watch is not None, "the watcher exists"
    held = re.search(r"^TASKS_IGNORE_LINES = (\([^)]*\))", watch, re.M)
    assert held, "the watcher names the tuple it reads"
    assert ast.literal_eval(held.group(1)) == canvasroots.TASKS_IGNORE_LINES, "the same fact in both tools"


@pytest.mark.parametrize("line", ["/docs/TASKS/", "/docs/TASKS", "docs/TASKS/"])
def test_a_cut_over_projects_copy_is_the_stores_and_a_branch_projects_is_not(tmp_path, line):
    tag = line.strip("/").replace("/", "-")
    cut = tmp_path / ("cut-" + tag)
    cut.mkdir()
    (cut / ".gitignore").write_text("vendor/\n%s\n" % line, encoding="utf-8")
    (cut / "docs" / "TASKS").mkdir(parents=True)
    assert canvasroots.tasks_copy_closed(str(cut)) is True, "asked of the project itself, as the watcher asks it"
    assert canvasroots.tasks_copy_closed(str(cut / "docs" / "TASKS" / "open-1.md")) is True, "asked of the file, as the hooks ask it"

    branch = tmp_path / ("branch-" + tag)
    branch.mkdir()
    (branch / ".gitignore").write_text("vendor/\n", encoding="utf-8")
    (branch / "docs" / "TASKS").mkdir(parents=True)
    assert canvasroots.tasks_copy_closed(str(branch)) is False, "its branch tracks the folder"
    assert canvasroots.tasks_copy_closed(str(branch / "docs" / "TASKS" / "open-1.md")) is False


# ------------------------------------------------------------------------------------- 2. the guards judge it as the main tree


@pytest.mark.parametrize("hook,kind", GUARDS)
def test_a_rooms_write_to_a_cut_over_projects_copy_is_refused(world, hook, kind):
    place = world["cut"] + "/docs/TASKS" if kind == "shell" else world["cut"] + "/docs/TASKS/open-1.md"
    out = _judge(world, hook, kind, place)
    assert out.get("decision") == "deny", (hook, out)
    assert "/docs/TASKS" in str(out.get("reason") or ""), out


@pytest.mark.parametrize("hook,kind", GUARDS)
def test_a_rooms_write_to_a_branch_projects_task_files_is_still_left_open(world, hook, kind):
    place = world["branch"] + "/docs/TASKS" if kind == "shell" else world["branch"] + "/docs/TASKS/open-1.md"
    out = _judge(world, hook, kind, place)
    assert out.get("decision") != "deny", (hook, out)


@pytest.mark.parametrize("hook,kind", GUARDS)
def test_a_room_still_writes_its_own_tree_and_reads_a_cut_over_projects_copy(world, hook, kind):
    if kind == "shell":
        assert _judge(world, hook, kind, world["own"] + "/src").get("decision") != "deny"
    else:
        assert _judge(world, hook, kind, world["own"] + "/src/x.php").get("decision") != "deny"
    read = ({"tool_name": "terminal", "working_dir": world["own"], "tool_input": {"command": "ls " + world["cut"] + "/docs/TASKS"}}
            if kind == "shell" else
            {"tool_name": "file_editor", "working_dir": world["own"],
             "tool_input": {"command": "view", "path": world["cut"] + "/docs/TASKS/open-1.md"}})
    assert (_run(_load(hook), read)[1] or {}).get("decision") != "deny", "a read is not a write, in a store project either"


# ----------------------------------------------------------------------------------------------------- 3. the dispatcher


def test_the_dispatcher_calls_a_write_to_the_copy_a_main_tree_write(world):
    dispatch = _load("hooks-dispatch.py")                  # after the fixture set SHARED_ROOTS: ROOTS is read at import
    room = world["own"]
    cut = world["cut"] + "/docs/TASKS/open-1.md"
    branch = world["branch"] + "/docs/TASKS/open-1.md"
    assert dispatch.plainly_writes_main_tree(json.dumps(_event(world, "editor", cut))) is True
    writes = {"tool_name": "terminal", "working_dir": room,
              "tool_input": {"command": "sed -i s/rig/room/ %s" % cut}}
    assert dispatch.plainly_writes_main_tree(json.dumps(writes)) is True
    assert dispatch.plainly_writes_main_tree(json.dumps(_event(world, "editor", branch))) is False, \
        "a project on its branch keeps the carve-out"
    assert dispatch.plainly_writes_main_tree(json.dumps(_event(world, "editor", room + "/src/x.php"))) is False, \
        "the room's own tree is never the main tree"


# ----------------------------------------------------------------------------------------------------- 4. the watcher sees it


def _repo(root, name, cut_over):
    path = root / name
    path.mkdir(parents=True)
    _write(path / "README.md", "hi\n")
    for args in (("init", "-q", "-b", "master"), ("config", "user.email", "t@example.com"), ("config", "user.name", "t")):
        _git(path, *args)
    _write(path / "docs" / "TASKS" / "open-1.md", "---\nid: open-1\n---\n\n# On disk\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "the task file on the branch")
    if cut_over:
        _git(path, "rm", "-r", "-q", "--cached", "docs/TASKS")
        _write(path / ".gitignore", "/docs/TASKS/\n")
        _git(path, "add", ".gitignore")
        _git(path, "commit", "-q", "-m", "tasks leave the branch")
    return path


def _watch(tmp_path, root):
    mod = conftest._load_module_from_path(WATCH_PATH, "shared_write_watch_copy", {})
    mod.ROOT = str(root)
    mod.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(mod.GOAL_DIR, exist_ok=True)
    told = []
    mod.tell = lambda text, urgent: told.append((text, urgent)) or True
    return mod, told


def test_the_watcher_reads_the_same_line_and_sees_the_stores_own_copy(tmp_path):
    root = tmp_path / "ws"
    cut = _repo(root, "demo", cut_over=True)
    branch = _repo(root, "plain", cut_over=False)
    watch, _told = _watch(tmp_path, root)

    assert watch.tasks_copy_closed(str(cut)) is True
    assert watch.tasks_copy_closed(str(branch)) is False, "a project on its branch is not asked the ignored question"

    copy = cut / "docs" / "TASKS" / "open-1.md"
    seen = watch.ignored_tasks(str(cut))
    assert "docs/TASKS/open-1.md" in seen, sorted(seen)
    assert seen["docs/TASKS/open-1.md"] == os.path.getmtime(str(copy)), "the mtime the window filter reads"
    dirty = watch.dirty(str(cut))
    assert "docs/TASKS/open-1.md" in dirty, sorted(dirty)
    assert dirty["docs/TASKS/open-1.md"] == seen["docs/TASKS/open-1.md"]

    # the window a room's run opens (main's own arithmetic), placed after this fixture's own writes
    now = time.time()
    start, stop = now + 5, now + 65
    hits = lambda: sorted(rel for rel, mtime in watch.dirty(str(cut)).items() if start <= mtime <= stop)  # noqa: E731
    assert hits() == [], "the cut-over's own stamp is outside every room's window"
    _git(cut, "status", "--porcelain")                     # nothing else to assert: the copy is the only thing on disk
    with open(copy, "a", encoding="utf-8", newline="\n") as fh:
        fh.write("a room wrote this\n")
    os.utime(str(copy), (now + 30, now + 30))              # written inside the room's run
    assert hits() == ["docs/TASKS/open-1.md"], "a room writing the store's own copy is now a hit, as any other write is"
    assert watch.dirty(str(branch)) == {}, "a branch project is not asked the ignored question at all"
    assert watch.ignored_tasks(str(branch)) == {}

    with open(branch / "docs" / "TASKS" / "open-1.md", "a", encoding="utf-8", newline="\n") as fh:
        fh.write("an edit\n")
    assert "docs/TASKS/open-1.md" in watch.dirty(str(branch)), "the ordinary path is unchanged for a branch project"