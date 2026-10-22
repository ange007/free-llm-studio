"""`rigcore.state.act` - what the model would DO about the world it describes (design B2, C). Pure, and in step 3 only said, never done.

The pages used to do these things as a side effect of being read (`GET /api/dash/tasks` moved task files and wrote tags). The act phase is where they go:
it runs after a build whose inputs were all read, and every act is idempotent. Here the plan is computed from the snapshot and logged, dry:

    close_task_file   the holder merged after the file's last re-open and the file is still open: close it, once per (room, task) - `acted` is the ledger
    resolve_card      the holder changed and the old holder's card is still open: resolve it as `superseded`, with a note naming the new holder
    regate            an older attempt chosen over a newer one is waiting for a check of its head merged onto the current base: ask for it
    close_room        a room whose close plan is due and blocked by nothing (`closeplan.due_now`)

`plan_acts(snapshot, prev, acted)` and `plan_closes(snapshot, now)` are lists of `{kind, key, ...}` with nothing in them to be run.
"""
import rigcore.state.closeplan as _closeplan


def plan_acts(snapshot, prev, acted):
    """The acts one snapshot asks for. `prev` is the previous snapshot (a holder change is read from it), `acted` the ledger `{"cid:task": at}`."""
    out, before = [], (prev or {}).get("tasks") or {}
    for key, task in snapshot["tasks"].items():
        if task["holder_rule"] == "a" and "%s:%s" % (task["holder"], task["task"]) not in (acted or {}):
            out.append({"kind": "close_task_file", "key": key, "cid": task["holder"]})
        old = before.get(key) or {}
        if old.get("holder") and old["holder"] != task["holder"] and (old.get("card") or {}).get("room") == old["holder"]:
            out.append({"kind": "resolve_card", "key": key, "cid": old["holder"], "why": "superseded", "new_holder": task["holder"]})
        if task["outranked_newer"] and task["reason"]["code"] == "regate_on_base":
            out.append({"kind": "regate", "key": key, "cid": task["holder"]})
    return out


def plan_closes(snapshot, now):
    """The rooms that are due to be ended now, `[{kind: "close_room", key: cid, rule, due_at}]`."""
    return [{"kind": "close_room", "key": cid, "rule": room["close"]["rule"], "due_at": room["close"]["due_at"]}
            for cid, room in sorted(snapshot["rooms"].items()) if _closeplan.due_now(room.get("close"), now)]
