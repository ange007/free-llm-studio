#!/usr/bin/env python3
"""Compute the pilot-rollout metric for one room, from its own conversation events and state.

Run inside the `agent-canvas` container, where both the events API and each conversation's
`base_state.json` are reachable (`docker exec agent-canvas python3 /path/to/pilot-obs-measure.py
<cid>`, `<cid>` the dashed uuid the panel calls `cid`). Uses only the standard library — no
dependency to install inside the container.

Metric, per the brief this pilot was built against
(`docs/TASKS/proposed/rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads.md`):
  - steps: total `ActionEvent` count.
  - prompt tokens per call, p50 and max: `stats.usage_to_metrics.<key>.token_usages[].prompt_tokens`
    from `base_state.json`, `<key>` preferring `"agent"` (the main agent's own calls, not the
    condenser's or a sub-agent task's) — the same field the 2026-09-27 research read directly.
  - re-read share: of every `FileEditorAction` with `command == "view"` and no `view_range`, the
    fraction whose `path` this same room had already viewed, unchanged in size, earlier in its own
    event stream — the structural definition `dedupe-reads.py` itself uses (a hash match would be
    exact but needs the file's live bytes, which a finished room's worktree may no longer hold in the
    same state; a same-room, same-path, non-decreasing size proxy is what stays measurable after the
    fact, and is deliberately named as an approximation here rather than assumed exact).
  - denied-by-pilot count: `HookExecutionEvent` rows where `blocked` is true and `hook_command`
    names `obs-cap-guard.py` or `dedupe-reads.py` — direct proof the pilot hooks actually fired on
    this room, not just that they were enabled for it.
  - finished: `execution_status == "finished"` in the room's own `base_state.json` — the same field
    the panel itself reads, so this agrees with what `/api/dash/rooms` shows for the same room. A
    room can call `submit_task_outcome_v1` and still end up `paused`/`error` on a later round (the
    fix loop re-opens it), so that tool call is reported (`submitted_outcome`) but does not by itself
    count as finished.

Pagination follows `next_page_id`, exactly as the two `docs/research/2026-09-27-*.md` passes did —
an `offset`-based first attempt against this same API silently returned page 1 repeatedly and had to
be discarded there; this script does not repeat that mistake.
"""
import glob
import json
import statistics
import sys
import urllib.request

API_BASE = "http://localhost:8000/api/conversations"
STATE_GLOB = "/home/openhands/.openhands/agent-canvas/conversations/%s/base_state.json"


def fetch_events(cid):
    """All events for `cid` (dashed uuid), oldest first, paginated via next_page_id."""
    items = []
    page_id = None
    while True:
        url = "%s/%s/events/search?limit=100" % (API_BASE, cid)
        if page_id:
            url += "&page_id=%s" % page_id
        with urllib.request.urlopen(url, timeout=30) as resp:
            data = json.load(resp)
        items.extend(data.get("items") or [])
        page_id = data.get("next_page_id")
        if not page_id:
            break
    return items


def load_base_state(cid):
    flat = cid.replace("-", "")
    matches = glob.glob(STATE_GLOB % flat)
    if not matches:
        return {}
    with open(matches[0], encoding="utf-8") as fh:
        return json.load(fh)


def prompt_token_stats(base_state):
    utm = ((base_state.get("stats") or {}).get("usage_to_metrics")) or {}
    key = "agent" if "agent" in utm else ("default" if "default" in utm else None)
    if key is None:
        # the largest non-condenser key — a sub-agent-only room has neither "agent" nor "default"
        candidates = [k for k in utm if k != "condenser"]
        key = max(candidates, key=lambda k: len((utm[k] or {}).get("token_usages") or []),
                   default=None)
    if key is None:
        return {"key": None, "n": 0, "p50": None, "max": None}
    usages = [u.get("prompt_tokens") for u in (utm[key].get("token_usages") or [])
              if isinstance(u.get("prompt_tokens"), (int, float))]
    if not usages:
        return {"key": key, "n": 0, "p50": None, "max": None}
    return {"key": key, "n": len(usages), "p50": statistics.median(usages), "max": max(usages)}


def measure(cid):
    events = fetch_events(cid)
    actions = [e for e in events if e.get("kind") == "ActionEvent"]

    view_seen = {}          # path -> last-seen size (chars of the observation content)
    obs_by_action = {}
    for e in events:
        if e.get("kind") == "ObservationEvent":
            obs_by_action[e.get("action_id")] = e.get("observation") or {}

    redundant_views = 0
    total_views = 0
    for a in actions:
        action = a.get("action") or {}
        if action.get("kind") != "FileEditorAction" or action.get("command") != "view":
            continue
        if action.get("view_range"):
            continue
        total_views += 1
        path = action.get("path")
        obs = obs_by_action.get(a.get("id")) or {}
        content = obs.get("content") or []
        size = sum(len(c.get("text") or "") for c in content if isinstance(c, dict))
        if path in view_seen and size and view_seen[path] == size:
            redundant_views += 1
        if path:
            view_seen[path] = size or view_seen.get(path, 0)

    hook_events = [e for e in events if e.get("kind") == "HookExecutionEvent"]
    pilot_denials = [
        e for e in hook_events
        if e.get("blocked") and any(n in (e.get("hook_command") or "")
                                     for n in ("obs-cap-guard.py", "dedupe-reads.py"))
    ]

    base_state = load_base_state(cid)
    tokens = prompt_token_stats(base_state)
    submitted_outcome = any(a.get("tool_name") in ("submit_task_outcome_v1", "submit_task_outcome_v2") for a in actions)

    return {
        "cid": cid,
        "steps": len(actions),
        "events_total": len(events),
        "prompt_tokens": tokens,
        "view_actions": total_views,
        "redundant_view_share": (redundant_views / total_views) if total_views else 0.0,
        "pilot_hook_denials": len(pilot_denials),
        "finished": base_state.get("execution_status") == "finished",
        "execution_status": base_state.get("execution_status"),
        "submitted_outcome": submitted_outcome,
    }


def main():
    if len(sys.argv) < 2:
        print("usage: pilot-obs-measure.py <cid> [<cid> ...]", file=sys.stderr)
        return 1
    results = [measure(cid) for cid in sys.argv[1:]]
    print(json.dumps(results, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
