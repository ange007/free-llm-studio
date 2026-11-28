"""The sync guard's PURE monitor/enforce decision (design 2026-11-27, project base branch and sync health,
"Pause only the affected project"): given a fresh typed Git observation of a project's server checkout
(the strict probe's result, tagged with the time of the reading and the policy revision it was taken
against) and the project's EXACT pin (the value the policy's own store holds for it), may the guard
propose pausing the project's file sync, and for which of its backends? The decision never calls a
backend, a door or a host, never runs a command, never reads or writes a file: it is a decision and
nothing else, and it is wired to nothing.

What is asserted here (the measured failures this file would have caught):
  * only one reading of the world may lead to a proposal: a CONFIRMED DIFFERENT NAMED BRANCH - the
    probe's `mismatch` naming the branch the checkout is on - fresh, for this project, and against this
    policy's very revision. The probe's other words for a fresh reading (match, a detached HEAD, an
    absent ref, a checkout behind its tip, an unavailable git, a probe asked without a pin) confirm
    nothing; a wrong project confirms nothing; a pin that moved after the observation, or an
    observation taken before the pin's change, confirms nothing (the revision is the policy's own
    recheck); a mismatch that names no branch, or the pin's own branch, confirms nothing;
  * missing, stale and malformed stay distinct, and none acts: no row at all is `missing-observation`
    (the design's contract: a missing observation is not a mismatch) and is never read as the probe's
    `missing` (an absent ref, which is a row that is there); a row older than the bound is
    `stale-observation` with its reason carried and shown; a row the panel cannot place (a reason
    outside the probe's vocabulary, no project, no integer revision, a time that is not a finite
    number, or more than the clock skew ahead of the panel - at the skew's edge still placed) is
    `malformed-observation`; the panel's `stale` (the observation's age) and the probe's `stale` (the
    checkout's position) never read as each other;
  * the pin fails closed on the store's own three-way: an unreadable store (None) is no absent pin and
    acts on nothing, an unpinned receipt (or an explicitly empty record) is nothing configured, a pin
    the decision cannot use (not a mapping, a name that is not a branch, no integer revision, another
    project's pin) is refused, never guessed at;
  * in `monitor` mode (the rollout's initial state, and every token but the exact `enforce`) a
    confirmed mismatch reads `would_pause` and proposes nothing; in `enforce` it reads
    `pause_requested`; `proposes_pause` needs a confirmed mismatch, `enforce`, and at least one
    backend that carries the pause word - a project whose backends are all unsupported, which the
    registry does not hold, or which names no backend, is detected and listed, and not proposed;
  * per backend the decision is explicit, in the host's guard's registry-level words: a unit the
    project names that the registry does not hold is `unknown` (`unknown-unit`), a unit held by more
    than one project or a container's unit is `unsupported` (`shared-pair`), a rig-owned unit is
    `unsupported` (`rig-owned`), a kind the guard's pause controls do not run is `unsupported`
    (`unknown-backend`), a kind that is not a sync backend at all is not a backend and is not listed;
  * the decision is pure: it reads no file, asks the wall clock only when the caller names no time,
    repeats itself, and consumes no input - a file door and a wall clock that fail loudly are never
    touched.
"""
import rigcore.common.basepin as _basepin
import rigcore.panel.syncguard as sg

NOW = 1700000000.0                                          # the panel's clock, the decision's only time
UNITS = {
    "app":    {"kind": "megacmd", "path": "/Develop/app", "mode": "bisync", "rig_owned": False, "inherit": True, "ignore_add": [], "ignore_remove": []},
    "libs":   {"kind": "megacmd", "path": "/Develop/libs", "mode": "bisync", "rig_owned": False, "inherit": True, "ignore_add": [], "ignore_remove": []},
    "data":   {"kind": "rclone", "remote": "webdav", "path": "/data", "mode": "bisync", "rig_owned": False,
               "inherit": True, "ignore_add": [], "ignore_remove": []},
    "shared": {"kind": "megacmd", "path": "/Develop/shared", "mode": "bisync", "rig_owned": False, "inherit": True, "ignore_add": [], "ignore_remove": []},
    "kit":    {"kind": "megacmd", "path": "/Develop/kit", "mode": "bisync", "rig_owned": True, "inherit": True, "ignore_add": [], "ignore_remove": []},
    "odd":    {"kind": "app", "path": "/Develop/odd", "mode": "bisync", "rig_owned": False, "inherit": True, "ignore_add": [], "ignore_remove": []},
    "bare":   {"kind": "none", "path": "/Develop/bare", "mode": "none", "rig_owned": False, "inherit": True, "ignore_add": [], "ignore_remove": []},
}
PROJECTS = {
    "app":      {"unit": "app", "source": {"kind": "git", "url": "https://git.example.lan/app.git"}},
    "libs/pie": {"unit": "", "source": {"kind": "upload", "from": "sftp"}},
    "data":     {"unit": "data", "source": {"kind": "rclone", "remote": "webdav", "path": "/data"}},
    "shared/a": {"unit": "shared", "source": {"kind": "git", "url": "https://git.example.lan/shared-a.git"}},
    "shared/b": {"unit": "shared", "source": {"kind": "git", "url": "https://git.example.lan/shared-b.git"}},
    "rigkit":   {"unit": "kit", "source": {"kind": "git", "url": "https://git.example.lan/kit.git"}},
    "weird":    {"unit": "odd", "source": {"kind": "git", "url": "https://git.example.lan/odd.git"}},
    "naked":    {"unit": "bare", "source": {"kind": "git", "url": "https://git.example.lan/naked.git"}},
    "gone":     {"unit": "nope", "source": {"kind": "git", "url": "https://git.example.lan/gone.git"}},
}
REG = {"units": UNITS, "projects": PROJECTS}
PIN = {"project": "app", "branch": "future", "revision": 1}
RECEIPT = {"project": "app", "revision": 1}                 # `basepinstore.read_pin`'s UNPINNED value


def _obs(project="app", reason="mismatch", branch="main", at=NOW - 60.0, revision=1, **over):
    """A tagged observation row: the probe's result for `project`, read at `at` against the policy's
    revision `revision` - the branch the checkout is on is `branch`."""
    row = {"project": project, "reason": reason, "head_branch": branch, "at": at, "revision": revision}
    row.update(over)
    return row


def _decide(project="app", observation=None, pin=PIN, reg=REG, mode="monitor", now=NOW, **kw):
    return sg.decide_sync_pause(project, observation, pin, reg, mode=mode, now=now, **kw)


# ------------------------------------------------------------------------------------------------ the one reading that may propose

def test_only_a_confirmed_different_branch_confirms():
    for reason in _basepin.REASONS:
        out = _decide(observation=_obs(reason=reason), mode="enforce")
        assert out["observation"]["state"] == "ok" and out["observation"]["reason"] == reason, reason
        if reason == _basepin.MISMATCH:
            assert out["why"] == "confirmed-mismatch" and out["confirmed_mismatch"], reason
            assert out["backends"] == [{"unit": "app", "kind": "megacmd", "state": "pause_requested", "reason": None}], reason
        else:                                                 # match, a detached HEAD, an absent ref, a checkout behind its tip, an unavailable git, a probe asked without a pin
            assert out["why"] == "not-mismatch" and not out["confirmed_mismatch"], reason
            assert out["backends"] == [] and not out["proposes_pause"], reason


def test_a_full_probe_result_decides_like_its_own_row():
    row = {"project": "app", "branch": "future", "commit": "0" * 40, "expected_commit": None,
           "reason": "mismatch", "ok": False, "top_level": "/srv/projects/app",
           "common_dir": "/srv/projects/app/.git", "head_branch": "main", "head_commit": "1" * 40,
           "words": "HEAD names 'main', not the pinned branch 'future'",
           "at": NOW - 60.0, "revision": 1}                  # the probe's result, tagged as the observation keeps it
    out = _decide(observation=row, mode="enforce")
    assert out["why"] == "confirmed-mismatch" and out["observation"]["branch"] == "main"


def test_a_wrong_project_never_proposes():
    out = _decide(observation=_obs(project="data"), mode="enforce")       # the observation names another project
    assert out["why"] == "project-mismatch" and out["backends"] == [] and not out["proposes_pause"]
    pin = {"project": "data", "branch": "future", "revision": 1}
    out = _decide(project="data", observation=_obs(project="app"), pin=pin, mode="enforce")
    assert out["why"] == "project-mismatch" and out["backends"] == []


def test_a_moved_revision_never_proposes():
    out = _decide(observation=_obs(revision=1), pin={"project": "app", "branch": "future", "revision": 2}, mode="enforce")
    assert out["why"] == "revision-mismatch" and not out["confirmed_mismatch"] and out["backends"] == []   # the pin moved after the observation
    out = _decide(observation=_obs(revision=2), pin=PIN, mode="enforce")
    assert out["why"] == "revision-mismatch" and not out["confirmed_mismatch"] and out["backends"] == []   # the observation was taken before the pin's change
    out = _decide(observation=_obs(revision=1), pin=PIN, mode="enforce")
    assert out["why"] == "confirmed-mismatch"                                     # this policy's very revision: the only reading that may


def test_a_mismatch_that_does_not_name_a_different_branch_confirms_nothing():
    out = _decide(observation=_obs(branch="future"), mode="enforce")
    assert out["why"] == "not-mismatch" and out["backends"] == []                 # a row that names the pin's own branch is no different named branch
    for junk in (None, "", 7):
        out = _decide(observation=_obs(head_branch=junk), mode="enforce")
        assert out["why"] == "malformed-observation", junk                        # a mismatch that names no branch is no typed reading


# ------------------------------------------------------------------------------------------------ missing, stale, malformed: distinct, and none acts

def test_missing_stale_and_malformed_stay_distinct_and_none_act():
    out = _decide(observation=None, mode="enforce")
    assert (out["why"], out["observation"]["state"]) == ("missing-observation", "missing")
    assert out["backends"] == [] and not out["proposes_pause"]                    # the design's contract: a missing observation is not a mismatch
    # the probe's `missing` (an absent ref) is a row that is there - never the panel's `missing` (no row at all)
    out = _decide(observation=_obs(reason="missing"), mode="enforce")
    assert (out["why"], out["observation"]["state"], out["observation"]["reason"]) == ("not-mismatch", "ok", "missing")
    stale = _decide(observation=_obs(at=NOW - 3600.0), mode="enforce")
    assert (stale["why"], stale["observation"]["state"]) == ("stale-observation", "stale")
    assert (stale["observation"]["reason"], stale["observation"]["branch"], stale["observation"]["at"]) == \
        ("mismatch", "main", NOW - 3600.0)                                        # its reason is carried and shown
    assert stale["backends"] == [] and not stale["proposes_pause"]                # but it cannot act
    # the bounds, each side of them: at the bound still fresh, beyond it stale; at the skew still placeable, beyond it no observation
    assert _decide(observation=_obs(at=NOW - 600.0))["observation"]["state"] == "ok"
    assert _decide(observation=_obs(at=NOW - 600.1))["observation"]["state"] == "stale"
    assert _decide(observation=_obs(at=NOW + 300.0))["observation"]["state"] == "ok"
    for junk in (42, "a row", ["app"],
                 {"project": "app", "reason": "wat", "head_branch": "main", "at": NOW - 60.0, "revision": 1},
                 {"reason": "mismatch", "head_branch": "main", "at": NOW - 60.0, "revision": 1},
                 {"project": "app", "reason": "mismatch", "head_branch": "main", "at": NOW - 60.0},
                 {"project": "app", "reason": "mismatch", "head_branch": "main", "revision": 1},
                 {"project": "app", "reason": "mismatch", "head_branch": "main", "at": True, "revision": 1},
                 {"project": "app", "reason": "mismatch", "head_branch": "main", "at": float("inf"), "revision": 1},
                 {"project": "app", "reason": "mismatch", "head_branch": "main", "at": NOW + 300.1, "revision": 1}):
        out = _decide(observation=junk, mode="enforce")
        assert (out["why"], out["observation"]["state"]) == ("malformed-observation", "malformed"), junk
        assert out["backends"] == [] and not out["proposes_pause"] and not out["confirmed_mismatch"], junk


def test_the_panel_stale_and_the_probe_stale_never_read_as_each_other():
    out = _decide(observation=_obs(reason="stale", branch="future"))             # the probe's stale: a checkout behind its tip, read fresh
    assert out["observation"]["state"] == "ok" and out["why"] == "not-mismatch"
    out = _decide(observation=_obs(reason="match", branch="future", at=NOW - 3600.0))   # the panel's stale: the same reading, too old to act
    assert out["observation"]["state"] == "stale" and out["why"] == "stale-observation"
    assert out["observation"]["reason"] == "match"


# ------------------------------------------------------------------------------------------------ the pin fails closed on the store's own three-way

def test_an_unreadable_pin_fails_closed_before_anything_else():
    # a fresh confirmed mismatch row, in enforce mode, on a project with a capable backend: an unreadable store is no absent pin, and no pause
    out = _decide(observation=_obs(), pin=None, mode="enforce")
    assert out["pin_state"] == "unreadable" and out["why"] == "unreadable-pin"
    assert out["backends"] == [] and not out["confirmed_mismatch"] and not out["proposes_pause"]


def test_unpinned_and_malformed_pins_claim_nothing():
    cases = [
        (RECEIPT, "unpinned"),                                        # the policy's receipt: a confirmed unpinned project
        ({}, "unpinned"),                                             # an explicitly empty record: the policy's own spelling
        ({"project": "app", "branch": "", "revision": 1}, "malformed"),  # a record that claims a base but names none: never unpinned (the probe's own rule)
        ("future", "malformed"),                                      # a pin that is not a mapping
        ({"project": "data", "branch": "future", "revision": 1}, "malformed"),     # another project's pin
        ({"project": "app", "branch": 7, "revision": 1}, "malformed"),
        ({"project": "app", "branch": "future"}, "malformed"),        # no revision
        ({"project": "app", "branch": "future", "revision": True}, "malformed"),   # a bool is not a revision
    ]
    for pin, state in cases:
        out = _decide(observation=_obs(), pin=pin, mode="enforce")
        why = "unpinned" if state == "unpinned" else state + "-pin"
        assert out["pin_state"] == state and out["why"] == why and out["pin"] is None, pin
        assert out["backends"] == [] and not out["confirmed_mismatch"] and not out["proposes_pause"], pin


# ------------------------------------------------------------------------------------------------ the modes: detection and pause, separately

def test_monitor_reports_would_pause_and_proposes_nothing():
    out = _decide(observation=_obs(), mode="monitor")
    assert out["mode"] == "monitor" and out["confirmed_mismatch"] and not out["proposes_pause"]
    assert out["pin"] == {"branch": "future", "revision": 1} and out["pin_state"] == "pinned"
    assert out["backends"] == [{"unit": "app", "kind": "megacmd", "state": "would_pause", "reason": None}]


def test_enforce_requests_the_pause_on_every_capable_backend():
    out = _decide(observation=_obs(), mode="enforce")
    assert out["mode"] == "enforce" and out["proposes_pause"] and out["backends"][0]["state"] == "pause_requested"
    pin = {"project": "data", "branch": "future", "revision": 1}
    out = _decide(project="data", observation=_obs(project="data"), pin=pin, mode="enforce")
    assert out["backends"] == [{"unit": "data", "kind": "rclone", "state": "pause_requested", "reason": None}]
    assert out["proposes_pause"]


def test_only_the_exact_enforce_word_enforces():
    for mode in ("monitor", "off", "ENFORCE", "enforce ", "enforce-x", None, 0):
        out = _decide(observation=_obs(), mode=mode)
        assert out["mode"] == "monitor" and not out["proposes_pause"], mode
        assert out["backends"] == [{"unit": "app", "kind": "megacmd", "state": "would_pause", "reason": None}], mode


def test_every_backend_of_a_confirmed_project_is_explicit():
    expect = {
        "app":      [{"unit": "app", "kind": "megacmd", "state": "pause_requested", "reason": None}],
        "data":     [{"unit": "data", "kind": "rclone", "state": "pause_requested", "reason": None}],
        "libs/pie": [{"unit": "libs", "kind": "megacmd", "state": "unsupported", "reason": "shared-pair"}],   # the container's unit covers the container's projects
        "shared/a": [{"unit": "shared", "kind": "megacmd", "state": "unsupported", "reason": "shared-pair"}],  # a unit held by more than one project
        "rigkit":   [{"unit": "kit", "kind": "megacmd", "state": "unsupported", "reason": "rig-owned"}],
        "weird":    [{"unit": "odd", "kind": "app", "state": "unsupported", "reason": "unknown-backend"}],
        "naked":    [],                                                                    # a kind that is not a sync backend is no backend at all
        "gone":     [{"unit": "nope", "kind": "none", "state": "unknown", "reason": "unknown-unit"}],   # a unit the registry does not hold
    }
    for project, backends in expect.items():
        pin = {"project": project, "branch": "future", "revision": 1}
        out = _decide(project=project, observation=_obs(project=project), pin=pin, mode="enforce")
        assert out["backends"] == backends, project


def test_a_confirmed_project_with_nothing_to_pause_is_detected_and_not_proposed():
    for project in ("libs/pie", "naked"):
        pin = {"project": project, "branch": "future", "revision": 1}
        out = _decide(project=project, observation=_obs(project=project), pin=pin, mode="enforce")
        assert out["confirmed_mismatch"] and out["why"] == "confirmed-mismatch" and not out["proposes_pause"], project
    out = _decide(project="ghost", observation=_obs(project="ghost"),
                  pin={"project": "ghost", "branch": "future", "revision": 1}, mode="enforce")   # a project the registry does not hold
    assert out["confirmed_mismatch"] and out["backends"] == [] and not out["proposes_pause"]


# ------------------------------------------------------------------------------------------------ pure, and no more

def test_the_decision_is_pure_and_repeats_itself(monkeypatch):
    def no_open(*a, **k):
        raise AssertionError("the decision reads no file")

    def no_wall(*a, **k):
        raise AssertionError("the wall clock is no input the decision asks for on its own")

    monkeypatch.setattr("builtins.open", no_open)
    monkeypatch.setattr(sg.time, "time", no_wall)
    row = _obs()
    first = _decide(observation=row, mode="enforce")
    second = _decide(observation=row, mode="enforce")
    assert first == second
    first["backends"][0]["state"] = "tampered"
    assert _decide(observation=row, mode="enforce")["backends"][0]["state"] == "pause_requested"
    assert row == {"project": "app", "reason": "mismatch", "head_branch": "main", "at": NOW - 60.0, "revision": 1}   # no input is consumed


def test_the_panel_clock_is_the_one_it_asks_for(monkeypatch):
    monkeypatch.setattr(sg.time, "time", lambda: 123.0)
    assert _decide(observation=_obs(), now=None) == _decide(observation=_obs(), now=123.0)
    # a time the decision cannot place is no time: the panel's own clock is the one it keeps
    assert _decide(observation=_obs(), now="soon") == _decide(observation=_obs(), now=123.0)
