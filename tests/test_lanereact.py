"""F5 (docs/plans/PLAN-fl-orchestrate-integration.md): the lane auto-react - the autodispatch tick's step that
notices a SUSTAINED gateway hold and records the ask for a plan run between the scheduled ones. The rules, one
test each: a signature seen in N (4) of the last M (8) distinct carried snapshots is sustained and asks (with the
hold rows as evidence), fewer is a blip; a hold missing from one snapshot, or only a short cooldown, does not reset
the count (B8); the tick re-reading one snapshot counts once; sightings older than the window fall out; a fired
signature re-asks no sooner than the re-ask cooldown, and then with a NEW id; a snapshot whose holds are not
`known`, or that is stale, malformed or wrong-version, is no snapshot at all. The tick's wiring: `on` writes the ask
file and the state; `dry` writes nothing; `off` does not even read the snapshot. The step is pure and rules-only: no
model call, one file read the carry already paid for, one file written (by the tick) when it fires."""
import json
import os
import time

import conftest

import rigcore.dispatcher.knobs as knobs
import rigcore.dispatcher.lanereact as lanereact

NOW = 1_797_000_000.0
CARRY = 900.0                          # litellm-usage-push runs every 15 min
SEEN_N, WINDOW_M = 4, 8                # the defaults: 4 sightings in the last 8 carried snapshots
REASK = 6 * 3600.0


def row(until, model="m1", provider="prov", kind="held", why="a 429 held it"):
    return {"model": model, "provider": provider, "until": until, "why": why, "kind": kind}


def held(aliases, known=True, why=""):
    return {"known": known, "why": why, "checked": NOW, "aliases": aliases}


def snapshot(holds, written=None):
    return {"version": 2, "written": NOW - 300 if written is None else written,
            "cooldowns": {"holds": holds}}


def step(data, react, now=None, **kw):
    return lanereact.lane_react_step(data, react, now=data["written"] if now is None else now,
                                     seen_n=kw.get("seen_n", SEEN_N), window_m=kw.get("window_m", WINDOW_M),
                                     reask_s=kw.get("reask_s", REASK))


def held_for(until, alias="alias-a", model="m1"):
    return {alias: [row(until, model=model)]}


def carry(react, writes, aliases_at=None):
    """Feed one snapshot per `written` in `writes`; `aliases_at(w)` gives that snapshot's holds (default: a long one).
    Returns the last `(react, ask)` and the list of every ask."""
    asks, ask = [], None
    for w in writes:
        aliases = aliases_at(w) if aliases_at else held_for(w + 7200)
        react, ask = step(snapshot(held(aliases), written=w), react)
        if ask:
            asks.append(ask)
    return react, ask, asks


# ---- the rules, on the pure step


def test_one_sighting_does_not_ask():
    react, ask, _asks = carry({}, [NOW])
    assert ask is None
    assert react["first"] == {"alias-a|m1": NOW}


def test_three_sightings_are_a_blip_and_the_fourth_asks_with_the_holds_as_evidence():
    writes = [NOW + i * CARRY for i in range(4)]
    react, ask, asks = carry({}, writes[:3])
    assert asks == []
    react, ask, asks = carry(react, writes[3:])
    assert len(asks) == 1
    ask = asks[0]
    assert ask["version"] == 1 and len(ask["id"]) == 16
    assert ask["written"] == writes[3]
    assert "4 of the last 8" in ask["reason"]
    assert ask["evidence"]["snapshot_written"] == writes[3]
    assert ask["evidence"]["holds"] == [
        {"alias": "alias-a", "model": "m1", "provider": "prov", "kind": "held",
         "until": writes[3] + 7200, "why": "a 429 held it"}]
    assert react["fired"]["alias-a|m1"]["at"] == writes[3]


def test_the_same_carried_snapshot_read_every_tick_counts_once():
    data = snapshot(held(held_for(NOW + 7200)), written=NOW)
    react = {}
    for tick in range(10):
        react, ask = step(data, react, now=NOW + tick * 60)
        assert ask is None
    assert react["seen"] == {"alias-a|m1": [NOW]}


def test_a_hold_missing_from_one_snapshot_does_not_reset_the_count():
    # B8: the old detector dropped first-seen whenever the row was missing for one tick
    writes = [NOW + i * CARRY for i in range(6)]
    gap = writes[2]
    react, _ask, asks = carry({}, writes, lambda w: {} if w == gap else held_for(w + 7200))
    assert len(asks) == 1                                   # five sightings in six snapshots: asked at the fourth
    assert asks[0]["written"] == writes[4]


def test_a_short_cooldown_that_keeps_coming_back_is_detected():
    # B8: each snapshot holds the deployment for only 60 s (under SHORT_HOLD_S), repeatedly
    writes = [NOW + i * CARRY for i in range(4)]
    react, ask, asks = carry({}, writes, lambda w: held_for(w + 60))
    assert len(asks) == 1
    assert asks[0]["evidence"]["holds"][0]["until"] == writes[3] + 60


def test_a_row_already_expired_when_the_snapshot_was_written_is_not_a_sighting():
    writes = [NOW + i * CARRY for i in range(6)]
    react, ask, asks = carry({}, writes, lambda w: held_for(w - 5))
    assert asks == [] and react["seen"] == {}


def test_sightings_older_than_the_window_fall_out():
    writes = [NOW + i * CARRY for i in range(3)]
    react, _ask, asks = carry({}, writes)                   # three sightings
    # nine snapshots without the hold push those three out of the last 8
    later = [writes[-1] + (i + 1) * CARRY for i in range(9)]
    react, _ask, asks = carry(react, later, lambda w: {})
    assert asks == [] and react["seen"] == {}
    # the hold returns: counted from scratch, three more sightings are still a blip
    again = [later[-1] + (i + 1) * CARRY for i in range(3)]
    react, _ask, asks = carry(react, again)
    assert asks == [] and len(react["seen"]["alias-a|m1"]) == 3


def test_a_fired_signature_re_asks_only_after_the_cooldown_and_then_with_a_new_id():
    writes = [NOW + i * CARRY for i in range(4)]
    react, _ask, asks = carry({}, writes)
    first = asks[0]
    # the hold persists, snapshots keep coming: no second ask inside the window
    more = [writes[-1] + (i + 1) * CARRY for i in range(4)]
    react, _ask, asks = carry(react, more)
    assert asks == []
    # after the cooldown the same sustained hold asks again - a new moment, therefore a new id
    late = [writes[3] + REASK + 60 + i * CARRY for i in range(4)]
    react, _ask, asks = carry(react, late)
    assert len(asks) == 1
    assert asks[0]["id"] != first["id"]


def test_holds_that_are_not_known_is_no_snapshot_for_the_step():
    data = snapshot(held({}, known=False, why="restarted and has not published"))
    prior = {"snaps": [NOW - 900], "seen": {"alias-a|m1": [NOW - 900]}, "rows": {"alias-a|m1": {"until": NOW}}, "fired": {}}
    react, ask = step(data, prior)
    assert ask is None
    # the unknown reading changes nothing: the memory survives it
    assert react["seen"] == {"alias-a|m1": [NOW - 900]}


def test_the_ask_id_is_the_signature_set_and_the_moment_not_the_order_or_the_window():
    a = lanereact.lane_react_ask_id(["alias-a|m1", "alias-b|m2"], NOW)
    assert a == lanereact.lane_react_ask_id(["alias-b|m2", "alias-a|m1"], NOW)      # a set, not a list
    assert a != lanereact.lane_react_ask_id(["alias-a|m1", "alias-b|m2"], NOW + 1)  # the next ask is a new id
    assert a != lanereact.lane_react_ask_id(["alias-a|m1"], NOW)                     # a different condition


# ---- the snapshot checks, as the carried file the step reads


def _mirror(tmp_path, monkeypatch, data=None, text=None):
    path = tmp_path / "usage.json"
    path.write_text(text if text is not None else json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(knobs, "USAGE_MIRROR", str(path))
    return path


def test_snapshot_refuses_a_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(knobs, "USAGE_MIRROR", str(tmp_path / "absent.json"))
    data, why = lanereact.lane_react_snapshot(NOW)
    assert data is None and "cannot be read" in why


def test_snapshot_refuses_a_wrong_version(tmp_path, monkeypatch):
    _mirror(tmp_path, monkeypatch, data={"version": 3, "written": NOW - 60, "cooldowns": {}})
    data, why = lanereact.lane_react_snapshot(NOW)
    assert data is None and "version 3" in why


def test_snapshot_refuses_a_stale_one(tmp_path, monkeypatch):
    _mirror(tmp_path, monkeypatch, data=snapshot(held({}), written=NOW - 3660))
    data, why = lanereact.lane_react_snapshot(NOW)
    assert data is None and "min old" in why


def test_snapshot_refuses_holds_that_are_not_known(tmp_path, monkeypatch):
    _mirror(tmp_path, monkeypatch, data=snapshot(held({}, known=False, why="no holds file yet")))
    data, why = lanereact.lane_react_snapshot(NOW)
    assert data is None and "has not said" in why and "no holds file yet" in why


def test_snapshot_reads_a_fresh_known_one(tmp_path, monkeypatch):
    data_in = snapshot(held(held_for(NOW + 7200)))
    _mirror(tmp_path, monkeypatch, data=data_in)
    data, why = lanereact.lane_react_snapshot(NOW)
    assert data == data_in and why == ""


# ---- the tick's wiring (rig-autodispatch): what each mode does with a fired signal


def _three_sightings(current_written):
    """The step state after three earlier carried snapshots (15 min apart) held alias-a|m1, before `current_written`."""
    earlier = [current_written - CARRY * k for k in (3, 2, 1)]
    return {"snaps": earlier, "seen": {"alias-a|m1": list(earlier)},
            "rows": {"alias-a|m1": {"alias": "alias-a", "model": "m1", "until": current_written}}, "fired": {}}



def _tick(tmp_path, mode, mirror, ask_file):
    """A fresh rig-autodispatch with the step's knobs pointed at tmp files (env is read at import; the loader
    purges rigcore, so the re-import sees it)."""
    return conftest.load_autodispatch(tmp_path, env={
        "AUTODISPATCH_LANE_REACT": mode,
        "LITELLM_USAGE_MIRROR": str(mirror),
        "AUTODISPATCH_LANE_REACT_ASK": str(ask_file),
    })


def _write_mirror(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def test_on_writes_the_ask_file_and_the_state(tmp_path, monkeypatch, capsys):
    # the step judges by the real clock: the fixture is built around it
    now = time.time()
    mirror, ask_file = tmp_path / "usage.json", tmp_path / "plan-ask.json"
    _write_mirror(mirror, snapshot(held(held_for(now + 7200)), written=now - 300))
    mod = _tick(tmp_path, "on", mirror, ask_file)
    capsys.readouterr()
    told = []
    monkeypatch.setattr(mod, "tell", lambda text, **kw: told.append(text))
    # the state the step would have: three earlier carried snapshots held it; the one on disk is the fourth
    state = {"lane_react": _three_sightings(now - 300)}
    mod.lane_react_pass(state, dry=False)
    assert ask_file.exists()
    ask = json.loads(ask_file.read_text())
    assert ask["version"] == 1 and len(ask["id"]) == 16
    assert ask["evidence"]["holds"][0]["alias"] == "alias-a"
    assert state["lane_react"]["fired"]["alias-a|m1"]["at"]
    assert len(told) == 1 and "held" in told[0]
    out = capsys.readouterr().out
    assert "asked the planner" in out


def test_dry_writes_nothing_and_says_what_it_sees(tmp_path, monkeypatch, capsys):
    mirror, ask_file = tmp_path / "usage.json", tmp_path / "plan-ask.json"
    _write_mirror(mirror, snapshot(held(held_for(NOW + 7200))))
    mod = _tick(tmp_path, "dry", mirror, ask_file)
    state = {"lane_react": _three_sightings(NOW - 300)}
    before = json.loads(json.dumps(state))
    mod.lane_react_pass(state, dry=True)
    assert not ask_file.exists()
    assert state == before                                  # dry writes no state (the tick's own rule)
    assert not (tmp_path / "autodispatch-state" / "state.json").exists()
    out = capsys.readouterr().out
    assert "deployment(s) held right now" in out


def test_a_dry_lane_react_mode_does_not_write_even_when_the_tick_is_on(tmp_path, monkeypatch, capsys):
    # the lane-react knob is independent of the dispatch mode: `dry` must hold even when the caller says the tick is `on`
    now = time.time()
    mirror, ask_file = tmp_path / "usage.json", tmp_path / "plan-ask.json"
    _write_mirror(mirror, snapshot(held(held_for(now + 7200)), written=now - 300))
    mod = _tick(tmp_path, "dry", mirror, ask_file)
    state = {"lane_react": _three_sightings(now - 300)}
    before = json.loads(json.dumps(state))
    mod.lane_react_pass(state, dry=False)
    assert not ask_file.exists()
    assert state == before
    out = capsys.readouterr().out
    assert "deployment(s) held right now" in out


def test_off_does_not_even_read_the_snapshot(tmp_path, monkeypatch, capsys):
    mirror, ask_file = tmp_path / "usage.json", tmp_path / "plan-ask.json"
    _write_mirror(mirror, snapshot(held(held_for(NOW + 7200))))
    mod = _tick(tmp_path, "off", mirror, ask_file)
    capsys.readouterr()
    mod.lane_react_pass({"lane_react": {}}, dry=False)
    assert not ask_file.exists()
    assert capsys.readouterr().out == ""


# ---- a malformed carried file never raises (I10: the step must not stop the tick)


def test_snapshot_refuses_a_non_object_json(tmp_path, monkeypatch):
    for text in ("[]", "3", '"x"', "null"):
        _mirror(tmp_path, monkeypatch, text=text)
        data, why = lanereact.lane_react_snapshot(NOW)
        assert data is None and "not a JSON object" in why


def test_snapshot_refuses_a_string_version_or_written(tmp_path, monkeypatch):
    _mirror(tmp_path, monkeypatch, data={"version": "two", "written": NOW - 60, "cooldowns": {}})
    data, why = lanereact.lane_react_snapshot(NOW)
    assert data is None and "non-numeric" in why
    _mirror(tmp_path, monkeypatch, data={"version": 2, "written": "yesterday", "cooldowns": {}})
    data, why = lanereact.lane_react_snapshot(NOW)
    assert data is None and "non-numeric" in why


def test_snapshot_refuses_non_object_cooldowns_holds_and_aliases(tmp_path, monkeypatch):
    for cooldowns in ([], {"holds": []}, {"holds": {"known": True, "aliases": []}}):
        _mirror(tmp_path, monkeypatch, data={"version": 2, "written": NOW - 60, "cooldowns": cooldowns})
        data, why = lanereact.lane_react_snapshot(NOW)
        assert data is None and why


def test_step_ignores_rows_that_are_not_objects_or_have_a_string_until():
    aliases = {"alias-a": ["junk", {"model": "m1", "until": "soon"}, row(NOW + 7200)], "alias-b": "junk"}
    react, ask = step(snapshot(held(aliases)), {}, NOW)
    assert ask is None
    assert set(react["first"]) == {"alias-a|m1"}


def test_the_pass_on_a_non_object_mirror_neither_raises_nor_writes(tmp_path, monkeypatch, capsys):
    mirror, ask_file = tmp_path / "usage.json", tmp_path / "plan-ask.json"
    mirror.write_text("[1, 2]", encoding="utf-8")
    mod = _tick(tmp_path, "on", mirror, ask_file)
    capsys.readouterr()
    state = {"lane_react": {}}
    mod.lane_react_pass(state, dry=False)
    assert not ask_file.exists() and state == {"lane_react": {}}
