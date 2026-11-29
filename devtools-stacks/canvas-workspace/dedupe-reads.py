#!/usr/bin/env python3
"""Refuse to read a file that is already in the conversation unchanged.

Measured on this rig: 444 file reads across 42 distinct paths in a single conversation — `Tariff.php` opened
29 times, the plan file 27, `OPEN_WORK.md` 26. Every one of those reads stays in the history, so the same five
kilobytes of PHP is present twenty-nine times over. That is what pushes a request from fifteen thousand tokens
to fifty, and what makes the compaction fire, which drops the file contents, which makes the agent read them
again.

Nothing can remove the old copies: the event history is append-only, hooks cannot rewrite an observation, and
the SDK has no de-duplicating condenser. What a hook *can* do is stop the next copy from being created, which
solves the same problem one step earlier.

The refusal is narrow on purpose:

  * A file is refused from the second read onwards when the conversation's event log shows that no condensation
    has run since the first (the copy is then still in the room's context). When the log cannot be read, from
    the third. A read after a condensation is a fresh read: the condenser dropped the copy, and a refusal would
    leave the room without the file.
  * Only when the file has not changed since it was read. A hash of the contents decides; an edited file is
    a different file and reads freely, and the count starts again.
  * Never when a line range was asked for. Ranges are the behaviour we want, so they stay free.
  * A deadlock is broken per path, not globally: every fourth refusal of the same file lets one read
    through. The earlier version stopped refusing *anything* after ten refusals, and a conversation then
    read the same 25 KB plan 306 times — the valve opened exactly as the loop was getting started.

The refusal is a pointer ("unchanged since your read at step N, lines 1-L, still in your context above"),
because a refusal the model cannot act on just becomes a retry. It is the text the 2026-09-27 "cache" pilot
tried, now for every room; `view_range` (any range, `[1, -1]` included) is the way to a fresh copy.
"""
import hashlib
import json
import os
import re
import sys
import time
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filestore as fs  # noqa: E402 - the one way a file of the rig is written, shipped beside the hooks

STATE_DIR = "/home/openhands/.openhands/hooks-state"

# Re-measured 2026-09-21, now that this key is genuinely per-conversation (was pooled rig-wide
# until this same day - see the comment on `conv` further down). Across every conversation
# retained on this host with real tool-call history (agent-canvas/conversations + retired,
# 2026-08-17 through 2026-09-21), exactly one ever tripped this guard: a 2026-08-18 session
# re-reading vicus/resources/js/src/libs/websockets.js (83 lines) three times in an 18-minute
# window before the file's own content changed and the streak reset before a 4th refusal.
# That conversation never got past 3 refusals on that one path - RELIEF_EVERY has never been
# exercised in the wild, and no conversation has reached even 1% of MAX_REFUSALS. Nothing in
# real use argues for a smaller ceiling, and there is no data to size a larger one either, so
# both numbers stay.
MIN_READS_BEFORE_REFUSING = 2          # the third identical read is the first one refused
# 2026-10-06, 48 h of rooms: 26% of all actions were repeat file views, and each one is a full 38-45k-token call.
# Waiting for the third read was the safe choice only because a read could not be told from a read the condenser
# had since dropped: a refusal then leaves the room without the file. The conversation's own event log can say
# that (a Condensation event after the read), so when it can be read the second identical read is refused.
# When it cannot (no log at hand), the old limit above stays.
VERIFIED_READS_BEFORE_REFUSING = 1
CONV_ROOT = "/home/openhands/.openhands/agent-canvas/conversations"
MAX_REFUSALS = 300                     # the limit for a whole conversation: only a real runaway loop reaches it
MAX_WHOLE_VIEWS = int(os.environ.get("DEDUPE_MAX_WHOLE_VIEWS", "6"))   # whole `view`s of one path per conversation
RELIEF_EVERY = 4                     # every fourth refusal for one path lets the read through
RANGE_KEYS = ("view_range", "range", "start_line", "end_line", "lines", "offset", "limit")


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh) or {}
    except (OSError, ValueError):
        return {}


def save(path, data):
    try:
        fs.write_json(path, data)
    except OSError:
        pass                            # bookkeeping failure must never block a tool call


MAX_HASH_BYTES = 2 * 1024 * 1024       # bigger than this should be read by range, never wholesale


def event_names(conv):
    """The conversation's event files in order, or None when its log cannot be read from here."""
    try:
        names = os.listdir(os.path.join(CONV_ROOT, conv.replace("-", ""), "events"))
    except OSError:
        return None
    return sorted(n for n in names if n.startswith("event-"))


def event_index(name):
    try:
        return int(name.split("-")[1])
    except (IndexError, ValueError):
        return -1


def log_end(conv):
    """The index of the newest event, or None when the log cannot be read."""
    names = event_names(conv)
    return None if names is None else (event_index(names[-1]) if names else 0)


def condensed_after(conv, idx):
    """Whether a Condensation was written after event `idx`; None when that cannot be told.

    A Condensation event carries `forgotten_event_ids` right after its id, timestamp and parent, so the first
    few hundred bytes of each newer file are enough to recognise one.
    """
    names = event_names(conv)
    if names is None or idx is None:
        return None
    root = os.path.join(CONV_ROOT, conv.replace("-", ""), "events")
    for name in names:
        if event_index(name) <= idx:
            continue
        try:
            with open(os.path.join(root, name), "rb") as fh:
                if b'"forgotten_event_ids"' in fh.read(800):
                    return True
        except OSError:
            return None
    return False


LINE_NO = re.compile(r"^\s*(\d+)\t", re.M)
CLIPPED = ("response clipped", "only part of this file", "file is too large")


def first_read(conv, path, idx):
    """What the room got from its first full `view` of `path` after event `idx`, read from its own event log.

    None when that cannot be told (no log, no observation yet), so the caller keeps the cautious limit. Otherwise
    `{"error": bool, "last": the last line number shown}`: a failed read put nothing into the context, and a long file
    comes back clipped, so "it is in your context" is true only for the lines the observation actually carried.
    """
    names = event_names(conv)
    if names is None or idx is None:
        return None
    root = os.path.join(CONV_ROOT, conv.replace("-", ""), "events")
    for name in names:
        if event_index(name) <= idx:
            continue
        try:
            with open(os.path.join(root, name), encoding="utf-8") as fh:
                event = json.load(fh)
        except (OSError, ValueError):
            continue
        obs = event.get("observation") if event.get("kind") == "ObservationEvent" else None
        if not isinstance(obs, dict) or obs.get("command") != "view" or obs.get("path") != path:
            continue
        content = obs.get("content")
        text = " ".join(str(p.get("text") or "") for p in content if isinstance(p, dict)) if isinstance(content, list) \
            else str(content or "")
        shown = [int(n) for n in LINE_NO.findall(text)]
        return {"error": bool(obs.get("is_error") or obs.get("error")), "last": max(shown) if shown else 0,
                "clipped": any(word in text.lower() for word in CLIPPED)}
    return None


def count_lines(path):
    try:
        with open(path, "rb") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def fingerprint(path):
    """A hash of the contents, so only an exact duplicate can ever be refused.

    Metadata is not enough in either direction: mtime changes without the bytes changing (sync, touch), and an
    edit of the same length within the same second leaves size and mtime identical. The second case is the one
    that matters — refusing to re-read a file that changed would leave the agent working from a stale copy.
    """
    try:
        if os.path.getsize(path) > MAX_HASH_BYTES:
            return ""                                        # unknown fingerprint: never refuse
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return ""


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001
        return 0

    tool = (event.get("tool_name") or "").lower()
    if "file_editor" not in tool and "editor" not in tool:
        return 0

    args = event.get("tool_input") or {}
    if not isinstance(args, dict) or str(args.get("command") or "").lower() != "view":
        return 0
    if any(args.get(key) for key in RANGE_KEYS):
        return 0                                             # asking for a range is the good behaviour

    path = str(args.get("path") or "")
    if not path or not os.path.isfile(path):
        return 0

    # rig-room-brief-tests: a total per path that nothing resets. Room a5a2c17d opened one file 161 times because an edit,
    # a condensation or the relief valve below each started the streak again.
    store = os.path.join(STATE_DIR, "%s.json" % session_key(event).replace("/", "_")[:64])
    viewed = int((load(store).get("whole_views") or {}).get(path) or 0)
    if viewed >= MAX_WHOLE_VIEWS:
        print(json.dumps({"decision": "deny", "reason": over_cap_reason(path, viewed)}, ensure_ascii=False))
        return 2
    code = _decide(event, path)
    if code == 0:                                            # an allowed whole read counts
        state = load(store)
        state.setdefault("whole_views", {})[path] = viewed + 1
        save(store, state)
    return code


def session_key(event):
    return str(event.get("session_id") or event.get("conversation_id") or event.get("conversation") or "session")


def over_cap_reason(path, viewed):
    return ("You have viewed %s whole %d times in this conversation. Another full `view` is refused: read the part you "
            "need with `view` and `view_range` [start, end] (never refused), or find it with `rg -n <symbol> %s`."
            % (path, viewed, path))


def _decide(event, path):
    # Measured 2026-09-21: this rig's pre_tool_use payload has session_id, never
    # conversation_id or conversation - so this used to fall to the literal string below on
    # every single call, and every room on the rig shared one 300-refusal budget. session_id
    # goes first now; the other two names stay as forward-compatible fallbacks.
    conv = str(event.get("session_id") or event.get("conversation_id")
               or event.get("conversation") or "session")
    store = os.path.join(STATE_DIR, "%s.json" % conv.replace("/", "_")[:64])
    state = load(store)
    seen = state.setdefault("files", {})
    entry = seen.get(path) or {"count": 0, "fp": "", "step": 0}

    now_fp = fingerprint(path)
    if not now_fp:
        return 0                                             # could not read it — not our business to refuse
    state["step"] = int(state.get("step") or 0) + 1
    step = state["step"]

    if entry["fp"] != now_fp:                                # changed (or first sight) — read it
        seen[path] = {"count": 1, "fp": now_fp, "step": step, "idx": log_end(conv)}
        save(store, state)
        return 0

    # The copy the room read is only still in its context if the condenser has not run since. When it has, the
    # read is a fresh one: refusing it would take the file away from a room that no longer has it.
    condensed = condensed_after(conv, entry.get("idx"))
    if condensed:
        seen[path] = {"count": 1, "fp": now_fp, "step": step, "idx": log_end(conv)}
        save(store, state)
        return 0
    # And only if the first read really delivered it: a read that failed put nothing into the context (it starts
    # over), and the early refusal needs the log to show what the room got.
    got = first_read(conv, path, entry.get("idx"))
    if got and got["error"]:
        seen[path] = {"count": 1, "fp": now_fp, "step": step, "idx": log_end(conv)}
        save(store, state)
        return 0
    free_reads = VERIFIED_READS_BEFORE_REFUSING if (condensed is False and got) else MIN_READS_BEFORE_REFUSING

    entry["count"] += 1
    seen[path] = entry
    refusals = int(state.get("refusals") or 0)

    if entry["count"] <= free_reads or refusals >= MAX_REFUSALS:
        save(store, state)
        return 0

    # A valve against mutual deadlock — per path, not per conversation: if my verdict "the same read"
    # is wrong, it costs one extra read out of four, not an open door to three hundred.
    per_path = int(entry.get("refused") or 0)
    if per_path and per_path % RELIEF_EVERY == 0:
        entry["refused"] = per_path + 1
        seen[path] = entry
        save(store, state)
        return 0

    entry["refused"] = per_path + 1
    seen[path] = entry
    state["refusals"] = refusals + 1
    save(store, state)

    # A pointer, not a lecture: where the room already has the file, and the one way to get a fresh copy. The plan
    # path is the one the skill names; a plan file at the root is flagged as junk (rig-prompts-2026-10-04, R12).
    total = count_lines(path)
    last = got["last"] if got and got["last"] else total
    if got and (got["clipped"] or last < total):
        # A long file comes back clipped, and a second identical `view` returns the same clipped part: say exactly
        # which lines the room has, and how to get the rest, rather than "it is in your context".
        reason = (
            "Unchanged since your read at step %d, which showed only lines 1-%d of %d (the view was clipped); a "
            "second full `view` returns the same part. For the rest: `view` with `view_range` [%d, %d] (never "
            "refused), or `rg -n <symbol> FILE` first. File: %s" % (entry["step"], last, total, last + 1, total, path)
        )
    else:
        reason = (
            "Unchanged since your read at step %d (lines 1-%d); you read this file %d times and it is still in your "
            "context above - use it. A fresh copy of any part: `view` with `view_range` (never refused). What you "
            "learn goes into `docs/TASKS/plans/PLAN-<task>.md`; it survives condensation. File: %s"
            % (entry["step"], total, entry["count"], path)
        )

    print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    sys.exit(main())
