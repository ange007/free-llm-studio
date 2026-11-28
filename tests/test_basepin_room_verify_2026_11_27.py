"""`rigcore.panel.dispatching`'s base pin room-time check (design 2026-11-27, project base branch and sync
health): the room-level half of the base pin gate. The preflight half asks the canonical checkout and, for a
confirmed pinned match, records the pin's facts on the dispatch's state (`_Dispatch.base_pin`): the branch,
the base tip the fresh probe resolved, the exact common dir it read it from, the policy revision.
`_tag_and_brief` then re-asks the question of the tree the room will actually run in - through the CANVAS'S
OWN SHELL (the canvas's bash endpoint, the seam `worktrees.merge_stage0_head` uses), the room's execution
context: a `git -C` in the panel's process is a different context that merely shares a path string, and a
canvas that disagrees with the panel is the one the room will see, so it is the one held to the pin. The
facts are read in ONE canvas command (one answer - no fact from a moment before the others), with the path
quoted as shell argv (`shlex.quote`) and no `safe.directory` override (the canvas's own trust config
answers; a tree its git does not trust names no facts, and an unknown fact is a refusal): the tree's exact
top-level (the room's path must be its own tree, not a directory under another), the tree's own git dir
(which must differ from the common dir - a linked worktree, not a plain checkout), the repository identity
(the exact git common dir), the task branch, the starting SHA (the pinned base tip) - and the pin re-read
FRESH (a policy that lifted or moved in between is not briefed over). A start the pin cannot
verify - a continued previous attempt's branch, a checkpoint, a stage-0 carry - is refused the same way; a
pinned `from_scratch` is refused even earlier, in the preflight, because its reset is a mutation to the
project's CONFIGURED base (a `git branch -f` on the task's branch) that the pin does not confirm, and it must
not run before the refusal. The pinned flow also does not run the auto origin repair (a fetch, a possible
fast-forward of the local base) over the pinned base before a mutation. A refusal drops the room the canvas
already made (the same safe drop a refused continuation uses) and the brief is never sent. Off (the default),
and for every unpinned project, none of this is asked at all."""
import json
import os
import shlex
import subprocess
import types

import pytest

import conftest

PROJ = "proj"
CID = "abcd1234" * 4
NATIVE = "openhands/abcd1234"
ROOM_BRANCH = "task/proj-t1-abcd1234"     # what rig_branch_name cuts for this project, task and cid


@pytest.fixture
def D(review_server):
    """`rigcore.panel.dispatching` - the same module the loaded `review_server` star-imported its names from."""
    import rigcore.panel.dispatching as module
    return module


@pytest.fixture
def enforce(D, monkeypatch):
    """The opt-in ON, through the one reader (`BASE_PIN_ENFORCE` in the environment; conftest points `RIG_CONF`
    at a file that does not exist, so the environment is the whole answer here). Off is the default on a test host."""
    monkeypatch.setenv(D._dispatch_config.BASE_PIN_ENFORCE_NAME, "1")
    assert D._dispatch_config.base_pin_enforce() is True
    return D._dispatch_config


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`pin`/`unpin` hold the project's policy lock, whose lease lives under the projects root
    (`rigcore.common.policylock`): that root is this test's tmp, never the host's default."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


def _reg():
    """`rigcore.common.settings` pointed at this test's own store (conftest's autouse fixture sets the env var)."""
    return conftest.registry()


def _store_path():
    return conftest.registry_store()


def _good_store():
    """A clean, ordinary settings store: an ordinary settings write, no pin records at all."""
    _reg().write({"theme": "dark"}, "bootstrap")


def _bp():
    import rigcore.common.basepinstore as module
    return module


def _git(root, *args):
    done = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, "git %s failed: %s" % (" ".join(args), done.stderr[:400])
    return done.stdout


def _repo(root):
    """The project's own tree on its base branch, two commits: (first, tip)."""
    os.makedirs(root)
    _git(root, "init", "-b", "base")
    with open(os.path.join(root, "file.txt"), "w", encoding="utf-8") as handle:
        handle.write("base\n")
    _git(root, "-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "add", "-A")
    _git(root, "-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "commit", "-m", "the base")
    first = _git(root, "rev-parse", "HEAD").strip()
    with open(os.path.join(root, "more.txt"), "w", encoding="utf-8") as handle:
        handle.write("more\n")
    _git(root, "-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "add", "-A")
    _git(root, "-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "commit", "-m", "the tip")
    return first, _git(root, "rev-parse", "HEAD").strip()


def _room_wt(root, branch, at):
    """The room's linked worktree of the project's own repository: a fresh branch at `at`, under the project's
    rooms area (the canvas's own layout depth, the one the pointer fix's relative path assumes)."""
    wt = os.path.join(root, "rooms", branch.rsplit("/", 1)[-1])
    _git(root, "worktree", "add", wt, "-b", branch, at)
    return wt


def _pinned_room(review_server, D, enforce, at="tip"):
    """A pinned project whose canonical checkout the fresh probe confirms, and a room's linked worktree of its
    repository at `at` ("tip" or "first"): (the pin's facts the preflight recorded, the worktree)."""
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    first, tip = _repo(root)
    _good_store()
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    wt = _room_wt(root, NATIVE, first if at == "first" else tip)
    state = D._base_pin_check(PROJ)
    assert state["ok"], state
    return state["pin"], wt


def _exec_endpoint(review_server, posts, world=(), answer=None):
    """The canvas's bash endpoint, the seam the panel uses for a room's tree: the dispatch's own command string,
    run where the canvas's shell sees it. `world` maps a canvas path to the tree the canvas actually has at
    that path (identity by default: the canvas sees what the panel sees - the disagreement tests are the ones
    that map it elsewhere); `answer`, when given, answers for the canvas outright (a canned fact, for the case
    a fixture cannot build: a tree the canvas sees ON the pinned base branch, which git itself would not give
    up while the canonical checkout holds it).

    When a remap moves git to the shadow tree's own path, the TOP line is re-anchored to the ASKED path: on a
    real canvas the tree at the asked path is rooted at that path (its top-level is the asked path itself);
    the shadow merely stands in for its contents. Every other fact (the common dir, the branch, the HEAD) is
    the shadow tree's own."""
    def endpoint(url, body=None, **k):
        posts.append((url, body))
        if url != review_server.CANVAS + "/api/bash/execute_bash_command":
            return {}
        command = str((body or {}).get("command") or "")
        if answer is not None:
            canned = answer(command)
            if canned is not None:
                return canned
        remapped = None
        for canvas_path, host_path in world:
            quoted = shlex.quote(canvas_path)
            if quoted in command:
                command = command.replace(quoted, shlex.quote(host_path))
                remapped = (canvas_path, host_path)
        done = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=60)
        stdout = done.stdout
        if remapped:
            stdout = stdout.replace("TOP " + remapped[1] + "\n", "TOP " + remapped[0] + "\n", 1)
        return {"stdout": stdout, "stderr": done.stderr,
                "exit_code": done.returncode, "error": "" if done.returncode == 0 else str(done.returncode)}
    return endpoint


def _canvas_world(review_server, posts, world=(), answer=None):
    """Point the panel's canvas post at a canvas whose shell is real git in `world`."""
    review_server.post_json = _exec_endpoint(review_server, posts, world, answer)


def _check(D, pin, wt, expected, continued="", fresh_base=None, carried=None):
    return D._base_pin_room_check(PROJ, "t1", pin, wt, expected, continued, fresh_base, carried)


def _task_file(root):
    os.makedirs(os.path.join(root, "docs", "TASKS"), exist_ok=True)
    with open(os.path.join(root, "docs", "TASKS", "t1.md"), "w", encoding="utf-8") as handle:
        handle.write("# t1\n\n- [ ] a box\n")


def _wire_room(review_server, monkeypatch, D, workdir, world=()):
    """Everything around the room phase, stubbed the way the dispatch tests do: the canvas answers, the guard is
    wired, nothing else moves. The room's own tree - and the canvas shell the dispatch asks it through - is
    real, in `world`."""
    posts = []
    review_server.post_json = _exec_endpoint(review_server, posts, world)
    review_server.dash_tasks = lambda: {PROJ: {"open": [{"id": "t1", "boxes": 0, "todo": 0}]}}
    review_server.lane_pause = lambda: None
    review_server._onbase = None
    review_server.rig_origin = None
    review_server.canvas = lambda path, timeout=60: {"workspace": {"working_dir": workdir}, "tags": {}}
    review_server.repoint_to_working_branch = lambda *a, **k: ""
    monkeypatch.setattr(D._roomsweeps, "published_shape", lambda project: "")
    monkeypatch.setattr(D._roomsweeps, "serverkit_serves", lambda project: (False, ""))
    monkeypatch.setattr(D._roomsweeps, "refresh_shapes", lambda why: (True, "ok"))
    monkeypatch.setattr(D._worktrees, "carried_base", lambda project, task: None)
    monkeypatch.setattr(D._worktrees, "room_preflight", lambda project: ([], []))
    monkeypatch.setattr(D._worktrees, "redispatch_base", lambda project, task: None)
    monkeypatch.setattr(D._worktrees, "continue_task_branch", lambda *a, **k: ("", "", ""))
    monkeypatch.setattr(D._pageactions, "task_dispatch_hold_detail", lambda project, task: ("", ""))
    monkeypatch.setattr(D._roomguard, "dispatch_project_guard", lambda *a, **k: None)
    monkeypatch.setattr(D._roomguard, "room_guard_stored", lambda cid, sent: True)
    monkeypatch.setattr(D._roomguard, "room_guard_wired", lambda cid, sent: "")
    monkeypatch.setattr(D._roomguard, "stamp_start_head", lambda *a, **k: None)
    monkeypatch.setattr(D._roomguard, "note_room_opened", lambda *a, **k: None)
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: "room deleted")
    monkeypatch.setattr(D._roomstops, "rig_notify_rooms", lambda *a: None)
    monkeypatch.setattr(D._dispatch, "profile_for", lambda *a, **k: ("default", "the test's choice"))
    monkeypatch.setattr(D._dispatch, "resolve_agent_profile", lambda chosen, fresh=True: (7, "default", ""))
    monkeypatch.setattr(D._dispatch, "canvas_hooks", lambda: {"pre_tool_use": [{"matcher": "*", "hooks": [{"command": "guard"}]}]})
    # The real `room_spec` answers a `RoomSpec`; the dispatch reads `spec.room_cid` for the in-flight
    # reservation the room's record carries before the canvas is asked, so the stub must carry it too.
    monkeypatch.setattr(D._dispatch, "room_spec", lambda *a, **k: types.SimpleNamespace(room_cid=CID, spec=True))
    monkeypatch.setattr(D._dispatch, "create_room", lambda spec, **k: {"id": CID, "keyed": "", "key_why": ""})
    monkeypatch.setattr(D._attemptlane, "attempt_lane_rule", lambda project, task, path: ("code", "the test's rung", ""))
    return posts


# --------------------------------------------------------------- the facts the preflight hands to the room

def test_the_confirmed_match_carries_the_pin_facts_the_room_will_be_verified_against(review_server, D, enforce):
    pin, _wt = _pinned_room(review_server, D, enforce)
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    assert pin == {"branch": "base",
                   "base_commit": _git(root, "rev-parse", "base").strip(),
                   "common_dir": os.path.normpath(os.path.join(root, ".git")),
                   "revision": 1}, pin


def test_off_the_check_carries_no_pin_facts(review_server, D):
    import rigcore.common.config as C
    assert C.base_pin_enforce() is False, "no BASE_PIN_ENFORCE in the test environment: the default is off"
    assert D._base_pin_check(PROJ)["pin"] == ""


def test_a_confirmed_unpinned_project_carries_its_receipt_not_the_off_answer(review_server, D, enforce):
    # The gate ON and the store confirmed unpinned: the answer carries the RECEIPT (branch "", the revision the
    # store holds) - never the off answer (""), which carries no revision at all. The tombstone carries its own
    # revision, never a reset: that is the ABA the room-time check compares by.
    _good_store()
    assert D._base_pin_check(PROJ) == {
        "ok": True, "why": "", "note": "unpinned (revision 0) - the legacy base resolution",
        "pin": {"branch": "", "revision": 0}}
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _repo(root)
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    assert _bp().unpin(PROJ, 1) == ("", 2)
    got = D._base_pin_check(PROJ)
    assert got == {"ok": True, "why": "", "note": "unpinned (revision 2) - the legacy base resolution",
                   "pin": {"branch": "", "revision": 2}}, got


# ------------------------------------------------- the starts the pin cannot verify: refused before anything is read

def test_a_start_the_pin_cannot_verify_is_refused_before_anything_is_read(review_server, D, enforce, monkeypatch):
    pin, wt = _pinned_room(review_server, D, enforce)
    reads = []
    monkeypatch.setattr(D._basepinstore, "read_pin",
                        lambda project: reads.append(1) or (D._basepinstore.PINNED,
                                                            {"project": project, "branch": "base", "revision": 1}))
    posts = []
    _canvas_world(review_server, posts)
    carried = _check(D, pin, wt, NATIVE, carried={"sha": "a" * 40})
    assert "stage-0 head" in carried, carried
    checkpoint = _check(D, pin, wt, NATIVE, fresh_base={"line": "from checkpoint c1"})
    assert "checkpoint" in checkpoint and "c1" in checkpoint, checkpoint
    continued = _check(D, pin, wt, NATIVE, continued="task/proj-t1-00000000")
    assert "does not continue" in continued and "task/proj-t1-00000000" in continued, continued
    assert reads == [], "a variant the pin cannot verify is refused before the store is re-read"
    assert not [url for url, _b in posts if url.endswith("/bash/execute_bash_command")], \
        "and before the canvas is asked"


def test_a_pinned_from_scratch_is_refused_before_its_reset_runs(review_server, D, enforce, monkeypatch):
    # "From a clean base" is a mutation before it is a start: the reset would move the task's branch to the
    # project's CONFIGURED base (`git branch -f`), which for a pinned project need not be the pinned branch -
    # so the refusal is in the preflight, before `_open_room` can touch the branch, and no room is created.
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _first, _tip = _repo(root)
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    _task_file(root)
    task_file = os.path.join(root, "docs", "TASKS", "t1.md")
    posts = _wire_room(review_server, monkeypatch, D, "")
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    resets, created = [], []
    monkeypatch.setattr(D._worktrees, "reset_task_branch", lambda *a, **k: resets.append(a) or (True, "reset"))
    monkeypatch.setattr(D._dispatch, "create_room", lambda *a, **k: created.append(a) or {"id": CID, "keyed": "", "key_why": ""})
    answer, status = D.dispatch_task("t1", PROJ, from_scratch=True)
    assert status == 409 and answer["ok"] is False and answer["gate"] == "basepin", (status, answer)
    assert "from a clean base" in answer["error"] and "configured base" in answer["error"], answer
    assert resets == [], "the refusal is before the reset: the task's branch is not moved"
    assert created == [], "and no room is created"
    assert not [url for url, _b in posts if url.endswith("/bash/execute_bash_command")], \
        "the canvas is not asked: the pin refuses the start, not the tree"
    assert [n for n in notes if n[0] == "base pin REFUSED" and "from a clean base is refused" in n[2]], notes
    assert open(task_file, encoding="utf-8").read().startswith("# t1"), "the task file is not touched either"


# ------------------------------------------------- a policy that moved between the preflight and the room is not briefed over

def test_a_policy_that_moved_between_the_preflight_and_the_room_is_refused(review_server, D, enforce):
    pin, wt = _pinned_room(review_server, D, enforce)
    posts = []
    _canvas_world(review_server, posts)
    assert _bp().unpin(PROJ, 1) == ("", 2)
    lifted = _check(D, pin, wt, NATIVE)
    assert "no longer on record" in lifted and "unpinned" in lifted, lifted
    assert _bp().pin(PROJ, "other", 2) == ("", 3)
    moved = _check(D, pin, wt, NATIVE)
    assert "moved between the preflight and the room" in moved and "other" in moved, moved
    assert not [url for url, _b in posts if url.endswith("/bash/execute_bash_command")], \
        "a policy that moved is refused before the canvas is asked"


def test_a_store_that_became_unreadable_before_the_brief_is_a_refusal(review_server, D, enforce):
    pin, wt = _pinned_room(review_server, D, enforce)
    with open(_store_path(), "w", encoding="utf-8") as handle:
        handle.write('{"base_pins')
    posts = []
    _canvas_world(review_server, posts)
    why = _check(D, pin, wt, NATIVE)
    assert "cannot be re-read" in why, why
    assert not [url for url, _b in posts if url.endswith("/bash/execute_bash_command")]


# ------------------------------------------------- the tree the room will run in: asked of the canvas's own shell

def test_the_verified_start_passes_the_room_time_check(review_server, D, enforce):
    pin, wt = _pinned_room(review_server, D, enforce)
    posts = []
    _canvas_world(review_server, posts)
    assert _check(D, pin, wt, NATIVE) == ""
    execs = [body for url, body in posts if url.endswith("/bash/execute_bash_command")]
    assert len(execs) == 1, "one canvas command, one answer - no fact from a moment before the others"
    command = str(execs[0]["command"])
    assert execs[0]["timeout"] == 60, execs[0]
    # the path reaches the shell as one quoted argv argument, once per fact: five facts, five probes
    assert command.count(shlex.quote(wt)) == 5, command
    for probe in ("rev-parse --show-toplevel", "rev-parse --absolute-git-dir",
                  "rev-parse --path-format=absolute --git-common-dir", "branch --show-current",
                  "rev-parse HEAD"):
        assert probe in command, (probe, command)
    assert "safe.directory" not in command, "the canvas's own trust config answers: no override"


def test_a_tree_of_another_repository_is_not_the_pin(review_server, D, enforce):
    pin, _wt = _pinned_room(review_server, D, enforce)
    other = os.path.join(review_server.PROJECTS_ROOT, "other")
    _first, tip = _repo(other)
    other_wt = os.path.join(other, "rooms", "ef012345")
    _git(other, "worktree", "add", other_wt, "-b", "openhands/ef012345", tip)
    posts = []
    _canvas_world(review_server, posts)
    why = _check(D, pin, other_wt, "openhands/ef012345")
    assert "not linked to the repository the pin was read from" in why, why


def test_the_branch_the_room_runs_on_must_be_the_task_branch_and_not_the_base(review_server, D, enforce):
    pin, wt = _pinned_room(review_server, D, enforce)
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    tip = _git(root, "rev-parse", "base").strip()
    posts = []
    _canvas_world(review_server, posts)
    wrong = _check(D, pin, wt, "something-else")
    assert "not the task branch" in wrong, wrong
    # a tree the canvas answers with no branch (detached): not briefed on a branch the pin cannot name
    detached = os.path.join(root, "rooms", "detached1")
    _git(root, "worktree", "add", "--detach", detached, tip)
    _canvas_world(review_server, posts, world=((wt, detached),))
    unresolvable = _check(D, pin, wt, "something-else")
    assert "could not be resolved" in unresolvable, unresolvable
    # the pinned base branch itself is not a room's branch - the canvas answers with it (a fixture cannot
    # build this for real: git will not give up a branch to a second worktree while the canonical checkout
    # holds it, and the confirmed pin means the canonical checkout holds the pinned branch)
    def canned(command):
        return {"stdout": "TOP %s\nGITDIR %s\nCOMMON %s\nBRANCH base\nHEAD %s\n" % (
                    wt, os.path.join(root, ".git", "worktrees", "abcd1234"), os.path.join(root, ".git"), tip),
                "stderr": "", "exit_code": 0}
    _canvas_world(review_server, posts, answer=canned)
    on_base = _check(D, pin, wt, "base")
    assert "pinned base branch" in on_base, on_base


def test_a_room_without_its_own_linked_worktree_is_refused(review_server, D, enforce):
    import rigcore.common.config as C
    pin, _wt = _pinned_room(review_server, D, enforce)
    posts = []
    _canvas_world(review_server, posts)
    assert "no linked worktree" in _check(D, pin, "", NATIVE)
    # the project's own canvas path: the shared checkout a room must not edit
    assert "no linked worktree" in _check(D, pin, C.canvas_project_path(PROJ), NATIVE)
    assert not [url for url, _b in posts if url.endswith("/bash/execute_bash_command")], \
        "the canvas is not asked for a tree the panel does not recognize as the room's own"


def test_a_room_cut_from_a_base_that_moved_is_refused_with_both_shas(review_server, D, enforce):
    pin, wt = _pinned_room(review_server, D, enforce, at="first")
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    first = _git(root, "rev-list", "--max-parents=0", "base").strip()
    tip = _git(root, "rev-parse", "base").strip()
    posts = []
    _canvas_world(review_server, posts)
    why = _check(D, pin, wt, NATIVE)
    assert "starts at" in why and "pinned base tip" in why, why
    assert first[:12] in why and tip[:12] in why, (first, tip, why)


def test_a_tree_the_canvas_shell_cannot_answer_for_is_refused(review_server, D, enforce):
    # the canvas path exists to the panel, but the canvas's git cannot change into it (no tree there, or
    # a tree its git does not trust): every fact is UNKNOWN, and an unknown fact is a refusal - never an
    # assumption
    pin, wt = _pinned_room(review_server, D, enforce)
    posts = []
    missing = os.path.join(review_server.PROJECTS_ROOT, "nowhere", "no-such-tree")
    _canvas_world(review_server, posts, world=((wt, missing),))
    why = _check(D, pin, wt, NATIVE)
    assert "named no facts at all" in why, why


def test_a_room_path_under_its_tree_is_not_the_tree(review_server, D, enforce):
    # a directory UNDER the room's worktree, for the room's workdir: the canvas's top-level is the
    # worktree's, not the path - the room would run under a parent's tree, which the pin does not confirm
    pin, wt = _pinned_room(review_server, D, enforce)
    inner = os.path.join(wt, "deeper")
    os.makedirs(inner)
    posts = []
    _canvas_world(review_server, posts)
    why = _check(D, pin, inner, NATIVE)
    # the check only fires when the canvas's top-level is NOT the room's path (a matching top-level is
    # verified, not refused); the room's path and the named top-level share a long prefix, so the refusal
    # names them in its own 120-char form
    assert "not its tree's top-level" in why, why
    assert inner[:120] in why, (inner, why)


def test_a_canvas_that_names_a_parent_top_level_is_not_the_room_tree(review_server, D, enforce):
    # the fake the world cannot build: every fact correct EXCEPT the top-level, which the canvas names as
    # the workdir's PARENT. A panel reading only the common dir, the branch and the HEAD would have
    # verified this canvas - the exact top-level is what holds the line
    pin, wt = _pinned_room(review_server, D, enforce)
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    tip = _git(root, "rev-parse", "base").strip()
    parent = os.path.dirname(wt)

    def canned(command):
        return {"stdout": "TOP %s\nGITDIR %s\nCOMMON %s\nBRANCH %s\nHEAD %s\n" % (
                    parent, os.path.join(root, ".git", "worktrees", "abcd1234"),
                    os.path.join(root, ".git"), NATIVE, tip),
                "stderr": "", "exit_code": 0}
    posts = []
    _canvas_world(review_server, posts, answer=canned)
    why = _check(D, pin, wt, NATIVE)
    assert "not its tree's top-level" in why, why
    # the named top-level (the parent) and the room's path share a long prefix, so the refusal names it in
    # its own 120-char form
    assert parent[:120] in why, (parent, why)


def test_a_plain_checkout_answer_is_not_a_linked_worktree(review_server, D, enforce):
    # the fake the world cannot build at the room's path with the pin's own common dir: a PLAIN checkout -
    # the tree's git dir IS its common dir. A linked worktree always carries its own `worktrees/<name>`
    # git dir, and a room must not run in a plain checkout
    pin, wt = _pinned_room(review_server, D, enforce)
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    tip = _git(root, "rev-parse", "base").strip()
    common = os.path.join(root, ".git")

    def canned(command):
        return {"stdout": "TOP %s\nGITDIR %s\nCOMMON %s\nBRANCH %s\nHEAD %s\n" % (
                    wt, common, common, NATIVE, tip),
                "stderr": "", "exit_code": 0}
    posts = []
    _canvas_world(review_server, posts, answer=canned)
    why = _check(D, pin, wt, NATIVE)
    assert "plain checkout" in why and "linked worktree" in why, why


def test_a_canvas_shell_that_does_not_answer_holds_the_brief(review_server, D, enforce):
    pin, wt = _pinned_room(review_server, D, enforce)

    def flaky(url, body=None, **k):
        raise RuntimeError("canvas unreachable")
    review_server.post_json = flaky
    why = _check(D, pin, wt, NATIVE)
    assert "canvas shell did not answer" in why, why


# ------------------------------------------------- the full dispatch: the brief goes only when the canvas's tree verifies

def test_a_pinned_room_that_verifies_gets_its_brief(review_server, D, enforce, monkeypatch):
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _first, tip = _repo(root)
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    wt = _room_wt(root, NATIVE, tip)
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, wt)
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    dropped = []
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: dropped.append(a) or "room deleted")
    kept = open(_store_path(), encoding="utf-8").read()
    marks = []

    def create_room(spec, **k):
        path = os.path.join(D._dispatch_config.SNAP_DIR, spec.room_cid + ".goal.json")
        marks.append(json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None)
        return {"id": CID, "keyed": "", "key_why": ""}
    monkeypatch.setattr(D._dispatch, "create_room", create_room)
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 200 and answer["ok"] and answer["cid"] == CID, (status, answer)
    assert answer["branch"] == ROOM_BRANCH, answer
    # The in-flight reservation stands on the record while the canvas is asked, carrying the gate's own
    # pin facts (the gate on here: the store read under the project's policy lock, not a guess).
    assert marks and marks[0] is not None and marks[0].get("base_pin_reservation") == \
        {PROJ: {"branch": "base", "revision": 1}}, marks
    record = os.path.join(D._dispatch_config.SNAP_DIR, CID + ".goal.json")
    assert json.load(open(record, encoding="utf-8")).get("base_pin_reservation") is None, \
        "the room runs: the canvas leg answers for it, and the mark comes off"
    briefs = [body for url, body in posts if url.endswith("/events")]
    assert len(briefs) == 1 and briefs[0].get("run") is False, "one brief, sent run:false, after the tree verified"
    assert [url for url, _body in posts if url.endswith("/run")] == [review_server.CANVAS + "/api/conversations/%s/run" % CID]
    execs = [i for i, (url, _b) in enumerate(posts) if url.endswith("/bash/execute_bash_command")]
    briefs_i = [i for i, (url, _b) in enumerate(posts) if url.endswith("/events")]
    assert len(execs) == 1 and len(briefs_i) == 1 and max(execs) < briefs_i[0], \
        "the canvas was asked its five facts in one command, and the brief went only after the tree verified"
    assert dropped == [], "a verified room is not dropped"
    assert open(_store_path(), encoding="utf-8").read() == kept, "the room-time check reads the store, never writes it"
    assert [n for n in notes if n[0] == "base pin" and "pinned base at %s" % tip[:12] in n[2]], notes


def test_a_pinned_room_cut_from_a_moved_base_is_dropped_without_its_brief(review_server, D, enforce, monkeypatch):
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    first, tip = _repo(root)
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    wt = _room_wt(root, NATIVE, first)      # the branch sits one commit behind the base tip
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, wt)
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    dropped = []
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: dropped.append(a) or "room deleted")
    notified = []
    monkeypatch.setattr(D._roomstops, "rig_notify_rooms", lambda *a: notified.append(a))
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 409 and answer["ok"] is False and answer["gate"] == "basepin" and answer["cid"] == CID, (status, answer)
    assert "starts at %s" % first[:12] in answer["error"] and "pinned base tip %s" % tip[:12] in answer["error"], answer
    assert not [url for url, _body in posts if url.endswith("/events")], "the brief is never sent past the refusal"
    assert len(dropped) == 1 and dropped[0][:3] == (CID, PROJ, wt), dropped
    assert len(notified) == 1 and "room %s dropped" % CID[:8] in notified[0][0], notified
    assert [n for n in notes if n[0] == "room REFUSED: the tree is not the pin's start"], notes


def test_a_pinned_room_continuing_a_previous_branch_is_dropped_without_its_brief(review_server, D, enforce, monkeypatch):
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _first, tip = _repo(root)
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    wt = _room_wt(root, NATIVE, tip)
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, wt)
    monkeypatch.setattr(D._worktrees, "continue_task_branch",
                        lambda *a, **k: ("task/proj-t1-00000000", "continuing the previous attempt", ""))
    dropped = []
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: dropped.append(a) or "room deleted")
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 409 and answer["gate"] == "basepin" and answer["cid"] == CID, (status, answer)
    assert "does not continue" in answer["error"] and "task/proj-t1-00000000" in answer["error"], answer
    assert not [url for url, _body in posts if url.endswith("/events")], "the brief is never sent past the refusal"
    assert not [url for url, _body in posts if url.endswith("/bash/execute_bash_command")], \
        "a continuation is refused before the canvas is asked"
    assert len(dropped) == 1 and dropped[0][:3] == (CID, PROJ, wt), dropped


def test_a_canvas_that_disagrees_with_the_panel_is_the_one_the_room_is_held_to(review_server, D, enforce, monkeypatch):
    # The panel's view: the real worktree W at the pinned tip, every panel-side fact happy (own checkout,
    # pointer fix, branch rename attempted, branch resolved). The canvas's view: the SAME path - a different
    # tree, one commit behind the tip, on the task branch. The room runs in the canvas's context, so the
    # refusal must follow the canvas, and it does: 409 basepin, the room dropped, no brief - while the
    # panel's own tree is, all through, exactly the pinned start.
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    first, tip = _repo(root)
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    wt = _room_wt(root, NATIVE, tip)                        # the panel sees W at the tip
    shadow = os.path.join(root, "rooms", "shadow001")
    _git(root, "worktree", "add", shadow, "-b", ROOM_BRANCH, first)   # the canvas sees the same path at `first`
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, wt, world=((wt, shadow),))
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    dropped = []
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: dropped.append(a) or "room deleted")
    answer, status = D.dispatch_task("t1", PROJ)
    assert _git(wt, "rev-parse", "HEAD").strip() == tip, "the panel's own tree is exactly the pinned start"
    assert status == 409 and answer["ok"] is False and answer["gate"] == "basepin" and answer["cid"] == CID, (status, answer)
    assert "starts at %s" % first[:12] in answer["error"] and "pinned base tip %s" % tip[:12] in answer["error"], answer
    assert not [url for url, _body in posts if url.endswith("/events")], "the brief is never sent"
    execs = [_body for url, _body in posts if url.endswith("/bash/execute_bash_command")]
    assert execs and all(shlex.quote(wt) in str(b["command"]) for b in execs), \
        "the facts were asked of the canvas's shell, for the canvas's own path"
    assert len(dropped) == 1 and dropped[0][:3] == (CID, PROJ, wt), dropped
    assert [n for n in notes if n[0] == "room REFUSED: the tree is not the pin's start"], notes


def test_the_origin_repair_is_not_run_over_a_pinned_base(review_server, D, enforce, monkeypatch):
    # the auto origin repair fetches origin and may fast-forward the local base - a mutation of the very
    # branch the pin holds. On the pinned flow it is not run before the room is asked; the room-time check
    # holds the line instead (a tree off the pinned tip is dropped, not briefed).
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _first, tip = _repo(root)
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    wt = _room_wt(root, NATIVE, tip)
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, wt)
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    checked = []
    monkeypatch.setattr(review_server, "rig_origin", _OriginSpy(checked), raising=False)
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 200 and answer["ok"], (status, answer)
    assert checked == [], "pinned: the auto origin repair (fetch, fast-forward) is not run over the pinned base"
    assert [n for n in notes if n[0] == "origin-check SKIPPED" and "pinned project" in n[2]], notes


def test_the_origin_repair_runs_for_an_unpinned_project_as_before(review_server, D, enforce, monkeypatch):
    # the gate is on but the store confirms the project UNPINNED: the legacy flow runs exactly as before,
    # origin repair included.
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _first, _tip = _repo(root)
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, "")
    review_server.note_action = lambda *a: None
    checked = []
    monkeypatch.setattr(review_server, "rig_origin", _OriginSpy(checked), raising=False)
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 200 and answer["ok"], (status, answer)
    assert len(checked) == 1 and checked[0][0] == root, "unpinned: the legacy origin repair runs exactly as before"


def _reads_then(preflight_state, then_state):
    """A `read_pin` that answers `preflight_state` (a `(state, value)` pair) to the preflight's fresh read and
    `then_state` to the room-time check's - the policy that moved BETWEEN the two reads of one dispatch."""
    seen = {"n": 0}

    def read_pin(project):
        state, value = preflight_state if seen["n"] == 0 else then_state
        seen["n"] += 1
        return state, dict(value, project=project)
    return read_pin


def test_a_pin_that_lands_between_the_preflight_and_the_brief_drops_the_room_without_its_brief(review_server, D, enforce, monkeypatch):
    # The gate ON, the preflight confirmed the project UNPINNED at revision 0 (the receipt rides to the
    # room-time check). A pin that lands BETWEEN the preflight's read and the room-time check's re-read is a
    # policy the start did not read: the room the canvas already made is dropped, the brief is never sent -
    # even though every legacy start the preflight allowed is still the one this room would run.
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _repo(root)
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, "")
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    dropped = []
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: dropped.append(a) or "room deleted")
    monkeypatch.setattr(D._basepinstore, "read_pin", _reads_then(
        (D._basepinstore.UNPINNED, {"revision": 0}),
        (D._basepinstore.PINNED, {"branch": "base", "revision": 1})))
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 409 and answer["ok"] is False and answer["gate"] == "basepin" and answer["cid"] == CID, (status, answer)
    assert "was set" in answer["error"] and "revision 0" in answer["error"], answer
    assert not [url for url, _body in posts if url.endswith("/events")], "the brief is never sent past the refusal"
    assert len(dropped) == 1 and dropped[0][:2] == (CID, PROJ), dropped
    assert [n for n in notes if n[0] == "room REFUSED: the pin's policy moved before the brief"], notes


def test_a_revision_that_moved_and_came_back_between_the_two_reads_is_a_refusal_too(review_server, D, enforce, monkeypatch):
    # Pin, then unpin, between the preflight's read and the room-time check's: the store reads unpinned again,
    # but at revision 2, not the receipt's 0 - the ABA the monotonic revision exists to refuse. "Still
    # unpinned" is not the question; "still UNPINNED AT THE REVISION" is.
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _repo(root)
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, "")
    review_server.note_action = lambda *a: None
    dropped = []
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: dropped.append(a) or "room deleted")
    monkeypatch.setattr(D._basepinstore, "read_pin", _reads_then(
        (D._basepinstore.UNPINNED, {"revision": 0}),
        (D._basepinstore.UNPINNED, {"revision": 2})))
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 409 and answer["gate"] == "basepin", (status, answer)
    assert "moved" in answer["error"] and "revision 0" in answer["error"] and "reads 2" in answer["error"], answer
    assert not [url for url, _body in posts if url.endswith("/events")], "the brief is never sent past the refusal"
    assert len(dropped) == 1, dropped


def test_a_receipt_that_still_stands_gets_its_brief_as_before(review_server, D, enforce, monkeypatch):
    # The gate ON, the preflight confirmed the project UNPINNED at revision 0, and the store still reads
    # unpinned at revision 0 at the last moment before the brief: the dispatch runs the legacy way, the brief
    # goes - the room-time check asked the store and read the receipt it carries.
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    _repo(root)
    _task_file(root)
    posts = _wire_room(review_server, monkeypatch, D, "")
    review_server.note_action = lambda *a: None
    dropped = []
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: dropped.append(a) or "room deleted")
    reads = []
    monkeypatch.setattr(D._basepinstore, "read_pin",
                        lambda project: (reads.append(1) or (D._basepinstore.UNPINNED, {"project": project, "revision": 0})))
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 200 and answer["ok"] and answer["cid"] == CID, (status, answer)
    briefs = [body for url, body in posts if url.endswith("/events")]
    assert len(briefs) == 1 and briefs[0].get("run") is False, "the brief went, after the receipt re-read"
    assert dropped == [], "a receipt that still stands is not dropped"
    assert len(reads) >= 2, "the preflight read the store, and the room-time check re-read it before the brief"


def test_off_the_room_time_check_is_never_asked(review_server, D, monkeypatch):
    """The default host: the legacy dispatch is unchanged - the room's tree is not asked for the pin at all,
    and a missing store is not read on its way."""
    import rigcore.common.config as C
    assert C.base_pin_enforce() is False
    assert not os.path.exists(_store_path())
    posts = _wire_room(review_server, monkeypatch, D, "")      # the canvas names no workdir at all
    review_server.note_action = lambda *a: None
    called = []
    monkeypatch.setattr(D, "_base_pin_room_check", lambda *a, **k: called.append(a) or "")
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 200 and answer["ok"], (status, answer)
    assert called == [], "off: the room-time check is never asked"
    assert not [url for url, _b in posts if url.endswith("/bash/execute_bash_command")], \
        "off: the canvas is never asked for the pin"
    assert not os.path.exists(_store_path()), "off: the dispatch did not create the store"


class _OriginSpy:
    """A `rig_origin` module stand-in: records every `check_and_fix`, changes nothing."""

    def __init__(self, checked):
        self.checked = checked

    def check_and_fix(self, path, apply=True, fetch_timeout=15):
        self.checked.append((path, apply))
        return {"action": "skip", "reason": "stubbed", "detail": {}}
