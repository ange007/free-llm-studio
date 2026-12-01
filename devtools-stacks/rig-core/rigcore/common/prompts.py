"""`rigcore.common.prompts` - the model-facing task block, DONE WHEN and fix-round texts, no I/O (HOST_SAFE).

rig-prompts-2026-10-04 (docs/research/2026-10-04-model-instructions-by-role.md R1, R9, R10). One renderer for
what a room is told its task is, so the worker brief (review-server), a fix round (`take_reviews`), a hand-over
heir and a clean-round note all say the same TASK / DONE WHEN / FILES lines. DONE WHEN is the task's `check:`
rendered as the ServerKit calls the gate itself runs (`checkplan.plan_check`), never a shell line.
Every text is English, short and imperative: the readers are weak free models.
"""
import re

import rigcore.common.checkplan as _plan
import rigcore.common.measurement as _measurement
import rigcore.common.taxonomy as _taxonomy

PLAN_DIR = "docs/TASKS/plans"       # C1: room plans live in the task store beside the task files (`docs/plans/PLAN-<task>.md` until a project is cut over)
LEGACY_PLAN_DIR = "docs/plans"      # where a branch tracked its room plans before that move: a plan a room wrote there is still the room's own plan
# The outcome tool a room is told to call. `rigcore.outcome` owns the schema and reads this name.
OUTCOME_TOOL_NAME = "submit_task_outcome_v2"
# A heir's tree key is not known when its first message is written; `dispatch.start_conversation`
# replaces this slot with the new room's own key before the message is sent.
WORKTREE_SLOT = "@WORKTREE@"
TASK_TEXT_CHARS = 1500
ACCEPTANCE_CHARS = 700
_EXPECT_RUNS = "runs"             # `rigcore.gate.check.EXPECT_RUNS`; this module reads no other value but `measurement.EXPECT_MEASURES`
_ARG_ORDER = ("script", "spec", "filter")
# The stage-0 contract (`check_expect: runs`), one text for every role that states it: the room's DONE WHEN, the split's
# stage note and the reviewer's brief (`review.brief.STAGE0_DONE`).
STAGE0_RULE = ("This check is red BY DESIGN: the new test must load and FAIL by an assertion for the reason the acceptance "
               "names. Change no code outside the test file(s); do not make it pass.")
# Stage 0 of a measurement task (`check_expect: measures`): the check is the measuring command. The gate asks only that it runs and
# reports the numbers the base has NOW; a result short of the task's goal is the finding, not a failure of this stage.
MEASURE_RULE = ("This stage only measures: run the check as it is, quote the result line it prints, and say whether it is the "
                "result the acceptance names. The base may not hold that result yet: report what it prints, red or not. "
                "Write no test and change no code.")
# The LAST stage of a split (`carried_from:`) has the approved stage-0 head merged into its branch: the stage-0 test is in its tree. The stages between never carry it.
# A test the check runs that the room's tree does not hold yet (rig-tasks-2026-11-09: efi-7, vbb-9 named their spec only in `check` and `files`; the
# rooms refactored and never wrote it, so the check had nothing to run). The door reads an absent test as a new one (`taskready.path_findings`); the
# brief says so to the room.
NEW_TEST_RULE = "Not in your tree yet: %s. Writing it, at exactly that path, is part of the task: the check runs it, and without it nothing is proven."


def new_test_rule(paths):
    """The brief's line for the check's test files the room's tree lacks ("" for none)."""
    paths = [str(p) for p in paths or () if str(p or "").strip()]
    return NEW_TEST_RULE % ", ".join("`%s`" % p for p in paths) if paths else ""


CARRIED_TEST_RULE = ("The stage-0 test carried in your branch is your check: turn it green. Do not weaken, skip or delete "
                     "that test.")


# The calls of DONE WHEN are the only test runner of a room: the terminal refuses vitest, npm test, phpunit and playwright
# (`deny-test-runner`), and rooms typed them 158 times in 7 days (independent review 2026-10-18). The refused names are the
# hook's, which lives in the canvas image and cannot be imported here: change them together.
RUN_THEM = ("Run these exact calls yourself before you finish; the terminal refuses vitest, npm test, phpunit and playwright: "
            "these calls are the only test runner. Run the task's check and the tests of the files you changed, not the whole suite.")
GREEN_RULE = ("Copy acceptance_quote from the output of one of these calls; 'would pass' is not a result. If a call cannot run "
              "because of a file outside FILES, submit state=blocked with that file:line and stop. The rig reruns these calls "
              "after you stop; nothing else counts as done.")

# A library room (`rigcore.dispatch.profile_for` gives it the `lib` profile) is told once what it is not answerable for: running the
# consumers of its library. Which text it gets depends on the rig setting `consumer_checks` (off | shadow | on): only `on` means the
# merge gate really runs the consumers, so only `on` may say so. One text for the task block, the reviewer's brief and the in-room
# sub-agent definitions (those are static files and carry the PENDING texts until the gate goes `on`).
CONSUMERS_RULE_PENDING = ("Your room cannot run the projects that import this library and the rig does not run them yet: do not run their "
                          "suites. In your report, name which importing projects your change may affect and what in them could break.")
CONSUMERS_RULE_GATED = "The rig proves this change on the projects that import this library after you finish; do not run their suites."
# What the reviewer adds for each case. Pending: no consumer suites are asked for, but a visible break of an importing project's use of a
# changed symbol is a finding like any broken caller, and a report that names no affected project is said to lack it.
CONSUMERS_REVIEW_PENDING = ("Do not ask the room to run their suites; but you MAY raise a finding when the diff visibly breaks an importing "
                            "project's use of a changed symbol. If the room's report does not name the importing projects the change may "
                            "affect, say so.")
CONSUMERS_REVIEW_GATED = "Do not ask for their suites to be run."


def consumers_gated():
    """True when the rig setting `consumer_checks` is `on` (the merge gate runs the consumers); `off` and `shadow` are not."""
    import rigcore.common.settings as _settings      # at call time: this module stays free of I/O to import
    try:
        return _settings.get("consumer_checks") == "on"
    except Exception:                                  # noqa: BLE001 - an unreadable store is the default, `off`
        return False


def consumers_rule():
    """The one consumers sentence a library room is told, by the `consumer_checks` setting."""
    return CONSUMERS_RULE_GATED if consumers_gated() else CONSUMERS_RULE_PENDING


def consumers_review_rule():
    """The reviewer's text for a library room: the sentence above plus what the reviewer may and may not ask."""
    return consumers_rule() + " " + (CONSUMERS_REVIEW_GATED if consumers_gated() else CONSUMERS_REVIEW_PENDING)


def plan_path(task):
    """Where a room keeps its plan: never the project root, which the hygiene gate flags."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(task or "").strip()).strip("-") or "task"
    return "%s/PLAN-%s.md" % (PLAN_DIR, slug)


def is_plan_dir(rel):
    """Whether `rel` is a room's plan file: under `PLAN_DIR`, or under `LEGACY_PLAN_DIR` the branch kept before the move.

    A text a room is TOLD where to write names `PLAN_DIR` alone (`plan_path`); what a room already wrote under the old
    place stays its own plan - hygiene does not send it back as junk and the round guard never judges it outside the task
    (2026-11-30: with `PLAN_DIR` moved to the store, a strict `startswith(PLAN_DIR)` flagged the recorded plan of room
    713eb073, a path the rig itself prescribed, as outside the task)."""
    rel = "/".join(p for p in str(rel or "").replace("\\", "/").split("/") if p)
    return rel.startswith(PLAN_DIR + "/") or rel.startswith(LEGACY_PLAN_DIR + "/")


def _flat(text, limit):
    return " ".join(str(text or "").split())[:limit]


def call_text(tool, args, app, worktree):
    """`run_unit_spec(app="pie-js", spec="a.test.ts", worktree="0877cd56")` - fields in a fixed order."""
    parts = ['app="%s"' % app]
    for name in _ARG_ORDER:
        if name in (args or {}):
            parts.append('%s="%s"' % (name, args[name]))
    for name in sorted(k for k in (args or {}) if k not in _ARG_ORDER):
        parts.append('%s="%s"' % (name, args[name]))
    if worktree:
        parts.append('worktree="%s"' % worktree)
    return "%s(%s)" % (tool, ", ".join(parts))


def check_calls(check, app, worktree):
    """(["run_x(...)", ...], why): the task's `check:` as ServerKit calls, or ([], why it cannot be mapped)."""
    steps, why = _plan.plan_check(check)
    return [call_text(s["tool"], s.get("args") or {}, app, worktree) for s in steps], why


def check_tools(check):
    """The ServerKit tool names `check:` needs, in order, without repeats."""
    steps, _why = _plan.plan_check(check)
    return list(dict.fromkeys(s["tool"] for s in steps))


def done_when(check="", acceptance="", app="", worktree="", expect="", carried=""):
    """The DONE WHEN lines (R1): the check as calls the room can make, else the acceptance line. `expect="runs"` is a
    stage-0 room: the calls must run and report, and STAGE0_RULE says what the new test must do. `carried` is the task's
    `carried_from:`: CARRIED_TEST_RULE follows."""
    text = _done_when(" ".join(str(check or "").split()), acceptance, app, worktree, expect)
    return text + ("\n" + CARRIED_TEST_RULE if str(carried or "").strip() else "")


def _done_when(check, acceptance, app, worktree, expect=""):
    stage0, measures = expect == _EXPECT_RUNS, expect == _measurement.EXPECT_MEASURES
    if check:
        calls, why = check_calls(check, app, worktree)
        if calls and measures:
            return "\n".join(["DONE WHEN: these calls run and print their result (the current numbers):"] + ["  " + c for c in calls] + [
                "  " + RUN_THEM,
                "  " + MEASURE_RULE])
        if calls and stage0:
            return "\n".join(["DONE WHEN: these calls must RUN and report:"] + ["  " + c for c in calls] + [
                "  " + RUN_THEM,
                "  " + STAGE0_RULE])
        if calls:
            return "\n".join(["DONE WHEN: these calls are green:"] + ["  " + c for c in calls] + [
                "  " + RUN_THEM,
                "  " + GREEN_RULE])
        if measures:
            return "DONE WHEN: `%s` runs and prints its result. The rig cannot run it as a ServerKit call (%s). %s" % (
                check, why, MEASURE_RULE)
        if stage0:
            return ("DONE WHEN: `%s` runs and reports. The rig cannot run it as a ServerKit call (%s). %s"
                    % (check, why, STAGE0_RULE))
        return ("DONE WHEN: `%s` passes. The rig cannot run it as a ServerKit call (%s). Show it with one "
                "ServerKit run and quote that run in acceptance_quote." % (check, why))
    acceptance = _flat(acceptance, ACCEPTANCE_CHARS)
    if acceptance:
        return 'DONE WHEN: this is true: "%s".\n  Quote one ServerKit run that shows it in acceptance_quote.' % acceptance
    return ("DONE WHEN: the task file's acceptance section is true.\n  Quote one ServerKit run that shows it in "
            "acceptance_quote.")


# The worker's steps around the task's own (`steps:` in the front matter): one list for the dispatched room's brief (`panel.brief.worker_brief`)
# and for every successor's task block (heir, fix round, clean round: `task_block`), so neither loses what the other says.
WORKER_STEPS_FIRST = "Run `git status` in WORKDIR, note what you found in the task file, read it and `PROJECT-MAP.md`."
WORKER_STEPS_DEFAULT = (
    "Work one slice at a time; after each, write the command and its output into the task file.",
)
TIDY_RULE = "Delete scratch files; plans go in `%s/`." % PLAN_DIR    # the worker brief is held to 300 words (test_worker_brief_and_profiles)
WORKER_STEPS_LAST = "Run `validate_code` on changed files, then the DONE WHEN calls. " + TIDY_RULE
# A READ-ONLY room (`taxonomy.task_values`: `writes: false`) is told to write one report and no code: its steps are these, and its DONE WHEN is `taxonomy.read_only_rule`.
READ_ONLY_STEPS_DEFAULT = ("Read the code and the files the task names; note each point with its path:line as you find it.",)
READ_ONLY_STEPS_LAST = "Write the report in its sections, then read it again against the task's acceptance. Change nothing else. Delete scratch files."


# The two lines of the worker brief that differ for a REPORT-ONLY room (`writes: false`): its RULES do not ask for a code change and its FINISH quotes the report, not a test run.
WORKER_FIRST_RULE = "  - First code change within 30 steps, or write `## Need more information` in the task file (what, why, next) and take at most 40 more steps."
REPORT_FIRST_RULE = ("  - First section of the report within 30 steps, or write `## Need more information` in the task file (what, why, next) and take at most 40 more steps. "
                     "Change no code.")
WORKER_FINISH = "FINISH: call `%s` once (done | partial | blocked | wrong-task); `acceptance_quote`: the last DONE WHEN result."
REPORT_FINISH = "FINISH: call `%s` once (done | partial | blocked | wrong-task); `acceptance_quote`: the first heading of your report (there is no test run to quote)."


def worker_first_rule(report_only=False):
    """The RULES line about the first change of a worker brief: a code change, or - for a report-only room - the first section of its report."""
    return REPORT_FIRST_RULE if report_only else WORKER_FIRST_RULE


def worker_finish(outcome, report_only=False):
    """The FINISH line of a worker brief: the outcome call and what `acceptance_quote` holds (the last DONE WHEN result, or a report's first heading)."""
    return (REPORT_FINISH if report_only else WORKER_FINISH) % outcome


def text_list(value):
    """A front-matter list (`steps:`, `assumptions:`, `files:`) as stripped strings: a YAML list, or one comma-separated line."""
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def read_only_kind(meta):
    """The kind of a task whose room is READ-ONLY (its front matter `meta`: `writes: false`, or a kind that never writes), else "" (`taxonomy.task_values`)."""
    kind, writes, _difficulty = _taxonomy.task_values(meta)
    return "" if writes else kind


report_path = _taxonomy.report_path              # where a read-only room's report lives: the one place is `taxonomy`
read_only_rule = _taxonomy.read_only_rule


def worker_steps(steps, read_only=False, worktree=""):
    """The numbered steps a worker follows: the first and last rig steps around the task's own `steps:` (the default slice rule when it has none);
    a read-only room (`read_only`) reads and writes its report instead. The task's own steps are made runnable for the room (`runnable_text`)."""
    own = [runnable_text(step, worktree) for step in text_list(steps)]
    if read_only:
        return [WORKER_STEPS_FIRST] + (own or list(READ_ONLY_STEPS_DEFAULT)) + [READ_ONLY_STEPS_LAST]
    return [WORKER_STEPS_FIRST] + (own or list(WORKER_STEPS_DEFAULT)) + [WORKER_STEPS_LAST]


# rig-prompts-2026-11-09: three rooms spent their budget on a step their brief gave them and the rig refused - `git checkout 794077f1 -- <spec>`, which the
# git-writes hook denies (room dc51da04, 4 refusals), and a ServerKit call on the worktree of a retired room (6088833b: every call `DENIED: room retired`).
# The task file is left as it is; the brief says the same thing in a form the room can run.
# A FILE path (its last part has an extension; a directory cannot be written by `git show ... >`), ended where the path ends: not cut inside a longer
# word, a `:line` suffix or a glob.
_PATH_WORD = r"(?:[\w@.-]+/)*[\w@-][\w@-]*(?:\.[\w@-]+)*\.[A-Za-z][\w-]*(?![\w/*:@-])"
_REF = r"(?!-)[\w./~^@{}-]+"                     # a commit, branch or tag; never a flag (`-f`, `--ours`), which would turn into `git show -f:<path> > <path>`
_GIT_FROM_REF = re.compile(r"\bgit[ \t]+(?:checkout[ \t]+(?P<ref>" + _REF + r")[ \t]+--|restore[ \t]+--source[= \t](?P<src>" + _REF + r")(?:[ \t]+--)?)"
                           r"(?P<paths>(?:[ \t]+" + _PATH_WORD + r")+)")
_NEGATED = re.compile(r"\b(?:not|never|don't|dont|avoid)\b(?:\W+\w+){0,3}\W*$", re.I)     # "do not run `git checkout ...`" stays a prohibition
_WORKTREE_KEY = re.compile(r"""(?P<lead>\bworktree\s*=\s*["']?|--in=)(?P<key>[0-9a-f]{8})\b""")


def runnable_text(text, worktree=""):
    """`text` (a step or a plan line of a task file) with what a room cannot run said the way it can: a git write that only restores a file from a commit
    (`git checkout <ref> -- <file>...`, `git restore --source=<ref> <file>...`, both refused by the git-writes hook) becomes `git show <ref>:<file> > <file>` for
    each file (not a flag, a directory, or a sentence that forbids it), and a ServerKit worktree key (`worktree="<8 hex>"`, `--in=<8 hex>`) that is not
    the room's own (`worktree`: its key, or `WORKTREE_SLOT` in a successor's block, which the dispatcher fills in later) becomes its own."""
    text = str(text or "")

    def restore(match):
        if _NEGATED.search(match.string[max(0, match.start() - 60):match.start()]):
            return match.group(0)
        ref = match.group("ref") or match.group("src")
        return " && ".join("git show %s:%s > %s" % (ref, path, path) for path in match.group("paths").split())

    text = _GIT_FROM_REF.sub(restore, text)
    own = str(worktree or "").strip()
    if re.fullmatch(r"[0-9a-f]{8}", own) or own == WORKTREE_SLOT:
        text = _WORKTREE_KEY.sub(lambda m: m.group("lead") + own, text)
    return text


def assumptions_line(assumed):
    """The scout's defaults for what the task leaves open (`assumptions:`, the owner may have edited them), as the one line every room is told; ""
    when there are none."""
    assumed = text_list(assumed)
    return ("ASSUMPTIONS (decided for you; work to them, do not ask; the task file wins if it says otherwise): " + "; ".join(assumed)
            if assumed else "")


def task_block(facts):
    """The task in four lines (R10): TASK, DONE WHEN, FILES, the plan file - and, when the task file has them, its ASSUMPTIONS and its STEPS
    (the same lines the first room's brief carries: an heir or a fix round must not lose them). `facts` keys: task, title, taskfile, check,
    acceptance, files, app, worktree, library (a `lib` room), assumptions, steps; or `text` alone for a room with no task file (a chat task); `kind` and `writes` (`taxonomy.task_values`): a task that does not write is a read-only room (`taxonomy.read_only_rule`)."""
    facts = facts or {}
    task = str(facts.get("task") or "").strip()
    if not task:
        text = _flat(facts.get("text") or facts.get("title"), TASK_TEXT_CHARS)
        return "TASK: %s" % (text or "continue the work in this tree.")
    title = _flat(facts.get("title") or task, 200)
    head = "TASK %s: %s." % (task, title.rstrip("."))
    if facts.get("taskfile"):
        head += " Task file: %s." % facts["taskfile"]
    read_only = facts.get("writes") is False
    lines = [head, _taxonomy.read_only_rule(facts.get("kind") or "research", task) if read_only else
             done_when(facts.get("check"), facts.get("acceptance"), facts.get("app") or "",
                       facts.get("worktree") or "", facts.get("check_expect") or "", facts.get("carried_from") or "")]
    if facts.get("library"):
        lines.append(consumers_rule())
    assumed = assumptions_line(facts.get("assumptions"))
    if assumed:
        lines.append(assumed)
    files = [str(f) for f in (facts.get("files") or []) if str(f).strip()]
    if read_only:
        files = [_taxonomy.report_path(task)]            # the one file a read-only room writes; the files the task names are to be read
    if files:
        lines.append(("FILES you may write: %s (the files the task names are for reading)" if read_only else "FILES: %s") % ", ".join(files))
    if text_list(facts.get("steps")):
        lines.append("STEPS OF THE TASK (check each against the branch before you do it):")
        lines += ["  %d. %s" % (n, runnable_text(s, facts.get("worktree") or "")) for n, s in enumerate(text_list(facts.get("steps")), 1)]
    lines.append("Plan file: %s." % plan_path(task))
    return "\n".join(lines)


def numbered(items):
    """`1. a` / `2. b` - one fix item per line, the shape every fix-round message uses."""
    out = []
    for item in items or ():
        text = " ".join(str(item or "").split())
        if text:
            out.append("%d. %s" % (len(out) + 1, text))
    return "\n".join(out)


def finding_item(finding):
    """One review finding as a fix line: `major src/a.ts:12 - what is wrong -> the fix`."""
    f = finding or {}
    sev = str(f.get("severity") or "").strip().lower() or "major"
    where = str(f.get("where") or "").strip()
    return " ".join(x for x in (sev, where, "-", _flat(f.get("what"), 400)) if x)


def fix_round_goal(block, items_text, round_no=0, max_rounds=0):
    """The whole fix-round goal (R9): the task block, this round's items only, one order line. Replaces the
    previous goal; earlier rounds live in `review_rounds_history`, never in this text."""
    if round_no and max_rounds and round_no <= max_rounds:
        head = "Round %d of %d. Fix these, nothing else:" % (round_no, max_rounds)
    elif round_no:
        head = "Round %d. Fix these, nothing else:" % round_no
    else:
        head = "Fix these, nothing else:"
    return "\n".join([block.strip(), "", head, str(items_text or "").strip(), "",
                      "Then run DONE WHEN, then call %s." % OUTCOME_TOOL_NAME])


# The hygiene and pre-review fix lines (R9): commands the git hook lets through.
def hygiene_item(kind, path, base=""):
    path = str(path or "").strip()
    if kind == "root_file":
        return "%s: new file at the project root. Delete it with `rm %s`; keep notes in %s/." % (path, path, PLAN_DIR)
    if kind == "mass_delete":
        return ("%s/: many files deleted outside the task. List them with `git diff --name-only --diff-filter=D "
                "%s -- %s`, then restore each one with `git show %s:<path> > <path>`."
                % (path, base or "<base>", path, base or "<base>"))
    if kind == "binary":
        return "%s: binary file over 1 MB. Delete it with `rm %s`." % (path, path)
    if kind == "secret":
        return ("%s: a key, token or password is written into the code. Remove the value and read it from the environment or the "
                "project's config instead, then commit. The merge squashes the branch, so a value no file holds any more never lands."
                % path)
    return "%s: generated or ignored file. Delete it with `rm %s`." % (path, path)


def deleted_test_item(path, base=""):
    return "%s: test deleted or emptied. Restore it: `git show %s:%s > %s`." % (path, base or "<base>", path, path)


def dependency_item(what):
    return ("%s. Remove it from the manifest, or call install_deps(app, worktree) so the lock file has it."
            % _flat(what, 200).rstrip("."))


__all__ = ["ACCEPTANCE_CHARS", "TIDY_RULE", "REPORT_FINISH", "REPORT_FIRST_RULE", "WORKER_FINISH", "WORKER_FIRST_RULE", "worker_finish", "worker_first_rule", "CARRIED_TEST_RULE", "CONSUMERS_RULE_GATED", "CONSUMERS_RULE_PENDING", "CONSUMERS_REVIEW_GATED", "CONSUMERS_REVIEW_PENDING", "consumers_gated", "consumers_review_rule", "consumers_rule", "MEASURE_RULE", "STAGE0_RULE", "OUTCOME_TOOL_NAME", "PLAN_DIR", "LEGACY_PLAN_DIR", "TASK_TEXT_CHARS", "WORKTREE_SLOT", "call_text",
           "check_calls", "check_tools", "deleted_test_item", "dependency_item", "done_when", "finding_item",
           "fix_round_goal", "hygiene_item", "is_plan_dir", "numbered", "plan_path", "task_block"]
