"""rig-canvas-2026-09-29-a-canvas-restart-leaves-every-running-room-paused-for-hours.

Measured 2026-09-29: agent-canvas was recreated at 04:26:39 UTC (docker `State.StartedAt`,
`RestartCount` 0) - most likely by an `oh-provision` run - and the four rooms running under it at that
moment (aa43442d/kontrl-tariff-34, 819c0fc8/pie-js-04, 53e766fa/foundation-test-13,
479478ed/vicus-prod-47) were all left `paused` by OpenHands. Nothing resumed them for up to 6 hours;
the operator did three by hand at ~13:45 UTC, and the fourth (479478ed) was by then superseded by
8d7a5ef7, which continues vicus-prod-47's own branch.

`resume_held_rooms()` only ever fires from the "a systemic lane pause just lifted" branch, which never
happened this night. `resume_infra_error_rooms()` only looks at rooms in `error`, never `paused`.
Neither one distinguishes a room the canvas itself interrupted from one a person stopped on purpose -
this is the gap `resume_canvas_restart_paused_rooms()` (new) closes.
"""
import time
import types

import conftest
from rigcore.common import hoststop

PRE_FIX_SHA = "640a4d26d471bbc7e665628a863d65be9b6d183a"

NOW = 1_800_000_000            # an arbitrary, fixed "now" so every test's timestamps are exact and stable
ISO = "%Y-%m-%dT%H:%M:%SZ"


def _iso(epoch):
    return time.strftime(ISO, time.gmtime(epoch))


def _room(cid, status="paused", task="t1", updated=NOW, created=NOW - 3600):
    return {"id": cid, "execution_status": status, "tags": {"task": task},
            "updated_at": _iso(updated), "created_at": _iso(created)}


def _guard(usable=("code",), unfit=False, paused_until=0):
    return {"usable_lanes": list(usable), "recommended_unfit": unfit, "paused_until": paused_until}


def _starts(module, started_at):
    """The canvas starts on record are `rigcore.common.hoststop`'s (2026-11-02): this module's copy reads `started_at` (none for None)."""
    known = [] if started_at is None else [started_at]
    module._hoststop = types.SimpleNamespace(starts=lambda: known, start_near=lambda when: hoststop.start_near(when, known))


def _wire(module, tmp_path, rooms, started_at=NOW, actions_lines=()):
    module.req = lambda path, method="GET", body=None: {"items": rooms}
    _starts(module, started_at)
    module.tell = lambda text, room="": None
    module.ACTIONS_LOG = str(tmp_path / "actions.log")
    with open(module.ACTIONS_LOG, "w", encoding="utf-8") as fh:
        fh.write("\n".join(actions_lines) + ("\n" if actions_lines else ""))


def test_resumes_a_room_paused_around_the_canvas_start(canvas_lane_follow, tmp_path):
    module = canvas_lane_follow
    cid = "aa43442dxxxx"
    _wire(module, tmp_path, [_room(cid, task="kontrl-tariff-34", updated=NOW)], started_at=NOW)
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}

    started = module.resume_canvas_restart_paused_rooms(_guard(), {})

    assert run_calls == [cid]
    assert started == [(cid[:8], "kontrl-tariff-34")]


def test_leaves_a_room_a_person_stopped_around_the_same_time(canvas_lane_follow, tmp_path):
    module = canvas_lane_follow
    cid = "aa43442dxxxx"
    stop_line = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW)) + " room stop " + cid + " -> 200"
    _wire(module, tmp_path, [_room(cid, task="kontrl-tariff-34", updated=NOW)], started_at=NOW,
          actions_lines=[stop_line])
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}

    started = module.resume_canvas_restart_paused_rooms(_guard(), {})

    assert run_calls == [], "a room a person stopped via the panel must stay paused"
    assert started == []


def test_leaves_a_room_paused_long_before_the_canvas_started(canvas_lane_follow, tmp_path):
    module = canvas_lane_follow
    cid = "aa43442dxxxx"
    # paused two hours before this canvas start - some other reason, not this restart
    _wire(module, tmp_path, [_room(cid, task="kontrl-tariff-34", updated=NOW - 7200)], started_at=NOW)
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}

    started = module.resume_canvas_restart_paused_rooms(_guard(), {})

    assert run_calls == []
    assert started == []


def test_leaves_a_superseded_attempt_of_the_same_task(canvas_lane_follow, tmp_path):
    module = canvas_lane_follow
    old_cid = "479478edxxxx"
    new_cid = "8d7a5ef7xxxx"
    rooms = [
        _room(old_cid, status="paused", task="vicus-prod-47", updated=NOW, created=NOW - 5000),
        _room(new_cid, status="running", task="vicus-prod-47", updated=NOW, created=NOW - 100),
    ]
    _wire(module, tmp_path, rooms, started_at=NOW)
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}

    started = module.resume_canvas_restart_paused_rooms(_guard(), {})

    assert run_calls == [], "479478ed is superseded by 8d7a5ef7 and must stay paused"
    assert started == []


def test_gated_on_no_usable_lane(canvas_lane_follow):
    module = canvas_lane_follow
    called = []
    module.req = lambda path, method="GET", body=None: called.append(path) or {"items": []}
    _starts(module, NOW)
    module.tell = lambda text, room="": None

    started = module.resume_canvas_restart_paused_rooms(_guard(usable=()), {})

    assert started == []
    assert called == [], "must not even list rooms when the guard says no lane is usable"


def test_gated_on_active_pause(canvas_lane_follow):
    module = canvas_lane_follow
    called = []
    module.req = lambda path, method="GET", body=None: called.append(path) or {"items": []}
    _starts(module, NOW)
    module.tell = lambda text, room="": None

    started = module.resume_canvas_restart_paused_rooms(_guard(paused_until=int(time.time()) + 3600), {})

    assert started == []
    assert called == []


def test_at_most_once_per_canvas_start_per_room(canvas_lane_follow, tmp_path):
    module = canvas_lane_follow
    cid = "aa43442dxxxx"
    _wire(module, tmp_path, [_room(cid, task="kontrl-tariff-34", updated=NOW)], started_at=NOW)
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}
    known = {}

    first = module.resume_canvas_restart_paused_rooms(_guard(), known)
    second = module.resume_canvas_restart_paused_rooms(_guard(), known)

    assert first == [(cid[:8], "kontrl-tariff-34")]
    assert second == [], "the same canvas start must not resume the same room twice"
    assert run_calls == [cid]


def test_a_new_canvas_start_may_resume_the_same_room_again(canvas_lane_follow, tmp_path):
    module = canvas_lane_follow
    cid = "aa43442dxxxx"
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}
    known = {}

    _wire(module, tmp_path, [_room(cid, task="kontrl-tariff-34", updated=NOW)], started_at=NOW)
    module.resume_canvas_restart_paused_rooms(_guard(), known)

    later = NOW + 24 * 3600
    _wire(module, tmp_path, [_room(cid, task="kontrl-tariff-34", updated=later)], started_at=later)
    second = module.resume_canvas_restart_paused_rooms(_guard(), known)

    assert second == [(cid[:8], "kontrl-tariff-34")]
    assert run_calls == [cid, cid]


def test_does_not_resume_a_room_not_paused(canvas_lane_follow, tmp_path):
    module = canvas_lane_follow
    cid = "aa43442dxxxx"
    _wire(module, tmp_path, [_room(cid, status="running", task="kontrl-tariff-34", updated=NOW)],
          started_at=NOW)
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}

    started = module.resume_canvas_restart_paused_rooms(_guard(), {})

    assert run_calls == []
    assert started == []


def test_untagged_room_is_not_ours_to_restart(canvas_lane_follow, tmp_path):
    module = canvas_lane_follow
    room = _room("notagxxxxxx", updated=NOW)
    room["tags"] = {}
    _wire(module, tmp_path, [room], started_at=NOW)
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}

    started = module.resume_canvas_restart_paused_rooms(_guard(), {})

    assert run_calls == []
    assert started == []


def test_cannot_tell_when_canvas_started_does_nothing(canvas_lane_follow):
    module = canvas_lane_follow
    cid = "aa43442dxxxx"
    module.req = lambda path, method="GET", body=None: {"items": [_room(cid, updated=NOW)]}
    _starts(module, None)
    module.tell = lambda text, room="": None
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}

    started = module.resume_canvas_restart_paused_rooms(_guard(), {})

    assert run_calls == []
    assert started == []


def test_pre_fix_canvas_lane_follow_has_no_canvas_restart_resume(tmp_path):
    """Proof (fail-before): the pre-fix file has no per-room canvas-restart-pause auto-resume at all -
    `resume_held_rooms()` only ever fires from the "a systemic lane pause just lifted" branch, which
    never happened for the four rooms this task measured; all four were only ever resumed by hand."""
    old_src = conftest.git_show("%s:devtools-stacks/host-scripts/canvas-lane-follow" % PRE_FIX_SHA)
    path = tmp_path / "canvas-lane-follow-prefix"
    path.write_text(old_src, encoding="utf-8")
    module = conftest._load_module_from_path(str(path), "canvas_lane_follow_prefix", {})

    assert not hasattr(module, "resume_canvas_restart_paused_rooms"), (
        "the pre-fix file should have no canvas-restart-pause auto-resume function at all - if this "
        "fails, the SHA no longer names the pre-fix commit")
