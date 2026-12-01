"""`rigcore.review.carryblock` - the last concrete unresolved blocker of an attempt, and the one check that closes it.

The room audit of 2026-11-29 measured what a retry was TOLD against what it PROVED: a retry reached a full review cycle
over broad green checks while the blocker that ended the earlier attempt - the required caller a finding named, the gate's
own red line - had never been measured on the new head. The evidence half lives in `gate.check` (`check_evidence`, written
by the runner's own run) and `common.runverdict.acceptance_proven`; this module names what is still open and which check
closes it, and it invents no command where the record names none.

Pure rules, no I/O: a goal record in, text out. Readers: `review.start` (no full review cycle on a head where a carried
blocker is unproven), `review.fixround` and `review.redgate` (the retry's own note), `review.claim` (a refused `done`) and
`panel.worktrees` / `panel.dispatching` (a fresh attempt's brief). None of them replaces the merge gate: a proven blocker
lets a READER look, and only the merge gate lets a branch land.
"""
import rigcore.common.cause as _cause
import rigcore.common.parked as _parked
import rigcore.common.runverdict as _runverdict
from rigcore import findings as _findings

PROVEN_BY_CHECK = ("validate", "check", "run")    # the `cause.red_gate_reason` sources a run of the task's check can answer; `base` is a merge, not a run
WHAT_CHARS = 200                                  # a blocker line longer than this is cut: the note is a line, not a log
CHECK_CHARS = 300


def _one_line(text, chars=WHAT_CHARS):
    return " ".join(str(text or "").split())[:chars]


def blocker_of(row):
    """`(what, check)`: the last concrete unresolved blocker the record still carries, and the acceptance check that proves it.

    `("", "")` when there is nothing concrete to carry: a room its own review approved or overruled (`review_ok`: the
    owner's overrule leaves the verdict word `changes` on the record and sets that flag, so a human decision is never carried
    as an open blocker), a room whose red is the base's own fault (`base_red`, `check_base_broken`: the base owner answers
    those, never the room), a merge conflict with the base (a reconcile round answers it, and no run of the task's check
    proves it) and a task that declares no check - no command is invented for a blocker nothing in the record can prove.
    A stage 0 is not exempted wholesale: its by-design red is filtered out by `red_gate_reason` already, a load error of
    its check is a real defect even there, and `runverdict.acceptance_proven` accepts its own attested run of the command
    (red where red is expected) as the proof on the head.

    `check` is the declared `check:` of the task as the gate read it onto the record (`gate.check.declared_check`): the
    targeted acceptance check, measured by the rig itself on the branch head, never a broad suite standing in for it."""
    row = row or {}
    check = _one_line(row.get("check_cmd"), CHECK_CHARS)
    if not check or row.get("check_base_broken") or row.get("base_red"):
        return "", ""
    what = ""
    for reason in _cause.red_gate_reason(row):
        source, line = tuple(reason[:2])
        if source in PROVEN_BY_CHECK and _one_line(line):
            what = "%s: %s" % (source, _one_line(line))
            break
    if not what and _parked.rejected_by_review(row) and not row.get("review_ok"):
        for severity in _findings.BLOCKING:
            for item in _findings.unapplied(row.get("review_findings") or []):
                if _findings.sev_key(item) == severity and _one_line(item.get("what"), 160):
                    what = "%s - %s" % (_one_line(item.get("where"), 60) or "the diff", _one_line(item.get("what"), 160))
                    break
            if what:
                break
    return (what, check) if what else ("", "")


def unproven_on_head(row, head):
    """True while the blocker `blocker_of` names must still be PROVEN on `head`: its acceptance check has no runner-attested
    green measurement of that head (`common.runverdict.acceptance_proven` - the gate's own run of the declared check, with the
    head the runner verified, not a room's quote of one, and not a broad suite). No blocker, no check that could prove it, or
    no head named: False - nothing is waited for and nothing is invented."""
    what, check = blocker_of(row)
    if not what or not check or not head:
        return False
    return not _runverdict.acceptance_proven(row, head)


def acceptance_note(row):
    """The model-facing paragraph a retry is told beside the blocker: the check that proves it, and that the rig measures that
    command itself on the head. "" when there is no blocker or no check that could prove it."""
    what, check = blocker_of(row)
    if not what or not check:
        return ""
    return ("The last attempt of this task left this unresolved: %s\nProve it on this branch before you finish: run `%s` and "
            "make it green. The rig measures that command itself on your head; a broad suite run does not stand for it."
            % (what[:WHAT_CHARS], check[:CHECK_CHARS]))


__all__ = ["PROVEN_BY_CHECK", "acceptance_note", "blocker_of", "unproven_on_head"]