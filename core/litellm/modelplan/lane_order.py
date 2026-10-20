"""`modelplan.lane_order` - the order of an agent lane's chain by rating class and band, and who of the head group leads it (`quality_order`), with what the
outcome class (`outcome_rank`) changes or would change there (`outcome_notes`: the shadow report). Level 7: it may import levels 0-6 and no module of its own level.
"""

import provider_map

from modelplan import evidence as _evidence
from modelplan import lane_rules as _lane_rules
from modelplan import ordering as _ordering
from modelplan import outcome_rank as _outcome_rank
from modelplan import scoring as _scoring
from modelplan import settings as _settings
from modelplan import state as _state


def _quality_chain(name, movable, tier, pol, use_outcomes=None):
    """`movable` in quality order: by class, banded by rating (rows of equal rating by the outcome class, then the cache class), and the best
    contender at the front. Returns `(chain, contenders, banded_first)`: `contenders` is the head group (`head_order`), empty when none may
    lead; `banded_first` is the route the banding put first, before the contender took the front."""
    def tie(m):
        return (_outcome_rank.outcome_tie(m, name, use_outcomes), -_evidence.cache_held_class(m))
    ordered = []
    for cls in (0, 1, 2):
        group = [m for m in movable if _scoring.quality_class(m, name, tier) == cls]
        ordered.extend(_ordering.banded(group, lambda m: _scoring.published_rating(m, name, tier), tie))
    contenders = _ordering.head_order(name, ordered, pol, use_outcomes)
    first = ordered[0] if ordered else None
    if contenders and contenders[0] is not first:
        ordered = [contenders[0]] + [m for m in ordered if m is not contenders[0]]
    return ordered, contenders, first


def _rated_text(item, name, tier):
    value = _scoring.published_rating(item, name, tier)
    return "%.1f" % value if value is not None else "unrated"


def outcome_notes(name, tier, movable, pol, main, contenders):
    """What the outcome class changes (policy `shadow`: would change) at the head of `name`, as sentences for the report: the head it puts in
    front of the planner's and why (equal rating, or the head is clearly worse by its rooms), and the routes inside the rating band that have a better class but a lower rating (they stay behind: the
    rating stands). `main` is the chain built the way the policy says, `contenders` its head group."""
    mode = _state.OUTCOME_RANK.get("mode")
    notes = []
    if mode not in ("shadow", "apply") or not main:
        return notes
    other = _quality_chain(name, movable, tier, pol, use_outcomes=(mode != "apply"))[0]     # the other way round: the class on in shadow, off in apply
    if other and other[0] is not main[0]:
        shown, behind = (other[0], main[0]) if mode == "shadow" else (main[0], other[0])
        why = "it is clearly worse by its rooms, inside the rating band" if _outcome_rank.outcome_demote(behind, name, True) else "equal rating"
        notes.append("%s %s ahead of %s (rated %s and %s; %s): %s | %s" % (
            str(shown.get("id"))[:40], "would lead" if mode == "shadow" else "leads", str(behind.get("id"))[:40],
            _rated_text(shown, name, tier), _rated_text(behind, name, tier), why,
            _outcome_rank.outcome_words(shown, name), _outcome_rank.outcome_words(behind, name)))
    head = main[0]
    better = [] if _outcome_rank.outcome_demote(head, name, True) else [r for r in contenders if r is not head and _outcome_rank.outcome_class(r, name) > _outcome_rank.outcome_class(head, name)
              and (_scoring.published_rating(r, name, tier) or 0.0) < (_scoring.published_rating(head, name, tier) or 0.0)]
    if better:
        notes.append("%d route(s) inside the %g-point rating band have a better outcome class than the head and a lower rating (%s): the rating stands" % (
            len(better), _settings.TIE_WINDOW, ", ".join(str(r.get("id"))[:30] for r in better[:3])))
    return notes


def quality_order(name, picked, pol):
    """Order a room lane's chain by rating class and band, and give the head to the best contender.
    The local floor and the links behind it (`big_unusable`) stay where `chain_for` put them. The outcome class (`outcome_rank`) only orders
    routes of equal rating; with the policy at `shadow` it changes nothing and `OUTCOME_MOVES` says what it would."""
    if not _scoring.is_loop(name, pol) or len(picked) < 2 or pol is None:
        return picked
    tier = _lane_rules.lane_tier(name, pol)
    cut = next((i for i, m in enumerate(picked) if provider_map.is_local(m.get("provider"))), len(picked))
    movable = [m for m in picked[:cut] if not _evidence.big_unusable(m)]
    rest = [m for m in picked if not any(m is x for x in movable)]
    ordered, contenders, first = _quality_chain(name, movable, tier, pol)
    if contenders and contenders[0] is not first:
        print("   %s: %s leads (%s) - %s was ahead of it (%s)" % (
            name, str(contenders[0].get("id"))[:40], _rated_text(contenders[0], name, tier), str(first.get("id"))[:40], _rated_text(first, name, tier)))
    _state.OUTCOME_MOVES.pop(name, None)
    notes = outcome_notes(name, tier, movable, pol, ordered, contenders)
    if notes:
        _state.OUTCOME_MOVES[name] = notes
    return ordered + rest



__all__ = ['outcome_notes', 'quality_order']
