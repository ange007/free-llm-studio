"""`rigcore.outcome` - the outcome tool's schema and the "## Outcome" section renderer (design section
4.2, step 05: moved together with merge.finish because `BRIDGE_SRC` and the outcome spec leaving
bridge.py have to land in the same commit, or every panel dispatch reports "bridge declares no
outcome tool"). HOST_SAFE (design section 3.2): review-server imports this directly from step 31 on,
in place of its own verbatim OUTCOME_COPY block - depends on nothing still living only in bridge.py's
own globals, and never assumes a container-only path or URL."""
import json
import re
import time

import rigcore.common.i18n as _i18n
import rigcore.common.mergecode as _code
import rigcore.common.prompts as _prompts
import rigcore.common.runverdict as _runverdict
import rigcore.common.text as _text


# rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: `render_outcome_section()` and
# `_task_close_move_commands()` are a lightweight, dependency-free duplicate of `review-server`'s own
# functions of the same names - the two files do not share a module (`review-server` runs on the host
# and drives git with `subprocess`; this one runs in the sandbox and drives it with `oh_post` bash) so
# each keeps its own copy, same fields, same rendering, so a task closed by either path reads the same
# way. Whichever of `git_finish_branch()` (here) or `close_task_on_verdict()` (review-server) actually
# moves the file first wins - the other finds it already gone and does nothing.
OUTCOME_MARKER = "## Outcome (rig,"


def render_outcome_section(fields):
    """The `## Outcome (rig, <date>)` section appended to a task file the moment it closes. See
    `review-server`'s function of the same name for the full rationale - kept in step by hand."""
    fields = fields or {}
    date = str(fields.get("closed_at") or time.strftime("%Y-%m-%d"))
    lines = ["", "%s %s)" % (OUTCOME_MARKER, date), ""]
    lines.append("- how: %s" % (fields.get("how") or "closed"))
    if fields.get("merged_sha"):
        lines.append("- merged commit: `%s` into `%s`"
                     % (str(fields["merged_sha"])[:12], fields.get("target_branch") or "?"))
    rooms = [str(r) for r in (fields.get("rooms") or []) if r]
    if rooms:
        lines.append("- rooms: " + ", ".join("`%s`" % r[:8] for r in rooms))
    if fields.get("diffstat"):
        lines.append("- diff: %s" % str(fields["diffstat"]).strip())
    if fields.get("test_summary"):
        lines.append("- tests: %s" % str(fields["test_summary"]).strip())
    if fields.get("review_verdict"):
        rv = str(fields["review_verdict"]).strip()
        if fields.get("reviewer"):
            rv += " (reviewer: %s)" % fields["reviewer"]
        lines.append("- review: %s" % rv)
    note = _text._trim_note(fields.get("closing_note"))
    if note:
        lines.append("")
        lines.append(note)
    return ("\n".join(lines)).rstrip("\n") + "\n"


# What a worker room concluded, as data rather than as prose. `submit_review_v1` below is the same idea
# for reviewers and has worked since it was written; a worker room had no equivalent, so "done" was
# reconstructed afterwards from a status string, a `- [ ]` grep and a file's mtime - three mechanisms the
# bridge's own comments already distrust.
#
# rig-prompts-2026-10-04-done-when-names-a-check-the-room-cannot-run: v2 defines `done` by the DONE WHEN calls
# and says that `done` over a red run is refused. The canvas registers client tools globally **by name**, so a
# changed schema is a new name; v1 stays in OUTCOME_TOOL_NAMES so rooms created before v2 are still read.
OUTCOME_TOOL = _prompts.OUTCOME_TOOL_NAME
OUTCOME_TOOL_NAMES = (OUTCOME_TOOL, "submit_task_outcome_v1")
OUTCOME_TOOL_SPEC = {
    "name": OUTCOME_TOOL,
    "description": (
        "Call once, as your last action, also when you did not finish. Only these fields are read. "
        "`done` over a red or unmeasured run is refused and counts as a failed round."),
    "parameters": {
        "type": "object",
        "properties": {
            "state": {
                "type": "string",
                "enum": ["done", "partial", "blocked", "wrong-task"],
                "description": (
                    "done - every DONE WHEN call is green on your last run. "
                    "partial - some work is in the tree, DONE WHEN is not green. "
                    "blocked - you cannot go on: a missing tool, a refused command, a broken environment, "
                    "or two different attempts failed. "
                    "wrong-task - the task file is missing or asks for something else."),
            },
            "acceptance_quote": {
                "type": "string",
                "description": "For done: paste the last DONE WHEN result line. Otherwise leave it empty.",
            },
            "notes": {
                "type": "string",
                "description": "One or two sentences: what changed, what is left.",
            },
        },
        "required": ["state"],
    },
}
OUTCOME_STATES = ("done", "partial", "blocked", "wrong-task")


def outcome_tool_call(ev):
    """(state, acceptance_quote, notes) from a worker room's outcome call, or None.

    Matched against the whole tuple of names, never one string: see the comment on OUTCOME_TOOL_NAMES.
    The argument shape mirrors `review_tool_call` - the canvas sometimes puts the arguments on `action`
    and sometimes leaves them as a JSON string on `tool_call`.
    """
    if (ev.get("tool_name") or "") not in OUTCOME_TOOL_NAMES or ev.get("kind") != "ActionEvent":
        return None
    args = ev.get("action") or {}
    if not args.get("state"):
        try:
            args = json.loads((ev.get("tool_call") or {}).get("arguments") or "{}")
        except Exception:                                        # noqa: BLE001
            args = {}
    state = str(args.get("state") or "").strip().lower()
    if state not in OUTCOME_STATES:
        return None
    return state, str(args.get("acceptance_quote") or "")[:600], str(args.get("notes") or "")[:600]


# a-re-dispatched-task-inherits-the-broken-branch (rig-bridge-2026-09-30): pure rules, no I/O, so the merge
# gate (rigcore.merge.policy) and the host's dispatch (review-server) read the same words.
NOT_REACHED = "не дійшов прогін"
BAD_OUTCOMES = ("partial", "blocked", "wrong-task")


def run_failed_count(line, green=None):
    """Failed tests named by a run summary ("Tests: 6 failed, 301 passed"); 0 for a green run with no
    such count; None when the run cannot be read (an unmeasured round is never called worse by tests)."""
    m = re.search(r"(\d+)\s+failed", str(line or ""), re.I)
    if m:
        return int(m.group(1))
    return 0 if green is True else None


def run_problem(row):
    """Why the last measured run cannot back a "done": "" when it can (or there is no run to judge).
    Red (`test_green` False), or a summary saying the task's own package was never reached. A record
    with no run at all is not judged here - a docs-only branch has none, `merge_allowed` decides that.
    A run red only where the dispatch base is red too was recorded by the gate as `test_green` True with
    `test_vs_base` saying so (`gate.tests.base_red_line`): no new failure, so it backs a `done`."""
    row = row or {}
    line = " ".join(str(row.get("test_line") or "").split())[:200]
    # Stage 0 ("make the check", `check_expect: runs`): its new test is red on purpose, and the gate has measured that
    # it ran and reported tests - a red suite is then the work, not a reason to refuse the room's `done`.
    expected_red = row.get("check_expect") == "runs" and row.get("check_green") is True
    if row.get("test_green") is False and not expected_red:
        return _i18n.t("outcome.run_red", line=line or _i18n.t("outcome.no_details"))
    if NOT_REACHED in line:
        return _i18n.t("outcome.run_unmeasured", line=line)
    # The bridge files "the run stopped on another package first" under `test_unmeasured`, not in the summary
    # line: room bae59ec2 (2026-09-30) said `done` with no test_line and this field set, and was continued.
    unmeasured = " ".join(str(row.get("test_unmeasured") or "").split())[:200]
    if not line and NOT_REACHED in unmeasured:
        return _i18n.t("outcome.run_unmeasured", line=unmeasured)
    return ""


_UNRUN = re.compile(r"\b(would|should|will)\s+(all\s+)?(pass|be\s+green)\b", re.I)


_ANSI = re.compile(r"(?:\x1b|\\u001b|\\x1b|\\033)\[[0-9;]*[A-Za-z]")


def squash(text):
    """A text as it is compared with a quote: colour codes (raw ESC, or the escaped `\\u001b[..m` of a JSON string) gone, literal
    `\\n` / `\\t` read as whitespace, whitespace collapsed, case folded."""
    flat = _ANSI.sub("", str(text or ""))
    flat = re.sub(r"\\+[nrt]", " ", flat)
    return " ".join(flat.split()).casefold()


def _strings(node, out):
    if isinstance(node, str):
        head = node.lstrip()[:1]
        if head in ("{", "[") and len(node) > 1:             # an MCP tool result: one JSON text block, strings inside it
            try:
                _strings(json.loads(node), out)
                return
            except ValueError:
                pass
        out.append(node)
    elif isinstance(node, dict):
        for value in node.values():
            _strings(value, out)
    elif isinstance(node, list):
        for value in node:
            _strings(value, out)


def tool_output_text(events):
    """All the text the room's tool observations carried, whitespace collapsed (the haystack for `quote_problem`)."""
    found = []
    for ev in events or []:
        if isinstance(ev, dict) and ev.get("kind") == "ObservationEvent":
            _strings(ev.get("observation"), found)
    return squash(" ".join(found))


def measured_run_text(row, head):
    """The lines of the bridge's OWN green runs of `head` on a goal record (`test_line`, `check_line`), squashed: a place a `done`'s acceptance quote
    may come from beside the room's tool outputs (2026-11-08: four good `done`s were refused over a quote the bridge's green run of that head
    carries). A red run, one of another head or an unmeasured one adds nothing (`common.runverdict`)."""
    row = row or {}
    lines = [row.get(line) for line, verdict in (("test_line", _runverdict.suite_verdict), ("check_line", _runverdict.task_check_verdict))
             if verdict(row, head)[0] == _runverdict.GREEN]
    return squash(" ".join(str(line) for line in lines if line))


def quote_problem(quote, haystack):
    """Why a `done`'s acceptance_quote is not a result ("" when it is, or there is nothing to check): it is not in any output of
    the room's own tool calls (`haystack`, from `tool_output_text`), or it promises a pass ("would pass") that no output shows.
    Room 528d0de5 said done with "Tests would pass" and ran nothing. A quote found in the outputs is a result whatever its words
    (a test named "should pass for a valid email" is copied verbatim). `haystack` None = the outputs could not be read: only the
    "would pass" rule applies. An empty quote is not judged here."""
    flat = " ".join(str(quote or "").split()).strip("`'\" ")
    if not flat:
        return ""
    if haystack is None:
        return _i18n.t("outcome.quote_unrun", quote=flat[:120]) if _UNRUN.search(flat) else ""
    hay = squash(haystack)
    parts = [squash(p).strip("`'\" ") for p in re.split(r"\.\.\.|…", flat)]
    if all(len(p) < 6 or p in hay for p in parts):
        return ""
    return _i18n.t("outcome.quote_unrun" if _UNRUN.search(flat) else "outcome.quote_not_in_output", quote=flat[:120])


def done_claim_problem(row, head=None):
    """The reason an outcome of `done` is not accepted ("" when it is, or the outcome is not `done`). `head`: the branch's current head
    (see `gate_green`)."""
    if str((row or {}).get("outcome") or "").strip().lower() != "done":
        return ""
    return run_problem(row) or ("" if gate_green(row, head) else str((row or {}).get("outcome_quote_problem") or ""))


def done_claim_code(row, head=None):
    """The gate code of a `done` that `done_claim_problem` refuses: `red` when the run is red (a stage 0's red on purpose aside) or the gate's own run
    (the task's check when it has one, else the suite) is red AT `head`; else `no_run` - no green run of this head backs it yet, and the rig measures
    that itself. Never `blocked`: that is a room saying it did not solve the task (2026-11-03: 31 `done` rooms over a red suite were coded blocked)."""
    row = row or {}
    expected_red = row.get("check_expect") == "runs" and row.get("check_green") is True
    verdict = _runverdict.task_check_verdict if row.get("check_cmd") else _runverdict.suite_verdict
    red = (row.get("test_green") is False and not expected_red) or verdict(row, head)[0] == _runverdict.RED
    return _code.RED if red else _code.NO_RUN


def gate_green(row, head=None):
    """Whether the gate's own run is green FOR `head`, the branch's current head (the task's check when it has one, else the test run): a
    quote that cannot be matched to the room's outputs does not outweigh that. A green counts for the head it measured and no other
    (`common.runverdict`); a caller that does not know the head gets False - a run cannot vouch for a head nobody named."""
    row = row or {}
    verdict = _runverdict.task_check_verdict if row.get("check_cmd") else _runverdict.suite_verdict
    return verdict(row, head)[0] == _runverdict.GREEN


def attempt_ended_badly(row, failure=None, head=None):
    """Why an earlier room's attempt must not be continued ("" = it may be): it said partial / blocked /
    wrong-task, it said `done` over a red or unmeasured run, or room-failures holds an unresolved record
    for it (`failure`). Positive evidence only - a record with none of these is a good attempt. `head`: the attempt
    branch's current head (`gate_green`)."""
    row = row or {}
    state = str(row.get("outcome") or "").strip().lower()
    if state in BAD_OUTCOMES:
        return _i18n.t("outcome.room_said", state=state)
    problem = done_claim_problem(row, head)
    if problem:
        return _i18n.t("outcome.done_over_bad_run", problem=problem)
    if failure:
        return "room-failures: %s" % (",".join(str(x) for x in (failure.get("reasons") or failure.get("classes") or []))
                                      or str(failure.get("key") or _i18n.t("outcome.record_exists")))
    return ""


def _fails(n):
    return _i18n.t("outcome.unmeasured") if n is None else _i18n.t("outcome.n_red", n=n)


def choose_base(target, tip, best, why):
    """Where a re-dispatched task's new room starts: {"ref", "kind", "line"}. `target` is the project's
    working branch; `tip` = {"failed": n|None} is the old branch's head run; `best` = {"ref", "sha",
    "failed": n|None} is the old room's `refs/rig/best/<cid>`, or None. The checkpoint is taken only when
    its run was measured and strictly better than the tip's (an unmeasured tip is worse than any measured
    checkpoint); otherwise the target. Never the failed tip. `line` is the card's text."""
    tip_failed = (tip or {}).get("failed")
    best_failed = (best or {}).get("failed")
    if best and best.get("ref") and best_failed is not None and (tip_failed is None or best_failed < tip_failed):
        return {"ref": best["ref"], "kind": "best",
                "line": _i18n.t("outcome.base_best", ref=str(best.get("sha") or best["ref"])[:12], why=why,
                                best=_fails(best_failed), tip=_fails(tip_failed))}
    return {"ref": target, "kind": "target",
            "line": _i18n.t("outcome.base_target", target=target, why=why,
                            note="" if not best else _i18n.t("outcome.base_target_note", best=_fails(best_failed),
                                                             tip=_fails(tip_failed)))}


__all__ = ['BAD_OUTCOMES', 'NOT_REACHED', 'attempt_ended_badly', 'choose_base', 'done_claim_code', 'measured_run_text', 'done_claim_problem', 'run_failed_count', 'run_problem', 'OUTCOME_MARKER', 'OUTCOME_STATES', 'OUTCOME_TOOL', 'OUTCOME_TOOL_NAMES', 'OUTCOME_TOOL_SPEC', 'outcome_tool_call', 'render_outcome_section']
