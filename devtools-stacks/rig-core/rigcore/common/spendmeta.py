"""`rigcore.common.spendmeta` - the one builder of the spend header every rig caller sends to the gateway (no I/O, HOST_SAFE).

rig-core-2026-10-07-every-flow-has-one-builder (step 5, made strict in step 8): the bridge, the panel, the splitter, the overseer and every
room build the same row shape here. `rigcore.gateway.spend_metadata` is this function.
"""
import json

SPEND_HEADER = "x-litellm-spend-logs-metadata"       # the header the proxy reads into the request's `spend_logs_metadata`


def spend_metadata(caller, room="", task="", project="", rung="", parent="", reader=None):  # a-room-speaks-with-its-own-voice
    """The header that tells the gateway's spend log which of us made a call.

    Measured 2026-09-10: 0 of 65293 rows in `LiteLLM_SpendLogs` said who made the request, and the
    bridge, the panel, the conversation MCP and every room shared one key alias. A room now gets a key
    of its own; the bridge's own calls cannot, so they say their name.

    `x-litellm-spend-logs-metadata` is read into the request's `spend_logs_metadata` by the proxy
    itself (`litellm/proxy/litellm_pre_call_utils.py:998`). Nothing in it is secret - it is a caller's
    name, a room uuid and a task id.
    """
    said = {"caller": str(caller), "via": "header"}
    if room:
        said["room"] = str(room)
    if task:
        said["task"] = str(task)
    # The same four fields a room key's own `spend_logs_metadata` carries, so a bridge room and a
    # panel-dispatched room produce the same row shape and one query answers for both.
    if project:
        said["project"] = str(project)
    # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: the rung of the ladder that put
    # the room on the pay-as-you-go lane (`code>strong>last-chance`), so a spend row says why it was spent.
    if rung:
        said["rung"] = str(rung)[:80]
    # A sub-agent's call names the room that spawned it (`caller: subagent`, `parent: <room>`), so its spend is the room's.
    if parent:
        said["parent"] = str(parent)
    # A reviewer room asks the gateway for a reader (core `reader_bar`): the author's models left out of its chain and the bar a reader must reach
    # (`review.independence.reader_ask`). The gateway reads it from here; a gateway without `reader_bar` only logs it.
    if isinstance(reader, dict) and (reader.get("exclude") or reader.get("min") is not None):
        said["reader"] = {"exclude": [str(m) for m in (reader.get("exclude") or ()) if m], "min": reader.get("min")}
    return {SPEND_HEADER: json.dumps(said, sort_keys=True)}


__all__ = ["SPEND_HEADER", "spend_metadata"]
