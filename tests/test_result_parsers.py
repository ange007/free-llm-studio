"""The result-parser registry (toolchain packs design 2026-10-25, section 8, step s2).

A pack's suite names its parser in its first line (`---SUITE ... parser=<name>---`); `rigcore.actions.result` reads such a run with that
parser - counts, failing ids, where a file did not load, "nothing selected" - and keeps its old chain for a run without the header. The
verdict stays the exit code. obs_trim keeps every line a parser reads, from a copy of the patterns this test holds equal.
"""
import os
import sys

import conftest
import rigcore.actions.parsers as parsers
import rigcore.actions.result as result
import rigcore.common.packspec as packspec

sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace"))
import obs_trim  # noqa: E402


def head(parser, suite="unit", pack="flutter344"):
    return "---SUITE pack=%s@1a2b3c4d suite=%s parser=%s tree=9373e28---\n" % (pack, suite, parser)


FLUTTER_GREEN = head("flutter-test") + """00:00 +0: loading /src/kontrl-mobile/test/core_test.dart
00:02 +0: core: parses a check-in
00:02 +1: core: rejects a bad token
00:03 +2: All tests passed!
"""
FLUTTER_RED = head("flutter-test") + """00:00 +0: loading /src/app/test/core_test.dart
00:01 +0: test/core_test.dart: parses a check-in
00:01 +1: test/core_test.dart: rejects a bad token
00:01 +1 -1: test/core_test.dart: rejects a bad token [E]
  Expected: <401>
    Actual: <200>
  package:matcher                 expect
  test/core_test.dart 31:5        main.<fn>.<fn>
00:02 +1 -1: loading /src/app/test/broken_test.dart
00:02 +1 -2: loading /src/app/test/broken_test.dart [E]
  Failed to load "/src/app/test/broken_test.dart": Compilation failed for testPath=/src/app/test/broken_test.dart
  lib/core/api/api_client.dart:12:3: Error: Undefined name 'dio'.
00:02 +1 -2: Some tests failed.
"""
ANALYZE_RED = head("dart-analyze", "analyze") + """Analyzing app...

  error • Undefined name 'dio' • lib/core/api/api_client.dart:12:3 • undefined_identifier
warning • Unused import: 'dart:io' • lib/main.dart:3:8 • unused_import
   info • Prefer const with constant constructors • lib/app/router.dart:40:12 • prefer_const_constructors

3 issues found. (ran in 4.2s)
"""
GO_RED = head("go-test", pack="go127") + "\n".join([
    '{"Action":"start","Package":"example.com/dl/internal/cfg"}',
    '{"Action":"run","Package":"example.com/dl/internal/cfg","Test":"TestLoad"}',
    '{"Action":"output","Package":"example.com/dl/internal/cfg","Test":"TestLoad","Output":"=== RUN   TestLoad\\n"}',
    '{"Action":"output","Package":"example.com/dl/internal/cfg","Test":"TestLoad","Output":"    cfg_test.go:21: want 3, got 2\\n"}',
    '{"Action":"output","Package":"example.com/dl/internal/cfg","Test":"TestLoad","Output":"--- FAIL: TestLoad (0.00s)\\n"}',
    '{"Action":"fail","Package":"example.com/dl/internal/cfg","Test":"TestLoad","Elapsed":0}',
    '{"Action":"run","Package":"example.com/dl/internal/cfg","Test":"TestSave"}',
    '{"Action":"pass","Package":"example.com/dl/internal/cfg","Test":"TestSave","Elapsed":0}',
    '{"Action":"fail","Package":"example.com/dl/internal/cfg","Elapsed":0.01}',
    "# example.com/dl/internal/net",
    "internal/net/dial.go:14:2: undefined: dialer",
    '{"Action":"start","Package":"example.com/dl/internal/net"}',
    '{"Action":"output","Package":"example.com/dl/internal/net","Output":"FAIL\\texample.com/dl/internal/net [build failed]\\n"}',
    '{"Action":"fail","Package":"example.com/dl/internal/net","Elapsed":0}']) + "\n"


def test_every_parser_has_the_one_interface_and_every_packs_parser_exists():
    for name, module in parsers.REGISTRY.items():
        assert module.NAME == name
        for attr in ("KEEP_LINE", "summary", "failing", "load_site", "not_collected", "missing", "line", "excerpt"):
            assert hasattr(module, attr), (name, attr)
        counts = module.summary("")
        assert set(counts) >= {"passed", "failed", "skipped", "files_total", "files_failed", "reported"}, name
        assert module.failing("")[0] == [] and module.load_site("") == [] and isinstance(module.line(counts), str)
    for name, pack in packspec.installed().items():
        assert packspec.lint(pack, parsers=set(parsers.names())) == [], name


def test_the_header_names_the_pack_the_suite_and_the_parser():
    assert parsers.header(FLUTTER_GREEN) == {"pack": "flutter344", "md5": "1a2b3c4d", "suite": "unit", "parser": "flutter-test", "tree": "9373e28"}
    assert parsers.header("tested: canonical tree\n" + FLUTTER_GREEN)["parser"] == "flutter-test", "sk-run's own lines may come first"
    assert parsers.header("Tests  3 passed") is None and parsers.of(head("nope") + "x") is None


def test_flutter_test_counts_names_the_failed_test_and_the_file_that_did_not_compile():
    assert result.shape(FLUTTER_GREEN, 0)["counts"] == {"passed": 2, "failed": 0, "skipped": 0, "files_total": 1, "files_failed": 0, "reported": True}
    shaped = result.shape(FLUTTER_RED, 1)
    assert shaped["ok"] is False and shaped["parser"] == "flutter-test"
    assert shaped["counts"]["passed"] == 1 and shaped["counts"]["failed"] == 2 and shaped["counts"]["files_failed"] == 1
    assert shaped["line"] == "Tests: 1 passed, 2 failed, 0 skipped · 1 test file(s) failed to load"
    assert result.failing_ids(FLUTTER_RED) == {"test/core_test.dart: rejects a bad token": 1}
    found, complete = parsers.get("flutter-test").failing(FLUTTER_RED)
    assert complete and found[0]["file"] == "test/core_test.dart" and found[0]["line"] == 31 and "Expected: <401>" in found[0]["message"]
    site = result.load_site(FLUTTER_RED)
    assert site["file"] == "lib/core/api/api_client.dart" and site["line"] == 12 and "Undefined name 'dio'" in site["message"]
    assert result.load_error(FLUTTER_RED).startswith("lib/core/api/api_client.dart:12 ")
    assert "[E]" in shaped["excerpt"] and "Failed to load" in shaped["excerpt"]
    assert result.interpret({"output": FLUTTER_RED, "exit_code": 1})["state"] == result.RED
    assert result.load_storm(FLUTTER_RED) is False


def test_flutter_test_nothing_selected_and_no_test_directory_are_not_red_tests():
    none = head("flutter-test") + "No tests ran.\n"
    assert result.not_collected(none) == "No tests ran." and result.crashed(none, 1)
    gone = head("flutter-test") + 'Test directory "test" not found.\n'
    assert "not found" in result.not_collected(gone) and parsers.get("flutter-test").missing(gone)


def test_dart_analyze_lists_issues_errors_first_and_a_clean_run_is_reported():
    shaped = result.shape(ANALYZE_RED, 1)
    assert shaped["counts"]["failed"] == 3 and shaped["counts"]["errors"] == 1 and shaped["counts"]["reported"]
    assert shaped["line"] == "Analyze: 3 issue(s), 1 error(s), 1 warning(s)"
    assert shaped["excerpt"].splitlines()[0].startswith("error • Undefined name 'dio'")
    assert result.failing_ids(ANALYZE_RED) == {"lib/core/api/api_client.dart:12 undefined_identifier": 1, "lib/main.dart:3 unused_import": 1,
                                               "lib/app/router.dart:40 prefer_const_constructors": 1}
    clean = head("dart-analyze", "analyze") + "Analyzing app...\nNo issues found! (ran in 3.1s)\n"
    assert result.shape(clean, 0)["counts"]["reported"] and result.shape(clean, 0)["line"] == "Analyze: no issues"


def test_dart_format_counts_the_files_that_would_change():
    text = head("dart-format", "lint") + "Changed lib/main.dart\nFormatted 14 files (1 changed) in 0.21 seconds.\n"
    shaped = result.shape(text, 1)
    assert shaped["counts"]["failed"] == 1 and shaped["counts"]["files_total"] == 14 and shaped["line"] == "Format: 1 of 14 file(s) would change"


def test_go_test_reads_events_and_a_package_that_did_not_build_is_a_load_site_not_a_red_test():
    shaped = result.shape(GO_RED, 1)
    assert shaped["counts"]["passed"] == 1 and shaped["counts"]["failed"] == 1 and shaped["counts"]["files_failed"] == 1
    assert result.failing_ids(GO_RED) == {"example.com/dl/internal/cfg TestLoad": 1}
    item = parsers.get("go-test").failing(GO_RED)[0][0]
    assert (item["file"], item["line"], item["message"]) == ("cfg_test.go", 21, "want 3, got 2")
    site = result.load_site(GO_RED)
    assert site["file"] == "internal/net/dial.go" and site["line"] == 14 and site["message"] == "undefined: dialer"
    no_tests = head("go-test", pack="go127") + "rig: no test files\n"
    assert result.not_collected(no_tests) == "rig: no test files" and result.crashed(no_tests, 5)


def test_go_vet_and_build_count_diagnostics_and_a_silent_success_is_reported():
    vet = head("go-vet", "analyze", "go127") + "# example.com/dl/internal/cfg\ninternal/cfg/cfg.go:9:2: fmt.Sprintf format %d has arg x of wrong type string\n"
    assert result.shape(vet, 1)["counts"]["failed"] == 1 and result.failing_ids(vet) == {
        "internal/cfg/cfg.go:9 fmt.Sprintf format %d has arg x of wrong type string": 1}
    assert result.shape(head("go-vet", "analyze", "go127"), 0)["counts"]["reported"] and not result.crashed(head("go-vet", "analyze", "go127"), 0)
    build = head("build", "build") + "lib/main.dart:3:8: Error: Not found: 'package:x/y.dart'\nError: Compilation failed.\n"
    shaped = result.shape(build, 1)
    assert shaped["counts"]["failed"] == 1 and "Compilation failed" in shaped["excerpt"] and shaped["line"] == "Build: 1 error(s)"


def test_a_run_without_a_header_keeps_the_old_chain():
    vitest = " Test Files  1 failed | 2 passed (3)\n      Tests  1 failed | 9 passed (10)\n FAIL  src/a.spec.ts > adds\n"
    shaped = result.shape(vitest, 1)
    assert "parser" not in shaped and shaped["counts"]["failed"] == 1 and shaped["counts"]["passed"] == 9


def test_a_parser_reads_the_raw_log_when_serverkit_saved_one(tmp_path):
    raw = tmp_path / "00042.txt"
    raw.write_text(FLUTTER_RED)
    trimmed = head("flutter-test") + "... 40 lines omitted ...\n00:02 +1 -2: Some tests failed.\n"
    shaped = result.shape(trimmed, 1, raw_log_path=str(raw))
    assert shaped["counts"]["files_failed"] == 1 and shaped["failures"][0]["name"] == "test/core_test.dart: rejects a bad token"


def test_obs_trim_keeps_every_line_a_parser_reads_from_patterns_held_equal_to_the_registry():
    assert obs_trim.PARSER_KEEP == parsers.keep_patterns()
    lines = ["noise %d" % i for i in range(400)]
    for line in ("00:01 +1 -1: test/core_test.dart: rejects a bad token [E]", "  error • Undefined name 'dio' • lib/a.dart:1:2 • x",
                 '{"Action":"fail","Package":"p","Test":"TestX"}', "internal/net/dial.go:14:2: undefined: dialer"):
        lines.insert(200, line)
    capped, _full = obs_trim.cap("\n".join(lines), max_chars=4000)
    for line in ("[E]", "error • Undefined", '"Action":"fail"', "dial.go:14:2"):
        assert line in capped, line
