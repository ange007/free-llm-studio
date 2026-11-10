"""`rigcore.panel.provider_state` - what a provider card says about itself: one state chip, one reason, and
whether the owner has a step to take (rig-panel-2026-10-04-a-provider-says-its-real-state-and-the-next-step).

Pure rules, no I/O and no `_legacy_panel`: `dash_providers` builds the row, `provider_view(row)` answers
the four fields the page draws, and every page that shows a provider (`/providers`, `/dash`) reads the same
answer. One source of truth for the rule, which is why the page carries no copy of it.

The chip is one of the panel's shared state words (docs/research/panel-redesign-2026-10-04/shared/
states.css): `working`, `waiting`, `needs` (an owner step is open), `gaveup` (does not work), `queued`
(not added). The reason is a code plus the numbers to put in it, never a sentence: the page owns the
wording in both languages.

The gateway's own `state` (providers-state.json) says what the lane is. It cannot say that a lane which
answered 16 calls and failed 16 is not "working": that is a statement about calls, and `failed / calls`
is read here, against a threshold the policy may set (`panel.provider_fail_share`,
`panel.provider_fail_min_calls`; the defaults below hold when the policy says nothing).
"""

import re
import time

FAIL_SHARE = 0.25         # a quarter of today's calls failed: amber
FAIL_SHARE_ALL = 0.9       # nine in ten: the provider does not work, whatever the lane says
FAIL_MIN_CALLS = 8         # fewer calls than this say nothing about a rate
FLAT_BILLING = ("flat", "prepaid")      # a subscription: the models are paid for in advance, whatever price each one states
# Plan exclusions a spent allowance or a failure can explain; any other code (no model fit to route, no key, not enabled...) is a fact the
# reset does not change, and outranks a guess made from the provider's quota text.
QUOTA_EXPLAINED = ("quota_spent", "quota_paced", "paused", "failing")
KEY_REFUSED = re.compile(r"(?i)\b40[13]\b|unauthori[sz]ed|forbidden|invalid.{0,20}key|bad token")   # the owner's step, spent or not
# words that name a PERIOD allowance (a month, a day, a trial key) in a refusal, as against a bare rate limit that clears in a minute and
# against a payment refusal (a 402, credit, balance), which a person has to top up
ALLOWANCE_TEXT = re.compile(r"(?i)month|daily|per day|a day\b|trial key")
MONTHLY_TEXT = re.compile(r"(?i)month")
DAILY_TEXT = re.compile(r"(?i)daily|per day|a day\b")
PLAN_REFUSED = re.compile(r"(?i)\b40[13]\b.*\bplan\b")      # "HTTP 403 - not available on this plan": a refusal, not a glitch

# Lower sorts first: what is broken, then what wants the owner, then the quiet ones.
CHIP_RANK = {"gaveup": 0, "needs": 1, "waiting": 2, "working": 3, "queued": 4}


def thresholds(policy):
    """`(share, min_calls)` from the policy's optional `panel:` block, else the defaults. A value that is
    not a sensible number is ignored rather than trusted: a policy typo must not hide a failing provider."""
    block = (policy or {}).get("panel") if isinstance(policy, dict) else None
    block = block if isinstance(block, dict) else {}
    share, minimum = FAIL_SHARE, FAIL_MIN_CALLS
    try:
        value = float(block.get("provider_fail_share"))
        if 0 < value <= 1:
            share = value
    except (TypeError, ValueError):
        pass
    try:
        value = int(block.get("provider_fail_min_calls"))
        if value >= 1:
            minimum = value
    except (TypeError, ValueError):
        pass
    return share, minimum


def flat_billing(item, quota=None):
    """Is this provider a flat/prepaid subscription? The registry's adapter says so (`adapter.quota.billing`), and so does the gateway's
    own quota reading; either is enough. For such a provider the paid switch IS the subscription's on/off, and its models are prepaid
    (not free) whatever per-token price the catalogue states: measured 2026-10-05, 36 models listed `free: true` on a subscription whose
    switch, turned off, removed all 36 from the plan."""
    registry = (((item or {}).get("adapter") or {}).get("quota") or {}).get("billing")
    return registry in FLAT_BILLING or (quota or {}).get("billing") in FLAT_BILLING


REASON_FIELDS = ("why", "source", "note")      # where an adapter key states its reason, inside its own object


def adapter_chips(item):
    """The keys of the registry entry's `adapter` (the carried registry, core `provider_map`'s table of a provider's quirks) as the /providers chips:
    `[{"key", "why"}]` in registry order. `why` is the key's reason: its sibling `<key>_source` (or `<prefix>_source` of a `<prefix>_...` key:
    `session_source` for `session_header`), else its own object's `why`/`source`/`note`, else a short form of its value. A `*_source` entry is a
    reason, never a chip; an entry with no adapter has none. Display only: editing the
    adapter is the settings registry's job."""
    adapter = (item or {}).get("adapter") if isinstance((item or {}).get("adapter"), dict) else {}
    sources = {key[:-len("_source")]: value for key, value in adapter.items() if key.endswith("_source") and isinstance(value, str)}
    chips = []
    for key, value in adapter.items():
        if key.endswith("_source"):
            continue
        why = sources.get(key) or next((text for base, text in sources.items() if key.startswith(base + "_")), "")
        if not why and isinstance(value, dict):
            why = next((value[f] for f in REASON_FIELDS if isinstance(value.get(f), str) and value.get(f)), "")
        if not why:
            why = ", ".join(sorted(value)) if isinstance(value, dict) else (
                ", ".join(str(v) for v in value) if isinstance(value, list) else str(value))
        chips.append({"key": str(key), "why": str(why)[:400]})
    return chips


def fail_share(row):
    """The share of today's calls that failed, or None when there are no calls to take a share of."""
    calls = int(row.get("calls") or 0)
    if calls <= 0:
        return None
    return round(min(1.0, int(row.get("failed") or 0) / float(calls)), 3)


def _reason(chip, code, **vars_):
    return {"chip": chip, "reason": {"code": code, "vars": vars_}}


def quota_spent_until(row, now=None):
    """The epoch a spent allowance comes back (Copilot: the owner's reserve is all that is left, or today's
    share is used), else None. Read from the row's `quota`, which the gateway derived from the account's own
    token; a verdict whose time has passed is no verdict."""
    quota = row.get("quota") if isinstance(row.get("quota"), dict) else {}
    until = quota.get("spent_until")
    if quota.get("spent") and isinstance(until, (int, float)) and until > (time.time() if now is None else now):
        return int(until)
    return None


def quota_paced(row):
    """True when the gateway says the stop is only today's pace (`quota.spent_kind` "paced": the day's share of a longer window is
    used, the window has room), by the allowance reading or the row's own quota."""
    allowance = row.get("allowance_state") if isinstance(row.get("allowance_state"), dict) else {}
    quota = row.get("quota") if isinstance(row.get("quota"), dict) else {}
    return bool((allowance.get("spent") or {}).get("paced") or quota.get("spent_kind") == "paced")


def paced_figures(row):
    """`{window (its kind), unit, day_used, day_budget, used, limit, reset}` of the window the pace holds (its `hold_kind` is "pace"), the day's
    figures and the window's own, in the window's unit (a window given as a share used reads as `%` of 100); {} when none."""
    quota = row.get("quota") if isinstance(row.get("quota"), dict) else {}
    for window in quota.get("windows") or []:
        if not isinstance(window, dict) or window.get("hold_kind") != "pace":
            continue
        left, limit, used, unit = window.get("left"), window.get("limit"), window.get("used"), window.get("unit")
        if not isinstance(left, (int, float)) or not isinstance(limit, (int, float)) or not limit:
            percent = window.get("percent")
            used, limit, unit = (round(float(percent), 2) if isinstance(percent, (int, float)) else None), 100, "%"
        elif not isinstance(used, (int, float)):
            used = round(limit - left, 2)
        return {"window": window.get("kind"), "unit": unit, "day_used": window.get("day_used"), "day_budget": window.get("day_budget"),
                "used": used, "limit": limit, "reset": window.get("reset")}
    return {}


def allowance_reset(error, now=None, day_end=None):
    """When the allowance a refusal names should come back, as an epoch, ESTIMATED from the period the text names (a month: the first of
    the next UTC month; a day: the end of the provider's day, else the next UTC midnight); 0 when it names no period (unknown). Used only
    where the gateway holds no dated reading.

    `day_end` is the end of the provider's own day as the gateway published it (`allowances[].resets_at`, the gateway's `day_window` from the
    registry's `adapter.day_zone`): a provider whose allowance renews at another midnight than 00:00 UTC is not told it is back seven hours early."""
    now = time.time() if now is None else now
    stamp = time.gmtime(now)
    if MONTHLY_TEXT.search(error or ""):
        year, month = (stamp.tm_year + 1, 1) if stamp.tm_mon == 12 else (stamp.tm_year, stamp.tm_mon + 1)
        import calendar
        return int(calendar.timegm((year, month, 1, 0, 0, 0)))
    if DAILY_TEXT.search(error or ""):
        if isinstance(day_end, (int, float)) and not isinstance(day_end, bool) and day_end > now:
            return int(day_end)
        return int(now // 86400 + 1) * 86400
    return 0


MODELS_SHOWN = 4         # names per list on a card; the rest is a count
LIMITS_SHOWN = 24         # models whose learned limits a card lists: each one is the point of the line
LIMIT_AGE_D = 30          # a learned row nobody has confirmed for this long is not believed (the gateway's own rule, plan_limits.RECHECK)


def owned_rows(store, item, now=None):
    """The believed rows of `model-limits.json` that belong to this provider: the one whose registry `env` names the row's key
    variable (a keyless provider: whose `prefix` word the row was recorded under). A row nobody confirmed for LIMIT_AGE_D is not believed."""
    now = time.time() if now is None else now
    env = set(item.get("env") or [])
    word = str(item.get("prefix") or "").rstrip("/")
    for row in ((store or {}).get("models") or {}).values():
        if not isinstance(row, dict) or now - float(row.get("at") or 0) >= LIMIT_AGE_D * 86400:
            continue
        if row.get("key") in env if env else (row.get("key") == "-" and row.get("provider") == word):
            yield row


def learned_for(store, item, now=None):
    """`[{model, usable, day, minute}]` - what the gateway learned of this provider's models (`model-limits.json`, written by
    quota_gate from each 429's own figures and by plan probes): the per-day and per-minute REQUEST limits, and `usable` False when
    the plan does not give the model (rows: see `owned_rows`). `[]` when nothing is known."""
    out = []
    for row in owned_rows(store, item, now):
        requests = (row.get("limits") or {}).get("requests") or {}
        if row.get("usable") is not None or requests:
            out.append({"model": str(row.get("model")), "usable": row.get("usable"),
                        "day": requests.get("day"), "minute": requests.get("minute")})
    return sorted(out, key=lambda r: r["model"])


def plan_models(row):
    """What the account's plan gives, compact, for any card (`learned`: see `learned_for`):
    `{usable, unavailable, limits, <each>_more}` - names without the provider prefix, at most MODELS_SHOWN each (LIMITS_SHOWN limits) - or None when
    nothing is known. `unavailable` is the models the plan does not give at all (a learned per-day limit of 0, or a call it
    refused); `limits` the others with a learned figure, `{model, day, minute}`."""
    learned = [r for r in row.get("learned") or [] if isinstance(r, dict)]
    usable = [str(r["model"]) for r in learned if r.get("usable") is True]
    unavailable = [str(r["model"]) for r in learned if r.get("usable") is False]
    limits = [{k: r.get(k) for k in ("model", "day", "minute")} for r in learned
              if r.get("usable") is not False and (r.get("day") is not None or r.get("minute") is not None)]
    if not (usable or unavailable or limits):
        return None
    return {"usable": usable[:MODELS_SHOWN], "usable_more": max(0, len(usable) - MODELS_SHOWN),
            "unavailable": unavailable[:MODELS_SHOWN], "unavailable_more": max(0, len(unavailable) - MODELS_SHOWN),
            "limits": limits[:LIMITS_SHOWN], "limits_more": max(0, len(limits) - LIMITS_SHOWN)}


PLAN_STALE_H = 6          # plan-membership.json older than this is the plan of some earlier hour: say so


def lane_counts(plan):
    """`{lane_alias: links}` from one provider's entry of plan-membership.json (`links` is a count or the list of links)."""
    lanes = plan.get("lanes") if isinstance(plan, dict) else None
    out = {}
    for alias, links in (lanes.items() if isinstance(lanes, dict) else ()):
        count = len(links) if isinstance(links, (list, tuple)) else links
        if isinstance(count, (int, float)) and count > 0:
            out[str(alias)] = int(count)
    return out


def excluded_of(plan, lanes):
    """`{code, vars}` - why the plan left the provider out of every lane (its `why_none`) - or None when it is in a lane or the
    plan says nothing. Codes: paused, quota_spent, failing, not_enabled, no_key, scarce_not_member, no_eligible_model, refused_by_plan."""
    why = plan.get("why_none") if isinstance(plan, dict) else None
    if lanes or not isinstance(why, dict) or not why.get("code"):
        return None
    return {"code": str(why["code"]), "vars": why.get("vars") if isinstance(why.get("vars"), dict) else {}}


def plan_outdated(excluded, row):
    """True when what the present row says contradicts the reason the plan gave for leaving the provider out: the plan said `not_enabled` and the policy
    now lists it, or it said `no_key` and a key is there. The plan was written before the change and has not been recomputed since (2026-10-20: Vercel
    enabled at 23:20, a plan from before it said "not enabled" until the next replan). No clock is compared: the mirror's file times are the carry's, not
    the policy's, so the plan is held against the facts it names."""
    code = (excluded or {}).get("code")
    return (code == "not_enabled" and bool(row.get("enabled"))) or (code == "no_key" and bool(row.get("key_present")))


def quota_lines(row):
    """The provider's own quota reading as lines for the page to word: `plan` (name, per-day share), one `window` per reported
    window, `paid_until` when a window ends the paid period, and `spent` whenever the reading says the allowance is used up,
    plan file or not. `paid_until` needs `period_end: true` on a window; a reading that predates the flag falls back to the
    monthly window of a flat/prepaid billing, and anything else says nothing rather than guess."""
    quota = row.get("quota") if isinstance(row.get("quota"), dict) else None
    if not quota:
        return []
    windows = [w for w in quota.get("windows") or [] if isinstance(w, dict)]
    out = []
    if quota.get("plan") or quota.get("per_day") is not None:
        out.append({"type": "plan", "plan": quota.get("plan"), "per_day": quota.get("per_day"), "billing": quota.get("billing")})
    for w in windows:
        out.append({"type": "window", **{k: w.get(k) for k in ("kind", "unit", "percent", "left", "limit", "reset", "status", "used",
                                                                  "day_used", "day_budget")},
                    "free_only": bool(w.get("free_only")), "estimated": bool(w.get("estimated")),
                    "source": w.get("source"), "source_why": w.get("source_why"), "unpriced_calls": w.get("unpriced_calls")})
        if w.get("kind") == "credits" and w.get("day_used") is not None:      # a per-call credit allowance: today's use and its refill
            out.append({"type": "credits", "unit": w.get("unit"), "used": w.get("day_used"), "budget": w.get("day_budget"),
                        "reset": w.get("reset")})
    end = [w for w in windows if w.get("period_end") is True]
    if not end and not any("period_end" in w for w in windows) and quota.get("billing") in ("flat", "prepaid"):
        end = [w for w in windows if w.get("kind") == "monthly"]
    if end and isinstance(end[0].get("reset"), (int, float)):
        out.append({"type": "paid_until", "reset": end[0]["reset"]})
    if quota.get("spent"):
        until = quota.get("spent_until")
        out.append({"type": "spent", "until": until if isinstance(until, (int, float)) else None,
                    "why": str(quota.get("spent_why") or ""), **({"paced": True} if quota.get("spent_kind") == "paced" else {})})
    return out


def _empty_catalogue_reason(row):
    """Why a provider with a key (or a login) and no model in the catalogue reads as it does. Only a step that
    would change something is `needs`: Save runs register, enable and discovery, so it adds models only for a
    provider that is switched on (or would be by it) AND can be listed AND whose discovery has not already come back empty
    (`discovery_tried`: an earlier apply ran it, and the catalogue still holds nothing - running it again lists nothing again)."""
    if not row.get("enabled"):
        # Off, with a key. A paid provider, or a flat-rate subscription whose owner switch is off, is off on purpose;
        # a free one (or a paid one the owner switched on) only needs enabling.
        free = row.get("free_provider") if "free_provider" in row else row.get("free")
        if (row.get("flat_rate") or not free) and not row.get("paid_on"):
            return _reason("queued", "off_by_choice", kind="flat_rate" if row.get("flat_rate") else "paid")
        return _reason("queued", "disabled")
    if not row.get("listable"):
        return _reason("waiting", "not_supported")
    if row.get("discovery_tried"):
        return _reason("waiting", "discovery_empty")
    return _reason("needs", "press_save")


def provider_view(row, policy=None, now=None):
    """`{chip, reason: {code, vars}, needs_you, fail_share, models, rank, added, lanes, lanes_known, lanes_stale, excluded,
    quota_lines}` for one `/providers` row (`models`: see `plan_models`). The last six are data for the page to word:
    `lanes` `{lane: links}` and `excluded` `{code, vars}` come from the row's `plan` (its entry of plan-membership.json,
    with `plan_written`; None when the file is missing), `quota_lines` from the row's `quota` (see `quota_lines`).

    The first rule that matches wins:
      1. no key, no models, no planned lane          -> queued, not_added (a gateway `not_added` with a key or lanes is waiting:
                                                       "key and models present, not added" cannot be said)
      1b. the gateway says `key_invalid` (the provider refuses the key) -> gaveup, key_invalid (its words), BEFORE every rule below
      2. its allowance is spent until a known reset  -> waiting, quota_spent (until, time) - BEFORE every rule below: a provider
                                                       whose calls fail because its allowance is spent is neither failing nor
                                                       degraded, it comes back by itself and nothing the owner does changes that
      3. the gateway says failing                   -> gaveup, with its last error (`plan_refused` when the account's plan is what
                                                       refuses: said plainly); but a failure with no call behind it (the
                                                       gateway's probe wrote it, and `providers-state.json` carries no time
                                                       per provider) is `probe_only`, waiting - unless a refused key says
                                                       otherwise; and a plan exclusion no allowance explains
                                                       (`plan_excluded`) outranks a quota guess made from the error text -
                                                       but only with a MEASURED failure behind it (a share of its calls past the
                                                       threshold, or the account's own refusal): with none the provider is left out of
                                                       every lane and nothing is broken, `unused`, a neutral queued chip. A plan whose
                                                       reason the row now contradicts (`not_enabled` for a provider the policy lists,
                                                       `no_key` with a key) is an older plan's: `excluded.stale`, and no rule leans on it
      4. waiting: a sign-in code is open            -> needs  (authorise it)
      5. waiting: a key/login is there and no model is in the catalogue:
           off, paid or flat-rate, owner switch off -> queued, off_by_choice (the reason; the page words the chip
                                                       "added, switched off", not "not added")
           off otherwise (free, or the owner's paid
           switch is on)                            -> queued, disabled (switch it on)
           on, but the rig cannot list its models   -> waiting, not_supported
           on, listable, discovery already empty     -> waiting, discovery_empty (Save cannot add what is not listed)
           on and listable                          -> needs (press save: Save really adds models)
         `enabled` / `enabled_why` (listed | paid_switch | lead_or_last_chance | planned | None): on by the policy list OR because the
         plan really gave it lanes
      6. waiting: models are added but nothing has routed             -> waiting
      7. waiting: no key seen yet                   -> waiting
      8. working and nine in ten calls failed       -> gaveup
      9. working and the failed share passes the threshold            -> needs (amber)
     10. working                                    -> working
    """
    state = row.get("state") or ("working" if row.get("seen") else "not_added")
    plan = row.get("plan") if isinstance(row.get("plan"), dict) else None
    lanes = lane_counts(plan)
    excluded = excluded_of(plan, lanes)
    outdated = plan_outdated(excluded, row)
    if outdated:            # the plan's reason is an older plan's: the card says so (`excluded.stale`) and no rule below leans on it
        excluded = dict(excluded, stale=True)
    paced = quota_paced(row)
    if paced and excluded and excluded["code"] == "quota_spent":        # out of the lanes for the day's pace, not for a spent allowance
        excluded = {"code": "quota_paced", "vars": {"until": excluded["vars"].get("until")}}
    # What is actually routed decides "on", not the policy's `enabled:` list alone: the planner also routes a provider whose paid switch
    # is on, or that is a lead / last-chance provider (measured 2026-10-05: a card read "off" while the plan gave it seven lanes).
    listed = bool(row.get("enabled"))
    enabled = listed or bool(lanes)
    enabled_why = None if not enabled else ("listed" if listed else "paid_switch" if row.get("paid_on")
                                            else "lead_or_last_chance" if (row.get("lead") or row.get("last_chance")) else "planned")
    # Added: a key (or a login) AND models in the catalogue, or lanes the plan really gave it. Anything with a key or
    # lanes is never `not_added`, whatever the gateway's own word says.
    added = bool(row.get("key_present") and int(row.get("in_catalogue") or 0) > 0) or bool(lanes)
    if state == "not_added" and (added or row.get("key_present")):
        state = "waiting"
    share = fail_share(row)
    threshold, minimum = thresholds(policy)
    calls, failed = int(row.get("calls") or 0), int(row.get("failed") or 0)
    pct = int(round(share * 100)) if share is not None else 0
    # An allowance spent until a known reset is ONE state for every provider, whatever else its calls say: the 402s and 429s it answers
    # ARE the quota, not a fault, and nothing the owner does would bring it back sooner (the gateway derives it once, in the quota gate:
    # a spent window, a 402, a pause). A provider with no key cannot be spent; one a 402 `quota-replan` confirmed permanent is not "spent".
    # The one failure that stays a failure beside a spent allowance is one the allowance does not explain (a refused key: the owner's step).
    error_now = str(row.get("last_error") or "")
    # Only a refused key outranks it. Any other error text (a probe's JSON body, an upstream 503) is what a spent provider answers
    # too: measured 2026-10-05, OpenCode Go spent until 10-11 read "gave up" on `{"status": "failure", ...}`.
    other_fault = state == "failing" and bool(KEY_REFUSED.search(error_now))
    allowance = row.get("allowance_state") if isinstance(row.get("allowance_state"), dict) else {}      # rigcore.panel.allowance.reading
    spent_until = ((int(((allowance.get("spent") or {}).get("until")) or 0) or quota_spent_until(row, now))
                   if state != "not_added" and row.get("key_present") is not False and not other_fault else None)
    held = allowance.get("held")            # some of its models held after a 429 while the others still serve: NOT "the allowance is spent"

    # An allowance the gateway has no dated reading for, which the provider's own refusal still names ("Trial key, limited to 1000 API
    # calls / month"): the same state, with the reset estimated from the period the refusal names, else "unknown" - never "failing".
    # Not when the plan left it out for a reason no allowance explains (no model fit to route): that stays true after the reset.
    unexplained = excluded if excluded and not outdated and excluded["code"] not in QUOTA_EXPLAINED else None
    # A failure is MEASURED when calls behind it say so: a share of them past the threshold. One probe's error, or a model's 503 among ten, is not.
    measured = share is not None and calls >= minimum and share >= threshold
    guess = None
    if (not spent_until and not unexplained and state != "not_added" and row.get("key_present") is not False and ALLOWANCE_TEXT.search(error_now)
            and (state == "failing" or (state == "working" and share is not None and calls >= minimum and share >= threshold))):
        guess = allowance_reset(error_now, now, row.get("day_resets_at"))

    if state == "not_added":
        out = _reason("queued", "not_added")
    elif state == "key_invalid":
        # The gateway's own refusals say the KEY is bad (key_health: HTTP 401, or a 403 that names the key, several times with no
        # success between). Nothing else is true of it: a spent allowance, a plan or a share of failures all come second to a key the
        # provider will not take, and the owner's one step is a new key.
        out = _reason("gaveup", "key_invalid", error=error_now[:160])
    elif spent_until:
        stamp = time.gmtime(spent_until)
        if paced:       # today's share of a longer window is used: a pause to the next UTC midnight, not a spent allowance
            out = _reason("waiting", "quota_paced", until=time.strftime("%Y-%m-%d", stamp), time=time.strftime("%H:%M UTC", stamp),
                          **paced_figures(row))
        else:
            out = _reason("waiting", "quota_spent", until=time.strftime("%Y-%m-%d", stamp), time=time.strftime("%H:%M UTC", stamp))
    elif guess is not None and held:
        stamp = time.gmtime(held["last"])
        out = _reason("waiting", "models_held", n=held["n"], until=time.strftime("%Y-%m-%d", stamp), time=time.strftime("%H:%M UTC", stamp))
    elif guess is not None:
        if guess:
            stamp = time.gmtime(guess)
            out = _reason("waiting", "quota_spent_estimated", until=time.strftime("%Y-%m-%d", stamp), time=time.strftime("%H:%M UTC", stamp),
                          error=error_now[:120])
        else:
            out = _reason("waiting", "quota_spent_unknown", error=error_now[:120])
    elif state == "failing" and unexplained and not other_fault and (measured or unexplained["code"] == "refused_by_plan"):
        out = _reason("gaveup", "plan_excluded", ex_code=unexplained["code"], ex_vars=unexplained["vars"])
    elif state == "failing" and unexplained and not other_fault:
        # Left out of every lane and no failure measured behind it: nobody routes to it, so nothing is broken. A neutral chip, not "does not work".
        out = _reason("queued", "unused", ex_code=unexplained["code"], ex_vars=unexplained["vars"], error=error_now[:120])
    elif state == "failing" and not calls and not other_fault and not row.get("signin") and row.get("klass") != "local":
        # `provider-state` marks a lane failing from one probe when nothing has called it, and the file carries no time per provider
        # (its `written` is rewritten every cycle, so it says nothing about the mark): measured 2026-10-05, a probe's HTTP 503 with
        # 0 calls sat under "needs you". A single probe is not "the rig gave up". A sign-in or a local port is read live, not probed,
        # and a refused key is the owner's step: those stay failures.
        out = _reason("waiting", "probe_only", error=error_now[:120])
    elif state == "failing":
        error = str(row.get("last_error") or "")[:120]
        out = _reason("gaveup", "plan_refused" if PLAN_REFUSED.search(error) else "failing", error=error)
    elif state == "waiting":
        signin = (row.get("signin") or {}).get("state")
        if signin == "pending":
            out = _reason("needs", "signin_pending")
        elif row.get("key_present") and not int(row.get("in_catalogue") or 0):
            out = _empty_catalogue_reason(dict(row, enabled=enabled))
        elif int(row.get("in_catalogue") or 0) and not calls:
            out = _reason("waiting", "no_traffic")
        elif not row.get("key_present"):
            out = _reason("waiting", "no_key_yet")
        else:
            out = _reason("waiting", "no_traffic")
    elif state == "working" and share is not None and calls >= minimum and share >= FAIL_SHARE_ALL:
        out = _reason("gaveup", "all_failing", failed=failed, calls=calls, pct=pct)
    elif state == "working" and share is not None and calls >= minimum and share >= threshold:
        out = _reason("needs", "degraded", failed=failed, calls=calls, pct=pct)
    else:
        out = _reason("working", "ok", failed=failed, calls=calls)

    out["needs_you"] = out["chip"] in ("gaveup", "needs")
    out["fail_share"] = share
    out["models"] = plan_models(row)
    out["rank"] = CHIP_RANK[out["chip"]]
    when = float(row["plan_written"]) if isinstance(row.get("plan_written"), (int, float)) else None
    out["added"] = added
    out["lanes"] = lanes                     # {lane: links} from the plan's real output; {} = in none
    out["lanes_known"] = plan is not None    # False: the plan has not published its lanes (no plan-membership.json)
    out["lanes_stale"] = plan is not None and (when is None or (time.time() if now is None else now) - when > PLAN_STALE_H * 3600)
    out["excluded"] = excluded
    out["enabled"], out["enabled_why"] = enabled, enabled_why
    out["quota_lines"] = quota_lines(row)
    return out
