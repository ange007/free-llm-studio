"""A room's merge-back in a project cut over to the task store (design C5, step 6).

Measured 2026-11-29 on the pilot project: with `docs/TASKS` still on the base, a merge carried the room's
task file onto the base as a tracked `docs/TASKS/done/<task>.md` commit, so the branch and the base each
held their own copy of the bookkeeping and a rollback had to unpick a real commit. Here, in a project cut
over to the store, ONE squashed commit carries only the room's work - `docs/TASKS` and any tracked
`docs/plans/PLAN-<task>*` are stripped from the scratch index before the tree is written out - and the
close of the task is a SECOND ref update, the store's own close commit: the room's task file and plan
merged back three-way from its seed commit, then moved to `done/` with the merge's Outcome. A project that
is NOT cut over keeps the old shape exactly: the move lands inside the squash and the store is untouched.

Real git repositories and a real bash, never the live tree: `bridge.py`'s only I/O seam for git,
`oh_post("/bash/execute_bash_command")`, runs the exact scripts this merge builds, the same technique
`test_git_finish_branch_safe_merge.py` uses for the safe-ff path.
"""
import conftest  # noqa: F401  (puts this checkout's rigcore first on sys.path)
import rigcore.common.mergecode as mergecode
import rigcore.common.taskreplay as rp
import rigcore.common.taskstore as ts
from test_git_finish_branch_safe_merge import _base_row, _env, _git, _p, _real_bash, _wire, _write

TASK = "---\nid: demo-1\nseverity: minor\nacceptance: \"it works\"\n---\n\n# Demo one\n"
PLAN = "# Plan demo-1\n"
ROOM_TASK = TASK + "\naccepted by the room\n"
ROOM_PLAN = PLAN + "- [x] the work the room did\n"


def _world(tmp_path, cut_over):
    """A real project repo on master with the task file and its plan on it, a task store built from the base
    (`rigcore.common.taskreplay`), and - when `cut_over` - the one commit that takes the bookkeeping off the
    base. The room's worktree and its branch (a seed commit plus its work, exactly as the rig leaves them)."""
    root = tmp_path / "projects" / "demo-proj"
    root.mkdir(parents=True)
    (root / "src").mkdir(parents=True)
    (root / ".freellm").mkdir(parents=True)
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "docs" / "plans").mkdir(parents=True)
    _write(root / "README.md", "hi\n")
    _write(root / "src" / "widget.py", "x = 0\n")
    _write(root / ".freellm" / "branch", "master\n")
    _write(root / "docs" / "TASKS" / "demo-1.md", TASK)
    _write(root / "docs" / "plans" / "PLAN-demo-1.md", PLAN)
    for args in (("init", "-q", "-b", "master"), ("config", "user.email", "t@example.com"),
                 ("config", "user.name", "t"), ("config", "commit.gpgsign", "false")):
        _git(root, *args)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "the task file and its plan on the base")

    done = rp.replay(str(root))
    assert done["commits"] == 1 and not done["why"], done                 # step 3: the store equals the base

    branch = "task/demo-proj-fix-thing-aaaa1111"
    room = tmp_path / "room-worktree" / "demo-proj"
    if cut_over:
        # the cut-over itself, as `rig-taskstore cutover` makes it: the files stay on disk, the lines go in
        _git(root, "rm", "-r", "-q", "--cached", "docs/TASKS", "docs/plans/PLAN-demo-1.md")
        _write(root / ".gitignore", "other/\n/docs/TASKS/\ndocs/plans/PLAN-*\n")
        _git(root, "add", ".gitignore")
        _git(root, "-c", "user.name=rig", "-c", "user.email=rig@localhost", "commit", "-q", "-m", "tasks leave the branch")
        assert not _git(root, "ls-files", "docs/TASKS").strip(), "the base tracks no task file any more"
        _git(root, "worktree", "add", "-q", "-b", branch, str(room), "master")
        seed = "task: demo-1 seeded (%s)" % ts.tip(str(root))[:12]          # C4 rule 2: the rig's seed commit
        (room / "docs" / "TASKS" / "plans").mkdir(parents=True)
        _write(room / "docs" / "TASKS" / "demo-1.md", TASK)
        _write(room / "docs" / "TASKS" / "plans" / "PLAN-demo-1.md", PLAN)
        _git(room, "add", "-f", "docs/TASKS/demo-1.md", "docs/TASKS/plans/PLAN-demo-1.md")
        _git(room, "-c", "user.name=rig", "-c", "user.email=rig@localhost", "commit", "-q", "-m", seed)
    else:
        _git(root, "worktree", "add", "-q", "-b", branch, str(room), "master")
        _write(room / "docs" / "TASKS" / "demo-1.md", TASK)                 # tracked on the base: no seed, no force-add
        _write(room / "docs" / "plans" / "PLAN-demo-1.md", PLAN)

    _write(room / "src" / "widget.py", "x = 1  # the room's work\n")
    _write(room / "docs" / "TASKS" / "demo-1.md", ROOM_TASK)
    if cut_over:
        _write(room / "docs" / "TASKS" / "plans" / "PLAN-demo-1.md", ROOM_PLAN)
        own = ("docs/TASKS/demo-1.md", "docs/TASKS/plans/PLAN-demo-1.md")
    else:
        _write(room / "docs" / "plans" / "PLAN-demo-1.md", ROOM_PLAN)
        own = ()
    _git(room, "add", "-A")
    _git(room, "add", "-f", *own)
    _git(room, "-c", "user.name=agent", "-c", "user.email=agent@local", "commit", "-q", "-m", "робота агента: worked on demo-1")
    return {"root": root, "room": room, "branch": branch, "project": "demo-proj",
            "room_root": tmp_path / "room-worktree", "projects_root": tmp_path / "projects"}


def _merge(tmp_path, scratch, cid, close_spy=None):
    import sys

    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    row = _base_row(scratch)
    row["task"] = "demo-1"
    module.save_goal(cid, row)
    store = sys.modules["rigcore.common.taskstore"]              # the module object the merge's own `_taskstore` is
    real = store.close_task                                        # the one store close of a merged task (C5/W3)
    if close_spy is not None:
        store.close_task = lambda *a, **kw: close_spy.append((a, kw)) or real(*a, **kw)
    try:
        results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    finally:
        store.close_task = real
    return module, results


def test_a_cut_over_projects_squash_carries_no_bookkeeping_and_the_store_closes_the_task(tmp_path, monkeypatch):
    scratch = _world(tmp_path, cut_over=True)
    monkeypatch.setenv("RIG_TASKS_STORE_PROJECTS", _p(scratch["root"]))     # the project reads its tasks from the store
    closes = []
    module, results = _merge(tmp_path, scratch, "cutover-merge-1", close_spy=closes)
    assert [(p, s) for p, s, _d in results] == [("demo-proj", mergecode.MERGED)], results

    on_base = _git(scratch["root"], "ls-tree", "-r", "--name-only", "master").split()
    assert on_base == [".freellm/branch", ".gitignore", "README.md", "src/widget.py"], on_base   # the work, and no bookkeeping
    assert "x = 1  # the room's work" in _git(scratch["root"], "show", "master:src/widget.py")
    assert "docs/TASKS/done/demo-1.md" not in on_base, "the move is the store's, not the base's"

    tip = ts.tip(str(scratch["root"]))
    held = ts.paths(str(scratch["root"]), "docs/TASKS/", tip)
    assert "docs/TASKS/done/demo-1.md" in held and "docs/TASKS/demo-1.md" not in held, sorted(held)
    closed = ts.store_read(str(scratch["root"]), "docs/TASKS/done/demo-1.md")[1]
    assert "accepted by the room" in closed, "the room's own task text was merged back"
    assert "## Outcome (rig," in closed and "merged as one squashed commit" in closed
    assert "the work the room did" in ts.store_read(str(scratch["root"]), "docs/TASKS/plans/PLAN-demo-1.md")[1]
    assert _git(scratch["root"], "log", "-1", "--format=%s", ts.REF).startswith("file: demo-1 merged ("), "the store's close commit"
    assert closes and closes[0][0][2] == "demo-1" and closes[0][1]["branch"] == scratch["branch"], closes
    assert closes[0][1]["merge_sha"] and closes[0][1]["base"] == "master" and closes[0][1]["cid"] == "cutover-merge-1", closes[0][1]

    assert scratch["branch"] not in _git(scratch["root"], "branch", "--list", "task/*")     # the branch went, as before
    assert _p(scratch["room"]) not in _git(scratch["root"], "worktree", "list", "--porcelain")


def test_a_project_on_its_branch_still_moves_its_task_file_and_the_store_is_not_touched(tmp_path, monkeypatch):
    monkeypatch.delenv("RIG_TASKS_STORE_PROJECTS", raising=False)
    scratch = _world(tmp_path, cut_over=False)
    tip_before = ts.tip(str(scratch["root"]))
    module, results = _merge(tmp_path, scratch, "nocutover-merge-1")

    assert [(p, s) for p, s, _d in results] == [("demo-proj", mergecode.MERGED)], results
    on_base = _git(scratch["root"], "ls-tree", "-r", "--name-only", "master").split()
    assert "docs/TASKS/done/demo-1.md" in on_base, on_base                 # the old shape: the move inside the squash
    assert "docs/plans/PLAN-demo-1.md" in on_base, on_base
    assert "x = 1  # the room's work" in _git(scratch["root"], "show", "master:src/widget.py")
    assert "accepted by the room" in _git(scratch["root"], "show", "master:docs/TASKS/done/demo-1.md")

    assert ts.tip(str(scratch["root"])) == tip_before, "no store close went anywhere"
    assert "docs/TASKS/done/demo-1.md" not in ts.paths(str(scratch["root"]), "docs/TASKS/", tip_before)


def test_the_strip_is_in_the_build_and_resolver_scripts_and_nowhere_else():
    import rigcore.merge.squash as squash
    built = squash.build_script("/p", "/tmp/s", "base1", "task/x", ("PROJECT-MAP.md",), "demo-1",
                                strip=("docs/TASKS", "docs/plans/PLAN-demo-1*"))
    line = "git rm -r -q --cached --ignore-unmatch docs/TASKS 'docs/plans/PLAN-demo-1*'"
    assert built.count(line) == 1, built
    assert built.index(line) < built.index(squash.TASKS_OUT), "the paths are gone before the tree is written out"
    plain = squash.build_script("/p", "/tmp/s", "base1", "task/x", ("PROJECT-MAP.md",), "demo-1")
    assert "git rm -r -q --cached" not in plain, "a project on its branch strips nothing"
    patched = squash.resolver_patch_script("/p", "/tmp/s", "base1", "task/x", "diff", strip=("docs/TASKS",))
    assert "git rm -r -q --cached --ignore-unmatch docs/TASKS" in patched
    assert patched.index("git rm -r -q --cached --ignore-unmatch docs/TASKS") < patched.index(squash.TASKS_OUT)
    assert "git rm -r -q --cached" not in squash.resolver_patch_script("/p", "/tmp/s", "base1", "task/x", "diff")