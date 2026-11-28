"""projbranch (rig-branchobs): the app host's read-only observer of the branch each registered project's tree has
checked out (design 2026-11-27, project base branch and sync health: the `branch` member of the host's `status`,
read by the panel's sync page as its OBSERVED server checkout).

A GET of the page is no probe: the door's `status` reads the sampler's state file only, and the door refuses the
sampler's verb; the sampler (`rig-projects branchobs tick`, the timer's unit) walks the registry's projects on a
bounded pass and records a VERIFIED EXACT CHECKOUT only - a directory of its own git, a top level of exactly that
directory, HEAD attached to a branch whose ref exists. A detached, unborn, broken or symlinked pointer, a
parent's git, a repository the registry never named and a GIT_DIR the process did not choose stay absent; git is
never trusted on a wildcard; a reading is never carried on with a fresh time.

A TYPED READING, when the door's copy of the panel's members holds a pin for the project (`base_pins`, the
monitor health of design 2026-11-27): the pass probes the verified checkout against the record - the pinned
branch's ref resolved fresh, then the checkout's own HEAD commit - and keeps the reading in the strict
probe's own words, with the project of the reading and the policy revision it was taken against; the
host's `status` relays the typed fields only while the whole row keeps its types, and a project the copy
does not pin is read legacy ({branch, at}), as a fact and no claim.
"""
import importlib
import json
import os
import re
import subprocess
import sys
import time

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "rig-projects")
SERVICE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "rig-branchobs.service")
TIMER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "rig-branchobs.timer")
FAKE_MEGA_SYNC = """#!/bin/sh
echo "LOCALPATH|REMOTEPATH"; exit 0
"""


def _git(*args, cwd=None):
    return subprocess.run(["git", "-c", "safe.directory=*"] + list(args), cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _commit(path, msg="first"):
    _git("add", "-A", cwd=str(path))
    _git("-c", "user.email=o@x", "-c", "user.name=o", "commit", "-q", "-m", msg, cwd=str(path))


def _host(tmp_path):
    """The app host's projects root: one verified checkout of each shape, and everything that is not one, plus a
    sound repository the registry never names."""
    root, data, state = tmp_path / "projects", tmp_path / "data", tmp_path / "state"
    root.mkdir()
    data.mkdir()
    state.mkdir()

    (root / "app").mkdir()
    _git("init", "-q", "-b", "main", cwd=str(root / "app"))
    (root / "app" / "main.dart").write_text("void main() {}\n")
    _commit(root / "app")

    (root / "detached").mkdir()
    _git("init", "-q", "-b", "main", cwd=str(root / "detached"))
    (root / "detached" / "f").write_text("f\n")
    _commit(root / "detached")
    _git("checkout", "-q", "--detach", cwd=str(root / "detached"))

    (root / "unborn").mkdir()
    _git("init", "-q", "-b", "main", cwd=str(root / "unborn"))

    (root / "parent").mkdir()
    _git("init", "-q", "-b", "master", cwd=str(root / "parent"))
    (root / "parent" / "top").write_text("top\n")
    (root / "parent" / "child").mkdir()
    (root / "parent" / "child" / "c").write_text("c\n")
    _commit(root / "parent")

    (root / "worktree-src").mkdir()
    _git("init", "-q", "-b", "main", cwd=str(root / "worktree-src"))
    (root / "worktree-src" / "s").write_text("s\n")
    _commit(root / "worktree-src")
    _git("branch", "side", cwd=str(root / "worktree-src"))
    _git("worktree", "add", "-q", "-b", "side-checkout", str(root / "worktree"), "side", cwd=str(root / "worktree-src"))

    (root / "broken").mkdir()
    (root / "broken" / ".git").write_text("gitdir: %s\n" % (tmp_path / "nowhere" / ".git"))

    real = tmp_path / "real-repo"
    real.mkdir()
    _git("init", "-q", "-b", "main", cwd=str(real))
    (real / "r").write_text("r\n")
    _commit(real)
    os.symlink(str(real), str(root / "link"))

    # A sound repository the path reaches only through a symlinked ANCESTOR that points outside the root:
    # lexically under the root, its resolved form is not - the regression the lexical check alone misses.
    else_dir = tmp_path / "elsewhere"
    else_dir.mkdir()
    os.symlink(str(else_dir), str(root / "linkparent"))
    (else_dir / "inner").mkdir()
    _git("init", "-q", "-b", "main", cwd=str(else_dir / "inner"))
    (else_dir / "inner" / "i").write_text("i\n")
    _commit(else_dir / "inner")

    (root / "outside").mkdir()
    _git("init", "-q", "-b", "main", cwd=str(root / "outside"))
    (root / "outside" / "x").write_text("x\n")
    _commit(root / "outside")

    projects = {k: {"unit": k, "source": {"kind": "git", "from": "mirror", "branch": "main"}}
                for k in ("app", "detached", "unborn", "parent", "parent/child", "worktree", "broken", "link",
                          "linkparent/inner", "missing")}
    (data / "units.json").write_text(json.dumps({"schema": 1, "units": {}, "projects": projects}))

    fake = tmp_path / "mega-sync"
    fake.write_text(FAKE_MEGA_SYNC)
    fake.chmod(0o755)
    env = dict(os.environ, SLOTENV_LIB=conftest.host_lib(tmp_path), RIG_SYNC_DATA=str(data),
               APP_HOST_PROJECTS_ROOT=str(root), RIG_PROJECTS_STATE=str(state), RIG_SYNC_COPY=str(tmp_path / "copy.json"),
               RIG_MEGA_SYNC=str(fake))
    return root, state, env


def _run(env, *args):
    done = subprocess.run([sys.executable, SCRIPT] + list(args), env=env, capture_output=True, text=True, timeout=180)
    return done.returncode, done.stdout, done.stderr


def _door(env, command):
    """One call through the door (the forced command's path): `command` on SSH_ORIGINAL_COMMAND, {} on stdin."""
    done = subprocess.run([sys.executable, SCRIPT, "serve"], env=dict(env, SSH_ORIGINAL_COMMAND=command), input="{}",
                          capture_output=True, text=True, timeout=180)
    lines = [l for l in done.stdout.splitlines() if l.startswith("{")]
    return json.loads(lines[-1]) if lines else {}


def _state(state):
    with open(os.path.join(str(state), "branchobs.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_the_door_status_carries_the_observers_cache_and_probes_nothing(tmp_path):
    root, _state_dir, env = _host(tmp_path)
    got = _door(env, "status")
    assert got["ok"] and "branch" in got
    assert got["branch"] == {}                                  # sound repositories exist on disk: a GET of the page runs no git
    rc, out, err = _run(env, "branchobs", "tick")
    assert rc == 0 and err == "", (out, err)
    got = _door(env, "status")
    assert got["ok"] and set(got["branch"]) == {"app", "parent", "worktree"}, got["branch"]


def test_the_pass_records_a_verified_checkout_and_only_it(tmp_path):
    root, state, env = _host(tmp_path)
    before = time.time()
    rc, out, err = _run(env, "branchobs", "tick")
    after = time.time()
    assert rc == 0 and err == "", (out, err)
    assert "ok     app is on main" in out and "ok     parent is on master" in out and "ok     worktree is on side-checkout" in out, out
    held = _state(state)
    branch = held["branch"]
    assert set(branch) == {"app", "parent", "worktree"}         # detached, unborn, parent's git, broken, symlink, missing: absent
    assert "linkparent/inner" not in branch                     # the repo is sound; the path's resolved form leaves the root: absent
    assert branch["app"] == {"branch": "main", "at": branch["app"]["at"]}
    assert branch["parent"]["branch"] == "master" and branch["worktree"]["branch"] == "side-checkout"
    assert "outside" not in branch and "outside" not in out     # the registry's projects only: no path it never named is probed
    for key in branch:
        at = branch[key]["at"]
        assert isinstance(at, int) and not isinstance(at, bool), branch[key]
        assert before - 5 <= at <= after + 5                    # the time the pass verified it, in unix seconds the panel can place


def test_a_reading_is_never_carried_with_a_fresh_time(tmp_path):
    root, state, env = _host(tmp_path)
    _rc, out, err = _run(env, "branchobs", "tick")
    assert _rc == 0 and "ok     app is on main" in out, (out, err)
    _git("checkout", "-q", "--detach", cwd=str(root / "app"))   # the checkout the pass verified is gone
    _rc, out, err = _run(env, "branchobs", "tick")
    assert _rc == 0 and "absent app" in out, (out, err)
    held = _state(state)
    assert "app" not in held["branch"]                          # the reading is dropped, not carried on with a fresh time
    _git("checkout", "-q", "main", cwd=str(root / "app"))
    _rc, out, err = _run(env, "branchobs", "tick")
    assert _rc == 0 and "ok     app is on main" in out, (out, err)
    assert _state(state)["branch"]["app"]["branch"] == "main"   # a verified checkout is observed again


def test_the_verb_is_the_timers_and_the_door_refuses_it(tmp_path):
    _root, state, env = _host(tmp_path)
    refused = _door(env, "branchobs tick")
    assert refused.get("refused") and not os.path.exists(os.path.join(str(state), "branchobs.json"))
    rc, out, err = _run(env, "branchobs", "tick")
    assert rc == 0 and err == "" and os.path.exists(os.path.join(str(state), "branchobs.json")), (out, err)


def test_the_timer_unit_runs_the_observers_verb_only():
    service = open(SERVICE, encoding="utf-8").read()
    assert "ExecStart=/usr/local/bin/rig-projects branchobs tick" in service
    timer = open(TIMER, encoding="utf-8").read()
    assert "[Timer]" in timer and "OnCalendar=" in timer and "WantedBy=timers.target" in timer


@pytest.fixture
def hostlib(tmp_path, monkeypatch):
    """The app host's libraries of this checkout, loaded in process under private names (v2's pattern)."""
    lib = conftest.host_lib(tmp_path)
    monkeypatch.syspath_prepend(lib)
    for name in ("projlib", "projectsource", "rigconf", "projbranch", "filestore", "envfile", "secretmask"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    mods = {name: importlib.import_module(name) for name in ("projlib", "projectsource", "rigconf", "projbranch")}
    monkeypatch.setattr(mods["projlib"], "STATE", str(tmp_path / "state"))
    return mods


def test_the_samplers_git_runs_with_default_trust_and_a_clean_env(hostlib, tmp_path):
    mod = hostlib["projbranch"]
    root = tmp_path / "projects"
    tree = root / "app"
    tree.mkdir(parents=True)
    _git("init", "-q", "-b", "main", cwd=str(tree))
    (tree / "f").write_text("f\n")
    _commit(tree)

    calls = []

    def runner(argv, stdin=None, timeout=120, env=None):
        calls.append((list(argv), dict(env or {}), timeout))
        if argv[-1] == "--show-toplevel":
            return 0, str(tree), ""
        if argv[-1] == "HEAD":
            return 0, "main", ""
        return 0, "", ""

    assert mod.observe(str(tree), str(root), runner=runner) == "main"
    assert [argv for argv, _env, _to in calls] == [
        ["git", "-C", str(tree), "rev-parse", "--show-toplevel"],
        ["git", "-C", str(tree), "symbolic-ref", "--quiet", "--short", "HEAD"],
        ["git", "-C", str(tree), "rev-parse", "--verify", "-q", "--end-of-options", "refs/heads/main"]]
    for argv, env, timeout in calls:
        assert timeout == mod.GIT_TIMEOUT_S
        assert "-c" not in argv and not any("safe.directory" in a for a in argv)   # no trust override, not even the exact one
        git_keys = {k: v for k, v in env.items() if k.startswith("GIT_")}
        assert git_keys == {"GIT_TERMINAL_PROMPT": "0"}          # no GIT_DIR, GIT_WORK_TREE or co. of the process


def test_an_ancestor_symlink_leaving_the_root_is_no_checkout(hostlib, tmp_path):
    """A sound repository reached only through a symlinked ancestor that points outside the root: the resolved
    path leaves the root, so it is no project of this host - refused on the filesystem, not on the spelling
    (the lexical normpath check alone would have opened it), and before git is asked at all."""
    mod = hostlib["projbranch"]
    root, elsewhere = tmp_path / "projects", tmp_path / "elsewhere"
    repo = elsewhere / "repo"
    repo.mkdir(parents=True)
    _git("init", "-q", "-b", "main", cwd=str(repo))
    (repo / "f").write_text("f\n")
    _commit(repo)
    root.mkdir()
    os.symlink(str(elsewhere), str(root / "linkparent"))

    calls = []

    def runner(argv, stdin=None, timeout=120, env=None):
        calls.append(list(argv))
        return 0, "main", ""

    tree = str(root / "linkparent" / "repo")
    assert os.path.isdir(tree)                                  # by stat it looks like a project of this host
    assert os.path.realpath(tree) == os.path.realpath(str(repo))
    assert not os.path.realpath(tree).startswith(os.path.realpath(str(root)) + os.sep)
    assert mod.observe(tree, str(root), runner=runner) is None
    assert calls == []                                          # git is never asked for a path whose resolved form leaves the root


def test_the_process_git_env_cannot_redirect_the_observation(tmp_path):
    root, state, env = _host(tmp_path)
    env = dict(env, GIT_DIR=str(root / "unborn" / ".git"), GIT_WORK_TREE=str(root / "outside"))
    rc, out, err = _run(env, "branchobs", "tick")
    assert rc == 0 and "ok     app is on main" in out, (out, err)
    assert "ok     app is on " in out and "absent app" not in out
    assert _state(state)["branch"]["app"]["branch"] == "main"    # the project's own HEAD, not the injected repository's


def test_an_empty_injected_registry_is_an_empty_pass_not_the_live_one(hostlib, tmp_path, monkeypatch):
    """An injected registry is used as given: an empty one is an empty pass. The old `reg or registry()` fell
    back to the LIVE registry on a falsy injection - a test's scratch would have read the host's real data."""
    mod = hostlib["projbranch"]
    root = tmp_path / "projects"
    root.mkdir()
    hostlib["rigconf"].app_host_projects_root = lambda: str(root)

    def live_registry():
        raise AssertionError("the live registry was reloaded for an injected one")

    monkeypatch.setattr(hostlib["projectsource"], "registry", live_registry)
    calls = []
    lines = mod.tick(runner=lambda argv, stdin=None, timeout=120, env=None: calls.append(list(argv)),
                     now=1000.0, reg={})
    assert lines == [] and calls == []
    assert mod.status() == {}


def test_the_pass_stops_when_its_budget_is_spent(hostlib, tmp_path):
    mod = hostlib["projbranch"]
    root = tmp_path / "projects"
    for key in ("p1", "p2", "p3"):                       # directories with a .git of their own: git itself is faked
        (root / key / ".git").mkdir(parents=True)
    hostlib["rigconf"].app_host_projects_root = lambda: str(root)
    reg = {"units": {}, "projects": {k: {} for k in ("p1", "p2", "p3")}}

    def runner(argv, stdin=None, timeout=120, env=None):
        if argv[-1] == "--show-toplevel":
            return 0, argv[2], ""                                # git -C <tree>: the tree is argv[2]
        if argv[-1] == "HEAD":
            return 0, "main", ""
        return 0, "", ""

    clock = {"n": 0}

    def jumping():                                  # called once per project (the budget check): p1 and p2 start in time
        clock["n"] += 1
        return 1000.0 if clock["n"] <= 2 else 1000.0 + mod.PASS_BUDGET_S + 1

    lines = mod.tick(runner=runner, now=1000.0, reg=reg, clock=jumping)
    assert "ok     p1 is on main" in lines and "ok     p2 is on main" in lines, lines
    assert any(l.startswith("skip   p3") and "budget" in l for l in lines), lines
    assert set(mod.status()) == {"p1", "p2"}                     # what the pass left unobserved stays absent


# ------------------------------------------------------------------------------------------------ the typed reading, against the copy's pin

TIP, HEAD_AT = "b" * 40, "a" * 40                                # the exact object ids a resolution names


def test_probe_reads_the_strict_probes_own_words_in_the_strict_probes_own_order(hostlib, tmp_path):
    """`probe` verifies like `observe` and then resolves the pinned ref and the checkout's HEAD commit - five
    calls at most - and the word is the strict probe's own, in the strict probe's own order: a missing ref or
    a HEAD with no commit is `missing`, never `mismatch`."""
    mod = hostlib["projbranch"]
    root = tmp_path / "projects"
    tree = root / "app"
    (tree / ".git").mkdir(parents=True)                          # a directory of its own git: git itself is faked
    pin = {"branch": "main", "revision": 1}

    def answers(branch, tip, head_commit, symbolic_ok=True):
        calls = []

        def runner(argv, stdin=None, timeout=120, env=None):
            calls.append((list(argv), timeout))
            if argv[-1] == "--show-toplevel":
                return 0, str(tree), ""
            if argv[-1] == "HEAD":
                return (0, branch, "") if symbolic_ok else (1, "", "")
            if argv[-1] == "refs/heads/" + branch:
                return 0, "", ""
            if argv[-1] == "refs/heads/main^{commit}":
                return (0, tip, "") if tip else (1, "", "")
            if argv[-1] == "HEAD^{commit}":
                return (0, head_commit, "") if head_commit else (1, "", "")
            return 0, "", ""

        return runner, calls

    runner, calls = answers("main", TIP, TIP)
    assert mod.probe(str(tree), str(root), pin, runner=runner) == \
        {"reason": "match", "head_branch": "main", "head_commit": TIP, "commit": TIP}
    assert [a[-1] for a, _t in calls] == ["--show-toplevel", "HEAD", "refs/heads/main",
                                          "refs/heads/main^{commit}", "HEAD^{commit}"], calls
    assert all(t == mod.GIT_TIMEOUT_S for _a, t in calls)

    for branch, tip, head_commit, want in (
            ("side", TIP, HEAD_AT, {"reason": "mismatch", "head_branch": "side", "head_commit": HEAD_AT, "commit": TIP}),
            ("main", TIP, HEAD_AT, {"reason": "stale", "head_branch": "main", "head_commit": HEAD_AT, "commit": TIP}),
            ("side", "", HEAD_AT, {"reason": "missing", "head_branch": "side", "head_commit": HEAD_AT}),
            ("main", TIP, "", {"reason": "missing", "head_branch": "main", "commit": TIP})):
        runner, _c = answers(branch, tip, head_commit)
        assert mod.probe(str(tree), str(root), pin, runner=runner) == want, want

    runner, calls = answers("main", TIP, TIP, symbolic_ok=False)
    assert mod.probe(str(tree), str(root), pin, runner=runner) is None   # a pin never captures what the pass could not verify
    assert [a[-1] for a, _t in calls] == ["--show-toplevel", "HEAD"]


def test_the_pass_types_only_the_projects_the_copy_pins(hostlib, tmp_path, monkeypatch):
    mod = hostlib["projbranch"]
    root = tmp_path / "projects"
    for key in ("p1", "p2"):
        (root / key / ".git").mkdir(parents=True)
    hostlib["rigconf"].app_host_projects_root = lambda: str(root)
    copy = tmp_path / "copy.json"
    copy.write_text(json.dumps({"base_pins": {"p1": {"branch": "main", "revision": 3}}}))
    monkeypatch.setattr(hostlib["projectsource"], "COPY", str(copy))

    def runner(argv, stdin=None, timeout=120, env=None):
        if argv[-1] == "--show-toplevel":
            return 0, argv[2], ""
        if argv[-1] == "HEAD":
            return 0, "main", ""
        if argv[-1] == "refs/heads/main^{commit}":
            return 0, TIP, ""
        if argv[-1] == "HEAD^{commit}":
            return 0, TIP, ""
        return 0, "", ""

    reg = {"units": {}, "projects": {"p1": {}, "p2": {}}}
    lines = mod.tick(runner=runner, now=1000.0, reg=reg, clock=lambda: 1000.0, wall=lambda: 1800000000)
    assert "ok     p1 is on main (match against main, revision 3)" in lines, lines
    assert "ok     p2 is on main" in lines and "revision" not in lines[lines.index("ok     p2 is on main")], lines
    held = mod.status()
    assert held["p1"] == {"branch": "main", "at": 1800000000, "project": "p1", "reason": "match",
                          "head_branch": "main", "revision": 3, "head_commit": TIP, "commit": TIP}, held["p1"]
    assert held["p2"] == {"branch": "main", "at": 1800000000}            # the copy does not pin it: a fact, and no claim


def test_a_half_typed_row_stands_legacy_and_a_commit_the_status_cannot_verify_is_dropped(hostlib, tmp_path):
    mod = hostlib["projbranch"]
    hostlib["rigconf"].app_host_projects_root = lambda: str(tmp_path / "projects")
    hostlib["projlib"].write_state(mod.STATE_NAME, {
        "at": 1800000000,
        "branch": {
            "ok": {"branch": "main", "at": 1800000000, "project": "ok", "reason": "match", "head_branch": "main",
                   "revision": 1, "head_commit": TIP, "commit": "not-a-hex"},
            "half": {"branch": "main", "at": 1800000000, "project": "half", "reason": "match", "head_branch": "main",
                     "revision": "1"},
            "legacy": {"branch": "main", "at": 1800000000}}})
    held = mod.status()
    assert held["ok"] == {"branch": "main", "at": 1800000000, "project": "ok", "reason": "match", "head_branch": "main",
                          "revision": 1, "head_commit": TIP}            # not an exact object id: the commit drops, the rest stands
    assert held["half"] == {"branch": "main", "at": 1800000000}         # a revision that is not an integer: the typed fields drop together
    assert held["legacy"] == {"branch": "main", "at": 1800000000}


def test_a_missing_or_damaged_copy_holds_no_pins_and_a_record_only_in_the_stores_shape_is_one(hostlib, tmp_path, monkeypatch):
    mod = hostlib["projbranch"]
    monkeypatch.setattr(hostlib["projectsource"], "COPY", str(tmp_path / "absent.json"))
    assert mod._pins_of_copy() == {}
    copy = tmp_path / "copy.json"
    copy.write_text("not json{")
    monkeypatch.setattr(hostlib["projectsource"], "COPY", str(copy))
    assert mod._pins_of_copy() == {}                                    # a damaged copy is no projection, never an absent pin
    copy.write_text(json.dumps({"base_pins": {
        "good": {"branch": "future", "revision": 1},
        "zero": {"branch": "future", "revision": 0},
        "bool": {"branch": "future", "revision": True},
        "empty": {"branch": "", "revision": 1},
        "badname": {"branch": "-x/../y", "revision": 1},
        "extra": {"branch": "future", "revision": 1, "project": "extra"},
        "notarec": "future"}}))
    assert mod._pins_of_copy() == {"good": {"branch": "future", "revision": 1}}


def test_the_door_relays_the_typed_readings_of_the_pinned_projects_and_only_them(tmp_path):
    root, _state, env = _host(tmp_path)
    with open(env["RIG_SYNC_COPY"], "w", encoding="utf-8") as fh:
        json.dump({"base_pins": {"app": {"branch": "main", "revision": 1}}}, fh)
    rc, out, err = _run(env, "branchobs", "tick")
    assert rc == 0 and err == "", (out, err)
    assert "ok     app is on main (match against main, revision 1)" in out, out
    got = _door(env, "status")                                          # the door reads the state, runs no git for the relay
    assert got["ok"]
    row = got["branch"]["app"]
    assert row["branch"] == "main" and row["project"] == "app" and row["reason"] == "match"
    assert row["head_branch"] == "main" and row["revision"] == 1
    assert re.fullmatch(r"[0-9a-f]{40}", row["head_commit"]) and row["head_commit"] == row["commit"]
    assert got["branch"]["parent"] == {"branch": "master", "at": got["branch"]["parent"]["at"]}   # unpinned: the legacy reading


def test_the_door_relays_a_confirmed_mismatch_of_a_pinned_project(tmp_path):
    root, _state, env = _host(tmp_path)
    _git("branch", "side", cwd=str(root / "app"))
    _git("checkout", "-q", "side", cwd=str(root / "app"))
    with open(env["RIG_SYNC_COPY"], "w", encoding="utf-8") as fh:
        json.dump({"base_pins": {"app": {"branch": "main", "revision": 1}}}, fh)
    rc, out, err = _run(env, "branchobs", "tick")
    assert rc == 0 and err == "", (out, err)
    assert "ok     app is on side (mismatch against main, revision 1)" in out, out
    row = _door(env, "status")["branch"]["app"]
    assert row["branch"] == "side" and row["reason"] == "mismatch" and row["head_branch"] == "side"
    assert row["commit"] == _git("rev-parse", "refs/heads/main^{commit}", cwd=str(root / "app"))   # the pinned branch's tip, resolved fresh
