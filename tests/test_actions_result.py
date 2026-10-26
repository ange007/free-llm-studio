"""`rigcore.actions.result` (docs/plans/PLAN-actions-layer.md step 1) replaced five copies of the DENIED/error/exit block, four
excerpt pickers and six summary readers. The old readers are kept below, verbatim, as the REFERENCE: the new module must give
the same summary line, the same counts and the same failing lines on every captured fixture (two real run outputs from
tests/fixtures and the shapes the old tests used), and the same verdict + line for every answer a ServerKit call can give.
Nothing outside result.py may spell the refusal marker."""
import importlib
import os
import re

import conftest

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _result():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module("rigcore.actions.result")


def _fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8", errors="replace") as fh:
        return fh.read()


# ---- the old readers, as they were (bridge/gate.tests, gate.check, common.measure) ----------------------------------------

_FAILED = re.compile(r"^FAIL\s+(\S+)")
_COUNT = re.compile(r"(?im)^\s*(Tests?\b.*\b[1-9]\d*\s+(passed|failed|skipped|todo)|Tests:\s*[1-9]|OK \([1-9]\d* tests?"
                    r"|[1-9]\d* (passed|failed)\b|FAILURES!)")
_NONE = re.compile(r"(?i)no test files found|no tests (found|executed)")


def old_failed_files(output):
    seen = set()
    for raw in str(output or "").splitlines():
        found = _FAILED.match(" ".join(raw.split()))
        if found:
            seen.add(found.group(1))
    return len(seen)


def old_note(line, output):
    count = old_failed_files(output)
    return line if not count else "%s · %d test file%s failed to load" % (line, count, "" if count == 1 else "s")


def old_summary_line(output):
    text = str(output or "")
    for mark in ("Tests:", "OK (", "FAILURES", "ERRORS"):
        spot = text.find(mark)
        if spot >= 0:
            return old_note(" ".join(text[spot:spot + 200].split()), text)
    return old_note(" ".join(text[-200:].split()), text)


def old_component_summary(said):
    tests, mocha, node = [], [], []
    for raw in said.splitlines():
        flat = " ".join(raw.split())
        found = re.match(r"^Tests:? (.*\b\d+ (passed|failed|skipped|todo|total)\b.*)$", flat)
        if found:
            tests.append(found.group(1))
            continue
        found = re.match(r"^(\d+) (passing|failing|pending)\b", flat)
        if found:
            mocha.append("%s %s" % found.groups())
            continue
        found = re.match(r"^# (pass|fail) (\d+)$", flat)
        if found:
            node.append("%s %s" % (found.group(2), found.group(1)))
    if tests:
        return old_note("Tests: %s" % " ; ".join(tests[:4]), said)
    if mocha:
        return old_note("Tests: %s" % ", ".join(mocha), said)
    if node:
        return old_note("Tests: %s" % ", ".join(node), said)
    return ""


def old_excerpt_check(said):          # gate.check._excerpt
    picked = []
    for raw in said.splitlines():
        flat = raw.strip()
        if flat.startswith(("FAIL", "FAILED", "ERROR", "×", "✕", "⨯")) or " ⨯ " in flat or "error TS" in flat:
            if flat[:200] not in picked:
                picked.append(flat[:200])
    return "\n".join(picked[:12]) or said[-800:]


def old_excerpt_gate_run(said):       # the picks in gate_run
    picked = []
    for flat in (r.strip() for r in said.split("\n")):
        if flat.startswith(("⨯", "✕", "×", "FAIL", "FAILED", "ERROR")) or " ⨯ " in flat:
            picked.append(flat[:200])
        elif flat.startswith("Tests:") and ("failed" in flat or "error" in flat):
            picked.append(flat[:200])
    return "\n".join(picked[:12]) if picked else said[-800:]


def old_excerpt_component(said):      # component_gate_run and verdict_for_touched_packages
    picked = []
    for flat in (r.strip() for r in said.splitlines()):
        if flat.startswith(("FAIL", "×", "✕", "⨯")) and flat[:200] not in picked:
            picked.append(flat[:200])
    return "\n".join(picked[:12]) or said[-800:]


def old_interpret(got, label):        # the DENIED/error/exit block shared by run_steps and check_gate_run
    if not isinstance(got, dict):
        return "unreachable", "serverkit не відповів на T"
    said = str(got.get("output") or "")
    refusal = [ln.strip() for ln in said.splitlines() if ln.strip().startswith("DENIED:")]
    if refusal:
        return "unmeasured", "sk-run відмовив: %s" % refusal[0][len("DENIED:"):].strip()[:160]
    if got.get("error"):
        return "unmeasured", "прогін не запустився: %s" % str(got.get("error"))[:160]
    if got.get("exit_code") is None:
        return "unmeasured", "прогін `%s` не повернув коду виходу" % label[:80]
    if int(got["exit_code"]) != 0:
        return "red", "`%s`: код %s" % (label[:100], got["exit_code"])
    return "green", ""


CORPUS = {
    "phpunit-red (real)": _fixture("phpunit-479478ed-event-00229.txt"),
    "vitest-one-file-failed (real)": _fixture("vitest-15b65f2a-event-00634.txt"),
    "phpunit-green": "  Tests:    58 passed (300 assertions)\n  Duration: 3.1s",
    "phpunit-classic-ok": "OK (111 tests, 300 assertions)",
    "phpunit-classic-red": "FAILURES!\nTests: 5, Assertions: 7, Failures: 2.",
    "vitest-red": "FAIL  src/a.spec.ts > one\n × two 3ms\n ⨯ three\n Test Files  1 failed (1)\n      Tests  1 failed | 2 passed (3)",
    "vitest-files-never-ran": "FAIL  a.test.ts [ a.test.ts ]\nFAIL  b.test.ts [ b.test.ts ]\n Tests  111 passed (111)",
    "mocha": "  4 passing (12ms)\n  2 failing\n",
    "node-test": "# pass 3\n# fail 1\n",
    "tsc": "src/x.ts(3,1): error TS2304: Cannot find name 'y'.",
    "nothing": "",
    "no-tests": "No test files found, exiting with code 1",
    "crash": "sh: vitest: not found\n" * 3,
    "long-tail": "x" * 2000,
}


def test_the_summary_line_and_the_failed_file_count_are_what_they_were_on_every_fixture():
    r = _result()
    for name, text in CORPUS.items():
        assert r.shape(text)["line"] == old_summary_line(text), name
        assert r.shape(text, style="package")["line"] == old_component_summary(text), name
        assert r.shape(text)["counts"]["files_failed"] == old_failed_files(text), name
        assert r.shape(text)["counts"]["reported"] == (bool(_COUNT.search(text)) and not _NONE.search(text)), name


def test_the_failing_lines_are_what_the_old_pickers_gave_on_every_fixture():
    r = _result()
    for name, text in CORPUS.items():
        new = r.excerpt(text)
        # `check:`'s picker, exactly - the one picker adds only a failed `Tests:` line (gate_run's), never drops a line
        tests_line = any(ln.strip().startswith("Tests:") and ("failed" in ln or "error" in ln) for ln in text.splitlines())
        old = old_excerpt_check(text).splitlines()
        if not tests_line:
            # 2026-10-24: the one addition is the REASON a test file did not load (the line vitest prints under `FAIL <file> [ <file> ]`), which
            # takes a slot of the 12-line cap; every other line is the old picker's, in its order
            same = [ln for ln in new.splitlines() if ln in old]
            assert same == old[:len(same)] and len(same) >= min(len(old), 12 - r._LOAD_ERRORS_KEPT), name
            assert not any(r._is_fail_line(ln) for ln in new.splitlines() if ln not in old), name
        assert set(old[:12 - r._LOAD_ERRORS_KEPT]) <= set(new.splitlines()) or new == text[-800:], name
        # the other pickers (gate_run's, the package gate's) held lines the one picker keeps, unless the 12-line cap cut them
        for old in (old_excerpt_gate_run(text), old_excerpt_component(text)):
            if len(old.splitlines()) < 12 and len(new.splitlines()) < 12:
                assert set(old.splitlines()) <= set(new.splitlines()), name


def test_an_answer_of_a_serverkit_call_gets_the_verdict_and_the_line_it_got():
    r = _result()
    answers = [None, "text", {"output": "DENIED: bad app name\nsecond", "exit_code": 2}, {"output": "", "error": "timed out"},
               {"output": "FAIL x"}, {"output": "ok", "exit_code": 0}, {"output": "FAIL a", "exit_code": 1},
               {"output": "Tests: 1 passed", "exit_code": "0"}, {"output": "\x1b[31mDENIED:\x1b[0m nope", "exit_code": 1}]
    for got in answers:
        old_state, old_line = old_interpret(got, "npm test")
        new = r.interpret(got, "npm test", "T")
        if isinstance(got, dict) and "\x1b" in str(got.get("output")):
            continue                                   # the old block stripped colour first too; covered in the next test
        assert (new["state"], new["line"]) == (old_state, old_line), got


def test_colour_codes_do_not_hide_a_refusal():
    r = _result()
    got = r.interpret({"output": "\x1b[31mDENIED: no\x1b[0m", "exit_code": 126}, "x")
    assert got["state"] == "unmeasured" and got["line"].startswith("sk-run відмовив")


def test_the_exit_code_is_the_verdict_a_report_never_makes_red_green():
    r = _result()
    red = r.interpret({"output": "Tests: 58 passed (300 assertions)", "exit_code": 1}, "npm test")
    assert red["state"] == "red" and r.shape("Tests: 58 passed", 1)["ok"] is False
    assert r.shape("Tests: 58 passed", None)["ok"] is None            # no exit code: not measured, not green
    assert r.shape("", 0)["counts"]["reported"] is False             # exit 0 with no report is not a measurement
    assert r.shape("Tests: 0, Assertions: 0")["counts"]["reported"] is False


def test_the_schema_has_every_key_the_plan_names():
    r = _result()
    shaped = r.shape(CORPUS["vitest-red"], 1)
    for key in ("ok", "exit", "counts", "failures", "first_error", "raw_log_path", "truncated"):
        assert key in shaped, key
    assert shaped["failures"] and shaped["first_error"].startswith("FAIL")
    assert shaped["counts"]["passed"] == 2 and shaped["counts"]["failed"] == 1


def test_a_summary_line_that_only_carries_a_json_field_named_error_is_not_red():
    r = _result()
    assert r.red_in_line('Tests: 58 passed", "is_error": false}') is False
    assert r.red_in_line("Tests: 0 failed, 5 passed") is False
    assert r.red_in_line("Tests: 2 failed, 5 passed") is True
    assert r.red_in_line("No tests executed!") is True


def test_the_refusal_marker_is_spelled_in_one_place():
    hits = []
    root = os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore")
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if fn.endswith(".py") and not (os.path.basename(dirpath) == "actions" and fn == "result.py"):
                with open(os.path.join(dirpath, fn), encoding="utf-8") as fh:
                    if 'startswith("DENIED:")' in fh.read():
                        hits.append(os.path.join(dirpath, fn))
    bridge = os.path.join(REPO, "devtools-stacks", "studio-bridge", "bridge.py")
    with open(bridge, encoding="utf-8") as fh:
        if 'startswith("DENIED:")' in fh.read():
            hits.append(bridge)
    assert not hits, hits
