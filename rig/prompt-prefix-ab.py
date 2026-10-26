#!/usr/bin/env python3
"""Prompt tokens per call of rooms on the lean prompt prefix against rooms on the old one, from the gateway's spend log.

rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt and
rig-room-2026-10-13-a-room-system-prompt-without-the-sections-no-room-uses. READ-ONLY on every host.

Which arm a room was on is read from the room itself, not from a setting or a clock: its own SystemPromptEvent says whether the system
prompt is the trimmed one (the SDK's `<PULL_REQUESTS>` section is missing) and whether its repo context carries a `(more: ...)` pointer
line. The spend log (104) names the room in `session_id` and carries `prompt_tokens` per call. Two halves, one per host:

    arms   --since ISO            inside the agent-canvas container: one JSON line per room started since then
    spend  --arms FILE            on the gateway (104): prompt tokens per call by arm, from that file
    all    --since ISO            on the hypervisor: runs both through `pct exec` and prints the report

    scp rig/prompt-prefix-ab.py root@192.168.1.152:/tmp/ && ssh root@192.168.1.152 python3 /tmp/prompt-prefix-ab.py all --since 2026-10-19

Reading the report (see docs/OPERATOR.md, "Lean room prompt"): the cleanest number is `first call` (nothing but the fixed prefix and the
brief), then `first 10`; `all calls` also carries each room's own growth, the condenser and the model mix, so it moves with the work, not
the prefix. Compare an arm with `old` of the SAME profile and of the same period first (the table is by profile), and look at the `projects`
line before believing a difference: a kontrl room and a pie-js room do not start with the same brief. No row from a failed call or from
the review, plan and condense lanes is counted, nor a small side call of the room (a title, under 5,000 tokens): only the agent lanes (`--lanes`).
"""
import argparse
import glob
import json
import os
import re
import statistics
import subprocess
import sys

CONV = "/home/openhands/.openhands/agent-canvas/conversations"
PROFILES = "/home/openhands/.openhands/agent-profiles"
SDK_ONLY_SECTION = "<PULL_REQUESTS>"          # in the SDK's system prompt, not in room-system-prompt.j2
POINTER = "(more: "                           # on_demand_sections.pointer()
LANES = "code,strong,bulk,reasoning"          # a lane's own `-fbN` fallbacks count with it
FIRST = 10
MIN_PROMPT = 5000                             # a room's fixed prefix alone is above this; a title or a summary call in the same session is not


# ------------------------------------------------------------------------------------------- arms (inside the canvas)
def _text(block):
    return (block.get("text") if isinstance(block, dict) else block) or ""


def _profile_names(profiles_dir):
    names = {}
    for path in glob.glob(os.path.join(profiles_dir, "*.json")):
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            names[data.get("id")] = data.get("name") or os.path.basename(path)[:-5]
        except (OSError, ValueError):
            pass
    return names


def _system_prompt_event(path):
    for event in sorted(glob.glob(os.path.join(path, "events", "*.json")))[:40]:
        try:
            with open(event, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if data.get("kind") == "SystemPromptEvent":
            return data
    return None


def arm_of(lean_system, pointers):
    """The arm label of a room: its system prompt (`lean` or `sdk`) and its repo context (`ptr` has a pointer line, `full` has none)."""
    return "%s/%s" % ("lean" if lean_system else "sdk", "ptr" if pointers else "full")


def room_arms(since, conversations=CONV, profiles_dir=PROFILES):
    """One record per room created at or after `since` (an ISO date or time): cid, profile, project, arm and the two prefix sizes."""
    names = _profile_names(profiles_dir)
    rooms = []
    for path in glob.glob(os.path.join(conversations, "*")):
        try:
            with open(os.path.join(path, "meta.json"), encoding="utf-8") as handle:
                meta = json.load(handle)
        except (OSError, ValueError):
            continue
        if str(meta.get("created_at") or "") < since:
            continue
        event = _system_prompt_event(path)
        if event is None:
            continue
        system, context = _text(event.get("system_prompt")), _text(event.get("dynamic_context"))
        tags = meta.get("tags") or {}
        launched = meta.get("launched_agent_profile") or {}
        profile = tags.get("agentprofile") or names.get(launched.get("agent_profile_id")) or "?"
        cid = str(meta.get("conversation_id") or os.path.basename(path))
        rooms.append({"cid": cid, "profile": profile, "project": tags.get("projects") or "-",
                      "arm": arm_of(SDK_ONLY_SECTION not in system, POINTER in context),
                      "system_chars": len(system), "context_chars": len(context), "created_at": meta.get("created_at")})
    return sorted(rooms, key=lambda room: room["created_at"] or "")


# ------------------------------------------------------------------------------------------ spend (on the gateway)
def lane_base(model_group):
    return re.sub(r"-fb\d+$", "", model_group or "")


def percentile50(values):
    return int(statistics.median(values)) if values else None


def summarize(calls, rooms, first=FIRST):
    """Rows of the report from `calls` ((session_id, start, prompt_tokens)) and `rooms` ({cid: record}), grouped by profile and arm
    and by arm alone: rooms, calls and the p50 of the first call, the first `first` calls and all calls."""
    by_room = {}
    cached_of = {}
    for row in sorted(calls, key=lambda row: (row[0], row[1])):
        cid, tokens = row[0], row[2]
        if cid in rooms and tokens:
            by_room.setdefault(cid, []).append(int(tokens))
            cached_of.setdefault(cid, []).append(row[3] if len(row) > 3 else None)
    groups = {}
    for cid, tokens in by_room.items():
        room = rooms[cid]
        for key in ((room["profile"], room["arm"]), ("*", room["arm"])):
            group = groups.setdefault(key, {"rooms": 0, "calls": 0, "first": [], "first_n": [], "all": [], "projects": {},
                                            "unc": [], "cold": 0, "reported": 0})
            group["rooms"] += 1
            group["calls"] += len(tokens)
            group["first"].append(tokens[0])
            group["first_n"].extend(tokens[:first])
            group["all"].extend(tokens)
            for used, cached in zip(tokens, cached_of[cid]):
                if cached is not None:                       # the route reports its cache; one that does not is not counted as cold or warm
                    group["reported"] += 1
                    group["unc"].append(used - cached)
                    group["cold"] += cached < used / 2
            group["projects"][room["project"]] = group["projects"].get(room["project"], 0) + 1
    return [{"profile": key[0], "arm": key[1], "rooms": g["rooms"], "calls": g["calls"], "first_call": percentile50(g["first"]),
             "first_n": percentile50(g["first_n"]), "all": percentile50(g["all"]),
             "reported": g["reported"], "cold": g["cold"], "uncached": percentile50(g["unc"]),
             "uncached_sum": sum(g["unc"]), "prompt_sum": sum(g["all"]),
             "projects": ", ".join("%s %d" % item for item in sorted(g["projects"].items(), key=lambda item: -item[1])[:4])}
            for key, g in sorted(groups.items(), key=lambda item: (item[0][0] != "*", item[0]))]


def report(rows, first=FIRST):
    head = "%-20s %-10s %6s %7s %11s %10s %10s  %s" % ("profile", "arm", "rooms", "calls", "first call", "first %d" % first,
                                                      "all calls", "projects")
    lines = [head, "-" * len(head)]
    for row in rows:
        lines.append("%-20s %-10s %6d %7d %11s %10s %10s  %s" % (
            "ALL" if row["profile"] == "*" else row["profile"], row["arm"], row["rooms"], row["calls"],
            row["first_call"], row["first_n"], row["all"], row["projects"]))
    lines.append("p50 prompt tokens per call; arm is system prompt/repo context (sdk|lean / full|ptr). A room with fewer than %d calls "
                 "adds what it has. Compare `lean/ptr` with `sdk/full` of the same profile and period first." % first)
    lines.append("uncached tokens (prompt minus the provider's cached_tokens), only calls whose route reports it; cold = under half cached:")
    for row in rows:
        if row["reported"]:
            lines.append("  %-20s %-10s reported %6d calls, p50 uncached %6s, cold %5.1f%%, mean uncached %6d of %6d prompt" % (
                "ALL" if row["profile"] == "*" else row["profile"], row["arm"], row["reported"], row["uncached"],
                100.0 * row["cold"] / row["reported"], row["uncached_sum"] / row["reported"], row["prompt_sum"] / max(1, row["calls"])))
    old = {row["profile"]: row for row in rows if row["arm"] == "sdk/full"}
    for row in rows:
        base = old.get(row["profile"])
        if base and row["arm"] != "sdk/full" and row["first_call"] and base["first_call"]:
            lines.append("  %s %s vs sdk/full: first call %+d tokens (%+.1f%%), first %d %+d, all calls %+d  (rooms %d vs %d)" % (
                "ALL" if row["profile"] == "*" else row["profile"], row["arm"], row["first_call"] - base["first_call"],
                100.0 * (row["first_call"] - base["first_call"]) / base["first_call"], first,
                (row["first_n"] or 0) - (base["first_n"] or 0), (row["all"] or 0) - (base["all"] or 0), row["rooms"], base["rooms"]))
    return "\n".join(lines)


def _psql(sql):
    path = "/tmp/prompt-prefix-ab.sql"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(sql)
    os.chmod(path, 0o644)
    out = subprocess.run(["su", "-", "postgres", "-c", "psql -d litellm -tA -F '|' -f %s" % path],
                         capture_output=True, text=True, timeout=300, check=False)
    os.remove(path)
    return out.stdout


def spend_rows(cids, since, lanes, run=_psql, floor=MIN_PROMPT):
    """(session_id, start, prompt_tokens, cached_tokens or None) of the successful agent-lane calls of these rooms since `since`, oldest first
    (a three-field line, from an older query, gives a three-tuple)."""
    if not re.fullmatch(r"[0-9: .T-]+", since):
        return []
    ids = ",".join("'%s'" % cid for cid in cids if re.fullmatch(r"[0-9a-f-]{36}", cid))
    names = ",".join("'%s'" % lane for lane in lanes if re.fullmatch(r"[a-z0-9_]+", lane))
    if not ids or not names:
        return []
    sql = ("select session_id, \"startTime\", prompt_tokens, "
           "coalesce(metadata->'usage_object'->'prompt_tokens_details'->>'cached_tokens', '') from \"LiteLLM_SpendLogs\" where \"startTime\" >= '%s' "
           "and session_id in (%s) and status = 'success' and prompt_tokens >= %d "
           "and regexp_replace(coalesce(model_group, ''), '-fb[0-9]+$', '') in (%s) order by \"startTime\";\n"
           % (since, ids, int(floor), names))
    rows = []
    for line in run(sql).splitlines():
        parts = line.strip().split("|")
        if len(parts) in (3, 4) and re.fullmatch(r"[0-9a-f-]{36}", parts[0]) and parts[2].isdigit():
            if len(parts) == 3:
                rows.append((parts[0], parts[1], int(parts[2])))
            else:
                rows.append((parts[0], parts[1], int(parts[2]), int(parts[3]) if parts[3].isdigit() else None))
    return rows


# ------------------------------------------------------------------------------------------------------ entry points
def _pct(host, *command, data=None):
    out = subprocess.run(["pct", "exec", host, "--"] + list(command), input=data, capture_output=True, text=True, timeout=600, check=False)
    if out.returncode != 0:
        sys.exit("pct exec %s failed: %s" % (host, out.stderr.strip()[:300]))
    return out.stdout


def main(argv=None):
    ask = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ask.add_argument("mode", choices=("arms", "spend", "all"))
    ask.add_argument("--since", default="1970-01-01", help="arms and all: the first day of the trial (ISO date)")
    ask.add_argument("--arms", help="spend: the file `arms` wrote")
    ask.add_argument("--lanes", default=LANES)
    args = ask.parse_args(argv)
    if args.mode == "arms":
        print(json.dumps(room_arms(args.since)))
        return 0
    if args.mode == "spend":
        with open(args.arms, encoding="utf-8") as handle:
            rooms = {room["cid"]: room for room in json.load(handle)}
        since = min([room["created_at"] or "9999" for room in rooms.values()] or ["1970-01-01"])
        calls = spend_rows(list(rooms), since[:19].replace("T", " "), args.lanes.split(","))
        print("rooms started since then: %d; with agent-lane calls over %d tokens: %d" % (
            len(rooms), MIN_PROMPT, len({row[0] for row in calls})))
        print(report(summarize(calls, rooms)))
        return 0
    with open(os.path.abspath(__file__), encoding="utf-8") as handle:
        source = handle.read()
    arms = _pct("109", "docker", "exec", "-i", "agent-canvas", "python3", "-", "arms", "--since", args.since, data=source)
    _pct("104", "sh", "-c", "cat > /tmp/pab-arms.json", data=arms)
    try:
        print(_pct("104", "python3", "-", "spend", "--arms", "/tmp/pab-arms.json", "--lanes", args.lanes, data=source))
    finally:
        _pct("104", "rm", "-f", "/tmp/pab-arms.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
