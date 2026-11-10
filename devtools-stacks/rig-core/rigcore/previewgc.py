"""`rigcore.previewgc` - when a room's preview stack must go, and which to evict under a cap. One module that knows how a
preview stack is named, so the bridge's card tick, the cap before a build and the host sweep cannot disagree.

Measured 2026-10-11 on the app host: docker refused to create a network ("all predefined address pools have been fully
subnetted", 32 networks) while 12 preview stacks stood, 7 of them for rooms that no longer exist. A preview is bound to its
room: it goes when the room is deleted or abandoned, when its card is answered, when the branch is merged, parked or
superseded, and when the room has been finished for longer than `hours`. Nothing here does I/O: the callers hand in records,
the canvas's live ids and a stack list, and get back names to remove. "None means could not list - do nothing" holds for the
live ids: a canvas that did not answer removes nothing.

Host-safe: stdlib only.
"""
import re
import time
from datetime import datetime, timezone

import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places

MARK = "-pv-"
DEFAULT_HOURS = 6.0
DEFAULT_CAP = 6
_NAME = re.compile(r"^[a-z][a-z0-9-]*" + MARK + r"([a-z0-9]{8})$")


def stack_name(leaf, tree_id):
    """sk-run's own name for a preview stack: <leaf, 9 chars>-pv-<first 8 of the tree id>. "" when either is empty."""
    leaf = re.sub(r"[^a-z0-9-]", "", str(leaf or "").lower())
    leaf = re.sub(r"^[^a-z]*", "", leaf)[:9]
    if leaf.endswith("-"):
        leaf = leaf[:-1]
    short = re.sub(r"[^a-z0-9]", "", str(tree_id or "").lower())[:8]
    return "%s%s%s" % (leaf, MARK, short) if leaf and short else ""


def short_of(stack):
    """The eight characters of the room's id a preview stack was named after, or "" when it is not a preview stack."""
    found = _NAME.match(str(stack or ""))
    return found.group(1) if found else ""


def room_short(cid):
    return re.sub(r"[^a-z0-9]", "", str(cid or "").lower())[:8]


def _age_hours(stamp, now):
    try:
        when = datetime.fromisoformat(str(stamp or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return max(0.0, (now - when.timestamp()) / 3600.0)


def finished_reason(row, card, pv, now=None, hours=DEFAULT_HOURS):
    """Why this room's preview is no longer wanted, "" while it is. `row` is the goal record (empty: the room is gone)."""
    now = time.time() if now is None else now
    if not row:
        return "the room's record is gone"
    if _mergetruth.is_merged(row):
        return "merged"
    if row.get("parked") or _places.superseded_why(row) or not row.get("branch"):
        return "the branch is parked, superseded or gone"
    if (card or {}).get("state", "open") == "open":
        return ""
    age = _age_hours((pv or {}).get("built_at") or (card or {}).get("resolved_at"), now)
    if (pv or {}).get("keep") and age is not None and age < hours:
        return ""                                    # an overruled verdict: the same head is likely to come back
    return "the card is answered"


def sweep_plan(stacks, live, finished_of):
    """`[(stack, why)]` to remove. `stacks`: names the app host holds; `live`: set of room ids (8 chars) or None when the
    canvas could not be listed (then nothing is removed); `finished_of(short)`: the reason a live room's preview is over, or ""."""
    if live is None:
        return []
    out = []
    for stack in stacks:
        short = short_of(stack)
        if not short:
            continue
        if short not in live:
            out.append((stack, "the room is not in the canvas"))
            continue
        why = finished_of(short)
        if why:
            out.append((stack, why))
    return out


def cap_plan(running, cap, own=""):
    """`(evict, refuse)` before a new build. `running`: `[{"stack", "at", "finished"}]` (`at`: sortable build time); `own` is
    the stack about to be built (not counted - it replaces itself). Eviction takes the oldest finished preview, one per
    stack over the cap; when the finished ones do not free enough room the new preview is refused, never an open card's."""
    others = sorted((r for r in running if r.get("stack") and r.get("stack") != own), key=lambda r: str(r.get("at") or ""))
    over = len(others) - max(1, int(cap)) + 1
    if over <= 0:
        return [], False
    finished = [r["stack"] for r in others if r.get("finished")]
    return finished[:over], len(finished) < over
