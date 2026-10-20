"""`rigcore.panel.allowance` - whether a provider's allowance is spent or partly held, from the files the gateway carries here; ONE answer
for the `/providers` card and the Now page's "Quota and headroom" block (rig-panel-2026-10-06).

Sources, all of them already on the panel host and none of them read by the page:

  providers-state.json  per provider `quota`: `spent`, `spent_until`, `spent_why` - the gateway's own verdict (`quota_gate.spent_now`: a
                        spent window, a 402, a refused balance), with or without a window of its own
  usage.json            `cooldowns.holds.aliases`: per lane alias, one row per deployment `{model, provider, until, why, kind}`; `kind`
                        "spent" is the provider out until its reset, "held" is one MODEL held after a 429 (`holds.json` carried inside
                        the snapshot)
  quota-replan.json     `waiting`: a provider the replanner waits for

A provider is spent when its quota says so (or the holds name it spent, or the replanner waits for it); it is merely PARTLY held when
some of its models are held and it is not spent: the rest still serve. Pure rules over plain dicts, no I/O, no provider named.
"""
import re

import rigcore.panel.provider_state as _state


SCOPES = ("free", "paid")                  # `spent_scope` of providers-state.json `quota` (the gateway's `quota_state.scope`); a missing or other word holds every model of the provider


def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def holds_of(usage, now):
    """`{basket: {"spent": {until, why} | None, "models": {model: {until, why}}}}` from usage.json `cooldowns.holds`: only rows still
    running, a model or provider counted once however many lanes carry it. {} when the snapshot says nothing."""
    holds = ((usage or {}).get("cooldowns") or {}).get("holds") or {}
    out = {}
    for rows in (holds.get("aliases") or {}).values():
        for row in rows or []:
            until = _number((row or {}).get("until"))
            if not until or until <= now or not row.get("provider"):
                continue
            entry = out.setdefault(str(row["provider"]), {"spent": None, "models": {}})
            if row.get("kind") == "spent":
                if not entry["spent"] or until > entry["spent"]["until"]:
                    entry["spent"] = {"until": until, "why": str(row.get("why") or "")}
            else:
                entry["models"].setdefault(str(row.get("model") or "?"), {"until": until, "why": str(row.get("why") or "")})
    return out


def reading(quota, held=None, waiting=None, now=0):
    """`{spent, held}` for one provider: `spent` `{until, why}` (plus `paced: True` when only the day's pace holds it, `scope` `free` or `paid` when the window holds only the free or only the priced models) or None, `held` `{n, first, last, models}` or None.

    `quota` the provider's `quota` of providers-state.json, `held` its entry of `holds_of`, `waiting` its row of quota-replan.json's
    `waiting`. The gateway's own verdict leads; the holds and the replanner only fill what it does not say. `held` counts the models held
    NOW (a provider that is spent has them all held by that: they are not counted again)."""
    held = held or {}
    until = _state.quota_spent_until({"quota": quota}, now)
    spent = {"until": until, "why": str((quota or {}).get("spent_why") or "")} if until else None
    if spent and (quota or {}).get("spent_kind") == "paced":
        spent["paced"] = True                    # held by today's share of a longer window, which itself still has room
    if spent and (quota or {}).get("spent_scope") in SCOPES:
        spent["scope"] = quota["spent_scope"]          # which models the spent window holds out: `free` (a free band), `paid` (money: a free model is not held), else all
    if not spent and held.get("spent"):
        spent = held["spent"]
    if not spent and _number((waiting or {}).get("until")) and waiting["until"] > now:
        spent = {"until": waiting["until"], "why": ""}
    models = held.get("models") or {}
    stops = sorted(float(m["until"]) for m in models.values())
    partly = None if spent or not stops else {"n": len(stops), "first": stops[0], "last": stops[-1],
                                              "models": sorted(models)[:6]}
    return {"spent": spent, "held": partly}


def accounts_of(state, registry=None):
    """`{name: {"id", "name"}}`: every name one account goes by (its registry id, its allowance basket and its former names: `nvidia_nim`
    and `nim`) to the basket it is listed under (the name the quota state and the plan use, so a window keeps its key) and the
    name it is shown by. The registry (`providers-registry.json`, the entries' `id`, `allowance`, `name`) leads; providers-state.json's
    `basket` per id fills what it does not carry. A name no source knows is its own account (the caller's default), so nothing is
    ever merged on a guess."""
    out = {}
    for item in (registry or {}).get("providers") or []:
        if isinstance(item, dict) and item.get("id"):
            one = {"id": str(item.get("allowance") or item["id"]), "name": str(item.get("name") or item["id"])}
            for name in (item["id"], item.get("allowance"), *(item.get("aliases") or ())):
                if name:
                    out.setdefault(str(name), one)
    for key, row in (state or {}).items():
        if isinstance(row, dict) and row.get("basket"):
            basket = str(row["basket"])
            one = out.get(str(key)) or out.get(basket) or {"id": basket, "name": str(key)}
            out.setdefault(str(key), one)
            out.setdefault(basket, one)
    return out


def _merge_holds(rows):
    """One `holds_of` entry from several (one account filed under two names): the later spent verdict, every held model."""
    out = {"spent": None, "models": {}}
    for row in rows:
        if row.get("spent") and (not out["spent"] or row["spent"]["until"] > out["spent"]["until"]):
            out["spent"] = row["spent"]
        for model, got in (row.get("models") or {}).items():
            out["models"].setdefault(model, got)
    return out


def _spent_quota(rows):
    """The quota to read among those of one account: the one that says spent, else the first there is."""
    rows = [row for row in rows if isinstance(row, dict)]
    return next((row for row in rows if row.get("spent")), rows[0] if rows else None)


def _later(rows):
    return max(rows, key=lambda row: _number((row or {}).get("until")) or 0) if rows else None


MONEY_CEILING = "daily money ceiling"     # the kind of the window quota-watch writes for the owner's `paid_daily_usd` (core: quota-watch MONEY_KIND)
PAYMENT = re.compile(r"\b402\b|payment|billing|insufficient")


def reason_of(spent, windows):
    """Why a spent account is spent, as a code the page words: `paced` (NOT spent: today's share of a longer window is used and the
    window has room - the gateway's own field, `spent.paced`; the page reads the day's figures off the window), `payment` (HTTP 402,
    a payment method or a balance - the owner's to fix), `window` (a counted window is at its limit: the page reads used, limit and
    unit off it), `ceiling` (the owner's daily money ceiling for the account is reached: the page reads used and limit off the window), `credit` (a dollar balance is spent) or `other` (nothing to build a sentence from: the page shows the gateway's own
    words)."""
    why = str((spent or {}).get("why") or "").lower()
    binding = [w for w in windows if w.get("binding")]
    if (spent or {}).get("paced"):
        return "paced"
    if PAYMENT.search(why):
        return "payment"
    if any(w.get("unit") not in ("usd", "%") and w.get("limit") for w in binding):
        return "window"
    if any(w.get("kind") == MONEY_CEILING for w in binding):
        return "ceiling"
    if any(w.get("unit") == "usd" for w in binding):
        return "credit"
    return "other"


def blocks(windows, state, usage, replan, now, registry=None):
    """The Now page's quota block: `[{provider, name, spent, reason, held, windows: [row]}]`, the spent providers first.

    `windows` the flat rows of `now.quotas` (one per window of quota-state.json, in the window's own unit), `state` providers-state.json's
    `providers`, `usage` the usage snapshot, `replan` quota-replan.json, `registry` providers-registry.json. ONE entry per account: the
    quota state files a window under the allowance basket, the gateway's holds under the registry id (`nim`, `nvidia_nim`), and
    `accounts_of` knows they are one - the entry is listed under the basket (the name its windows are keyed by), shown by the registry's name, its windows merged. Every provider that
    is spent is listed, with its reason and return time, even when no window of it exists. A spent provider's binding windows (the ones at
    their limit) keep their level; every other window of it is `dim` and never green - a rolling window at 0 % beside a monthly one at
    100 % is not a reserve."""
    accounts = accounts_of(state, registry)
    shown = {info["id"]: info["name"] for info in accounts.values()}

    def one(name):
        return accounts.get(str(name), {"id": str(name)})["id"]

    held_by, quotas_by, waiting_by, rows_by = {}, {}, {}, {}
    for name, got in holds_of(usage, now).items():
        held_by.setdefault(one(name), []).append(got)
    for key, row in (state or {}).items():
        if isinstance(row, dict) and isinstance(row.get("quota"), dict):
            quotas_by.setdefault(one(row.get("basket") or key), []).append(row["quota"])
    for name, row in ((replan or {}).get("waiting") or {}).items():
        waiting_by.setdefault(one(name), []).append(row)
    for row in windows:
        if row.get("key") != "waiting":
            rows_by.setdefault(one(row["provider"]), []).append(row)
    entries = []
    for name in sorted(set(rows_by) | set(quotas_by) | set(held_by) | set(waiting_by)):
        got = reading(_spent_quota(quotas_by.get(name, [])), _merge_holds(held_by[name]) if name in held_by else None,
                      _later(waiting_by.get(name, [])), now)
        rows, seen = [], set()
        for r in rows_by.get(name, []):
            if r.get("kind") not in seen:
                seen.add(r.get("kind"))
                rows.append(dict(r))
        if not rows and not got["spent"]:
            continue
        if got["spent"] and got["spent"].get("paced"):
            for r in rows:                      # the day's pause spends nothing: every window keeps its own level, the paced one leads
                r["binding"] = bool(r.get("paced"))
        elif got["spent"]:
            for r in rows:
                r["binding"] = r.get("level") == "down"
                if not r["binding"]:
                    r["level"], r["dim"] = "dim", True
        entries.append({"provider": name, "name": shown.get(name) or name, "spent": got["spent"],
                        "reason": reason_of(got["spent"], rows) if got["spent"] else None, "held": got["held"], "windows": rows})
    entries.sort(key=lambda e: (not e["spent"], e["provider"]))
    return entries
