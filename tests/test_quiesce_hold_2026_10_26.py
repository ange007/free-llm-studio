"""rig-host-2026-10-26-a-quiesce-waits-for-rooms-the-bridge-keeps-starting: a quiesce no longer waits for rooms to end.

`rig-layout quiesce --apply` on 109 sets the rig-wide hold (`rigcore.common.quiescehold`) and pauses every live room through the panel's own
`stop`; `unquiesce --apply` lifts the hold first, then continues exactly the rooms it paused. The bridge side refuses a start at its doors
(`admission.may_start`, `dispatch.create_room`) while the hold stands. Fixture tests on a scratch tree, no network.
"""
import json
import os
import types

import pytest

import conftest
import rigconf
import rigcore.admission as admission
import rigcore.common.quiescehold as quiescehold

LAYOUT = os.path.join(conftest.REPO_ROOT, "rig", "rig-layout")
LIVE = ["aaaa1111-room-a", "bbbb2222-room-b", "cccc3333-room-ended"]


def _layout():
    return conftest._load_module_from_path(LAYOUT, "rig_layout", {})


@pytest.fixture
def dev(tmp_path, monkeypatch):
    root = tmp_path / "dev"
    os.makedirs(os.path.join(str(root), "var", "lib"))
    monkeypatch.setattr(rigconf, "CONF", str(root / "etc" / "rig.conf"))
    for name in ("APP_HOST_PROJECTS_ROOT", "SK_CANON", "CANON_ROOT", "PROJECTS_ROOT", "PROJECTS_MOUNT"):
        monkeypatch.delenv(name, raising=False)
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"live_room_ids": LIVE, "panel-room cccc3333-room-ended stop": [0, "409"]}))   # the third ended before its stop
    mod = _layout()
    calls = []
    real = mod.panel_room

    def record(host, cid, action):
        calls.append((cid, action, os.path.exists(host.p(mod.QUIESCE_HOLD))))      # the last: was the hold standing when the panel was asked
        return real(host, cid, action)
    monkeypatch.setattr(mod, "panel_room", record)
    return mod, root, str(answers), calls


def _run(mod, root, answers, verb, *flags):
    return mod.host_main(["dev", verb, "--prefix", str(root), "--run", answers] + list(flags))


def _hold(root):
    return os.path.join(str(root), "var/lib/rig/quiesce-hold.json")


def _journal(root):
    return json.load(open(os.path.join(str(root), "var/lib/rig-layout/journal.json")))


def test_quiesce_sets_the_hold_and_pauses_every_live_room_through_the_panel(dev):
    mod, root, answers, calls = dev
    assert _run(mod, root, answers, "quiesce", "--apply") == 0                 # nothing is left running: it did not wait for the rooms to end
    assert os.path.isfile(_hold(root))
    assert [(c, a) for c, a, _held in calls] == [(cid, "stop") for cid in LIVE]
    assert all(held for _c, _a, held in calls), "the hold was set before the first room was paused"
    says = [s["say"] for s in _journal(root)["segments"]["quiesce"]]
    assert says.index(next(s for s in says if s.startswith("hold: "))) < says.index("pause room aaaa1111-room-a (panel stop)")
    assert "pause room cccc3333-room-ended (panel stop)" not in says, "a room whose stop found it ended has nothing to continue"
    assert quiescehold.QUIESCE_HOLD_FILE == mod.QUIESCE_HOLD, "the file rig-layout writes is the file the bridge reads"


def test_a_dry_run_lists_the_rooms_it_would_pause_and_changes_nothing(dev, capsys):
    mod, root, answers, calls = dev
    assert _run(mod, root, answers, "quiesce") == 0
    out = capsys.readouterr().out
    assert "would hold: no room of any kind starts or resumes" in out
    assert all("would pause room %s (panel stop)" % cid in out for cid in LIVE)
    assert calls == [] and not os.path.exists(_hold(root))


def test_unquiesce_lifts_the_hold_then_continues_exactly_the_rooms_it_paused(dev):
    mod, root, answers, calls = dev
    _run(mod, root, answers, "quiesce", "--apply")
    del calls[:]
    assert _run(mod, root, answers, "unquiesce", "--apply") == 0
    assert [(c, a) for c, a, _held in calls] == [("bbbb2222-room-b", "continue"), ("aaaa1111-room-a", "continue")]    # exactly the paused ones
    assert not any(held for _c, _a, held in calls), "the hold is lifted before a room is continued (the panel refuses a continue under it)"
    assert not os.path.exists(_hold(root)) and _journal(root)["segments"] == {}


def test_a_second_quiesce_pass_finds_the_hold_done_and_writes_it_once(dev):
    mod, root, answers, _calls = dev
    _run(mod, root, answers, "quiesce", "--apply")
    assert _run(mod, root, answers, "quiesce", "--apply") == 0
    says = [s["say"] for s in _journal(root)["segments"]["quiesce"]]
    assert sum(1 for s in says if s.startswith("hold: ")) == 1
    _run(mod, root, answers, "unquiesce", "--apply")
    assert not os.path.exists(_hold(root))                                     # one undo lifts it


def test_a_stop_the_panel_does_not_answer_is_an_error_and_the_hold_stands(dev):
    mod, root, answers, calls = dev
    said = json.load(open(answers))
    said["panel-room bbbb2222-room-b stop"] = [1, ""]                         # the panel did not answer
    json.dump(said, open(answers, "w"))
    with pytest.raises(RuntimeError, match="bbbb2222"):
        _run(mod, root, answers, "quiesce", "--apply")
    assert os.path.isfile(_hold(root)), "the hold stands: nothing new starts while the operator looks"


def test_the_admission_door_refuses_every_kind_of_start_while_the_hold_stands(tmp_path, monkeypatch):
    hold = tmp_path / "quiesce-hold.json"
    door = admission._quiesce                                              # the module admission itself holds (a test run may reload rigcore)
    monkeypatch.setattr(door, "QUIESCE_HOLD_FILE", str(hold))
    monkeypatch.setattr(door, "QUIESCE_HOLD_FILE_RO", str(tmp_path / "nowhere" / "quiesce-hold.json"))
    assert door.quiesce_hold_refusal() == ""
    hold.write_text("{}")
    said = admission._i18n.t("admission.quiesce_hold")
    assert said != "admission.quiesce_hold"                                # the sentence is in the catalogue
    for kind in ({}, {"reviewer": True}, {"owner": True}, {"operator": True}, {"grant": False}, {"replaces": "heir-of-aaaa"}):
        assert admission.may_start(["proj"], "task", **kind) == (False, said), kind


def test_the_one_room_creation_refuses_while_the_hold_stands(tmp_path, monkeypatch):
    import rigcore.dispatch as dispatch
    hold = tmp_path / "quiesce-hold.json"
    monkeypatch.setattr(dispatch._quiesce, "QUIESCE_HOLD_FILE", str(hold))
    monkeypatch.setattr(dispatch._quiesce, "QUIESCE_HOLD_FILE_RO", str(tmp_path / "nowhere" / "quiesce-hold.json"))
    hold.write_text("{}")
    posted = []
    spec = types.SimpleNamespace(hook_config={"x": 1}, projects=[])
    with pytest.raises(dispatch.RoomNotBuilt):
        dispatch.create_room(spec, post=lambda path, body: posted.append(path))
    assert posted == [], "no create request reached the canvas"
