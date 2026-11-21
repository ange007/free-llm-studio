"""A gave-up card means a real owner decision (owner, 2026-11-11: "again 10 tasks the rig gave up - can this be fixed for good?").

Live 2026-11-11 on CT 109, 10 "gave up" cards: 2 tasks merged by hand (empty parks), 1 requeued, 1 red_gate_same whose red test the base deleted, 3
check_unmeasurable parks that were sk-run refusing an e2e run with no tree, 3 ladder parks of depth-2 stages whose parent re-cut was spent.

- `parked.park_over` is the one reading of "a stored park no longer holds": a merged room, a newer attempt, an owner edit, the rig's own refusal; with the
  base's git (`parkclose.BaseFacts`) a base commit naming the task, an empty task's new files added, a red test gone or changed. `PARK_ENDS` names every
  kind a park is written with (the ratchet below).
- `onbase`: a component's e2e readiness check runs in a scratch tree (`--in=<key>`), and a refusal for want of a tree is `unreachable` (asked again).
- a burned task gets ONE final room on the strongest free lane over the floor before the owner card (`parked.final_state`, `attemptlane.final_lane`),
  once per version of the file, and the card then says what was tried.
Tier 1: files in `tmp_path`, fake serverkit, no panel, no model.
"""
import ast
import importlib
import json
import os
import subprocess
import time

import pytest

import conftest

NOW = 2_000_000_000.0
PROJECT = "components/pie-js"
TASK = "pie-js-67-the-project-gets-a-linter-with-the-size-rules"


@pytest.fixture()
def mods():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    parked = importlib.import_module("rigcore.common.parked")
    parkclose = importlib.import_module("rigcore.common.parkclose")
    conftest._point_registry()
    return parked, parkclose


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000000Z", time.gmtime(epoch))


def _room(cid, task=TASK, created=NOW - 3600, **extra):
    return dict({"_cid": cid, "task": task, "project": PROJECT, "projects": [PROJECT], "created": _iso(created)}, **extra)


class _Facts:
    def __init__(self, exists=(), named=None, added="", changed=()):
        self._exists, self._named, self._added, self._changed = set(exists), named, added, set(changed)
        self.task_text = ""

    def exists(self, path):
        return path in self._exists

    def text(self, task):
        return self.task_text

    def named(self, task, since):
        return self._named

    def added_since(self, paths, since):
        return self._added

    def changed_since(self, path, since):
        return path in self._changed


# ---------------------------------------------------------------------------------------------- the ratchet: every park kind declares its end

def _park_calls():
    """`(file, kind expression)` of every `_parked.park(...)` call under rigcore: the 4th positional argument."""
    root = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore")
    out = []
    for folder, _dirs, files in os.walk(root):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            tree = ast.parse(conftest.read_source(path))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "park"
                        and isinstance(node.func.value, ast.Name) and node.func.value.id == "_parked" and len(node.args) >= 4):
                    out.append((os.path.relpath(path, root), node.args[3]))
    return out


def test_every_kind_a_park_is_written_with_has_its_end_in_park_ends(mods):
    parked, _ = mods
    cause = importlib.import_module("rigcore.common.cause")
    dynamic = []
    for path, kind in _park_calls():
        if isinstance(kind, ast.Constant):
            assert kind.value in parked.PARK_ENDS, "%s parks with kind %r: add it to parked.PARK_ENDS with the rules that end it" % (path, kind.value)
        elif isinstance(kind, ast.Attribute) and isinstance(kind.value, ast.Name) and kind.value.id in ("_cause", "_parked"):
            value = getattr(cause if kind.value.id == "_cause" else parked, kind.attr)
            assert value in parked.PARK_ENDS, "%s parks with %s.%s=%r: add it to parked.PARK_ENDS" % (path, kind.value.id, kind.attr, value)
        else:
            dynamic.append(path)
    # the kinds the dynamic call sites can pass: a `cause.decide_end` step's park kind and `parked.should_park`'s verdicts
    for name in dir(cause):
        if name.startswith("PARK_") and isinstance(getattr(cause, name), str):
            assert getattr(cause, name) in parked.PARK_ENDS, "cause.%s has no end in parked.PARK_ENDS" % name
    for verdict in ("same_red", "same_blocker", "heir_cap"):
        assert verdict in parked.PARK_ENDS
    assert sorted(dynamic) == sorted(["audit/judge.py", "dispatcher/taskstate.py", "gate/check.py", "handover.py"]), (
        "a new park call with a computed kind: make its kinds part of PARK_ENDS and add it here")


# ---------------------------------------------------------------------------------------------- park_over, the record rules

def test_a_merged_room_a_newer_attempt_and_an_owner_edit_end_a_park(mods):
    parked, _ = mods
    park = {"kind": "empty", "why": "the room left nothing on the top rung", "cid": "6088833b", "at": NOW}
    assert parked.park_over(park, [_room("6088833b")], PROJECT, TASK) == ("", "")
    assert parked.park_over(park, [_room("6088833b", merged_git=True)], PROJECT, TASK)[0] == parked.OVER_MERGED
    assert parked.park_over(park, [_room("6088833b"), _room("aaaaaaaa", created=NOW + 60)], PROJECT, TASK)[0] == parked.OVER_NEWER
    # an heir of the parked chain, or a room the park paused, is not a newer attempt
    assert parked.park_over(park, [_room("bbbbbbbb", created=NOW + 60, inherit_of="6088833b")], PROJECT, TASK) == ("", "")
    assert parked.park_over(park, [_room("bbbbbbbb", created=NOW + 60, park_paused={"at": NOW})], PROJECT, TASK) == ("", "")
    assert parked.park_over(park, [], PROJECT, TASK, {"owner_edit_at": NOW + 5})[0] == parked.OVER_EDITED
    assert parked.park_over(park, [], PROJECT, TASK, {"owner_edit_at": NOW - 5}) == ("", "")


def test_a_refusal_for_want_of_a_tree_is_not_a_check_that_proved_nothing(mods):
    parked, _ = mods
    refused = {"kind": "check_unmeasurable", "at": NOW, "why": "its check ran on the base and proved nothing (sk-run refused: e2e <component> runs in a "
                                                                "room's own tree: pass --in=<tree id>. It builds and writes bundles)"}
    assert parked.park_over(refused, [], PROJECT, "pie-js-70-x")[0] == parked.OVER_REFUSAL
    real = dict(refused, why="its check ran on the base and proved nothing (no test was reported)")
    assert parked.park_over(real, [], PROJECT, "pie-js-70-x") == ("", "")


# ---------------------------------------------------------------------------------------------- park_over, the base's facts

def test_a_base_commit_naming_the_task_lands_it(mods):
    parked, _ = mods
    park = {"kind": "empty", "why": "x", "cid": "6088833b", "at": NOW}
    got = parked.park_over(park, [], PROJECT, TASK, None, _Facts(named=("6505d918aa", "pie-js-67: the project gets a linter with the size rules")))
    assert got[0] == parked.OVER_NAMED and got[0] in parked.LANDED and "6505d918" in got[1]
    assert parked.names_task("pie-js-67: the project gets a linter", TASK)
    assert parked.names_task("file: %s merged, task moved to done/" % TASK, TASK)
    assert not parked.names_task("pie-js-6: something else", TASK)
    assert not parked.names_task("робота агента: pie-js-multi-page-documents-s1-core-format-pages", "pie-js-multi-page-documents"), \
        "a stage's commit names the stage, never its parent (live, 2026-11-11)"
    assert parked.names_task("робота агента: pie-js-multi-page-documents-s1-core-format-pages", "pie-js-multi-page-documents-s1-core-format-pages")
    assert not parked.names_task("pie-js-30: the panel", "pie-js-30-a-mixed-selection-s4-tool-fields"), "a stage is never named by its parent's number"


def test_the_new_files_of_an_empty_task_added_on_the_base_land_it(mods):
    parked, _ = mods
    task = "pie-js-text-on-phone-s2-keep-swatch-s4-keep-swatch-and-desktop"
    new = "packages/element/src/pie-editor/tool-panel-thumb-keep.test.ts"
    facts = _Facts(exists=[new], added="9c3553bf11")
    facts.task_text = "---\nid: %s\nnew_files: %s\ncheck: npx vitest run %s\n---\n" % (task, new, new)
    park = {"kind": "empty", "why": "the room left nothing", "cid": "b1402884", "at": NOW}
    assert parked.park_over(park, [], PROJECT, task, None, facts)[0] == parked.OVER_ADDED
    assert parked.park_over(park, [], PROJECT, task, None, _Facts(exists=[new]))[0] == "", "on the base since before the park: not this rule's"
    red = dict(park, kind="red_gate_same")
    assert parked.park_over(red, [], PROJECT, task, None, facts)[0] == "", "only an empty task is landed by its new files"


def test_a_red_park_ends_when_its_red_test_is_gone_or_changed_on_the_base(mods):
    parked, _ = mods
    spec = "src/__tests__/unit/docs-project-map.spec.ts"
    park = {"kind": "red_gate_same", "cid": "6f011d31", "at": NOW,
            "why": "the same failure again after a fix round: components/vue-block-builder FAIL %s > PROJECT-MAP examples - Tes" % spec}
    assert parked.red_test_paths(park["why"]) == [spec]
    assert parked.park_over(park, [], "components/vue-block-builder", "vbb-s3", None, _Facts())[0] == parked.OVER_RED_GONE
    assert parked.park_over(park, [], "components/vue-block-builder", "vbb-s3", None, _Facts(exists=[spec], changed=[spec]))[0] == parked.OVER_RED_MOVED
    assert parked.park_over(park, [], "components/vue-block-builder", "vbb-s3", None, _Facts(exists=[spec])) == ("", "")
    assert parked.park_over(dict(park, why="the same failure again"), [], "components/vue-block-builder", "vbb-s3", None, _Facts()) == ("", ""), \
        "a red line that names no test file says nothing is gone"


# ---------------------------------------------------------------------------------------------- the sweep closes it, the reads agree

def _git(root, *args):
    subprocess.run(["git", "-c", "safe.directory=*", "-c", "user.email=t@t", "-c", "user.name=t", "-C", root] + list(args), check=True,
                   capture_output=True)


def test_the_sweep_closes_a_park_whose_task_landed_by_a_hand_commit(mods, tmp_path):
    parked, parkclose = mods
    folder, root = str(tmp_path / "goals"), str(tmp_path / "projects")
    repo = os.path.join(root, PROJECT)
    os.makedirs(os.path.join(repo, "docs", "TASKS"))
    os.makedirs(folder)
    with open(os.path.join(repo, "docs", "TASKS", TASK + ".md"), "w") as fh:
        fh.write("---\nid: %s\ncheck: npm run lint\n---\n" % TASK)
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    parked.park(folder, PROJECT, TASK, "empty", "the room left nothing on the top rung", "6088833b", "task/x", now=time.time() - 60)
    assert parked.read_parks(folder).get("%s/%s" % (PROJECT, TASK))
    assert parkclose.close_dead_parks(folder, root, now=time.time()) == [], "nothing on the base names it yet"
    with open(os.path.join(repo, "eslint.config.js"), "w") as fh:
        fh.write("export default []\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "pie-js-67: the project gets a linter with the size rules")
    report = parkclose.close_dead_parks(folder, root, now=time.time())
    assert [(r["action"], r["code"], r["landed"]) for r in report] == [("closed", parked.OVER_NAMED, True)]
    assert parked.read_parks(folder) == {}, "a closed park holds nobody"
    listed = parkclose.list_parks(folder, root, include_closed=True)
    assert listed[0]["closed"] and "naming the task" in listed[0]["closed_why"]


def test_owner_hold_reads_the_record_rules_at_once(mods, tmp_path):
    parked, _ = mods
    folder = str(tmp_path / "goals")
    os.makedirs(folder)
    parked.park(folder, PROJECT, "pie-js-70-x", "check_unmeasurable", "proved nothing (sk-run refused: e2e runs in a room's own tree: pass --in=<tree id>)",
                now=NOW - 60)
    parks = parked.read_parks(folder)
    assert parked.owner_hold_detail([], parks, PROJECT, "pie-js-70-x", None, folder=folder, now=NOW, write=False) == ("", "")
    parked.park(folder, PROJECT, "pie-js-71-x", "check_unmeasurable", "proved nothing (no test was reported)", now=NOW - 60)
    assert parked.owner_hold_detail([], parked.read_parks(folder), PROJECT, "pie-js-71-x", None, folder=folder, now=NOW, write=False)[0] \
        == "check_unmeasurable"


def test_close_park_is_what_a_requeue_does(mods, tmp_path):
    parked, _ = mods
    folder = str(tmp_path / "goals")
    os.makedirs(folder)
    parked.park(folder, PROJECT, TASK, "ladder", "burned", "9f95f30f", "task/x", now=NOW)
    assert parked.close_park(folder, PROJECT, TASK, "requeued: room 9f95f30f requeued by the panel", now=NOW + 1)
    assert not parked.close_park(folder, PROJECT, TASK, "again"), "closed once"
    assert parked.read_parks(folder) == {}
    # the room action POST route moved out of review-server into rigcore.panel.routes_room (2026-11-21): the requeue is `_act_requeue`
    src = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "routes_room.py"))
    at = src.index("def _act_requeue(room):")
    assert "requeue_lifts_park(cid" in src[at:at + 400], "the panel's requeue lifts the task's park before the room goes"


# ---------------------------------------------------------------------------------------------- the final attempt before the owner card

STAGE = "pie-js-touch-s1-touch-handle-s4-overlay-pinch-rotate"


def _burned(cid, created, at):
    return _room(cid, task=STAGE, created=created, ceiling_cut=True, task_parked="ladder",
                 ladder_state={"rung": "park", "lane": "", "why": "257 actions taken; merged rooms needed at most 167", "by": "actions", "at": at,
                               "told": True})


def test_a_burned_stage_gets_one_final_room_then_the_card_says_what_was_tried(mods, tmp_path, monkeypatch):
    parked, _ = mods
    folder = str(tmp_path / "goals")
    os.makedirs(folder)
    monkeypatch.setattr(parked, "recut_state", lambda *a, **k: parked.RECUT_USED)
    monkeypatch.setattr(parked, "stage_depth", lambda *a, **k: 2)
    parked.park(folder, PROJECT, STAGE, "ladder", "257 actions taken", "32349185", "task/x", now=NOW - 100)
    rows = [_burned("32349185", NOW - 7200, NOW - 120)]
    hold = lambda rows, now=NOW: parked.owner_hold_detail(rows, parked.read_parks(folder), PROJECT, STAGE, None, folder=folder, now=now, write=False)
    assert parked.final_state(folder, PROJECT, STAGE, "v0") == parked.FINAL_DUE
    assert hold(rows) == ("", ""), "the stored ladder park made before the final attempt does not hold: the rig's move is the final room"
    assert parked.final_due(rows, folder, "", PROJECT, STAGE)
    parked.note_final(folder, PROJECT, STAGE, "v0", "strong", "final attempt: strong", room="f1a10000", tried="its parent was re-cut once", now=NOW)
    assert parked.final_state(folder, PROJECT, STAGE, "v0") == parked.FINAL_MADE
    final_room = _room("f1a10000", task=STAGE, created=NOW + 10)
    assert hold(rows + [final_room]) == ("", ""), "while the final room works nothing holds it (the old park is outrun by a newer attempt)"
    assert not parked.final_due(rows + [final_room], folder, "", PROJECT, STAGE), "the hard cap: one final attempt per version"
    burned = rows + [_burned("f1a10000", NOW + 10, NOW + 900)]
    kind, why = hold(burned, NOW + 1000)
    assert kind == "ladder" and "final attempt on strong (room f1a10000)" in why and "re-cut once" in why
    assert parked.final_state(folder, PROJECT, STAGE, "v1") == parked.FINAL_DUE, "a new version of the file (an owner edit) is a new count"


def test_no_lane_over_the_floor_is_the_owner_card_at_once(mods, tmp_path, monkeypatch):
    parked, _ = mods
    folder = str(tmp_path / "goals")
    os.makedirs(folder)
    monkeypatch.setattr(parked, "recut_state", lambda *a, **k: parked.RECUT_USED)
    monkeypatch.setattr(parked, "stage_depth", lambda *a, **k: 2)
    rows = [_burned("32349185", NOW - 7200, NOW - 120)]
    parked.note_final(folder, PROJECT, STAGE, "v0", "", "no free agent lane's head clears the coding floor", now=NOW)
    kind, why = parked.owner_hold_detail(rows, {}, PROJECT, STAGE, None, folder=folder, now=NOW, write=False)
    assert kind == "ladder" and "no final attempt: no free agent lane" in why


def test_the_final_lane_is_the_strongest_free_head_over_the_floor_of_the_tasks_size(monkeypatch):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    legacy = importlib.import_module("rigcore._legacy_panel")
    ladder = importlib.import_module("rigcore.common.ladder")
    monkeypatch.setattr(legacy, "_ladder", ladder, raising=False)
    attemptlane = importlib.import_module("rigcore.panel.attemptlane")

    def row(alias, model, paid=False, price="free"):
        return {"alias": alias, "model": model, "paid": paid, "price_class": price, "state": "ok", "weight": 1}
    tiers = [row("strong", "m/qwen"), row("reasoning", "m/step"), row("code", "m/beam"), row("plan", "m/paidone", True, "priced"),
             row("review", "m/gem")]
    index = {"m/qwen": {"agentic": 78.2, "coding": 70.0}, "m/step": {"agentic": 77.7, "coding": 75.0}, "m/beam": {"coding": 30.0},
             "m/paidone": {"coding": 99.0}, "m/gem": {"coding": 72.1}}
    monkeypatch.setattr(attemptlane._ind, "rating_of", lambda model, idx, fields=("agentic", "overall"): next(
        (float(idx[model][f]) for f in fields if f in idx.get(model, {})), None))
    monkeypatch.setattr(attemptlane._ind, "canonical", lambda model, idx: model)
    guard = {"lane_floors": {"lanes": {"code": {"floor": 39.9, "category": "coding"}, "strong": {"floor": 70.0, "category": "agentic"}}}}
    lane, why = attemptlane.final_lane("---\nid: x\n---\n", [], tiers, index, guard)
    assert lane == "reasoning" and why.startswith(attemptlane.FINAL_WHY), "the code floor's category (coding) ranks the heads; money is never taken"
    lane, _why = attemptlane.final_lane("---\nid: x\nlane: strong\n---\n", [], tiers, index, guard)
    assert lane == "strong", "a medium task (routed to strong) is ranked by the strong floor's category (agentic)"
    lane, why = attemptlane.final_lane("---\nid: x\n---\n", [], tiers, index, guard, failed_families={"m/step"})
    assert lane == "review", "a head whose model already failed the task is taken last"
    tie = [row("plan", "m/qwen"), row("strong", "m/qwen")]
    assert attemptlane.final_lane("---\nid: x\nlane: strong\n---\n", [], tie, index, guard)[0] == "strong", "a tie goes to the earlier pool lane"
    high = {"lane_floors": {"lanes": {"code": {"floor": 99.5, "category": "coding"}}}}
    lane, why = attemptlane.final_lane("---\nid: x\n---\n", [], tiers, index, high)
    assert lane == "" and "clears" in why


# ---------------------------------------------------------------------------------------------- the readiness e2e check runs in a tree

class _Sk:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        if tool in ("install_deps", "remove_room_tree"):
            return {"exit_code": 0, "output": ""}
        return self.answers.pop(0) if self.answers else None


REFUSED = {"exit_code": 2, "output": "DENIED: e2e <component> runs in a room's own tree: pass --in=<tree id>. It builds and writes bundles\n"}
RED_E2E = {"exit_code": 1, "output": "  1 failed\n    e2e/a.spec.ts:3:1 > it works\n  2 passed (4.0s)\n"}
SPEC = "packages/element/e2e/objects-stickers.spec.ts"


def _component_repo(tmp_path):
    root = tmp_path / "projects" / PROJECT
    os.makedirs(root / "packages" / "element" / "e2e")
    (root / "package.json").write_text(json.dumps({"scripts": {"test": "x"}, "devDependencies": {"@playwright/test": "1", "vitest": "1"}}))
    (root / "playwright.config.ts").write_text("export default { projects: [{ name: 'chromium' }] }\n")
    (root / SPEC).write_text("test('x', () => {})\n")
    _git(str(root), "init", "-q")
    _git(str(root), "add", "-A")
    _git(str(root), "commit", "-qm", "base")
    return str(root)


def _onbase():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module("rigcore.onbase")


def test_a_refusal_for_want_of_a_tree_is_unreachable_never_unmeasured():
    onbase = _onbase()
    onbase._serverkit.sk_call = _Sk(REFUSED)
    state, line, _said = onbase.run_steps([{"tool": "run_e2e", "args": {"spec": SPEC}, "text": "e2e"}], "pie-js")
    assert state == onbase.UNREACHABLE and "pass --in=" in line


def test_the_readiness_e2e_check_of_a_component_runs_in_a_scratch_tree(tmp_path):
    onbase = _onbase()
    root = _component_repo(tmp_path)
    sk = _Sk(RED_E2E)
    onbase._serverkit.sk_call = sk
    state, _line = onbase.red_on_base(PROJECT, "npx playwright test " + SPEC, root)
    assert state == onbase.RED
    assert onbase.TREE_GIT_S >= 300, "a checkout over NFS took over 60 s under load (2026-11-11): the tree's git calls get their own timeout"
    runs = [c for c in sk.calls if c[0] not in ("install_deps", "remove_room_tree")]
    assert len(runs) == 1 and runs[0][1].get("worktree", "").startswith("onbase-pie-js-"), sk.calls
    assert [c[0] for c in sk.calls] == ["install_deps", runs[0][0], "remove_room_tree"]
    assert not os.path.exists(os.path.join(str(tmp_path / "projects"), ".worktrees", runs[0][1]["worktree"])), "the scratch tree is removed"
    listed = subprocess.run(["git", "-c", "safe.directory=*", "-C", root, "worktree", "list"], capture_output=True, text=True).stdout
    assert len(listed.strip().splitlines()) == 1, "no registration is left behind"
    assert onbase.red_on_base(PROJECT, "npx playwright test " + SPEC, "")[0] == onbase.UNREACHABLE, "no checkout: never a run sk-run refuses"


def test_a_kept_refusal_is_asked_again_and_the_verdict_is_never_check_base_unmeasured(tmp_path):
    onbase = _onbase()
    root = _component_repo(tmp_path)
    text = "---\nid: pie-js-70-x\nfiles: %s\ncheck: npx playwright test %s\nacceptance: x\n---\n" % (SPEC, SPEC)
    cache = {}
    onbase._serverkit.sk_call = _Sk(REFUSED)
    code, _why, _mark = onbase.dispatch_verdict(PROJECT, root, text, cache, True, once=True)
    assert code != "check_base_unmeasured", "a refusal is the rig's fault: the task is not parked as 'proved nothing'"
    for key in cache:                                    # an older rig kept it as unmeasured: asked again at once
        cache[key] = dict(cache[key], state=onbase.UNMEASURED, line="sk-run refused: e2e <component> runs in a room's own tree: pass --in=<tree id>")
    sk = _Sk(RED_E2E)
    onbase._serverkit.sk_call = sk
    assert onbase.dispatch_verdict(PROJECT, root, text, cache, True, once=True) == ("", "", "existing")
    assert any(c[1].get("worktree") for c in sk.calls)
