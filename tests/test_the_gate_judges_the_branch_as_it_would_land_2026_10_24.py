"""The gate judges a branch as it would land: merged with the current merge target, in a scratch tree (rig-gate-2026-10-24).

Rooms 413ca6a2 and c6cffa54 (pie-js-document-source-by-reference-s1) were refused "said done, but the run is red: e2e 464 passed 12 failed":
6 failures were the project's `.freellm/e2e-known-red`, 6 the `[wrappers]` project's "the playground responds", because the branch was cut before
`packages/playground` was restored on `future`. `rigcore.gate.landing` builds the branch merged with its target as a detached tree of an unnamed
merge commit (tested here on REAL git: the room's branch, its tree and the canonical checkout are untouched), the gate's suite runs go there, and
the manifests and `.freellm` lists are read from that commit. The gate flow around it is stubbed at the module boundary.
"""
import importlib
import json
import os
import subprocess

import pytest

import conftest
from test_the_gate_runs_a_components_desktop_e2e import Canvas, Sk, UNIT_OK, _failing

PIE = json.dumps({"scripts": {"test": "vitest run", "test:e2e": "npm run build && playwright test --config packages/element/playwright.config.ts"}})
KNOWN = ["packages/element/e2e/bar-budget.spec.ts", "packages/element/e2e/context-menu.spec.ts"]
DESKTOP = ["packages/element/e2e/bar-budget.spec.ts:318:3 › what each button says and shows › the colour popover rings the colour",
           "packages/element/e2e/context-menu.spec.ts:61:3 › the right-click menu › a right click on a sticker opens a menu"]
WRAPPERS = ["packages/element/e2e/wrappers.spec.ts:49:3 › element: the element upgrades",
            "packages/element/e2e/wrappers.spec.ts:130:1 › switching between all five adapters leaves one editor"]


def git(where, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(where)] + list(args), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def put(where, path, text, message):
    full = os.path.join(str(where), path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as handle:
        handle.write(text)
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", message)


def bash(command):
    done = subprocess.run(conftest.bash_argv(command), capture_output=True, text=True)
    return done.stdout


@pytest.fixture
def repo(tmp_path):
    """canon on `future` + a room tree on task/x cut BEFORE the target restored packages/playground; the room changed its own file."""
    canon, room = tmp_path / "pie-js", tmp_path / "trees" / "413ca6a2-7c5d" / "pie-js"
    canon.mkdir()
    git(canon, "init", "-q", "-b", "future")
    put(canon, "packages/element/src/a.ts", "export const a = 1;\n", "target: the element")
    git(canon, "worktree", "add", "-q", "-b", "task/x", str(room))
    put(room, "packages/element/src/a.ts", "export const a = 2;\n", "room: its own change")
    put(canon, "packages/playground/index.html", "<pie-editor></pie-editor>\n", "target: the playground is restored")
    return canon, room


def landing():
    return importlib.import_module("rigcore.gate.landing")


def test_a_clean_merge_is_a_detached_tree_of_an_unnamed_commit_and_nothing_else_moves(repo, tmp_path):
    canon, room = repo
    land = landing()
    tree = str(tmp_path / "trees" / "_413ca6a" / "pie-js")
    before = (git(canon, "rev-parse", "task/x"), git(canon, "rev-parse", "future"), git(room, "rev-parse", "HEAD"), git(canon, "branch", "--show-current"))
    got = land.read_landing(bash(land.landing_script(str(canon), "task/x", tree)))
    assert got["state"] == "made" and got["target"] == before[1] and got["target_name"] == "future", got
    commit = got["detail"]
    assert open(os.path.join(tree, "packages", "playground", "index.html")).read() == "<pie-editor></pie-editor>\n", "what the target restored"
    assert open(os.path.join(tree, "packages", "element", "src", "a.ts")).read() == "export const a = 2;\n", "the room's own work"
    assert git(tree, "rev-parse", "HEAD") == commit and git(tree, "branch", "--show-current") == "", "a detached tree"
    assert git(canon, "rev-parse", "%s^1" % commit) == before[0] and git(canon, "rev-parse", "%s^2" % commit) == before[1]
    assert git(canon, "for-each-ref", "--contains", commit) == "", "no ref names the merge commit"
    after = (git(canon, "rev-parse", "task/x"), git(canon, "rev-parse", "future"), git(room, "rev-parse", "HEAD"), git(canon, "branch", "--show-current"))
    assert after == before and git(canon, "status", "--porcelain") == "" and git(room, "status", "--porcelain") == ""
    again = land.read_landing(bash(land.landing_script(str(canon), "task/x", tree)))
    assert again["state"] == "busy" and os.path.isdir(tree), "a tree another pass measures in is never taken from it"


def test_a_branch_that_holds_the_target_is_current_and_a_conflict_names_its_files(repo, tmp_path):
    canon, room = repo
    land = landing()
    tree = str(tmp_path / "trees" / "_413ca6a" / "pie-js")
    git(room, "merge", "-q", "--no-edit", "future")
    got = land.read_landing(bash(land.landing_script(str(canon), "task/x", tree)))
    assert got["state"] == "current" and not os.path.exists(tree)
    put(canon, "packages/element/src/a.ts", "export const a = 3;\n", "target: touched the room's file too")
    got = land.read_landing(bash(land.landing_script(str(canon), "task/x", tree)))
    assert got["state"] == "conflict" and got["files"] == ["packages/element/src/a.ts"] and not os.path.exists(tree)
    assert got["branch_short"] and got["target_short"] and git(canon, "status", "--porcelain") == ""


def test_the_key_is_eight_characters_that_no_room_id_starts_with():
    land = landing()
    assert land.landing_key("413ca6a2-7c5d-44d2-a5ad-0e98cf5d7ca2") == "_413ca6a" and len(land.landing_key("413ca6a2-7c5d")) == 8
    assert land.landing_path("413ca6a2-7c5d", "components/pie-js").endswith("/.worktrees/_413ca6a/pie-js")
    assert all(not land.is_landing_key(c) for c in "0123456789abcdef"), "a conversation id is hex: none starts with the scratch mark"


def test_the_two_worktree_sweeps_and_the_app_host_gc_never_touch_a_scratch_tree():
    root = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
    gc = open(os.path.join(root, "host-scripts", "rig-worktree-gc"), encoding="utf-8").read()
    skeletons = open(os.path.join(root, "host-scripts", "rig-tree-skeletons"), encoding="utf-8").read()
    skw = open(os.path.join(root, "app-host-scripts", "sk-worktree"), encoding="utf-8").read()
    assert 'SCRATCH_PREFIX = "_"' in gc and "cid.startswith(SCRATCH_PREFIX)" in gc
    assert 'SCRATCH_PREFIX = "_"' in skeletons and "cid.startswith(SCRATCH_PREFIX)" in skeletons
    loop = skw[skw.index('for wt in "$ROOT"/*/"$app"; do'):skw.index("sweep_tree \"$wt\"")]
    # the case grew a second arm (8777a08cf: an `f2p-` gate scratch tree is swept by its own rule); the scratch arm is still the first thing the loop does
    assert 'case "$(basename "$(dirname "$wt")")" in' in loop and "_*) continue ;;" in loop and loop.index("_*) continue") < loop.index("link_deps")
    assert landing().KEY_PREFIX == "_"


def test_a_scratch_tree_refused_for_its_lock_gets_its_install_once_and_a_room_tree_never(bridge, monkeypatch):
    land = landing()
    denied = {"exit_code": None, "output": "DENIED: this tree's package-lock.json (ab12cd34) is not the one the shared nodedeps_pie-js was installed "
                                           "from (ef56ab78), so it would be tested against the wrong packages. Run install_deps (sk-run install pie-js "
                                           "--in=<tree id>) first: a test verb never installs"}
    calls = []

    def sk(tool, args, timeout=1000):
        calls.append((tool, args.get("worktree")))
        if tool == "install_deps":
            return {"exit_code": 0, "output": "node_modules: shared cache hit - npm ci skipped"}
        return denied if len(calls) == 1 else UNIT_OK
    monkeypatch.setattr(land._serverkit, "sk_call", sk)
    got = land.run_in_tree("run_npm_script", {"app": "pie-js", "script": "test", "worktree": "_413ca6a"})
    assert got == UNIT_OK and calls == [("run_npm_script", "_413ca6a"), ("install_deps", "_413ca6a"), ("run_npm_script", "_413ca6a")]
    calls.clear()
    assert land.run_in_tree("run_npm_script", {"app": "pie-js", "script": "test", "worktree": "413ca6a2"}) == denied and len(calls) == 1


class Gate:
    """A pie-js room on a stale branch: the gate's runs, with `build_landing` answering what the real git answered above."""

    def __init__(self, bridge, monkeypatch, cid, sk, state="made", known=KNOWN, test_target=None):
        self.m, self.cid, self.released = bridge.module, cid, []
        self.land = landing()
        row = {"objective": "x", "projects": ["components/pie-js"], "branch": "task/x-" + cid, "worktree": "/workspace/.worktrees/" + cid}
        if test_target:
            row.update(test_target)
        self.m.save_goal(cid, row)
        self.m.branch_head = lambda c, p: "h1" if c else "t1"
        self.m.room_tree_retired = lambda c, r=None: ""
        self.m.package_roots = lambda project: []
        self.m.changed_file_paths = lambda project, branch: ["packages/element/src/a.ts"]
        self.canvas = Canvas({".freellm/e2e-known-red": "\n".join(known)}, PIE)
        self.m.oh_post = self.canvas
        self.m.sk_call = sk
        heads = {"target": "t1" * 20, "branch_short": "h1h1h1h", "target_short": "t1t1t1t", "target_name": "future", "files": []}
        if state == "made":
            answer = dict(heads, state="made", detail="c0ffee" * 6, key=self.land.landing_key(cid), ref="c0ffee" * 6, why="")
        elif state == "conflict":
            answer = dict(heads, state="conflict", detail="", files=["packages/element/src/a.ts"], key="", ref="", why="")
        else:
            answer = dict(heads, state=state, detail="", key=cid[:8], ref=row["branch"], why="")
        monkeypatch.setattr(self.land, "build_landing", lambda c, r, p: dict(answer))
        monkeypatch.setattr(self.land, "release_landing", lambda c, p: self.released.append((c, p)) or True)

    @property
    def row(self):
        return self.m.recall_goal(self.cid)


def test_the_413ca6a2_run_on_the_merged_tree_is_known_red_and_its_lists_are_read_from_the_targets_head(bridge, monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK, run_e2e={"exit_code": 1, "output": _failing(*DESKTOP)})
    g = Gate(bridge, monkeypatch, "lnd-ok00", sk)
    green, line = g.m.gate_run("lnd-ok00")
    assert green is True and "e2e" in line, line
    assert [(t, a.get("worktree")) for t, a in sk.calls] == [("run_npm_script", "_lndok00"), ("run_e2e", "_lndok00")], "every run in the merged tree"
    assert any("e2e-known-red" in c and "t1" * 20 in c for c in g.canvas.commands), "the known-red list of the merge TARGET's head (packs design M1), not the branch's"
    assert g.released == [("lnd-ok00", "components/pie-js")], "the scratch tree is taken away after the runs"
    row = g.row
    assert row["test_green"] is True and row["test_head"] == "h1" and row["test_target"] == "t1" * 20
    assert row["test_history"][-1]["merged_with"] == ("t1" * 20)[:12]


def test_the_same_run_on_the_stale_tree_is_red_for_what_the_target_restored(bridge, monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK, run_e2e={"exit_code": 1, "output": _failing(*(DESKTOP + WRAPPERS))})
    g = Gate(bridge, monkeypatch, "lnd-old0", sk, state="failed")
    green, line = g.m.gate_run("lnd-old0")
    assert green is False and "wrappers.spec.ts" in line, "measured in the room's tree when the merged tree could not be built: as before"
    assert sk.calls[1][1]["worktree"] == "lnd-old0" and g.released == [] and "test_target" not in g.row


def test_a_branch_that_does_not_merge_is_not_measured_and_goes_to_the_reconcile_round(bridge, monkeypatch):
    sk = Sk()
    g = Gate(bridge, monkeypatch, "lnd-cf00", sk, state="conflict")
    green, line = g.m.gate_run("lnd-cf00")
    assert green is None and sk.calls == [] and "packages/element/src/a.ts" in line, line
    row = g.row
    assert "test_green" not in row and row["test_unmeasured_head"] == "h1"
    assert row["conflicts"]["components/pie-js"] == {"key": "h1h1h1h:t1t1t1t", "files": ["packages/element/src/a.ts"], "state": "unstarted"}
    cause = importlib.import_module("rigcore.common.cause")
    reasons = cause.red_gate_reason(dict(row, test_unmeasured_head="h1h1h1h1h1"))
    assert [r[0] for r in reasons] == ["base"] and "packages/element/src/a.ts" in reasons[0][1]
    held = dict(row, conflicts={"components/pie-js": dict(row["conflicts"]["components/pie-js"], state="pending", rcid="r1")})
    g.m.save_goal("lnd-cf00", held)
    g.land.note_landing_conflict("lnd-cf00", "components/pie-js", {"branch_short": "h1h1h1h", "target_short": "t1t1t1t", "files": ["x"]})
    assert g.row["conflicts"]["components/pie-js"]["state"] == "pending", "a conflict the merge already holds stays in its hand"


def test_a_red_verdict_is_measured_again_when_the_target_moves_and_a_green_one_is_not(bridge, monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK, run_e2e={"exit_code": 0, "output": "  464 passed (7.5m)\n"})
    measured = {"test_head": "h1", "test_by": importlib.import_module("rigcore.gate.tests").MEASURED_BY,
                "test_rules": importlib.import_module("rigcore.common.config").GATE_RULES}
    g = Gate(bridge, monkeypatch, "lnd-rd00", sk, test_target=dict(measured, test_green=False, test_line="red", test_target="t0"))
    monkeypatch.setattr(g.land, "target_moved", lambda row, project: row.get("test_target") != "t1" * 20)
    assert g.m.gate_run("lnd-rd00")[0] is True and len(sk.calls) == 2, "the target moved since the red run: measured again"
    assert g.m.gate_run("lnd-rd00")[0] is True and len(sk.calls) == 2, "a green verdict stands for its head"
    g2 = Gate(bridge, monkeypatch, "lnd-rd01", Sk(), test_target=dict(measured, test_green=False, test_line="red", test_target="t1" * 20))
    monkeypatch.setattr(g2.land, "target_moved", lambda row, project: False)
    assert g2.m.gate_run("lnd-rd01") == (False, "red"), "the same target: the red verdict is cached"


def test_an_mcp_event_stream_is_read_as_utf_8_so_a_playwright_report_names_its_failures():
    serverkit = importlib.import_module("rigcore.serverkit")
    e2e = importlib.import_module("rigcore.gate.e2e")
    report = _failing(*DESKTOP)
    body = "event: message\ndata: %s\n\n" % json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"structuredContent": {"result": {
        "exit_code": 1, "output": report}}}}, ensure_ascii=False)

    class Resp:
        content = body.encode("utf-8")
        text = content.decode("iso-8859-1")              # what requests reads for `text/event-stream` with no charset
    got = serverkit.sk_parse(Resp())["result"]["structuredContent"]["result"]["output"]
    assert got == report and e2e.playwright_failures(got) is not None
    assert e2e.playwright_failures(Resp.text) is None, "the latin-1 reading (413ca6a2's record) names no failure"
