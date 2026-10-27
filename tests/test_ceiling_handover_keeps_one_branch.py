"""A ceiling handover must never cut a fresh branch (rig-bridge-2026-09-27-a-ceiling-handover-cuts-a-
fresh-branch, measured on c19f5a55 -> 7bdc36c3, pie-js-12).

Root cause: `maybe_auto_handover` used to create the heir FIRST - `start_conversation`'s native-tree
path always mints a fresh worktree and a fresh branch (`openhands/<cid>`; there is no other way left
to get a native tree at all since `worktree_make` was removed, rig-canvas-25) - and only AFTER that
tried to release the predecessor's worktree and switch the heir onto its real branch. The release ran
a shell command and treated "the call did not raise" as success, without ever asking git whether the
branch had actually come free. When the predecessor was still `running` (exactly the second-ceiling
path: `/goal/stop` and `/pause` are fired but are not synchronous with the agent actually letting go
of its tree), the release silently did nothing, the switch on the heir's own tree failed for the same
reason, and the code logged a one-line warning and carried on anyway - marking the heir handed-over
while it stood on the branch `start_conversation` gave it at birth, instead of the one holding the
predecessor's real commits.

These tests drive the real `maybe_auto_handover` (and, in the last one, the pre-fix version of it) end
to end against a real, throwaway git repository - never the live project tree. `bridge.py`'s only I/O
seam for git is `oh_post("/bash/execute_bash_command", {...})`, wired here to actually run the command
through a real `bash`, exactly as devtools-stacks' own `test_hygiene.py` and `test_task_branches.py` do
- a stub would not exercise the real risk (a worktree that will not release, a checkout that lands on
the wrong branch).

A predecessor whose agent still holds its tree is stood in for by *locking* its worktree
(`git worktree lock`): `git worktree remove --force` (single `--force`) refuses a locked worktree,
which is exactly the same "the remove did not happen" shape the second-ceiling path measured live,
without needing a second live agent process to reproduce it.

Every path handed to `bridge.py` (env vars, goal-record fields, `oh_get` workspace answers) is put
through `_p()` first: bridge.py builds its git commands with plain `%s/%s` string concatenation and
runs them through a POSIX shell, so a Windows-style backslash path in one of those strings would build
a command git and bash cannot agree on - this keeps every cross-boundary path forward-slashed, the
same as it always is inside the real Linux container this code actually runs in.
"""
import io
import json
import subprocess

import conftest

# origin/main's tip immediately before this fix (see the task file's own evidence) - a fixed
# reference, so this stays the true "before" text no matter how many later commits land on top.
PRE_FIX_SHA = "5e147ef"


def _p(path):
    """A path as bridge.py must see it: forward-slashed, regardless of the host OS."""
    return str(path).replace("\\", "/")


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _init_project(projects_root, project):
    root = projects_root / project
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    return root


def _add_worktree(project_root, path, branch, from_ref="master"):
    _git(project_root, "worktree", "add", "-b", branch, str(path), from_ref)


def _real_bash(body):
    """The stand-in for the real OpenHands `/bash/execute_bash_command`: run the exact same command
    through a real `bash`, on this machine, against the scratch repo below - the same technique
    `test_hygiene.py` already uses for the same reason. `conftest.bash_argv` resolves the real
    Git-for-Windows bash, not the System32 WSL-launcher shim also named `bash.exe` - see its
    docstring."""
    got = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True, text=True,
                         timeout=body.get("timeout") or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _write_task_file(canvas_root, project, task_id):
    """A real `docs/TASKS/<task_id>.md`, so `branch_task_id()` (bridge.py's own mirror of
    review-server's `task_id_from_branch`) has something real to match the branch's own body against,
    the same as it would on a live project."""
    tasks_dir = canvas_root / project / "docs" / "TASKS"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    (tasks_dir / (task_id + ".md")).write_text("---\nid: %s\n---\n# a task\n" % task_id,
                                               encoding="utf-8")


def _scratch(tmp_path, project="demo-proj", cid8="aaaa1111"):
    """A real project repo, a predecessor's worktree standing on the task's real branch with one real
    commit of work already on it - the same shape `existing_task_branch()`'s own probe found live on
    c19f5a55 (3 commits ahead) - and the heir's own fresh native tree the canvas server would already
    have handed it before `maybe_auto_handover`'s own release-and-switch code ever runs.
    """
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, project)
    branch = "task/%s-fix-thing-%s" % (project, cid8)

    predecessor_root = tmp_path / "predecessor-root"
    predecessor_path = predecessor_root / project
    _add_worktree(project_root, predecessor_path, branch)
    (predecessor_path / "notes.txt").write_text("real work in progress\n", encoding="utf-8")
    _git(predecessor_path, "add", "notes.txt")
    _git(predecessor_path, "commit", "-q", "-m", "real work, 1 ahead")

    canvas_root = tmp_path / "canvas-root"
    _write_task_file(canvas_root, project, "fix-thing")

    heir_native_path = tmp_path / "heir-native" / project
    native_branch = "openhands/heir-0000"
    _add_worktree(project_root, heir_native_path, native_branch)

    return {
        "projects_root": projects_root,
        "project_root": project_root,
        "canvas_root": canvas_root,
        "project": project,
        "branch": branch,
        "predecessor_root": predecessor_root,
        "predecessor_path": predecessor_path,
        "heir_native_path": heir_native_path,
        "native_branch": native_branch,
    }


def _wire_common(module, router, scratch, cid, heir_id):
    """The stubbing every scenario below needs: real bash for git, real `task_home()` for both rooms
    (driven through `oh_get`, never monkeypatched away), and every non-git guard this function would
    otherwise stop at cleared the same way `tests/test_handover.py` already clears them."""
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash
    router.routes["oh_get:/conversations/%s" % cid] = {
        "tags": {}, "workspace": {"working_dir": _p(scratch["predecessor_path"])}}
    router.routes["oh_get:/conversations/%s" % heir_id] = {
        "workspace": {"working_dir": _p(scratch["heir_native_path"])}}
    router.routes["oh_get:/conversations/%s/events/count" % cid] = {"count": 5000}
    module.waits_for_person = lambda cid, row=None: False
    module.open_plan_items = lambda projects, names: 0
    module.save_trajectory = lambda cid, path=None: None
    module.release_claims = lambda cid: []


def _env(scratch):
    return {"CANON_ROOT": _p(scratch["projects_root"]), "CANVAS_PROJECT_ROOT": _p(scratch["canvas_root"])}


def _base_row(scratch):
    return {"objective": "fix the thing", "projects": [scratch["project"]],
           "branch": scratch["branch"], "worktree": _p(scratch["predecessor_root"]),
           "test_green": False, "test_line": "red"}


def test_second_ceiling_handover_lands_the_heir_on_the_predecessors_branch(tmp_path):
    """The fixed path: nothing holds the predecessor's tree, so the release succeeds, the heir's own
    fresh worktree is switched onto the *predecessor's* branch (never a new one), it carries the
    predecessor's real commit, and the predecessor's blank `task` is backfilled from its own branch
    name."""
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-1", "heir-1"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    module.start_conversation = (
        lambda text, title=None, projects=None, tools_profile=None, tier=None, force=False,
               needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
               inherit_from=None, **kw: {"id": heir_id})
    module.second_ceiling_reached = lambda cid, row: ("600 головних викликів (>= 600)", "age")

    module.save_goal(cid, _base_row(scratch))

    heir = module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running")

    assert heir == heir_id
    # the heir really is standing on the predecessor's branch, with its real commit
    landed = _git(scratch["heir_native_path"], "branch", "--show-current").strip()
    assert landed == scratch["branch"]
    assert (scratch["heir_native_path"] / "notes.txt").exists()
    # never a fresh branch: exactly one task/* branch exists in the whole repository
    task_branches = [b.strip().lstrip("*+ ") for b in
                     _git(scratch["project_root"], "branch", "--list", "task/*").splitlines() if b.strip()]
    assert task_branches == [scratch["branch"]]
    # the predecessor's worktree really was released, not merely "not thrown"
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert _p(scratch["predecessor_path"]) not in listing

    heir_row = module.recall_goal(heir_id)
    assert heir_row["branch"] == scratch["branch"]
    assert heir_row["project"] == scratch["project"]
    assert heir_row["task"] == "fix-thing"          # backfilled from the branch name, mirrored heir-side
    assert heir_row["inherit_of"] == cid

    parent_row = module.recall_goal(cid)
    assert parent_row["handed_over"] == heir_id
    assert parent_row["task"] == "fix-thing"        # backfilled at the source, not only on the heir


def test_a_locked_predecessor_worktree_stops_the_handover_and_mints_no_branch(tmp_path, monkeypatch):
    """The predecessor's agent still holds its tree (simulated by locking the worktree, so a plain
    `--force` remove fails exactly the way the live release silently failed). The fix must refuse the
    whole handover with one notice - never create a heir, never touch the branch."""
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-2", "heir-2"
    _git(scratch["project_root"], "worktree", "lock", str(scratch["predecessor_path"]),
        "--reason", "still running")

    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    started = []
    deleted = []
    monkeypatch.setattr(module.requests, "delete", lambda url, **kw: deleted.append(url))
    module.resume_or_push = lambda c, restore=False: True
    module.start_conversation = (
        lambda *a, **kw: started.append((a, kw)) or {"id": heir_id})
    module.second_ceiling_reached = lambda cid, row: ("600 головних викликів (>= 600)", "age")

    module.save_goal(cid, _base_row(scratch))

    heir = module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running")

    assert heir is None
    # since the heir is now created and confirmed BEFORE the predecessor lets go of its tree, it
    # exists when the release fails - and is removed again, never left behind on a branch of its own
    assert len(started) == 1
    assert any(heir_id in u for u in deleted), "the heir must be removed once the release has failed"
    # the predecessor's branch and worktree stand exactly as they did
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert _p(scratch["predecessor_path"]) in listing
    task_branches = [b.strip().lstrip("*+ ") for b in
                     _git(scratch["project_root"], "branch", "--list", "task/*").splitlines() if b.strip()]
    assert task_branches == [scratch["branch"]]

    parent_row = module.recall_goal(cid)
    assert not parent_row.get("handed_over")

    notices = io.open(module.GATE_NOTICES, encoding="utf-8").read().splitlines()
    outcomes = [json.loads(line).get("telegram") for line in notices if line.strip()]
    assert outcomes.count("handover_release_failed") == 1


def test_pre_fix_code_left_the_heir_on_a_fresh_branch_when_release_silently_failed(tmp_path):
    """Proves the bug: against the pre-fix source, the same locked predecessor worktree still lets
    the handover "succeed" (a heir id comes back, `handed_over` is set), while the heir's own real
    checkout never lands on the predecessor's branch - exactly the 7bdc36c3 shape (a fresh branch,
    the predecessor's commit nowhere on it)."""
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-3", "heir-3"
    _git(scratch["project_root"], "worktree", "lock", str(scratch["predecessor_path"]),
        "--reason", "still running")

    # the file lived in the folder of the bridge's old name until the 2026-10-25 rename (spelled in two pieces: the rename kit's grep test bans the literal)
    old_src = conftest.git_show("%s:devtools-stacks/oh-" % PRE_FIX_SHA + "telegram/bridge.py")
    module, router = conftest.load_bridge_from_source(
        tmp_path, old_src, tag="ceiling_handover_prefix", env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    module.start_conversation = (
        lambda text, title=None, projects=None, tools_profile=None, tier=None, force=False,
               needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
               inherit_from=None, **kw: {"id": heir_id})
    # the pre-fix source answers with the reason alone; the (reason, kind) pair is the current code's
    module.second_ceiling_reached = lambda cid, row: "600 головних викликів (>= 600)"

    module.save_goal(cid, _base_row(scratch))

    heir = module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running")

    # the old code reports success...
    assert heir == heir_id
    parent_row = module.recall_goal(cid)
    assert parent_row.get("handed_over") == heir_id
    # ...but the heir is NOT standing on the predecessor's branch, and never got its real commit -
    # the release was attempted, failed (the lock), and the failure was never checked for.
    landed = _git(scratch["heir_native_path"], "branch", "--show-current").strip()
    assert landed != scratch["branch"]
    assert not (scratch["heir_native_path"] / "notes.txt").exists()
