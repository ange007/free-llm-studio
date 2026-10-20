"""`rigcore.review.brief` - the reviewer's brief: short, one question, one definition of a finding.

rig-bridge-2026-10-03-the-reviewer-is-the-authors-model, s2, and rig-prompts-2026-10-04-review-prompts-disagree-on-
what-a-finding-is (R5). `FINDING_RULE` is the one definition of a finding: the agent brief, the static reviewer
(`review.static`) and the review tool (`verdict.REVIEW_TOOL_SPEC`) all state it, `review.anchors` enforces it and
`findings.parse_findings` reads its text form. A defect outside the diff and outside the task's `files` is not a
finding: the author may not change it (`anchors.split_scope`) - except a caller the diff broke, which is named at the
caller's own line and kept.
"""
import re

import rigcore.common.checkplan as _plan
import rigcore.common.measurement as _measurement
import rigcore.common.prompts as _prompts
import rigcore.common.taskfile as _taskfile

ACCEPTANCE_CHARS = 700
OBJECTIVE_FALLBACK_CHARS = 500
REVIEW_TOOL_NAME = "submit_review_v2"
MAX_FINDINGS = 5

FINDING_RULE = "\n".join([
    "A finding is a defect: wrong behaviour, a broken caller, a missing test for new behaviour, a red check.",
    "Each finding has three fields:",
    "  severity: blocker or major.",
    "  where: path:line. Name a line inside the diff. For a caller the diff should have changed, name that "
    "caller's path:line.",
    "  what: what is wrong -> the exact fix.",
    "Style, naming and \"could be better\" are not findings.",
    "At most %d findings. No findings is a valid result." % MAX_FINDINGS,
])
# The text form of one finding, used only when the tool is missing; `findings.parse_findings` reads it.
FINDING_EXAMPLE = "major | src/cart/total.ts:42 | the discount is ignored -> subtract it before tax"

REVIEW_BRIEF = "\n".join([
    "You review branch %(branch)s of %(projects)s before it merges into %(base)s. You change nothing.",
    "1. Run `git branch --show-current`. It must print %(branch)s. If not: call " + REVIEW_TOOL_NAME
    + " with state=diagnosis and summary = that line. Stop. Never `git checkout`, `switch`, `reset` or `stash`: "
    "the tree you stand in is not yours. Read the branch with `git diff` and `git show %(branch)s:PATH`; "
    "both work from any tree.",
    "2. The rig ran the task's check: %(test)s",
    "3. DONE means: %(acceptance)s",
    "4. Read `%(diff)s`. Read only the files it touches.%(generated)s For a file over 400 lines use "
    "`sed -n 'A,Bp' FILE`.",
    "5. Answer one question: does the diff do DONE, and break nothing else?",
    FINDING_RULE,
    "Finish with one " + REVIEW_TOOL_NAME + " call: state ok, changes or diagnosis; a one-sentence summary; "
    "the findings.",
    "No tool? End with a ```findings block, one finding per line: " + FINDING_EXAMPLE,
])
PROJECT_BRIEF_LINE = ("The diff changes PROJECT-BRIEF.md: open the files three of its claims name. A claim the files "
                      "do not confirm is a major finding.")
STAGE0 = "runs"                    # `check_expect: runs`, see `rigcore.gate.check.EXPECT_RUNS`
STAGE0_DONE = ("`%s`: " + _prompts.STAGE0_RULE + " Do not ask for it to pass or for the task's code to be fixed. Judge whether the "
               "test loads, and whether it fails for that reason; acceptance: %s")
MEASURE_DONE = ("`%s`: " + _prompts.MEASURE_RULE + " Do not ask for a new test or for code to be changed. Judge whether the measured "
                "line is the one the acceptance names; acceptance: %s")
CHECK_STATES = {"green": "green", "red": "red", "unmeasured": "not measured"}


DIFF_FILES_SHOWN = 30


def _stage_rule(expect):
    """The shared stage contract a `check_expect` carries, or "": red by design for `runs`, a plain measurement for `measures`."""
    expect = str(expect or "").strip().lower()
    return _prompts.STAGE0_RULE if expect == STAGE0 else _prompts.MEASURE_RULE if expect == _measurement.EXPECT_MEASURES else ""


def contract_block(acceptance="", check="", files=(), expect=""):
    """The task's fields as one block, placed after the constant role text of the arbiter's prompt (the reviewer's brief states
    DONE and the check in its own steps and names the files): what done means, the check, and the only files the author may
    change. A stage-0 task (`expect`: `runs` or `measures`) also carries the shared stage rule, so an arbiter never upholds "the
    check is red" on a room whose check is red by design. "" when there is nothing to say."""
    files = [str(f) for f in (files or ()) if str(f).strip()]
    lines = []
    if acceptance:
        lines.append("acceptance: %s" % " ".join(str(acceptance).split())[:ACCEPTANCE_CHARS])
    if check:
        lines.append("check: %s" % " ".join(str(check).split())[:200])
    if _stage_rule(expect):
        lines.append("stage 0: %s" % _stage_rule(expect))
    if files:
        lines.append("files: %s" % ", ".join(files))
    return "TASK CONTRACT\n" + "\n".join(lines) if lines else ""


def acceptance_of(task_text, objective=""):
    """The task file's `acceptance:` (front matter, one line or a folded block) or `## Acceptance` section;
    else the first `OBJECTIVE_FALLBACK_CHARS` of the objective. Never empty."""
    text = str(task_text or "")
    body = " ".join(_taskfile.field(text, "acceptance").split())
    if body:
        return body[:ACCEPTANCE_CHARS]
    found = re.search(r"^#{1,4}\s*(?:acceptance|done when)[^\n]*\n+(.+?)(?:\n#|\Z)", text, re.I | re.M | re.S)
    if found and found.group(1).strip():
        return " ".join(found.group(1).split())[:ACCEPTANCE_CHARS]
    return " ".join(str(objective or "").split())[:OBJECTIVE_FALLBACK_CHARS] or "what the task asked for"


def check_result(row, check="", expect=""):
    """What the rig measured, in English: the task's own check when it has one, else the last suite run. For `check_expect: runs`
    (stage 0) "green" only means the test loads and reports, and red is by design."""
    row = row or {}
    state = str(row.get("check_state") or "")
    if check and expect == STAGE0 and state in CHECK_STATES:
        return "`%s` is %s (stage 0: the test is red on purpose)." % (" ".join(str(check).split())[:200],
                                                                  "red, and it loads" if state == "green" else CHECK_STATES[state])
    if check and state in CHECK_STATES:
        return "`%s` is %s." % (" ".join(str(check).split())[:200], CHECK_STATES[state])
    if check:
        return "`%s` has not run yet." % " ".join(str(check).split())[:200]
    line = " ".join(str(row.get("test_line") or "").split())[:200]
    if row.get("test_green") is True and row.get("test_vs_base"):
        return "the suite fails only where the base fails too, no new failure: %s" % (line or "no details")
    if row.get("test_green") is True:
        return "the suite is green: %s" % (line or "no details")
    if row.get("test_green") is False:
        return "the suite is red: %s" % (line or "no details")
    unmeasured = " ".join(str(row.get("test_unmeasured") or "").split())[:300]
    if unmeasured:
        return ("the suite run is NOT measured on this head (%s). An approval on the diff alone is not accepted by the "
                "merge gate: do not answer ok unless you ran the touched tests yourself and they passed." % unmeasured)
    return "no run recorded."


GENERATED_SPEC_MAX = 25            # more generated paths than this are named, not excluded one by one


def diff_command(base, branch, generated=()):
    """The `git diff` line the agent reviewer reads. Without `generated` paths (built bundles, vendored code - what
    `gate.hygiene.path_is_generated` classifies) it is the plain three-dot diff; with them they are excluded by pathspec."""
    plain = "git diff %s...%s" % (base, branch)
    generated = list(generated or ())
    if not generated or len(generated) > GENERATED_SPEC_MAX:
        return plain
    return plain + " -- . " + " ".join("':(exclude,literal)%s'" % p.replace("'", "") for p in generated)


def build(base, branch, projects, acceptance, test, check="", project_brief=False, recheck="", generated=(), files=(), diff_paths=(), expect="", tools="",
          carried=""):
    """The brief text. `project_brief`: the diff touches PROJECT-BRIEF.md, so its claims get checked too.
    `recheck`: `review.recheck.brief_block` - the previous findings and the range to read, for a re-review.
    `generated`: the changed paths that are regenerated files; the diff line leaves them out, and a long list is named
    instead, so the reviewer does not read 900 KB of bundle churn to find 4 KB of change.
    `carried`: `review.spent.carry_block` - the last test run of a reviewer that ran out of steps on this head, so this one does not repeat it."""
    done = acceptance
    if check and expect == STAGE0:
        done = STAGE0_DONE % (" ".join(str(check).split())[:200], acceptance)
    elif check and expect == _measurement.EXPECT_MEASURES:
        done = MEASURE_DONE % (" ".join(str(check).split())[:200], acceptance)
    elif check:
        done = "`%s` passes, and: %s" % (" ".join(str(check).split())[:200], acceptance)
    generated = list(generated or ())
    named = ""
    if generated:
        named = " Regenerated, never read: %s%s." % (", ".join(generated[:10]),
                                                     " and %d more" % (len(generated) - 10) if len(generated) > 10 else "")
    text = REVIEW_BRIEF % {"base": base, "branch": branch, "projects": ", ".join(projects or []),
                           "acceptance": done, "test": test, "diff": diff_command(base, branch, generated),
                           "generated": named}
    scope = ""
    if files:
        scope = ("\nThe author may change only these files: %s. A defect in any other file, or outside the diff, is not a "
                 "finding: leave it out." % ", ".join(str(f) for f in files))
    diff_paths = list(diff_paths or ())
    if diff_paths:
        scope += "\nThe diff touches: %s%s." % (", ".join(diff_paths[:DIFF_FILES_SHOWN]),
                                               " and %d more" % (len(diff_paths) - DIFF_FILES_SHOWN) if len(diff_paths) > DIFF_FILES_SHOWN else "")
    # The room's main project decides, as for the worker's task block (`checkplan.is_library_room`); a mixed tree is not a library room.
    library = "\n" + _prompts.consumers_review_rule() if _plan.is_library_room((projects or [""])[0], tools) else ""
    return (text + library + ("\n" + PROJECT_BRIEF_LINE if project_brief else "") + scope + ("\n" + recheck if recheck else "")
            + ("\n" + carried if carried else ""))


__all__ = ["DIFF_FILES_SHOWN", "contract_block", "GENERATED_SPEC_MAX", "diff_command", "CHECK_STATES", "FINDING_EXAMPLE", "FINDING_RULE", "MAX_FINDINGS", "PROJECT_BRIEF_LINE", "REVIEW_BRIEF", "STAGE0", "STAGE0_DONE", "MEASURE_DONE",
           "REVIEW_TOOL_NAME", "acceptance_of", "build", "check_result"]
