"""rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving.

Measured 2026-09-28: `rig-autodispatch`'s failure breaker tripped on `[pie-js-13 finished 0 commits;
poster-gen 0f9df87c status error (infra 503); pie-js-20 6e1e5425 status error, which later resumed and
ran]`. Only `pie-js-13` was a real failure - the other two were `status == "error"`, which `room_ended_
badly()` counted as "bad" with no check on *why* the room ended in error. The breaker then latched: it
stayed tripped even after `pie-js-20` resumed and ran, because nothing ever re-read the streak once
tripped.

Two fixes, tested here: `room_ended_badly()` no longer counts an infra-classified `error` against the
scheduler (shared with canvas-lane-follow's auto-resume via `infra_fault`, not copied); and the tripped
branch of `run()` re-judges the same 3 rooms every tick and clears itself once the streak is no longer
all-bad (`streak_all_bad()`, used at both the trip site and the re-check site).
"""
import types

import conftest

PRE_FIX_SHA = "b606103111ee28af85a1ee94620a8494a7ec9c32"


def _dispatched(*cids):
    return [{"cid": cid, "project": "demo", "task": "t-%s" % cid} for cid in cids]


def _room(status, merged=False, commits=0, calls=0, cid=""):
    return {"status": status, "merged": merged, "calls": calls, "cid": cid,
            "branch": "task/x" if commits or merged else ""}


def _fake_infra_fault(fault_cids):
    """A stand-in for the real `infra_fault` module: `.infra_fault(cid)` says `(True, code)` for cids in
    `fault_cids`, `(False, "")` for anything else - mirrors the shared module's own (bool, code) shape."""
    return types.SimpleNamespace(
        infra_fault=lambda cid: (True, "LLMServiceUnavailableError") if cid in fault_cids else (False, ""))


def test_room_ended_badly_does_not_count_an_infra_classified_error(autodispatch):
    autodispatch.infra_fault = _fake_infra_fault({"poster1"})
    bad, why = autodispatch.room_ended_badly("poster-gen", _room("error", cid="poster1"))
    assert bad is False
    assert "infra-classified" in why


def test_room_ended_badly_still_counts_a_project_caused_error(autodispatch):
    autodispatch.infra_fault = _fake_infra_fault(set())          # nothing is infra-classified
    bad, why = autodispatch.room_ended_badly("pie-js", _room("error", cid="pie1"))
    assert bad is True
    assert why == "status error"


def test_room_ended_badly_unchanged_when_infra_fault_module_is_absent(autodispatch):
    """A host without the shared module installed judges exactly as before - `infra_fault is None` must
    not itself crash or change the verdict."""
    autodispatch.infra_fault = None
    bad, why = autodispatch.room_ended_badly("pie-js", _room("error", cid="pie1"))
    assert bad is True
    assert why == "status error"


def test_streak_is_not_all_bad_when_two_of_three_are_infra_faults(autodispatch):
    """The exact 2026-09-28 shape: one real failure (finished, 0 commits) and two infra-classified
    errors. The breaker must not trip on this streak."""
    autodispatch.infra_fault = _fake_infra_fault({"poster1", "piejs20"})
    autodispatch.commits_ahead = lambda project, branch: 0
    rooms_by_cid = {
        "piejs13": _room("finished", commits=0),
        "poster1": _room("error", cid="poster1"),
        "piejs20": _room("error", cid="piejs20"),
    }
    judged = autodispatch.scheduler_failure_streak(
        _dispatched("piejs13", "poster1", "piejs20"), rooms_by_cid)
    assert len(judged) == 3
    assert not autodispatch.streak_all_bad(judged), (
        "2 of the 3 rooms are infra-classified, not project failures - the streak must not read as all bad")


def test_breaker_reeval_clears_once_a_room_in_the_streak_is_no_longer_bad(autodispatch):
    """The tripped-breaker re-check: the same 3 rooms judged again after one of the infra-error rooms
    resumed and is now running (no longer judged at all, since a busy room is skipped) - the streak that
    tripped it no longer qualifies as all-bad, so `run()`'s re-check must be willing to clear it."""
    autodispatch.infra_fault = _fake_infra_fault({"poster1"})
    autodispatch.commits_ahead = lambda project, branch: 0
    dispatched = _dispatched("piejs13", "poster1", "piejs20")

    # At trip time: all three read as bad (old rule - status==error always bad, no infra_fault wired yet).
    tripped_rooms = {
        "piejs13": _room("finished", commits=0),
        "poster1": _room("error"),                        # no cid at trip time in this scenario
        "piejs20": _room("error"),
    }
    autodispatch.infra_fault = None                        # matches "not classified yet" at the moment it tripped
    judged_at_trip = autodispatch.scheduler_failure_streak(dispatched, tripped_rooms)
    assert autodispatch.streak_all_bad(judged_at_trip)

    # Re-check, later: poster1 was auto-resumed and is now running (skipped, not judged), and piejs20 is
    # now infra-classified (the module was installed since).
    autodispatch.infra_fault = _fake_infra_fault({"piejs20"})
    rechecked_rooms = {
        "piejs13": _room("finished", commits=0),
        "poster1": _room("running"),
        "piejs20": _room("error", cid="piejs20"),
    }
    judged_recheck = autodispatch.scheduler_failure_streak(dispatched, rechecked_rooms)
    assert not autodispatch.streak_all_bad(judged_recheck), (
        "poster1 is busy (skipped) and piejs20 is now infra-classified - only piejs13 still judges bad, "
        "so the re-check must be willing to clear the breaker")


def test_pre_fix_room_ended_badly_counts_every_error_regardless_of_cause(tmp_path):
    """Proof (fail-before): the pre-fix `room_ended_badly()` at PRE_FIX_SHA has no `infra_fault` concept
    at all - every `status == "error"` room reads as bad, which is exactly how 2 of 3 false positives
    tripped the breaker on 2026-09-28."""
    old_src = conftest.git_show("%s:devtools-stacks/host-scripts/rig-autodispatch" % PRE_FIX_SHA)
    path = tmp_path / "rig-autodispatch-prefix"
    path.write_text(old_src, encoding="utf-8")
    state_dir = tmp_path / "autodispatch-state-prefix"
    state_dir.mkdir(exist_ok=True)
    module = conftest._load_module_from_path(
        str(path), "rig_autodispatch_prefix",
        {"AUTODISPATCH_STATE": str(state_dir), "AUTODISPATCH_MODE": "dry"})

    assert not hasattr(module, "infra_fault"), (
        "the pre-fix file should have no infra_fault concept at all - if this fails, the SHA no longer "
        "names the pre-fix commit")
    bad, why = module.room_ended_badly("poster-gen", _room("error", cid="poster1"))
    assert bad is True, (
        "expected the pre-fix room_ended_badly to count every status=='error' room as bad regardless of "
        "cause (the bug this task fixed) - got bad=False, so this proof no longer reproduces it")
    assert why == "status error"
