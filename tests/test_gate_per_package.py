"""The gate measures each touched package by itself, against the same package on the base (2026-10-11, why rooms do not merge).

  * a workspace whose first package is red on the base: a branch that touches only the second is measured on the second;
  * a touched package red on the branch is forgiven only where the same package is red on the base, never when the base is
    green or the package is new;
  * a base cached green is measured fresh once when the run fails only in files the branch did not change (vicus, stale);
  * a check naming a test that matched nothing is not measured, never green;
  * a review `ok` with no measured run is not an approval the merge gate accepts, and says what is missing.
Everything is stubbed at the module boundary: no sk-run, no canvas, no network."""
import importlib


PROJECT = "libs/@foundation"
SPEC = "app-kernel/src/__tests__/acl.spec.ts"
GREEN_RUN = {"exit_code": 0, "output": " Test Files  2 passed (2)\n      Tests  9 passed (9)"}


def _vitest(fails, passed=9):
    lines = [" RUN  v1.6.0 /app"]
    for path, test in fails:
        lines += [" FAIL  %s > %s" % (path, test), "AssertionError: expected false to be true"]
    lines += [" Test Files  %d failed | 2 passed (3)" % len(fails),
              "      Tests  %d failed | %d passed (%d)" % (len(fails), passed, passed + len(fails))]
    return {"exit_code": 1, "output": "\n".join(lines)}


class _Sk:
    """A scripted serverkit: `by_package` answers per `package` argument (a list is handed out in order); calls recorded."""

    def __init__(self, by_package=None, whole=None):
        self.by_package = {k: (list(v) if isinstance(v, list) else [v]) for k, v in (by_package or {}).items()}
        self.whole = whole
        self.calls = []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        if args.get("package") is not None or "package" in args:
            queue = self.by_package.get(args["package"])
            if not queue:
                raise AssertionError("unexpected run of package %s" % args["package"])
            return queue.pop(0) if len(queue) > 1 else queue[0]
        if self.whole is None:
            raise AssertionError("unexpected whole-suite run %s" % args)
        return self.whole


def _gate(bridge, tmp_path, monkeypatch, sk, changed, roots=("base-state", "app-kernel")):
    gate = importlib.import_module("rigcore.gate.tests")
    monkeypatch.setattr(gate._serverkit, "sk_call", sk)
    monkeypatch.setattr(gate._config, "BASE_FAILURES", str(tmp_path / "base-failures.json"))
    monkeypatch.setattr(gate, "package_roots", lambda project: list(roots))
    monkeypatch.setattr(gate._validate, "changed_file_paths", lambda project, branch: list(changed))
    monkeypatch.setattr(gate._git, "branch_head", lambda cid, project: "base1")
    return gate


def test_a_red_first_package_does_not_hide_the_one_the_branch_touched(bridge, tmp_path, monkeypatch):
    sk = _Sk({"app-kernel": GREEN_RUN})                      # base-state (red on the base) is never run: nothing touched it
    gate = _gate(bridge, tmp_path, monkeypatch, sk, ["app-kernel/src/a.ts"])
    ok, line, _excerpt, scope = gate.component_gate_run(PROJECT, "key1", branch="task/x")
    assert ok is True and scope == "app-kernel" and line.startswith("app-kernel: ")
    assert [c[1].get("package") for c in sk.calls] == ["app-kernel"] and sk.calls[0][1]["worktree"] == "key1"


def test_a_touched_package_red_on_the_branch_and_green_on_the_base_fails_the_room(bridge, tmp_path, monkeypatch):
    red = _vitest([(SPEC, "denies")])
    sk = _Sk({"app-kernel": [red, GREEN_RUN]})               # the branch run, then the base run of the same package
    gate = _gate(bridge, tmp_path, monkeypatch, sk, ["app-kernel/src/a.ts"])
    ok, line, excerpt, _scope = gate.component_gate_run(PROJECT, "key1", branch="task/x")
    assert ok is False and "app-kernel:" in line and "FAIL" in excerpt
    assert [c[1].get("worktree") for c in sk.calls] == ["key1", None]          # the base is the canonical checkout, measured once


def test_a_touched_package_red_only_where_the_same_package_is_red_on_the_base_is_forgiven_and_named(bridge, tmp_path, monkeypatch):
    sk = _Sk({"app-kernel": [_vitest([(SPEC, "denies")]), _vitest([(SPEC, "denies")])],
              "theme-core": GREEN_RUN}, whole=None)
    gate = _gate(bridge, tmp_path, monkeypatch, sk, ["app-kernel/src/a.ts", "theme-core/x.ts"],
                 roots=("app-kernel", "theme-core"))
    report = {}
    ok, line, _excerpt, scope = gate.component_gate_run(PROJECT, "key1", branch="task/x", report=report)
    assert ok is True and scope == "app-kernel, theme-core"
    assert "app-kernel:" in line and "theme-core:" in line and gate.VS_BASE_LEAD in line
    assert report["vs_base"] == "%s: app-kernel" % gate.VS_BASE_LEAD


def test_a_red_package_that_is_new_on_the_base_fails_the_room(bridge, tmp_path, monkeypatch):
    absent = {"exit_code": 1, "output": "sh: cd: new-pkg: No such file or directory"}
    sk = _Sk({"new-pkg": [_vitest([(SPEC, "denies")]), absent]})
    gate = _gate(bridge, tmp_path, monkeypatch, sk, ["new-pkg/src/a.ts"], roots=("new-pkg", "app-kernel"))
    assert gate.component_gate_run(PROJECT, "key1", branch="task/x")[0] is False


def test_a_package_with_no_test_report_is_not_measured(bridge, tmp_path, monkeypatch):
    sk = _Sk({"app-kernel": {"exit_code": 0, "output": "> test\n> echo ok\nok"}})
    gate = _gate(bridge, tmp_path, monkeypatch, sk, ["app-kernel/src/a.ts"])
    ok, line, _e, _s = gate.component_gate_run(PROJECT, "key1", branch="task/x")
    assert ok is None and "не виміряно" in line


def test_a_runner_that_takes_no_package_falls_back_to_the_combined_run(bridge, tmp_path, monkeypatch):
    denied = {"exit_code": 2, "output": "DENIED: too many arguments"}
    whole = {"exit_code": 0, "output": "== app-kernel\n Test Files  2 passed (2)\n      Tests  9 passed (9)"}

    class _Old(_Sk):
        def __call__(self, tool, args, timeout=1000):
            self.calls.append((tool, dict(args)))
            return denied if "package" in args else whole
    sk = _Old()
    gate = _gate(bridge, tmp_path, monkeypatch, sk, ["app-kernel/src/a.ts"])
    assert gate.component_gate_run(PROJECT, "key1", branch="task/x")[0] is True and len(sk.calls) == 2


# ------------------------------------------------------------------------------------------ a stale green base

def test_a_base_cached_green_is_measured_fresh_once_when_the_run_fails_in_untouched_files(bridge, tmp_path, monkeypatch):
    sk = _Sk(whole=_vitest([(SPEC, "denies")]))
    gate = _gate(bridge, tmp_path, monkeypatch, sk, ["src/changed.ts"])
    onbase = importlib.import_module("rigcore.onbase")
    store = gate._config.BASE_FAILURES
    importlib.import_module("rigcore.common.filestore").update_json(
        store, lambda d: d.update({"components/pie-js|base1": {"state": "green", "ids": {}, "line": "", "at": 1, "head": "base1"}}),
        default={})
    said = _vitest([(SPEC, "denies")])["output"]
    line = gate.base_red_line({"components/pie-js": said}, ["src/changed.ts"])
    assert gate.VS_BASE_LEAD in line and len(sk.calls) == 1                     # the fresh base is red in the same place
    assert onbase.failures_on_base("components/pie-js", "base1", store)["remeasured"] is True
    assert gate.base_red_line({"components/pie-js": said}, ["src/changed.ts"]) == line and len(sk.calls) == 1   # once


def test_a_green_base_is_kept_when_the_failure_is_in_a_file_the_branch_changed(bridge, tmp_path, monkeypatch):
    sk = _Sk()                                              # a base run would be one call too many
    gate = _gate(bridge, tmp_path, monkeypatch, sk, [SPEC])
    importlib.import_module("rigcore.common.filestore").update_json(
        gate._config.BASE_FAILURES,
        lambda d: d.update({"components/pie-js|base1": {"state": "green", "ids": {}, "line": "", "at": 1, "head": "base1"}}),
        default={})
    assert gate.base_red_line({"components/pie-js": _vitest([(SPEC, "denies")])["output"]}, [SPEC]) == "" and sk.calls == []


# ------------------------------------------------------------------------------------------ the check and the review

VICUS_STAGE = """---
id: vicus-prod-47-s1-manual-checkout-carries-hours
project: vicus
source: analysis
severity: major
files: tests/Feature/GlobalSettingsUsageTest.php
check: php artisan test tests/Feature/GlobalSettingsUsageTest.php
acceptance: "x"
generated_by: split
---
"""


def _room(bridge, cid, task_text):
    m = bridge.module
    m.save_goal(cid, {"objective": "x", "projects": ["vicus"], "branch": "task/vicus-prod-47-s1-manual-checkout-carries-hours",
                      "task": "vicus-prod-47-s1-manual-checkout-carries-hours",
                      "worktree": "/workspace/.worktrees/" + cid})
    m.branch_head = lambda c, p: "h1"
    m.room_tree_retired = lambda c, r=None: ""
    m.oh_post = lambda path, body: {"stdout": task_text}


def test_a_check_on_a_file_that_is_not_there_is_not_measured_never_green(bridge):
    m = bridge.module
    _room(bridge, "miss-1", VICUS_STAGE)
    m.sk_call = lambda tool, args, timeout=1000: {"exit_code": 0, "output": "\n   WARN  No tests found.\n\nNo tests executed!"}
    green, line = m.check_gate_run("miss-1")
    assert green is None and ("жодного тесту не запущено" in line or "раннером" in line)
    row = m.recall_goal("miss-1")
    assert row["check_state"] == "unmeasured" and "check_green" not in row
    assert m.check_gate("miss-1", row)[0] is False


def test_a_check_that_ran_its_test_is_still_green(bridge):
    m = bridge.module
    _room(bridge, "miss-2", VICUS_STAGE)
    m.sk_call = lambda tool, args, timeout=1000: {"exit_code": 0, "output": "  Tests:    2 passed (3 assertions)"}
    assert m.check_gate_run("miss-2")[0] is True


def test_a_review_ok_without_a_measured_run_is_refused_and_the_gate_says_what_is_missing(bridge):
    m = bridge.module
    unmeasured = "libs/@foundation: app-kernel: не виміряно"
    m.save_goal("okun-1", {"objective": "x", "projects": ["vicus"], "branch": "task/t", "review_ok": True, "review_rounds": 1,
                           "test_unmeasured": unmeasured})
    m.branch_head = lambda c, p: "h1"
    m.review_approval_stale = lambda cid, row: ""
    m.validate_gate = lambda cid, row: (True, "")
    m.branch_without_source_change = lambda *a, **k: (False, "")
    m.diff_is_docs_only = lambda projects, branch: False
    allowed, why = m.merge_allowed("okun-1")
    assert allowed is False and "рев'ю ok" in why and "немає виміряного прогону" in why and unmeasured in why
    brief = importlib.import_module("rigcore.review.brief")
    said = brief.check_result({"test_unmeasured": unmeasured})
    assert "NOT measured" in said and unmeasured in said and "no run recorded" not in said
    assert brief.check_result({}) == "no run recorded."
