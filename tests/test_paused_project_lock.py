"""A paused room's project lock (rig-autodispatch, commit 72c6d80, 2026-09-27).

`places.stale` (fed by the row's `last_step`) says a paused room no longer holds its project when it has handed over to a
successor, or made no agent step for `HOLD_SILENT_MIN` (6h) - fixed live on dd27b3bd (vicus, paused since
2026-09-24T01:58, three days holding the project) and ea78bf37 (pie-js, handed over to 61d5eee1 but
still counted as busy). The project-lock loop in `dispatch_lane()` skips a stale-paused room instead
of adding it to `busy_projects`; everything else in BUSY_STATES still holds unconditionally.

`project_usable()` is the other half: once nothing holds a project, it is the actual go/no-go for
dispatch - tested here against a real scratch git repo, not a stub.
"""
import io
import json
import subprocess
import time

import pytest

import conftest


def _goal_dir(tmp_path):
    d = tmp_path / "goals"
    d.mkdir(exist_ok=True)
    return d


def _write_goal(goal_dir, cid, **fields):
    with io.open(str(goal_dir / (cid + ".goal.json")), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def _stale(ad, room):
    return ad._places.stale(ad._records.peek_goal(room["cid"], ad.GOAL_DIR), room.get("last_step"))


def _iso(seconds_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - seconds_ago))


def test_paused_room_that_handed_over_is_stale(tmp_path):
    goal_dir = _goal_dir(tmp_path)
    ad = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(goal_dir)})
    _write_goal(goal_dir, "ea78bf37", handed_over="61d5eee1-aaaa-bbbb-cccc-dddddddddddd")
    room = {"cid": "ea78bf37", "last_step": time.time() - 60}   # a recent step, but it handed over
    assert _stale(ad, room) is True


def test_paused_room_silent_past_hold_is_stale(tmp_path):
    goal_dir = _goal_dir(tmp_path)
    ad = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(goal_dir)})
    # dd27b3bd: paused since 2026-09-24T01:58, no goal record at all in this reproduction.
    room = {"cid": "dd27b3bd", "last_step": time.mktime(time.strptime("2026-09-24T01:58:00", "%Y-%m-%dT%H:%M:%S"))}
    assert _stale(ad, room) is True


def test_paused_room_updated_recently_is_not_stale(tmp_path):
    goal_dir = _goal_dir(tmp_path)
    ad = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(goal_dir)})
    room = {"cid": "freshpause", "last_step": time.time() - 300}   # 5 minutes ago, well under HOLD_SILENT_MIN
    assert _stale(ad, room) is False


def test_paused_room_with_unparsable_updated_and_no_record_holds(tmp_path):
    """Unknown age is not evidence of staleness - the room still holds its project."""
    goal_dir = _goal_dir(tmp_path)
    ad = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(goal_dir)})
    assert _stale(ad, {"cid": "nogoalatall", "last_step": None}) is False
    assert _stale(ad, {"cid": "nogoalatall2"}) is False


@pytest.mark.parametrize("status", ["running", "waiting_for_confirmation"])
def test_working_states_always_hold_regardless_of_age(tmp_path, status):
    """A room at work, or waiting for a person's yes/no, holds its project however old `updated` is;
    only a silent one (places.SILENT_STATES: paused, idle, stuck) is judged for staleness."""
    ad = conftest.load_autodispatch(tmp_path)
    assert status in ad.BUSY_STATES and status not in ad._places.SILENT_STATES


@pytest.mark.parametrize("status", ["idle", "stuck"])
def test_a_silent_room_past_the_hold_releases_its_project(tmp_path, status):
    """2026-10-10: a stuck room silent 27 h and an idle one silent 36 h held the only places of their projects."""
    ad = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(_goal_dir(tmp_path))})
    old = {"cid": "silentroom", "status": status, "project": "p", "updated": _iso(60), "last_step": time.time() - 40 * 3600}
    busy, _troubled, released, _errors = ad.project_locks([old])
    assert "p" not in busy and released == ["silentro on p"]


def test_release_notice_is_deduped_for_24h(tmp_path):
    """The generic per-kind dedupe `tell()` provides (state['told'][kind]) is what the release notice
    relies on ('released:' + sorted cids, every_h=24) - exercised here directly through `tell()`
    itself, since driving the full dispatch_lane() loop needs a live panel this suite must not call."""
    ad = conftest.load_autodispatch(tmp_path)
    state = {}
    kind = "released:ea78bf37 on pie-js"
    first = ad.tell("paused rooms released", kind=kind, state=state, every_h=24, category="rooms")
    # rig-notify is not installed in this sandbox, so the underlying subprocess fails and `sent` is
    # False - which is exactly why the second call below must be judged by the *dedupe check itself*,
    # not by whether a real notification went out. Force the marker as a successful send would.
    state.setdefault("told", {})[kind] = time.time()
    second = ad.tell("paused rooms released", kind=kind, state=state, every_h=24, category="rooms")
    assert second is False, "a second notice on the same kind inside the 24h window must be suppressed"
    assert first in (True, False)   # sanity: tell() always returns a bool, never raises


def test_project_usable_true_for_a_real_git_repo(tmp_path):
    projects_root = tmp_path / "projects"
    repo = projects_root / "demo-proj"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=str(repo), check=True)
    (repo / "a.txt").write_text("hi", encoding="utf-8")
    subprocess.run(["git", "add", "a.txt"], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(repo), check=True)

    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    ok, why, category = ad.project_usable("demo-proj", {}, {}, {}, policy={"demo-proj": "auto-review"})
    assert ok is True, why


def test_project_usable_false_when_busy(tmp_path):
    """rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel: `busy_rooms` is now
    `{project: [{"cid", "branch"}, ...]}`, not `{project: cid}` - a project with no policy entry at
    all still gets the default limit of 1, so one holding room still refuses exactly as before."""
    projects_root = tmp_path / "projects"
    repo = projects_root / "demo-proj"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)

    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    ok, why, category = ad.project_usable(
        "demo-proj", {"demo-proj": [{"cid": "cid1234", "branch": "task/x"}]}, {}, {}, policy={})
    assert ok is False
    assert category == "held"


def test_paused_room_the_stall_guard_gave_up_on_is_stale_at_once(tmp_path):
    """2026-10-11: 60c7b25c (libs/@foundation) and 066654c0 (pie-js) were stopped by the bridge's stall guard after two
    revives, stayed `paused`, and held their project's only place for the full PAUSED_HOLD_H while fix rounds were skipped
    "місця немає". The guard's `stall_gave_up` flag makes them stale at once - through places.abandoned, the one rule."""
    goal_dir = _goal_dir(tmp_path)
    ad = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(goal_dir)})
    _write_goal(goal_dir, "60c7b25c", stall_gave_up=time.time())
    assert _stale(ad, {"cid": "60c7b25c", "last_step": time.time() - 60}) is True
    from rigcore.common import places
    assert places.abandoned({"stall_gave_up": 1.0}) and places.abandoned({"task_parked": "x"})
    assert not places.abandoned({}) and not places.abandoned(None)
