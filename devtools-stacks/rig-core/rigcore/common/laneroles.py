"""`rigcore.common.laneroles` - the ONE rig reader of which lanes play which role (audit 2026-11-11, "decided in more than one place", item 1).

A lane's name is a role, and the roles are the core's (`litellm/lane_roles.py` `ROLES`), published by the planner into guard.json as
`lane_roles.lanes{lane: {client, shape, tools, category, why, patience, rooms}}` (core docs/contract.md section 3). Every rig module that needs
"the lanes a room may move sideways to", "the lanes a review may run on", "the lanes the panel shows first" or "the lanes a client is told to call"
asks `lanes(role)` here; no other module holds a tuple of lane names (tests/test_one_place_rules_2026_11_11.py).

A role the core publishes is read from the published document: its pool (`POOL_OF`: role -> the core's `lane_roles.pools` name, core
`lane_roles.POOLS`), else the test of one lane's entry (`PUBLISHED`); a role it does not publish answers `FALLBACK`, the rig's last hand-written
list (equal to the core's pools today). When the core publishes another role, its row in `POOL_OF` is the one-line switch.
The single lanes the ladder names by role (`STRONG`, `LAST_CHANCE`, ...) are the heads of the core's one-lane pools (`SINGLE_POOL`); they are
module constants because the ladder reads them at import, `pool_head(name)` reads the published head at call time, and a test holds every fallback
here equal to the pinned core's `lane_roles.POOLS` (tests/test_one_place_rules_2026_11_11.py), so a core rename fails the suite before it ships.
`room_plan` and `menu` have no core pool: they are the rig's own choices, kept here and nowhere else.
"""
import json
import os
import re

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
    "panel_main": ("code", "plan", "review", "reasoning", "strong", "fast", "interactive"),
    # the lanes a client (an IDE agent) is told to call
    "client": ("code", "reasoning", "strong", "fast", "interactive"),
    # the lanes the strong plan before a room's first step is asked of, in order (the scout policy's default `plan_lanes`, `rigcore.roomplan`)
    "room_plan": (STRONG, "reasoning"),
    # the lanes a person picks a canvas profile from in Telegram (`/tier`; `/tier all` lists every one)
    "menu": ("plan", "code", "review", "reasoning", "fast", "bulk"),
}
# role -> the core's pool(s) (guard.json `lane_roles.pools`); several pools are joined in order, each lane once
POOL_OF = {"peer": ("work",), "review_pool": ("review",), "review_rotation": ("static_review",), "client": ("client",), "panel_main": ("loop", "client")}
# the single lanes and the one-lane pool each one heads
SINGLE_POOL = {"STRONG": "escalation", "DEFAULT_WORK": "start", "RESOLVER": "resolver", "LEAD": "presiding", "PAID": "paid_rung", "LAST_CHANCE": "last_resort"}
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


def not_routable(lane, doc=None):
    """True when the planner's published entry for `lane` says no first attempt may be routed there: `rooms: false` (no room may call it) or
    `paid_by_design: true` (money is never a first rung). False for a lane the document does not publish (or no document): the caller keeps its own
    name denylist for that case (`ladder.routable`). The one reader of those two fields for routing."""
    entry = published(doc).get(str(lane or "").strip().lower())
    return bool(entry) and (entry.get("rooms") is False or entry.get("paid_by_design") is True)


def published_pools(doc=None):
    """`{pool: [lane, ...]}` the planner published (guard.json `lane_roles.pools`), {} when nothing is. `doc` as `published`."""
    doc = read_doc() if doc is None else doc
    if isinstance(doc, dict) and KEY in doc:
        doc = doc.get(KEY)
    pools = doc.get("pools") if isinstance(doc, dict) else None
    return {str(k): [str(x) for x in v] for k, v in pools.items() if isinstance(v, list)} if isinstance(pools, dict) else {}


def pool_head(name, doc=None):
    """The first lane of the core's one-lane pool `name` (`SINGLE_POOL`: escalation, start, resolver, presiding, paid_rung, last_resort) as
    published, else this module's constant for it."""
    pool = published_pools(read_doc() if doc is None else doc).get(name)
    return pool[0] if pool else globals()[next(const for const, pool_name in SINGLE_POOL.items() if pool_name == name)]


def lanes(role, doc=None):
    """The lanes of `role` as a tuple: the core's published pool of it (`POOL_OF`) when the document holds a non-empty one, else the test of the
    published lanes (`PUBLISHED`) when the document says something of it, else `FALLBACK[role]`. `doc` as `published`. An unknown role is a
    KeyError: a reader names a role this table has."""
    fallback = FALLBACK[role]
    if role in POOL_OF:
        doc = read_doc() if doc is None else doc
        pools = published_pools(doc)
        joined = tuple(dict.fromkeys(lane for name in POOL_OF[role] for lane in pools.get(name) or ()))
        if joined:
            return joined
    test = PUBLISHED.get(role)
    if test is None:
        return fallback
    entries = published(doc)
    if role == "client" and not any("client" in v for v in entries.values()):
        return fallback                      # a document that says nothing of clients leaves the list
    picked = tuple(lane for lane, entry in entries.items() if test(entry))
    return picked or fallback


def head_row(tiers, lane):
    """The row of the deployment that heads `lane` (highest weight, first listed on a tie), or None when the gateway has
    no such lane or marks it unavailable."""
    best, best_w = None, None
    for row in (tiers or []):
        if str(row.get("alias") or "") != lane or str(row.get("state") or "ok").lower() not in ("ok", "slow", ""):
            continue
        try:
            weight = float(row.get("weight")) if row.get("weight") is not None else 1.0
        except (TypeError, ValueError):
            weight = 1.0
        if best_w is None or weight > best_w:
            best, best_w = row, weight
    return best


def lane_head(tiers, lane):
    """The model that heads `lane`, or "" when the gateway has no such lane or marks it unavailable."""
    row = head_row(tiers, lane)
    return str(row.get("model") or "") if row else ""


def model_family(model_str):
    """A loose family name for a model string - `openrouter/deepseek/deepseek-chat-v3.1:free` and
    `nvidia_nim/deepseek-ai/deepseek-v4.1-flash` should both read as "deepseek"; the provider
    directory and the version/size tail are noise for "is this the same maker's model as the
    implementer's". Takes the last path segment, drops the `:free` suffix and anything from the
    first digit or `-`/`_` boundary before one, and lowercases what is left.
    """
    tail = str(model_str or "").split("/")[-1].split(":")[0]
    match = re.match(r"[a-zA-Z]+", tail)
    return (match.group(0) if match else tail).lower()


__all__ = ["DEFAULT_WORK", "FALLBACK", "KEY", "LAST_CHANCE", "LEAD", "LEGACY_STRONG", "PAID", "PUBLISHED", "RESOLVER", "REVIEW_STATIC",
           "STRONG", "POOL_OF", "SINGLE_POOL", "default_paths", "pool_head", "doc_paths", "lanes", "not_routable", "read_doc", "head_row", "lane_head", "model_family", "published", "published_pools"]
