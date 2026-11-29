"""Runs that stayed "unmeasured" on 2026-10-10 (7 approved rooms that could not merge), one test per cause.

  * a workspace script that prints every package's own summary: each touched package answers for itself;
  * a syntax pass whose checker only REFUSED (a path that is not in the tree) is not measured, never red;
  * a retired room's tree is asked for again after a while, not once per head for ever."""
import time

import conftest  # noqa: F401

import rigcore.gate.check as check
import rigcore.gate.tests as gate


def test_a_touched_package_with_its_own_green_summary_is_green_when_another_package_was_red():
    sections = {"base-state": "FAIL  a.spec.ts\n Tests  1 passed (1)\n Test Files  3 failed (3)",
                "app-kernel": " Test Files  2 passed (2)\n      Tests  9 passed (9)"}
    ok, line, _excerpt, scope = gate.verdict_for_touched_packages(1, ["app-kernel"], sections)
    assert ok is True and scope == "app-kernel"


def test_a_touched_package_with_its_own_red_summary_is_red_even_when_not_last():
    sections = {"app-kernel": " Test Files  1 failed | 1 passed (2)\n      Tests  2 failed | 7 passed (9)",
                "base-state": " Tests  1 passed (1)"}
    ok, _line, _excerpt, _scope = gate.verdict_for_touched_packages(1, ["app-kernel"], sections)
    assert ok is False


def test_a_section_without_a_summary_still_reads_by_position():
    ok, _line, _e, _s = gate.verdict_for_touched_packages(1, ["theme-core"], {"app-kernel": "Tests  3 passed (3)"})
    assert ok is None                       # never reached: unknown, not green


def _fallback(monkeypatch, checked, files):
    monkeypatch.setattr(gate._serverkit, "sk_call",
                        lambda tool, args, timeout=0: {"error": "missing script: build"} if tool == "run_npm_script" else checked)
    monkeypatch.setattr(gate._validate, "changed_code_file_paths", lambda project, branch: files)
    monkeypatch.setattr(gate._validate, "changed_file_paths", lambda project, branch: files + ["docs/TASKS/x.md"])
    return gate.component_gate_fallback("components/pie-js", "abcd1234", "task/x")


def test_a_refused_syntax_check_is_unmeasured_not_red(monkeypatch):
    said = "REFUSED .freellm/toolchain: no such file in the tree abcd\nREFUSED docs/TASKS/x.md: no such file in the tree"
    green, line, _e, scope = _fallback(monkeypatch, {"exit_code": 1, "output": said}, ["src/a.js"])
    assert green is None and scope == "лише синтаксис" and "відмовила" in line


def test_a_real_fail_line_is_still_red(monkeypatch):
    said = "FAIL src/a.js:3:1: Unexpected token  [node --check]\nREFUSED x: no such file"
    green, _line, excerpt, _scope = _fallback(monkeypatch, {"exit_code": 1, "output": said}, ["src/a.js"])
    assert green is False and "FAIL src/a.js" in excerpt


def test_the_syntax_pass_names_only_checkable_surviving_files(monkeypatch):
    seen = {}

    def sk(tool, args, timeout=0):
        if tool == "run_npm_script":
            return {"error": "missing script: build"}
        seen["paths"] = args["paths"]
        return {"exit_code": 0, "output": "OK src/a.js"}
    monkeypatch.setattr(gate._serverkit, "sk_call", sk)
    monkeypatch.setattr(gate._validate, "changed_code_file_paths", lambda project, branch: ["src/a.js"])
    monkeypatch.setattr(gate._validate, "changed_file_paths", lambda project, branch: ["src/a.js", "docs/TASKS/x.md", ".freellm/toolchain"])
    green, *_ = gate.component_gate_fallback("components/pie-js", "abcd1234", "task/x")
    assert green is True and seen["paths"] == ["src/a.js"]


def _retired_room(monkeypatch, restore_ts, ok=False):
    row = {"branch": "task/x", "tree_restore_head": "h1", "tree_restore_ts": restore_ts}
    calls = []
    monkeypatch.setattr(check._git, "room_tree_retired", lambda cid, row=None: "room retired: tree gone")
    monkeypatch.setattr(check._git, "task_home", lambda cid, row=None: "/workspace/.worktrees/c/p")
    monkeypatch.setattr(check._records, "row_projects", lambda row: ["libs/p"])
    monkeypatch.setattr(check._records, "update_goal", lambda cid, fn: row.update(fn(dict(row))))
    monkeypatch.setattr(check._git, "ensure_task_tree",
                        lambda *a, **k: calls.append(a + (k.get("task", ""),)) or ((True, "") if ok else (False, "cannot move aside")))
    return row, calls


def test_a_recent_restore_attempt_is_not_repeated(monkeypatch):
    row, calls = _retired_room(monkeypatch, time.time())
    assert check.restore_retired_tree("c", row, "h1").startswith("room retired")
    assert calls == []


def test_an_old_restore_attempt_is_repeated_and_its_refusal_is_kept(monkeypatch):
    row, calls = _retired_room(monkeypatch, time.time() - check.RESTORE_RETRY_S - 5)
    said = check.restore_retired_tree("c", row, "h1")
    assert len(calls) == 1
    assert said.startswith("room retired") and "cannot move aside" in said
    assert row["tree_restore_why"] == "cannot move aside"
