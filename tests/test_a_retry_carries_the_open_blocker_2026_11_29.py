"""The retry is told the last concrete unresolved blocker, and proves it before a review reads the branch.

The room audit of 2026-11-29 (studio-room-check-evidence) measured what a retry was TOLD against what it PROVED: an overlay
retry reached a full review cycle over broad green checks while the required caller the finding named had never been changed on
the new head - the next attempt was told nothing of what was still open, and nothing measured it. `review.carryblock` reads the
record for that blocker (the gate's own red reason, or the review's blocker finding) beside the one command that closes it -
the task's declared `check:`, never an invented one - and `review.start` holds a full review cycle until the rig's own run of
that command is green on the new head (`common.runverdict.acceptance_proven`, written by the runner, not by a room's claim).

What must NOT be carried: a room its own review approved, a red that is the base's own fault (`base_red`,
`check_base_broken`), a stage 0 (`check_expect: runs`: its check is red on purpose), a merge conflict with the base (a reconcile
round answers it, and no run of the task's check proves it), and a task that declares no check - no command is invented where the
record names none. A retry is still not a merge: the merge gate is untouched here.
"""
import conftest  # noqa: F401 - puts rigcore on the path

import rigcore.review.carryblock as carry
import rigcore.review.claim as claim
import rigcore.review.fixround as fixround

NEXT = "b" * 40
CHECK = "npx vitest run packages/core/src/__tests__/menu.spec.ts"
BLOCKER = {"severity": "blocker", "where": "src/a.ts:10", "file": "src/a.ts", "line": 10,
           "what": "the required caller still points at the old overlay"}


def _red(**extra):
    """A room whose own check is red on its head: the red gate a fix round answers."""
    row = {"check_cmd": CHECK, "check_green": False, "check_head": "a" * 40,
           "check_line": "menu.spec.ts: 2 failed", "check_excerpt": "FAIL menu.spec.ts"}
    row.update(extra)
    return row


def _proof(tested=NEXT, command=CHECK):
    return {"command": command, "requested_head": NEXT, "verdict": "green",
            "steps": [{"command": command, "tested_head": tested, "exit": 0, "verdict": "green"}]}


def test_the_record_names_the_blocker_and_the_one_check_that_closes_it():
    assert carry.blocker_of(_red()) == ("check: menu.spec.ts: 2 failed", CHECK)
    assert carry.blocker_of(_red(check_green=True, validate_ok=False, validate_line="src/a.ts:1: unused import"))[0] \
        == "validate: src/a.ts:1: unused import"
    suite = _red(check_green=True, test_green=False, test_line="3 failed", test_head="a" * 40)
    assert carry.blocker_of(suite) == ("run: 3 failed", CHECK)
    rejected = _red(check_green=True, review_verdict="changes",
                    review_findings=[{"severity": "minor", "what": "a nit"}, BLOCKER])
    what, check = carry.blocker_of(rejected)
    assert (what, check) == ("src/a.ts:10 - the required caller still points at the old overlay", CHECK), "a blocker finding outranks a minor one"
    assert carry.blocker_of(dict(rejected, review_verdict="ok")) == ("", ""), "an approval left nothing open"


def test_a_blocker_nothing_can_prove_is_never_carried_with_an_invented_command():
    assert carry.blocker_of({"review_verdict": "changes", "review_findings": [BLOCKER]}) == ("", ""), "no declared check: nothing invented"
    assert carry.blocker_of(_red(check_base_broken=True)) == ("", ""), "a base that does not load is not the room's blocker"
    assert carry.blocker_of(_red(base_red=True)) == ("", ""), "a red base is not the room's blocker"
    assert carry.blocker_of(_red(check_expect="runs")) == ("", ""), "stage 0: its red check is red on purpose"
    loaded = _red(check_expect="runs", check_red_cause="load_error")
    assert carry.blocker_of(loaded)[0] == "check: menu.spec.ts: 2 failed", "a test that does not load is a defect even at stage 0"
    conflict = _red(check_green=True, conflicts={"demo": {"key": "a" * 12 + ":" + "b" * 12, "files": ["src/a.ts"]}})
    assert carry.blocker_of(conflict) == ("", ""), "a merge with the base is a reconcile round, not a run of the check"
    overruled = _red(check_green=True, review_verdict="changes", review_findings=[BLOCKER], review_ok=True, review_overruled=True)
    assert carry.blocker_of(overruled) == ("", ""), "the owner overruled the review: its blocker is nobody's to carry"
    red_overruled = _red(review_ok=True, review_overruled=True)
    assert carry.blocker_of(red_overruled) == ("check: menu.spec.ts: 2 failed", CHECK), "but the gate's own red is still a blocker"
    assert carry.blocker_of({}) == ("", "")


def test_a_retry_is_told_the_blocker_and_the_command_that_proves_it():
    note = carry.acceptance_note(_red(check_green=True, review_verdict="changes", review_findings=[BLOCKER]))
    assert "the required caller still points at the old overlay" in note
    assert "run `%s`" % CHECK in note
    assert "a broad suite run does not stand for it" in note, "the broad suite is not the proof"
    assert carry.acceptance_note({}) == ""


def test_a_head_is_proven_only_by_the_rigs_own_green_run_of_that_check():
    row = _red(check_green=True, review_verdict="changes", review_findings=[BLOCKER])
    assert carry.unproven_on_head(row, NEXT) and carry.unproven_on_head(row, "a" * 40)
    assert not carry.unproven_on_head(row, ""), "no head named: nothing is waited for"
    assert not carry.unproven_on_head(dict(row, check_evidence=_proof(), check_head=NEXT, check_green=True), NEXT)
    assert carry.unproven_on_head(dict(row, check_evidence=_proof("a" * 40), check_head=NEXT, check_green=True), NEXT), "a green of an older head proves nothing"
    assert carry.unproven_on_head(dict(row, check_evidence=_proof(command="npm test"), check_head=NEXT, check_green=True), NEXT), "another command's green is not this check's"


def test_a_stage_zero_room_proves_the_checker_it_was_asked_to_make():
    stage0 = _red(check_green=True, check_expect="runs", review_verdict="changes", review_findings=[BLOCKER])
    assert carry.blocker_of(stage0)[0] == "src/a.ts:10 - the required caller still points at the old overlay", "its own review still names the blocker"
    assert carry.unproven_on_head(stage0, NEXT)
    ran = {"command": CHECK, "requested_head": NEXT, "verdict": "green",
           "steps": [{"command": CHECK, "tested_head": NEXT, "exit": 1, "verdict": "red"}]}
    assert not carry.unproven_on_head(dict(stage0, check_head=NEXT, check_evidence=ran), NEXT), "at stage 0 its own run of the command is the proof, red where red is expected"


def test_a_fix_round_carries_the_blocker_into_the_room():
    row = _red(check_green=True, review_verdict="changes", review_findings=[BLOCKER])
    note = fixround.review_fix_note(row)
    assert "the required caller still points at the old overlay" in note
    assert "run `%s`" % CHECK in note and note.rstrip().endswith("a broad suite run does not stand for it.")
    plain = fixround.review_fix_note({"review_verdict": "changes", "review_findings": [BLOCKER]})
    assert "the required caller" in plain and "run `" not in plain, "no declared check: the findings, and no invented command"


def test_a_refused_done_names_the_command_that_ends_the_refusal():
    text = claim.done_refusal_text(_red())
    assert "Your `done` was refused" in text and "run `%s`" % CHECK in text
    bare = claim.done_refusal_text({"test_green": False, "test_line": "1 failed"})
    assert "Your `done` was refused" in bare and "run `" not in bare


def test_the_dispatch_brief_carries_the_blocker_after_the_findings():
    import importlib
    brief = importlib.import_module("rigcore.panel.brief")
    row = _red(check_green=True, review_verdict="changes", review_findings=[BLOCKER])
    text = brief.carried_acceptance(row)
    assert text.startswith("\n\n") and "the required caller still points at the old overlay" in text
    assert "run `%s`" % CHECK in text, "the paragraph a dispatched retry reads after the carried findings"
    assert brief.carried_acceptance({}) == "" and brief.carried_acceptance(None) == ""