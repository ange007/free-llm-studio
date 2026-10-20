# -*- coding: utf-8 -*-
"""A room that fell over a transient upstream error should get up by itself. Bounded, recorded, and only
while the lanes are healthy.

`d61e003f` stopped at 23:19 with `500 Service temporarily overloaded` from an upstream. Nothing was wrong
with the rig: the lanes measured `code, review, reasoning, plan` usable, the other three rooms carried on.
But the only thing that resumes a room today is a **hold lifting** - so a room that dies on a hiccup sits
there until a person looks, which tonight meant somebody noticing "the conversations have fallen".

The rule this adds:

* a room in `error` or `stuck`, whose lane is among the usable ones, is resumed;
* at most **three times per room per rolling hour**. A room that keeps falling is not having bad luck, it has
  a problem, and the fourth failure is worth a person's attention rather than a fourth restart;
* never while the gateway is on limit or the only lane is unfit - that is the hold, and the hold already has
  its own resume;
* every resume goes through the panel endpoint, so the state guards that protect a click protect this too,
  and lands in `actions.log`.
"""
import ast
import io

TOOL = "/usr/local/bin/room-outcome-audit"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
# Three attempts an hour: enough to ride out an overloaded upstream, few enough that a room with a real
# problem stops being restarted and starts being noticed.
RESUME_LIMIT = 3
RESUME_WINDOW = 3600


def resume_transient(rooms, guard, known):
    """Resume rooms that fell over something transient while the lanes were fine."""
    usable = guard.get("usable_lanes") or []
    if not usable or guard.get("recommended_unfit") or int(guard.get("paused_until") or 0) > time.time():
        return []
    tries = known.setdefault("resumes", {})
    now = time.time()
    started = []
    for room in rooms:
        if room.get("execution_status") not in ("error", "stuck"):
            continue
        tags = room.get("tags") or {}
        if not tags.get("task"):
            continue
        cid = room["id"]
        lane = str((((room.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]
        base = re.sub(r"-fb\\d+$", "", lane)
        if base and base not in usable:
            say("  %s is on %s, which does not answer - the hold deals with that" % (cid[:8], base))
            continue
        recent = [when for when in (tries.get(cid) or []) if now - when < RESUME_WINDOW]
        if len(recent) >= RESUME_LIMIT:
            if known.get("gave_up") != cid:
                known["gave_up"] = cid
                save(known)
                tell("*A room keeps falling over.* `%s` (%s) has been resumed %d times in the last hour and "
                     "stopped again. That is not bad luck any more - it wants reading.\\n%s"
                     % (cid[:8], tags.get("task"), len(recent),
                        "http://canvas.local/canvas/conversations/" + cid))
            continue
        try:
            body = json.dumps({"action": "run", "cid": cid}).encode()
            request = urllib.request.Request(PANEL + "/api/dash/room", data=body, method="POST",
                                             headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=240) as response:
                answer = json.loads(response.read().decode() or "{}")
        except Exception as error:                                # noqa: BLE001
            say("  [!!] %s not resumed: %s" % (cid[:8], str(error)[:70]))
            continue
        if answer.get("ok"):
            tries[cid] = recent + [now]
            save(known)
            started.append((cid[:8], tags.get("task"), len(recent) + 1))
            say("  resumed %s (%s), attempt %d of %d"
                % (cid[:8], tags.get("task"), len(recent) + 1, RESUME_LIMIT))
        else:
            say("  %s stayed: %s" % (cid[:8], str(answer.get("error"))[:80]))
    return started

''')
if "def resume_transient(" not in text:
    text = text.replace(lf("\ndef main():"), HELPER + lf("\ndef main():"), 1)

OLD = lf('''    for room in rooms:
        if room.get("execution_status") != "finished":''')
NEW = lf('''    # First the ones that fell rather than finished: a transient upstream error is not a verdict.
    resume_transient(rooms, guard, known)

    for room in rooms:
        if room.get("execution_status") != "finished":''')
if "First the ones that fell" not in text:
    assert OLD in text, "the main loop is not as expected"
    text = text.replace(OLD, NEW, 1)

if "\nimport re" not in text:
    text = text.replace("\nimport os", "\nimport os\nimport re", 1)

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  the audit resumes rooms that fell over something transient")
