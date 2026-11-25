"""The one trimmer for a long tool/test observation: keep what a fix needs, save the raw log, name its path.

Two callers, one function, no copy:
  * `obs-cap.py`, piped onto a room's own terminal command (rooms' `terminal` tool);
  * `serverkit-mcp/server.py`, on the result of `run_tests` / `run_phpunit` / `run_npm_script` / ... before it
    is handed back to a room (that server mounts this file read-only as /app/obs_trim.py).
Standard library only, so both can load it.

What is kept, whatever the output looks like (the rest is replaced by "... N lines omitted ..."):
  * the exit code, when the caller knows it (always, once something was cut);
  * a head, a tail, every failure-shaped line with a little context (so every failing test NAME and the FIRST
    error line survive), and every summary line ("Tests: 297 failed, 8 passed");
  * a pointer to the untouched raw log on disk.
Output at or under the limit is returned untouched. Repeated identical warning lines are collapsed to one with a
count, so spam cannot outcompete a failure line for space just by repeating itself (measured: a 30,000-char
PHPUnit run of pure `WARN Metadata found in doc-comment ...` spam hid `Tests: 297 failed, 8 passed` at its end).
"""
import os
import re

MAX_CHARS = int(os.environ.get("RIG_OBS_CAP_CHARS", "4000"))
KEEP_RAW = int(os.environ.get("RIG_OBS_KEEP_LOGS", "300"))             # saved full logs kept per directory
HEAD_LINES = int(os.environ.get("RIG_OBS_CAP_HEAD_LINES", "40"))
TAIL_LINES = int(os.environ.get("RIG_OBS_CAP_TAIL_LINES", "60"))
FAILURE_CONTEXT_LINES = 2

# What a fix needs, not what happened to be near the truncation point: a hard failure marker, a raised
# exception, an assertion mismatch (either order - vitest says "expected ... received", PHPUnit/pytest
# say "Failed asserting ... expected"), a TypeScript diagnostic, a numbered PHPUnit failure header
# (`1) Tests\Feature\FooTest::test_bar`), a jest/vitest `●` test title, or a `path/to/file.ext:line`
# reference, which is where a stack frame or a compiler error points at the one line that matters.
FAILURE_RE = re.compile(
    r"\bFAIL\b|\bFailed\b|\bError\b|\bTraceback\b|\bAssertionError\b"
    # The usual glyphs; U+2A2F is what Pest/PHPUnit actually prints for a failing test on this rig
    # (measured, tests/fixtures/phpunit-479478ed-event-00229.txt).
    r"|✗|✕|×|⨯"
    r"|error\s+TS\d+"
    r"|\bexpected\b.{0,120}\breceived\b|\breceived\b.{0,120}\bexpected\b"
    r"|^\s*\d+\)\s+\S+::\S+"
    r"|^\s*●\s+\S"
    r"|[\w./-]+\.(?:php|ts|tsx|js|jsx|mjs|cjs|vue|py):\d+",
    re.IGNORECASE,
)
# The line a room actually needs to decide "did this pass".
SUMMARY_RE = re.compile(
    r"^\s*(Test Files|Tests?:|Assertions:|Failures:|Errors:|OK\s*\(\d|FAILURES!)"
    r"|\b\d+\s+(?:passed|failed|skipped|errors?)\b",
    re.IGNORECASE,
)
# The lines the rig's result parsers read, by parser (toolchain packs design 2026-10-25): a pack's suite names its parser in its first line,
# `---SUITE ... parser=<name>---`, and the rig reads the run with it. Their owner is `rigcore.actions.parsers` (each KEEP_LINE); this file
# has no rigcore (the serverkit container mounts it alone), so the patterns are kept here as data and tests/test_result_parsers.py holds
# them equal to `parsers.keep_patterns()`. Never cut, whatever runner printed them.
PARSER_KEEP = {
    "build": r"^\s*\S+\.(?:dart|go|ts|tsx|js|vue|py|gd|c|cc|cpp|h|hpp|ino):\d+(?::\d+)?: |^\s*Error: |Compilation failed|^\s*error:|^\s*# \S+|^rig: not configured",
    "dart-analyze": r"^\s*(?:error|warning|info)\s+[•-] |issues? found|No issues found",
    "dart-format": r"^\s*Changed \S|^\s*Formatted \d+ files?",
    "flutter-test": r"\[E\]\s*$|^\s*\d+:\d+ \+\d+.*: (?:Some tests failed|All tests passed)|Failed to load \"|^\s*(?:Expected|Actual):"
                    r"|\.dart \d+:\d+|\.dart:\d+:\d+: Error|^No tests ran|Test directory \"[^\"]+\" not found",
    "go-test": r"\"Action\":\"(?:fail|build-fail)\"|--- FAIL:|^FAIL\b|\.go:\d+:|\[build failed\]|\[setup failed\]|^panic:|rig: no test files",
    "go-vet": r"^\s*(?:vet: )?\S+\.go:\d+:\d+: |^# \S+",
    "cargo-test": r"^test \S+ \.\.\. FAILED$|^test result: |panicked at |^error(?:\[E\d+\])?: |^\s+--> \S+\.rs:\d+|could not compile"
                  r"|^---- \S+ stdout ----$|^running 0 tests$",
    "pytest": r"^(?:FAILED|ERROR) \S|^=+ .*(?:passed|failed|error|no tests ran).* =+$|^\d+ (?:passed|failed)|^E\s+\S"
              r"|^[\w./-]+\.py:\d+: |no tests ran|rig: no test files|^ERROR collecting ",
    "unittest": r"^(?:FAIL|ERROR): |^Ran \d+ tests? |^(?:OK|FAILED)\b|\.\.\. (?:FAIL|ERROR)$|^\w*Error: |File \"[^\"]+\.py\", line \d+"
                r"|rig: no test files",
}
# vitest, jest, Playwright and phpunit are one reader on the rig side (rigcore.actions.parsers.testrunner): one pattern, four names.
_TESTRUNNER_KEEP = (r"^\s*(?:FAIL|FAILED|ERROR|×|✕|⨯)\s|\s⨯\s|error TS\d+|^\s*Tests?:?\s|^\s*Test (?:Files|Suites):?\s|^\s*\d+ (?:passed|failed|skipped|flaky)\b"
                    r"|^OK \(\d+ tests?|FAILURES!|ERRORS!|No tests? (?:files )?(?:found|executed)|Missing script|Failed to load|Cannot find module")
PARSER_KEEP.update({name: _TESTRUNNER_KEEP for name in ("jest", "phpunit", "playwright", "vitest")})
PARSER_KEEP_RE = re.compile(r"^---SUITE |" + "|".join("(?:%s)" % pattern for _name, pattern in sorted(PARSER_KEEP.items())))
WARNING_RE = re.compile(r"\bWARN(?:ING)?\b|\bdeprecat", re.IGNORECASE)
GITIGNORE = "*\n!.gitignore\n"


def _collapse_warnings(lines):
    """Every distinct warning-shaped line kept once, with a "(N more like this)" count appended.

    Global, not just consecutive: a deprecation notice repeated once per test method is rarely two in a row.
    Only lines matching `WARNING_RE` are touched.
    """
    counts = {}
    for line in lines:
        if WARNING_RE.search(line):
            counts[line] = counts.get(line, 0) + 1
    emitted = set()
    out = []
    for line in lines:
        if not WARNING_RE.search(line):
            out.append(line)
            continue
        if line in emitted:
            continue
        emitted.add(line)
        count = counts[line]
        out.append(line if count <= 1 else "%s  (%d more like this)" % (line, count - 1))
    return out


def _keep_indices(lines):
    """Head, tail, every failure line with context, every summary line - independent of each other."""
    n = len(lines)
    keep = set(range(min(HEAD_LINES, n)))
    keep.update(range(max(0, n - TAIL_LINES), n))
    for i, line in enumerate(lines):
        if FAILURE_RE.search(line) or SUMMARY_RE.search(line) or PARSER_KEEP_RE.search(line):
            keep.update(range(max(0, i - FAILURE_CONTEXT_LINES), min(n, i + FAILURE_CONTEXT_LINES + 1)))
    return keep


def _group_runs(indices):
    """Sorted indices collapsed into contiguous runs, so only a real gap gets a cut marker."""
    runs = []
    current = []
    for i in sorted(indices):
        if current and i != current[-1] + 1:
            runs.append(current)
            current = []
        current.append(i)
    if current:
        runs.append(current)
    return runs


def cap(content, max_chars=MAX_CHARS, command="", exit_code=None):
    """(capped_text, full_text_or_None). None means nothing was cut and `capped_text` is `content` as given.

    When something is cut the result starts with the command (if given) and ends with the exit code (if
    known), so a call that only sees the capped text still knows what ran and how it ended.
    """
    if len(content) <= max_chars:
        return content, None

    lines = _collapse_warnings(content.splitlines())
    runs = _group_runs(_keep_indices(lines))

    pieces = []
    if command:
        pieces.append("$ %s" % command)
    prev_end = None
    for run in runs:
        if prev_end is not None:
            omitted = run[0] - prev_end - 1
            if omitted > 0:
                pieces.append("... %d lines omitted ..." % omitted)
        pieces.extend(lines[i] for i in run)
        prev_end = run[-1]
    if exit_code is not None:
        pieces.append("[exit code: %s]" % exit_code)
    return "\n".join(pieces), content


def _next_index(raw_dir):
    try:
        existing = [int(name[:-4]) for name in os.listdir(raw_dir)
                    if name.endswith(".txt") and name[:-4].isdigit()]
    except OSError:
        existing = []
    return (max(existing) + 1) if existing else 1


def _prune(raw_dir, newest):
    """Keep the last `KEEP_RAW` logs. Names only count up, so the oldest are the lowest numbers."""
    for number in range(newest - KEEP_RAW, 0, -1):
        try:
            os.unlink(os.path.join(raw_dir, "%d.txt" % number))
        except FileNotFoundError:
            break
        except OSError:
            pass


def save_raw(full, raw_dir, gitignore=False):
    """Write the untouched text under `raw_dir` as `<n>.txt`; (path, error). One of them is empty.

    The name is claimed with `O_EXCL`, so two runs that both saw the same highest number take different ones: a
    room is never told a path that holds another room's log."""
    try:
        os.makedirs(raw_dir, exist_ok=True)
        if gitignore:
            # `.freellm/` self-ignores, so a room's own worktree never carries these files into a commit.
            marker = os.path.join(raw_dir, ".gitignore")
            if not os.path.exists(marker):
                with open(marker, "w", encoding="utf-8") as fh:
                    fh.write(GITIGNORE)
        number = _next_index(raw_dir)
        while True:
            path = os.path.join(raw_dir, "%d.txt" % number)
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
                break
            except FileExistsError:
                number += 1
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as fh:
            fh.write(full)
        _prune(raw_dir, number)
        return path, ""
    except OSError as error:
        return "", str(error)


def trim(content, raw_dir, label="output", command="", exit_code=None, max_chars=MAX_CHARS, gitignore=False):
    """(text, raw_path). The text a room should see and where the untouched log went ("" when nothing was cut).

    A log that could not be saved is still trimmed - the note then says so instead of naming a path.
    """
    capped, full = cap(content, max_chars=max_chars, command=command, exit_code=exit_code)
    if full is None:
        return content, ""
    path, error = save_raw(full, raw_dir, gitignore=gitignore)
    where = ("%s (%d chars, %d lines)" % (path, len(full), full.count("\n") + 1)) if path \
        else "could not save full output: %s" % error
    note = ("\n[obs-cap:%s] full output saved to %s - read it with file_editor/view+range or grep -n if you "
            "need what was cut\n" % (label, where))
    return capped + note, path
