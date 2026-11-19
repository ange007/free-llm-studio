"""`rigcore.review.brief` - the reviewer's brief: short, one question, one definition of a finding.

rig-bridge-2026-10-03-the-reviewer-is-the-authors-model, s2, and rig-prompts-2026-10-04-review-prompts-disagree-on-
what-a-finding-is (R5). `FINDING_RULE` is the one definition of a finding: the agent brief, the static reviewer
(`review.static`) and the review tool (`verdict.REVIEW_TOOL_SPEC`) all state it, `review.anchors` enforces it and
`findings.parse_findings` reads its text form. A finding may carry its fix as a `patch` (`PATCH_RULE`, a unified diff against the head read), which goes to
the author as a patch and may be applied by the rig (`review.patchapply`). A defect outside the diff and outside the task's `files` is not a
finding: the author may not change it (`anchors.split_scope`) - except a caller the diff broke, which is named at the
caller's own line and kept.
"""
import re

import rigcore.common.checkplan as _plan
import rigcore.common.measurement as _measurement
import rigcore.common.prompts as _prompts
import rigcore.common.runverdict as _runverdict
import rigcore.common.taskfile as _taskfile
import rigcore.common.taxonomy as _taxonomy
from rigcore import findings as _findings

ACCEPTANCE_CHARS = 700
OBJECTIVE_FALLBACK_CHARS = 500
REVIEW_TOOL_NAME = "submit_review_v6"     # v6 adds `edits` (a find-and-replace fix), v5 adds an improvement's `patch`, v4 a finding's, v3 `improvements`; the canvas registers a client tool globally by name, so a changed schema is a new name (v4 to v1 are still read)
MAX_FINDINGS = 5
MAX_IMPROVEMENTS = _findings.MAX_IMPROVEMENTS

FINDING_RULE = "\n".join([
    "A finding is a defect: wrong behaviour, a broken caller, a missing test for new behaviour, a red check.",
    "Each finding has:",
    "  severity: blocker or major.",
    "  where: path:line inside the diff, or of a caller the diff should have changed.",
    "  what: what is wrong -> the exact fix.",
    "  edits: [{file, find, replace}] when the fix is small and exact; improvements too.",
    "Style, naming and \"could be better\" are not findings.",
    "At most %d findings; none is a valid result." % MAX_FINDINGS,
])
# A finding and an improvement carry their fix (rig-review-2026-10-27-a-finding-carries-its-fix; 2026-11-02 the reviewers-own-fixes: asked for every small
# exact fix, since 12 of 94 agent findings and 0 of 68 static ones carried one). Stated by the review tool's `patch` fields (an agent reviewer reads the
# tool's schema), by the static prompt, and in one line of `FINDING_RULE` (the agent brief is held to a word count, `test_reviewer_independence`). The
# text form is a ```patch N``` block (`findings.text_patches`).
PATCH_RULE = ("The fix as a unified diff against the head you read (--- a/path, +++ b/path, @@ hunks). Give it whenever the fix is a few lines you are "
              "sure of: the rig applies it as written, in a commit another reader checks, or hands it to the author. Leave it out only when you are not sure.")
# The fix as a find-and-replace (rig-review-2026-11-02-a-reviewers-fix-is-a-find-and-replace-not-a-diff): models get a diff's line numbers and context wrong
# (both patches the first day were "patch does not apply"), so the reviewer gives an exact snippet and the rig builds the diff itself (`findings.build_patch`).
EDITS_RULE = ("The fix as edits: each {file, find, replace}. `find` is an exact snippet of the file at the head you read (copy it, with its indentation) "
              "that occurs once in that file, `replace` is what stands there instead. Give edits whenever the fix is a few lines you are sure of: the rig "
              "builds the diff, applies it in a commit another reader checks, or hands it to the author. Leave them out only when you are not sure.")
# What a reviewer may say beside its findings (rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks). Improvements never block a merge and
# never reach the author as findings: the rig files them as one improvement task for the owner (`review.improvements`). Free to give, never worth a call.
# One sentence: the brief is held to a word count (`test_reviewer_independence`), and the fields (kind, where, what, patch) are the tool's own schema.
IMPROVEMENT_RULE = ("List up to %d `improvements` (refactor, tests, readability, style) too: they never block, and no tool call is spent "
                    "looking for them." % MAX_IMPROVEMENTS)
# The text form of one finding, used only when the tool is missing; `findings.parse_findings` reads it.
FINDING_EXAMPLE = "major | src/cart/total.ts:42 | the discount is ignored -> subtract it before tax"

_BRIEF_HEAD = [
    "You review branch %(branch)s of %(projects)s before it merges into %(base)s. You change nothing.",
    "1. Run `git branch --show-current`. It must print %(branch)s. If not: call " + REVIEW_TOOL_NAME
    + " with state=diagnosis and summary = that line. Stop. Never `git checkout`, `switch`, `reset` or `stash`: "
    "the tree you stand in is not yours. Read the branch with `git diff` and `git show %(branch)s:PATH`; "
    "both work from any tree.",
    "2. The rig ran the task's check: %(test)s",
    "3. DONE means: %(acceptance)s",
]
_BRIEF_TAIL = [
    FINDING_RULE,
    IMPROVEMENT_RULE,
    "Finish with one " + REVIEW_TOOL_NAME + " call: state ok, changes or diagnosis; a one-sentence summary; "
    "the findings.",
    "No tool? End with a ```findings block, one finding per line: " + FINDING_EXAMPLE,
]
# The brief when there is no review packet (`review.packet`): the reviewer finds its own way through the diff.
REVIEW_BRIEF = "\n".join(_BRIEF_HEAD + [
    "4. Read `%(diff)s`. Read only the files it touches.%(generated)s For a file over 400 lines use "
    "`sed -n 'A,Bp' FILE`.",
    "5. Answer one question: does the diff do DONE, and break nothing else?",
] + _BRIEF_TAIL)
# The brief with a packet: the rig has already read the diff and the files; the reviewer reads one text, settles the doubts it can name in a
# fixed number of calls, and submits (rig-review-2026-10-22-an-efficient-agent-reviewer: reviews on the packet's absence took 13 calls at the
# median and 39-112 in the long quarter).
REVIEW_BRIEF_PACKET = "\n".join(_BRIEF_HEAD + [
    "4. Read the review packet first: %(packet_where)s. It holds the task, the check and its result on this head, the project's own validate and lint notes on the changed files when the rig ran them, the diff, "
    "every changed file with line numbers (a long one as its hunks with context and an outline) and the earlier findings. Do not run "
    "`git diff` again and do not read a file the packet already shows.",
    "5. After the packet you have at most %(budget)d more tool calls, each to settle one doubt you can name: a caller, a file or a line the packet "
    "does not show (`git show %(branch)s:PATH`, `sed -n 'A,Bp' FILE`, `grep -n`). A call with no doubt behind it is not made. %(check_rule)s "
    "Then submit: the steps you did not use are not owed.",
    "6. Answer one question: does the diff do DONE, and break nothing else?",
] + _BRIEF_TAIL)
CHECK_RULE_RESULT = "The packet carries the check's result on this head: do not run the check again."
CHECK_RULE_RUN = ("The packet has NO result of the check on this head: run `%s` once, and only once; that call is one of the %d. If it cannot "
                  "run, say so in the summary and judge from the diff.")
CHECK_RULE_NONE = "The task has no check command: judge from the packet."
PACKET_WHERE_FILE = "in ONE call, `cat %s`"
PACKET_WHERE_INLINE = "it is at the end of this message, under REVIEW PACKET, and costs no call"
PACKET_HEADING = "REVIEW PACKET"
TOOL_BUDGET = 10               # `review.packet.TOOL_BUDGET` is the same number; the brief is the one that says it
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


def read_only_note(task_text):
    """What a reviewer is told when the task is READ-ONLY (`writes: false`, `common.taxonomy`): it reads the report, not code. "" for a task that writes."""
    meta = _taskfile.parse(task_text)[0] if str(task_text or "").lstrip().startswith("---") else {}
    kind = _prompts.read_only_kind(meta)
    return _taxonomy.review_rule(kind, str((meta or {}).get("id") or "")) if kind else ""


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


def check_measured(row, check="", head=None):
    """Whether the rig has a result for this review's head: the task's own check run green or red on `head`, else, for a task with no check, the
    last suite run on `head`. A result recorded on another head is none, and so is one that names no head (`common.runverdict`: a result counts
    for the head it measured). With no `head` asked (a caller outside a review) the state stands."""
    row = row or {}
    if not check:
        if row.get("test_green") not in (True, False):
            return False
        return head is None or _runverdict.suite_verdict(row, head)[0] != _runverdict.STALE
    state = str(row.get("check_state") or "")
    if state not in ("green", "red"):
        return False
    return head is None or _runverdict.run_verdict(state == "green", row.get("check_head"), head)[0] != _runverdict.STALE


def check_result(row, check="", expect="", head=None):
    """What the rig measured, in English: the task's own check when it has one, else the last suite run. For `check_expect: runs`
    (stage 0) "green" only means the test loads and reports, and red is by design. With `head`, a result recorded on another head is
    "not run yet" (`check_measured`)."""
    row = row or {}
    state = str(row.get("check_state") or "")
    stale = bool(check) and not check_measured(row, check, head) and state in ("green", "red")
    if stale:
        state = ""                   # measured on an older head: no result for this one
    if check and expect == STAGE0 and state in CHECK_STATES:
        return "`%s` is %s (stage 0: the test is red on purpose)." % (" ".join(str(check).split())[:200],
                                                                  "red, and it loads" if state == "green" else CHECK_STATES[state])
    if check and state in CHECK_STATES:
        return "`%s` is %s." % (" ".join(str(check).split())[:200], CHECK_STATES[state])
    if check:
        return "`%s` has not run%s yet." % (" ".join(str(check).split())[:200], " on this head" if stale else "")
    line = " ".join(str(row.get("test_line") or "").split())[:200]
    if row.get("test_green") in (True, False) and not check_measured(row, "", head):
        return ("the last suite run (%s) was measured on another head, or on none this record names: it is NOT measured on this head. An approval "
                "on the diff alone is not accepted by the merge gate: do not answer ok unless you ran the touched tests yourself and they passed."
                % (line or "no details"))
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


def done_text(acceptance, check="", expect=""):
    """What DONE means for this task: its acceptance, and the check that has to pass (or, at a stage 0 or a measurement, what it has to show)."""
    if check and expect == STAGE0:
        return STAGE0_DONE % (" ".join(str(check).split())[:200], acceptance)
    if check and expect == _measurement.EXPECT_MEASURES:
        return MEASURE_DONE % (" ".join(str(check).split())[:200], acceptance)
    if check:
        return "`%s` passes, and: %s" % (" ".join(str(check).split())[:200], acceptance)
    return acceptance


def packet_steps(packet, check="", branch=""):
    """The brief's packet fields: where it is read (`packet_where`), the tool-call budget and what to do about the check, from a prepared packet
    (`review.packet.prepare`: {text, path, inline, check_missing})."""
    if packet.get("check_missing") and check:
        rule = CHECK_RULE_RUN % (" ".join(str(check).split())[:200], TOOL_BUDGET)
    elif not check and packet.get("check_missing"):
        rule = CHECK_RULE_NONE
    else:
        rule = CHECK_RULE_RESULT
    return {"packet_where": PACKET_WHERE_INLINE if packet.get("inline") else PACKET_WHERE_FILE % packet.get("path"), "budget": TOOL_BUDGET,
            "check_rule": rule}


def guard_block(row, head):
    """What the round guard saw on this head and did not undo (`rounds.round_regression_check`, `rounds.reset_once`): the room had already been reset once for
    the same reasons, so the head stands and the reviewer is told, once, what to look at. "" when the guard said nothing about this head."""
    guard = row.get("round_guard") if isinstance(row, dict) else None
    if not isinstance(guard, dict) or not guard.get("reasons") or not _runverdict.same_head(guard.get("head"), head):
        return ""
    return ("ROUND GUARD. The rig's round check found this on the head and did not reset the branch again (it had reset this room once for the same reason): %s. "
            "Judge whether it belongs to the task; a change that does not is a finding." % "; ".join(str(r) for r in guard["reasons"])[:600])


def build(base, branch, projects, acceptance, test, check="", project_brief=False, recheck="", generated=(), files=(), diff_paths=(), expect="", tools="",
          carried="", packet=None, note=""):
    """The brief text. `project_brief`: the diff touches PROJECT-BRIEF.md, so its claims get checked too.
    `recheck`: `review.recheck.brief_block` - the previous findings and the range to read, for a re-review.
    `generated`: the changed paths that are regenerated files; the diff line leaves them out, and a long list is named
    instead, so the reviewer does not read 900 KB of bundle churn to find 4 KB of change.
    `carried`: `review.spent.carry_block` - the last test run of a reviewer that ran out of steps on this head, so this one does not repeat it.
    `packet`: a prepared review packet (`review.packet.prepare`). With one the reviewer reads it first and has `TOOL_BUDGET` calls for named doubts
    (`REVIEW_BRIEF_PACKET`); a packet small enough (`inline`) is the end of this text, a larger one is a file the brief names. Without one the
    reviewer reads the diff itself (`REVIEW_BRIEF`)."""
    done = done_text(acceptance, check, expect)
    generated = list(generated or ())
    named = ""
    if generated:
        named = " Regenerated, never read: %s%s." % (", ".join(generated[:10]),
                                                     " and %d more" % (len(generated) - 10) if len(generated) > 10 else "")
    fields = {"base": base, "branch": branch, "projects": ", ".join(projects or []),
              "acceptance": done, "test": test, "diff": diff_command(base, branch, generated),
              "generated": named}
    if packet:
        fields.update(packet_steps(packet, check, branch))
        fields["generated"] = ""                     # the packet names the regenerated files itself
    text = (REVIEW_BRIEF_PACKET if packet else REVIEW_BRIEF) % fields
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
    inline = "\n\n" + PACKET_HEADING + "\n" + packet["text"] if packet and packet.get("inline") else ""
    return (text + library + ("\n" + PROJECT_BRIEF_LINE if project_brief else "") + scope + ("\n" + recheck if recheck else "")
            + ("\n" + carried if carried else "") + note + inline)


__all__ = ["read_only_note", "EDITS_RULE", "IMPROVEMENT_RULE", "MAX_IMPROVEMENTS", "PATCH_RULE", "CHECK_RULE_NONE", "CHECK_RULE_RESULT", "CHECK_RULE_RUN", "PACKET_HEADING", "REVIEW_BRIEF_PACKET", "TOOL_BUDGET", "check_measured", "done_text",
           "packet_steps", "DIFF_FILES_SHOWN", "contract_block", "GENERATED_SPEC_MAX", "diff_command", "CHECK_STATES", "FINDING_EXAMPLE", "FINDING_RULE", "MAX_FINDINGS", "PROJECT_BRIEF_LINE", "REVIEW_BRIEF", "STAGE0", "STAGE0_DONE", "MEASURE_DONE",
           "REVIEW_TOOL_NAME", "acceptance_of", "build", "check_result", "guard_block"]
