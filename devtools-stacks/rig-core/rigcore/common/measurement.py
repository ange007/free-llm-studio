"""`rigcore.common.measurement` - a task whose acceptance is a MEASUREMENT, and what that makes of its stage-0 check. No I/O.

2026-10-13, vicus-e2e-60: the acceptance was "the e2e suite measures 61 passed / 18 skipped"; stage 0 wrote a red test about an
unknown URL instead, and two rooms spent 17 review rounds on it (the master already measured 62 / 18). A check must exercise the
acceptance itself. Three rules, all from the text, never from a project's or a model's name:

1. `expected(acceptance)` - the counts an acceptance states (`61 passed / 18 skipped`, or `0 failed` for "suite X green" / "no failures"); `is_measurement` also takes a timing, or `kind: measurement`
   (`under 5 s`). The stage-0 check of such a task is the measuring COMMAND (`command_of`: the first backticked command of the task
   text that `checkplan.plan_check` can run) with its expected line (`check_result:`), not a new test file.
2. `stage0_problems(stage, acceptance, command, task)` - the rules' refusal of a stage 0 whose check is not that command, or names
   nothing from the acceptance.
3. `holds(expected, counts)` - whether a run's counts (`actions.result.shape(said)["counts"]`) already satisfy the expected ones (`passed` is a floor, see `holds`): the task
   is then closed with the measured line instead of dispatched (`rigcore.onbase.dispatch_verdict`).
"""
import re

import rigcore.common.checkplan as _plan

EXPECT_MEASURES = "measures"         # `check_expect: measures`: stage 0 of a measurement task - the check is the measuring command, green on the base, no new test

_COUNT = re.compile(r"\b(\d+)\s+(passed|failed|skipped)\b", re.I)
_TIMING = re.compile(r"\b(?:in|under|within|below|less than|at most)\s+\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds?|min|minutes?)\b", re.I)
# "suite X green", "`e2e kontrl` green", "no failures": a whole-suite acceptance with no count in it; it states `0 failed`
_GREEN = re.compile(r"\b(?:e2e|suites?)\b[^.\n]{0,60}\b(?:green|pass(?:es|ing)?)\b|\bno (?:test |suite |e2e )?failures\b|"
                    r"\bno failed tests\b|\bzero failures\b", re.I)
_EXACT = re.compile(r"\bexactly\b", re.I)
_TICKED = re.compile(r"`([^`\n]{3,200})`")
_WORD = re.compile(r"[a-z0-9]{4,}")
_STOP = frozenset(("that", "this", "with", "from", "test", "tests", "should", "when", "then", "must", "task", "stage", "have", "runs"))


def expected(acceptance):
    """`{"passed": 61, "skipped": 18}` out of the counts an acceptance states; {} when it states none. A whole-suite "green" /
    "no failures" with no failed count states `{"failed": 0}`."""
    text = str(acceptance or "")
    got = {word.lower(): int(number) for number, word in _COUNT.findall(text)}
    if _GREEN.search(text):
        got.setdefault("failed", 0)
    return got


def is_measurement(acceptance, kind=""):
    """True when the task's `kind:` says `measurement`, or its acceptance states a suite count, a whole-suite green or a timing:
    what it asks for is a number or a verdict a command prints."""
    return str(kind or "").strip().lower() == "measurement" or bool(expected(acceptance) or _TIMING.search(str(acceptance or "")))


def command_of(*texts):
    """The first backticked span of `texts` that `plan_check` can run (the command that measures), else ""."""
    for text in texts:
        for span in _TICKED.findall(str(text or "")):
            if _plan.plan_check(span)[0]:
                return " ".join(span.split())
    return ""


def result_line(acceptance):
    """The expected line, as the acceptance counts say it: `61 passed, 18 skipped` (`exactly ` first when the acceptance says
    so), `0 failed` for a whole-suite green; "" when it states no counts."""
    line = ", ".join("%d %s" % (n, word) for word, n in expected(acceptance).items())
    return "exactly " + line if line and _EXACT.search(str(acceptance or "")) else line


def holds(want, counts):
    """True when the run's `counts` already give what `want` (a `result_line` or an `expected` dict) asks. The safe reading of
    "N passed, M skipped" (vicus-e2e-60: the base measured 62 passed / 18 skipped against 61 / 18, and 80 review rounds went
    into reaching a number the base had passed):
      * a run that reported no test holds nothing;
      * `passed` is a FLOOR (at least N: more green tests is not a regression), unless the line says `exactly`;
      * every other count is EXACT - one more skipped is a test turned off, one more failed is red - and `failed` must be 0
        when the line does not name it, so a red suite never holds."""
    exact = not isinstance(want, dict) and bool(_EXACT.search(str(want or "")))
    want = want if isinstance(want, dict) else expected(want)
    counts = counts or {}
    if not want or not counts.get("reported"):
        return False
    for word, number in dict(want, failed=want.get("failed", 0)).items():
        got = int(counts.get(word) or 0)
        if not (got >= number if word == "passed" and not exact else got == number):
            return False
    return True


def _tokens(*texts):
    return {w for t in texts for w in _WORD.findall(str(t or "").lower())} - _STOP


def stage0_problems(stage, acceptance, command="", task="", kind=""):
    """Why the rules refuse `stage` as stage 0 of a task with this `acceptance`; [] when they accept it.
    A measurement acceptance needs its own `command` as the check and no test file; any other stage 0 must name something of the
    acceptance (or the task's own id, which is made of its title) in its check, spec or files."""
    check = str(stage.get("check") or "").strip()
    if is_measurement(acceptance, kind):
        if not command:
            return ["the acceptance is a measurement but names no command the rig can run"]
        if check != command or stage.get("spec") or stage.get("new_files"):
            return ["the acceptance is a measurement: the stage-0 check is `%s` with its expected result, not a new test file" % command]
        return []
    named = " ".join([check, str(stage.get("spec") or "")] + list(stage.get("files") or []) + list(stage.get("new_files") or []))
    blob = re.sub(r"[^a-z0-9]", "", named.lower())          # `PieJs30Test` and `pie-js-30.spec.ts` both read `piejs30...`
    own = re.sub(r"[^a-z0-9]", "", str(task).lower())
    if not ((own and own in blob) or any(word in blob for word in _tokens(acceptance, task))):
        return ["the stage-0 check `%s` names nothing from the acceptance" % check[:80]]
    return []


__all__ = ["EXPECT_MEASURES", "command_of", "expected", "holds", "is_measurement", "result_line", "stage0_problems"]
