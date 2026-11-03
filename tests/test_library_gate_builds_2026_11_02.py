"""A library's gate proves it compiles, not only that its unit suite passes (task rig-gate-2026-11-02-a-library-merges-with-a-build-that-does-not-build).

efi 67abcd3 deleted nine re-wrappers from helpers.ts and left utils/index.ts importing them: unit 661 passed, it merged, `build:lib` failed and 47 vbb
tasks (whose pretest builds efi) were held for a day and a half. A library (components/*, libs/*) whose package.json has a typecheck script now runs it
beside `unit` (a library with only a build script, that); a red one holds the merge with its own line. An application keeps its plan. A stage whose
spec lists a follow-up file that no task names is reported on the card. Serverkit and the canvas's bash are stubbed at the module boundary.
"""
import importlib
import json

import conftest

UNIT_OK = {"exit_code": 0, "output": " Test Files  3 passed (3)\n      Tests  12 passed (12)\n"}
UNIT_RED = {"exit_code": 1, "output": " FAIL  src/a.test.ts > a\n Test Files  1 failed (3)\n      Tests  1 failed | 11 passed (12)\n"}
TSC_OK = {"exit_code": 0, "output": "---SUITE pack=node22@abc suite=typecheck---\n"}
TSC_RED = {"exit_code": 2, "output": "src/utils/index.ts(9,3): error TS2305: Module './helpers' has no exported member 'objectUtils'.\n"}
TSC_BASE_RED = {"exit_code": 2, "output": "src/old.ts(40,1): error TS2322: Type 'a' is not assignable to type 'b'.\n"}
TSC_BOTH = {"exit_code": 2, "output": TSC_BASE_RED["output"] + TSC_RED["output"]}
BUILD_RED = {"exit_code": 1, "output": 'src/utils/index.ts (9:2): "objectUtils" is not exported by "src/utils/helpers.ts"\n'}
CODE = ("src/utils/index.ts", "src/utils/helpers.ts")


def _scripts(**s):
    return json.dumps({"scripts": dict({"test": "vitest run"}, **s)})


def _fresh(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module(name)


class Sk:
    """Scripted serverkit: `{tool: answer}`, with `base` answering a `run_suite` that names no tree; every call recorded."""

    def __init__(self, base=None, **answers):
        self.answers, self.base, self.calls = answers, base, []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        if tool == "run_suite" and not args.get("worktree") and self.base is not None:
            return self.base
        return self.answers[tool]

    @property
    def tools(self):
        return [t for t, _ in self.calls]


def _gate(monkeypatch, sk, scripts, changed=CODE, stage0=False):
    t = _fresh("rigcore.gate.tests")
    monkeypatch.setattr(t._canvas, "oh_post", lambda path, body: {"stdout": "@@@package.json\n%s\n@@@END\n" % scripts})
    monkeypatch.setattr(t._serverkit, "sk_call", sk)
    monkeypatch.setattr(t, "package_roots", lambda p: [])
    monkeypatch.setattr(t._validate, "changed_file_paths", lambda p, b: list(changed))
    monkeypatch.setattr(t._records, "recall_goal", lambda cid: {"check_expect": "runs"} if stage0 else {})
    return t


def _said(t, key, suite, **kw):
    """The card's sentence for `key` in the language in force, up to its first free-text field (`shown`)."""
    return t._i18n.t(key, suite=suite, **dict({"shown": "\0"}, **kw)).split("\0")[0]


def _run(t, project="components/vue-edit-form-inputs", report=None):
    return t.component_gate_run(project, "6fa7fc88", cid="c1", branch="task/x", report=report)


# --------------------------------------------------------------------------------------------- the plan of a library

def test_a_library_with_a_typecheck_script_runs_it_beside_unit_and_a_red_one_holds_the_merge(monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK, run_suite=TSC_RED, base=TSC_OK)
    t = _gate(monkeypatch, sk, _scripts(typecheck="vue-tsc --noEmit"))
    ok, line, excerpt, _s = _run(t)
    assert ok is False, "unit green and the type check red is a red gate"
    assert sk.calls[0][0] == "run_npm_script" and sk.calls[1] == ("run_suite", {"app": "vue-edit-form-inputs", "suite": "typecheck",
                                                                              "worktree": "6fa7fc88", "timeout": 1500})
    assert _said(t, "gate.builds.red", "typecheck", shown="") in line and "TS2305" in line, "the card names which suite is red, by its own line"
    assert "TS2305" in excerpt


def test_a_green_typecheck_is_one_more_part_of_the_verdict(monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK, run_suite=TSC_OK)
    report = {}
    t = _gate(monkeypatch, sk, _scripts(**{"type-check": "tsc --noEmit"}))
    ok, line, excerpt, scope = _run(t, report=report)
    assert ok is True and excerpt == "" and scope == "повний"
    assert sk.tools == ["run_npm_script", "run_suite"] and _said(t, "gate.builds.green", "typecheck") in line and "npm:" in line
    assert "said" in report, "a green part leaves the unit output for the base comparison"


def test_a_library_with_only_a_build_script_is_proven_by_it_and_never_forgiven_by_the_base(monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK, run_suite=BUILD_RED, base=BUILD_RED)
    report = {}
    t = _gate(monkeypatch, sk, _scripts(build="vite build"))
    ok, line, _e, _s = _run(t, report=report)
    assert ok is False and sk.calls[1][1]["suite"] == "build" and _said(t, "gate.builds.red", "build", shown="") in line
    assert sk.tools == ["run_npm_script", "run_suite"], "a build writes into its tree: it is never run on the canonical base"
    assert "said" not in report, "the unit output must not forgive a red the build found"


def test_a_library_with_neither_script_keeps_its_plan(monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK)
    ok, line, _e, _s = _run(_gate(monkeypatch, sk, _scripts(lint="eslint")))
    assert ok is True and sk.tools == ["run_npm_script"] and "typecheck" not in line


def test_stage_zero_a_docs_or_test_only_diff_and_a_red_unit_run_earn_no_typecheck(monkeypatch):
    scripts = _scripts(typecheck="vue-tsc --noEmit")
    for kw in ({"stage0": True}, {"changed": ("docs/a.md", "README.md")}, {"changed": ("tests/unit/a.spec.ts",)}):
        sk = Sk(run_npm_script=UNIT_OK, run_suite=TSC_RED)
        assert _run(_gate(monkeypatch, sk, scripts, **kw))[0] is True and sk.tools == ["run_npm_script"], kw
    sk = Sk(run_npm_script=UNIT_RED, run_suite=TSC_RED)
    assert _run(_gate(monkeypatch, sk, scripts))[0] is False and sk.tools == ["run_npm_script"], "a red head is run again on the next one"


def test_an_application_is_not_given_a_library_suite_and_the_rule_is_the_one_the_consumer_check_uses(monkeypatch):
    b = _fresh("rigcore.gate.builds")
    runners = {"npm": True, "php": False, "e2e": False, "typecheck": True, "build": True}
    assert b.earns("kontrl", runners, CODE) == "" and b.earns("kontrl-mobile", runners, CODE) == ""
    for project in ("components/pie-js", "libs/@foundation", "libs/php-foundation"):
        assert b.earns(project, runners, CODE) == "typecheck" == b.library_suite(runners)
        assert b._records.is_library_project(project)
    assert b.earns("components/x", dict(runners, typecheck=False), CODE) == "build"
    assert b.earns("components/x", None, CODE) == "" and b.earns("components/x", runners, []) == "", "unknown is no plan, not a guess"


def test_the_manifest_probe_reads_the_scripts_a_library_is_proven_by(monkeypatch):
    t = _fresh("rigcore.gate.tests")
    for scripts, want in ((_scripts(typecheck="x", build="y"), (True, True)), (_scripts(**{"type-check": "x"}), (True, False)),
                          (_scripts(build="y"), (False, True)), (_scripts(), (False, False))):
        monkeypatch.setattr(t._canvas, "oh_post", lambda path, body, s=scripts: {"stdout": "@@@package.json\n%s\n@@@END\n" % s})
        got = t.project_runners("components/x", "task/x")
        assert (got["typecheck"], got["build"]) == want, scripts


# ----------------------------------------------------------------------------------------------- red on the base too

def test_a_typecheck_red_only_where_the_base_is_red_is_forgiven_and_a_new_error_is_not(monkeypatch):
    scripts = _scripts(typecheck="vue-tsc --noEmit")
    same = Sk(run_npm_script=UNIT_OK, run_suite=TSC_BASE_RED, base=TSC_BASE_RED)
    t = _gate(monkeypatch, same, scripts)
    ok, line, _e, _s = _run(t)
    assert ok is True and _said(t, "gate.builds.on_base", "typecheck", n=1) in line,"the same error on the canonical base is not this branch's (line numbers move)"
    new = Sk(run_npm_script=UNIT_OK, run_suite=TSC_BOTH, base=TSC_BASE_RED)
    assert _run(_gate(monkeypatch, new, scripts))[0] is False, "one error the base does not have keeps it red"
    unread = Sk(run_npm_script=UNIT_OK, run_suite={"exit_code": 2, "output": "Killed\n"}, base={"exit_code": 2, "output": "Killed\n"})
    assert _run(_gate(monkeypatch, unread, scripts))[0] is False, "a red that names no error is never forgiven"
    gone = Sk(run_npm_script=UNIT_OK, run_suite=TSC_RED, base={"exit_code": None, "output": ""})
    assert _run(_gate(monkeypatch, gone, scripts))[0] is False, "a base that cannot be read forgives nothing"


def test_a_typecheck_that_did_not_run_is_not_measured_never_green(monkeypatch):
    for answer in ({"exit_code": None, "output": ""}, {"output": "DENIED: no such suite"}):
        sk = Sk(run_npm_script=UNIT_OK, run_suite=answer)
        assert _run(_gate(monkeypatch, sk, _scripts(typecheck="x")))[0] is None, answer


# ------------------------------------------------------------------------------------- a follow-up no task carries

SPEC = "const FOLLOW_UPS = ['utils/index.ts', \"utils/other.ts\"]  // reports TS2305 until the next stage edits it\n"


def test_the_follow_ups_a_spec_declares_are_read_and_the_ones_no_task_names_are_unfiled():
    f = _fresh("rigcore.gate.followups")
    assert f.declared(SPEC) == ["utils/index.ts", "utils/other.ts"]
    assert f.declared("export const FOLLOW_UPS: string[] = ['a.ts']\nFOLLOW_UPS = ['a.ts', 'b.ts']") == ["a.ts", "b.ts"]
    assert f.declared("no list here") == []
    assert f.unfiled(["utils/index.ts", "utils/other.ts"], "files: src/utils/other.ts") == ["utils/index.ts"]
    assert f.line_for([]) == "" and "utils/index.ts" in f.line_for(["utils/index.ts"])


def test_a_changed_spec_with_an_unfiled_follow_up_is_reported_and_the_rooms_own_task_does_not_count(monkeypatch):
    f = _fresh("rigcore.gate.followups")
    seen = []

    def canvas(path, body):
        seen.append(body["command"])
        return {"stdout": SPEC + "@@@TASKS\nfiles: src/utils/other.ts\n"}

    monkeypatch.setattr(f._canvas, "oh_post", canvas)
    got = f.unfiled_follow_ups("components/vue-edit-form-inputs", "task/s4", ["tests/vitest/unit/core/helpersTrim.spec.ts", "src/a.ts"], "efi-s4")
    assert got == ["utils/index.ts"]
    assert '"$TREV:$p"' in seen[0], "the task files are read at the revision the project keeps them at, never from a checkout"
    assert "grep -h -E" in seen[0] and "helpersTrim.spec.ts" in seen[0] and "src/a.ts" not in seen[0] and "efi-s4" in seen[0], seen[0]
    assert f.unfiled_follow_ups("components/x", "task/s4", ["src/a.ts"], "t") == [], "no changed spec, no probe"
    monkeypatch.setattr(f._canvas, "oh_post", lambda path, body: {"stdout": "fatal: not a git repository"})
    assert f.unfiled_follow_ups("components/x", "task/s4", ["a.spec.ts"], "t") == [], "an unread probe reports nothing"


def test_the_card_of_a_green_merge_says_what_a_stage_left_unfiled():
    src = open(conftest.REPO_ROOT + "/devtools-stacks/rig-core/rigcore/merge/policy.py", encoding="utf-8").read()
    assert 'row.get("test_follow_ups")' in src and "_followups.line_for" in src
    tests_src = open(conftest.REPO_ROOT + "/devtools-stacks/rig-core/rigcore/gate/tests.py", encoding="utf-8").read()
    assert '_followups.unfiled_follow_ups' in tests_src and 'row["test_follow_ups"]' in tests_src
