"""A project's level, its pause and its list: one answer (audit 2026-10-22, F9).

Owner decision 2026-10-22: a paused or held project stops AUTO-MERGE too - the merge pass reads holds; approved work waits for the owner's merge button or
for the end of the pause. And an unlisted project reads `off` to the dispatcher AND the panel (the panel used to call its tasks `queued` while the dispatcher
held them), with one definition of a project directory. `rigcore.common.projectmode` answers the first two, `rigcore.common.projectlist` the third.
"""
import json
import os

import pytest

import conftest
from test_auto_merge_pass_reads_once_per_project import _row, _wire  # noqa: F401  (the merge pass wired to a stub canvas)

import rigcore.common.holds as holds
import rigcore.common.projectlist as projectlist
import rigcore.common.projectmode as pm

ROOT = conftest.REPO_ROOT
RC = os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore")
LISTED = {"kontrl": {"level": "auto-merge"}, "vicus": "auto-merge", "docs": {"level": "auto-review"}, "dead": {"level": "off"}}
NOW = 2_000_000_000.0


def _pause(folder, project, task=holds.PROJECT, **kw):
    entry, refused = holds.hold(str(folder), project, task, "owner", "paused for the test", now=NOW, indefinite=kw.pop("indefinite", True), **kw)
    assert entry and not refused
    return entry


# ------------------------------------------------------------------------------------------------ the merge pass reads holds

def test_a_paused_project_merges_nothing_by_itself_and_a_released_one_does(bridge):
    import rigcore.common.config as cfg
    rows = {"a": _row("a-x"), "b": _row("b-x", projects=["q"])}
    seen = _wire(bridge, rows, {"p": {"task/a-x": "h1"}, "q": {"task/b-x": "h2"}})
    holds.hold(cfg.SNAP_DIR, "p", holds.PROJECT, "owner", "paused", indefinite=True)
    assert [item[0] for item in bridge.module._automerge_rows()] == ["b"]
    bridge.module.auto_merge_pass()
    assert seen["cond"] == ["b"] and len(seen["calls"]) == 1             # the paused project's branches are not even read
    assert holds.give_back(cfg.SNAP_DIR, "p", holds.PROJECT)
    seen["cond"].clear()
    bridge.module.auto_merge_pass()
    assert sorted(seen["cond"]) == ["a", "b"]                            # the pause ended: its work is walked again


def test_a_hold_on_one_task_stops_that_tasks_automatic_merge_and_no_other(bridge):
    import rigcore.common.config as cfg
    rows = {"a": _row("a-x"), "b": _row("b-x")}
    _wire(bridge, rows, {"p": {"task/a-x": "h1", "task/b-x": "h2"}})
    holds.hold(cfg.SNAP_DIR, "p", "a-x", "an-agent", "took it by hand", hours=2)
    assert [item[0] for item in bridge.module._automerge_rows()] == ["b"]


def test_a_merge_scheduled_before_the_pause_is_taken_back_so_its_card_does_not_promise_one(bridge):
    import rigcore.common.config as cfg
    rows = {"a": _row("a-x", automerge_at=1.0, automerge_key="h1:ok", automerge_stopped=False)}
    _wire(bridge, rows, {"p": {"task/a-x": "h1"}})
    holds.hold(cfg.SNAP_DIR, "p", holds.PROJECT, "owner", "paused", indefinite=True)
    assert bridge.module._automerge_rows() == []
    import rigcore.records as records
    saved = records.recall_goal("a")
    assert "automerge_at" not in saved and "automerge_key" not in saved and saved["task"] == "a-x"


def test_the_owners_own_merge_button_is_not_a_hold_it_is_what_a_paused_project_waits_for():
    source = open(os.path.join(RC, "decide.py"), encoding="utf-8").read()
    pass_body = source.split("def _automerge_rows():", 1)[1].split("def _automerge_needs_head", 1)[0]
    assert "merge_hold" in pass_body
    card_body = source.split("def card_merge(", 1)[1].split("def take_reviews", 1)[0]
    assert "merge_hold" not in card_body and "_projectmode" not in card_body       # the button's own path does not ask the pause


# ------------------------------------------------------------------------------------------------ one answer

def test_what_merges_by_itself_is_the_level_minus_the_paused(tmp_path):
    _pause(tmp_path, "kontrl")
    assert pm.at_level(LISTED, pm.AUTOMERGE) == {"kontrl", "vicus"}              # the level alone
    assert pm.automerging(LISTED, str(tmp_path), NOW) == {"vicus"}              # kontrl is paused
    assert holds.give_back(str(tmp_path), "kontrl", holds.PROJECT, NOW)
    assert pm.automerging(LISTED, str(tmp_path), NOW) == {"kontrl", "vicus"}


def test_a_hold_that_has_lapsed_stops_nothing(tmp_path):
    holds.hold(str(tmp_path), "kontrl", holds.PROJECT, "owner", "an hour", hours=1, now=NOW)
    assert pm.automerging(LISTED, str(tmp_path), NOW + 1800) == {"vicus"}
    assert pm.automerging(LISTED, str(tmp_path), NOW + 7200) == {"kontrl", "vicus"}


def test_the_merge_hold_names_the_task_hold_or_the_project_hold(tmp_path):
    _pause(tmp_path, "vicus", "t-1", indefinite=False)
    assert pm.merge_hold(str(tmp_path), ["vicus"], "t-1", NOW)["task"] == "t-1"
    assert pm.merge_hold(str(tmp_path), ["vicus"], "t-2", NOW) is None
    _pause(tmp_path, "vicus")
    assert holds.is_project(pm.merge_hold(str(tmp_path), ["vicus"], "t-2", NOW))
    assert pm.merge_hold(str(tmp_path), ["other", "vicus"], None, NOW) and pm.merge_hold(str(tmp_path), [], "t-2", NOW) is None


def test_an_unlisted_project_reads_off_to_the_panel_as_it_does_to_the_dispatcher(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_DENY", "the-rig")
    folder = str(tmp_path)
    for project, want in (("kontrl", None), ("docs", None), ("nobody-listed-me", "project_off"), ("dead", "project_off"), ("the-rig", "own_repo")):
        got = pm.why_no_room(project, folder, LISTED, NOW)
        assert (got or {}).get("code") == want, project
    import rigcore.common.settings as settings
    assert settings.dispatch_level("nobody-listed-me", LISTED) == "off" and settings.dispatch_level("docs", LISTED) == "auto-review"


def test_a_pause_is_said_before_an_unlisted_off_and_the_rigs_own_repository_before_both(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_DENY", "the-rig")
    _pause(tmp_path, "nobody-listed-me")
    _pause(tmp_path, "the-rig")
    assert pm.why_no_room("nobody-listed-me", str(tmp_path), LISTED, NOW)["code"] == "project_paused"
    assert pm.why_no_room("the-rig", str(tmp_path), LISTED, NOW)["code"] == "own_repo"
    holds.hold(str(tmp_path), "docs", holds.PROJECT, "owner", "for an hour", hours=1, now=NOW)
    assert pm.why_no_room("docs", str(tmp_path), LISTED, NOW)["code"] == "project_held"


def test_project_mode_is_the_whole_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_DENY", "the-rig")
    _pause(tmp_path, "kontrl")
    mode = pm.project_mode("kontrl", str(tmp_path), LISTED, NOW)
    assert (mode["listed"], mode["level"], mode["dispatch"], mode["merge_allowed"]) == (True, "auto-merge", "auto-merge", False)
    assert mode["stop"]["code"] == "project_paused" and holds.is_project(mode["held"])
    free = pm.project_mode("vicus", str(tmp_path), LISTED, NOW)
    assert free["merge_allowed"] is True and free["stop"] is None and free["held"] is None
    stranger = pm.project_mode("stranger", str(tmp_path), LISTED, NOW)
    assert (stranger["listed"], stranger["dispatch"], stranger["stop"]["code"], stranger["merge_allowed"]) == (False, "off", "project_off", False)
    assert stranger["level"] == "auto-review"                                      # what a room somebody starts by hand is judged by


def test_the_rigs_own_repository_is_the_kit_dir_not_a_literal(monkeypatch):
    monkeypatch.delenv("AUTODISPATCH_DENY", raising=False)
    monkeypatch.setattr(holds._config, "rig_setting", lambda name, default=None: "my-rig" if name == "KIT_DIR" else default)
    assert holds.never_dispatched() == {"my-rig"}
    monkeypatch.setenv("AUTODISPATCH_DENY", "a,b")
    assert holds.never_dispatched() == {"a", "b"}
    monkeypatch.setenv("AUTODISPATCH_DENY", "")
    assert holds.never_dispatched() == set()


# ------------------------------------------------------------------------------------------------ the readers

def test_the_panels_and_the_state_models_stop_are_projectmodes(tmp_path, monkeypatch):
    for rel in ("panel/rooms.py", "state/inputs.py"):
        text = open(os.path.join(RC, *rel.split("/")), encoding="utf-8").read()
        assert "_projectmode.why_no_room(" in text, rel
    rooms = open(os.path.join(RC, "panel", "rooms.py"), encoding="utf-8").read().split("def project_stop(", 1)[1].split("def cause_voided", 1)[0]
    code = rooms.split('"""')[2]                                                  # what follows the docstring
    assert "never_dispatched" not in code and "is_project" not in code and code.strip().count("\n") == 0         # no second reading of the same two facts
    from test_state_inputs import Canvas, PROJECT, env_for, items, task_file
    import rigcore.state.inputs as inputs
    env = env_for(tmp_path, Canvas(items()))
    beta = os.path.join(env.root, "beta", "docs", "TASKS")
    os.makedirs(beta)
    with open(os.path.join(beta, "beta-1-a-task.md"), "w") as handle:
        handle.write(task_file("beta-1-a-task"))
    assert inputs.gather_inputs(env)["projects"]["beta"]["stop"]["code"] == "project_off"       # nobody listed it
    monkeypatch.setattr(inputs._settings, "projects", lambda: {"beta": {"level": "auto-review"}})
    assert inputs.gather_inputs(env)["projects"]["beta"]["stop"] is None                         # listed: the dispatcher takes it
    assert inputs.gather_inputs(env)["projects"][PROJECT]["stop"]["code"] == "project_paused"    # and a pause still wins


def test_a_task_of_an_unlisted_project_is_nobodys_work_not_queued():
    from test_inbox_says_who_acts_2026_10_21 import CLEAN, row, st
    off = {"code": "project_off", "who": "", "why": ""}
    assert st.task_state(row("t"))["state"] == "queued"
    answer = st.task_state(row("t", stop=off))
    assert (answer["state"], answer["next_actor"], answer["reason"]["code"]) == ("paused", "nobody", "project_off") and st.is_stopped(answer)
    live = st.task_state(row("t", stop=off), {"status": "running"})
    assert live["state"] == "working"                                           # a room somebody started there works, whatever the dispatcher would do
    red = st.task_state(row("t", stop=off, cause=dict(CLEAN, gate="red", why="the run is red")))
    assert red["reason"]["code"] == "gate_failing"                              # the bridge hands a red room its fix round there, as in the rig's own repository
    paused = {"code": "project_paused", "who": "owner", "why": ""}
    assert st.task_state(row("t", stop=paused, cause=dict(CLEAN, gate="red", why="the run is red")))["reason"]["code"] == "project_paused"
    assert "project_off" in st.STOP_CODES and st.DISPATCHER_ONLY == ("own_repo", "project_off")


def test_the_pages_read_the_pause_through_one_function():
    text = open(os.path.join(RC, "panel", "pageactions.py"), encoding="utf-8").read()
    assert "automerge_projects(" not in text and text.count("automerging_now()") >= 4
    assert "_projectmode.automerging(rig_settings.projects(), _legacy_panel.SNAP_DIR)" in text
    inputs = open(os.path.join(RC, "state", "inputs.py"), encoding="utf-8").read()
    assert "_projectmode.automerging({project: raw}, env.snap)" in inputs
    inbox = open(os.path.join(RC, "panel", "inbox.py"), encoding="utf-8").read()
    assert "_projectmode.at_level(policy, AUTOMERGE)" in inbox


def test_a_paused_project_does_not_promise_an_automatic_merge_in_the_models_input(tmp_path, monkeypatch):
    from test_state_inputs import Canvas, PROJECT, env_for, items
    import rigcore.state.inputs as inputs
    from test_state_inputs import task_file
    env = env_for(tmp_path, Canvas(items()))                                      # PROJECT is paused by the fixture
    beta = os.path.join(env.root, "beta", "docs", "TASKS")
    os.makedirs(beta)
    with open(os.path.join(beta, "beta-1-a-task.md"), "w") as handle:
        handle.write(task_file("beta-1-a-task"))
    monkeypatch.setattr(inputs._settings, "projects", lambda: {PROJECT: {"level": "auto-merge"}, "beta": {"level": "auto-merge"}})
    projects = inputs.gather_inputs(env)["projects"]
    assert projects[PROJECT]["automerge"] is False and projects["beta"]["automerge"] is True


def test_the_unblock_texts_say_a_pause_also_stops_automatic_merging():
    for lang in ("en", "uk"):
        table = json.load(open(os.path.join(RC, "i18n", lang + ".json"), encoding="utf-8"))
        for key in ("panel.holds.line.project_paused", "panel.holds.line.project_held"):
            assert ("merges nothing by itself" in table[key]) or ("нічого не зливає сам" in table[key]), (lang, key)
    cards = open(os.path.join(ROOT, "devtools-stacks", "review-panel", "cards.js"), encoding="utf-8").read()
    assert cards.count("tr_project_off:") == 2


# ------------------------------------------------------------------------------------------------ one list of projects

def _tree(tmp_path):
    root = tmp_path / "Domains"
    for rel in ("kontrl", "vicus", ".worktrees", ".debris", "libs/@foundation", "libs/.cache", "components/pie-js", "components/poster-gen", "empty"):
        (root / rel).mkdir(parents=True)
    (root / "README.md").write_text("x")
    (root / "libs" / "note.txt").write_text("x")
    return str(root)


def test_a_project_is_a_directory_under_the_root_or_one_level_into_a_container_and_never_a_dot_directory(tmp_path):
    root = _tree(tmp_path)
    assert projectlist.list_projects(root, dirs_only=True) == ["components/pie-js", "components/poster-gen", "empty", "kontrl", "libs/@foundation", "vicus"]
    everything = projectlist.list_projects(root, with_containers=True)
    assert "README.md" in everything and "libs/note.txt" in everything and ".worktrees" not in everything
    assert projectlist.list_projects(root, dirs_only=True, with_containers=True)[:2] == ["components", "components/pie-js"]
    assert projectlist.list_projects(str(tmp_path / "nowhere")) == []


def test_a_container_that_cannot_be_listed_stands_in_for_what_is_inside_it():
    top = [".worktrees", "kontrl", "libs"]
    assert projectlist.project_paths(top, lambda container: None) == ["kontrl", "libs"]
    assert projectlist.project_paths(top, lambda container: ["a", ".b"]) == ["kontrl", "libs/a"]


def test_the_panels_listing_the_canvas_listing_and_the_state_models_agree(tmp_path, monkeypatch):
    root = _tree(tmp_path)
    from rigcore import _legacy_panel
    import rigcore.panel.stores as stores
    monkeypatch.setattr(_legacy_panel, "PROJECTS_ROOT", root, raising=False)
    assert stores.project_dirs(dirs_only=True) == projectlist.list_projects(root, dirs_only=True, with_containers=True)
    import rigcore.git as git
    import rigcore.common.backend as backend
    monkeypatch.setattr(backend, "is_canvas", lambda: True)
    listing = {"/workspace": [".worktrees", "kontrl", "libs", "components", "project", "empty"], "/workspace/libs": ["@foundation", ".cache"],
               "/workspace/components": ["pie-js"]}
    monkeypatch.setattr(git, "_subdirs", lambda path: listing[path.rstrip("/")])
    monkeypatch.setattr(git._config, "CANVAS_PROJECT_ROOT", "/workspace")
    assert git._discover_projects() == ["kontrl", "libs/@foundation", "components/pie-js", "empty"]       # no `.worktrees`, no `.cache`, no `project`
    assert git.PROJECT_CONTAINERS == projectlist.CONTAINERS


def test_no_reader_in_the_rig_core_or_a_host_script_keeps_its_own_container_list():
    for rel in ("rig-core/rigcore/state/inputs.py", "rig-core/rigcore/panel/mcp_demos.py", "rig-core/rigcore/common/dirtledger.py",
                "rig-core/rigcore/panel/stores.py", "host-scripts/project-shapes", "host-scripts/oh-hooks-apply", "host-scripts/canvas-worker-profiles"):
        text = open(os.path.join(ROOT, "devtools-stacks", *rel.split("/")), encoding="utf-8").read()
        assert '("libs", "components")' not in text and "projectlist" in text, rel
