"""`rigcore.panel.models` - the models of ONE provider, joined from every file that knows something about them: the base of the
`/providers` models table (`rigcore.panel.allmodels` adds the gateway names, tool verdicts, latency and use; it replaced the per-card fold of
rig-panel-2026-10-05-each-provider-card-lists-its-models).

The page does no joining: it draws what `provider_models` (through `allmodels`) returns. One row per model, best quality first, each carrying
what the rig knows, one fact from one file:

  model-catalog.json      id, context, max output, price and `free`, quality (+ categories, `rating_source`) and the
                          `*_inherited_from` marks (a value borrowed from the same model at another provider)
  model-limits.json       (plan_limits) the learned limits per window, `usable`, and the tool-call verdict of a probe
  plan-membership.json    the provider's lanes (counts) and, for one in none, the coded reason (`why_none`)
  config.yaml             the written deployments: which lane each model is really in (see `deployments_of`)
  health.json             24 h calls and failures of the route (`basket|model`), its p90 when the snapshot carries one

Pure rules over dicts, no I/O and no `_legacy_panel` (the host's loader is `rigcore.panel.providers.dash_all_models`).
A missing or None field is "unknown" and never an error; a price that is not known is not "free".
No provider is named here: the lanes, the prefix and the key variables all come from the registry entry handed in.
"""
import re
import time

import rigcore.panel.provider_state as _state

LANE_SUFFIX = re.compile(r"-fb\d+$")                 # a lane's fallback links: `code-fb2` is the lane `code`
_ENTRY = re.compile(r"^- model_name:\s*(\S+)")
_PARAM = re.compile(r"^    (model|api_base):\s*(\S+)")
TOOLS = ("measured", "inherited", "declared", "refused", "unknown")


def _unquoted(value):
    return str(value).strip().strip("'\"")


def _entries(text):
    """Every `model_list` entry of the written `config.yaml` text as `{alias, route, api_base}` (the first `model` and `api_base` of
    each): the one line scan of that large file (it runs on a panel host), which the lane heads and the deployments both read."""
    out, current = [], None
    for line in str(text or "").splitlines():
        hit = _ENTRY.match(line)
        if hit:
            current = {"alias": _unquoted(hit.group(1)), "route": "", "api_base": ""}
            out.append(current)
            continue
        if current is not None and line[:1] not in (" ", "-", "") and not line.startswith("#"):
            current = None                           # the next top-level key: model_list is over
            continue
        hit = _PARAM.match(line)
        if hit and current is not None:
            field = "route" if hit.group(1) == "model" else "api_base"
            current[field] = current[field] or _unquoted(hit.group(2))
    return out


def deployments_of(text):
    """`[{lane, route, api_base}]` from the written `config.yaml` text: one per `model_list` entry that has a route. `lane` has its
    `-fb<n>` removed."""
    return [{"lane": LANE_SUFFIX.sub("", d["alias"]), "route": d["route"], "api_base": d["api_base"]}
            for d in _entries(text) if d["route"]]


def heads_of(text):
    """`{alias: route}`: where each lane alias leads first, the head of its chain (a fallback link `code-fb2` is an alias of its own)."""
    out = {}
    for d in _entries(text):
        if d["route"] and d["alias"] not in out:
            out[d["alias"]] = d["route"]
    return out


def config_aliases(text):
    """`[{alias, route, api_base, kind, lane, pos}]` - every `model_list` entry that has a route, with what its name is to a client.

    `kind`: `lane` (a name that has fallback links, or that several deployments share: the gateway picks the head and falls back by
    itself; `pos` is `head`), `link` (`<lane>-fb<n>`: asks that one deployment, the rest of the lane behind it; `pos` is `fb<n>`) or
    `own` (a name of its own for one model, no lane around it). `lane` is the lane a link or a head belongs to. Read from the written
    `config.yaml` text alone: no name is known to this function, the shape of the chains says it."""
    entries = [d for d in _entries(text) if d["route"]]
    count = {}
    for d in entries:
        count[d["alias"]] = count.get(d["alias"], 0) + 1
    lanes = {name for name, n in count.items() if n > 1}
    lanes |= {LANE_SUFFIX.sub("", name) for name in count if LANE_SUFFIX.sub("", name) != name and LANE_SUFFIX.sub("", name) in count}
    out = []
    for d in entries:
        alias, base = d["alias"], LANE_SUFFIX.sub("", d["alias"])
        if alias in lanes:
            kind, lane, pos = "lane", alias, "head"
        elif base != alias and base in lanes:
            kind, lane, pos = "link", base, alias[len(base) + 1:]
        else:
            kind, lane, pos = "own", None, None
        out.append(dict(d, kind=kind, lane=lane, pos=pos))
    return out


def lanes_by_model(item, deployments, lanes, generic=()):
    """`{model id: [lane, ...]}` for one provider: the deployments whose route is `<prefix>/<id>` (and, when both name one, whose
    `api_base` is the provider's), counted only when the lane is one of `lanes` (the plan's own lane names). `generic` are the prefix words
    that name no provider (`carried_registry.generic_words`): a route under one is the provider's only when its endpoint is."""
    words = [w for w in (str((item or {}).get(k) or "").strip().strip("/") for k in ("route_prefix", "prefix")) if w]
    base = str((item or {}).get("api_base") or "").rstrip("/")
    out = {}
    for dep in deployments or []:
        route, lane = str(dep.get("route") or ""), dep.get("lane")
        prefix = next((w for w in words if route.startswith(w + "/")), None)
        if lane not in lanes or prefix is None:
            continue
        given = str(dep.get("api_base") or "").rstrip("/")
        if given and base and given != base:
            continue
        # a generic word serves many providers: only the endpoint says whose a route under it is
        if prefix in generic and not (given and given == base):
            continue
        found = out.setdefault(route[len(prefix) + 1:], [])
        if lane not in found:
            found.append(lane)
    return out


def _tail(model):
    return str(model or "").rsplit("/", 1)[-1]


def _pick(index, tails, model):
    """The entry for `model`: the exact id first, else the last path part (a model is named with or without its vendor path)."""
    found = index.get(model)
    return found if found is not None else tails.get(_tail(model))


def _index(rows, key="model"):
    exact, tails = {}, {}
    for row in rows:
        exact.setdefault(str(row.get(key)), row)
        tails.setdefault(_tail(row.get(key)), row)
    return exact, tails


def _price(row):
    """`{in, out}` per million tokens as the catalogue states them, or None when it states no price at all."""
    given = row.get("price")
    if isinstance(given, dict):
        low, high = given.get("in", given.get("input")), given.get("out", given.get("output"))
    elif isinstance(given, (int, float)) and not isinstance(given, bool):
        low, high = given, None
    else:
        low, high = row.get("price_in"), row.get("price_out")
    if low is None and high is None:
        return None
    return {"in": low, "out": high}


KIND_BELIEVED_D = 90                                 # the gateway's own rule (quota_state.KIND_BELIEVED): an older reading is not believed


def is_metered(item):
    """True when the registry says the account bills per use (`lane_policy.is_metered` on the gateway, which the panel host does not
    carry): the entry is `free: false`, or its quota adapter's `billing` is `metered`. Such an account is never a free one, whatever
    the owner's list of free providers holds, so a model with no stated price on it is paid."""
    item = item or {}
    quota = (item.get("adapter") or {}).get("quota")
    return item.get("free") is False or (isinstance(quota, dict) and quota.get("billing") == "metered")


def settled_free(row, item, kinds=None, free_account=False, now=None, flat=False):
    """`(free, from)` for one catalogue row, the way the planner settles it (`model-plan` `settled_free`; the panel host does not
    carry that module): a price the provider stated decides (`free` True/False, from `price`); a row with none is free only while the
    ACCOUNT says so - the kind a refusal named for this key and model (`quota-state.json` `kinds`, from `learned`), else the owner's
    statement that the account is free (`free_account`, from `account`). Otherwise `(None, None)`: unknown, and unknown is paid.
    A flat/prepaid subscription (`flat`, see `provider_state.flat_billing`) is the exception to all of it: its models are prepaid, so
    `(False, "prepaid")`, whatever `free` the catalogue stamped on a row - the paid switch is what turns them on and off.
    The exception to the exception: a row the vendor gives away (the catalogue names its source for the free claim, and the row has no list price) is `(True, "price")`."""
    if flat:
        # The one exception: a row the vendor itself gives away (the catalogue says free AND names where it read that - the vendor's free marker, a zero in the
        # provider's own table - and states no list price). It costs the subscription nothing, so it is neither prepaid nor held by the subscription's spent window.
        # A row stamped free by the account alone (no source) and one that has a list price stay prepaid, as measured on 2026-10-05.
        if row.get("free") is True and row.get("price_source") and not any(isinstance(row.get(k), (int, float)) and row[k] > 0 for k in ("price_in", "price_out")):
            return True, "price"
        return False, "prepaid"
    if row.get("included") and row.get("free") is not True:
        return False, "prepaid"                 # a subscription's model with no stated zero price: prepaid, of the priced class
    if isinstance(row.get("free"), bool):
        return row["free"], "price"
    now = time.time() if now is None else now
    key = (item.get("env") or ["-"])[0]
    mid = str(row.get("id") or "")
    found = (kinds or {}).get("%s|%s" % (key, mid))
    if found is None:
        found = next((v for name, v in (kinds or {}).items()
                      if name.split("|", 1)[0] == key and _tail(name.split("|", 1)[-1]) == _tail(mid)), None)
    if isinstance(found, dict) and found.get("kind") in ("free", "paid") \
            and now - float(found.get("at") or 0) < KIND_BELIEVED_D * 86400:
        return found["kind"] == "free", "learned"
    if free_account and not is_metered(item):
        return True, "account"
    return None, None


def price_split(catalog, item, kinds=None, free_account=False, now=None, flat=False):
    """`{"free": n, "paid": n}` - how many of a provider's catalogue models are free to use and how many are priced or of unknown
    price (both are paid), for the card's line about them. A flat/prepaid subscription has neither: `{"free": 0, "paid": 0,
    "prepaid": n}` - the models its subscription includes."""
    total = sum(1 for row in catalog or [] if isinstance(row, dict))
    if flat:
        return {"free": 0, "paid": 0, "prepaid": total}
    free = sum(1 for row in catalog or [] if isinstance(row, dict) and settled_free(row, item, kinds, free_account, now)[0])
    return {"free": free, "paid": total - free}


def _tools(row, learned, now):
    """`{code, from}`: measured (a probe saw a tool call) | refused (a probe saw none, or the provider says so) | inherited (the same
    model calls tools at `from`) | declared (the provider says it does) | unknown. A measurement outranks a statement, which outranks
    an inherited value - the order `capability_carry` fills them in."""
    measured = (learned or {}).get("tools")
    fresh = now - float((learned or {}).get("tools_at") or 0) < _state.LIMIT_AGE_D * 86400
    if isinstance(measured, bool) and fresh:
        return {"code": "measured" if measured else "refused", "from": None}
    if row.get("tools_inherited_from"):
        return {"code": "inherited", "from": str(row["tools_inherited_from"])}
    if row.get("tool_call") is True:
        return {"code": "declared", "from": None}
    if row.get("tool_call") is False:
        return {"code": "refused", "from": None}
    return {"code": "unknown", "from": None}


def _limits(learned):
    """`[{unit, window, value}]` the plan named, and whether a per-window figure of 0 says the model is not on this plan."""
    out = []
    for unit, windows in sorted(((learned or {}).get("limits") or {}).items()):
        for window, value in sorted((windows or {}).items() if isinstance(windows, dict) else ()):
            out.append({"unit": str(unit), "window": str(window), "value": value})
    zero = any(l["window"] == "day" and l["value"] == 0 for l in out)
    return out, zero


def _why_none(plan_excluded, unavailable, tools, quality, lanes_known, provider_in_lane):
    """The coded reason one model is in no lane (the page words it), or None when the plan has not published its lanes."""
    if plan_excluded:
        return dict(plan_excluded)
    if unavailable:
        return {"code": "plan_unavailable", "vars": {}}
    if not lanes_known:
        return None
    if tools == "refused":
        return {"code": "no_tools", "vars": {}}
    if quality is None:
        return {"code": "no_rating", "vars": {}}
    return {"code": "not_chosen" if provider_in_lane else "provider_in_none", "vars": {}}


def _measured(entry):
    """`{date, n, passed}` of a model measured on our own tests (measured-rating.json, written by the gateway's `measured_rating`), or None:
    a run that stopped at the tool gate or was cut short by a busy provider is no rating."""
    if not isinstance(entry, dict) or entry.get("stage") != "done":
        return None
    return {"date": entry.get("date"), "n": entry.get("n"), "passed": bool(entry.get("passed"))}


def provider_models(item, catalog, limits_store=None, plan=None, health=None, deployments=None, now=None,
                    kinds=None, free_account=False, flat=False, measured=None, generic=()):
    """`{provider, count, lanes_known, models: [row]}` - every catalogue model of one registry entry, best quality first.

    `item` the registry entry; `catalog` its list in model-catalog.json (`models[basket]`); `limits_store` model-limits.json;
    `plan` its entry of plan-membership.json (None: not published); `health` health.json's `routes`; `deployments` `deployments_of`.
    `measured` the `models` of measured-rating.json (`basket|id` -> record); `generic` the prefix words that name no provider.
    A row: id, quality, categories, imputed, rating_source, quality_from, measured {date, n, passed} | None, context, context_from, max_output, tools {code, from},
    price {in, out} | None, free True | False | None and `free_from` (price | learned | account | prepaid | None: where "free" came from;
    a subscription (`flat`) has every model `prepaid`),
    lanes [..], why_none {code, vars} | None, calls, failed, p90_s | None,
    usable True | False | None, unavailable, limits [{unit, window, value}], limits_source {how, at, why} | None, in_lane.
    """
    now = time.time() if now is None else now
    plan = plan if isinstance(plan, dict) else None
    lane_names = set(_state.lane_counts(plan)) if plan else set()
    # Which lane a model is in is read from the written deployments: a provider that has lanes but whose deployments were not
    # handed over is NOT "in none" for every model - the rows then say nothing about lanes.
    lanes_known = plan is not None and (not lane_names or bool(deployments))
    placed = lanes_by_model(item, deployments, lane_names, generic) if lane_names else {}
    placed_exact, placed_tails = placed, {_tail(k): v for k, v in placed.items()}
    learned_rows = [dict(r) for r in _state.owned_rows(limits_store, item, now)]
    learned_exact, learned_tails = _index(learned_rows)
    basket = str((item or {}).get("allowance") or (item or {}).get("id") or "")
    routes = [dict(r, model=r.get("model") or k.split("|")[-1]) for k, r in ((health or {}).items() if isinstance(health, dict) else ())
              if isinstance(r, dict) and str(r.get("basket") or k.split("|")[0]) == basket]
    route_exact, route_tails = _index(routes)
    excluded = _state.excluded_of(plan, lane_names)
    out = []
    for row in catalog or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        mid = str(row["id"])
        learned = _pick(learned_exact, learned_tails, mid) or {}
        # tools are asked of the EXACT id: a probe answers for the id it asked
        tools = _tools(row, learned_exact.get(mid), now)
        limits, zero = _limits(learned)
        unavailable = zero or learned.get("usable") is False
        lanes = list(_pick(placed_exact, placed_tails, mid) or [])
        health_row = _pick(route_exact, route_tails, mid) or {}
        attempts = int(health_row.get("attempts_24h") or 0)
        quality = row.get("quality") if isinstance(row.get("quality"), (int, float)) else None
        cats = row.get("categories") if isinstance(row.get("categories"), dict) else {}
        p90 = health_row.get("p90", health_row.get("p90_24"))
        free, free_from = settled_free(row, item or {}, kinds, free_account, now, flat)
        out.append({
            "id": mid, "quality": quality,
            "categories": {k: v for k, v in cats.items() if k != "imputed" and isinstance(v, (int, float))},
            "imputed": [str(x) for x in cats.get("imputed") or []],
            "rating_source": row.get("rating_source"), "quality_from": row.get("quality_inherited_from"),
            "measured": _measured(((measured or {}) if isinstance(measured, dict) else {}).get("%s|%s" % (basket, mid))),
            "context": row.get("context") or None, "context_from": row.get("context_inherited_from"),
            "max_output": row.get("max_output") or None,
            "tools": tools, "price": _price(row), "free": free, "free_from": free_from,
            "lanes": lanes, "in_lane": bool(lanes),
            "why_none": None if lanes else _why_none(excluded, unavailable, tools["code"], quality, lanes_known,
                                                     bool(lane_names)),
            "calls": attempts, "failed": max(0, attempts - int(health_row.get("ok_24h") or 0)),
            "p90_s": float(p90) if isinstance(p90, (int, float)) else None,
            "usable": False if unavailable else learned.get("usable"), "unavailable": bool(unavailable),
            "limits": limits,
            "limits_source": ({"how": "429" if limits else "probe", "at": learned.get("at"),
                               "why": learned.get("refused_why")} if limits or learned.get("usable") is not None else None),
        })
    out.sort(key=lambda r: (r["quality"] is None, -(r["quality"] or 0), r["id"]))
    return {"provider": str((item or {}).get("id") or ""), "count": len(out), "lanes_known": lanes_known, "models": out}
