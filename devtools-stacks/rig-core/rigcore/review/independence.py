"""`rigcore.review.independence` - which lane reviews a room, chosen by the model that served the author.

rig-bridge-2026-10-03-the-reviewer-is-the-authors-model, s1. A review is worth something when the reviewer
is independent of the author and at least as capable. The old rotation compared lane-name families and
skipped the check when either side was unknown, so 57% of review calls were served by the model that also
wrote the work (nemotron-3-super, agentic 11.2).

Rule (`choose_reviewer_lane`): among the free lanes the gateway answers for, a lane is eligible when its head
model is not the author's served model and its rating (the quality index's `agentic`, else `overall`) is known
and is at least the author's. Eligible lanes rank by rating, then by "not used by this task yet", then by pool
order. An unknown author model or an unrated head is never independent. With no eligible lane the best
available one is used (a different model first, then the higher rating) and the round says why in `reason`
("same-model review" when it is the author's own model).
"""
import datetime
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from rigcore import common as _common
from rigcore import findings as _findings
import rigcore.common.config as _config
import rigcore.common.ladder as _ladder
import rigcore.common.laneroles as _laneroles
import rigcore.common.reviewstrength as _strength
from rigcore import gateway as _gateway
from rigcore import records as _records
from rigcore import room as _room

# Free lanes a review may run on; a paid lane is never chosen for a review. `review-static` is last: it is a
# one-shot completion, not an agent, and its head is unrated on the live gateway.
REVIEW_POOL = _laneroles.FALLBACK["review_pool"]          # the name tests and old readers keep; the live pool is `review_pool()`
# rig-model-2026-10-04-a-presiding-service-for-planning-and-review: the presiding lane. A candidate like the
# others (its head model is the head of the lane, rated and compared the same way), with two differences: it is
# a single-shot lane, so only the one-completion review may run on it (an agent room's key is refused by the
# gateway, see `AGENT_POOL`); and it is allowed to be paid - the owner chose it - while every other lane here
# is free. Among lanes that are independent and at least as capable, `lead` is preferred.
LEAD_LANE = _laneroles.LEAD


def review_pool():
    """The lanes a review may run on, in preference order (`laneroles.lanes("review_pool")`, the one reader of lane roles)."""
    return _laneroles.lanes("review_pool")


def agent_pool():
    """`review_pool()` without the lanes an agent room cannot run on (`lead`, the one-shot static reviewer)."""
    return tuple(lane for lane in review_pool() if lane not in (LEAD_LANE, _laneroles.REVIEW_STATIC))


AGENT_POOL = agent_pool()
QUALITY_INDEX_PATHS = tuple(p for p in (os.environ.get("RIG_QUALITY_INDEX", ""),
                                        "/quality-index.json",    # the bridge container's mount
                                        os.path.join(_config.litellm_mirror(), "quality-index.json"),
                                        "/var/lib/review-server/quality-index.json",
                                        "/etc/litellm/quality-index.json") if p)
SAME_MODEL = "same-model review"
INDEPENDENT = "independent"
CHAIN_READER = "independent chain reader"      # the picked lane's head is under the bar; a reader of its chain at the bar answers (`choose_reviewer_lane`)
MIN_PREFIX = 8          # a shorter name is not allowed to match a longer one by prefix
SIZE_TAIL = re.compile(r"^\d+(?:\.\d+)?[bm]")


def model_key(model):
    """The comparable part of a model name, the way `quality-index-build` keys its index: letters, digits and dots."""
    text = str(model or "").lower().replace("+", "plus").split("/")[-1]
    text = re.sub(r":free$|-latest$|-instruct$|-it$", "", text)
    return re.sub(r"[^a-z0-9.]", "", text)


def load_ratings(paths=None):
    """The quality index as a dict, from the first readable path; {} when none is readable (nothing is rated)."""
    for path in (paths if paths is not None else QUALITY_INDEX_PATHS):
        try:
            with io.open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data:
            return data
    return {}


_INDEX_NAMES = {"of": None, "keys": {}}     # the names map of the last index read (`named_keys`): one index object, one map


def named_keys(index):
    """`{model_key(name): index key}` over the `names` each entry of the index answers to (core `quality-index-build` writes them, the names its own
    matcher reads from aliases.json): a provider's id spelled as one of them (`mistral-large-4-0` of `mistral-large-4`) is that key, as the gateway
    rates it. A name two keys share is no answer. Kept for the last index object read."""
    if _INDEX_NAMES["of"] is index:
        return _INDEX_NAMES["keys"]
    found, shared = {}, set()
    for key, entry in (index or {}).items():
        for name in ((entry.get("names") or ()) if isinstance(entry, dict) else ()):
            spelled = model_key(name)                    # the name as it is: a version is never read with its dot dropped (`x-2.5` is not `x25`, docs/OPERATOR.md)
            if spelled and found.setdefault(spelled, key) != key:
                shared.add(spelled)
    for spelled in shared:
        found.pop(spelled, None)
    _INDEX_NAMES.update(of=index, keys=found)
    return found


def _entry(model, index):
    key = model_key(model)
    if not key or not index:
        return key, None
    if isinstance(index.get(key), dict):                 # the exact key, or a name the index's own entry carries (`names`, written by core `rating_match`): never a spelling with its dots dropped
        return key, index[key]
    named = named_keys(index)
    if isinstance(index.get(named.get(key)), dict):
        return named[key], index[named[key]]
    # One name may extend the other only by a parameter size ("nemotron3super" / "nemotron3super120ba12b"); a
    # version tail ("lagunaxs2.1" against "lagunaxs2") is a different model and does not match.
    best = None
    for name, value in index.items():
        if not isinstance(value, dict):
            continue
        short, long_ = (name, key) if key.startswith(name) else (key, name) if name.startswith(key) else ("", "")
        if len(short) >= MIN_PREFIX and SIZE_TAIL.match(long_[len(short):]):
            if best is None or len(long_) - len(short) < best[0]:
                best = (len(long_) - len(short), name)
    return (best[1], index[best[1]]) if best else (key, None)


# A serving variant is the same weights under another label: a quantisation tail never makes a different model.
VARIANT_TAIL = re.compile(r"(?:fp\d+|bf16|int\d+|awq|gptq)$")


def canonical(model, index):
    """The identity two model strings are compared by. The index key when one matches, else the model's own key,
    then made lane- and spelling-proof: dots dropped (the index lists "glm5.3flash" and "glm53flash" for one model,
    so the name a lane head carries and the name the spend log carries must not decide independence) and a
    quantisation tail removed. The same served model on another lane therefore has the same identity."""
    key = _entry(model, index)[0].replace(".", "")
    return VARIANT_TAIL.sub("", key) or key


def rating_of(model, index, fields=("agentic", "overall")):
    """The model's `agentic` rating, else its `overall`, else None (unknown); `fields` names the ratings read, in order."""
    entry = _entry(model, index)[1] or {}
    for field in fields:
        try:
            value = entry.get(field)
            if value is not None:
                return float(value)
        except (TypeError, ValueError):
            continue
    return None


FLOOR_QUANTILE = 0.5     # the planner's own share for a `review` lane (`modelplan.lane_rules.resolve_lane_rules`, the `floor_quantile` default)
FLOOR_POOL_MIN = 3       # fewer rated models than this are not a distribution: no floor, as in the planner
# The planner publishes the floor each lane admits a head by in guard.json (`lane_floors`: {version, written, lanes: {lane: {floor, category, source,
# why}}}), which `litellm-usage-push` carries to the mirror the bridge mounts. A floor read from there is the planner's own number; the quantile below is
# the stand-in for a gateway whose file is missing, unreadable or older than a day (the planner writes it on every run).
LANE_FLOORS_KEY = "lane_floors"
LANE_FLOORS_FRESH_S = 86400
GUARD_PATHS = _laneroles.default_paths()


def guard_paths():
    """Where guard.json is looked for: `RIG_GUARD` alone when it is set (a test, or a host that keeps it elsewhere), else `GUARD_PATHS`."""
    own = os.environ.get("RIG_GUARD", "")
    return (own,) if own else GUARD_PATHS


def load_guard(paths=None):
    """guard.json as a dict, from the first readable path; {} when none is readable (nothing is published)."""
    for path in (paths if paths is not None else guard_paths()):
        try:
            with io.open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def published_floor(lane="review", guard=None, now=None):
    """`(floor, source)` the planner published for `lane` (guard.json `lane_floors`), or None when nothing usable is published: no document, a document of
    another version or older than `LANE_FLOORS_FRESH_S`, no entry for the lane, or an entry read in another rating than `overall` (the rating the reviewer
    and the author are compared by). An entry whose floor is null is an answer, not a gap: `(None, why)` - the planner found no derived floor and nothing is
    to be under. `guard`: the loaded document (None: read it, `load_guard`). Pure given `guard` and `now`."""
    doc = (guard if guard is not None else load_guard() or {}).get(LANE_FLOORS_KEY)
    if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("lanes"), dict):
        return None
    try:
        age = (time.time() if now is None else now) - float(doc.get("written"))
    except (TypeError, ValueError):
        return None
    entry = doc["lanes"].get(lane)
    if age > LANE_FLOORS_FRESH_S or age < -LANE_FLOORS_FRESH_S or not isinstance(entry, dict) or entry.get("category") != "overall":
        return None
    why = "published by the planner (%s)" % (str(entry.get("why") or entry.get("source") or "no sentence")[:160],)
    value = entry.get("floor")
    if value is None:
        return None, why
    try:
        return float(value), why
    except (TypeError, ValueError):
        return None


def author_tolerance(lane="review", guard=None):
    """The `overall` points a reviewer may stand under the author's rating and still count as strong against it (`common.reviewstrength`): data, read where the
    floor is. An `author_tolerance` on the planner's published entry for the lane (guard.json `lane_floors.lanes.<lane>`, if the planner carries one) stands;
    else the host's override, the environment variable RIG_AUTHOR_TOLERANCE; else `reviewstrength.AUTHOR_TOLERANCE`. A value that is not a number >= 0 is
    ignored. `guard`: the loaded document (None: read it, `load_guard`)."""
    doc = (guard if guard is not None else load_guard() or {}).get(LANE_FLOORS_KEY)
    entry = (doc.get("lanes") or {}).get(lane) if isinstance(doc, dict) and isinstance(doc.get("lanes"), dict) else None
    for value in (entry.get("author_tolerance") if isinstance(entry, dict) else None, os.environ.get("RIG_AUTHOR_TOLERANCE")):
        try:
            if value is not None and float(value) >= 0:
                return float(value)
        except (TypeError, ValueError):
            continue
    return _strength.AUTHOR_TOLERANCE


def review_floor(tiers, index, quantile=FLOOR_QUANTILE, published=None):
    """`(floor, source)`: the `overall` rating a review lane asks of a model, and how it was got. `published` (`published_floor`, the number the planner
    wrote into guard.json) stands whenever it is given. Without it the floor is the planner's rule over what the gateway serves: the planner derives it
    each run as a quantile of the ratings of the routes that pass its hard checks, so here the quantile (linear interpolation) of the `overall` ratings
    of the distinct models the gateway has a route for, whatever the lane. `(None, why)` when fewer than `FLOOR_POOL_MIN` of them are rated (nothing to
    compare with). Pure: no I/O. 2026-10-21 on the live gateway: 59.9 here, 57 in the planner."""
    if published is not None:
        return published
    seen = {}
    for row in (tiers or []):
        model = str(row.get("model") or "")
        value = rating_of(model, index, ("overall",)) if model else None
        if value is not None:
            seen[canonical(model, index)] = value
    if len(seen) < FLOOR_POOL_MIN:
        return None, "no floor: %d rated model(s) on the gateway (%d needed)" % (len(seen), FLOOR_POOL_MIN)
    ordered = sorted(seen.values())
    pos = max(0.0, min(1.0, float(quantile))) * (len(ordered) - 1)
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    floor = ordered[low] + (ordered[high] - ordered[low]) * (pos - low)
    return round(floor, 1), "derived: the %g quantile of overall on %d models the gateway serves" % (quantile, len(ordered))


def _head_row(tiers, lane):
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
    row = _head_row(tiers, lane)
    return str(row.get("model") or "") if row else ""


def _paid(tiers, lane):
    """Whether the lane's HEAD is paid. 'Any deployment paid' dropped a whole free-headed lane because one rung of it
    could cost money (rig-review-2026-10-10-the-reviewer-is-still-the-authors-model): the head is what answers."""
    row = _head_row(tiers, lane)
    return bool(row and row.get("costs"))


def _other_lanes(tiers, pool):
    """Gateway lanes outside `pool`, in gateway order, that a ROOM may be put on: `ladder.routable` (a plain lane name that is not the paid, last-chance or
    presiding lane - `lead` is refused to a room key by the gateway, LEAD_CALLERS), never a `-fbN` link of another, never a public name (`<account>:<model>`,
    a deployment with no chain behind it), and only a lane with a chain (an `<alias>-fbN` link the gateway lists): a reviewer room asks the gateway to walk
    its chain over readers (`reader_ask`), and a one-deployment group has nothing to walk to. Measured 2026-11-10: rooms 955edbbf (`google:...`), ede67fab and
    c75d0f96 (`lead`) were started on such names, and 2afc9ece / 76261ab7 on `gemini36` (one rate-limited deployment, refused every minute)."""
    aliases = [str(row.get("alias") or "") for row in (tiers or [])]
    chained = {_ladder.base_lane(alias) for alias in aliases if _ladder.base_lane(alias) != alias}
    seen = []
    for alias in aliases:
        if alias and alias not in pool and alias not in seen and alias in chained and _ladder.routable(alias) == alias:
            seen.append(alias)
    return seen


def choose_reviewer_lane(author_model, tiers, index, used=(), pool=None, last="", rotate=False, exclude=(), also_authors=(), min_rating=None,
                         floor=None, bar_models=None, tolerance=None, allow_same=False):
    """The review lane for a task whose author was served `author_model`: a dict with `lane`, `model`, `rating`,
    `author_model`, `author_rating`, `same_model` and `reason` (INDEPENDENT, SAME_MODEL, "lower-rated reviewer", "unrated reviewer",
    "author model unknown" or "no lane answered"). `exclude` lists models that must not review this round (a reviewer
    that gave no verdict): a lane headed by one of them, under any lane name, is not a candidate. `also_authors` are the
    other models that served a real share of the reviewed turns: each counts as the author's own model, and the reviewer
    must rate at least as high as the best of them. `min_rating` (a second review of a weak approval, `common.reviewstrength`) also asks the head's
    `overall` rating to be known and at least that: a lane under it is never `eligible`, so the reason says "lower-rated reviewer" or
    "unrated reviewer" when no lane reaches it. The first pick prefers a lane the strength rule (`common.reviewstrength`) would call strong: a head
    whose `overall` rating is at least the larger of `floor` (the review lane's, None: none), the best `overall` of the author models (`bar_models`,
    default the author and `also_authors`) less `tolerance` (points, None: `reviewstrength.AUTHOR_TOLERANCE`) and `min_rating`, and that is not the author's own
    model; when any lane does, only those are picked from (stickiness included), the best by the ranking below, else the ranking stands unchanged. `allow_same` (a
    second review's last resort, `start.second_review`, when no other model reaches the bar): a head that is the author's own model counts as reaching the bar
    too, but a different model that reaches it is still picked first. The answer carries `author_overall`, `author_tolerance` and `bar`. `pool` None:
    `review_pool()`. Pure given `pool`: no I/O."""
    pool = review_pool() if pool is None else pool
    author_key = canonical(author_model, index) if author_model else ""
    author_keys = {author_key} | {canonical(m, index) for m in (also_authors or ()) if m} if author_key else set()
    rates = [r for r in (rating_of(m, index) for m in ([author_model] + list(also_authors or ())) if m) if r is not None]
    author_rate = max(rates) if rates else None
    bar_rates = [r for r in (rating_of(m, index, ("overall",)) for m in (bar_models if bar_models is not None else [author_model] + list(also_authors or ())) if m)
                 if r is not None]
    author_overall = max(bar_rates) if bar_rates else None
    tolerance = _strength.tolerance_of({"author_tolerance": tolerance})
    bar = max(float(floor or 0.0), float(author_overall) - tolerance if author_overall is not None else 0.0, float(min_rating or 0.0))
    used = set(used or ())
    barred = {canonical(m, index) for m in (exclude or ()) if m}
    cands = []

    def add(lane, order):
        head = lane_head(tiers, lane)
        if not head or (_paid(tiers, lane) and lane != LEAD_LANE):
            return
        key, rate = canonical(head, index), rating_of(head, index)
        if key in barred:
            return
        same = key in author_keys
        eligible = bool(author_key) and not same and rate is not None \
            and (author_rate is None or rate >= author_rate)
        overall = rating_of(head, index, ("overall",))
        if min_rating is not None:
            eligible = eligible and overall is not None and overall >= float(min_rating)
        meets = bar > 0 and (allow_same or not same) and overall is not None and overall >= bar
        # the gateway walks a reviewer room's chain over readers only (`reader_ask`): a head under the bar does not answer, any route of the chain at the bar does
        reads = [] if meets or bar <= 0 else readers_at_bar(tiers, index, bar, () if allow_same else author_keys, only=lane)
        cands.append({"lane": lane, "model": head, "rating": rate, "same": same, "eligible": eligible, "meets": meets, "reader": reads[0] if reads else "",
                      "reader_overall": rating_of(reads[0], index, ("overall",)) if reads else None,
                      "rank": (eligible, eligible and lane == LEAD_LANE, rate if rate is not None else -1.0,
                               lane not in used, -order)})

    for order, lane in enumerate(pool):
        add(lane, order)
    # 3 rounds judged by their author's own model (b2316f73, a3e0ad89, a1f3492c): every pool lane was headed by it.
    # Another lane the gateway serves is better than the author reading its own work, so with no pool lane
    # that differs, the other gateway lanes join - after the pool, so they never outrank a pool lane.
    if author_key and cands and all(c["same"] for c in cands):
        for order, lane in enumerate(_other_lanes(tiers, pool), start=len(pool)):
            add(lane, order)
    out = {"author_model": author_model or "", "author_rating": author_rate, "author_overall": author_overall, "author_tolerance": tolerance, "bar": bar}
    if not cands:
        out.update(lane="review", model="", rating=None, same_model=False, reason="no lane answered")
        return out
    # The ranking is by `agentic` (what a loop of steps needs) but the strength of the approval is judged by `overall`: a lane that reaches the bar
    # by `overall` is picked from first, so the normal path yields a strong review and a second review is the exception.
    # With no head at the bar, a lane whose chain holds a reader at the bar (not the author) is picked from: the room's reader is that route, not the head.
    cands = [c for c in cands if c["meets"]] or [c for c in cands if c["reader"]] or cands
    # An eligible lane always outranks the others; with none, a different model beats the author's own.
    pick = max(cands, key=lambda c: c["rank"] if c["eligible"] else (False, not c["same"]) + c["rank"][1:])
    # One lane decides a task's review: the lane that judged the previous round judges this one too, so rounds do
    # not overrule each other (dd910a25: review-static ok, strong ok, lead two blockers). Not when it is the
    # author's own model, and not when the caller asks for a different, independent reviewer (`rotate`).
    keep = next((c for c in cands if last and c["lane"] == last and not c["same"]), None) if not rotate else None
    # Stickiness respects eligibility: a lane that is not independent-and-rated does not hold the seat against one
    # that is.
    if keep and (keep["eligible"] or not pick["eligible"]):
        pick = keep
    if pick["reader"] and not pick["meets"]:
        reason = CHAIN_READER                       # the head is not who answers: a reader of its chain at the bar is, and the author's own model is out of the walk
    elif pick["eligible"]:
        reason = INDEPENDENT
    elif pick["same"]:
        reason = SAME_MODEL
    elif not author_key:
        reason = "author model unknown"
    else:
        reason = "unrated reviewer" if pick["rating"] is None else "lower-rated reviewer"
    out.update(lane=pick["lane"], model=pick["model"], rating=pick["rating"], same_model=pick["same"] and not pick["reader"], reason=reason)
    if pick["reader"]:
        out.update(chain_reader=pick["reader"], reader_overall=pick["reader_overall"])      # `reviewstrength.assess` rates the round by it: it is who answers
    return out


# ------------------------------------------------------------------------------------- the served model


def dominant_model(counts):
    """(model, share) of the most-called model in {model: calls}, or ("", 0.0)."""
    total = sum(int(v) for v in (counts or {}).values())
    if not total:
        return "", 0.0
    model = max(counts, key=lambda m: int(counts[m]))
    return str(model), int(counts[model]) / float(total)


def spend_epoch(stamp):
    """Epoch seconds of a spend-log `startTime` (ISO, "Z" or an offset, naive = UTC) or a number; None when unreadable."""
    if isinstance(stamp, (int, float)):
        return float(stamp)
    text = str(stamp or "").strip().replace("Z", "+00:00")
    try:
        when = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.timestamp()


# The lanes a room's own work runs on: the review pool's agent lanes and the ladder's rungs (`code`, `strong`, `plan-paid`, `last-chance`). A call on
# any other lane (the condenser, a summary, a one-shot helper) is not the author's work, and a row that names no lane cannot be told apart and stays.
WORK_LANES = frozenset(AGENT_POOL) | {_ladder.STRONG_LANE, _ladder.PAID_LANE, _ladder.LAST_CHANCE_LANE, _ladder.DEFAULT_WORK_LANE}


def work_rows(rows):
    """`rows` without the calls made on a lane that is not one of the room's work lanes (`WORK_LANES`); a row with no `lane` is kept."""
    return [r for r in (rows or []) if not r.get("lane") or r["lane"] in WORK_LANES]


def served_counts(rows, since=None, until=None):
    """{served model: successful calls} from spend rows as `room-failures.fetch_spend` shapes them (`served`, `ok`, `t`).
    With `since` and/or `until` (epoch seconds) only the calls inside that window count; a row with no readable time never does."""
    out = {}
    for row in (rows or []):
        model = str(row.get("served") or "")
        if not model or not row.get("ok", True):
            continue
        if since is not None or until is not None:
            when = spend_epoch(row.get("t"))
            if when is None or (since is not None and when <= since) or (until is not None and when > until):
                continue
        out[model] = out.get(model, 0) + 1
    return out


def shares_of(counts):
    """{model: share of the calls}, most-called first; {} for no calls."""
    total = sum(int(v) for v in (counts or {}).values())
    return {m: round(int(c) / float(total), 3) for m, c in sorted(counts.items(), key=lambda kv: -int(kv[1]))} if total else {}


def last_round_at(row):
    """When the previous review round landed (epoch), or None for a task's first round. A void round reviewed nothing,
    so it does not close the window."""
    stamps = [spend_epoch(h.get("at")) for h in ((row or {}).get("review_rounds_history") or [])
              if isinstance(h, dict) and not h.get("void")]
    stamps = [s for s in stamps if s is not None]
    return max(stamps) if stamps else None


SPEND_ROWS_TTL_S = 120
_SPEND_ROWS = {}       # (alias, days) -> (read at, rows): one alias is not read twice within a review pass


def fetch_spend_rows(alias, days=3, call=None):
    """`_read_spend_rows`, kept `SPEND_ROWS_TTL_S` per (alias, days): each read is a ~1 s `LIKE` query in the gateway's database (54 in 3 min,
    2026-11-02). A read that failed (None) is not kept; a caller that passes its own `call` (tests) is never served from the keep."""
    if call is not None or not alias:
        return _read_spend_rows(alias, days=days, call=call)
    now = time.time()
    hit = _SPEND_ROWS.get((alias, days))
    if hit and now - hit[0] < SPEND_ROWS_TTL_S:
        return hit[1]
    rows = _read_spend_rows(alias, days=days)
    if rows is not None:
        for key in [k for k, v in _SPEND_ROWS.items() if now - v[0] >= SPEND_ROWS_TTL_S]:
            _SPEND_ROWS.pop(key, None)                            # bounded: only what is still fresh stays
        _SPEND_ROWS[(alias, days)] = (now, rows)
    return rows


def _read_spend_rows(alias, days=3, call=None):
    """The room's spend rows by key alias through the management route `room-failures` uses; None when the host
    has no `room_keys` or the gateway does not answer. `call` replaces `room_keys.call` in tests."""
    if not alias:
        return None
    if call is None:
        for path in ("/usr/local/lib/free-llm", "/usr/local/lib"):
            if path not in sys.path:
                sys.path.append(path)
        try:
            import room_keys                                      # noqa: PLC0415
        except Exception:                                         # noqa: BLE001 - the bridge container has none
            return None
        call = room_keys.call
    end = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)
    start = end - datetime.timedelta(days=days + 1)
    rows, page = [], 1
    while page <= 10:
        query = ("/spend/logs/v2?start_date=%s&end_date=%s&page=%d&page_size=1000&key_alias=%s"
                 % (urllib.parse.quote(start.strftime("%Y-%m-%d %H:%M:%S")),
                    urllib.parse.quote(end.strftime("%Y-%m-%d %H:%M:%S")), page, urllib.parse.quote(alias)))
        try:
            got = call(query, timeout=60)
        except Exception:                                         # noqa: BLE001
            return rows or None
        for row in got.get("data") or []:
            meta = row.get("metadata") or {}
            rows.append({"served": row.get("model") or "", "t": row.get("startTime"),
                         "ok": str(meta.get("status") or "").lower() != "failure",
                         "lane": _ladder.base_lane(row.get("model_group")) if row.get("model_group") else ""})   # the lane the call was made on (`-fbN` links folded)
        if page >= int(got.get("total_pages") or 1):
            break
        page += 1
    return rows


def room_served_rows(cid, row, days=3, call=None):
    """What the panel's `/api/room-served` answers for room `cid`: its spend rows, trimmed to `served`, `t` and `ok`; None when the
    key alias is unknown here or the gateway does not answer."""
    rows = fetch_spend_rows(room_alias(cid, row), days=days, call=call)
    return None if rows is None else [{"served": r["served"], "t": r["t"], "ok": r["ok"], "lane": r.get("lane") or ""} for r in rows]


CID_OK = re.compile(r"^[0-9a-f-]{8,40}$")


def room_served_answer(cid, days, snap_dir=None, call=None):
    """`(payload, status)` for the panel route: `{"rows": [...]}` for a room with a record; 400 for a bad id, 404 for an unknown room,
    502 when the gateway did not answer. Read-only; the alias is derived from the record, never taken from the caller."""
    cid = str(cid or "")
    if not CID_OK.match(cid):
        return {"rows": None, "error": "bad room id"}, 400
    try:
        days = max(1, min(int(days), 30))
    except (TypeError, ValueError):
        days = 3
    row = _records.peek_goal(cid, snap_dir)
    if not row:
        return {"rows": None, "error": "no such room"}, 404
    rows = room_served_rows(cid, row, days=days, call=call)
    return ({"rows": rows}, 200) if rows is not None else ({"rows": None, "error": "the gateway gave no rows"}, 502)


def fetch_spend_rows_via_panel(cid, days=3, get=None):
    """The room's spend rows from the panel (`/api/room-served`), for a process that cannot read the spend log itself: the
    bridge container holds no management key (its own key is refused `/spend/logs`), so every review pick made there fell back to the
    lane head. None with no panel, no answer or a refusal. `get(url, headers)` replaces the HTTP read in tests."""
    base = str(_config.PANEL_BASE_URL or "").rstrip("/")
    if not base or not cid:
        return None
    try:
        token = io.open(_config.PANEL_TOKEN_FILE, encoding="utf-8").read().strip()
    except OSError:
        token = ""
    url = "%s/api/room-served?%s" % (base, urllib.parse.urlencode({"cid": cid, "days": int(days)}))
    headers = {"X-Panel-Token": token} if token else {}
    try:
        if get is None:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=45) as resp:
                body = json.load(resp)
        else:
            body = get(url, headers)
    except Exception as e:                                        # noqa: BLE001
        _common.log("review pick:", "the panel gave no spend rows: %s" % str(e)[:80])
        return None
    rows = body.get("rows") if isinstance(body, dict) else None
    return rows if isinstance(rows, list) else None


def spend_rows_for(cid, row, alias, days=3):
    """The room's spend rows: read directly where the management key is, else through the panel."""
    rows = fetch_spend_rows(alias, days=days) if alias else None
    return rows if rows is not None else fetch_spend_rows_via_panel(cid, days=days)


def room_alias(cid, row):
    """The key alias a room's calls carry (`room-<cid8>-<task>`), or "" when `room_keys` is not importable."""
    for path in ("/usr/local/lib/free-llm", "/usr/local/lib"):
        if path not in sys.path:
            sys.path.append(path)
    try:
        import room_keys                                          # noqa: PLC0415
        return room_keys.alias_for(cid, str((row or {}).get("task") or ""))
    except Exception:                                             # noqa: BLE001
        return ""


def author_served(cid, row, tiers, rows_fn=None, now=None):
    """Who served the turns the reviewer is about to judge: `{"model", "source", "shares", "calls"}`.

    The turns are the room's successful calls since the previous review round landed (all of them for a first round):
    a room switches models mid-run, so the whole-room dominant model labelled 20 of 27 rounds wrongly. `source` is
    "spend" (that window), "spend, whole room" (the window had no call, so the head stands on earlier turns), "lane head"
    (the spend log is not readable here: the head of the lane the room stands on) or "unknown". `shares` is
    {served model: share of the window's calls}; `whole_shares` the same over the whole room, which is what the author's rating bar is
    read from (`pick_for_task`: a model that did a real share of the room's work, not only of the last stretch). Only calls on the room's
    work lanes count (`work_rows`: the condenser's and the other one-shot lanes' calls are not the author's). `rows_fn(alias)` replaces the spend read in tests."""
    now = now if now is not None else datetime.datetime.now(datetime.timezone.utc).timestamp()
    since = last_round_at(row)
    try:
        alias = room_alias(cid, row)
        days = 3 if since is None else max(3, int((now - since) // 86400) + 2)
        rows = work_rows(rows_fn(alias) if rows_fn else spend_rows_for(cid, row, alias, days))
        windowed = served_counts(rows, since=since, until=now) if since is not None else served_counts(rows)
        whole = shares_of(served_counts(rows))
        for counts, source in ((windowed, "spend"), (served_counts(rows), "spend, whole room")):
            model, _share = dominant_model(counts)
            if model:
                return {"model": model, "source": source, "shares": shares_of(counts), "whole_shares": whole, "calls": sum(counts.values())}
    except Exception as e:                                        # noqa: BLE001
        _common.log("review pick:", "spend could not be read: %s" % str(e)[:80])
    try:
        lane = _ladder.base_lane(_room.conversation_model(cid))
    except Exception:                                             # noqa: BLE001
        lane = ""
    head = lane_head(tiers, lane) if lane else ""
    return {"model": head, "source": "lane head" if head else "unknown", "shares": {head: 1.0} if head else {},
            "whole_shares": {head: 1.0} if head else {}, "calls": 0}


def author_model(cid, row, tiers, rows_fn=None):
    """(model, source) of `author_served`: the model that served most of the reviewed turns, and where that was read."""
    served = author_served(cid, row, tiers, rows_fn)
    return served["model"], served["source"]


AUTHOR_SHARE_MIN = 0.25     # a model that served at least this share of the reviewed turns counts as an author too


def reviewer_served(rcid, rrow, rows_fn=None):
    """`{served model: share}` of the calls that answered reviewer room `rcid` since it was started (its own key's spend, as `author_served` reads the
    author's), most-called first; None when the spend log cannot be read here or holds no call of it yet."""
    try:
        alias = room_alias(rcid, rrow)
        rows = work_rows(rows_fn(alias) if rows_fn else spend_rows_for(rcid, rrow, alias, 3))
        started = float((rrow or {}).get("review_started") or 0) or None
        return shares_of(served_counts(rows, since=started)) or None
    except Exception as e:                                        # noqa: BLE001
        _common.log("review strength:", "%s: the reviewer's spend could not be read: %s" % (str(rcid)[:8], str(e)[:80]))
        return None


def judged_pick(rcid, pick, index=None, rows_fn=None):
    """`pick` as `common.reviewstrength` should judge it: by the model(s) that actually answered the reviewer room, not the lane head it was sent to - a lane
    that fell to a weak `-fbN` link is judged by that link. Every model with a real share (AUTHOR_SHARE_MIN) of the reviewer's calls counts and the WEAKEST
    decides (an unrated one makes the rating unknown). With no call known, or a pick that carries no `overall` (chosen before this existed) or none at
    all, the pick stands. The answer says where it was read (`reviewer_source`: "spend") and what the lane head was and how it is rated (`picked_model`,
    `picked_overall`: a weak round whose asked head would have cleared the bar is asked again, `reviewstrength.answered_under_ask`), and whether the model that
    answered is another than the one asked (`answered_other`, by `canonical`)."""
    if not isinstance(pick, dict) or "overall" not in pick or not rcid:
        return pick
    index = index if index is not None else load_ratings()
    shares = reviewer_served(rcid, _records.recall_goal(rcid) or {}, rows_fn)
    if not shares:
        return pick
    real = [m for m, share in shares.items() if share >= AUTHOR_SHARE_MIN] or [next(iter(shares))]
    rated = [(rating_of(m, index, ("overall",)), m) for m in real]
    unrated = [m for r, m in rated if r is None]
    overall, model = (None, unrated[0]) if unrated else min(rated)
    other = bool(pick.get("model")) and canonical(model, index) != canonical(pick["model"], index)
    # `answered_other`: whether another model answered than the one asked, read through the one identity (`canonical`), never by comparing names downstream
    out = dict(pick, model=model, overall=overall, reviewer_source="spend", reviewer_shares=shares, picked_model=pick.get("model"), picked_overall=pick.get("overall"),
               answered_other=other)
    if other:
        # another model answered than the one picked (a lane that fell to a link): whether it is the author's own is read again, not carried over
        out["same_model"] = bool(pick.get("author_model")) and canonical(model, index) == canonical(pick["author_model"], index)
    return out


def pick_for_task(cid, row, tiers=None, index=None, rows_fn=None, pool=None, guard=None, allow_same=None, min_rating=None):
    """The reviewer choice for task `cid`, with the author's model and where it was read from (`author_source`),
    and every model that served a real share of the reviewed turns (`author_shares`). The review lane's floor is the one the planner published (`guard`: the loaded
    guard.json, None: read it), the stand-in quantile only where none is (`review_floor`). `allow_same` / `min_rating` (None: the record decides, as for a second
    review) are the first review's own door to the author's model in a fresh room (`first_review_pick`)."""
    tiers = tiers if tiers is not None else _gateway.litellm_tiers()
    index = index if index is not None else load_ratings()
    served = author_served(cid, row, tiers, rows_fn)
    model, source = served["model"], served["source"]
    also = [m for m, share in served["shares"].items() if m != model and share >= AUTHOR_SHARE_MIN]
    used = (row or {}).get("review_models") or ()
    # `last` is the lane of the last LANDED round: `review_models` also carries a lane the watchdog retired as stuck,
    # which must not be kept for the retry. A retry after a stuck reviewer sets `review_rotate` (`lifecycle`).
    history = [h for h in ((row or {}).get("review_rounds_history") or []) if isinstance(h, dict)]
    # what `common.reviewstrength` weighs the approval by: the review lane's floor, and the author's bar - the best `overall` of the model that served the
    # reviewed turns and of every model that did a real share (AUTHOR_SHARE_MIN) of the work over the WHOLE room, not only since the last round
    # (None: unknown, that clause is not applied)
    guard = guard if guard is not None else load_guard()
    floor, floor_source = review_floor(tiers, index, published=published_floor("review", guard))
    tolerance = author_tolerance("review", guard)
    whole = served.get("whole_shares") or served["shares"]
    bar_models = [model] + [m for m, share in whole.items() if m != model and share >= AUTHOR_SHARE_MIN]
    pick = choose_reviewer_lane(model, tiers, index, used=used, pool=pool,
                                last=str(history[-1].get("model") or "") if history else "",
                                rotate=bool((row or {}).get("review_rotate")),
                                # a model that gave no verdict, and one a reviewer room of this head was sent to and that did not answer it (`reviewstrength.unanswered_models`)
                                exclude=list((row or {}).get("review_void_models") or ()) + _strength.unanswered_models(row) + _findings.patch_authors(row),
                                also_authors=also,
                                min_rating=min_rating if min_rating is not None else (row or {}).get("review_min_rating"), floor=floor, bar_models=bar_models,
                                tolerance=tolerance,
                                # a second review's last resort (`start.second_review` sets both while it asks), or the first review's deliberate one (`first_review_pick`)
                                allow_same=bool(allow_same) if allow_same is not None else bool(
                                    (row or {}).get("review_second_same") and (row or {}).get("review_min_rating") is not None
                                    and (row or {}).get("review_second") in ("pending", "asked")))
    pick["author_source"] = source
    pick["author_shares"] = served["shares"]
    pick["author_calls"] = served["calls"]
    # every model that wrote the work this round reads (the reviewed turns' and the whole room's real shares): what the reviewer room's chain leaves out (`reader_ask`)
    pick["reader_exclude"] = sorted(set(m for m in [model] + also + bar_models if m))
    pick["overall"] = rating_of(pick.get("model"), index, ("overall",)) if pick.get("model") else None
    pick["floor"], pick["floor_source"] = floor, floor_source
    return pick


def first_review_pick(cid, row, pool=None, **kw):
    """The reviewer choice for a task's FIRST review (a weaker reader that decides nothing is not started): `pick_for_task` as it stands when a non-author model
    reaches the bar (`reviewstrength.needed_rating`); when none does, the author's own model as the reader of a fresh reviewer room - the second review's own last
    resort, `second_review` - marked `fresh_same` on the pick, which `reviewstrength.note_strength` reads as the deliberate choice (strong, `SAME_FRESH`); a lane
    that merely fell to the author's model stays weak (`SAME_FIRST`). When the author's own model cannot serve either, the pick as it stands (today's path: the
    weak round, then `second_review` and the owner's card). A second review (`review_min_rating` on the record) is not touched."""
    pick = pick_for_task(cid, row, pool=pool, **kw)
    if (row or {}).get("review_min_rating") is not None or not pick.get("model"):
        return pick
    got = _strength.assess(pick)
    if got["strength"] == _strength.STRONG and not pick.get("same_model"):
        return pick
    own = pick_for_task(cid, row, pool=pool, allow_same=True, min_rating=_strength.needed_rating(got), **kw)
    if own.get("model") and own.get("same_model") and _strength.assess(own)["strength"] == _strength.STRONG:
        return dict(own, fresh_same=True)
    return pick


READER_EXCLUDE_MAX = 16     # the gateway reads at most this many (core `reader_bar.MAX_EXCLUDED`)


def reader_ask(pick, same_ok=False):
    """What a reviewer room asks the gateway for (core `reader_bar`, the request's `reader`): `{"exclude": the models that wrote the work, "min": the
    bar}` - so the lane's chain is walked only over readers the strength rule (`common.reviewstrength`) calls strong, and a link of the author's model
    or one under the bar never answers in the picked head's place (217 of 587 rounds were weak that way, docs/research/2026-11-03). `same_ok` (a second
    review's last resort, `review_second_same`) and a first review started on the author's own model in a fresh room (`fresh_same`) leave nothing out:
    there the author's model IS the reader. None when there is nothing to ask (no author known and no bar). The gateway fails open: a chain with no reader
    stands as it is. Pure."""
    pick = pick if isinstance(pick, dict) else {}
    authors = pick.get("reader_exclude") or [pick.get("author_model")]
    exclude = [] if (same_ok or pick.get("fresh_same")) else [str(m) for m in authors if m][:READER_EXCLUDE_MAX]
    bar = pick.get("bar")
    bar = float(bar) if isinstance(bar, (int, float)) and not isinstance(bar, bool) and bar > 0 else None
    return {"exclude": exclude, "min": bar} if exclude or bar is not None else None


def readers_at_bar(tiers, index, need, exclude=(), only=""):
    """The models the gateway has a route for on a review-pool lane - the head or any `-fbN` link, so one that does not head a lane NOW - rated
    `overall` at or over `need`, best first (canonical keys; a paid route is no reader but `lead`'s, a model in `exclude` is out). `only`: only that lane's
    chain (its rows and its `-fbN` links) - the readers a reviewer room sent to it can reach. Pure: no I/O.
    A reader that is only away (its provider answered 429, a spent allowance with a return time) is still a route of its lane, and the lane's head comes back
    to it; a model no route of the gateway carries is not coming back."""
    barred = {canonical(m, index) for m in (exclude or ()) if m}
    found = {}
    pool = review_pool()
    for row in (tiers or []):
        model, lane = str(row.get("model") or ""), _ladder.base_lane(str(row.get("alias") or ""))
        if not model or lane not in pool or (row.get("costs") and lane != LEAD_LANE) or (only and lane != only):
            continue
        overall = rating_of(model, index, ("overall",))
        key = canonical(model, index)
        if overall is not None and overall >= float(need) and key not in barred:
            found[key] = overall
    return sorted(found, key=lambda k: -found[k])


def bar_reachable(need, exclude=()):
    """Whether a reader at or over `need` may still come: a route of the gateway on a review-pool lane carries one (`readers_at_bar`). True too when the
    gateway or the ratings did not answer: not knowing is not a verdict about the lanes, and the second review is asked again."""
    try:
        tiers = _gateway.litellm_tiers()
        return not tiers or bool(readers_at_bar(tiers, load_ratings(), need, exclude))
    except Exception:                                           # noqa: BLE001
        return True


__all__ = ["REVIEW_POOL", "AGENT_POOL", "first_review_pick", "readers_at_bar", "reader_ask", "named_keys", "bar_reachable", "LEAD_LANE", "SAME_MODEL", "INDEPENDENT", "model_key", "load_ratings", "canonical", "rating_of", "review_floor", "published_floor", "author_tolerance", "load_guard", "guard_paths",
           "lane_head", "choose_reviewer_lane", "dominant_model", "served_counts", "shares_of", "spend_epoch", "last_round_at",
           "fetch_spend_rows", "fetch_spend_rows_via_panel", "room_served_answer", "room_served_rows", "spend_rows_for", "room_alias", "author_served", "author_model", "pick_for_task", "WORK_LANES", "work_rows", "reviewer_served", "judged_pick"]
