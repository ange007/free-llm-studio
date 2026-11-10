"""`rigcore.panel.allmodels` - every model as ONE table, a row per MODEL (not per provider row), for the `/providers` page's "Models"
fold (rig-panel-2026-10-20-all-models-view; it replaces the per-card models fold; the per-model shape is the owner's of 2026-10-20).

The rows of one provider are `rigcore.panel.models.provider_models` (the one join of catalogue, learned limits, plan lanes, health and the
written config) with what a person choosing a model for an IDE agent also needs, each one fact from one file:

  config.yaml          the names a client can send as `model` (`models.config_aliases`: an own name, a lane, a link of a lane)
  bench-big.json       the tool-call verdict, `<basket>|<id>`: through the gateway (`tools_ok`) or straight at the provider
  reliability.json     `_latency.deployments[<route>]`: p50, p95 and time to first token
  usage.json           today's calls per model, the provider's own day (`day_label`, `resets_at`), its capacity; `cooldowns.holds`
                       (a provider spent until a reset, one model held after a 429)
  model-limits.json    the model's own learned rpm / rpd / tpm (already in the joined row)
  quality-index.json   the published rating of a model (the key a row's `matched_by` names)

The rows of every provider are then MERGED by the model they are (the catalogue row's `identity.family`, which the core stamps: `identity.model_key`,
the same weights at any provider): one compact row per model carrying its published rating, the lanes it holds and one CHIP per provider that lists it (state now,
whether it is used from there). The page filters and sorts those rows itself; what a chip's popover shows (every fact about the model AT
that provider) is fetched per model, on demand (`detail_of`).

Pure rules over dicts, no I/O and no `_legacy_panel`: the host's loader is `rigcore.panel.providers.dash_all_models`. A missing field
is "unknown" and never an error; a price that is not known is not "free"; no provider and no model is named here - lanes, names,
tool-call requirements and every limit come from the data handed in. No key, no key name and no address is ever written into a row.
"""
import calendar
import re
import time

import rigcore.panel.allowance as _allowance
import rigcore.panel.models as _models

LANE_RANK = {"own": 0, "link": 1, "lane": 2}        # which name to hand a client first: a name of its own, then one link, then a lane
TAKE_THEN = 3                                       # how many of a lane's next available models the "take now" box names after the one leading it
LAST_RESORT = ("last", "strong_last")               # a paid lane setting that lets the gateway use a priced model only after the free ones
# The lanes a CLIENT (an IDE agent) is told to call: docs/research/2026-10-22-client-access-belongs-to-the-core-design.md section 3.1 (clients get
# these four; never `plan`, `review`, the judges, `bulk`, `condense`, `lead`, `last-chance`, `plan-paid`). This is the ONE place the panel names them,
# until the core publishes the role (`guard.json` `lane_roles.lanes{lane: {client}}`, section 3.2): `client_lanes` then reads that and this list goes.
CLIENT_LANES = ("interactive", "code", "strong", "reasoning", "fast")
ALIASES_SHOWN = 6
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
    (`{name, kind}`, and `lane` for a link: an own name first, then one link of a lane, a lane last - a lane's own name asks the gateway to pick within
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
    names_out = [dict({"name": f["name"], "kind": f["kind"]}, **({"lane": f["lane"]} if f["kind"] == "link" else {})) for f in found]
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


REFUSAL_DAYS = 7                                      # a refusal older than this is not held against a route (the route is tried again)
REFUSAL_HTTP = {"401": "auth", "402": "payment", "403": "entitlement", "404": "gone", "410": "gone"}      # health-kind of a 4xx that names access
REFUSAL_KINDS = ("entitlement", "payment", "auth", "gone")                                         # model-health's own classes of such a refusal
_HTTP = re.compile(r"^\s*HTTP\s+(\d{3})\b\s*(.*)", re.S)


def _stamp(text):
    """Epoch seconds of a `YYYY-MM-DD HH:MM` stamp a bench or probe row carries (read as UTC), else None."""
    try:
        return calendar.timegm(time.strptime(str(text or "")[:16], "%Y-%m-%d %H:%M"))
    except ValueError:
        return None


def _reason_text(text):
    """What a provider said, cut short and with the JSON scaffolding of an error body taken off."""
    said = re.sub(r"[{}\[\]\"]|\\n", " ", str(text or ""))
    said = re.sub(r"\s+", " ", re.sub(r"\b(error|message|type|code)\s*:", " ", said)).strip()
    return said[:140]


def refusal_of(bench, health, probe, now, health_at=None):
    """`{http, kind, why, at, source}` when the gateway's OWN records hold a recent refusal of this route, else None - a 4xx that names access,
    tier, payment or "not served" (REFUSAL_HTTP): the direct call the verify made (`bench-big.json` `tools_direct_note` / `big_error`, dated),
    the probe (`probe.json` `error`, `ts`), or the failures the log classed `entitlement`, `payment`, `auth` or `gone` (`health.json`
    `kinds_24h`), none of them answered. "Recent" is REFUSAL_DAYS. A later success clears it: the route answered through the gateway
    (`ok_24h`; a gateway verdict of `tools_ok` dated after the refusal). Nothing here parses the planner's output."""
    bench, health, probe = (x if isinstance(x, dict) else {} for x in (bench, health, probe))
    horizon, found = now - REFUSAL_DAYS * 86400, []
    for field in ("tools_direct_note", "big_error"):
        hit = _HTTP.match(str(bench.get(field) or ""))
        at = _stamp(bench.get("tools_direct_when") if field == "tools_direct_note" else None) or _stamp(bench.get("when"))
        if hit and hit.group(1) in REFUSAL_HTTP and at and at >= horizon:
            found.append({"http": int(hit.group(1)), "kind": REFUSAL_HTTP[hit.group(1)], "why": _reason_text(hit.group(2)), "at": at, "source": "verify"})
    hit = _HTTP.match(str(probe.get("error") or ""))
    if hit and probe.get("ok") is False and hit.group(1) in REFUSAL_HTTP and _num(probe.get("ts")) and probe["ts"] >= horizon:
        found.append({"http": int(hit.group(1)), "kind": REFUSAL_HTTP[hit.group(1)], "why": _reason_text(hit.group(2)), "at": int(probe["ts"]), "source": "probe"})
    kinds = {k: v for k, v in (health.get("kinds_24h") or {}).items() if k in REFUSAL_KINDS and _num(v) and v > 0}
    if kinds and not health.get("ok_24h") and _num(health_at) and health_at >= horizon:
        kind = max(kinds, key=kinds.get)
        found.append({"http": None, "kind": kind, "why": "", "at": int(health_at), "source": "log"})
    if not found:
        return None
    best = max(found, key=lambda one: one["at"])
    answered = bench.get("tools_ok") is True and (_stamp(bench.get("tools_when")) or 0) > best["at"]
    return None if answered or health.get("ok_24h") else best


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


def paid_setting(prow):
    """Where the provider's PRICED models may be used (the lane setting's `paid`: `all`, `strong_last`, `last` or `off`; the gateway's
    `lane_policy`, read by `lane_setting`). A card that carries no setting is not blocked."""
    value = (((prow or {}).get("lanes_setting") or {}).get("paid") or {}).get("value")
    return value if value else ("off" if (prow or {}).get("paid_on") is False else "all")


def cost_of(joined, prow=None):
    """`{class, free, from, price, paid}`: `free` | `priced` | `prepaid` (a subscription's model) | `unknown` (no price anywhere: the lane policy counts
    it as priced); `paid` is the provider's paid lane setting for a class that is not free (None for a free model)."""
    free, source = joined.get("free"), joined.get("free_from")
    cls = "prepaid" if source == "prepaid" else "free" if free is True else "priced" if free is False else "unknown"
    return {"class": cls, "free": free, "from": source, "price": joined.get("price"), "paid": None if cls == "free" else paid_setting(prow)}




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


def spent_holds(spent, cost_class):
    """True when a spent provider's window holds a row of this price class (`cost_of`): the gateway's own rule (`quota_state.scope`, read by `allowance.reading` from
    providers-state.json `spent_scope`): a window of money or of a paid budget (`paid`) holds the priced and prepaid rows and not the free ones - a call that costs
    nothing does not move a meter of money; a free band (`free`) holds the free rows only; any other window, or none said, holds the whole provider."""
    scope = (spent or {}).get("scope")
    return cost_class == "free" if scope == "free" else cost_class != "free" if scope == "paid" else True


def status_of(joined, catalog_row, prow, spent, held, now, refusal=None):
    """`{code, until, reason}`: what the GATEWAY can do with this model now. `available`; `held` (this model, after a 429, until `until`);
    `spent` (the provider's allowance, until `until`, for the rows its window holds - `spent_holds`: a window of money leaves a free id available; `reason.code` `paced` when only today's pace stops it, `quota` also when the owner's daily
    money ceiling is reached: the gateway holds the account until 00:00 UTC); `paid_off` (a priced model, or one of unknown price, at a provider whose
    paid lane setting is `off`: no lane takes it, nothing returns by itself); or `refused` - by the plan (`plan_unavailable`), the catalogue
    (`deprecated`), or the provider's own state (`provider`: its chip's reason, worded as the card words it; `excluded`: the plan's reason for
    leaving it out), or the route's own refusal (`route_refused`: a recent 4xx the gateway recorded, `refusal_of`). A priced model where the
    setting allows it in some lane (`all`, `strong_last`, `last`) is judged like a free one."""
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
    if refusal:                                   # the gateway's own record: this route was refused lately (see `refusal_of`), whatever the settings say
        return out("refused", reason={"code": "route_refused", "vars": refusal})
    if cost_of(joined, prow)["paid"] == "off":
        return out("paid_off", reason={"code": "paid_off", "vars": {}})
    if spent and spent_holds(spent, cost_of(joined, prow)["class"]):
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


def _names_of(item, basket, generic=()):
    """Every name the gateway may file a provider's holds under: its id, its allowance basket, its former names and its route
    prefixes - except a generic word (`generic`, `carried_registry.generic_words`), which names no provider."""
    words = [str(item.get(k) or "").strip().strip("/") for k in ("route_prefix", "prefix")]
    return [n for n in dict.fromkeys([str(item.get("id") or ""), str(basket or ""), *(str(a) for a in item.get("aliases") or ()), *words])
            if n and n not in generic]


_MOVING = " (moving alias)"
_BASE_OF = ("model-plan quantization-variants: base ", "model-plan near key ")
_LOWEST_OF = "model-plan quantization-variants: lowest of "


def _alnum(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def index_key(matched_by):
    """The quality-index key a row's `matched_by` names, as `(key, kind)`: kind `key` (a key of the index), `variants` (one of several keys the planner took for one
    model in several precisions: `key` is the first), `family` (the match was to another snapshot of the line) or `(None, None)`. That is a RATING fact (which
    published figure the row answers to), not an identity: who a model is comes from the stamp (`ident_of`)."""
    text = str(matched_by or "").strip()
    if text.endswith(_MOVING):
        text = text[:-len(_MOVING)]
    for head in _BASE_OF:
        if text.startswith(head):
            return text[len(head):].strip(), "key"
    if text.startswith(_LOWEST_OF):
        return text[len(_LOWEST_OF):].split(",")[0].strip(), "variants"
    if "=" in text:
        return text.split("=", 1)[1].strip(), "key"
    if "~" in text:
        tail = text.split("~", 1)[1]
        return (tail.split("+", 1)[0], "key") if "+" in tail else (tail, "family")
    return None, None


def ident_of(catalog_row, mid):
    """`{k, name, key, kind, as}` of one row: `k` the merge key and `name` what a table calls it - the `identity.family` and `identity.name` the core stamped on the
    catalogue row (`catalogue_stamp`); a row with no stamp (written before the stamp, not yet re-stamped) is its own model, by its lower-case id. `key`, `kind`
    and `as` say which published rating the row answers to (`index_key`, the catalogue's `matched_as`)."""
    row = catalog_row or {}
    stamp = row.get("identity") if isinstance(row.get("identity"), dict) else {}
    key, kind = index_key(row.get("matched_by"))
    return {"k": str(stamp.get("family") or str(mid).lower()), "name": str(stamp.get("name") or str(mid).lower()),
            "key": key if key and _alnum(key) else None, "kind": kind if key and _alnum(key) else None, "as": row.get("matched_as")}


def display_name(names):
    """The name of a merged model: the most common name of its rows, the shortest among equals, then the first in the alphabet."""
    count = {}
    for name in names:
        count[name] = count.get(name, 0) + 1
    return sorted(count, key=lambda n: (-count[n], len(n), n))[0] if count else ""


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
    health = {_tail(k.split("|", 1)[1]): v for k, v in (ctx.get("health") or {}).items() if k.startswith(str(basket) + "|") and isinstance(v, dict)}
    rows = []
    for joined in answer["models"]:
        mid = joined["id"]
        alias, lanes = alias_view(placed.get(mid) or placed_tails.get(_tail(mid)) or [], ctx["kinds"], ctx["required"])
        limits = limits_of(joined.get("limits"))
        rows.append({
            "id": mid, "provider": item.get("id"), "rating": _rating(joined), "cost": cost_of(joined, prow),
            "context": joined.get("context"), "max_output": joined.get("max_output"),
            "tools": tools_of(joined.get("tools"), ctx["bench"].get("%s|%s" % (basket, mid))),
            "limits": limits, "limits_source": joined.get("limits_source"),
            "use": use_of(usage_row, mid, limits["rpd"], (usage_row or {}).get("resets_at")),
            "status": status_of(joined, raw.get(mid), prow, spent, held, now, refusal_of(
                (ctx.get("bench") or {}).get("%s|%s" % (basket, mid)), health.get(_tail(mid)), (ctx.get("probe") or {}).get("%s|%s" % (basket, mid)),
                now, ctx.get("health_at"))),
            "latency": latency_of([w + "/" + mid for w in words], ctx["latency"], ctx["owners"]),
            "lanes": lanes, "alias": alias, "in_use": bool(alias["call_as"]),
            "ident": ident_of(raw.get(mid), mid),
        })
    return rows, spent


def provider_header(prow, item, rows, spent, usage_row):
    """One provider's header, drawn on its chips: its state, its limits (documented, counted by the gateway) and its own day. `rows` is
    kept (internal: the merge and the "take now" box read it; it never leaves in the table's answer)."""
    usage_row = usage_row or {}
    excluded = prow.get("excluded") if isinstance(prow.get("excluded"), dict) else None
    chip = prow.get("chip")
    active = bool(prow.get("enabled")) and chip != "gaveup" and not spent and (excluded or {}).get("code") != "paused"
    documented = {k: (v[:240] if isinstance(v, str) else v) for k, v in (item.get("limits") or {}).items()
                  if _num(v) is not None or isinstance(v, str)}
    return {
        "id": item.get("id"), "name": prow.get("name") or item.get("id"), "chip": chip, "active": active, "enabled": bool(prow.get("enabled")),
        "paid_on": bool(prow.get("paid_on")), "spent": spent,
        "limits": {"documented": documented, "rpm": usage_row.get("rpm"), "request_cap": usage_row.get("request_cap"),
                   "day_capacity": usage_row.get("day_capacity"), "percent": usage_row.get("percent"),
                   "calls": usage_row.get("calls"), "failed": usage_row.get("failed")},
        "day": {"label": usage_row.get("day_label"), "resets_at": usage_row.get("resets_at"), "zone": usage_row.get("day_zone")},
        "rows": rows,
    }


def _score(row):
    """What the "take now" box ranks by: the coding rating (it is an IDE agent's work), else the overall one."""
    rating = row["rating"]
    return rating["coding"] if rating["coding"] is not None else rating["overall"]


def _slim(names, row):
    """One model of the "take now" box. It carries no `alias`: the box names the LANE to call, never the link that reaches the model."""
    return {"provider": row["provider"], "provider_name": names.get(row["provider"], row["provider"]), "id": row["id"], "rating": row["rating"],
            "cost": row["cost"], "tools": row["tools"], "latency": row["latency"], "status": row["status"], "use": row["use"],
            "context": row["context"], "score": _score(row)}


def grade_of(row):
    """What the gateway may do with an AVAILABLE row, as the rank it is taken in: 0 a free model, 1 a priced one the provider's paid setting allows
    in every lane (`all`), 2 a priced one allowed only as a last resort (`last`, `strong_last`)."""
    paid = row["cost"].get("paid")
    return 0 if paid is None else 2 if paid in LAST_RESORT else 1


def client_lanes(roles):
    """The set of lanes a client may be told to call: from the role data the core publishes (`guard.json` `lane_roles`: `lanes{lane: {client}}`,
    `client` `agent`, `think`, `quick` or `no`) once it carries any, else CLIENT_LANES."""
    lanes = (roles or {}).get("lanes") if isinstance(roles, dict) else None
    if isinstance(lanes, dict) and any(isinstance(v, dict) and "client" in v for v in lanes.values()):
        return {name for name, v in lanes.items() if isinstance(v, dict) and v.get("client") not in (None, "", "no")}
    return set(CLIENT_LANES)


def _fits(row, lane):
    """Whether a lane's model may be called the model leading it NOW: the chip's own `available` (a priced model counts only where the provider's
    paid lane setting allows it, not past its money ceiling and with no recent refusal of the route), rated, and tool calls measured OK where the
    lane requires them (a lane that does not still leaves out a model whose tool calls FAILED)."""
    tools = row["tools"]["code"]
    return (row["status"]["code"] == "available" and _score(row) is not None
            and (tools == "ok" if lane["tools_required"] else tools != "failing"))


def take_now(groups, lanes):
    """What to take now, lane first: `[{lane, links, tools_required, now, then}]` for every lane a client is to call (`ide_lanes` `client`) that
    has a model usable at all. `now` is the model that leads the lane now - the first of its chain (head, then `fb1`, `fb2`...: the order the
    gateway falls back in) that `_fits` - and `then` the next TAKE_THEN models of it that fit, a model once (the same model through two links
    or two providers is one). The names to call are the lanes, whose head the gateway picks and whose tail it falls back along; no link name
    (`-fbN`) is in the answer. Lanes that require tool calls come first, then the better-rated model leading it. The models carry `cost.paid`,
    which the page marks with `$`."""
    names = {g["id"]: g["name"] for g in groups}
    out = []
    for lane in lanes:
        if not lane["client"]:
            continue
        seen, usable = set(), []
        for row in lane["chain"]:
            if _fits(row, lane) and row["ident"]["k"] not in seen:
                seen.add(row["ident"]["k"])
                usable.append(_slim(names, row))
        if usable:
            out.append({"lane": lane["alias"], "links": lane["links"], "tools_required": lane["tools_required"], "now": usable[0],
                        "then": [{k: m[k] for k in ("provider", "provider_name", "id", "score", "cost")} for m in usable[1:1 + TAKE_THEN]]})
    out.sort(key=lambda one: (not one["tools_required"], -one["now"]["score"], one["lane"]))
    return out


def _chain_order(item):
    """A lane's models in the order the gateway tries them: its head, then `fb1`, `fb2`..."""
    pos = item[0]
    return 0 if pos == "head" else int(pos[2:]) if pos[2:].isdigit() else 10 ** 6


def ide_lanes(aliases, owner_of, index, required, clients=()):
    """The lanes a client can name as `model` so the gateway picks the head and falls back by itself:
    `[{alias, links, tools_required, client, head: {provider, id, rating, tools} | None, chain}]`. `client` says the lane is one a client is told to
    call (`clients`: `client_lanes`); `chain` is the rows of the lane's models in the order the gateway falls back through them (internal: the
    "take now" box reads it, `public_lanes` takes it off). Client lanes come first, those that require tool calls (the policy's
    `require_tool_calls`) first among them, then the better-coding-rated head. `owner_of(entry)` gives `(provider, model id)` of a config
    entry, `index(provider, id)` its row."""
    lanes = {}
    for entry in aliases:
        if entry["kind"] == "own":
            continue
        one = lanes.setdefault(entry["lane"], {"alias": entry["lane"], "links": 0, "head": None, "chain": []})
        one["links"] += 1
        owner = owner_of(entry)
        row = index(*owner) if owner else None
        if row:
            one["chain"].append((entry["pos"], row))
            if entry["kind"] == "lane" and one["head"] is None:
                one["head"] = {"provider": row["provider"], "id": row["id"], "rating": row["rating"], "tools": row["tools"]["code"]}
    out = list(lanes.values())
    for one in out:
        one["tools_required"] = one["alias"] in required
        one["client"] = one["alias"] in clients
        one["chain"] = [row for _, row in sorted(one["chain"], key=_chain_order)]

    def best(one):
        rating = (one["head"] or {}).get("rating") or {}
        return -(rating["coding"] if rating.get("coding") is not None else rating.get("overall") or 0)
    out.sort(key=lambda one: (not one["client"], not one["tools_required"], best(one), one["alias"]))
    return out


def public_lanes(lanes):
    """The lanes as the answer carries them: without the internal `chain`."""
    return [{k: v for k, v in one.items() if k != "chain"} for one in lanes]


def build_providers(providers, ctx, now):
    """The provider headers (each with its enriched `rows`) of every provider that has models, in the registry's order, and the
    lookup `ide_lanes` needs."""
    aliases = ctx["aliases"]
    deps = [{"lane": e["alias"], "route": e["route"], "api_base": e["api_base"]} for e in aliases]
    names = {e["alias"] for e in aliases}
    placed, owners = {}, {}
    for one in providers:
        item = one["item"]
        placed[item["id"]] = _models.lanes_by_model(item, deps, names, ctx.get("generic") or ())
        words = [w for w in (str(item.get(k) or "").strip().strip("/") for k in ("route_prefix", "prefix")) if w]
        for row in one["answer"]["models"]:
            for route in {w + "/" + row["id"] for w in words}:
                owners[route] = owners.get(route, 0) + 1
    ctx = dict(ctx, kinds=kinds_of(aliases), placed=placed, owners=owners, required=set(ctx["required"]))
    groups, by_provider = [], {}
    for one in providers:
        item, prow = one["item"], one["prow"]
        basket = prow.get("allowance") or item.get("id")
        hold = holds_for(ctx["holds"], _names_of(item, basket, ctx.get("generic") or ()))
        rows, spent = provider_rows(prow, item, one["answer"], one["catalog"], ctx, hold, now)
        if rows:
            groups.append(provider_header(prow, item, rows, spent, ctx["usage_rows"].get(basket)))
            by_provider[item["id"]] = ({r["id"]: r for r in rows}, {_tail(r["id"]): r for r in rows})

    def owner_of(entry):
        for one in providers:
            for mid in _models.lanes_by_model(one["item"], [{"lane": entry["alias"], "route": entry["route"], "api_base": entry["api_base"]}],
                                              {entry["alias"]}, ctx.get("generic") or ()):
                return one["item"]["id"], mid
        return None

    def index(provider, mid):
        exact, tails = by_provider.get(provider, ({}, {}))
        return exact.get(mid) or tails.get(_tail(mid))

    return groups, ide_lanes(aliases, owner_of, index, ctx["required"], client_lanes(ctx.get("roles")))


# ---------------------------------------------------------------- one model across providers
STATE_RANK = {"available": 0, "held": 1, "spent": 2, "paid_off": 3, "refused": 4}
STATE_CODE = {"available": "a", "held": "h", "spent": "s", "paid_off": "o", "refused": "r"}
TOOLS_RANK = {"ok": 3, "claimed": 2, "unmeasured": 1, "failing": 0}
TOOLS_CODE = {"ok": "o", "claimed": "c", "unmeasured": "u", "failing": "f"}
COST_CODE = {"free": "f", "priced": "p", "prepaid": "p", "unknown": "u"}        # a subscription's model is of the priced class
COST_RANK = {"f": 0, "p": 1, "u": 2}


def chip_of(index, rows):
    """One provider's chip for one model, from the provider's rows of it (`rows`: usually one; a provider that lists the model under
    several ids, `x` and `x:free`, is still one chip). `p` the provider's place in the answer's `providers`, `s` the best status now of
    its rows - what the gateway can do with the model there now (`a` available, `h` held, `s` spent, `o` priced and the provider's paid lane
    setting is off, `r` refused - also a route the gateway's own records show refused lately) - and `u` when it returns, `z` on an available
    chip that is available only through a priced row (1 the provider's paid setting is `all`, 2 only as a last resort), `c` the cheapest price class of the ids that make the chip
    usable (`f` free, `p` priced or prepaid, `u` unknown: the page marks every chip that is not `f` with `$`; an available free id beats a spent priced one, so the chip
    shows no `$`; a free id that is spent does not make an available priced one free), `m` the limits those ids' 429s named (`rpm`, `rpd`, `tpm`, `at`, `how`; absent when none), `t` the best tool-call verdict (`o` ok, `c` claimed, `u` not measured, `f` failing); `w` is set when
    it is USED from this provider (in a lane or under a gateway name), `a` when a gateway name reaches it, `n` how many ids it has."""
    best = min(rows, key=lambda r: STATE_RANK[r["status"]["code"]])
    code = best["status"]["code"]
    usable = [r for r in rows if r["status"]["code"] == code]        # the ids that make the chip what it is: the free one that is available, not the priced one that is spent
    untils = [r["status"]["until"] for r in usable if r["status"].get("until")]
    cheapest = min(usable, key=lambda r: COST_RANK[COST_CODE.get(r["cost"]["class"], "u")])
    chip = {"p": index, "s": STATE_CODE[code], "c": COST_CODE.get(cheapest["cost"]["class"], "u"),
            "t": TOOLS_CODE[max((r["tools"]["code"] for r in rows), key=TOOLS_RANK.get)]}
    if untils:
        chip["u"] = min(untils)
    learned = {key: cheapest["limits"].get(key) for key in ("rpm", "rpd", "tpm") if _num(cheapest["limits"].get(key)) is not None}
    if learned:
        source = cheapest.get("limits_source") or {}
        chip["m"] = dict(learned, at=_num(source.get("at")), how=source.get("how"))      # the limits that id's own 429s named: the chip's tooltip says them and where they came from
    if code == "available":
        grade = min(grade_of(r) for r in rows if r["status"]["code"] == "available")
        if grade:
            chip["z"] = grade                      # available only through a priced row: 1 the paid setting is `all`, 2 a last resort (see `grade_of`)
    if any(r["in_use"] for r in rows):
        chip["w"] = 1
    if any(r["alias"]["call_as"] for r in rows):
        chip["a"] = 1
    if len(rows) > 1:
        chip["n"] = len(rows)
    return chip


def published_rating(rows, index):
    """`{overall, coding, coding_imputed, source}` for a merged model: the planner's own published rating. When the rows were matched
    exactly to a key of the quality index, that key's row is the rating (the catalogue keeps a copy per provider, written at different
    times, which is why providers disagree by a point or two); else the best-evidenced catalogue row: an exact match over a family one, a
    curated source over another, the figure most rows agree on, then the higher one."""
    keys = {}
    for r in rows:
        ident = r["ident"]
        if ident["key"] and ident["kind"] == "key" and ident["as"] == "exact":
            keys[ident["key"]] = keys.get(ident["key"], 0) + 1
    whole = rows[0]["ident"]["k"]
    for key in sorted(keys, key=lambda k: (_alnum(k) != _alnum(whole), -keys[k], k)):      # the unquantized key (the one that IS the identity) first
        entry = (index or {}).get(key)
        if isinstance(entry, dict) and _num(entry.get("overall")) is not None:
            return {"overall": _round(entry["overall"]), "coding": _round(entry.get("coding")),
                    "coding_imputed": "coding" in (entry.get("imputed") or []), "source": "index"}
    rated = [r for r in rows if r["rating"]["overall"] is not None or r["rating"]["coding"] is not None]
    if not rated:
        return {"overall": None, "coding": None, "coding_imputed": False, "source": None}
    seen = {}
    for r in rated:
        seen[r["rating"]["overall"]] = seen.get(r["rating"]["overall"], 0) + 1
    best = min(rated, key=lambda r: (r["ident"]["as"] != "exact", r["rating"]["source"] != "benchlm", -seen[r["rating"]["overall"]],
                                     -(r["rating"]["overall"] or 0), r["provider"]))
    rating = best["rating"]
    return {"overall": rating["overall"], "coding": rating["coding"], "coding_imputed": rating["coding_imputed"], "source": rating["source"]}


def held_lanes(rows):
    """Every `[lane, pos]` (`head` or `fb<n>`) the model holds through any provider, a lane's head first."""
    found = []
    for r in rows:
        for lane in r["lanes"]:
            pair = [lane["lane"], lane["pos"]]
            if pair not in found:
                found.append(pair)
    found.sort(key=lambda p: (p[0], p[1] != "head", int(p[1][2:]) if p[1][2:].isdigit() else 0))
    return found


DETAIL_KEYS = ("id", "cost", "context", "max_output", "tools", "limits", "limits_source", "use", "status", "latency", "lanes", "alias", "in_use")


def merge(groups, index):
    """`(models, detail)`: the providers' rows merged by the model they are (`ident_of`: the stamped `identity.family`). `models` are the table's compact rows -
    `k` the identity, `n` the canonical name, `o` the overall and `c` the coding rating (published, see `published_rating`; `ci` set when
    the coding figure is an estimate), `x` the largest context any provider gives, `t` the best tool-call verdict (see `chip_of`), `l` the
    lanes it holds, `p` the chips, one per provider that lists it. `detail` maps `k` to what a chip's popover shows: for each provider
    its rows (the provider's own id of the model and every fact about it AT that provider)."""
    by_ident = {}
    for gi, group in enumerate(groups):
        for row in group["rows"]:
            by_ident.setdefault(row["ident"]["k"], {}).setdefault(gi, []).append(row)
    models, detail = [], {}
    for ident, per in by_ident.items():
        rows = [r for gi in sorted(per) for r in per[gi]]
        rating = published_rating(rows, index)
        chips = sorted((chip_of(gi, per[gi]) for gi in per), key=lambda c: (c["s"] != "a", not c.get("w"), c["p"]))
        contexts = [r["context"] for r in rows if _num(r["context"])]
        model = {"k": ident, "n": display_name([r["ident"]["name"] for r in rows]),
                 "o": rating["overall"], "c": rating["coding"], "x": max(contexts) if contexts else None,
                 "t": TOOLS_CODE[max((r["tools"]["code"] for r in rows), key=TOOLS_RANK.get)], "l": held_lanes(rows), "p": chips}
        if rating["coding_imputed"] and rating["coding"] is not None:
            model["ci"] = 1
        models.append(model)
        detail[ident] = {"k": ident, "n": model["n"], "providers": [
            {"p": gi, "rows": [{key: r[key] for key in DETAIL_KEYS} for r in per[gi]]} for gi in sorted(per)]}
    models.sort(key=default_key)
    return models, detail


def default_key(model):
    """The table's default order, in tiers: free and usable now (available at one provider or more, through a free row); paid and usable now
    through a provider that allows paid in every lane; paid usable only as a last resort; usable after a reset (held or spent somewhere); then
    the rest (paid and off, or refused). Inside each, by coding rating, descending (a model with none after the rated), then by overall rating,
    then by name."""
    now = [c.get("z", 0) for c in model["p"] if c["s"] == "a"]
    states = {c["s"] for c in model["p"]}
    tier = min(now) if now else 3 if states & {"h", "s"} else 4
    return (tier, model["c"] is None, -(model["c"] or 0), model["o"] is None, -(model["o"] or 0), model["n"], model["k"])


def build_table(providers, ctx, now=None):
    """The whole table: `{providers, models, detail, take, ide_lanes, counts, base_url, written}`.

    `providers`: `[{prow, item, answer, catalog}]` - the `/providers` row (`dash_providers`), the registry entry, `provider_models`
    for it and its raw catalogue rows. `ctx`: `aliases` (`models.config_aliases`), `bench` (bench-big.json), `latency`
    (`reliability.json` `_latency.deployments`), `usage_rows` ({basket: usage.json allowance row}), `holds` (`allowance.holds_of`),
    `required` (the lanes the policy wants tool calls on), `index` (the quality index: published ratings and quantization variants),
    `roles` (guard.json `lane_roles`, when the core publishes it: which lanes a client may call, see `client_lanes`),
    `base_url` (where a client sends its requests; no key)."""
    now = time.time() if now is None else now
    groups, lanes = build_providers(providers, ctx, now)
    models, detail = merge(groups, ctx.get("index"))
    place = {}
    for model in models:
        for chip in model["p"]:
            place[chip["p"]] = place.get(chip["p"], 0) + 1
    heads = [{k: v for k, v in g.items() if k != "rows"} for g in groups]
    for index, head in enumerate(heads):
        head["count"] = place.get(index, 0)
    return {"providers": heads, "models": models, "detail": detail, "take": take_now(groups, lanes), "ide_lanes": public_lanes(lanes),
            "counts": {"models": len(models), "rows": sum(len(g["rows"]) for g in groups), "providers": len(groups),
                       "available": sum(1 for m in models if any(c["s"] == "a" for c in m["p"])),
                       "exposed": sum(1 for m in models if any(c.get("a") for c in m["p"])),
                       "merged": sum(1 for m in models if len(m["p"]) > 1)},
            "base_url": ctx["base_url"], "written": now}


# ---------------------------------------------------------------- what the page asks for


def table(built):
    """The answer of `GET /api/dash/models`: the compact rows of every model (already in the default order; the page filters and
    sorts them itself, so a filter costs no request), the provider headers the chips point at, the "take now" box and the IDE lanes."""
    return {"ok": True, "written": built["written"], "base_url": built["base_url"], "counts": built["counts"], "take": built["take"],
            "ide_lanes": built["ide_lanes"], "providers": built["providers"], "models": built["models"]}


def detail_of(built, key):
    """The answer of `GET /api/dash/models?model=<k>`: one model's rows at every provider that lists it (what a chip's popover
    shows), or None when no model has that identity."""
    one = built["detail"].get(str(key or ""))
    return dict(one, ok=True) if one else None
