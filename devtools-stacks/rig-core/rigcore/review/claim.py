"""`rigcore.review.claim` - a room's own `outcome` claim: recorded, told once, and checked.

`capture_outcome` reads the room's outcome tool call, writes it on the goal row and says it once in the topic (`say_outcome`) - as a
claim, never as a decision. A `done` over a red or unmeasured run (`reject_done_over_bad_run`) or with an acceptance quote that is
not a test result (`quote_problem_of`) is refused once and the room is told what to do."""
import os

from rigcore import canvas as _canvas
from rigcore import git as _git
from rigcore import common as _common
from rigcore import mechtrail as _mech
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.i18n as _i18n
import rigcore.common.prompts as _prompts
import rigcore.common.settings as _settings
import rigcore.gate.check as _check
import rigcore.gate.readonly as _readonly
from rigcore import notify as _notify
from rigcore import outcome as _outcome
from rigcore import records as _records
import rigcore.review.carryblock as _carryblock
from rigcore import room as _room


# What a person sees in the topic for each state. The mark carries the distinction the task was
# written to make: `done` and `blocked` are both `finished` to `execution_status`, and both used to
# arrive in the topic looking identical.
OUTCOME_MARKS = {"done": "✅", "partial": "🟡", "blocked": "⛔", "wrong-task": "❓"}


def say_outcome(chat_id, thread, state, quote, notes):
    """Put a room's claim in the topic a person is actually watching.

    Said once per claim - the caller gates on the goal row, which survives a restart - and said as a
    claim, not as a verdict: `rig-panel-34`'s principle worth not breaking is that the room reports,
    the rig records, and a person decides. Nothing here closes a task or moves a file.
    """
    if not chat_id:
        return
    text = _i18n.t("review.reviewer.outcome_said", mark=OUTCOME_MARKS.get(state, "ℹ️"), state=state)
    if notes:
        text += _common.NL + str(notes)[:700]
    if quote:
        text += _common.NL + _common.NL + _i18n.t("review.reviewer.outcome_basis", quote=str(quote)[:700])
    text += (_common.NL + _common.NL + _i18n.t("review.reviewer.outcome_claim_note"))
    try:
        _notify.say2(chat_id, thread, text)
    except Exception as e:                                       # noqa: BLE001
        _common.log("outcome:", "could not post to the topic: %s" % str(e)[:110])


def done_refusal_text(row):
    """The fix item a refused `done` gets (R9): what the run said, in English, the two ways out, and the one check that
    proves the still-open blocker on this head (`review.carryblock.acceptance_note`) when the record names it."""
    row = row or {}
    line = " ".join(str(row.get("test_line") or row.get("test_unmeasured") or "").split())[:200]
    if row.get("test_green") is False:
        problem = "the last run is red (%s)" % (line or "no details")
    elif row.get("outcome_quote_problem") and not _outcome.run_problem(row):
        problem = "your acceptance_quote is not a test result - copy it from the output of one of the DONE WHEN calls"
    else:
        problem = "the last run did not reach the task's package (%s)" % (line or "no details")
    text = _prompts.numbered(["Your `done` was refused: %s. Make DONE WHEN green, or call %s with state=partial."
                             % (problem, _prompts.OUTCOME_TOOL_NAME)])
    # studio-room-check-evidence (2026-11-29): a refused `done` also names the one check that ends the refusal, so a room that
    # offers a broad green suite next reads what it still has to prove (`review.carryblock`).
    carried = _carryblock.acceptance_note(row)
    if carried:
        text += _common.NL + _common.NL + carried
    return text


TERMINAL_SETTING = "rooms.done_refusal_terminal"
REFUSED_KEY = "outcome_refused"          # goal record: the claim (state, notes, quote) a refusal ended as `partial`; the same claim read again is not judged again


def claim_key(state, notes, quote):
    """One string for a room's claim, what `REFUSED_KEY` holds."""
    return "%s|%s|%s" % (state, str(notes)[:80], str(quote or "")[:80])


def end_done_refused(row, problem, key):
    """A refused `done` ends the room as `partial` (`rooms.done_refusal_terminal`), in place: the claim is kept (`outcome_claimed`), the note says why, and what
    follows is `cause.decide_end`'s by the gate (a fix round, the next rung, a wait or the owner) - the room is not asked to try again, a retry of the same
    room is what 52 refused rounds were (docs/research/2026-11-03-room-efficiency-plan.md, step 3)."""
    row["outcome_claimed"] = "done"
    row["outcome"] = "partial"
    row["outcome_note"] = _i18n.t("review.reviewer.done_refused_note", problem=problem)[:400]
    row[REFUSED_KEY] = key
    return row


def reject_done_over_bad_run(cid, key=""):
    """A `done` over a red or unmeasured last run is not accepted. With `rooms.done_refusal_terminal` (default on) one refusal ends the room as `partial`
    (`end_done_refused`) and nothing is sent to it; off, the room is told once and the round counts on its own counter (`done_refused_rounds`; it is no failure
    of the review loop's). `merge_allowed` says why either way (`policy.room_outcome_blocks`). `key`: the claim as `claim_key` names it. Returns the problem text,
    "" when there is none or it was told before."""
    row = _records.recall_goal(cid) or {}
    read_only = bool(_readonly.read_only_task_kind(cid, row))            # a report-only room's `done` is backed by its report (`gate.readonly`), not by a run
    head = _git.row_head(cid, row)
    problem = _outcome.done_claim_problem(row, head, read_only=True) if read_only else _outcome.done_claim_problem(row, head)
    terminal = bool(_settings.get(TERMINAL_SETTING))
    if not problem or (not terminal and row.get("outcome_rejected") == problem):       # terminal: a new claim over the same red run is a new refusal
        return ""
    if _outcome.quote_only(row, head) and _check.declared_check(cid, row) and not read_only:
        # no run of this head is red and the rig has not measured it yet: the task's check is the proof of a `done`, never a literal quote. The gate measures
        # it on its own pass (`done_claim_code` NO_RUN) - a red or unrunnable check refuses the merge there; the room is not ended `partial` over words.
        row["outcome_quote_deferred"] = _i18n.t("review.reviewer.quote_deferred", problem=problem)[:300]
        _records.save_goal(cid, row)
        _mech.fire(_mech.EVIDENCE_DONE, cid, "done kept on the rig's own run of the check: %s" % problem[:120], stamp_record=False)     # `outcome_quote_deferred` is the record's own stamp
        _check.measure_in_background(cid, head)
        _common.log("outcome:", "%s: done kept - its quote is not found (%s), the rig measures the check on the head instead" % (str(cid)[:8], problem[:100]))
        return ""
    row["outcome_rejected"] = problem
    if terminal:
        end_done_refused(row, problem, key)
        _records.save_goal(cid, row)
        try:
            _notify.card_note(cid, _i18n.t("review.reviewer.done_refused_partial", problem=problem))
        except Exception:                                        # noqa: BLE001
            pass
        _common.log("outcome:", "%s: done refused - the room ends partial: %s" % (str(cid)[:8], problem))
        return problem
    if not _fixbudget.spent(row, "done_refused"):
        if _room.deliver_review(cid, row.get("branch"), done_refusal_text(row)):
            _fixbudget.bump(row, "done_refused")
    _records.save_goal(cid, row)
    try:
        _notify.card_note(cid, _i18n.t("review.reviewer.done_rejected", problem=problem))
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("outcome:", "%s: done rejected - %s" % (str(cid)[:8], problem))
    return problem


# The untouched log of an output the cap cut is a file (`obs_trim.trim`: "full output saved to <path>"): the room sees `/sk-raw/...`, the rig host holds the same
# directory as `/var/lib/rig/sk-raw`. A quote the cap cut out of the observation is in that file.
RAW_ROOTS = ("/sk-raw/", "/var/lib/rig/sk-raw/")
RAW_READ_MAX = 8 * 1024 * 1024
RAW_FILES_MAX = 12


def raw_log_texts(paths):
    """The text of the saved full logs among `paths` that can be read: only files whose REAL path (symlinks resolved) is under `RAW_ROOTS`, never a `..`
    path; the same file name under the other root when the path is the room's view of it; the newest `RAW_FILES_MAX` of them; the LAST `RAW_READ_MAX`
    bytes of each (a run's summary is at its end). An unreadable one is skipped: the observation alone is judged."""
    roots = [os.path.realpath(r.rstrip("/")) + os.sep for r in RAW_ROOTS]
    out = []
    for path in list(paths or ())[-RAW_FILES_MAX:]:
        path = str(path)
        root = next((r for r in RAW_ROOTS if path.startswith(r)), "")
        if not root or ".." in path:
            continue
        for candidate in [path] + [other + path[len(root):] for other in RAW_ROOTS if other != root]:
            real = os.path.realpath(candidate)
            if not any(real.startswith(r) for r in roots):
                continue
            try:
                with open(real, "rb") as handle:
                    size = os.fstat(handle.fileno()).st_size
                    if size > RAW_READ_MAX:
                        handle.seek(size - RAW_READ_MAX)
                    out.append(handle.read(RAW_READ_MAX).decode("utf-8", "replace"))
                break
            except OSError:
                continue
    return out


def quote_problem_of(cid, state, quote):
    """Why a `done`'s acceptance_quote is not a result ("" when it is, or the outcome is not `done`): checked against what the
    room's own tool calls printed, or the bridge's own green run line of the same head (`outcome.measured_run_text`). When the outputs cannot be
    read, only the "would pass" rule applies."""
    if state != "done":
        return ""
    if _outcome.report_only(_records.recall_goal(cid) or {}):
        return ""                                                # a report-only room quotes its report's heading, which no tool printed: `gate.readonly` reads the report itself
    try:
        events = _canvas.fetch_events(cid, kinds=["ObservationEvent"], limit=400)
        haystack = _outcome.tool_output_text(events, raw_log_texts(_outcome.raw_log_paths(events)))
    except Exception:                                            # noqa: BLE001
        haystack = None
    if haystack is not None:
        row = _records.recall_goal(cid) or {}
        haystack = "%s %s" % (haystack, _outcome.measured_run_text(row, _git.row_head(cid, row)))
    return _outcome.quote_problem(quote, haystack or None)


def capture_outcome(cid, chat_id=None, thread=None):
    """Read a room's own outcome call, record it, and say it once where it can be seen.

    Written into the goal row, which is what `save_goal` mirrors into the conversation's `tags` - so
    the outcome arrives beside `branch`, `merged` and `testgreen` rather than in a store of its own.
    Same shape as `review-server`'s `record_outcome()`: the room's **own event stream** is the
    source, not any goal-record mirror, so a room whose row was lost still reports correctly.

    `chat_id`/`thread` are optional so that a caller with no binding in hand (a sweep, a test) still
    records; with them, the claim also reaches the topic. Returns the (state, quote, notes) that was
    found, or None.

    rig-bridge-37: this function had no caller at all from the day it was written until the day this
    docstring was. See the module docstring of `rig/bridge-outcome-reaches-the-topic.py` for the
    guard collision that dropped it.
    """
    try:
        evs = _canvas.oh_get("/conversations/%s/events/search" % _canvas.events_target(cid), limit=40,
                     sort_order="TIMESTAMP_DESC") or {}
        items = evs.get("items") if isinstance(evs, dict) else evs
        for ev in (items or []):
            got = _outcome.outcome_tool_call(ev)
            if not got:
                continue
            state, quote, notes = got
            row = _records.recall_goal(cid) or {}
            # The said-marker lives in the row rather than in memory so that a restart does not
            # repeat the notice, and is not in TAG_FIELDS so it never reaches the conversation tags.
            said = row.get("outcome_said") or ""
            fresh = "%s|%s" % (state, str(notes)[:80])
            if row.get(REFUSED_KEY) == claim_key(state, notes, quote):
                return got               # a done the rig refused and ended as partial: not read as a new claim on every poll
            if (row.get("outcome") == state and row.get("outcome_note") == notes and said == fresh
                    and str(row.get("outcome_quote") or "") == str(quote or "")):      # a corrected quote is judged again
                return got               # already recorded and already told; do not rewrite tags every poll
            row["outcome"] = state
            row["outcome_note"] = notes
            if quote:
                row["outcome_quote"] = quote
            row["outcome_quote_problem"] = quote_problem_of(cid, state, quote)
            tell = said != fresh
            row["outcome_said"] = fresh
            _records.save_goal(cid, row)          # -> tags_mirror -> conversation tags
            _common.log("outcome:", "%s said: %s" % (str(cid)[:8], state))
            if tell:
                say_outcome(chat_id, thread, state, quote, notes)
            reject_done_over_bad_run(cid, claim_key(state, notes, quote))
            return got
    except Exception as e:                                       # noqa: BLE001
        _common.log("outcome:", "could not be read: %s" % str(e)[:110])
    return None


__all__ = ['OUTCOME_MARKS', 'REFUSED_KEY', 'TERMINAL_SETTING', 'capture_outcome', 'claim_key', 'end_done_refused', 'done_refusal_text', 'quote_problem_of', 'reject_done_over_bad_run', 'say_outcome']
