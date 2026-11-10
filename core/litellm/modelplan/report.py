"""`modelplan.report` - what a run says about what it learned: the answers it saw (`write_answer_seen`), the evidence note of a route, and the lines `--check`
prints about the catalogue and the policy disagreeing (`catalogue_notes`). Level 3: it may import levels 0-2.

The plan-membership document and its reasons (`why_none`, `plan_membership`) are not here: they read `absent_providers` (eligibility, level 4), so they move
with the write phase that writes them.
"""

import time

import gateway_store
import lane_policy
import provider_map

from modelplan import evidence as _evidence
from modelplan import limits as _limits
from modelplan import settings as _settings
from modelplan import state as _state


def catalogue_notes(missing, enabled, paid_providers, free_providers, models, pol):
    """The lines `--check` prints about what the catalogue and the policy disagree on: an enabled account with no catalogue rows (a
    per-use account with paid use off has none BY DESIGN - its listing holds priced models only - and says so instead of sending the reader
    to `model-catalog`), an owner's free list that names an account the registry calls metered (the entry is ignored), and a deny rule
    that holds one model at several providers."""
    lines = []
    unlisted = [b for b in missing if lane_policy.is_metered(b) and b not in paid_providers]
    if unlisted:
        lines.append("  [!] %s: the registry says it bills per use and paid use is off for it - its listing holds priced models only, so "
                     "none of it is in the catalogue (`paid: {%s: true}` enrols them; the catalogue is not at fault)"
                     % (", ".join(unlisted), unlisted[0]))
    gap = [b for b in missing if b not in unlisted]
    if gap:
        lines.append("  [!!] not in the catalogue: %s — re-run `model-catalog` without --provider" % ", ".join(gap))
    for basket in sorted(set(free_providers) & set(enabled)):
        if (provider_map.entry_of(basket) or {}).get("free") is False:
            lines.append("  [!] %s is in `free_providers` but the registry says it bills per use: the list entry is ignored (a metered "
                         "account is never free by the owner's list) - take it out of `free_providers`, or correct the registry entry "
                         "if the account is a free one" % basket)
    for pattern, spread in _limits.unscoped_deny_spread(models, pol):
        lines.append("  [!] deny `%s` has no `providers:` and holds every copy alike (%s) - if it was written for one provider, scope it"
                     % (pattern, ", ".join(spread)))
    return lines


def evidence_note(item, name):
    """`  [merged rooms: 2]` for a route that served merged rooms on this lane in the window, else ''."""
    merged = sum(int(n or 0) for n in ((_state.EVIDENCE.get(name) or {}).get(k) for k in _limits.store_keys(item)))
    return "  [merged rooms on %s: %d]" % (name, merged) if merged else ""


def write_answer_seen(models, pol, now=None):
    """Record, by a --write only, every route seen answering now; entries older than twice the horizon are dropped. Never fatal."""
    now = time.time() if now is None else now
    path = _settings.answer_seen_path()
    routes = {r: t for r, t in (gateway_store.read_json(path, {}).get("routes") or {}).items()
              if isinstance(t, (int, float)) and now - t <= 2 * _evidence.head_evidence_hours(pol) * 3600.0}
    for item in models:
        if _evidence.answered_now(item, pol, now):
            routes[provider_map.route_prefix(item.get("provider")) + str(item.get("id") or "")] = int(now)
    try:
        gateway_store.write_json(path, {"version": 1, "written": int(now), "routes": routes})
        print("Wrote %s (%d route(s) seen answering)" % (path, len(routes)))
    except Exception as error:                                    # noqa: BLE001
        print("  [!] %s was not written: %s" % (path, str(error)[:120]))

__all__ = ['catalogue_notes', 'evidence_note', 'write_answer_seen']
