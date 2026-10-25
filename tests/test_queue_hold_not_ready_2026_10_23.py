"""rig-dispatch-2026-10-23-the-queue-already-holds-tasks-the-readiness-check-would-refuse: the dispatcher asks the one readiness check about a task that is
already in the queue, by the setting `tasks.queue_check` (off | shadow | on, default off).

`off` asks nothing and writes nothing. `shadow` changes no dispatch: the task stays eligible, the first reason is said in one journal line each time the task's
findings change, and `last.json` `ready_shadow` counts the refused tasks per project. `on` holds the task with the check's first reason (hold code
`not_ready`, worded in the owner's language by the panel). Tier 1, no network.
"""
import importlib

import conftest  # noqa: F401
import pytest

PROJECT = "demo"
FILE = "---\nid: %s\nproject: demo\nsource: operator\nseverity: minor\nacceptance: \"%s\"\n---\n# T\n\nDo it.\n"
READY = "tests/test_x.py::test_it passes"
VAGUE = "it works"
ROW = {"severity": "minor", "boxes": 0, "todo": 0, "words": 50}
AUDIT = {"marks": {}, "judged": {}}


@pytest.fixture
def world(autodispatch, tmp_path, monkeypatch):
    ad = autodispatch
    elig = importlib.import_module("rigcore.dispatcher.eligibility")
    explain = importlib.import_module("rigcore.dispatcher.explain")
    taskready = importlib.import_module("rigcore.common.taskready")
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    (tmp_path / "goals").mkdir()
    monkeypatch.setattr(ad, "run_read", lambda what: [] if what == "rows" else {})
    explain._LAST.clear()
    mode = ["off"]
    real = elig._settings.get
    monkeypatch.setattr(elig._settings, "get", lambda key, project=None: mode[0] if key == taskready.QUEUE_SETTING else real(key, project))
    folder = tmp_path / "projects" / PROJECT / "docs" / "TASKS"
    folder.mkdir(parents=True)

    def put(task, acceptance):
        (folder / (task + ".md")).write_text(FILE % (task, acceptance), encoding="utf-8")
        return dict(ROW, id=task)

    return ad, explain, mode, put


def _first_reason(code, **detail):
    return importlib.import_module("rigcore.common.i18n").t("panel.taskready." + code, **detail)


def test_the_setting_is_one_registry_choice_that_is_off_by_default():
    settings = importlib.import_module("rigcore.common.settings")
    taskready = importlib.import_module("rigcore.common.taskready")
    setting = settings.BY_KEY[taskready.QUEUE_SETTING]
    assert (setting.kind, setting.default, setting.options) == ("choice", "off", ("off", "shadow", "on"))
    for language in ("en", "uk"):
        assert setting.text(language, "label") and setting.text(language, "hint")
        assert all(setting.text(language, "", option) for option in setting.options)


def test_a_queued_task_the_check_refuses_is_held_with_its_first_reason(world):
    ad, _explain, mode, put = world
    mode[0] = "on"
    row = put("demo-1-vague", VAGUE)
    ok, why, category = ad.judge_task(PROJECT, dict(row), AUDIT, {}, {})
    assert (ok, category) == (False, "other")
    assert why == "not ready for the queue: " + _first_reason("no_check") and ad.hold_code(why) == "not_ready"
    row = put("demo-2-checked", READY)
    assert ad.judge_task(PROJECT, dict(row), AUDIT, {}, {}) == (True, "", ""), "a task the check lets in is picked as before"


def test_the_first_reason_is_the_first_rule_that_refuses_and_a_note_holds_nothing(world):
    ad, _explain, mode, put = world
    mode[0] = "on"
    row = put("demo-4-scratch", "the output in .scratch/out.txt is checked by tests/test_x.py::test_it, which is not tests/test_y.py")
    ok, why, _category = ad.judge_task(PROJECT, dict(row), AUDIT, {}, {})
    assert ok is False and why == "not ready for the queue: " + _first_reason("scratch", path=".scratch/out.txt")
    row = put("demo-5-big", READY)
    path = ad.PROJECTS_ROOT + "/" + PROJECT + "/docs/TASKS/demo-5-big.md"
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text.replace("severity: minor", "severity: minor\nestimate_h: 40"))
    assert ad.judge_task(PROJECT, dict(row), AUDIT, {}, {})[0] is True, "needs_split is a note: the scout splits it, the check does not hold it"


def test_shadow_changes_no_dispatch_and_says_and_counts_what_it_would_hold(world, capsys):
    ad, explain, mode, put = world
    mode[0] = "shadow"
    state = {}
    vague, ready = put("demo-1-vague", VAGUE), put("demo-2-checked", READY)
    assert ad.judge_task(PROJECT, dict(vague), AUDIT, {}, state) == (True, "", ""), "shadow holds nothing"
    assert ad.judge_task(PROJECT, dict(ready), AUDIT, {}, state) == (True, "", "")
    said = capsys.readouterr().out
    assert said.count("demo/demo-1-vague: shadow - the readiness check would hold it: " + _first_reason("no_check")) == 1 and "demo-2-checked" not in said
    assert explain._LAST["ready_shadow"] == {PROJECT: {"count": 1, "tasks": [{"task": "demo-1-vague", "code": "no_check"}]}}
    ad.judge_task(PROJECT, dict(vague), AUDIT, {}, state)
    assert "shadow" not in capsys.readouterr().out, "one line while the findings stay the same"
    assert explain._LAST["ready_shadow"][PROJECT]["count"] == 2, "but every tick counts it"
    put("demo-1-vague", READY)
    ad.judge_task(PROJECT, dict(vague), AUDIT, {}, state)
    assert state["ready_shadow"] == {}, "a task that became ready is forgotten, so a later refusal is said again"


def test_off_asks_nothing_and_leaves_no_trace(world, capsys):
    ad, explain, mode, put = world
    state = {"ready_shadow": {"demo/demo-1-vague": "no_check"}}
    assert ad.judge_task(PROJECT, dict(put("demo-1-vague", VAGUE)), AUDIT, {}, state) == (True, "", "")
    assert capsys.readouterr().out == "" and "ready_shadow" not in explain._LAST and "ready_shadow" not in state


def test_a_check_that_cannot_read_holds_nothing(world, monkeypatch, capsys):
    ad, _explain, mode, put = world
    mode[0] = "on"
    taskready = importlib.import_module("rigcore.common.taskready")

    def broken(*_args, **_kwargs):
        raise OSError("tree unreadable")
    monkeypatch.setattr(taskready, "check_ready_text", broken)
    assert ad.judge_task(PROJECT, dict(put("demo-1-vague", VAGUE)), AUDIT, {}, {})[0] is True
    assert "demo/demo-1-vague not judged (tree unreadable)" in capsys.readouterr().out


def test_the_panel_words_the_hold_in_the_owners_language_with_a_way_out():
    holds = importlib.import_module("rigcore.panel.holds")
    why = "not ready for the queue: " + _first_reason("no_check")
    group = holds.group({"project": PROJECT, "why": why, "code": "not_ready", "category": "other"})
    assert _first_reason("no_check") in group["line"] and group["unblock"] and group["line"] != why
