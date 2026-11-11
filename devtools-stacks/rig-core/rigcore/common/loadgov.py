"""`rigcore.common.loadgov` - the load governor: under host pressure it stops new rooms, then pauses running rooms one a reading, and brings
them back once the pressure stays low. The decision is pure (`governor_step`); the one state file is `STORE`. HOST_SAFE.

A reading is PSI `some avg60` (percent) of CPU and IO on the hypervisor, CT 109 and VM 105, read on the hypervisor (`rig-load-governor`);
the pressure is the highest of them, a host that could not be read is no reading, never pressure. High for `HIGH_READINGS` readings in a row:
the dispatcher is held (its own hold, never `dispatch.mode`, so an owner's switch is never undone), then one running room is paused per further
high reading - the least severe task first, the latest started among equals, never the last one running. Low for `LOW_READINGS` in a row: one
room it paused is resumed per reading (oldest first), then the hold is lifted. Under the high mark for `STEADY_READINGS` in a row it gives
back as well, one item per `STEADY_STEP` readings: the pauses did not lower the pressure, so the rooms are not what raises it. Beside that, CT 109's test seats (`tests.seats`, read by `rig/pt.py`
through `seat_count`) are lowered one a high reading, never under 1, and given back at once when the pressure stays low. It resumes only rooms it paused itself and never one somebody
else moved since; a state older than `waits.LOAD_READING_STALE_S` holds nothing, so a governor that stopped keeps nothing stopped.
"""
import os
import time

import rigcore.common.budgets as _budgets
import rigcore.common.filestore as _fs
import rigcore.common.places as _places
import rigcore.common.settings as _settings
import rigcore.common.waits as _waits

STORE = "/var/lib/rig/load-governor.json"      # CT 109, beside settings.json (the one writer is `rig-load-governor tick` there)
STORE_RO = "/rig/load-governor.json"           # the same directory, read-only in the bridge's container
WHO = "load-governor"                          # `paused_by.by` of the rooms it pauses
AGENT = "free-llm/" + WHO                      # the User-Agent of its panel calls (an automatic caller: `panel.roomstops._is_automatic`)
HIGH_READINGS, LOW_READINGS = 2, 3
# Under the high mark this many readings in a row while it holds: pausing did not lower the pressure, the rooms are not its cause (2026-11-11:
# 9 rooms paused 6 h at 15-19 % while the low mark 8 % was never reached). It gives back then too, one item per STEADY_STEP readings.
STEADY_READINGS, STEADY_STEP = 15, 3
HOLD, PAUSE, RESUME, RELEASE = "hold_dispatch", "pause", "resume", "release_dispatch"
SEATS = "test_seats"                          # the action that sets CT 109's test seats; its second item is the new count


def governor_marks():
    """(mode, high, low) from the settings registry: `load.governor` (off | shadow | on), `load.high_pct`, `load.low_pct`."""
    return _settings.get("load.governor"), float(_settings.get("load.high_pct")), float(_settings.get("load.low_pct"))


def load_pressure(readings):
    """The highest `cpu`/`io` value over the hosts of `readings` (`{"hosts": {name: {"cpu": x, "io": y} | None}}`); None when no host gave one."""
    values = []
    for one in ((readings or {}).get("hosts") or {}).values():
        for key in ("cpu", "io"):
            value = (one or {}).get(key)
            if isinstance(value, (int, float)) and value == value:
                values.append(float(value))
    return max(values) if values else None


def load_level(value, high, low):
    """`high` at or over the high mark, `low` under the low mark, `mid` between, None for no reading."""
    if value is None:
        return None
    return "high" if value >= high else ("low" if value < low else "mid")


def governor_pause_order(rooms):
    """The running rooms in the order the governor pauses them: the least severe task first (`rank`, `taskfile.severity_rank`: higher is less
    severe), the latest started (`created`, epoch) first among equals."""
    return sorted(rooms, key=lambda r: (-int(r.get("rank") or 0), -float(r.get("created") or 0)))


def governor_step(state, readings, rooms, mode, high, low, now, seats=None):
    """One reading: `(state, actions)`. `rooms` are the canvas's rooms as `{cid, status, task, project, created, rank}` (None when the canvas
    could not be read: no room is paused or resumed then). `actions` are `(HOLD|PAUSE|RESUME|RELEASE, cid)` for the caller to carry out and
    record with `governor_applied`; at most one per reading. `seats` (the `tests.seats` setting, None: not governed) adds `(SEATS, "<n>")`: one
    seat fewer per high reading past `HIGH_READINGS`, never under 1, and every seat back once the low readings would give rooms back. Pure."""
    st = dict(state or {})
    paused = [dict(p) for p in st.get("paused") or []]
    spared = list(st.get("spared") or [])
    if rooms is not None:
        by_cid = {str(r.get("cid")): r for r in rooms}
        kept = []
        for one in paused:
            room = by_cid.get(one["cid"])
            if room is None or room.get("status") in _places.ENDED_STATES:
                continue                                   # gone or over: nothing to bring back
            settling = room.get("status") in _places.LANE_STATES and now - float(one.get("at") or 0) < _waits.LOAD_PAUSE_SETTLE_S
            if room.get("status") != "paused" and not settling:      # `/pause` lands when the step in flight ends: running until then
                spared.append(one["cid"])                  # somebody else moved it: it is theirs, not paused again this episode
                continue
            kept.append(one)
        paused = kept
    value = load_pressure(readings)
    level = load_level(value, high, low)
    st.update(at=now, mode=mode, high=high, low=low, pressure=value, level=level, hosts=(readings or {}).get("hosts") or {},
              high_run=int(st.get("high_run") or 0) + 1 if level == "high" else 0,
              low_run=int(st.get("low_run") or 0) + 1 if level == "low" else 0,
              steady_run=int(st.get("steady_run") or 0) + 1 if level in ("low", "mid") else 0,
              paused=paused, spared=spared)
    held = bool(st.get("dispatch_held_since"))
    actions = []
    steady = st["steady_run"] >= STEADY_READINGS and (st["steady_run"] - STEADY_READINGS) % STEADY_STEP == 0
    give_back = mode != "on" or st["low_run"] >= LOW_READINGS or steady
    if (paused or held) and give_back:
        # give back, one a reading: the rooms first (oldest pause first), new rooms last; switched off or to shadow, at once
        if paused and rooms is not None:
            actions.append((RESUME, paused[0]["cid"]))
        elif held and not paused:
            actions.append((RELEASE, ""))
    elif mode != "off" and st["high_run"] >= HIGH_READINGS:
        if not held:
            actions.append((HOLD, ""))
        elif rooms is not None:
            mine = {p["cid"] for p in paused}
            running = [r for r in rooms if r.get("status") in _places.LANE_STATES and r.get("task") and str(r.get("cid")) not in mine]
            order = [r for r in governor_pause_order(running) if str(r.get("cid")) not in spared]
            if len(running) > 1 and order:
                actions.append((PAUSE, str(order[0]["cid"])))
    if seats:
        seats = max(1, int(seats))
        cut = min(seats, int(st.get(SEATS) or seats))
        if mode != "off" and level == "high" and st["high_run"] >= HIGH_READINGS and cut > 1:
            actions.append((SEATS, str(cut - 1)))
        elif st.get(SEATS) and give_back:
            actions.append((SEATS, str(seats)))
    return st, actions


def governor_applied(state, action, cid, ok, now, room=None, why=""):
    """`state` after the caller carried out `action` (`ok`: it worked). A refused resume counts against `budgets.GOVERNOR_RESUME_TRIES`; past
    it the room is left paused (its record says who paused it) and listed in `left`."""
    st = dict(state)
    paused = [dict(p) for p in st.get("paused") or []]
    if action == HOLD and ok:
        st["dispatch_held_since"] = now
    elif action == RELEASE and ok:
        st.update(dispatch_held_since=0, spared=[])
    elif action == SEATS and ok:
        st[SEATS] = int(cid)
        if int(cid) >= int(governor_seats()):
            st.pop(SEATS, None)                            # all given back: nothing of the governor's is left on the setting
    elif action == PAUSE and ok:
        paused.append({"cid": cid, "at": now, "task": (room or {}).get("task") or "", "project": (room or {}).get("project") or "", "tries": 0})
    elif action == RESUME:
        for one in paused:
            if one["cid"] != cid:
                continue
            one["tries"] = int(one.get("tries") or 0) + (0 if ok else 1)
            if not ok and one["tries"] >= _budgets.GOVERNOR_RESUME_TRIES:
                st["left"] = (list(st.get("left") or []) + [{"cid": cid, "at": now, "why": str(why)[:200]}])[-10:]
        paused = [p for p in paused if not (p["cid"] == cid and (ok or p["tries"] >= _budgets.GOVERNOR_RESUME_TRIES))]
    st["paused"] = paused
    return st


def read_governor(now=None, path=None):
    """The governor's state while it is fresh (younger than `waits.LOAD_READING_STALE_S`), else {}."""
    now = time.time() if now is None else now
    path = path or os.environ.get("RIG_LOAD_GOVERNOR") or (STORE if os.path.exists(STORE) else STORE_RO)
    st = _fs.read_json(path, {}, want=dict)
    return st if now - float(st.get("at") or 0) <= _waits.LOAD_READING_STALE_S else {}


def write_governor(state, path=None):
    _fs.write_json(path or os.environ.get("RIG_LOAD_GOVERNOR") or STORE, state, ensure_ascii=False, indent=1, sort_keys=True)


def governor_seats():
    """The `tests.seats` setting: how many test runs CT 109 takes at once when nothing presses."""
    return max(1, int(_settings.get("tests.seats")))


def seat_count(now=None, state=None):
    """How many test seats a new run on CT 109 may use now: the setting, lowered by the governor while its fresh state (mode `on`) says so; never
    under 1. A stale or missing state lowers nothing, so a governor that stopped keeps no seat away. The one reader `rig/pt.py` asks."""
    seats = governor_seats()
    st = read_governor(now) if state is None else state
    cut = st.get(SEATS) if st.get("mode") == "on" else None
    return max(1, min(seats, int(cut))) if cut else seats


def governor_dispatch_hold(now=None, state=None):
    """"" or the sentence the dispatcher refuses with while the governor holds new rooms (mode `on`, a fresh state)."""
    st = read_governor(now) if state is None else state
    since = float(st.get("dispatch_held_since") or 0)
    if st.get("mode") != "on" or not since:
        return ""
    return "the load governor holds new rooms: host pressure %.0f%% (high mark %.0f%%) since %s UTC" % (
        float(st.get("pressure") or 0), float(st.get("high") or 0), time.strftime("%H:%M", time.gmtime(since)))


def governor_holds_room(cid, now=None, state=None):
    """True when the governor paused room `cid` and still means to bring it back: no other automatic caller resumes it meanwhile."""
    cid = str(cid or "").replace("-", "")
    st = read_governor(now) if state is None else state
    return bool(cid) and any(str(p.get("cid") or "").replace("-", "") == cid for p in st.get("paused") or [])


def governor_now(now=None):
    """The Now page's one line, as data (the page words it): `state` holding | watching | shadow | off | unknown, the rooms it holds, since when
    new rooms are held, the pressure and the marks."""
    st = read_governor(now)
    if not st:
        return {"state": "unknown"}
    rooms = len(st.get("paused") or [])
    since = float(st.get("dispatch_held_since") or 0)
    word = st.get("mode") if st.get("mode") in ("off", "shadow") else ("holding" if (rooms or since) else "watching")
    return {"state": word, "rooms": rooms, "dispatch_off_since": int(since), "pressure": st.get("pressure"),
            "high": st.get("high"), "low": st.get("low"), "at": int(float(st.get("at") or 0))}


__all__ = ["AGENT", "HIGH_READINGS", "HOLD", "LOW_READINGS", "PAUSE", "RELEASE", "RESUME", "SEATS", "STORE", "STORE_RO", "WHO", "governor_applied",
           "governor_dispatch_hold", "governor_holds_room", "governor_marks", "governor_seats", "seat_count", "governor_now", "governor_pause_order", "governor_step",
           "load_level", "load_pressure", "read_governor", "write_governor"]
