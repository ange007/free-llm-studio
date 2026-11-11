"""`rigcore.common.laneroles` - the ONE rig reader of which lanes play which role (audit 2026-11-11, "decided in more than one place", item 1).

A lane's name is a role, and the roles are the core's (`litellm/lane_roles.py` `ROLES`), published by the planner into guard.json as
`lane_roles.lanes{lane: {client, shape, tools, category, why, patience, rooms}}` (core docs/contract.md section 3). Every rig module that needs
"the lanes a room may move sideways to", "the lanes a review may run on", "the lanes the panel shows first" or "the lanes a client is told to call"
asks `lanes(role)` here; no other module holds a tuple of lane names (tests/test_one_place_rules_2026_11_11.py).

A role the core publishes is read from the published document: its pool (`POOL_OF`: role -> the core's `lane_roles.pools` name, core
`lane_roles.POOLS`), else the test of one lane's entry (`PUBLISHED`); a role it does not publish answers `FALLBACK`, the rig's last hand-written
list (equal to the core's pools today). When the core publishes another role, its row in `POOL_OF` is the one-line switch.
The single lanes the ladder names by role (`STRONG`, `LAST_CHANCE`, ...) are here too, so a rename is one line.
"""
import json
import os

# ------------------------------------------------------------------------------------------- single lanes, named by their role
STRONG = "strong"                 # the escalation rung above a task's own lane
PAID = "plan-paid"                # the owner's paid reserve
LAST_CHANCE = "last-chance"       # the pay-as-you-go queue: reached only by an explicit switch
LEGACY_STRONG = "reasoning"       # what stands in for `strong` on a gateway that does not have it yet
LEAD = "lead"                     # the presiding lane: the splitter, the scout, the review it presides
REVIEW_STATIC = "review-static"   # the one-shot static reviewer
DEFAULT_WORK = "code"             # where a conversation starts when nothing routed it elsewhere
RESOLVER = "reasoning"            # where a conflict resolver proposes its patch

# ------------------------------------------------------------------------------------------- roles that are sets of lanes
FALLBACK = {
    # the lanes an agent room can work in: a room whose lane faults moves sideways to one of these (`lanes.next_tier_link`)
    "peer": ("reasoning", "code", "plan", "review"),
    # the lanes a review may run on, in preference order (`review.independence`); `lead` may be paid, the others never
    "review_pool": (LEAD, STRONG, "reasoning", "review", "plan", "code", REVIEW_STATIC),
    # the lanes a review round rotates through (`review.static.next_review_lane`): the static reviewer first
    "review_rotation": (REVIEW_STATIC, "review", "reasoning"),
    # the lanes the panel's queue table shows first: the rooms' own loop lanes and the lanes a person's tool calls
    "panel_main": ("plan", "code", "review", "reasoning", "strong", "interactive", "fast"),
    # the lanes a client (an IDE agent) is told to call
    "client": ("interactive", "code", "strong", "reasoning", "fast"),
    # the lanes the strong plan before a room's first step is asked of, in order (the scout policy's default `plan_lanes`, `rigcore.roomplan`)
    "room_plan": (STRONG, "reasoning"),
    # the lanes a person picks a canvas profile from in Telegram (`/tier`; `/tier all` lists every one)
    "menu": ("plan", "code", "review", "reasoning", "fast", "bulk"),
}
POOL_OF = {"peer": "work", "review_pool": "review", "review_rotation": "static_review", "client": "client"}
_OPEN = lambda entry: entry.get("client") not in (None, "", "no")              # noqa: E731
PUBLISHED = {
    "client": _OPEN,
    "panel_main": lambda entry: entry.get("shape") == "loop" or _OPEN(entry),
}
KEY = "lane_roles"
_SEEN = {}                                                                      # path -> (mtime_ns, document): a file is parsed again only when it changed


def default_paths():
    """Where guard.json is carried: the bridge container's mount, the litellm mirror, the review-server copy, the gateway's own file."""
    import rigcore.common.config as _config          # here, not at the top: config -> places -> ladder -> this module
    return ("/guard.json", os.path.join(_config.litellm_mirror(), "guard.json"), "/var/lib/review-server/guard.json", "/etc/litellm/guard.json")


def doc_paths():
    """Where guard.json is looked for: `RIG_GUARD` alone when it is set (a test, or a host that keeps it elsewhere), else `default_paths()`."""
    own = os.environ.get("RIG_GUARD", "")
    return (own,) if own else default_paths()


def read_doc(paths=None):
    """guard.json as a dict, from the first readable path; {} when none is readable (nothing is published)."""
    for path in (paths if paths is not None else doc_paths()):
        try:
            stamp = os.stat(path).st_mtime_ns
            kept = _SEEN.get(path)
            if kept and kept[0] == stamp:
                return kept[1]
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            _SEEN[path] = (stamp, data)
            return data
    return {}


def published(doc=None):
    """`{lane: entry}` the planner published (guard.json `lane_roles.lanes`), {} when nothing is. `doc`: the `lane_roles` section itself, the
    whole guard document, or None (read it)."""
    doc = read_doc() if doc is None else doc
    if isinstance(doc, dict) and KEY in doc:
        doc = doc.get(KEY)
    rows = doc.get("lanes") if isinstance(doc, dict) else None
    return {str(k): v for k, v in rows.items() if isinstance(v, dict)} if isinstance(rows, dict) else {}


def published_pools(doc=None):
    """`{pool: [lane, ...]}` the planner published (guard.json `lane_roles.pools`), {} when nothing is. `doc` as `published`."""
    doc = read_doc() if doc is None else doc
    if isinstance(doc, dict) and KEY in doc:
        doc = doc.get(KEY)
    pools = doc.get("pools") if isinstance(doc, dict) else None
    return {str(k): [str(x) for x in v] for k, v in pools.items() if isinstance(v, list)} if isinstance(pools, dict) else {}


def lanes(role, doc=None):
    """The lanes of `role` as a tuple: the core's published pool of it (`POOL_OF`) when the document holds a non-empty one, else the test of the
    published lanes (`PUBLISHED`) when the document says something of it, else `FALLBACK[role]`. `doc` as `published`. An unknown role is a
    KeyError: a reader names a role this table has."""
    fallback = FALLBACK[role]
    if role in POOL_OF:
        doc = read_doc() if doc is None else doc
        pool = published_pools(doc).get(POOL_OF[role])
        if pool:
            return tuple(pool)
    test = PUBLISHED.get(role)
    if test is None:
        return fallback
    entries = published(doc)
    if role == "client" and not any("client" in v for v in entries.values()):
        return fallback                      # a document that says nothing of clients leaves the list
    picked = tuple(lane for lane, entry in entries.items() if test(entry))
    return picked or fallback


__all__ = ["DEFAULT_WORK", "FALLBACK", "KEY", "LAST_CHANCE", "LEAD", "LEGACY_STRONG", "PAID", "PUBLISHED", "RESOLVER", "REVIEW_STATIC",
           "STRONG", "POOL_OF", "default_paths", "doc_paths", "lanes", "read_doc", "published", "published_pools"]
