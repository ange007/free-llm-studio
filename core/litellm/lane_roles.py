# -*- coding: utf-8 -*-
"""What each lane is FOR: one table, keyed by role (the lane's name), read by one function, `role_of`.

docs/research/2026-10-11-stable-lanes-and-wave-2.md, section 2.1 and stage S3. Before this module the meaning of a lane was spread
over a dozen constants in `model-plan` (AGENT_TIERS, STATIC_CHAT_TIERS, QUALITY_STRICT_TIERS, PAID_BY_DESIGN_LANES, FLOOR_QUANTILE,
EVIDENCE_LANES, LONG_BOUND_LANES, RELAX_FIRST, AGENT_LANES, DECISIVE_LANES, DEFAULT_CATEGORY) and five policy keys (`require_tool_calls`,
`smart_first_tiers`, `paid_tiers`, `paid_fallback_only`, `volume_reserve.tiers`). They are the fields below.

A lane name is a ROLE, never a provider or a model: nothing here names either, and the table says what a role needs (tools, a floor,
how it ranks), not who serves it. Who serves it is measured by the planner.

Fields (each role takes `BASE` for a field it does not state):

    shape          loop (a room runs a loop of steps on it) | decisive (few calls whose answer decides something) | single_shot (one
                   small completion: titles, condensing, bulk)
    steps          True: a call is a room-sized agent conversation (text plus tool calls; its request is the room window)
    tools          True: a model must call tools reliably here | False: a model that cannot call tools may serve | None: no rule
    few_calls      True: one completion per call, a few a day - a small daily allowance is no reason to rank a model down
    paid           where a priced deployment may stand: any | tail (only behind every free one) | no
    paid_by_design True: no free model is expected here (no "no free head" alert)
    smart_first    True: the free head is reordered by rating, brains before reflexes (policy `prefer_rating_above`)
    volume_reserve True: a strong free model with a large allowance is kept as the reserve (policy `volume_reserve`)
    floor_q        the quantile of the hard-checked pool the lane's quality floor sits at; None: no derived floor
    evidence       True: a route that served merged rooms here is admitted below the floor
    head_p95_max   seconds a head's real p95 may be (and a typical call must finish inside half of it, or the link timeout that cuts it): None, the policy's
                   `head_p95_seconds` (60: a room works step by step); a number; 0, no bound. `HALF_CHAIN` (120) where a room waits on every step and a slow head
                   may take half of the chain's clock; `ROOM_PATIENCE` (300, what a room's client waits for one attempt) for a lane of few calls that must be right:
                   judged on the answer, not on the clock. A tier's own `head_p95_seconds` in the policy decides first
    needs_calls_per_day  requests a day a model must afford to LEAD the lane (a tier's own `min_capacity` in the policy decides first):
                     None     by the shape: a loop lane (a room runs steps on it) as "room", any other as the lane's busiest-day volume with headroom
                     "room"   that, raised to the room bar (policy `room_lane_min_daily`, 300): a room is hundreds of calls
                     "demand" what the lane is really asked for (the spend log over a week, its fallbacks' calls counted: `lane-demand.json`) with the
                              same headroom and no bar of its own, so a lane asked for a few hundred calls a day is not held to a thousand
                     a number that many
    short_quota    what a model whose daily allowance is under that need may do: none (it goes behind in the chain), link (it stays in the chain where its
                   rating puts it and does not lead: it serves until its allowance is spent and the gateway's quota gate holds it from then), head (it may
                   also lead, and hands the lane to the next link when it is spent)
    relax_first   what the lane gives up first when no head clears both the floor and the bound: speed | quality
    rank           how the head is chosen among the routes within TIE_WINDOW points of the best rating:
                     [quality, speed]  the planner's evidence order, then the latency bucket, then the rating
                     [speed, quality]  the fastest measured p95 among them (unmeasured after measured), then the rating
    category       the rating category the lane is judged on
    strict_rating  True: a route with no rating at all is never admitted
    weights        {criterion: weight} laid over the tier's `want` weights when routes are scored (a policy tier's own `weights` come after): a lane
                   ranked by its rating alone says `RATING_ONLY`, so capacity, speed, price and reliability decide nothing between two routes
                   (what must hold of a head stays the hard checks'). None: the `want` weights as they are
    apart_from     lanes whose head model this lane's head and first links are not, where another model rated as high (inside the band of
                   `TIE_WINDOW` points) can lead (`lane_order.keep_apart`): one model should not carry every lane on top of its own work
    client         whether a person's own tool (an IDE, a terminal agent) may call the lane, and as what (`client_view`; a client key's `models` are the lanes this is
                   not `no` for):
                     agent  an agent loop with tool calls where a person waits on every step
                     think  a hard question: a few calls, a minute may be fine
                     quick  a short chat that needs no tools
                     no     closed: a lane sized to the host's own demand, a judge, internal short-prompt work, a gated or paid lane

The precedence, highest first: the policy's `roles:` block (`roles: {code: {floor_q: 0.3}}`), then a legacy policy key that still
names lanes (it decides its field for every lane, exactly as it did), then this table. Pure functions over plain dicts.
"""

BASE = {
    "shape": "single_shot", "steps": False, "tools": None, "few_calls": False, "paid": "no", "paid_by_design": False,
    "smart_first": False, "volume_reserve": False, "floor_q": None, "evidence": False, "head_p95_max": None, "needs_calls_per_day": None,
    "short_quota": "none", "relax_first": "speed", "rank": ("quality", "speed"), "category": "overall", "strict_rating": False, "weights": None,
    "apart_from": (), "client": "no",
}
# A lane judged by one rating and nothing else: the rating (of its `category`) is the whole score, every other criterion weighs nothing.
RATING_ONLY = {"rating": 1.0, "speed": 0.0, "capacity": 0.0, "price": 0.0, "reliability": 0.0}
# What a room's client waits for one attempt (the agent server's LLM `timeout`, 300 s): past it the caller has hung up, so no answer is worth more time. Also the timeout of the head row of a lane that waits (`head_timeout`).
ROOM_PATIENCE = 300.0
# The most a head's slow answer may take of a chain's clock where a room waits on every step: half of it (`latency_plan`'s 240 s budget, no timeout retry;
# `strong` once spent all of it on one head, 2026-10-13). What both `strong` and `reasoning` were held to as the `long` head bound, before it was data.
HALF_CHAIN = 120.0
LEGACY_HEAD_BOUND = {"room": None, "long": HALF_CHAIN}      # what the policy's old `roles: {lane: {head_bound: ...}}` meant, now `head_p95_max`

_LOOP = {"shape": "loop", "steps": True, "tools": True, "smart_first": True}
_ONE_CALL = {"shape": "decisive", "tools": False, "few_calls": True, "paid": "tail", "smart_first": True}
# A lane whose few calls must be right (owner, 2026-10-22: "it is a planner, speed is not critical"): judged on the answer, so a slow route may lead it.
_THINKS = {"head_p95_max": ROOM_PATIENCE}
# A lane a room runs steps on and waits for (measured, 7 days: `strong` 877 calls a day over 91 rooms, `reasoning` 205 a day): a slow head is a slow room, so it
# keeps the half-chain bound, and the room bar of a head's daily allowance, until the lane's work is the few calls of a planner.
_ROOM_WAITS = {"head_p95_max": HALF_CHAIN}

# The shipped default. Owner rules (2026-10-07, 2026-10-11): `code` may be weaker but not slow - the fastest route within the margin
# of the best rating leads it, and it gives up quality first; `review` and `reasoning` must be smart and may be slow.
# `review` (owner, 2026-10-21): a review is judged by the reviewer's `overall` rating against the author's, so the lane is ranked by that rating alone
# (`weights`) and its head and first links are not the model that heads `strong` where another model rated as high can lead (`apart_from`).
# Owner, 2026-10-22: a model that is slow or has a small daily allowance is not weak - for a planner, a reviewer or any lane that needs reasoning that is fine.
# So a lane of few calls that must be right carries `_THINKS` (no 60 s head bound), a need read from what it is really asked for (`demand`) rather than the
# room bar, and, where it makes calls a day rather than a room's hundreds (`plan`, `review`), lets a short allowance lead it and hand it on when it is spent
# (`short_quota: head`). A lane a room runs steps on (`code`, `strong`, `reasoning`) is judged on its volume and its clock as before.
# `client` (design 2026-10-22, "client access belongs to the core"): a person's tool may call the lanes of a room's own agent loop and the short ones, and no lane
# whose head is sized to the host's demand (`plan`, `review`), no judge, no internal work (`bulk`, `condense`), and none that is gated or paid by design.
ROLES = {
    "code": dict(_LOOP, paid="tail", volume_reserve=True, floor_q=0.25, evidence=True, relax_first="quality",
                 rank=("speed", "quality"), category="coding", client="agent"),
    "plan": {**_LOOP, **_THINKS, "paid": "any", "category": "reasoning", "needs_calls_per_day": "demand", "short_quota": "head"},
    "review": {**_LOOP, **_THINKS, "paid": "tail", "volume_reserve": True, "floor_q": 0.5, "category": "overall", "weights": RATING_ONLY,
               "apart_from": ("strong",), "needs_calls_per_day": "demand", "short_quota": "head"},
    "reasoning": {**_LOOP, **_ROOM_WAITS, "paid": "tail", "volume_reserve": True, "floor_q": 0.5, "client": "think"},
    "strong": {**_LOOP, **_ROOM_WAITS, "category": "agentic", "client": "agent"},
    "plan-paid": {**_THINKS, "shape": "decisive", "steps": True, "paid": "any", "paid_by_design": True},
    "last-chance": {"shape": "decisive", "steps": True, "paid": "any", "paid_by_design": True},
    "lead": {**_THINKS, "shape": "decisive"},
    "review-static": {**_ONE_CALL, **_THINKS, "category": "coding"},
    "arbiter": {**_ONE_CALL, **_THINKS, "category": "reasoning", "strict_rating": True},
    "fast": {"client": "quick"},
    "bulk": {},
    "condense": {},
}

SHAPES = ("loop", "decisive", "single_shot")
PAID = ("any", "tail", "no")
SHORT_QUOTA = ("none", "link", "head")
RANKS = (("quality", "speed"), ("speed", "quality"))
CLIENTS = ("agent", "think", "quick", "no")
FIELDS = tuple(BASE)


def _names(raw):
    """The lane names a legacy list holds (a list of strings; anything else holds none)."""
    return {str(n) for n in raw} if isinstance(raw, (list, tuple, set)) else set()


def _legacy(pol):
    """`{field: rule}` for the legacy policy keys this policy still holds. A rule is a function of a lane's name and its value so far."""
    pol = pol if isinstance(pol, dict) else {}
    rules = {}
    if "require_tool_calls" in pol:
        named = _names(pol.get("require_tool_calls"))
        # a lane the list names must call tools; one it does not name has no tool rule - except a lane where tools are optional
        rules["tools"] = lambda lane, have: True if lane in named else (False if have is False else None)
    if "smart_first_tiers" in pol:
        named_smart = _names(pol.get("smart_first_tiers"))
        rules["smart_first"] = lambda lane, have: lane in named_smart
    reserve = pol.get("volume_reserve")
    if isinstance(reserve, dict) and "tiers" in reserve:
        named_reserve = _names(reserve.get("tiers"))
        rules["volume_reserve"] = lambda lane, have: lane in named_reserve
    if "paid_tiers" in pol or "paid_fallback_only" in pol:
        tiers, tail = _names(pol.get("paid_tiers")), _names(pol.get("paid_fallback_only"))
        open_all = "paid_tiers" not in pol or not tiers          # an empty (or absent) `paid_tiers` restricted no lane

        def paid(lane, have):
            if lane in tail:
                return "tail"
            if open_all or lane in tiers:
                return "any"
            return "any" if have == "any" and lane in _BY_DESIGN else "no"
        rules["paid"] = paid
    return rules


_BY_DESIGN = {lane for lane, spec in ROLES.items() if spec.get("paid_by_design")}


def _count(value):
    """True for a number of zero or more (a bool is not one)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _valid(field, value):
    """True when `value` is something `field` can hold (a policy typo is ignored, never a crash or a silent new meaning)."""
    if field == "shape":
        return value in SHAPES
    if field == "paid":
        return value in PAID
    if field == "rank":
        return isinstance(value, (list, tuple)) and tuple(value) in RANKS
    if field == "short_quota":
        return value in SHORT_QUOTA
    if field == "client":
        return value in CLIENTS
    if field == "needs_calls_per_day":
        return value is None or value in ("room", "demand") or _count(value)
    if field == "head_p95_max":
        return value is None or _count(value)
    if field == "relax_first":
        return value in ("speed", "quality")
    if field == "tools":
        return value in (True, False, None)
    if field == "floor_q":
        return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1)
    if field == "category":
        return isinstance(value, str) and bool(value)
    if field == "weights":
        return value is None or (isinstance(value, dict) and all(isinstance(k, str) and isinstance(w, (int, float)) and not isinstance(w, bool) and w >= 0
                                                                 for k, w in value.items()))
    if field == "apart_from":
        return isinstance(value, (list, tuple)) and all(isinstance(n, str) and n for n in value)
    return isinstance(value, bool)


def own_roles(pol):
    """The policy's `roles:` block, `{lane: {field: value}}` with only the fields it may set ({} when absent or not a mapping)."""
    raw = pol.get("roles") if isinstance(pol, dict) else None
    out = {}
    for lane, spec in (raw.items() if isinstance(raw, dict) else ()):
        if isinstance(spec, dict):
            out[str(lane)] = {k: (tuple(v) if k in ("rank", "apart_from") else v) for k, v in spec.items() if k in BASE and _valid(k, v)}
            old = spec.get("head_bound")                         # the policy's old field (`room` | `long`): honoured as `head_p95_max` unless that is stated
            if old in LEGACY_HEAD_BOUND and "head_p95_max" not in out[str(lane)]:
                out[str(lane)]["head_p95_max"] = LEGACY_HEAD_BOUND[old]
    return out


def role_of(lane, pol=None):
    """The fields of role `lane` under policy `pol`: `BASE`, the shipped `ROLES` entry, a legacy policy key, the policy's `roles:` entry."""
    lane = str(lane or "")
    out = dict(BASE)
    out.update(ROLES.get(lane) or {})
    for field, rule in _legacy(pol).items():
        out[field] = rule(lane, out[field])
    out.update(own_roles(pol).get(lane) or {})
    return out


def table(pol=None):
    """`{lane: fields}` for every lane the table, the policy's `roles:` or a legacy key names: the shipped roles in their order, then the
    others sorted (the order a caller walks lanes in, so a config it writes keeps its order)."""
    extra = set(own_roles(pol))
    pol_d = pol if isinstance(pol, dict) else {}
    for key in ("require_tool_calls", "smart_first_tiers", "paid_tiers", "paid_fallback_only"):
        extra |= _names(pol_d.get(key))
    if isinstance(pol_d.get("volume_reserve"), dict):
        extra |= _names(pol_d["volume_reserve"].get("tiers"))
    return {lane: role_of(lane, pol) for lane in list(ROLES) + sorted(extra - set(ROLES))}


def lanes_where(pol, field, value=True):
    """The lanes whose `field` equals `value`, in `table` order."""
    return [lane for lane, spec in table(pol).items() if spec.get(field) == value]


# The clock of a lane that waits for its answer (`head_p95_max` over the link timeout): the head's row is given the bound as its timeout, and the chain
# a budget for the head and one more link, so the bound the planner picks heads by is a bound the gateway holds them to (a head the planner admits at p95
# 250 s and the gateway cuts at 120 s would burn 120 s and fall to the next link on every slow call).
LINK_SECONDS = 120.0          # an agent-lane link's timeout (`modelplan.settings.LINK_TIMEOUT_SECONDS`)
CHAIN_MARGIN = 30.0           # the answer's way back and the proxy's own work, as in `chain_deadline` (the room's patience minus margins)


def waits(spec):
    """True for a role whose head bound is a finite number of seconds over the link timeout: its lane has a clock of its own."""
    bound = spec.get("head_p95_max")
    return isinstance(bound, (int, float)) and not isinstance(bound, bool) and LINK_SECONDS < bound < float("inf")


def head_timeout(spec):
    """The `timeout` of the head row of a lane that waits (its `head_p95_max`), else None: the usual link timeout stands."""
    return float(spec["head_p95_max"]) if waits(spec) else None


def chain_budget(spec):
    """The wall clock of one request on a lane that waits: its head's timeout, one link at the usual timeout and the margin, else None: the
    gateway's own budget (`chain_deadline.CHAIN_SECONDS`) stands."""
    return head_timeout(spec) + LINK_SECONDS + CHAIN_MARGIN if waits(spec) else None


# ---- what a person's tool may call: published as guard.json `lane_roles` and read by the gateway's key tools (a client key's `models`) ----------------------------------
CLIENT_WHY = {"agent": "an agent loop with tool calls: a person waits on every step",
              "think": "a hard question: a few calls, a minute may be fine",
              "quick": "a short chat that needs no tools"}


def client_why(spec):
    """The sentence that says why a role is, or is not, open to a client, from the role's own fields (never from its name)."""
    if spec["client"] in CLIENT_WHY:
        return CLIENT_WHY[spec["client"]]
    if spec["paid_by_design"]:
        return "closed: gated or paid by design"
    if spec["needs_calls_per_day"] == "demand":
        return "closed: its head is sized to the host's own measured demand, not to a person's"
    if spec["shape"] == "decisive":
        return "closed: a decisive lane, a few calls that decide something"
    return "closed: internal short-prompt work"


def client_view(pol=None):
    """`{lane: {"client", "shape", "tools", "category", "why"}}` for every lane of `table(pol)`: the document the planner publishes (guard.json
    `lane_roles`), so a key tool reads which lanes a client may call and why instead of holding a list of its own."""
    out = {}
    for lane, spec in table(pol).items():
        out[lane] = {"client": spec["client"], "shape": spec["shape"], "tools": spec["tools"], "category": spec["category"], "why": client_why(spec)}
    return out


def client_lanes(pol=None):
    """The lanes a client may call, in `table` order: the names a client key's `models` hold."""
    return [lane for lane, view in client_view(pol).items() if view["client"] != "no"]
