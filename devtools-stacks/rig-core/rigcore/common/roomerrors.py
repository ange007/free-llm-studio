"""Every error a room met, grouped and counted: the reader of the WHOLE room, next to `rigcore.common.lastevent`'s reader of its end.

`lastevent` answers "how did the room end" and stays the panel's cause of death. It cannot answer "what went wrong along the way": a room that ran 500 steps,
met five rejected tool calls and then hit its step limit has one last event, and the five before it are what explain the 500. This is what an operator does by
hand over a room's event log: group the `AgentErrorEvent`s and `ConversationErrorEvent`s by event kind, tool and message prefix, count them, and read the tool
list a "Tool 'X' not found" error carries. Pure and stdlib only (plus the panel's `scrub`, the one classifier of raw error text), events in any order:
`summarise(events)` answers a dict, `short(summary)` one line of it.
"""
import re

import rigcore.common.scrub as _scrub

ERROR_KINDS = ("AgentErrorEvent", "ConversationErrorEvent")
GROUP_LIMIT = 12                    # groups kept in a summary; the rest are counted in `more_groups`
PREFIX_LIMIT = 130
NOT_FOUND = re.compile(r"Tool '([^']+)' not found(?:\. Available: \[([^\]]*)\])?")
_VALIDATION_ERRORS = re.compile(r"validation errors\b")           # pydantic says "1 validation error" and "2 validation errors": one prefix
_AVAILABLE_TAIL = re.compile(r"\s*Available\b.*$")


def _text(event):
    """The raw text of an error event: a tool error says it in `error`, a conversation error in `code` and `detail`."""
    if str(event.get("kind")) == "ConversationErrorEvent":
        return ("%s %s" % (event.get("code") or "", event.get("detail") or "")).strip()
    return str(event.get("error") or event.get("detail") or "")


def prefix_of(text):
    """The first line of an error with its tool list cut off and every number made `N`, scrubbed and cut: two errors that differ
    only in a count or an id share a prefix ("maximum iterations limit (80)" and "(500)")."""
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    first = _AVAILABLE_TAIL.sub("", lines[0]) if lines else ""
    return _scrub.clip(re.sub(r"\d+", "N", _VALIDATION_ERRORS.sub("validation error", _scrub.scrub(first))), PREFIX_LIMIT)


def summarise(events):
    """What a room's error events say, whole. `events` is any list the canvas returned (other kinds are ignored).

    `{total, kinds: {event kind: n}, fail_kinds: {common.scrub.fail_kind code: n}, tools: {tool_name: n} (the tools whose calls were
    rejected), groups: [{event, fail_kind, tool, prefix, count, first, last, retryable}] most frequent first (at most GROUP_LIMIT; the rest
    in `more_groups`), missing_tools: {name: n} (tools a "Tool 'X' not found" error named), available: [the tool list that error carried]}`.
    A room with no error events has `total` 0 and every other field empty."""
    groups, kinds, kind_codes, tools, missing, available = {}, {}, {}, {}, {}, []
    total = 0
    for event in events or []:
        if not isinstance(event, dict) or str(event.get("kind")) not in ERROR_KINDS:
            continue
        total += 1
        kind, text = str(event["kind"]), _text(event)
        tool = str(event.get("tool_name") or "") if kind == "AgentErrorEvent" else ""
        prefix = prefix_of(text)
        fail = _scrub.fail_kind(prefix if kind == "AgentErrorEvent" else text)
        stamp = str(event.get("timestamp") or "")
        found = groups.setdefault((kind, tool, prefix), {"event": kind, "fail_kind": fail, "tool": tool, "prefix": prefix, "count": 0,
                                                         "first": stamp, "last": stamp, "retryable": None})
        found["count"] += 1
        if stamp:
            found["first"], found["last"] = min(found["first"] or stamp, stamp), max(found["last"], stamp)
        mark = event.get("classification")
        if found["retryable"] is None and isinstance(mark, dict) and isinstance(mark.get("retryable"), bool):
            found["retryable"] = mark["retryable"]
        kinds[kind] = kinds.get(kind, 0) + 1
        kind_codes[fail] = kind_codes.get(fail, 0) + 1
        if tool:
            tools[tool] = tools.get(tool, 0) + 1
        gone = NOT_FOUND.search(text) if kind == "AgentErrorEvent" else None
        if gone:
            missing[gone.group(1)] = missing.get(gone.group(1), 0) + 1
            names = [name.strip().strip("'\"") for name in (gone.group(2) or "").split(",") if name.strip()]
            available = names or available
    ordered = sorted(groups.values(), key=lambda item: (-item["count"], item["first"], item["prefix"]))
    return {"total": total, "kinds": kinds, "fail_kinds": kind_codes, "tools": tools, "groups": ordered[:GROUP_LIMIT],
            "more_groups": max(0, len(ordered) - GROUP_LIMIT), "missing_tools": missing, "available": available}


def compact(summary, top=3):
    """The part of a summary a mark keeps: counts per fail kind and tool, the tools the room lacked, and the `top` most frequent groups."""
    if not summary or not summary.get("total"):
        return {}
    return {"total": summary["total"], "fail_kinds": summary["fail_kinds"], "tools": summary["tools"], "missing_tools": sorted(summary["missing_tools"]),
            "top": [{key: item[key] for key in ("event", "tool", "fail_kind", "prefix", "count")} for item in summary["groups"][:top]],
            "truncated": bool(summary.get("truncated"))}


def short(summary, limit=160):
    """One line of a summary for a log or a mark: the count, then the groups as `tool/fail_kind xN`, then the tools a call named that the room lacked."""
    if not summary or not summary.get("total"):
        return ""
    parts = ["%s/%s x%d" % (item["tool"] or item["event"].replace("Event", ""), item["fail_kind"], item["count"]) for item in summary["groups"][:4]]
    line = "%d errors: %s" % (summary["total"], ", ".join(parts))
    if summary.get("more_groups") or len(summary["groups"]) > 4:
        line += ", ..."
    if summary.get("missing_tools"):
        line += "; no tool: %s" % ", ".join(sorted(summary["missing_tools"]))
    return _scrub.clip(line, limit)
