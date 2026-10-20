"""2026-10-06: 1,159 of 12,155 room observations were over 6,000 characters; the trim existed (`obs-cap.py`) but served 20 of
6,422 terminal commands, and the rig's own `run_tests` / `run_npm_script` results (p90 11-14k characters) were cut by a blind
head+tail. There is now ONE trimmer, `canvas-workspace/obs_trim.py`: `obs-cap.py` pipes through it and `serverkit-mcp/server.py`
calls it on the result of every test/build verb. These tests pin what it keeps, that short output is left alone, and that
both callers use the same function.
"""
import importlib.machinery
import importlib.util
import io
import itertools
import os
import sys
import types

import conftest

CANVAS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace")
SERVER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "serverkit-mcp", "server.py")
_n = itertools.count()


def _load(name, path):
    sys.path.insert(0, CANVAS)
    try:
        loader = importlib.machinery.SourceFileLoader("%s_%d" % (name, next(_n)), path)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module
    finally:
        sys.path.remove(CANVAS)


def _trim_module():
    return _load("obs_trim_t", os.path.join(CANVAS, "obs_trim.py"))


def _long_failing_run():
    lines = ["> vitest run"] + ["PASS src/ok_%03d.test.ts (%d ms)" % (i, i) for i in range(300)]
    lines += ["FAIL src/cart.test.ts > Cart > adds two items",
              "TypeError: Cannot read properties of undefined (reading 'total') at src/cart.ts:41:9"]
    lines += ["PASS src/more_%03d.test.ts (%d ms)" % (i, i) for i in range(300)]
    lines += ["FAIL src/pay.test.ts > Pay > refuses a negative amount", "AssertionError: expected -1 to be 0",
              "Test Files  2 failed | 598 passed (600)", "Tests  2 failed | 1198 passed (1200)"]
    return "\n".join(lines)


def test_short_output_is_left_exactly_as_it_was(tmp_path):
    mod = _trim_module()
    text, path = mod.trim("ok\n3 passed\n", str(tmp_path / "raw"), exit_code=0)
    assert text == "ok\n3 passed\n" and path == ""
    assert not (tmp_path / "raw").exists(), "nothing was cut, so nothing is saved"


def test_a_long_run_keeps_failing_names_first_error_summary_exit_code_and_the_raw_path(tmp_path):
    mod = _trim_module()
    raw = _long_failing_run()
    assert len(raw) > 10000
    text, path = mod.trim(raw, str(tmp_path / "raw"), label="test", command="vitest run", exit_code=1)

    assert len(text) < len(raw) // 3, "the middle of the passing spam is gone"
    assert "FAIL src/cart.test.ts > Cart > adds two items" in text
    assert "FAIL src/pay.test.ts > Pay > refuses a negative amount" in text
    assert "TypeError: Cannot read properties of undefined (reading 'total') at src/cart.ts:41:9" in text, "the first error line"
    assert "Tests  2 failed | 1198 passed (1200)" in text, "the summary line"
    assert text.index("[exit code: 1]") > text.index("Tests  2 failed"), "the exit code is not dropped"
    assert text.startswith("$ vitest run")
    assert path and path in text, "the raw log's path is named"
    assert open(path, encoding="utf-8").read() == raw, "and the raw log is whole"


def test_phpunit_numbered_failure_headers_survive(tmp_path):
    mod = _trim_module()
    lines = ["PHPUnit 11", "There were 2 failures:", "", "1) Tests\\Feature\\CartTest::test_totals",
             "Failed asserting that 3 matches expected 4."]
    lines += ["....... %d / 900" % i for i in range(400)]
    lines += ["2) Tests\\Feature\\PayTest::test_refund", "Failed asserting that false is true.", "", "FAILURES!",
              "Tests: 900, Assertions: 1800, Failures: 2."]
    text, _path = mod.trim("\n".join(lines), str(tmp_path / "raw"), exit_code=1)
    assert "1) Tests\\Feature\\CartTest::test_totals" in text
    assert "2) Tests\\Feature\\PayTest::test_refund" in text
    assert "FAILURES!" in text


def test_obs_cap_pipe_uses_the_shared_function(tmp_path, monkeypatch):
    sys.modules.pop("obs_trim", None)
    cap = _load("obs_cap_t", os.path.join(CANVAS, "obs-cap.py"))
    assert cap.cap is sys.modules["obs_trim"].cap and cap.trim is sys.modules["obs_trim"].trim, "no second copy"
    raw = _long_failing_run()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["obs-cap.py", "test", "vitest run"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(raw))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    assert cap.main() == 0
    shown = out.getvalue()
    assert "FAIL src/pay.test.ts" in shown and ".freellm/obs/1.txt" in shown
    assert (tmp_path / ".freellm" / "obs" / "1.txt").read_text(encoding="utf-8") == raw
    assert (tmp_path / ".freellm" / "obs" / ".gitignore").exists(), "the raw logs never reach a commit"


# --------------------------------------------------------------------------------------------- the ServerKit side

def _remote(monkeypatch, tmp_path, ssh_output, with_trimmer=True):
    import subprocess
    ns = conftest.load_symbols_from_script(
        SERVER, ["EXIT_MARKER", "TRIMMED_VERBS", "_remote"],
        extra_globals={"os": os, "SSH_HOST": "app-host", "SSH_KEY": "/nonexistent", "RAW_DIR": str(tmp_path / "sk-raw"),
                       "obs_trim": _trim_module() if with_trimmer else None})
    done = types.SimpleNamespace(stdout=ssh_output, stderr="", returncode=0)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: done)
    return ns["_remote"]


def test_a_long_test_result_returned_to_a_room_is_trimmed_with_the_exit_code_and_the_raw_path(monkeypatch, tmp_path):
    raw = _long_failing_run()
    remote = _remote(monkeypatch, tmp_path, raw + "\n---EXIT:1---\n")
    got = remote("npm", "kontrl", "test")
    assert got["exit_code"] == 1
    assert len(got["output"]) < len(raw) // 3
    assert "FAIL src/cart.test.ts > Cart > adds two items" in got["output"] and "[exit code: 1]" in got["output"]
    assert got["raw_log"].startswith(str(tmp_path / "sk-raw")) and got["raw_log"] in got["output"]
    assert open(got["raw_log"], encoding="utf-8").read() == raw


def test_a_short_result_and_a_non_test_verb_are_not_trimmed(monkeypatch, tmp_path):
    short = _remote(monkeypatch, tmp_path, "3 passed\n---EXIT:0---\n")("tests", "kontrl")
    assert short["output"] == "3 passed" and short["exit_code"] == 0 and "raw_log" not in short
    big = "\n".join("log line %d" % i for i in range(1500))
    got = _remote(monkeypatch, tmp_path, big + "\n---EXIT:0---\n")("logs", "kontrl")
    assert "raw_log" not in got and "[output truncated]" in got["output"]
    assert "obs-cap" not in got["output"], "a log read is not a test run: it keeps the old cut"


def test_without_the_mounted_trimmer_the_old_cut_still_applies(monkeypatch, tmp_path):
    raw = _long_failing_run() * 2
    got = _remote(monkeypatch, tmp_path, raw + "\n---EXIT:1---\n", with_trimmer=False)("tests", "kontrl")
    assert "[output truncated]" in got["output"] and "raw_log" not in got


def test_server_py_carries_no_second_copy_of_the_trimmer():
    source = open(SERVER, encoding="utf-8").read()
    assert "FAILURE_RE" not in source and "obs_trim.trim(" in source
    compose = open(os.path.join(os.path.dirname(SERVER), "compose.yaml"), encoding="utf-8").read()
    assert "/root/.openhands-canvas/hooks/obs_trim.py:/app/obs_trim.py" in compose
    provision = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "oh-provision"), encoding="utf-8").read()
    assert "obs-cap.py|obs_trim.py" in provision, "a fresh install puts the trimmer where the hooks and the mount expect it"
