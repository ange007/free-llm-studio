"""`modelplan.favour` - the owner's favours placed at the head of their lanes (`favours`: the store and its rules). `place` is the pass after the auditions:
every live favour that names the lane puts its deployment first - in the owner's order (`rank`, then the time it was set) and ahead of every rated model -
when the deployment passes the lane's hard checks: the key, the deny list, the tool calls the lane needs, the context window the lane's requests need, the
request cap and a free price class. The rating floor is the one check the owner's word overrides (`eligibility.eligible`, the `_favour` flag it reads on this
module's own copy of the row). A deployment that fails a check is not placed and the plan says which and why; an ended favour is not read.

The row that is placed carries `_favour` (`writer.as_entry` writes it as `model_info.favour`: who, until when, why), and `ordering._read_live_lanes` does not
count it as a previous member, so no hold or tenure keeps a favoured head once the favour has ended. Level 7: it may import levels 0-6.
"""

import favours as _favours
import provider_map

from modelplan import eligibility as _eligibility
from modelplan import limits as _limits
from modelplan import quota as _quota
from modelplan import scoring as _scoring


def _stamp(favour):
    return {"name": favour["name"], "until": int(favour["until"]), "why": favour["why"], "by": favour["by"], "rank": favour["rank"]}


def _free_class(row, pol):
    """True when the row, written as the planner writes it, is of price class free (`quota.price_class_of`: the identity layer's answer)."""
    provider = row.get("provider")
    params = {"model": provider_map.route_prefix(provider) + str(row.get("id") or ""), "api_base": provider_map.base_of(provider) or ""}
    return _quota.price_class_of(row, params, pol) == "free"


def _check(favour, name, tier, pool, models, pol, reg):
    """`(row, "")` - the favoured deployment as a copy that carries the flag, for the first row of the pool that passes the lane's hard checks - or
    `(None, why)`."""
    rows = [m for m in pool if _favours.matches(favour["name"], m, reg)]
    if not rows:
        if any(_favours.matches(favour["name"], m, reg) for m in models):
            return None, "the lane takes no deployment of a paid account (its role says `paid: no`) and this deployment's account is one"
        return None, "no deployment of that name is in this lane's pool (its provider is not enabled, or it is kept out of the ordinary lanes)"
    why, paid = [], {p for p, ok in (pol.get("paid") or {}).items() if ok}
    for m in rows:
        row = dict(m, _favour=_stamp(favour))
        if not row.get("free"):
            why.append("it is not of a free price class")
        elif row.get("provider") in paid and _scoring.role(name, pol)["paid"] == "tail" and not _free_class(row, pol):
            # The lane lets a paid account's deployment stand only behind the free ones (`writer.paid_to_the_tail` would move a favoured head back after the
            # plan was said). A deployment of price class free is free whatever account serves it (`limits.chain_rank`); one that is not is not placed.
            why.append("the lane lets a deployment of a paid account stand only behind the free ones (its role says `paid: tail`) and this deployment is not of price class free")
        elif _eligibility.eligible(row, tier, pol, name):
            return row, ""
        else:
            why.append(row.get("denied_reason") or _eligibility.why_not_in_lane(row, tier, pol, name) or "it fails a hard check of the lane")
    return None, "; ".join(dict.fromkeys(why))


def place(name, tier, models, picked, pol, now=None):
    """`picked` with the lane's live favours first, each in its place (`rank`, then the time it was set), the other links behind in the order they had. A
    lane no favour names, or the lane the planner left empty, comes back as it is."""
    live = [row for row in _favours.live(now) if _favours.covers(row, name)]
    if not live or not picked:
        return picked
    pool, reg = _eligibility.lane_pool(name, models, pol), provider_map.load().registry
    front, taken = [], set()
    for favour in live:
        row, why = _check(favour, name, tier, pool, models, pol, reg)
        if row is None:
            print("   %s: favour NOT placed - %s (until %s, %s): %s" % (name, favour["name"], _favours.until_text(favour["until"]), favour["by"], why))
            continue
        key = _limits.deployment_id(row)
        if key not in taken:
            taken.add(key)
            front.append(row)
            print("   %s: favour - %s (%s) leads, until %s, %s: %s" % (name, str(row.get("id"))[:40], row.get("provider"), _favours.until_text(favour["until"]),
                                                                       favour["by"], favour["why"]))
    if not front:
        return picked
    out = front + [m for m in picked if _limits.deployment_id(m) not in taken]
    return out


__all__ = ['place']
