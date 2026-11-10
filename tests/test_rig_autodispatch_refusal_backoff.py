"""rig-autodispatch-2026-09-27-a-refused-dispatch-should-not-hold-back-a-task-nothing-was-wrong-with
and rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-holding-it.

Measured 2026-09-27 ~06:40 UTC: a canvas connection reset, surfaced through `dispatch_task()`'s own
"no profile to start with: ... ([Errno 104] Connection reset by peer)" (HTTP 502), put the whole
project into a flat twelve-hour cool-off and the task into a same-task cool-off, although no room was
ever created. Separately, pie-js-19's room 0b043ca4 (`merged: true`, `status: finished`) and pie-js-15's
room 0c6429f5 (a superseded legacy attempt, `status: finished`) both still refused a re-dispatch with
"room X is on it".

Covers:
  * `classify_dispatch_failure()`: no HTTP status or a 5xx is "infra" (no HTTP response, or the
    endpoint's own side failed); a 4xx is "project" (a preflight refusal naming this project or task).
  * `apply_dispatch_refusal()`: an "infra" classification changes `state["project_backoff"]` not at all;
    a "project" one escalates 30 -> 60 -> 120 -> 240 min, capped at `PROJECT_BACKOFF_CAP_H` even past
    four refusals in a row.
  * `project_usable()`: a project mid-backoff is held with how long is left; once the window has
    passed, it is usable again.
  * `room_still_holds()`: empty, merged, a status `places.holds_place` refuses, and a non-recommended
    attempt when a recommended one is known, all read as "does not hold"; an active, recommended (or
    unranked) room still holds.
  * `judge_task()`: a task whose only room is merged and finished, or superseded and finished, is
    eligible again - the exact pie-js-19/pie-js-15 shapes, replayed as fixture rows.
"""
import conftest


# ───────────────────────────── classify_dispatch_failure / apply_dispatch_refusal ─────────────────

def test_classify_no_http_status_is_infra(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    kind, why = ad.classify_dispatch_failure(None, "<urlopen error [Errno 111] Connection refused>")
    assert kind == "infra"
    assert "no HTTP response" in why


def test_classify_5xx_is_infra_the_06_40_incident_replayed(tmp_path):
    """The exact incident shape: `dispatch_agent_profile()`'s canvas connection reset surfaces through
    `dispatch_task()` as a 502 with "no profile to start with" in the text - the status alone is what
    decides this, not the wording."""
    ad = conftest.load_autodispatch(tmp_path)
    kind, why = ad.classify_dispatch_failure(
        502, "no profile to start with: the canvas would not say which agent profiles exist "
             "([Errno 104] Connection reset by peer)")
    assert kind == "infra"
    assert "502" in why


def test_classify_4xx_is_project_caused(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    assert ad.classify_dispatch_failure(409, "room 0c6429f5 is already on it (finished)")[0] == "project"
    assert ad.classify_dispatch_failure(404, "no open task file pie-js-99 in components/pie-js")[0] == "project"
    assert ad.classify_dispatch_failure(400, "only dispatch")[0] == "project"


def test_apply_dispatch_refusal_infra_touches_no_state_at_all(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    state = {"project_backoff": {}}
    kind, _why = ad.apply_dispatch_refusal(state, "components/pie-js", None,
                                           "<urlopen error [Errno 104] Connection reset by peer>")
    assert kind == "infra"
    assert state["project_backoff"] == {}


def test_apply_dispatch_refusal_project_caused_escalates_30_60_120_240_capped(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    state = {"project_backoff": {}}
    minutes_seen = []
    for _ in range(6):
        kind, _why = ad.apply_dispatch_refusal(state, "demo-proj", 409, "room x is already on it")
        assert kind == "project"
        minutes_seen.append(state["project_backoff"]["demo-proj"]["minutes"])
    # Four named steps, 30/60/120/240 min; a fifth+ refusal holds at the last step (240 min) rather than
    # inventing a bigger one - the cap (PROJECT_BACKOFF_CAP_H*60 = 360 min) only ever bites if a step
    # itself were configured above it, which none of the four are.
    assert minutes_seen == [30.0, 60.0, 120.0, 240.0, 240.0, 240.0]
    assert ad.PROJECT_BACKOFF_CAP_H == 6


def test_apply_dispatch_refusal_is_per_project(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    state = {"project_backoff": {}}
    ad.apply_dispatch_refusal(state, "demo-a", 409, "held")
    ad.apply_dispatch_refusal(state, "demo-a", 409, "held")
    ad.apply_dispatch_refusal(state, "demo-b", 409, "held")
    assert state["project_backoff"]["demo-a"]["level"] == 2
    assert state["project_backoff"]["demo-b"]["level"] == 1


# ───────────────────────────── project_usable() reads the escalating back-off ─────────────────────

def test_project_usable_held_mid_backoff_and_free_once_it_elapses(tmp_path):
    import time
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(tmp_path / "projects")})
    project_root = tmp_path / "projects" / "demo-proj"
    (project_root / "docs" / "TASKS").mkdir(parents=True)
    import subprocess
    subprocess.run(["git", "init", "-q", "-b", "master"], cwd=project_root, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=project_root, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=project_root, check=True)
    (project_root / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=project_root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=project_root, check=True)

    state = {"project_backoff": {"demo-proj": {"level": 1, "at": time.time(), "minutes": 30.0}}}
    usable, why, category = ad.project_usable("demo-proj", {}, {}, state, policy={"demo-proj": "auto-review"})
    assert usable is False
    assert category == "held"
    assert "min left" in why

    # The window has passed: usable again, without anything clearing the entry by hand.
    state["project_backoff"]["demo-proj"]["at"] = time.time() - 31 * 60
    usable, _why, _category = ad.project_usable("demo-proj", {}, {}, state, policy={"demo-proj": "auto-review"})
    assert usable is True


# ───────────────────────────── room_still_holds() ─────────────────────────────────────────────────

def _room(status="", merged=False, cid="abcd1234"):
    return {"cid": cid, "status": status, "merged": merged, "updated": ""}


def test_room_still_holds_empty_room_holds_nothing(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    assert ad.room_still_holds({}) is False


def test_room_still_holds_merged_room_holds_nothing_pie_js_19(tmp_path):
    """pie-js-19: room 0b043ca4, tags.merged == "True", status finished."""
    ad = conftest.load_autodispatch(tmp_path)
    assert ad.room_still_holds(_room(status="finished", merged="True", cid="0b043ca4")) is False
    # Even if it were still idle/running, a merged room holds nothing.
    assert ad.room_still_holds(_room(status="idle", merged=True, cid="0b043ca4")) is False


def test_room_still_holds_finished_status_holds_nothing_pie_js_15(tmp_path):
    """pie-js-15: room 0c6429f5, status finished (not merged) - holds no place by `places.holds_place`."""
    ad = conftest.load_autodispatch(tmp_path)
    assert ad.room_still_holds(_room(status="finished", cid="0c6429f5")) is False


def test_room_still_holds_active_room_with_no_recommendation_known(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    assert ad.room_still_holds(_room(status="idle", cid="0c6429f5")) is True
    assert ad.room_still_holds(_room(status="running", cid="0c6429f5")) is True
    assert ad.room_still_holds(_room(status="stuck", cid="0c6429f5")) is False      # stuck releases its place (owner, 2026-11-10)
    assert ad.room_still_holds(_room(status="starting", cid="0c6429f5")) is True
    assert ad.room_still_holds(_room(status="waiting_for_confirmation", cid="0c6429f5")) is True


def test_room_still_holds_superseded_active_attempt_when_recommended_known(tmp_path):
    """A recommended attempt exists (902c23b8) and this active room is not it - holds nothing."""
    ad = conftest.load_autodispatch(tmp_path)
    assert ad.room_still_holds(_room(status="idle", cid="0c6429f5"), recommended_cid="902c23b8") is False
    # The recommended one itself still holds.
    assert ad.room_still_holds(_room(status="idle", cid="902c23b8"), recommended_cid="902c23b8") is True


def test_room_still_holds_paused_stale_releases_fresh_paused_holds(tmp_path):
    import calendar
    import time
    ad = conftest.load_autodispatch(tmp_path)
    fresh, stale = time.time(), time.time() - 7 * 3600
    assert ad.room_still_holds({"cid": "x", "status": "paused", "merged": False, "last_step": fresh}) is True
    assert ad.room_still_holds({"cid": "x", "status": "paused", "merged": False, "last_step": stale}) is False


# ───────────────────────────── judge_task(): the two measured tasks, replayed ──────────────────────

def _task_row(task_id, room=None):
    return {"id": task_id, "severity": "major", "source": "measurement", "age": 0.9, "words": 100,
            "boxes": 0, "todo": 0, "room": room or {}, "cleared_on": ""}


def test_judge_task_merged_room_no_longer_holds_pie_js_19(tmp_path):
    projects_root = tmp_path / "projects"
    root = projects_root / "components/pie-js"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "docs" / "TASKS" / "pie-js-19.md").write_text(
        "---\nseverity: major\nacceptance: \"the rail no longer overflows\"\n---\n\n# pie-js-19\n",
        encoding="utf-8")
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    room = {"cid": "0b043ca4", "room_id": "0b043ca4-0e2e-486d-9801-4e7ce3dd7f69", "status": "finished",
            "merged": "True"}
    row = _task_row("pie-js-19", room=room)
    ok, why, _category = ad.judge_task("components/pie-js", row, audit={}, recent={}, state={})
    assert ok is True, why


def test_judge_task_superseded_finished_room_no_longer_holds_pie_js_15(tmp_path):
    projects_root = tmp_path / "projects"
    root = projects_root / "components/pie-js"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "docs" / "TASKS" / "pie-js-15.md").write_text(
        "---\nseverity: critical\nacceptance: \"a placed object is not a dead end\"\n---\n\n# pie-js-15\n",
        encoding="utf-8")
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    room = {"cid": "0c6429f5", "room_id": "0c6429f5-15e4-457d-863e-6e93a3958331", "status": "finished",
            "merged": False}
    row = _task_row("pie-js-15", room=room)
    ok, why, _category = ad.judge_task("components/pie-js", row, audit={}, recent={}, state={})
    assert ok is True, why


def test_judge_task_a_genuinely_active_recommended_room_still_holds(tmp_path):
    """The fix must not stop holding a task a room is genuinely still working."""
    projects_root = tmp_path / "projects"
    root = projects_root / "demo-proj"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "docs" / "TASKS" / "demo-a.md").write_text(
        "---\nseverity: major\nacceptance: \"it works\"\n---\n\n# demo-a\n", encoding="utf-8")
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    room = {"cid": "aaaa1111", "status": "running", "merged": False}
    row = _task_row("demo-a", room=room)
    ok, why, category = ad.judge_task("demo-proj", row, audit={}, recent={}, state={})
    assert ok is False
    assert category == "held"
    assert "aaaa1111" in why
