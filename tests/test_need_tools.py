"""rig-canvas-2026-10-06-tools-on-demand, item 1: a room asks for a tool set (`need_tools_v1`) and the task moves to an heir that has it.

The call and the rules are pure (`rigcore.needtools`); the pass (`rigcore.supervise.needtools`) is run with the canvas, the records and the
handover replaced by recorders, so what is pinned is the decision: who is offered the tool, what a refusal says, what the heir is made with,
that a second ask and an unknown set get a sentence and no room, and that a failed handover is tried again.
"""
import io
import os

import pytest

import conftest

TABLE = {"profiles": {"lib": {"canvas_profile": "worker-lib"}, "site": {"canvas_profile": "worker-site"},
                      "lib-site": {"canvas_profile": "worker-lib-site", "guard": "lib"}, "app": {"canvas_profile": "worker-app"}},
         "need_tools": {"sets": {"browser": {"worker-lib": "worker-lib-site", "worker-app": "worker-site"},
                                 "all": {"worker-lib": "worker-lib-site", "worker-app": "default"}}}}
CID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def N(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.needtools as needtools
    return needtools


def _call(set_name="browser", why="check the page", event_id="e1", via="action"):
    ev = {"id": event_id, "kind": "ActionEvent", "tool_name": "need_tools_v1"}
    if via == "action":
        ev["action"] = {"set": set_name, "why": why}
    else:
        ev["tool_call"] = {"arguments": '{"set": "%s", "why": "%s"}' % (set_name, why)}
    return ev


# ------------------------------------------------------------------------------------------------------------- the pure half
def test_the_call_is_read_from_the_action_or_from_the_json_the_canvas_keeps(N):
    assert N.call_of(_call("Browser", "look")) == ("browser", "look")
    assert N.call_of(_call("all", "x", via="json")) == ("all", "x")
    assert N.call_of({"kind": "ActionEvent", "tool_name": "terminal", "action": {"set": "x"}}) is None
    assert N.call_of(dict(_call(), kind="ObservationEvent")) is None
    assert N.call_of({"kind": "ActionEvent", "tool_name": "need_tools_v1", "action": {}}) is None


def test_the_tool_is_offered_to_the_named_profiles_when_a_set_leads_elsewhere(N):
    assert N.offered(TABLE, "worker-lib") and N.offered(TABLE, "worker-app")
    assert not N.offered(TABLE, "worker-site") and not N.offered(TABLE, "") and not N.offered(TABLE, "reviewer")
    assert not N.offered(TABLE, "worker-lib-site"), "the upgraded profile has no sets of its own"
    assert not N.offered({}, "worker-lib") and not N.offered({"need_tools": {"sets": {"a": "b"}}}, "worker-lib")
    assert not N.offered({"need_tools": {"sets": {"a": {"x": "x"}}}}, "x"), "nothing to ask for: every set is this profile"
    assert not N.offered(TABLE, "worker-lib", upgraded=True), "the heir of a room that used its upgrade is not offered it again"


def test_sets_are_per_offering_profile(N):
    assert N.sets_of(TABLE, "worker-lib") == {"browser": "worker-lib-site", "all": "worker-lib-site"}
    assert N.sets_of(TABLE, "worker-app") == {"browser": "worker-site", "all": "default"}
    assert N.sets_of(TABLE, "") == {} and N.sets_of(TABLE, None) == {}


def test_upgrade_target_refuses_an_unknown_set_a_second_ask_and_a_set_the_room_has(N):
    assert N.upgrade_target(TABLE, {}, "worker-lib", "browser") == ("worker-lib-site", "")
    assert N.upgrade_target(TABLE, {}, "worker-app", "all") == ("default", "")
    assert N.upgrade_target(TABLE, {}, "worker-lib", "nope") == (None, "unknown")
    assert N.upgrade_target(TABLE, {}, "worker-lib", "serverkit") == (None, "unknown"), "no PHP/app set for a library room"
    assert N.upgrade_target(TABLE, {"tools_upgrade": {"set": "browser"}}, "worker-lib-site", "all") == (None, "used")
    same = {"need_tools": {"sets": {"x": {"worker-app": "worker-app"}}}}
    assert N.upgrade_target(same, {}, "worker-app", "x") == (None, "have")


def test_lib_guarded_reads_the_guard_of_the_profile_row_else_its_key(N):
    assert N.lib_guarded(TABLE, "worker-lib") and N.lib_guarded(TABLE, "worker-lib-site")
    assert not N.lib_guarded(TABLE, "worker-site") and not N.lib_guarded(TABLE, "default") and not N.lib_guarded(TABLE, "worker-app")
    assert not N.lib_guarded({}, "worker-lib")


def test_the_schema_is_small_static_and_requires_the_two_fields(N):
    import json
    spec = N.NEED_TOOLS_SPEC
    assert len(json.dumps(spec)) < 700, "the schema rides on every call of a room that is offered it"
    assert spec["name"] == "need_tools_v1" and spec["parameters"]["required"] == ["set", "why"]
    assert "enum" not in spec["parameters"]["properties"]["set"], "a set added to the data must not change the schema (a change is need_tools_v2)"


# ----------------------------------------------------------------------------------------------------- who is offered, who keeps it
def _dispatch(tmp_path, monkeypatch, table):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D
    monkeypatch.setattr(D, "worker_table", lambda: table)
    monkeypatch.setattr(D, "starting_instruction", lambda: "")
    return D


def _names(D, **kw):
    spec = D.room_spec(kw.pop("role", "task"), "brief", ["libs/x"], room_cid=CID, hook_config={}, **kw)
    return [t["name"] for t in D.create_body(spec, "pid", {})["client_tools"]]


def test_a_worker_room_is_given_the_tool_only_where_the_table_says(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, TABLE)
    assert _names(D, agent_profile="worker-lib") == [D._outcome.OUTCOME_TOOL_SPEC["name"], "need_tools_v1"]
    assert _names(D, agent_profile="worker-site") == [D._outcome.OUTCOME_TOOL_SPEC["name"]]
    assert _names(D, role="reviewer", agent_profile="reviewer") == []
    off = _dispatch(tmp_path, monkeypatch, {})
    assert _names(off, agent_profile="worker-lib") == [off._outcome.OUTCOME_TOOL_SPEC["name"]]            # a fresh host changes nothing


def test_the_heir_of_an_upgraded_room_is_not_offered_the_tool_again(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, TABLE)
    rows = {"parent-upgraded": {"tools_upgrade": {"set": "browser", "profile": "worker-lib-site"}}, "parent-plain": {"objective": "x"}}
    monkeypatch.setattr(D._records, "recall_goal", lambda cid: rows.get(cid, {}))
    outcome = D._outcome.OUTCOME_TOOL_SPEC["name"]
    assert _names(D, role="heir", agent_profile="worker-lib", inherit_from="parent-plain") == [outcome, "need_tools_v1"]
    assert _names(D, role="heir", agent_profile="worker-lib", inherit_from="parent-upgraded") == [outcome], "a ceiling heir of the upgraded room"
    assert _names(D, role="heir", agent_profile="worker-app", inherit_from="parent-upgraded") == [outcome]
    assert _names(D, role="heir", agent_profile="worker-lib", inherit_from="") == [outcome, "need_tools_v1"]


def _tags(D, monkeypatch, tags, row):
    monkeypatch.setattr(D._canvas, "oh_get", lambda path, **kw: {"tags": tags})
    monkeypatch.setattr(D._records, "recall_goal", lambda cid: row)


def test_an_upgraded_room_keeps_its_profile_for_every_heir(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, TABLE)
    up = {"tools_upgrade": {"set": "browser", "profile": "worker-lib-site"}}
    _tags(D, monkeypatch, {"agentprofile": "default", "project": "libs/x", "task": "t"}, {})
    assert D.heir_profile(CID) == "worker-lib", "without the record a library task goes back to the library profile"
    _tags(D, monkeypatch, {"agentprofile": "worker-lib-site", "project": "libs/x", "task": "t"}, up)
    assert D.heir_profile(CID) == "worker-lib-site", "a guarded upgrade is kept"
    app = {"tools_upgrade": {"set": "all", "profile": "default"}}
    _tags(D, monkeypatch, {"agentprofile": "default", "project": "kontrl", "task": "t"}, app)
    assert D.heir_profile(CID) == "default", "a non-library task keeps whatever it was upgraded to"


def test_a_library_tasks_heir_never_leaves_the_lib_guard_whatever_the_record_says(tmp_path, monkeypatch):
    """The escape the data must not allow: `default` and `worker-site` carry no lib guard (run_e2e on a consumer's canonical checkout, remove_app)."""
    D = _dispatch(tmp_path, monkeypatch, TABLE)
    for upgraded in ("default", "worker-site", "worker-app"):
        for project in ("libs/@foundation", "components/pie-js"):
            row = {"tools_upgrade": {"set": "all", "profile": upgraded}}
            _tags(D, monkeypatch, {"agentprofile": upgraded, "project": project, "task": "t"}, row)
            assert D.heir_profile(CID) == "worker-lib", (upgraded, project)


def test_the_record_travels_to_every_later_heir():
    import rigcore.handover as H
    assert "tools_upgrade" in H.CARRY_KEYS


# ------------------------------------------------------------------------------------------------------------------ the pass
class World:
    def __init__(self, monkeypatch, row=None, current="worker-lib", offered=True, table=None):
        table = table or TABLE
        import rigcore.supervise.needtools as P
        self.P = P
        self.row = dict({"objective": "do it", "projects": ["libs/x"], "task": "t1", "branch": "task/t1"}, **(row or {}))
        self.said, self.handovers, self.saved, self.cards = [], [], [], []
        self.heir = "heir-1"
        monkeypatch.setattr(P._dispatch, "worker_table", lambda: table)
        monkeypatch.setattr(P._dispatch, "agent_profile_id", lambda name, fresh=False: "pid-" + name if offered else "")
        monkeypatch.setattr(P._records, "recall_goal", lambda cid: self.row)
        monkeypatch.setattr(P._records, "save_goal", lambda cid, row: self.saved.append(dict(row)))
        monkeypatch.setattr(P._records, "update_goal", lambda cid, fn, light=False: (fn(self.row), self.row)[1])
        monkeypatch.setattr(P, "_current_profile", lambda cid: current)
        monkeypatch.setattr(P._room, "inject", lambda key, cid, text, via=None: self.said.append(text) or True)
        monkeypatch.setattr(P._handover, "task_branch_of", lambda cid, row, projects: "task/t1")
        monkeypatch.setattr(P._handover, "backfill_task_from_branch", lambda row, projects: False)
        monkeypatch.setattr(P._handover, "open_findings", lambda row: [])
        monkeypatch.setattr(P._handover, "_hand_over", self._hand_over)
        monkeypatch.setattr(P._check, "task_block_for", lambda cid, row, worktree="": "TASK BLOCK")
        monkeypatch.setattr(P._git, "branch_load", lambda project, branch: 2)
        monkeypatch.setattr(P._notify, "card_note", lambda cid, text, keyboard=None: self.cards.append((cid, text)))

    def _hand_over(self, key, cid, chat_id, thread, row, projects, branch, text, notice, carry=None, heir_lane=None, agent_profile=None):
        self.handovers.append(dict(text=text, notice=notice, carry=carry, agent_profile=agent_profile, branch=branch))
        return self.heir

    def serve(self, *events):
        return self.P.serve("k", CID, 1, 2, list(events))


def test_a_known_set_hands_the_task_to_an_heir_on_the_profile_that_has_it(monkeypatch):
    w = World(monkeypatch)
    assert w.serve(_call("browser", "check the page")) is True
    (h,) = w.handovers
    assert h["agent_profile"] == "worker-lib-site" and h["branch"] == "task/t1"
    assert h["text"].startswith("TASK BLOCK") and "`browser`" in h["text"] and "check the page" in h["text"] and "Do not ask for tools again" in h["text"]
    assert "Branch state" in h["text"]
    assert h["carry"]["tools_upgrade"] == {"set": "browser", "profile": "worker-lib-site", "from": "worker-lib", "why": "check the page"}
    assert h["carry"]["objective"] == "TASK BLOCK" and "%s" in h["notice"] and "worker-lib-site" in h["notice"]
    assert w.cards and w.cards[0][0] == w.heir and "worker-lib-site" in w.cards[0][1], "the card notes it"
    assert w.said == [], "the room is not told anything: it is stopped by the handover"


def test_an_unknown_set_gets_a_sentence_listing_the_sets_and_no_room(monkeypatch):
    w = World(monkeypatch)
    assert w.serve(_call("gpu")) is True
    assert w.handovers == [] and len(w.said) == 1 and "no tool set `gpu`" in w.said[0] and "all, browser" in w.said[0] and "serverkit" not in w.said[0]
    assert w.serve(_call("gpu")) is False, "the same call is not answered twice"


def test_a_second_ask_in_the_same_task_is_refused(monkeypatch):
    w = World(monkeypatch, row={"tools_upgrade": {"set": "browser", "profile": "worker-lib-site"}}, current="worker-lib-site")
    assert w.serve(_call("all", event_id="e2")) is True
    assert w.handovers == [] and "already used" in w.said[0]


def test_a_set_the_room_already_has_is_not_started_again(monkeypatch):
    same = {"need_tools": {"sets": {"serverkit": {"worker-app": "worker-app"}}}}
    w = World(monkeypatch, current="worker-app", table=same, row={"projects": ["kontrl"]})
    w.serve(_call("serverkit"))
    assert w.handovers == [] and "already have" in w.said[0]


def test_an_app_room_asking_for_everything_gets_the_default_profile_and_a_library_room_gets_only_a_guarded_one(monkeypatch):
    app = World(monkeypatch, current="worker-app", row={"projects": ["kontrl"]})
    assert app.serve(_call("all")) is True and app.handovers[0]["agent_profile"] == "default"
    lib = World(monkeypatch, current="worker-lib", row={"projects": ["libs/@foundation"]})
    assert lib.serve(_call("all")) is True and lib.handovers[0]["agent_profile"] == "worker-lib-site"


def test_a_library_task_is_never_upgraded_to_a_profile_without_the_lib_guard_whatever_the_data_says(monkeypatch):
    """The table is data and can be wrong: `all` -> `default` for a library room would let it run_e2e on a consumer's canonical checkout and
    call remove_app. The pass checks the guard itself and answers like any refusal."""
    bad = {"profiles": TABLE["profiles"], "need_tools": {"sets": {"all": {"worker-lib": "default"}, "browser": {"worker-lib": "worker-site"}}}}
    for name in ("all", "browser"):
        for project in ("libs/@foundation", "components/pie-js"):
            w = World(monkeypatch, current="worker-lib", table=bad, row={"projects": [project]})
            assert w.serve(_call(name)) is True
            assert w.handovers == [] and "cannot start a room" in w.said[0], (name, project)
    ok = World(monkeypatch, current="worker-lib", table=bad, row={"projects": ["kontrl"]})        # the same data is fine for a task that is not a library's
    assert ok.serve(_call("all")) is True and ok.handovers[0]["agent_profile"] == "default"


def test_a_canvas_that_cannot_say_which_profile_the_room_runs_on_is_asked_again_not_answered(monkeypatch):
    """`""` is a room built from the settings (no sets), so an error must not look like it: that would refuse the call for a reason that is not true."""
    w = World(monkeypatch, current=None)
    assert w.serve(_call("browser")) is False
    assert w.handovers == [] and w.said == [] and "tools_asked" not in w.row, "nothing said, nothing marked: the next pass reads the call again"
    monkeypatch.setattr(w.P, "_current_profile", lambda cid: "worker-lib")
    assert w.serve(_call("browser")) is True and w.handovers[0]["agent_profile"] == "worker-lib-site"


def test_current_profile_is_none_on_a_canvas_error_and_empty_for_a_room_with_no_profile_tag(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.supervise.needtools as P

    def boom(path, **kw):
        raise RuntimeError("canvas down")
    monkeypatch.setattr(P._canvas, "oh_get", boom)
    assert P._current_profile(CID) is None
    monkeypatch.setattr(P._canvas, "oh_get", lambda path, **kw: {"tags": {}})
    assert P._current_profile(CID) == ""
    monkeypatch.setattr(P._canvas, "oh_get", lambda path, **kw: {"tags": {"agentprofile": "worker-lib"}})
    assert P._current_profile(CID) == "worker-lib"


def test_a_profile_the_canvas_does_not_offer_is_said_not_guessed(monkeypatch):
    w = World(monkeypatch, offered=False)
    w.serve(_call("browser"))
    assert w.handovers == [] and "cannot start a room" in w.said[0]


def test_a_failed_handover_is_tried_again_and_a_served_call_is_not(monkeypatch):
    w = World(monkeypatch)
    monkeypatch.setattr(w.P._handover, "_hand_over", lambda *a, **kw: None)
    assert w.serve(_call("browser")) is False
    assert "tools_asked" not in w.saved[-1], "not marked served: the next pass reads the call again"
    w.row["tools_asked"] = "e1"
    assert w.serve(_call("browser", event_id="e1")) is False and not w.said


def test_nothing_happens_for_a_room_with_no_goal_a_handed_over_room_or_a_host_with_no_sets(monkeypatch):
    for row in ({"objective": ""}, {"handed_over": "x"}, {"merged": True}, {"task_parked": True}):
        w = World(monkeypatch, row=row)
        assert w.serve(_call("browser")) is False and w.handovers == [] and w.said == [], row
    w = World(monkeypatch)
    monkeypatch.setattr(w.P._dispatch, "worker_table", lambda: {})
    assert w.serve(_call("browser")) is False and w.handovers == []
    assert World(monkeypatch).serve({"id": "x", "kind": "ActionEvent", "tool_name": "terminal"}) is False


# ------------------------------------------------------------------------------------------------------------------- wiring
def test_the_hand_over_passes_the_profile_on_only_when_one_is_given():
    src = io.open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "handover.py"), encoding="utf-8").read()
    assert '**({"agent_profile": agent_profile} if agent_profile else {})' in src and "heir_lane=None, agent_profile=None" in src


def test_the_loop_serves_the_call_on_any_status():
    src = io.open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "loop.py"), encoding="utf-8").read()
    before = src.split('_guard("need tools:"', 1)[0].rstrip().rsplit("\n", 1)[-1]
    assert before.strip() == "if fresh:", before            # on any status: a room may call the tool and end its turn in the same breath
    assert "_needtools.serve, *p.ids, evs" in src


def test_the_texts_exist_in_both_catalogues_and_the_model_texts_are_english(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.common.i18n as I
    for key in ("needtools_heir", "needtools_refused_unknown", "needtools_refused_used", "needtools_refused_have", "needtools_refused_unavailable"):
        assert key in I.MODEL_KEYS and I.MSG_EN[key] and I.tr(key, *("a", "b")[:I.MSG_EN[key].count("%s")])
    for lang in ("en", "uk"):
        cat = I.catalogue(lang)
        assert "{set}" in cat["needtools.notice"] and "{heir}" in cat["needtools.notice"] and "{why}" in cat["needtools.card"], lang
