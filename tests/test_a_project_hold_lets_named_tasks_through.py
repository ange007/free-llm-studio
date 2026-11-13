"""A project hold can let named tasks - with their stages and follow-ups - through.

2026-11-06: the owner paused pie-js but for the three engine-decision tasks. A hold per task (141 of them) let every NEW id through:
the dispatcher opened rooms on `...-s4-history-apply-remote-core` and `...-s8-...-improvements` overnight, ids made after the holds.
"""
import importlib
import subprocess

import conftest  # noqa: F401  - puts this checkout's rigcore first on sys.path

import rigcore.common.holds as holds
import rigcore.common.projectmode as projectmode

P = "components/pie-js"
ENGINE = "pie-js-mobile-memory-and-paint-budget-e2e"


def _hold(folder, let=(ENGINE,)):
    entry, why = holds.hold(str(folder), P, holds.PROJECT, "owner", "engine decision first", indefinite=True,
                            extra={"pause_rooms": True, "except": list(let)})
    assert entry, why


def test_a_named_task_its_stages_and_follow_ups_pass_and_every_other_task_is_held(tmp_path):
    _hold(tmp_path)
    for task in (ENGINE, ENGINE + "-s1-desktop-budget", ENGINE + "-improvements"):
        assert holds.active(str(tmp_path), P, task) is None, task
    for task in ("pie-js-collaboration-op-stream-s4-history-apply-remote-core", "pie-js-mobile-memory-and-paint-budget-e2e2", "pie-js-mobile"):
        assert holds.active(str(tmp_path), P, task)["task"] == holds.PROJECT, task


def test_a_hold_without_exceptions_still_holds_everything(tmp_path):
    _hold(tmp_path, let=())
    assert holds.active(str(tmp_path), P, ENGINE)["task"] == holds.PROJECT
    assert projectmode.why_no_room(P, str(tmp_path), policy={P: {"level": "auto-merge"}})["code"] == "project_paused"


def test_a_partial_hold_does_not_shut_the_project_for_the_dispatcher(autodispatch, tmp_path):
    ad = autodispatch
    ad.GOAL_DIR = str(tmp_path)
    knobs = importlib.import_module("rigcore.dispatcher.knobs")
    knobs.GOAL_DIR = str(tmp_path)
    knobs.PROJECTS_ROOT = str(tmp_path / "projects")  # This hold check must never read a host project's live index.
    folder = tmp_path / "projects" / P
    folder.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main", str(folder)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "--allow-empty", "-m", "fixture"], check=True, capture_output=True)
    _hold(tmp_path)
    usable, why, _category = ad.project_usable(P, {}, {}, {}, {P: {"level": "auto-merge"}})
    assert usable is True, why
    assert projectmode.why_no_room(P, str(tmp_path), policy={P: {"level": "auto-merge"}}) is None
