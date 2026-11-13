import os

from conftest import load_symbols_from_script


ROOT = os.path.dirname(os.path.dirname(__file__))
SCRIPT = os.path.join(ROOT, "devtools-stacks", "host-scripts", "demo-idle")


def _load():
    return load_symbols_from_script(SCRIPT, [
        "ACTIVE_PREFIXES", "IDLE_MANAGED_KIND", "active_projects", "conversation_projects", "managed_projects",
        "has_served_managed_project", "project_apps", "project_is_held", "decide",
    ], {"ACTIVE_PREFIXES": ("working/", "queued/", "reviewing/"),
        "ACTIVE_STATUSES": {"running", "starting", "idle", "waiting_for_confirmation"}})


def test_active_projects_come_from_task_data_without_project_allowlist():
    f = _load()["active_projects"]
    known, active, ok = f({"tasks": {
        "task-a": {"project": "org/app-a", "state": "queued/review"},
        "task-b": {"project": "org/app-b", "state": "merged"},
    }})
    assert ok and known == {"org/app-a", "org/app-b"} and active == {"org/app-a"}
    assert f({"tasks": []}) == (set(), set(), False)


def test_active_conversation_without_project_fails_safe_globally():
    f = _load()["conversation_projects"]
    assert f([{"execution_status": "running", "tags": {"project": "org/app"}}]) == (
        {"org/app"}, False, True)
    assert f([{"execution_status": "running", "tags": {}}]) == (set(), True, True)
    assert f([{"execution_status": "paused", "tags": {}}]) == (set(), False, True)


def test_only_project_linked_opted_in_docker_apps_are_managed():
    f = _load()["project_apps"]
    apps, known = f([
        {"id": 1, "name": "org/app-demo", "project_name": "org/app", "app_type": "docker", "status": "running"},
        {"id": 2, "name": "third-party", "project_name": "other/app", "app_type": "docker", "status": "running"},
        {"id": 3, "name": "php-dev", "project_name": "org/php-app", "app_type": "php", "status": "running"},
    ], {"org/app"}, {"org/app": ["org/app-demo"], "other/app": ["third-party"]})
    assert known and apps == [{"id": 1, "project": "org/app", "status": "running"}]
    assert f([None], {"org/app"}, {}) == ([], False)


def test_management_requires_a_fresh_serverkit_mapping_and_source_opt_in():
    f = _load()["managed_projects"]
    assert f({"org/app": ["js", "idle-managed"],
              ".serverkit": {"fresh": True, "served": {"org/app": ["org/app-demo"]}}}) == (
                  {"org/app"}, {"org/app": ["org/app-demo"]}, True)
    assert f({"org/app": ["js", "idle-managed"],
              ".serverkit": {"fresh": False, "served": {}}}) == (set(), {}, False)


def test_no_opted_in_served_app_means_no_activity_polling_needed():
    f = _load()["has_served_managed_project"]
    assert not f(set(), {"org/app": ["demo"]})
    assert not f({"org/app"}, {"org/app": []})
    assert not f({"org/app"}, {"other/app": ["demo"]})
    assert f({"org/app"}, {"org/app": ["demo"]})


def test_idle_grace_then_sleep_and_activity_wakes():
    f = _load()["decide"]
    assert f("running", False, None, 100, 1800) == ("wait", 100)
    assert f("running", False, 100, 1900, 1800) == ("sleep", 100)
    assert f("sleeping", True, 100, 200, 1800) == ("wake", 200)


def test_unknown_holds_and_pins_never_sleep():
    f = _load()["decide"]
    assert f("running", False, 0, 2000, 1800, known=False) == ("wait", 2000)
    assert f("running", False, 0, 2000, 1800, held=True) == ("wait", 2000)
    assert f("running", False, 0, 2000, 1800, pinned=True) == ("wait", 2000)


def test_project_hold_is_read_from_generic_project_data():
    f = _load()["project_is_held"]
    assert f({"org/app/*": {"until": 200}}, "org/app", 100)
    assert not f({"org/app/*": {"until": 100}}, "org/app", 100)
    assert f({"org/app/*": {"until": "invalid"}}, "org/app", 100)
