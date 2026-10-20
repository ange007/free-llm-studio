"""`rigcore.needtools` - a room asks for a tool set it was not built with (rig-canvas-2026-10-06-tools-on-demand, item 1). No I/O.

The OpenHands SDK cannot add tools to a live conversation, so a room that finds out mid-run that it needs, say, the browser cannot be given
it. What it can do is ask: `need_tools_v1(set, why)` is a client tool (the canvas answers "dispatched to client" and nothing else), the
bridge reads the call (`rigcore.supervise.needtools`) and hands the task over to an heir on the canvas agent profile the named set maps to,
through the same handover every ceiling heir takes (one branch, same task, the predecessor stops once the heir stands).

The sets are data, `need_tools` in worker-tool-profiles.json, and a set maps PER OFFERING PROFILE - the profile the asking room runs on:

    "need_tools": {"sets": {"browser": {"worker-lib": "worker-lib-site", "worker-app": "worker-site"},
                            "all":     {"worker-lib": "worker-lib-site", "worker-app": "default"}}}

A room is offered the tool when some set has an entry for its profile that leads elsewhere; a set it has no entry for is "unknown" to it. Why per
profile: a library room's ServerKit calls are answered by the `lib` guard (no e2e or suite of a consumer, serverkit-mcp `lib_refusal`), and an
upgrade must not be a way out of it - a library room's targets are profiles whose `guard` is `lib` (`lib_guarded`), and `dispatch.heir_profile`
and the pass refuse any other profile for a library task. No `need_tools` entry: no room is offered the tool and a call is ignored - a fresh
host changes nothing. At most one upgrade per task: the heir's record carries `tools_upgrade`; every heir after it (ceiling, clean round) stays
on the upgraded profile and is not offered the tool again.

The schema below is static on purpose. The canvas registers client tools globally by name, so a changed schema under the same name makes
every new conversation fail to create (422): the set names in `set`'s description are the two the shipped table defines, a set added to the
data is accepted without touching the schema, and a change to the schema is `need_tools_v2`.
"""
import json

NEED_TOOLS = "need_tools_v1"
NEED_TOOLS_NAMES = (NEED_TOOLS,)
NEED_TOOLS_SPEC = {
    "name": NEED_TOOLS,
    "description": ("Ask for a tool set this room was not given. The rig starts a new room with it on your branch and this room stops: "
                    "your files are kept. Once per task; give the reason."),
    "parameters": {
        "type": "object",
        "properties": {
            "set": {"type": "string", "description": "browser (page tools) or all (every tool this kind of task may have)"},
            "why": {"type": "string", "description": "What you need it for, one sentence."},
        },
        "required": ["set", "why"],
    },
}
USED_KEY = "tools_upgrade"          # on the goal record of the heir: {"set": ..., "profile": ..., "from": ...}


def sets_of(table, profile):
    """`{set name: canvas agent profile}` a room on `profile` may ask for, from a worker-tool-profiles table; {} when it has none."""
    got = ((table or {}).get("need_tools") or {}).get("sets")
    out = {}
    for name, per in (got.items() if isinstance(got, dict) else ()):
        target = per.get(str(profile or "")) if isinstance(per, dict) else None
        if name and target:
            out[str(name)] = str(target)
    return out


def offered(table, agent_profile, upgraded=False):
    """Whether a room built on `agent_profile` is given `need_tools_v1`: some set has an entry for it that leads elsewhere, and it is not
    the heir of a room that already used its one upgrade (`upgraded`)."""
    return not upgraded and any(target != str(agent_profile or "") for target in sets_of(table, agent_profile).values())


def lib_guarded(table, canvas_profile):
    """Whether a worker profile's ServerKit entry carries the `lib` guard: a `profiles` row with this `canvas_profile` whose `guard` (else its
    key) is `lib`."""
    return any(str(row.get("canvas_profile") or "") == str(canvas_profile) and (row.get("guard") or key) == "lib"
               for key, row in ((table or {}).get("profiles") or {}).items() if isinstance(row, dict))


def call_of(ev):
    """(set, why) of a `need_tools_v1` call event, or None. The arguments sit on `action` or, as a JSON string, on `tool_call`."""
    if (ev.get("tool_name") or "") not in NEED_TOOLS_NAMES or ev.get("kind") != "ActionEvent":
        return None
    args = ev.get("action") or {}
    if not args.get("set"):
        try:
            args = json.loads((ev.get("tool_call") or {}).get("arguments") or "{}")
        except (TypeError, ValueError):
            args = {}
    name = str((args or {}).get("set") or "").strip().lower()
    return (name, str((args or {}).get("why") or "").strip()[:300]) if name else None


def upgrade_target(table, row, current, name):
    """(canvas agent profile the heir runs on, "") or (None, the reason it is refused: `unknown`, `used`, `have`)."""
    if (row or {}).get(USED_KEY):
        return None, "used"                                       # an upgraded room has no sets of its own: say "used", not "unknown"
    target = sets_of(table, current).get(str(name or ""))
    if not target:
        return None, "unknown"
    if target == str(current or ""):
        return None, "have"
    return target, ""


__all__ = ["NEED_TOOLS", "NEED_TOOLS_NAMES", "NEED_TOOLS_SPEC", "USED_KEY", "call_of", "lib_guarded", "offered", "sets_of", "upgrade_target"]
