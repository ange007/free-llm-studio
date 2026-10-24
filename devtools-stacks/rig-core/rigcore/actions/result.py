"""`rigcore.actions.result` - the one reader of what a ServerKit run answered, and of the test output inside it.

docs/plans/PLAN-actions-layer.md, step 1. Before this module five places read the same answer
(`onbase.run_steps`, `gate.check.check_gate_run`, `gate.tests.gate_run` / `component_gate_run` /
`component_gate_fallback`: DENIED, error, no exit code, non-zero exit), four more picked the failing lines
out of it and six more read its summary. Now:

- `interpret(got)` turns one `sk_call` answer into `{state, exit, line, excerpt, counts, said}`;
- `shape(said, exit_code)` turns a run's text into the result schema
  `{ok, exit, counts, failures: [{name, file, line, message}], first_error, raw_log_path, truncated}` plus `line`
  (the summary a person reads) and `excerpt`;
- `excerpt(said)` is the one picker of failing lines.

The verdict is the EXIT CODE and nothing here turns red into green: a parser adds evidence, or the answer is
`unmeasured` ("0 tests", no report, no exit code, refused, errored). Host-safe: depends on nothing of bridge.py's, no network.

A run that names its parser (the `---SUITE ... parser=<name>---` header every toolchain pack's suite prints) is read by THAT parser
(`rigcore.actions.parsers`): `shape`, `failing_ids`, `load_site`, `load_error`, `not_collected` and `load_storm` dispatch on it. A run
without a header keeps the chain below (node and php until they move onto packs, design 2026-10-25 s6/s7).
"""
import os
import re

import rigcore.actions.parsers as _parsers
import rigcore.common.i18n as _i18n
import rigcore.common.text as _text

GREEN, RED, UNMEASURED, UNREACHABLE = "green", "red", "unmeasured", "unreachable"
DENIED = "DENIED:"                     # what sk-run prints, as a line of its own, when it refuses before running

_FAIL_MARKS = ("FAIL", "FAILED", "ERROR", "×", "✕", "⨯")
_FAILED_FILE = re.compile(r"^FAIL\s+(\S+)")      # vitest/jest: a whole test file that failed to load or run
_COUNT = re.compile(r"\b(\d+) (passed|failed|skipped)\b")
_PW_COUNT = re.compile(r"^(\d+) (passed|failed|skipped)(?: \([\d.]+\s?\w+\))?$")
_PY_COUNT = re.compile(r"^=*\s*\d+ \w+(?:, \d+ \w+)* in [\d.]+s\b")      # pytest's last line: `=== 1 failed, 2 passed in 0.2s ===`
# A test runner's own summary: vitest/jest (`Tests  1 failed | 2 passed`, `Tests: 1 failed`), phpunit (`Tests: 3,
# Assertions: 4`, `OK (3 tests, 4 assertions)`, `FAILURES!`), pytest (`1 failed, 2 passed`). A count of zero tests, and
# `No test files found`, are not a report: a runner that collected nothing proved nothing.
_TESTS_COUNT = re.compile(r"(?im)^[\s=]*(Tests?\b.*\b[1-9]\d*\s+(passed|failed|skipped|todo)|Tests:\s*[1-9]|OK \([1-9]\d* tests?"
                          r"|[1-9]\d* (passed|failed)\b|FAILURES!)")
_TESTS_NONE = re.compile(r"(?i)no test files found|no tests (found|executed)")
# What every runner says when the name it was given selected NOTHING: vitest `No test files found, exiting with code 1`, jest `No tests found,
# exiting with code 1`, phpunit `No tests executed!`, pytest `no tests ran in 0.01s` / `collected 0 items`.
_NOT_COLLECTED = re.compile(r"(?im)^[\s=]*(no test files found\b.*|no tests found\b.*|no tests executed\b.*|no tests ran\b.*|collected 0 items\b.*)$")
_APP_MARKS = ("Tests:", "OK (", "FAILURES", "ERRORS")
_RED_WORDS = ("failed", "failures", "failure", "errors", "error")
FAILURES_CAP = 50                      # `shape()` lists at most this many failing lines
_DURATION = re.compile(r"\s+\d+(?:\.\d+)?\s*m?s$")   # `× name 12ms`, `⨯ name 0.05s`: differs run to run


def denied_lines(said):
    """The lines of `said` that are sk-run's own refusal."""
    return [ln.strip() for ln in str(said or "").splitlines() if ln.strip().startswith(DENIED)]


def denied(said):
    """True when sk-run refused the command (it declines before it runs: there is no exit code to read)."""
    return bool(denied_lines(said))


def _is_fail_line(flat):
    return flat.startswith(_FAIL_MARKS) or " ⨯ " in flat or "error TS" in flat


_LOAD_ERRORS_KEPT = 3                  # distinct "why the file did not load" lines one excerpt keeps
_RULE_LINE = re.compile(r"^[\s⎯─━=*_\-]*(?:\[\d+/\d+\])?[\s⎯─━=*_\-]*$")      # vitest's `⎯⎯⎯[1/66]⎯` separator, a ruler
_SUMMARY_HEADS = ("Test Files", "Tests", "Test Suites", "Snapshots", "Duration", "Start at", "Time:")


def _file_level_fail(flat):
    """True for a runner's line that a whole test FILE failed (vitest `FAIL  a.spec.ts [ a.spec.ts ]`, jest `FAIL a.test.js`), not one test of it
    (`FAIL  a.spec.ts > suite > test`)."""
    return bool(_FAILED_FILE.match(" ".join(flat.split()))) and " > " not in flat


def excerpt(said, limit=12):
    """The failing lines of a run (a runner's FAIL/ERROR/×/✕/⨯ lines, a failed `Tests:` line, a tsc error), at most
    `limit`, each cut at 200 characters and listed once; the last 800 characters when none is recognisable.

    A test file that failed to LOAD is printed as `FAIL <file> [ <file> ]` and the reason is the next line (`Error: Failed to resolve import ...`,
    `Error: Cannot find module ...`, `EACCES ...`; vitest prints one reason under a group of files that died of the same error). Only the FAIL
    lines used to be kept: a record of 66 files that did not load said nothing of why (room 46942525, 2026-10-24). The first reason of each such
    group (up to `_LOAD_ERRORS_KEPT` distinct ones) is kept right after the group's first FAIL line, and always fits in `limit`."""
    picked, reasons, block = [], [], None       # `block`: the index in `picked` of the first FAIL line of a group still waiting for its reason
    for raw in str(said or "").splitlines():
        flat = raw.strip()
        if block is not None and flat.startswith(_SUMMARY_HEADS):
            block = None                                          # the runner's summary came first: that group printed no reason
        elif block is not None and flat and not _is_fail_line(flat) and not _RULE_LINE.match(flat) and not flat.startswith(("●", "❯")):
            reason = flat[:200]
            if reason not in reasons and len(reasons) < _LOAD_ERRORS_KEPT:
                reasons.append(reason)
                picked.insert(block + 1, reason)
            block = None
            continue
        if _is_fail_line(flat) or (flat.startswith("Tests:") and ("failed" in flat or "error" in flat)):
            if _file_level_fail(flat):
                if block is None and flat[:200] not in picked:
                    block = len(picked)
            else:
                block = None
            if flat[:200] not in picked:
                picked.append(flat[:200])
    room = max(0, limit - len(reasons))
    kept = []
    for line in picked:
        if line in reasons:
            kept.append(line)
        elif room:
            kept.append(line)
            room -= 1
    return "\n".join(kept) or str(said or "")[-800:]


def _failed_files(said):
    seen = set()
    for raw in said.splitlines():
        found = _FAILED_FILE.match(" ".join(raw.split()))
        if found:
            seen.add(found.group(1))
    return len(seen)


def _with_failed_file_note(line, said):
    """`line`, plus "· N test file(s) failed to load" when the run printed `FAIL <path>` lines - so a summary never
    reads as all-green on a run whose exit code already called it red."""
    count = _failed_files(said)
    if not count:
        return line
    return "%s · %d test file%s failed to load" % (line, count, "" if count == 1 else "s")


def _package_line(said):
    """The summary a package's own runner printed (vitest, jest, mocha, node --test). "" = none."""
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
        return "Tests: %s" % " ; ".join(tests[:4])
    if mocha:
        return "Tests: %s" % ", ".join(mocha)
    if node:
        return "Tests: %s" % ", ".join(node)
    return ""


def _app_line(said):
    """The summary line of an application's suite (phpunit/artisan): from the first summary marker, else the tail."""
    for mark in _APP_MARKS:
        spot = said.find(mark)
        if spot >= 0:
            return " ".join(said[spot:spot + 200].split())
    return " ".join(said[-200:].split())


RAW_LOG_LIMIT = 8_000_000             # the most of a saved raw log a parser reads


def _by_parser(said, raw_log_path=""):
    """(parser module, the text it reads) for a run whose header names a parser, else (None, None). The parser reads the untouched raw
    log when serverkit saved one (obs_trim cuts the middle of a long run), else the text it was handed."""
    text = _text.strip_ansi(str(said or ""))
    parser = _parsers.of(text)
    if parser is None:
        return None, None
    if raw_log_path and os.path.isfile(raw_log_path):
        try:
            with open(raw_log_path, encoding="utf-8", errors="replace") as handle:
                text = _text.strip_ansi(handle.read(RAW_LOG_LIMIT))
        except OSError:
            pass
    return parser, text


def _shape_by_parser(parser, text, exit_code, raw_log_path):
    counts = dict(parser.summary(text))
    found, _complete = parser.failing(text)
    failures = [{"name": item["id"], "file": item["file"], "line": item["line"], "message": item["message"]} for item in found]
    failures += [{"name": "did not load: %s" % site["file"], "file": site["file"], "line": site["line"], "message": site["why"]}
                 for site in parser.load_site(text)]
    return {"ok": None if exit_code is None else int(exit_code) == 0, "exit": exit_code, "counts": counts,
            "failures": failures[:FAILURES_CAP], "first_error": failures[0]["name"] if failures else "",
            "raw_log_path": raw_log_path, "truncated": False, "line": parser.line(counts), "excerpt": parser.excerpt(text),
            "parser": parser.NAME}


def shape(said, exit_code=None, style="app", raw_log_path=""):
    """The result schema of a run's output: `{ok, exit, counts, failures, first_error, raw_log_path, truncated}`, plus
    `line` (the summary for a person), `excerpt` (what failed) and nothing else.

    `style` is "app" (phpunit-shaped marks; the tail when there are none) or "package" (a package's own runner;
    "" when it printed no summary). `ok` is the exit code's verdict - None without one - never the parser's.
    `counts` holds `reported` (the runner reported at least one test), `files_failed`, and `passed`/`failed`/`skipped`
    from the runner's `Tests` line when it has them. A run whose header names a parser is that parser's to read (plus `parser`)."""
    parser, text = _by_parser(said, raw_log_path)
    if parser is not None:
        return _shape_by_parser(parser, text, exit_code, raw_log_path)
    said = _text.strip_ansi(str(said or ""))
    flat_lines = [" ".join(raw.split()) for raw in said.splitlines()]
    counts = {"reported": bool(_TESTS_COUNT.search(said)) and not _TESTS_NONE.search(said),
              "files_failed": _failed_files(said)}
    for flat in flat_lines:
        if flat.startswith("Tests"):
            for number, word in _COUNT.findall(flat):
                counts[word] = int(number)
            break
    else:
        # Playwright prints no `Tests` line: its summary is one count per line (`  18 skipped`, `  62 passed (11.4m)`)
        for flat in flat_lines:
            found = _PW_COUNT.match(flat)
            if found:
                counts[found.group(2)] = int(found.group(1))
            elif _PY_COUNT.match(flat):
                for number, word in _COUNT.findall(flat):
                    counts[word] = int(number)
    failures = []
    for flat in flat_lines:
        if _is_fail_line(flat):
            found = _FAILED_FILE.match(flat)
            failures.append({"name": flat[:200], "file": found.group(1) if found else "", "line": 0, "message": ""})
    line = _package_line(said) if style == "package" else _app_line(said)
    if line:
        line = _with_failed_file_note(line, said)
    text = excerpt(said)
    return {"ok": None if exit_code is None else int(exit_code) == 0, "exit": exit_code, "counts": counts,
            "failures": failures[:FAILURES_CAP], "first_error": failures[0]["name"] if failures else "",
            "raw_log_path": raw_log_path, "truncated": len(said) > 800 and text == said[-800:],
            "line": line, "excerpt": text}


# A run that never got to a test: the interpreter or the runner died while LOADING the suite. PHP prints `Parse error: <msg> in
# <file> on line N` (or `Fatal error: Uncaught ... in <file>:N`); the file is absolute and its prefix differs per container (the
# canonical checkout, a room's tree), so it is cut back to the project-relative path before anything is compared or shown.
_LOAD_PHP = re.compile(r"(?:PHP )?(Parse error|Fatal error|Uncaught [\w\\]+)(?::\s*|\s+)(.+?) in (\S+?\.php)(?: on line |:)(\d+)")
_LOAD_JS = re.compile(r"(?m)^\s*(SyntaxError|ReferenceError|TypeError|Error): (.{3,200})$")
_PROJECT_ROOTS = ("app", "tests", "src", "lib", "libs", "packages", "resources", "routes", "database", "config", "bootstrap",
                  "components")


def _project_relative(path):
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p]
    for i, part in enumerate(parts):
        if part in _PROJECT_ROOTS and i < len(parts) - 1:
            if part == "app" and parts[i + 1] in _PROJECT_ROOTS:
                continue                  # the container's own `/app` mount (`/app/tests/...`, `/app/app/Models/...`), not the project's `app/`
            return "/".join(parts[i:])
    return "/".join(parts[-2:])


def _php_failure(text):
    found = _LOAD_PHP.search(text)
    if found:
        kind, message, path, line = found.groups()
        return "%s:%s %s: %s" % (_project_relative(path), line, kind, " ".join(message.split())[:140])
    return ""


def load_failure(said):
    """`file:line message` when a run died while loading its suite (a PHP parse or fatal error, a JS syntax error), else "". The
    text is the same for the same failure wherever it ran (project-relative path, one line), so two runs can be compared by it."""
    text = _text.strip_ansi(str(said or ""))
    found = _php_failure(text)
    if found:
        return found
    found = _LOAD_JS.search(text)
    if found:
        return "%s: %s" % (found.group(1), " ".join(found.group(2).split())[:160])
    return ""


# A red run whose test never loaded is not a failed assertion. Each runner's own words for "the suite did not load", in one place.
# Every pattern is anchored at the start of a line, so a quoted source line (`except ImportError:` in a `--tb=long` traceback) or a
# browser-console line (`Failed to load resource: ... 404`) is not one: vitest/jest (`Failed to load`, `Cannot find module`, `Failed
# to resolve import`, `Transform failed`, a TS error), phpunit (`Cannot open file`, `Class "X" not found` with either quote), pytest
# (`ERROR collecting`, `N errors during collection`, `E   ModuleNotFoundError`).
_LINE_ERR = r"(?:Error:\s*)?"
_LOAD_COLLECT = r"[\s_=]*ERROR collecting\b.*|[\s!=]*(?:Interrupted: )?\d+ errors? during collection.*|\s*Cannot open file\b.*"
_LOAD_WORDS = re.compile(r"(?m)^(?:" + _LOAD_COLLECT
                         + r"|\s*" + _LINE_ERR + r"(?:Failed to load(?! resource)\b.*|Cannot find (?:module|package)\b.*"
                         r"|Failed to resolve (?:import|entry)\b.*|Transform failed\b.*)"
                         r"|\S[^\n]*?\berror TS\d+:.*"
                         r"|\s*(?:(?:PHP )?Fatal error:\s*|Uncaught )?" + _LINE_ERR + r"Class [\"'][^\"'\n]+[\"'] not found.*"
                         r"|E\s+(?:ModuleNotFoundError|ImportError):.*|ImportError while importing\b.*)")
# With a failed test reported the run loaded: only a collection failure of its own still says a test file did not.
_LOAD_COLLECT_ONLY = re.compile(r"(?m)^(?:" + _LOAD_COLLECT + ")")


def load_error(said):
    """Why the run's test did not LOAD, else "". Recognised by the runner's own words and by its own counters: vitest/jest print
    `FAIL <file>` for a file that died, but a failed assertion also counts one failed TEST (`Tests  1 failed`), so a failed file
    with no failed test is a file that never loaded. A run that REPORTS a failed test has loaded - Playwright's `Error: expect(...)`
    and vitest's `TypeError: x is not a function` are failed assertions of a test that is red on purpose - so it gives "" unless the
    runner also says a file failed to collect. The bare JS error line is read only from a run that reported no test at all."""
    parser, named = _by_parser(said)
    if parser is not None:
        site = next(iter(parser.load_site(named)), None)
        return ("%s:%d %s" % (site["file"], site["line"], site["why"]))[:160] if site else ""
    text = _text.strip_ansi(str(said or ""))
    counts = shape(text)["counts"]
    if counts.get("failed"):
        found = _LOAD_COLLECT_ONLY.search(text)
        return " ".join(found.group(0).split())[:160] if found else ""
    found = _LOAD_WORDS.search(text)
    if found:
        return " ".join(found.group(0).split())[:160]
    if counts["files_failed"]:
        return "%d test file%s failed to run and no test failed" % (counts["files_failed"], "" if counts["files_failed"] == 1 else "s")
    return _php_failure(text) or ("" if counts["reported"] else load_failure(text))


# The runner's own count of test FILES: vitest `Test Files  66 failed | 17 passed (83)`, jest `Test Suites: 66 failed, 17 passed, 83 total`.
_FILES_TOTAL = re.compile(r"(?im)^\s*Test (?:Files|Suites):?\s.*?(?:\((\d+)\)|(\d+) total)\s*$")


def load_storm(said):
    """True when a red run is MOSTLY test files that did not load: no test failed, and more than half of the files the runner counted died
    before their first test (`FAIL <file>` lines against its `Test Files ... (N)` total). Such a run says nothing about the code under test -
    the same tree loaded every file and passed under proj-test an hour later (room 46942525, vue-block-builder, 2026-10-24: 66 of 83 files,
    285 tests passed, none failed) - so the gate measures it once more before the room is told it is red (`gate.tests`). A run with a failing
    test, or without the runner's file count, is never one."""
    if _by_parser(said)[0] is not None:
        return False                                  # a pack's suite: its parser says what did not load (load_site), never a storm
    text = _text.strip_ansi(str(said or ""))
    counts = shape(text)["counts"]
    if counts.get("failed") or not counts["files_failed"]:
        return False
    found = _FILES_TOTAL.search(text)
    total = int(found.group(1) or found.group(2)) if found else 0
    return bool(total) and counts["files_failed"] * 2 > total


_SITE_PYTEST = re.compile(r"(?m)^[\s_=]*ERROR collecting (\S+)")
_SITE_PYLINE = re.compile(r"(?m)^(\S+\.py):(\d+): ")
_SITE_JSLINE = re.compile(r"(?m)^\s*(?:at |❯ )?([^\s(:]+\.(?:[mc]?[jt]sx?|vue)):(\d+)(?::\d+)?\b")
_SYNTAX_WORDS = re.compile(r"(?i)\bsyntax ?error\b|\bparse ?error\b|\bunexpected (?:token|identifier|end of file|T_)")


def _site_path(path):
    path = str(path or "").strip().strip("'\"")
    if path.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:[\\/]", path):
        return _project_relative(path)
    return path.replace("\\", "/").lstrip("./") if path.startswith("./") else path.replace("\\", "/")


def load_site(said):
    """WHERE a run died while LOADING a file, as `{file, line, kind, syntax, message}`, else None. `file` is project-relative, `line` 0 when the
    runner printed none, `kind` is `parse` (a syntax error: the file itself is broken), `import` (a module or class it needs is missing) or
    `collect` (the runner's own `ERROR collecting`), `syntax` True for `parse`. Reads PHP (parse/fatal error `in <file>:<line>`), pytest
    (`ERROR collecting <file>`), vitest/jest (`FAIL <file>` for a file that never loaded, a `file:line` next to the error). A run that
    loaded and failed an assertion is None: this is about the suite not loading, never about a failing test."""
    parser, named = _by_parser(said)
    if parser is not None:
        site = next(iter(parser.load_site(named)), None)
        if not site:
            return None
        parse = bool(_SYNTAX_WORDS.search(site["why"]) or re.search(r"(?i)\bexpected\b|\bunexpected\b", site["why"]))
        return {"file": site["file"], "line": site["line"], "kind": "parse" if parse else "import", "syntax": parse, "message": site["why"][:160]}
    text = _text.strip_ansi(str(said or ""))
    found = _LOAD_PHP.search(text)
    if found:
        kind, message, path, line = found.groups()
        message = " ".join(message.split())[:140]
        parse = bool(_SYNTAX_WORDS.search(kind) or _SYNTAX_WORDS.search(message))
        return {"file": _site_path(path), "line": int(line), "kind": "parse" if parse else "import", "syntax": parse, "message": "%s: %s" % (kind, message)}
    found = _SITE_PYTEST.search(text)
    if found:
        why = load_error(text)
        tail = text[found.end():]
        parse = bool(_SYNTAX_WORDS.search(tail[:3000]))
        line = _SITE_PYLINE.search(tail)
        return {"file": _site_path(found.group(1)), "line": int(line.group(2)) if line and line.group(1) == found.group(1) else 0,
                "kind": "parse" if parse else "collect", "syntax": parse, "message": why or "ERROR collecting"}
    why = load_error(text)
    if why.endswith("failed to run and no test failed"):
        why = ""                                   # the runner's counters alone say a file died, not why: no site to name
    if not why and not load_failure(text):
        return None
    failed = re.search(r"(?m)^\s*FAIL\s+(\S+)", text)
    if not failed and not _LOAD_JS.search(text):
        return None
    where = _SITE_JSLINE.search(text)
    path = where.group(1) if where else (failed.group(1) if failed else "")
    if not path:
        return None
    parse = bool(_SYNTAX_WORDS.search(text))
    return {"file": _site_path(path), "line": int(where.group(2)) if where else 0, "kind": "parse" if parse else "import", "syntax": parse,
            "message": (load_error(text) or load_failure(text))[:160]}


def not_collected(said):
    """The runner's own sentence when the run selected no test at all (`No test files found`, `No tests executed`, `no tests ran`), else "".
    Only a run that reported no test says it: the file named was never collected - a task-side fault (the path or the runner's include
    rule), not a red test."""
    parser, named = _by_parser(said)
    if parser is not None:
        return parser.not_collected(named) or parser.missing(named)
    text = _text.strip_ansi(str(said or ""))
    if shape(text)["counts"]["reported"]:
        return ""
    found = _NOT_COLLECTED.search(text)
    return " ".join(found.group(0).split())[:160] if found else ""


def crashed(said, exit_code):
    """True when a run that exited non-zero never reported a single test: it did not fail tests, it did not run them."""
    return exit_code is not None and int(exit_code) != 0 and not shape(said, exit_code)["counts"]["reported"]


def failure_identity(name):
    """One failing line of `shape()` as an identity: the runner's mark and a trailing duration dropped, the rest as
    printed - `file > test` for a failing test, the file alone for a file that failed to load (or a file header)."""
    rest = str(name or "").strip()
    for mark in sorted(_FAIL_MARKS, key=len, reverse=True):
        if rest.startswith(mark):
            rest = rest[len(mark):]
            break
    return _DURATION.sub("", rest.strip()).strip() or str(name or "").strip()


def failing_ids(said):
    """{identity: how many times the run printed it} for a red run, or None when the report cannot account for the
    run: no test report, no failing line at all, the `shape()` cap reached (more may be hidden), or fewer failing
    lines than the runner's own `failed` count. An unreadable report is None, never a smaller set. A run whose header names a parser:
    that parser's failing ids, None when it says they are incomplete."""
    parser, named = _by_parser(said)
    if parser is not None:
        found, complete = parser.failing(named)
        if not parser.summary(named)["reported"] or not found or not complete:
            return None
        ids = {}
        for item in found:
            ids[item["id"]] = ids.get(item["id"], 0) + 1
        return ids
    shaped = shape(said)
    names = [f["name"] for f in shaped["failures"]]
    if not shaped["counts"]["reported"] or not names or len(names) >= FAILURES_CAP:
        return None
    ids = {}
    for name in names:
        key = failure_identity(name)
        ids[key] = ids.get(key, 0) + 1
    if sum(ids.values()) < int(shaped["counts"].get("failed") or 0):
        return None
    return ids


def interpret(got, label="", tool="", unreachable=""):
    """One `sk_call` answer as `{state, exit, line, excerpt, counts, said, why}` (`why`: "" when it ran, else
    `unreachable`, `denied`, `error` or `no_exit`).

    `state`: `green` (exit 0), `red` (a non-zero exit; `line` names `label` and the code; `excerpt` says what failed, for any run that gave an exit code),
    `unmeasured` (refused, errored, or no exit code - `line` says which) or `unreachable` (no answer at all:
    infrastructure, not a verdict; `line` is `unreachable` or "serverkit did not answer on <tool>"). `said` is the output
    without colour codes."""
    out = {"state": UNREACHABLE, "exit": None, "line": unreachable or _i18n.t("actions.result.unreachable", tool=tool),
           "excerpt": "", "counts": {}, "said": "", "why": "unreachable"}
    if not isinstance(got, dict):
        return out
    said = _text.strip_ansi(str(got.get("output") or ""))
    out["said"] = said
    refusal = denied_lines(said)
    if refusal:
        return dict(out, state=UNMEASURED, why="denied",
                    line=_i18n.t("actions.result.denied", reason=refusal[0][len(DENIED):].strip()[:160]))
    if got.get("error"):
        return dict(out, state=UNMEASURED, why="error", line=_i18n.t("actions.result.not_started", error=str(got.get("error"))[:160]))
    code = got.get("exit_code")
    if code is None:
        return dict(out, state=UNMEASURED, why="no_exit",
                    line=_i18n.t("actions.result.no_exit_labelled", label=label[:80]) if label
                    else _i18n.t("actions.result.no_exit"))
    shaped = shape(said, code)
    out.update(exit=int(code), counts=shaped["counts"], excerpt=shaped["excerpt"], why="")
    if int(code) != 0:
        return dict(out, state=RED, line=_i18n.t("actions.result.red_code", label=label[:100], code=code))
    return dict(out, state=GREEN, line="")


def red_in_line(line):
    """Whether a run's one summary line says it failed - by whole words only: `is_error` (a field of the JSON around
    the line) is not an error and `0 failed` is not a failure. Used only where there is no exit code to read."""
    head = _text.summary_head(line).lower()
    if not head:
        return False
    words = re.findall(r"[a-z_]+|\d+", head)
    for i, word in enumerate(words):
        if word in _RED_WORDS and not (i and words[i - 1].isdigit() and int(words[i - 1]) == 0):
            return True
    return "no tests executed" in head


__all__ = ['DENIED', 'FAILURES_CAP', 'GREEN', 'RED', 'UNMEASURED', 'UNREACHABLE', 'denied', 'denied_lines', 'excerpt',
           'failing_ids', 'failure_identity', 'interpret', 'load_failure', 'load_error', 'load_site', 'load_storm',
           'not_collected', 'crashed', 'red_in_line', 'shape']
