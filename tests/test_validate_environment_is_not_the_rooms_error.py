"""rig-gate-2026-10-18-validate-environment-errors: a room's tree that lacks a workspace package's build output must
not make `validate` red.

Measured by an independent review: pie-js room trees have no `packages/core/dist` (gitignored build output) while the
canonical tree has; tsc in the check container resolved `@pie-js/core` through the shared node_modules volume to the
room's own `packages/core`, answered TS2307 on every file importing it, the base comparison (canonical, where it
resolves) found no such error there, and the gate labelled all of them new: 21 of 37 validate-red rooms.

Fixture: a monorepo whose workspace package declares `types: ./dist/types/index.d.ts`, `dist` git-ignored and built only
in the canonical checkout; the room's tree is a git worktree of it. No project is named anywhere in the code under test.
"""
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: E402

sys.path.insert(0, conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts")
import sk_wsprep  # noqa: E402

TS2307 = "TS2307: Cannot find module '@acme/core' or its corresponding type declarations."


def _git(repo, *args):
    got = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(repo)] + list(args),
                         capture_output=True, text=True)
    assert got.returncode == 0, "git %s: %s" % (" ".join(args), got.stderr)
    return got.stdout


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def monorepo(tmp_path):
    canon = tmp_path / "canon"
    canon.mkdir()
    _git(canon, "init", "-q", "-b", "main")
    _write(canon / "package.json", json.dumps({"name": "root", "private": True, "workspaces": ["packages/*"]}))
    _write(canon / ".gitignore", "dist\nlib\nnode_modules\n")
    _write(canon / "packages/core/package.json", json.dumps({
        "name": "@acme/core", "types": "./dist/types/index.d.ts",
        "exports": {".": {"types": "./dist/types/index.d.ts", "import": "./dist/core.js"}, "./package.json": "./package.json"},
        "scripts": {"build": "tsc"}}))
    _write(canon / "packages/core/src/index.ts", "export const a = 1\n")
    _write(canon / "packages/element/package.json", json.dumps({
        "name": "@acme/element", "dependencies": {"@acme/core": "*"}, "scripts": {"build": "tsc"},
        "main": "./dist/element.js"}))
    _write(canon / "packages/element/src/x.ts", "import '@acme/core'\n")
    _git(canon, "add", "-A")
    _git(canon, "commit", "-q", "-m", "init")
    # the canonical tree has its packages built (after the commit, as a real build is)
    _write(canon / "packages/core/dist/types/index.d.ts", "export declare const a = 1\n")
    _write(canon / "packages/core/dist/core.js", "export const a = 1\n")
    tree = tmp_path / "room"
    _git(canon, "worktree", "add", "-q", "-b", "task/room", str(tree))
    return canon, tree


def test_workspace_packages_and_declared_entries_come_from_the_project_files(monorepo):
    canon, _ = monorepo
    pkgs = sk_wsprep.workspace_packages(str(canon))
    assert {p["name"] for p in pkgs} == {"@acme/core", "@acme/element"}
    core = next(p for p in pkgs if p["name"] == "@acme/core")
    assert sk_wsprep.declared_entries(core["pj"]) == ["dist/types/index.d.ts", "dist/core.js"]


def test_the_tree_lacks_the_output_the_canonical_checkout_has(monorepo):
    canon, tree = monorepo
    pkgs = sk_wsprep.workspace_packages(str(tree))
    missing = sk_wsprep.missing_outputs(str(tree), str(canon), pkgs)
    assert [(m["name"], m["outdir"]) for m in missing] == [("@acme/core", "dist")]
    # element's `main` points at dist/element.js, built nowhere: the base is red the same way, not ours
    assert all(m["name"] != "@acme/element" for m in missing)


def test_canonical_build_is_borrowed_only_when_the_rooms_source_is_the_same(monorepo):
    canon, tree = monorepo
    assert sk_wsprep.source_matches(str(tree), str(canon), "packages/core", "dist") is True
    _write(tree / "packages/core/src/index.ts", "export const a = 2\n")            # the room edits the package
    assert sk_wsprep.source_matches(str(tree), str(canon), "packages/core", "dist") is False


def test_an_untracked_file_in_the_package_is_a_change_too(monorepo):
    canon, tree = monorepo
    _write(tree / "packages/core/src/new.ts", "export const b = 1\n")
    assert sk_wsprep.source_matches(str(tree), str(canon), "packages/core", "dist") is False


def test_a_dirty_canonical_package_is_not_a_known_build(monorepo):
    canon, tree = monorepo
    _write(canon / "packages/core/src/index.ts", "export const a = 3\n")
    assert sk_wsprep.source_matches(str(tree), str(canon), "packages/core", "dist") is False


def test_build_order_puts_dependencies_first():
    core = {"name": "@acme/core", "rel": "packages/core", "pj": {}}
    el = {"name": "@acme/element", "rel": "packages/element", "pj": {"dependencies": {"@acme/core": "*"}}}
    assert [i["name"] for i in sk_wsprep.build_order([el, core])] == ["@acme/core", "@acme/element"]



def test_a_project_without_workspaces_has_nothing_to_prepare(tmp_path):
    _write(tmp_path / "package.json", json.dumps({"name": "solo"}))
    assert sk_wsprep.workspace_packages(str(tmp_path)) == []


# ------------------------------------------------------------------ the gate's side
def _row():
    return {"branch": "task/demo-branch", "projects": ["demo-project"], "review_ok": True, "review_rounds": 1,
            "worktree": "abcd1234", "test_green": True, "test_scope": "повний"}


def test_environment_lines_do_not_turn_the_gate_red_and_say_so(bridge):
    cid = "gate-validate-env"
    bridge.module.save_goal(cid, _row())
    bridge.module.branch_head = lambda cid, project: "deadbeef"
    bridge.module.changed_code_file_paths = lambda project, branch: ["packages/element/src/action-bar.ts"]
    out = ("ENV  packages/element/src/action-bar.ts:25:32: " + TS2307 + "  [tsc]\n"
           "SUMMARY files=1 ok=0 fail=0 warn=0 skip=0 refused=0 time=1.00s env=1")
    calls = []

    def sk_call_stub(tool, args, timeout=1000):
        calls.append(args.get("ref"))
        return {"exit_code": 0, "output": out}

    bridge.module.sk_call = sk_call_stub
    ok, line = bridge.module.validate_gate_run(cid)
    assert ok is True, line
    assert "середовище" in line or "environment" in line
    assert "action-bar.ts" in line
    assert "" not in calls, "an environment line is not a FAIL: nothing to compare with the base"
    row = bridge.module.recall_goal(cid)
    assert "ENV  packages/element/src/action-bar.ts" in row["validate_excerpt"]


def test_a_real_fail_next_to_an_environment_line_still_blocks(bridge):
    cid = "gate-validate-env-and-fail"
    bridge.module.save_goal(cid, _row())
    bridge.module.branch_head = lambda cid, project: "deadbeef"
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.ts", "src/b.ts"]
    head = ("FAIL src/b.ts:3:1: TS2322: Type 'string' is not assignable to type 'number'.  [tsc]\n"
            "ENV  src/a.ts:1:1: " + TS2307 + "  [tsc]")

    def sk_call_stub(tool, args, timeout=1000):
        if args.get("ref") == "":
            return {"exit_code": 0, "output": "OK   src/b.ts  [tsc]"}
        return {"exit_code": 1, "output": head}

    bridge.module.sk_call = sk_call_stub
    ok, line = bridge.module.validate_gate_run(cid)
    assert ok is False
    assert "b.ts" in line and ("середовище" in line or "environment" in line)


# ------------------------------------------------------------------ classification (review round 1, item 1)
def _pkgs(canon):
    return sk_wsprep.workspace_packages(str(canon))


def test_environment_only_for_a_package_that_could_not_be_provided(monorepo):
    """The pie-js-41 shape, for a package the room did not touch and that could not be given its output."""
    canon, _ = monorepo
    assert sk_wsprep.is_environment(TS2307, str(canon), _pkgs(canon), {"@acme/core"}) is True


def test_a_provided_or_room_changed_package_is_never_environment(monorepo):
    """Not in env_names = it was provided (borrowed/built) or the room changed it (a failed build stays the room's):
    its unresolved import is a real error, however the tree looks afterwards."""
    canon, _ = monorepo
    assert sk_wsprep.is_environment(TS2307, str(canon), _pkgs(canon), set()) is False


@pytest.mark.parametrize("msg", [
    "TS2307: Cannot find module './nope' or its corresponding type declarations.",              # relative: the room's typo
    "TS2307: Cannot find module '@acme/never-existed' or its corresponding type declarations.",  # not a workspace package
    "TS2307: Cannot find module 'lodash/nope' or its corresponding type declarations.",         # third party, never ENV
    "TS2307: Cannot find module '@acme/core/nope' or its corresponding type declarations.",     # a subpath the package lacks
    "TS2322: Type 'string' is not assignable to type 'number'.",                                # not a module error
])
def test_real_errors_are_never_environment(monorepo, msg):
    canon, _ = monorepo
    assert sk_wsprep.is_environment(msg, str(canon), _pkgs(canon), {"@acme/core", "lodash"}) is False


def test_a_subpath_the_exports_map_offers_is_environment_too(monorepo):
    canon, _ = monorepo
    msg = "TS2307: Cannot find module '@acme/core/package.json' or its corresponding type declarations."
    assert sk_wsprep.is_environment(msg, str(canon), _pkgs(canon), {"@acme/core"}) is True


def test_source_match_reads_the_output_directory_it_is_asked_about(monorepo):
    canon, tree = monorepo
    _write(canon / "packages/core/lib/old.js", "x\n")
    os.utime(str(canon / "packages/core/lib/old.js"), (1, 1))          # older than the last commit touching the package
    assert sk_wsprep.source_matches(str(tree), str(canon), "packages/core", "dist") is True
    assert sk_wsprep.source_matches(str(tree), str(canon), "packages/core", "lib") is False


# ------------------------------------------------------------------ the run's budget (item 2)
def test_the_checks_time_limit_never_exceeds_what_is_left_of_the_run():
    assert sk_wsprep.ts_timeout(0) == 270
    assert sk_wsprep.ts_timeout(200) == 110
    assert sk_wsprep.ts_timeout(330) == 0
    assert sk_wsprep.build_timeout(0) == 100
    assert sk_wsprep.build_timeout(100) == 70
    assert sk_wsprep.build_timeout(150) == 0          # nothing left for the build once the check keeps its 150 s
    # build + check + the 10 s reserve always fit under sk-run's 330 s
    for elapsed in range(0, 330, 7):
        b = sk_wsprep.build_timeout(elapsed)
        assert elapsed + b + sk_wsprep.ts_timeout(elapsed + b) <= 330


def test_a_run_with_a_failing_exit_and_no_verdict_line_is_not_measured_and_not_cached(bridge):
    """sk-run killed sk-validate at its time limit: it printed nothing and exited non-zero. That was read as green."""
    cid = "gate-validate-killed"
    bridge.module.save_goal(cid, _row())
    bridge.module.branch_head = lambda cid, project: "deadbeef"
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.ts"]
    bridge.module.sk_call = lambda tool, args, timeout=1000: {"exit_code": 124, "output": ""}
    ok, line = bridge.module.validate_gate_run(cid)
    assert ok is None, line
    row = bridge.module.recall_goal(cid)
    assert not row.get("validate_head") and row.get("validate_ok") is None


def test_a_clean_run_with_ok_lines_is_still_green(bridge):
    cid = "gate-validate-clean-ts"
    bridge.module.save_goal(cid, _row())
    bridge.module.branch_head = lambda cid, project: "deadbeef"
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.ts"]
    bridge.module.sk_call = lambda tool, args, timeout=1000: {"exit_code": 0, "output": "OK   src/a.ts  [tsc]"}
    assert bridge.module.validate_gate_run(cid)[0] is True


# ------------------------------------------------------------------ one validation of a tree at a time (item 4)
def test_the_tree_lock_is_exclusive(tmp_path):
    path = str(tmp_path / "locks" / "abcd1234.lock")
    with sk_wsprep.tree_lock(path):
        with pytest.raises(BlockingIOError):
            with sk_wsprep.tree_lock(path, wait=False):
                pass
    with sk_wsprep.tree_lock(path, wait=False):        # released on exit
        pass


# ------------------------------------------------------------------ nothing that was not created here is deleted
def test_a_build_over_the_rooms_own_output_gives_the_rooms_output_back(tmp_path):
    tree = tmp_path / ".worktrees" / "abcd1234" / "proj"
    point = tree / "packages/core/dist"
    _write(point / "room-made.js", "the room's own build\n")
    aside = sk_wsprep.aside_path(str(tree), "packages/core", "dist")
    assert not aside.startswith(str(tree) + "/")                        # outside the checkout: git never sees it
    kept = sk_wsprep.keep_aside(str(point), aside)
    assert kept == aside and not point.exists()
    undo = [("built", str(point), kept)]
    _write(point / "built.js", "the validation's build\n")             # the build takes the place
    sk_wsprep.undo_all(undo)
    assert (point / "room-made.js").read_text() == "the room's own build\n"
    assert not (point / "built.js").exists()


def test_an_aside_directory_is_restored_after_a_killed_run_only_over_our_own_marked_build(tmp_path):
    tree = tmp_path / ".worktrees" / "abcd1234" / "proj"
    point = tree / "packages/core/dist"
    _write(point / "room-made.js", "original\n")
    aside = sk_wsprep.keep_aside(str(point), sk_wsprep.aside_path(str(tree), "packages/core", "dist"))
    _write(point / "built.js", "a build\n")
    # a directory that is not our build stands at the place: never touched, the original stays aside
    said = sk_wsprep.restore_aside(str(point), aside)
    assert said and (point / "built.js").exists() and os.path.isdir(aside)
    # with our marker it is our build: it goes and the original returns
    _write(point / sk_wsprep.BUILT_MARK, "")
    assert sk_wsprep.restore_aside(str(point), aside) == ""
    assert (point / "room-made.js").read_text() == "original\n" and not (point / "built.js").exists()


def test_undo_removes_only_an_empty_mountpoint(tmp_path):
    empty, full = tmp_path / "a", tmp_path / "b"
    empty.mkdir()
    _write(full / "keep.js", "x\n")
    sk_wsprep.undo_all([("rmdir", str(empty), None), ("rmdir", str(full), None)])
    assert not empty.exists() and (full / "keep.js").exists()


# ------------------------------------------------------------------ the glue (needs docker/node to run: guarded statically)
def _script():
    return open(conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts/sk-validate.py", encoding="utf-8").read()


def test_the_glue_prepares_under_the_lock_rebuilds_mounts_and_always_undoes():
    py = _script()
    compile(py, "sk-validate.py", "exec")
    assert "prepare_workspaces(ws_pkgs, ws_undo, env_names)" in py
    assert "sk_wsprep.tree_lock(" in py and "with lock:" in py
    assert "finally:\n            mount_args = None\n            sk_wsprep.undo_all(ws_undo)" in py
    # item 3: the borrowed mounts are applied whatever an earlier php/node container cached
    tail = py.split("prepare_workspaces(ws_pkgs, ws_undo, env_names)", 1)[1][:700]
    assert "mount_args = ro_mounts(raw, notes) + helper_mount" in tail and "if mount_args is None" not in tail
    # item 2: the check's limit comes from what is left of the run
    assert "sk_wsprep.ts_timeout(" in py and "sk_wsprep.build_timeout(" in py
    # the build runs as the tree's owner
    assert "user=user" in py and "st.st_uid" in py


def test_the_helper_is_found_beside_the_script_it_ships_with():
    py = _script()
    assert 'TS_HELPER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sk-validate-ts.cjs")' in py
    assert '"/usr/local/lib/sk-validate-ts.cjs"' not in py


def test_the_sibling_tsconfig_choice_is_in_the_ts_helper():
    cjs = open(conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts/sk-validate-ts.cjs", encoding="utf-8").read()
    assert "splitByConfig(ts, group)" in cjs and "tsconfig.*" in cjs


