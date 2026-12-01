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

Every run is read by ONE parser of the registry (`rigcore.actions.parsers`, toolchain packs design 2026-10-25 section 8): the one its
`---SUITE ... parser=<name>---` header names (every toolchain pack's suite, and since s6/s7 every run of the node and php runners), else the
test-runner reader (`parsers.testrunner`: the chain this module held until then, moved there unchanged - vitest, jest, Playwright, phpunit and
pytest in one blended pass; the registry's `vitest`, `jest`, `playwright` and `phpunit` ARE that reader, their `READER`). The corpus replay
of /var/lib/rig/sk-raw held the move to identical states, counts and failing ids (tests/test_parser_corpus_2026_10_25.py).
"""
import os
import re

import rigcore.actions.parsers as _parsers
import rigcore.common.i18n as _i18n
import rigcore.common.text as _text

GREEN, RED, UNMEASURED, UNREACHABLE = "green", "red", "unmeasured", "unreachable"
DENIED = "DENIED:"                     # what sk-run prints, as a line of its own, when it refuses before running
_RED_WORDS = ("failed", "failures", "failure", "errors", "error")
_COMMAND_MISSING = re.compile(r"(?m)^(?:/bin/)?(?:ba)?sh: (?:\d+: )?[\w./-]+: (?:command )?not found\s*$")
_TESTRUNNER = _parsers.TESTRUNNER
FAILURES_CAP = _TESTRUNNER.FAILURES_CAP
excerpt = _TESTRUNNER.excerpt                   # the one picker of failing lines of a runner's text (vitest, jest, Playwright, phpunit)
failure_identity = _TESTRUNNER.failure_identity
load_failure = _TESTRUNNER.load_failure
_is_fail_line, _LOAD_ERRORS_KEPT = _TESTRUNNER._is_fail_line, _TESTRUNNER._LOAD_ERRORS_KEPT     # noqa: SLF001 - read by test_actions_result as they were


def denied_lines(said):
    """The lines of `said` that are sk-run's own refusal."""
    return [ln.strip() for ln in str(said or "").splitlines() if ln.strip().startswith(DENIED)]


def denied(said):
    """True when sk-run refused the command (it declines before it runs: there is no exit code to read)."""
    return bool(denied_lines(said))


RAW_LOG_LIMIT = 8_000_000             # the most of a saved raw log a parser reads


def _by_parser(said, raw_log_path=""):
    """(parser module, the text it reads) for a run whose header names a parser with a reader of its own, else (None, None): the
    test-runner reader reads it. The parser reads the untouched raw log when serverkit saved one (obs_trim cuts the middle of a long run),
    else the text it was handed."""
    text = _text.strip_ansi(str(said or ""))
    parser = _parsers.of(text)
    if parser is None or getattr(parser, "READER", None) is _TESTRUNNER:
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
    return _TESTRUNNER.shape(said, exit_code, style, raw_log_path)


def load_error(said):
    """Why the run's test did not LOAD, else "" (the parser's first site that did not load; the test-runner reader's own rule)."""
    parser, named = _by_parser(said)
    if parser is not None:
        site = next(iter(parser.load_site(named)), None)
        return ("%s:%d %s" % (site["file"], site["line"], site["why"]))[:160] if site else ""
    return _TESTRUNNER.load_error(said)


def load_storm(said):
    """True when a red run is MOSTLY test files that did not load (`parsers.testrunner.load_storm`): the gate measures it once more. A
    pack's suite read by a parser of its own never is one: its parser says what did not load (load_site)."""
    if _by_parser(said)[0] is not None:
        return False
    return _TESTRUNNER.load_storm(said)


def load_site(said):
    """WHERE a run died while LOADING a file, as `{file, line, kind, syntax, message}`, else None (`kind` parse, import or collect)."""
    parser, named = _by_parser(said)
    if parser is not None:
        site = next(iter(parser.load_site(named)), None)
        if not site:
            return None
        parse = bool(_TESTRUNNER.SYNTAX_WORDS.search(site["why"]) or re.search(r"(?i)\bexpected\b|\bunexpected\b", site["why"]))
        return {"file": site["file"], "line": site["line"], "kind": "parse" if parse else "import", "syntax": parse, "message": site["why"][:160]}
    return _TESTRUNNER.load_site(said)


def not_collected(said):
    """The runner's own sentence when the run selected no test at all (`No test files found`, `No tests executed`, `no tests ran`), else "":
    the file named was never collected - a task-side fault, not a red test."""
    parser, named = _by_parser(said)
    if parser is not None:
        return parser.not_collected(named) or parser.missing(named)
    return _TESTRUNNER.not_collected(said)


def crashed(said, exit_code):
    """True when a run that exited non-zero never reported a single test: it did not fail tests, it did not run them."""
    return exit_code is not None and int(exit_code) != 0 and not shape(said, exit_code)["counts"]["reported"]


def failing_ids(said):
    """{identity: how many times the run printed it} for a red run, or None when the report cannot account for the run (no test report, no
    failing line, the cap reached, fewer ids than the runner's own `failed`): an unreadable report is None, never a smaller set."""
    parser, named = _by_parser(said)
    if parser is not None:
        found, complete = parser.failing(named)
        if not parser.summary(named)["reported"] or not found or not complete:
            return None
        ids = {}
        for item in found:
            ids[item["id"]] = ids.get(item["id"], 0) + 1
        return ids
    return _TESTRUNNER.failing_ids(said)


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
    missing = _COMMAND_MISSING.search(said)
    if int(code) != 0 and not out["counts"]["reported"] and missing:
        return dict(out, state=UNMEASURED, why="runner_missing",
                    line=_i18n.t("actions.result.not_started", error=missing[0].strip()[:160]))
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
