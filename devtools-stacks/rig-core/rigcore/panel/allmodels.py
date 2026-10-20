"""`rigcore.panel.allmodels` - every model of every provider as ONE table, for the `/providers` page's "Models" fold
(rig-panel-2026-10-20-all-models-view; it replaces the per-card models fold).

The rows are `rigcore.panel.models.provider_models` (the one join of catalogue, learned limits, plan lanes, health and the written
config) with what a person choosing a model for an IDE agent also needs, each one fact from one file:

  config.yaml          the names a client can send as `model` (`models.config_aliases`: an own name, a lane, a link of a lane)
  bench-big.json       the tool-call verdict, `<basket>|<id>`: through the gateway (`tools_ok`) or straight at the provider
  reliability.json     `_latency.deployments[<route>]`: p50, p95 and time to first token
  usage.json           today's calls per model, the provider's own day (`day_label`, `resets_at`), its capacity; `cooldowns.holds`
                       (a provider spent until a reset, one model held after a 429)
  model-limits.json    the model's own learned rpm / rpd / tpm (already in the joined row)

Pure rules over dicts, no I/O and no `_legacy_panel`: the host's loader is `rigcore.panel.providers.dash_all_models`. A missing field
is "unknown" and never an error; a price that is not known is not "free"; no provider and no model is named here - lanes, names,
tool-call requirements and every limit come from the data handed in. No key, no key name and no address is ever written into a row.
"""
import time

import rigcore.panel.allowance as _allowance
import rigcore.panel.models as _models

LANE_RANK = {"own": 0, "link": 1, "lane": 2}        # which name to hand a client first: a name of its own, then one link, then a lane
CHUNK = 10                                           # rows per provider group in one answer
CHUNK_MAX = 100
TAKE_SHOWN = 5
ALIASES_SHOWN = 6
COSTS = ("free", "priced", "unknown")
SORTS = ("rating", "latency")
FLAGS = ("available", "tools", "alias", "inuse", "active")
_num = _allowance._number          # a number, or None (a bool is no number)
_tail = _models._tail              # the last part of a model id: a model is named with or without its vendor path


def _round(value, digits=1):
    value = _num(value)
    return None if value is None else round(float(value), digits)


# ---------------------------------------------------------------- one fact at a time


def kinds_of(aliases):
    """`{alias: {kind, lane, pos}}` from `models.config_aliases` (the first entry of a name decides: a lane's head comes first)."""
    out = {}
    for entry in aliases or []:
        out.setdefault(entry["alias"], {"kind": entry["kind"], "lane": entry["lane"], "pos": entry["pos"]})
    return out


def alias_view(names, kinds, required=()):
    """`({call_as, aliases}, lanes)` for one model from the names that route to it: `call_as` is the name to send as `model`
    (`{name, kind}`: an own name first, then one link of a lane, a lane last - a lane's own name asks the gateway to pick within
    the lane), None when no name reaches it ("not exposed"); `aliases` every name (kind each, at most ALIASES_SHOWN); `lanes`
    `[{lane, pos}]` - which lanes use it and where (`head` or `fb<n>`). A lane the policy requires tool calls of is offered first.
    `lane_head` is the lane (a name for the gateway to pick within) this model leads, if any: the better default for a client than
    the one link that pins it."""
    found = []
    for name in names or []:
        info = kinds.get(name)
        if info and all(f["name"] != name for f in found):
            found.append(dict(info, name=name))
    found.sort(key=lambda f: (LANE_RANK[f["kind"]], (f["lane"] or f["name"]) not in required, f["name"]))
    lanes, seen = [], set()
    for f in found:
        key = (f["lane"], f["pos"])
        if f["kind"] != "own" and key not in seen:
            seen.add(key)
            lanes.append({"lane": f["lane"], "pos": f["pos"]})
    names_out = [{"name": f["name"], "kind": f["kind"]} for f in found]
    heads = [f["name"] for f in found if f["kind"] == "lane"]
    return {"call_as": names_out[0] if names_out else None, "lane_head": heads[0] if heads else None,
            "aliases": names_out[:ALIASES_SHOWN]}, lanes


def tools_of(joined, bench):
    """`{code, via, rate, when, from}`: `ok` (a call came back), `failing` (it did not), `claimed` (the provider or the same model
    elsewhere says it calls tools; nothing measured here) or `unmeasured`. A measurement through the gateway (`bench-big.json`
    `tools_ok`) outranks one straight at the provider (`tools_ok_direct`), which outranks the learned probe, which outranks a claim.
    `joined` is the row's `tools` of `models.provider_models`."""
    bench = bench if isinstance(bench, dict) else {}
    for via, verdict, rate in (("proxy", bench.get("tools_ok"), bench.get("tools_rate")),
                               ("direct", bench.get("tools_ok_direct"), bench.get("tools_direct_rate"))):
        if isinstance(verdict, bool):
            when = bench.get("tools_when") if via == "proxy" else bench.get("tools_direct_when")
            return {"code": "ok" if verdict else "failing", "via": via, "rate": _num(rate), "when": when, "from": None}
    code = (joined or {}).get("code") or "unknown"
    if code == "measured":
        return {"code": "ok", "via": "probe", "rate": None, "when": None, "from": None}
    if code == "refused":
        return {"code": "failing", "via": None, "rate": None, "when": None, "from": None}
    if code in ("declared", "inherited"):
        return {"code": "claimed", "via": "inherited" if code == "inherited" else "claim", "rate": None, "when": None,
                "from": (joined or {}).get("from")}
    return {"code": "unmeasured", "via": None, "rate": None, "when": None, "from": None}


def latency_of(routes, deployments, owners):
    """`{n, p50, p95, ttft_p95}` of the first of the model's `routes` (`<prefix>/<id>`) that `reliability.json` measured, or None. A route
    two providers could both own (the SDK's generic prefix over one id) is not attributed: `owners` counts the providers per route."""
    for route in routes:
        row = (deployments or {}).get(route)
        if isinstance(row, dict) and owners.get(route, 0) <= 1:
            return {"n": row.get("n"), "p50": _num(row.get("p50")), "p95": _num(row.get("p95")),
                    "ttft_p95": _num((row.get("ttft") or {}).get("p95"))}
    return None


def limits_of(learned):
    """`{rpm, rpd, tpm, learned}` from the joined row's `limits` ([{unit, window, value}] named by the provider's own refusals)."""
    out = {"rpm": None, "rpd": None, "tpm": None, "learned": list(learned or [])}
    for entry in out["learned"]:
        key = {("requests", "minute"): "rpm", ("requests", "day"): "rpd", ("tokens", "minute"): "tpm"}.get((entry["unit"], entry["window"]))
        if key and out[key] is None:
            out[key] = entry["value"]
    return out


def use_of(usage_row, mid, rpd, resets_at):
    """Today's use of one model against its limit: `{calls, failed, tok_in, limit, limit_from, percent, shared, resets_at}`.
    The limit is the model's own learned per-day request limit when there is one (`learned`), else the capacity the gateway
    counts it against (`usage.json` model row: `capacity`), else the provider's (`provider`, shared by all its models: `shared`).
    None when the gateway counted nothing and knows no limit."""
    if not isinstance(usage_row, dict):
        return None
    exact, tails = {}, {}
    for entry in usage_row.get("models") or []:
        name = str(entry.get("model") or "")
        name = name.split("/", 1)[1] if "/" in name else name
        exact.setdefault(name, entry)
        tails.setdefault(_tail(name), entry)
    entry = exact.get(mid) or tails.get(_tail(mid)) or {}
    calls = int(entry.get("calls") or 0)
    if _num(rpd) and rpd > 0:
        limit, source, shared = rpd, "learned", False
        percent = round(100.0 * calls / rpd, 1)
    elif _num(entry.get("day_capacity")):
        limit, source, shared = entry["day_capacity"], "capacity", False
        percent = _round(entry.get("percent")) if entry.get("percent") is not None else round(100.0 * calls / limit, 1)
    elif _num(usage_row.get("day_capacity")):
        limit, source, shared = usage_row["day_capacity"], "provider", True
        percent = _round(usage_row.get("percent"))
    else:
        limit = source = percent = None
        shared = False
    if not entry and limit is None:
        return None
    return {"calls": calls, "failed": int(entry.get("failed") or 0), "tok_in": int(entry.get("tok_in") or 0), "limit": limit,
            "limit_from": source, "percent": percent, "shared": shared, "resets_at": resets_at}


def cost_of(joined):
    """`{class, free, from, price}`: `free` | `priced` | `prepaid` (a subscription's model) | `unknown` (no price anywhere: paid)."""
    free, source = joined.get("free"), joined.get("free_from")
    cls = "prepaid" if source == "prepaid" else "free" if free is True else "priced" if free is False else "unknown"
    return {"class": cls, "free": free, "from": source, "price": joined.get("price")}




def holds_for(holds, names):
    """The `allowance.holds_of` entries filed under any of a provider's names (the gateway files a hold under the name its router uses,
    which is not always the allowance basket), as one: `{spent: {until, why} | None, models: {model: {until, why}}}`."""
    out = {"spent": None, "models": {}}
    for name in names:
        got = (holds or {}).get(name) or {}
        spent = got.get("spent")
        if spent and (not out["spent"] or spent["until"] > out["spent"]["until"]):
            out["spent"] = spent
        for model, row in (got.get("models") or {}).items():
            out["models"].setdefault(model, row)
    return out


def spent_of(prow, hold, now):
    """`{until, why, paced?}` while the provider's allowance is spent (the card's own reading, else the holds'), else None."""
    spent = ((prow.get("allowance_state") or {}).get("spent")) or hold.get("spent")
    return spent if isinstance(spent, dict) and _num(spent.get("until")) and spent["until"] > now else None


def status_of(joined, catalog_row, prow, spent, held, now):
    """`{code, until, reason}`: `available`, `held` (this model, after a 429, until `until`), `spent` (the provider's allowance, until
    `until`; `reason.code` `paced` when only today's pace stops it) or `refused` - by the plan (`plan_unavailable`), the catalogue
    (`deprecated`), or the provider's own state (`provider`: its chip's reason, worded as the card words it; `excluded`: the plan's
    reason for leaving it out)."""
    def out(code, until=None, reason=None):
        return {"code": code, "until": until, "reason": reason}
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    gone = str((catalog_row or {}).get("deprecated") or "")
    if joined.get("unavailable"):
        return out("refused", reason={"code": "plan_unavailable", "vars": {}})
    if gone and gone <= day:
        return out("refused", reason={"code": "deprecated", "vars": {"date": gone}})
    if not prow.get("enabled"):
        return out("refused", reason={"code": "provider", "vars": prow.get("reason") or {}})
    excluded = prow.get("excluded")
    if isinstance(excluded, dict) and excluded.get("code") == "paused":
        return out("refused", reason={"code": "excluded", "vars": excluded})
    if prow.get("chip") == "gaveup":
        return out("refused", reason={"code": "provider", "vars": prow.get("reason") or {}})
    if spent:
        return out("spent", int(spent["until"]), {"code": "paced" if spent.get("paced") else "quota", "vars": {"why": spent.get("why") or ""}})
    mid = str(joined["id"])
    hit = held.get(mid) or held.get(_tail(mid))
    if hit and _num(hit.get("until")) and hit["until"] > now:
        return out("held", int(hit["until"]), {"code": "held", "vars": {"why": hit.get("why") or ""}})
    return out("available")


# ---------------------------------------------------------------- one provider's rows, then the whole table


def _rating(joined):
    cats = joined.get("categories") or {}
    return {"overall": joined.get("quality"), "coding": cats.get("coding"), "coding_imputed": "coding" in (joined.get("imputed") or []),
            "source": joined.get("rating_source"), "from": joined.get("quality_from"), "measured": joined.get("measured")}


def _names_of(item, basket):
    """Every name the gateway may file a provider's holds under: its id, its allowance basket, its former names and its route
    prefixes - except the SDK's generic prefix, which names no provider."""
    words = [str(item.get(k) or "").strip().strip("/") for k in ("route_prefix", "prefix")]
    return [n for n in dict.fromkeys([str(item.get("id") or ""), str(basket or ""), *(str(a) for a in item.get("aliases") or ()), *words])
            if n and n != _models.GENERIC_PREFIX]


def provider_rows(prow, item, answer, catalog, ctx, hold, now):
    """The enriched rows of one provider: `answer` is `models.provider_models` for it, `catalog` its raw catalogue list, `hold` its
    `holds_for`, `ctx` the shared inputs (see `build_table`)."""
    basket = prow.get("allowance") or item.get("id")
    raw = {str(r.get("id")): r for r in catalog or [] if isinstance(r, dict)}
    words = [w for w in (str(item.get(k) or "").strip().strip("/") for k in ("route_prefix", "prefix")) if w]
    usage_row = ctx["usage_rows"].get(basket)
    spent = spent_of(prow, hold, now)
    held = dict(hold.get("models") or {})
    held.update({_tail(k): v for k, v in held.items()})
    placed = ctx["placed"].get(item.get("id")) or {}
    placed_tails = {_tail(k): v for k, v in placed.items()}
    rows = []
    for joined in answer["models"]:
        mid = joined["id"]
        alias, lanes = alias_view(placed.get(mid) or placed_tails.get(_tail(mid)) or [], ctx["kinds"], ctx["required"])
        limits = limits_of(joined.get("limits"))
        rows.append({
            "id": mid, "provider": item.get("id"), "rating": _rating(joined), "cost": cost_of(joined),
            "context": joined.get("context"), "max_output": joined.get("max_output"),
            "tools": tools_of(joined.get("tools"), ctx["bench"].get("%s|%s" % (basket, mid))),
            "limits": limits, "limits_source": joined.get("limits_source"),
            "use": use_of(usage_row, mid, limits["rpd"], (usage_row or {}).get("resets_at")),
            "status": status_of(joined, raw.get(mid), prow, spent, held, now),
            "latency": latency_of([w + "/" + mid for w in words], ctx["latency"], ctx["owners"]),
            "lanes": lanes, "alias": alias, "in_use": bool(alias["call_as"]),
            "categories": joined.get("categories") or {}, "imputed": joined.get("imputed") or [],
        })
    return rows, spent


def group_header(prow, item, rows, spent, usage_row):
    """The header of one provider's group: its state, its limits (documented, counted by the gateway, learned) and its day."""
    usage_row = usage_row or {}
    excluded = prow.get("excluded") if isinstance(prow.get("excluded"), dict) else None
    chip = prow.get("chip")
    active = bool(prow.get("enabled")) and chip != "gaveup" and not spent and (excluded or {}).get("code") != "paused"
    documented = {k: (v[:240] if isinstance(v, str) else v) for k, v in (item.get("limits") or {}).items()
                  if _num(v) is not None or isinstance(v, str)}
    return {
        "id": item.get("id"), "name": prow.get("name") or item.get("id"), "chip": chip, "reason": prow.get("reason"),
        "state": prow.get("state"), "note": prow.get("note") or "", "enabled": bool(prow.get("enabled")), "active": active,
        "paid_on": bool(prow.get("paid_on")), "free_provider": bool(prow.get("free_provider")), "flat_rate": bool(prow.get("flat_rate")),
        "spent": spent, "held": (prow.get("allowance_state") or {}).get("held"), "excluded": excluded,
        "limits": {"documented": documented, "rpm": usage_row.get("rpm"), "request_cap": usage_row.get("request_cap"),
                   "day_capacity": usage_row.get("day_capacity"), "percent": usage_row.get("percent"),
                   "calls": usage_row.get("calls"), "failed": usage_row.get("failed")},
        "day": {"label": usage_row.get("day_label"), "resets_at": usage_row.get("resets_at"), "zone": usage_row.get("day_zone")},
        "quota_lines": prow.get("quota_lines") or [],
        "counts": {"total": len(rows), "available": sum(1 for r in rows if r["status"]["code"] == "available"),
                   "free": sum(1 for r in rows if r["cost"]["class"] == "free"),
                   "tools_ok": sum(1 for r in rows if r["tools"]["code"] == "ok"),
                   "in_use": sum(1 for r in rows if r["in_use"])},
        "rows": rows,
    }


def _score(row):
    """What the "take now" box ranks by: the coding rating (it is an IDE agent's work), else the overall one."""
    rating = row["rating"]
    return rating["coding"] if rating["coding"] is not None else rating["overall"]


def _slim(group, row):
    return {"provider": group["id"], "provider_name": group["name"], "id": row["id"], "rating": row["rating"], "cost": row["cost"],
            "tools": row["tools"], "latency": row["latency"], "alias": row["alias"], "status": row["status"], "use": row["use"],
            "context": row["context"], "score": _score(row)}


def take_now(groups):
    """The best TAKE_SHOWN models for an IDE agent right now (coding with tool calls): available, free (or priced and the owner's paid
    switch for that provider is on), tool calls measured OK, rated, and reachable by a name a client can send. Best coding rating
    first, then the faster one."""
    pool = [(g, r) for g in groups for r in g["rows"]
            if r["status"]["code"] == "available" and r["tools"]["code"] == "ok" and r["alias"]["call_as"]
            and (r["cost"]["class"] == "free" or g["paid_on"]) and _score(r) is not None]
    pool.sort(key=lambda pair: (-_score(pair[1]), (pair[1]["latency"] or {}).get("p50") is None,
                                (pair[1]["latency"] or {}).get("p50") or 0, pair[1]["id"]))
    return [_slim(g, r) for g, r in pool[:TAKE_SHOWN]]


def ide_lanes(aliases, owner_of, index, required):
    """The lanes a client can name as `model` so the gateway picks the head and falls back by itself:
    `[{alias, links, tools_required, head: {provider, id, rating, tools} | None}]`. Lanes that require tool calls (the policy's
    `require_tool_calls`) come first, then the better-coding-rated head. `owner_of(entry)` gives `(provider, model id)` of a config
    entry, `index(provider, id)` its row."""
    lanes = {}
    for entry in aliases:
        if entry["kind"] == "own":
            continue
        one = lanes.setdefault(entry["lane"], {"alias": entry["lane"], "links": 0, "head": None})
        one["links"] += 1
        if entry["kind"] == "lane" and one["head"] is None:
            owner = owner_of(entry)
            row = index(*owner) if owner else None
            if row:
                one["head"] = {"provider": row["provider"], "id": row["id"], "rating": row["rating"], "tools": row["tools"]["code"]}
    out = list(lanes.values())
    for one in out:
        one["tools_required"] = one["alias"] in required

    def best(one):
        rating = (one["head"] or {}).get("rating") or {}
        return -(rating["coding"] if rating.get("coding") is not None else rating.get("overall") or 0)
    out.sort(key=lambda one: (not one["tools_required"], best(one), one["alias"]))
    return out


def build_table(providers, ctx, now=None):
    """The whole table, rows unfiltered: `{groups, take, ide_lanes, counts, base_url, written}`.

    `providers`: `[{prow, item, answer, catalog}]` - the `/providers` row (`dash_providers`), the registry entry, `provider_models`
    for it and its raw catalogue rows. `ctx`: `aliases` (`models.config_aliases`), `bench` (bench-big.json), `latency`
    (`reliability.json` `_latency.deployments`), `usage_rows` ({basket: usage.json allowance row}), `holds` (`allowance.holds_of`),
    `required` (the lanes the policy wants tool calls on), `base_url` (where a client sends its requests; no key)."""
    now = time.time() if now is None else now
    aliases = ctx["aliases"]
    deps = [{"lane": e["alias"], "route": e["route"], "api_base": e["api_base"]} for e in aliases]
    names = {e["alias"] for e in aliases}
    placed, owners = {}, {}
    for one in providers:
        item = one["item"]
        placed[item["id"]] = _models.lanes_by_model(item, deps, names)
        words = [w for w in (str(item.get(k) or "").strip().strip("/") for k in ("route_prefix", "prefix")) if w]
        for row in one["answer"]["models"]:
            for route in {w + "/" + row["id"] for w in words}:
                owners[route] = owners.get(route, 0) + 1
    ctx = dict(ctx, kinds=kinds_of(aliases), placed=placed, owners=owners, required=set(ctx["required"]))

    def owner_of(entry):
        for one in providers:
            for mid in _models.lanes_by_model(one["item"], [{"lane": entry["alias"], "route": entry["route"], "api_base": entry["api_base"]}],
                                              {entry["alias"]}):
                return one["item"]["id"], mid
        return None

    groups, by_provider = [], {}
    for one in providers:
        item, prow = one["item"], one["prow"]
        basket = prow.get("allowance") or item.get("id")
        hold = holds_for(ctx["holds"], _names_of(item, basket))
        rows, spent = provider_rows(prow, item, one["answer"], one["catalog"], ctx, hold, now)
        if rows:
            groups.append(group_header(prow, item, rows, spent, ctx["usage_rows"].get(basket)))
            by_provider[item["id"]] = ({r["id"]: r for r in rows}, {_tail(r["id"]): r for r in rows})

    def index(provider, mid):
        exact, tails = by_provider.get(provider, ({}, {}))
        return exact.get(mid) or tails.get(_tail(mid))

    everything = [r for g in groups for r in g["rows"]]
    return {"groups": groups, "take": take_now(groups), "ide_lanes": ide_lanes(aliases, owner_of, index, ctx["required"]),
            "counts": {"models": len(everything), "providers": len(groups),
                       "available": sum(1 for r in everything if r["status"]["code"] == "available"),
                       "exposed": sum(1 for r in everything if r["alias"]["call_as"])},
            "base_url": ctx["base_url"], "written": now}


# ---------------------------------------------------------------- what one request asks for


def csv_list(value):
    items = value if isinstance(value, (list, tuple)) else [value]
    return [part for item in items for part in str(item or "").split(",") if part]


def _int(value, default, low, high):
    try:
        return max(low, min(high, int(float(value))))
    except (TypeError, ValueError):
        return default


def params_of(query):
    """The request's filters from a `parse_qs` dict (or any mapping of name to a value or a list of them):
    provider (list), cost (subset of COSTS), the flags in FLAGS, min_rating, sort, limit and offset. An unknown value is dropped,
    never an error."""
    def one(name):
        got = (query or {}).get(name)
        got = got[0] if isinstance(got, (list, tuple)) and got else got
        return "" if got is None or isinstance(got, (list, tuple)) else str(got)
    try:
        floor = float(one("min_rating")) if one("min_rating") else None
    except ValueError:
        floor = None
    out = {"provider": csv_list((query or {}).get("provider") or []), "cost": [c for c in csv_list((query or {}).get("cost") or []) if c in COSTS],
           "min_rating": floor, "sort": one("sort") if one("sort") in SORTS else "rating",
           "limit": _int(one("limit"), CHUNK, 1, CHUNK_MAX), "offset": _int(one("offset"), 0, 0, 100000)}
    for flag in FLAGS:
        out[flag] = one(flag).lower() in ("1", "true", "yes", "on")
    return out


def passes(row, params):
    """Does one row pass every filter of the request? The filters combine (all of them must hold)."""
    cost = row["cost"]["class"]
    if params["cost"] and ("priced" if cost == "prepaid" else cost) not in params["cost"]:
        return False
    if params["available"] and row["status"]["code"] != "available":
        return False
    if params["tools"] and row["tools"]["code"] != "ok":
        return False
    if params["alias"] and not row["alias"]["call_as"]:
        return False
    if params["inuse"] and not row["in_use"]:
        return False
    floor = params["min_rating"]
    return floor is None or (row["rating"]["overall"] is not None and row["rating"]["overall"] >= floor)


def _order(params):
    if params["sort"] == "latency":
        return lambda r: ((r["latency"] or {}).get("p50") is None, (r["latency"] or {}).get("p50") or 0,
                          -(r["rating"]["overall"] or 0), r["id"])
    return lambda r: (r["rating"]["overall"] is None, -(r["rating"]["overall"] or 0), r["id"])


def page(built, params):
    """One answer from the built table and the request's `params` (`params_of`): the groups that have a matching row (a provider
    filter, the "active providers" flag and every row filter combine), each with its first `limit` rows from `offset` in the
    asked order and how many match; the "take now" box, the IDE lanes and the totals do not depend on the filters. Groups come
    in the order of their best matching row, those with a FREE model available now first (what the page is mostly asked for),
    ordered by that model."""
    key, found, matching = _order(params), [], 0
    for group in built["groups"]:
        if params["provider"] and group["id"] not in params["provider"]:
            continue
        if params["active"] and not group["active"]:
            continue
        rows = sorted((r for r in group["rows"] if passes(r, params)), key=key)
        if not rows:
            continue
        matching += len(rows)
        shown = rows[params["offset"]:params["offset"] + params["limit"]]
        usable = [r for r in rows if r["status"]["code"] == "available" and r["cost"]["class"] == "free"]
        found.append((not usable, key((usable or rows)[0]), str(group["name"]).lower(),
                      dict({k: v for k, v in group.items() if k != "rows"}, matching=len(rows), offset=params["offset"], rows=shown)))
    found.sort(key=lambda one: one[:3])
    return {"ok": True, "written": built["written"], "base_url": built["base_url"], "counts": built["counts"],
            "take": built["take"], "ide_lanes": built["ide_lanes"], "matching": matching, "params": params, "groups": [one[3] for one in found],
            "providers": [{"id": g["id"], "name": g["name"], "active": g["active"], "count": g["counts"]["total"]}
                          for g in built["groups"]]}
