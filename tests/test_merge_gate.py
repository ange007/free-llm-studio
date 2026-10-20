"""merge_allowed() and the gate's build/syntax/workspace fallbacks (bridge.py).

Four scenarios named by the task:
  * "unknown is not green" - no recorded run and the diff is not provably docs-only: refused, not
    read as a pass by default.
  * a docs-only diff passes without ever running a suite.
  * a library with no `test` script falls back to its `build` script (or, failing that, a syntax
    check) rather than being stuck unmergeable forever (`component_gate_fallback`).
  * a workspace of several npm packages gates only the packages the diff actually touched, from their
    own slice of the one combined run sk-run can address (`verdict_for_touched_packages`).
"""


def _base_row(**extra):
    row = {"branch": "task/demo-branch", "projects": ["demo-project"], "review_ok": True,
           "review_rounds": 1}
    row.update(extra)
    return row


def test_unknown_is_not_green(bridge):
    cid = "gate-unknown"
    bridge.module.save_goal(cid, _base_row())
    # No test_green at all, and the diff cannot be proven docs-only (unknown, not "no code").
    bridge.module.diff_is_docs_only = lambda projects, branch: None
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is False
    assert "не зелене" in why, why


def test_docs_only_diff_passes_without_a_run(bridge):
    cid = "gate-docs-only"
    bridge.module.save_goal(cid, _base_row())
    bridge.module.diff_is_docs_only = lambda projects, branch: True
    bridge.module.owner_merge_overlap = lambda projects, branch: (True, "no overlap")
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is True
    assert "код" in why or "дифф" in why.lower() or "прогін" in why.lower()


def test_no_review_ok_refuses_regardless_of_run(bridge):
    """The gate is AND, not OR: a green run with no review approval is still refused."""
    cid = "gate-no-review"
    bridge.module.save_goal(cid, _base_row(review_ok=False, review_rounds=0, test_green=True))
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is False
    assert "рев" in why.lower()


def test_library_without_test_script_falls_back_to_build(bridge):
    """component_gate_fallback: no `test` script, but `build` succeeds - green, scope names it."""
    calls = []

    def sk_call_stub(tool, args, timeout=1000):
        calls.append((tool, args))
        assert tool == "run_npm_script"
        assert args["script"] == "build"
        return {"exit_code": 0, "output": "webpack compiled successfully"}

    bridge.module.sk_call = sk_call_stub
    green, line, excerpt, scope = bridge.module.component_gate_fallback("libs/widget", "abcd1234", "task/x")
    assert green is True
    assert scope == "лише білд"
    assert excerpt == ""
    assert calls, "the fallback must actually try the build script"


def test_library_without_build_or_test_falls_back_to_syntax(bridge, monkeypatch):
    """Neither `test` nor `build`: the last resort is a syntax check over the branch's changed files."""
    def sk_call_stub(tool, args, timeout=1000):
        if tool == "run_npm_script":
            return {"error": "missing script: build"}
        if tool == "validate_code":
            assert args["paths"] == ["src/a.js", "src/b.js"]
            return {"exit_code": 0, "output": "no issues"}
        raise AssertionError("unexpected tool %r" % tool)

    bridge.module.sk_call = sk_call_stub
    bridge.module.changed_file_paths = lambda project, branch: ["src/a.js", "src/b.js"]
    bridge.module.changed_code_file_paths = bridge.module.changed_file_paths
    green, line, excerpt, scope = bridge.module.component_gate_fallback("libs/widget", "abcd1234", "task/x")
    assert green is True
    assert scope == "лише синтаксис"


def test_workspace_gates_only_touched_packages(bridge):
    """verdict_for_touched_packages: a combined run that stopped after the *last* touched package
    still counts every touched package ahead of it as green; a touched package with no section at all
    (the loop never reached it) is unmeasured, not green."""
    sections = {
        "pkg-a": "  1 passing\n",
        "pkg-b": "  2 passing\n",
        # pkg-c is touched but the combined run's own loop stopped before reaching it (see docstring
        # of verdict_for_touched_packages: "not measured", not "green").
    }
    ok, line, excerpt, scope = bridge.module.verdict_for_touched_packages(
        code=1, touched=["pkg-a", "pkg-b", "pkg-c"], sections=sections)
    assert ok is None, "an unmeasured touched package must make the whole verdict unknown, not green"
    assert "pkg-c" in line

    # Now every touched package has a section and the run's own exit code is 0: all green.
    ok2, line2, excerpt2, scope2 = bridge.module.verdict_for_touched_packages(
        code=0, touched=["pkg-a", "pkg-b"], sections=sections)
    assert ok2 is True
    assert scope2 == "pkg-a, pkg-b"

    # An untouched package elsewhere in the diff must never appear in the verdict at all.
    assert "pkg-untouched" not in line2
