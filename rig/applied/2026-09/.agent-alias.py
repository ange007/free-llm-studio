# -*- coding: utf-8 -*-
"""Give a workstation the same moving target the canvas has: one name that always means the working lane.

The canvas does not choose a lane - `model-guard` measures, `canvas-lane-follow` moves the profiles, and the
rooms ride whatever answers. A client on a laptop had `ANTHROPIC_MODEL=code` typed into a shell profile, so
when the guard moved off `code` the laptop stayed on it. Same lanes, different subscription to the decision.

So the guard now also writes the answer into an alias: `agent` -> the recommended lane. A workstation sets
`ANTHROPIC_MODEL=agent` once and follows the measurement from then on, exactly like a room.

Two guards on that:

* the alias is only moved when it actually changes, because moving it restarts the proxy;
* it is never pointed at a lane in `agent_unfit` - if the only lane answering is one that abandons tasks,
  `agent` stays where it was and the hold is announced instead. A laptop pointed at a model measured to give
  up in four minutes is worse than a laptop with a stale alias, and the dashboard shows both states.
"""
import ast
import io

TOOL = "/usr/local/bin/model-guard"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
def point_agent_alias(lane, rows):
    """`agent` in `router_settings.model_group_alias` -> the lane that answers, for clients off the canvas.

    `model-plan` rewrites only `router_settings.fallbacks`, so this table survives re-planning; and it is
    written only on a change, because the proxy has to restart to pick it up.
    """
    if not lane or lane_is_unfit(rows, lane):
        return False
    try:
        import yaml
        config = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
    except Exception as error:                                    # noqa: BLE001
        say("  [!!] could not read the config for the alias: %s" % str(error)[:70])
        return False
    router = config.setdefault("router_settings", {})
    table = router.setdefault("model_group_alias", {})
    if table.get("agent") == lane:
        return False
    table["agent"] = lane
    try:
        io.open(CONFIG, "w", encoding="utf-8", newline="\\n").write(
            yaml.safe_dump(config, sort_keys=False, allow_unicode=True, width=110))
        subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True, timeout=300)
    except Exception as error:                                    # noqa: BLE001
        say("  [!!] the alias was not moved: %s" % str(error)[:70])
        return False
    say("  `agent` now means %s - workstations follow without being told" % lane)
    return True

''')
if "def point_agent_alias(" not in text:
    text = text.replace(lf("\ndef load_state():"), HELPER + lf("\ndef load_state():"), 1)

OLD = lf('''    best = best_lane(rows)
    write_state(state, rows, actions, 0, "", best)''')
NEW = lf('''    best = best_lane(rows)
    if point_agent_alias(best, rows):
        actions.append({"kind": "alias", "agent": best})
    write_state(state, rows, actions, 0, "", best)''')
if "point_agent_alias(best, rows)" not in text:
    assert OLD in text, "the end of main() is not as expected"
    text = text.replace(OLD, NEW, 1)

# The rotation pass ends earlier, and it is the one that runs every 45 minutes - it must move the alias too.
OLD = lf('''        if rows is not None:
            best = best_lane(rows) or state.get("recommended_lane") or ""
            write_state(state, rows, [], 0, "", best)''')
NEW = lf('''        if rows is not None:
            best = best_lane(rows) or state.get("recommended_lane") or ""
            moved = [{"kind": "alias", "agent": best}] if point_agent_alias(best, rows) else []
            write_state(state, rows, moved, 0, "", best)''')
if "moved = [{\"kind\": \"alias\"" not in text:
    assert OLD in text, "the rotation tail is not as expected"
    text = text.replace(OLD, NEW, 1)

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  the guard keeps an `agent` alias pointing at the lane that works")
