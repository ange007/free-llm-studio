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
    head_bound     room: a head's real p95 must be inside the policy's `head_p95_seconds` | long: twice the link timeout
    relax_first    what the lane gives up first when no head clears both the floor and the bound: speed | quality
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

The precedence, highest first: the policy's `roles:` block (`roles: {code: {floor_q: 0.3}}`), then a legacy policy key that still
names lanes (it decides its field for every lane, exactly as it did), then this table. Pure functions over plain dicts.
"""

BASE = {
    "shape": "single_shot", "steps": False, "tools": None, "few_calls": False, "paid": "no", "paid_by_design": False,
    "smart_first": False, "volume_reserve": False, "floor_q": None, "evidence": False, "head_bound": "room",
    "relax_first": "speed", "rank": ("quality", "speed"), "category": "overall", "strict_rating": False, "weights": None, "apart_from": (),
}
# A lane judged by one rating and nothing else: the rating (of its `category`) is the whole score, every other criterion weighs nothing.
RATING_ONLY = {"rating": 1.0, "speed": 0.0, "capacity": 0.0, "price": 0.0, "reliability": 0.0}

_LOOP = {"shape": "loop", "steps": True, "tools": True, "smart_first": True}
_ONE_CALL = {"shape": "decisive", "tools": False, "few_calls": True, "paid": "tail", "smart_first": True}

# The shipped default. Owner rules (2026-10-07, 2026-10-11): `code` may be weaker but not slow - the fastest route within the margin
# of the best rating leads it, and it gives up quality first; `review` and `reasoning` must be smart and may be slow.
# `review` (owner, 2026-10-21): a review is judged by the reviewer's `overall` rating against the author's, so the lane is ranked by that rating alone
# (`weights`) and its head and first links are not the model that heads `strong` where another model rated as high can lead (`apart_from`).
ROLES = {
    "code": dict(_LOOP, paid="tail", volume_reserve=True, floor_q=0.25, evidence=True, relax_first="quality",
                 rank=("speed", "quality"), category="coding"),
    "plan": dict(_LOOP, paid="any", category="reasoning"),
    "review": dict(_LOOP, paid="tail", volume_reserve=True, floor_q=0.5, head_bound="long", category="overall", weights=RATING_ONLY, apart_from=("strong",)),
    "reasoning": dict(_LOOP, paid="tail", volume_reserve=True, floor_q=0.5, head_bound="long"),
    "strong": dict(_LOOP, head_bound="long", category="agentic"),
    "plan-paid": {"shape": "decisive", "steps": True, "paid": "any", "paid_by_design": True},
    "last-chance": {"shape": "decisive", "steps": True, "paid": "any", "paid_by_design": True},
    "lead": {"shape": "decisive"},
    "review-static": dict(_ONE_CALL, category="coding"),
    "arbiter": dict(_ONE_CALL, category="reasoning", strict_rating=True),
    "fast": {},
    "bulk": {},
    "condense": {},
}

SHAPES = ("loop", "decisive", "single_shot")
PAID = ("any", "tail", "no")
RANKS = (("quality", "speed"), ("speed", "quality"))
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


def _valid(field, value):
    """True when `value` is something `field` can hold (a policy typo is ignored, never a crash or a silent new meaning)."""
    if field == "shape":
        return value in SHAPES
    if field == "paid":
        return value in PAID
    if field == "rank":
        return isinstance(value, (list, tuple)) and tuple(value) in RANKS
    if field in ("head_bound",):
        return value in ("room", "long")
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
