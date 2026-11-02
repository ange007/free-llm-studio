"""Three gate defects measured live on 2026-10-24 (CT 109 goal records, VM 105 journal and trees). Tier 1, no network.

1. Room 46942525 (vue-block-builder): the gate's full run was `Tests: 285 passed (285) · 66 test files failed to load`, and the record kept only
   vitest's `FAIL <spec> [ <spec> ]` lines - not one line of WHY. The same tree passed every file under proj-test later. The excerpt now keeps the
   reason line vitest prints under a group of files that did not load, and a run that is mostly files that did not load (no test failed) is
   measured once more before the room is told it is red.
2. Room 47b80640 (vbb-history-undo-orphans-selected-element) was cut from 03bef1f6, where its check's spec did not exist; an outside commit then
   landed a spec of the same path, the dispatcher ran it green on master and parked the task `check_green_on_base`. That park then refused the
   room's own heir and showed its reviewed fix as a given-up task. The check is now classified on the task's dispatch base, and the park holds no
   continued room and no approved branch.
3. Room 2e79ccc0 (pie-js-30 s4), overruled, merge refused on a conflict: the resolver never started ("a reviewer without a tree of its own"), the
   conflict entry stayed `pending` with no resolver, every later merge press said "the resolver is still working", and nobody acted. A conflict
   nobody has in hand is now a red-gate `base` reason: the room gets the reconcile round, bounded by the `check` budget.
"""
import importlib
import os
import subprocess

import conftest  # noqa: F401
from test_check_measurable_before_dispatch import COMPONENT, GREEN, _Sk, _component, _mods, _task, _write

import rigcore.actions.result as result
import rigcore.common.cause as cause
import rigcore.common.parked as parked

FILES_DID_NOT_LOAD = "\n".join(
    [" RUN  v2.1.9 /components/vue-block-builder", ""]
    + [" ✓ src/__tests__/unit/u%d.spec.ts (17 tests) 30ms" % i for i in range(17)]
    + ["", "⎯⎯⎯⎯⎯⎯ Failed Suites 66 ⎯⎯⎯⎯⎯⎯⎯", ""]
    + [" FAIL  src/__tests__/component/c%d.spec.ts [ src/__tests__/component/c%d.spec.ts ]" % (i, i) for i in range(66)]
    + ["Error: Failed to resolve import \"vue-edit-form-inputs\" from \"src/editor/OptionsModal.vue\". Does the file exist?",
       "  Plugin: vite:import-analysis", " ❯ TransformPluginContext._formatError node_modules/vite/dist/node/chunks/dep.js:49258:41",
       "⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯[1/66]⎯", "",
       " Test Files  66 failed | 17 passed (83)", "      Tests  285 passed (285)", "   Duration  41.20s"])
ALL_GREEN = " Test Files  83 passed (83)\n      Tests  1049 passed (1049)\n"


# ------------------------------------------------------------------------------------------------- 1. the excerpt and the storm

def test_the_excerpt_keeps_why_the_files_did_not_load_within_its_limit():
    text = result.excerpt(FILES_DID_NOT_LOAD)
    lines = text.splitlines()
    assert len(lines) == 12, "the limit stands"
    assert lines[0].startswith("FAIL  src/__tests__/component/c0.spec.ts [")
    assert lines[1].startswith("Error: Failed to resolve import \"vue-edit-form-inputs\""), "the reason follows the group's first FAIL line"
    assert "Plugin:" not in text and "❯" not in text and "⎯" not in text
    shaped = result.shape(FILES_DID_NOT_LOAD, 1, style="package")
    assert shaped["excerpt"] == text and shaped["line"] == "Tests: 285 passed (285) · 66 test files failed to load"


def test_a_failed_test_keeps_its_excerpt_as_before():
    said = " FAIL  src/a.spec.ts > suite > adds\nAssertionError: expected 1 to be 2\n Test Files  1 failed (1)\n      Tests  1 failed (1)"
    assert result.excerpt(said) == "FAIL  src/a.spec.ts > suite > adds", "only a file that did not LOAD carries a reason line"


def test_jest_suite_failed_to_run_keeps_the_error_under_its_bullet():
    said = "FAIL src/a.test.js\n  ● Test suite failed to run\n\n    Cannot find module 'x' from 'src/a.test.js'\n\nTest Suites: 1 failed, 1 total"
    assert result.excerpt(said).splitlines()[:2] == ["FAIL src/a.test.js", "Cannot find module 'x' from 'src/a.test.js'"]


def test_a_load_storm_is_most_files_not_loading_with_no_failed_test():
    assert result.load_storm(FILES_DID_NOT_LOAD)
    assert not result.load_storm(FILES_DID_NOT_LOAD.replace("Tests  285 passed (285)", "Tests  1 failed | 284 passed (285)")), "a failed test is the room's"
    assert not result.load_storm(FILES_DID_NOT_LOAD.replace("66 failed | 17 passed (83)", "66 failed | 100 passed (166)")), "a minority"
    assert not result.load_storm(FILES_DID_NOT_LOAD.replace(" Test Files  66 failed | 17 passed (83)", "")), "no file count, no verdict"
    assert not result.load_storm(ALL_GREEN)
    assert result.load_storm("FAIL a.test.js\nFAIL b.test.js\nTest Suites: 2 failed, 1 passed, 3 total\nTests: 4 passed, 4 total")


def _gate(monkeypatch, *answers):
    gate = importlib.import_module("rigcore.gate.tests")
    sk = _Sk(*answers)
    monkeypatch.setattr(gate._serverkit, "sk_call", sk)
    return gate, sk


def test_the_gate_measures_a_load_storm_once_more_and_the_second_answer_counts(monkeypatch):
    gate, sk = _gate(monkeypatch, {"exit_code": 1, "output": FILES_DID_NOT_LOAD}, {"exit_code": 0, "output": ALL_GREEN})
    got = gate._suite_run("run_npm_script", {"app": "vue-block-builder", "script": "test", "worktree": "46942525"}, timeout=1600)
    assert got["state"] == result.GREEN and len(sk.calls) == 2 and sk.calls[0] == sk.calls[1]


def test_a_storm_that_repeats_is_red_and_never_measured_a_third_time(monkeypatch):
    storm = {"exit_code": 1, "output": FILES_DID_NOT_LOAD}
    gate, sk = _gate(monkeypatch, storm, storm, storm)
    got = gate._suite_run("run_npm_script", {"app": "vue-block-builder", "script": "test"})
    assert got["state"] == result.RED and len(sk.calls) == 2
    assert "Failed to resolve import" in got["excerpt"], "the room is told why"


def test_an_ordinary_red_run_and_an_unanswered_second_run(monkeypatch):
    red = {"exit_code": 1, "output": " FAIL  a.spec.ts > x\n Test Files  1 failed (1)\n      Tests  1 failed (1)"}
    gate, sk = _gate(monkeypatch, red)
    assert gate._suite_run("run_tests", {"app": "kontrl"}, "run_tests")["state"] == result.RED and len(sk.calls) == 1
    gate, sk = _gate(monkeypatch, {"exit_code": 1, "output": FILES_DID_NOT_LOAD}, None)
    got = gate._suite_run("run_npm_script", {"app": "vue-block-builder"})
    assert got["state"] == result.RED and len(sk.calls) == 2, "serverkit silent on the second run: the first answer stands"


# --------------------------------------------------------------------------------- 2. the dispatch base and the green-on-base park

def _git(root, *args):
    return subprocess.run(["git", "-c", "safe.directory=" + str(root), "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root)] + list(args),
                          check=True, capture_output=True, text=True).stdout.strip()


def test_the_check_is_classified_on_the_dispatch_base_not_on_todays_checkout(tmp_path):
    _measure, onbase, _plan = _mods()
    spec = "src/__tests__/unit/store/history-state.spec.ts"
    root = tmp_path / "projects" / COMPONENT
    _component(root)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "the room is cut here")
    cut = _git(root, "rev-parse", "HEAD")
    _write(root, spec, "an outside commit's spec of the same path")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "wip: an outside agent")
    text = _task("npx vitest run " + spec, [spec])
    onbase._serverkit.sk_call = sk = _Sk(GREEN, GREEN)
    assert onbase.dispatch_verdict(COMPONENT, str(root), text, {}, True, base=cut) == ("", "", "creates")
    assert sk.calls == [], "a test the task creates is not run on the base"
    assert onbase.dispatch_verdict(COMPONENT, str(root), text, {}, True)[0] == "check_green_on_base", "without a base: today's checkout, as before"
    assert onbase.dispatch_verdict(COMPONENT, str(root), text, {}, True, base="0" * 40)[0] == "check_green_on_base", "an unknown commit: as before"


def _room(cid, created, **extra):
    return dict({"_cid": cid, "task": "s1", "projects": [COMPONENT], "created": created}, **extra)


def test_the_dispatch_base_is_the_newest_room_cut_for_the_task():
    rows = [_room("a" * 8, "2026-10-22T01:00:00Z", start_head="1" * 40), _room("b" * 8, "2026-10-23T02:35:14Z", start_head="03bef1f6" + "0" * 32),
            _room("c" * 8, "2026-10-23T05:00:00Z"), dict(_room("d" * 8, "2026-10-24T00:00:00Z", start_head="2" * 40), task="other")]
    assert parked.dispatch_base(rows, COMPONENT, "s1") == "03bef1f6" + "0" * 32
    assert parked.dispatch_base(rows, COMPONENT, "nothing") == ""


def _task_file(root, text="---\nid: s1\ncheck: npx vitest run a.spec.ts\n---\n"):
    folder = os.path.join(str(root), COMPONENT, "docs", "TASKS")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "s1.md"), "w", encoding="utf-8") as fh:
        fh.write(text)


def test_a_green_on_base_park_holds_no_continued_room_and_no_approved_branch(tmp_path):
    goals, projects = str(tmp_path / "goals"), str(tmp_path / "projects")
    os.makedirs(goals)
    _task_file(projects)
    parked.park(goals, COMPONENT, "s1", parked.CHECK_GREEN, "its check is green on the base before any work",
                sig=parked.task_sig(projects, COMPONENT, "s1"))
    parks = parked.read_parks(goals)
    worked = _room("47b80640", "2026-10-23T02:35:14Z", branch="task/x-47b80640", review_verdict="ok", review_ok=True, merge_ok=False)

    def hold(rows, continuing=""):
        return parked.owner_hold_detail(rows, parks, COMPONENT, "s1", None, root=projects, write=False, continuing=continuing)[0]

    assert hold([]) == parked.CHECK_GREEN, "a task nobody worked on: the park stands"
    assert hold([], continuing="47b80640") == "", "the room being continued (its heir, its fix round) is not a new room"
    assert parked.approved_room([worked], COMPONENT, "s1")["_cid"] == "47b80640"
    assert hold([worked]) == "", "a branch its review approved is the owner's merge decision, not 'nothing to do'"
    assert hold([dict(worked, merged=True)]) == parked.CHECK_GREEN
    assert hold([dict(worked, review_verdict="changes")]) == parked.CHECK_GREEN
    assert hold([dict(worked, superseded_by="x")]) == parked.CHECK_GREEN


# ----------------------------------------------------------------------------------------- 3. a conflict nobody has in hand

HEAD = "220a48d1e5061424123b448ecd0469c63c2e400f"
OVERRULED = {"review_verdict": "ok", "review_overruled": True, "check_cmd": "npx vitest run x.test.ts", "check_green": True, "check_head": HEAD,
             "test_green": True, "test_head": HEAD, "validate_ok": True, "branch": "task/x",
             "conflicts": {"components/pie-js": {"key": "220a48d:b658c27", "files": ["packages/element/src/pie-editor/tool-panel.ts"],
                                                  "state": "pending"}}}


def _with(state, **entry):
    return dict(OVERRULED, conflicts={"components/pie-js": dict(OVERRULED["conflicts"]["components/pie-js"], state=state, **entry)})


def test_a_conflict_whose_resolver_never_started_is_the_rooms_reconcile_round():
    reasons = cause.red_gate_reason(OVERRULED)
    assert [r[0] for r in reasons] == ["base"] and "tool-panel.ts" in reasons[0][1] and "b658c27" in reasons[0][1]
    assert reasons[0][2] == "packages/element/src/pie-editor/tool-panel.ts"
    for state in ("unstarted", "blocked", "rejected"):
        assert [r[0] for r in cause.red_gate_reason(_with(state))] == ["base"], state
    assert cause.red_gate_reason(_with("pending", rcid="9f00aa11")) == [], "a resolver works on it"
    assert cause.red_gate_reason(_with("proposed", patch="diff")) == [], "its patch waits for the owner's apply"
    assert cause.red_gate_reason(dict(OVERRULED, check_head="1" * 40, test_head="1" * 40)) == [], "the head moved: that conflict is not this one"
    assert cause.red_gate_reason(dict(OVERRULED, review_verdict="changes")) == [], "a review's own round carries the conflict"
    note = importlib.import_module("rigcore.review.redgate").red_gate_note(reasons)
    assert "tool-panel.ts" in note and "reconcile" in note


def test_the_red_gate_key_names_the_conflict_so_it_is_answered_once():
    redgate = importlib.import_module("rigcore.review.redgate")
    assert redgate.red_gate_key(OVERRULED) == "v:|c:%s|m:220a48d:b658c27" % HEAD
    assert redgate.red_gate_key(_with("proposed")) == "v:|c:%s" % HEAD, "nothing open: the key every record had before"


def test_the_merge_no_longer_dedups_on_a_resolver_that_never_started():
    src = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "merge", "finish.py"))
    assert '(_cause.conflict_in_hand(entry) or entry.get("state") == "rejected")' in src
    assert '"state": "unstarted"' in src
