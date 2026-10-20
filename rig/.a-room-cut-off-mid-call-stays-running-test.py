"""Offline exercise of `stall_watch()`'s ladder: every branch driven against a fake canvas.

Companion to `.a-room-cut-off-mid-call-stays-running.py` - it proves the decision logic and the
message wording of the guard that script installs, without touching a live room. Reads the repo's
own `devtools-stacks/oh-telegram/bridge.py`, so run it after editing that and before installing:

    python3 rig/.a-room-cut-off-mid-call-stays-running-test.py
"""
import os
import sys
import tempfile
import time

TMP = tempfile.mkdtemp()
os.environ["STATE_PATH"] = os.path.join(TMP, "state.json")
os.environ["TG_BOT_TOKEN"] = "x"
os.environ["SNAP_DIR"] = os.path.join(TMP, "snap")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "devtools-stacks", "oh-telegram"))

import bridge as b  # noqa: E402

SAID = []
CALLS = []


def stamp(age):
    from datetime import datetime, timedelta
    return (datetime.utcnow() - timedelta(seconds=age)).isoformat()


class Fake:
    """One room, driven by the test."""

    def __init__(self, cid, status, events):
        self.cid, self.status, self.events = cid, status, events
        self.interrupted = self.ran = self.stopped = 0


ROOMS = {}


def fake_all_conversations(limit=20):
    return [{"id": r.cid, "execution_status": r.status, "title": "probe " + r.cid[:4]}
            for r in ROOMS.values()]


def fake_fetch_events(cid, since=None, kinds=None, limit=100):
    return list(ROOMS[cid].events)


def fake_status(cid):
    return ROOMS[cid].status


def fake_agent_control(cid, action):
    room = ROOMS[cid]
    CALLS.append((cid[:4], action))
    if action == "interrupt":
        room.interrupted += 1
        room.status = room.on_interrupt
    elif action == "stop":
        room.stopped += 1
        room.status = "paused"
    return True


def fake_run(cid):
    room = ROOMS[cid]
    CALLS.append((cid[:4], "run"))
    room.ran += 1
    room.status = "running"
    return {}


b.all_conversations = fake_all_conversations
b.fetch_events = fake_fetch_events
b._conversation_status_uncached = fake_status
b.agent_control = fake_agent_control
b.canvas_run = fake_run
b.release_claims = lambda cid: ["kontrl"]
b.say_all = lambda text: SAID.append(text)
b.say2 = lambda chat, thread, text: SAID.append(text)
b.time.sleep = lambda s: None
b.STALL_SETTLE_SECONDS = 0.01


def reset():
    SAID[:] = []
    CALLS[:] = []
    ROOMS.clear()
    b.STATE["stall_guard"] = {}


def ev(kind, age):
    return {"kind": kind, "timestamp": stamp(age)}


def case(name, status, events, on_interrupt="paused"):
    reset()
    room = Fake("00000000-0000-0000-0000-00000000000%d" % len(ROOMS), status, events)
    room.on_interrupt = on_interrupt
    ROOMS[room.cid] = room
    b.stall_watch()
    print("%-34s calls=%s said=%d guard=%s" % (name, CALLS, len(SAID),
                                               list((b.STATE.get("stall_guard") or {}).values())))
    return room



# 1. a busy room: nothing happens
r = case("busy room (5 s old event)", "running", [ev("ActionEvent", 5)])
assert not CALLS and not SAID, "acted on a busy room"

# 2. a legitimately slow room, silent 25 min - inside the retry window, must be left alone
r = case("slow room (25 min silent)", "running", [ev("ActionEvent", 1500)])
assert not CALLS and not SAID, "acted on a room inside its own retry window"

# 3. the blunt rung: silent 50 min
r = case("silent 50 min", "running", [ev("ActionEvent", 3000)])
assert CALLS == [(r.cid[:4], "interrupt"), (r.cid[:4], "run")], CALLS
assert len(SAID) == 1 and "Revive attempt 1 of 2" in SAID[0], SAID

# 4. the sharp rung: newest event is a published error, 12 min old
r = case("error 12 min old", "running",
         [ev("ActionEvent", 800), ev("ConversationErrorEvent", 720)])
assert CALLS == [(r.cid[:4], "interrupt"), (r.cid[:4], "run")], CALLS
assert "after-error" in SAID[0], SAID

# 5. a fresh error (2 min) is not yet a stall
r = case("error 2 min old", "running",
         [ev("ActionEvent", 200), ev("ConversationErrorEvent", 120)])
assert not CALLS, CALLS

# 6. unknown: no events at all -> do nothing
r = case("no events at all", "running", [])
assert not CALLS, CALLS

# 7. a room not `running` is never touched however old
r = case("finished and ancient", "finished", [ev("ActionEvent", 99999)])
assert not CALLS, CALLS

# 8. the whole ladder: two revives that do not take, then give up
reset()
room = Fake("11111111-1111-1111-1111-111111111111", "running", [ev("ActionEvent", 3000)])
room.on_interrupt = "paused"
ROOMS[room.cid] = room
for pass_no in range(1, 5):
    b.stall_watch()
    row = (b.STATE.get("stall_guard") or {}).get(room.cid) or {}
    if row.get("revived_at"):
        row["revived_at"] = time.time() - b.STALL_PROOF_SECONDS - 1
        b.STATE["stall_guard"][room.cid] = row
    room.status = "running"
    room.events = [ev("ActionEvent", 3000 + pass_no)]
    print("  pass %d: interrupts=%d runs=%d stops=%d gave_up=%s"
          % (pass_no, room.interrupted, room.ran, room.stopped, row.get("gave_up")))
assert room.interrupted == 2 and room.ran == 2 and room.stopped == 1, (
    room.interrupted, room.ran, room.stopped)
assert any("needs a person" in s for s in SAID), SAID
assert any("released the project claim" in s for s in SAID), SAID
print("give-up notice:", [s for s in SAID if "needs a person" in s][0])

# 9. a revive that took clears the tally
reset()
room = Fake("22222222-2222-2222-2222-222222222222", "running", [ev("ActionEvent", 3000)])
room.on_interrupt = "paused"
ROOMS[room.cid] = room
b.stall_watch()
row = b.STATE["stall_guard"][room.cid]
row["revived_at"] = time.time() - 180          # the next sweep, three minutes later
room.status = "running"
room.events = [ev("ActionEvent", 60)]          # it worked after the revive
b.stall_watch()
assert not (b.STATE.get("stall_guard") or {}), b.STATE.get("stall_guard")
assert room.interrupted == 1, room.interrupted
print("revive that took: tally cleared, no second interrupt")

# 10. interrupt that does not move it out of `running` -> counted as a failed attempt, no run
r = case("interrupt refuses to settle", "running", [ev("ActionEvent", 3000)],
         on_interrupt="running")
assert CALLS == [(r.cid[:4], "interrupt")], CALLS
assert "did not move it out" in SAID[0], SAID

print()
print("all stall-ladder cases pass")
