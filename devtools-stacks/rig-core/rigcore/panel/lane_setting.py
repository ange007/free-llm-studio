"""`rigcore.panel.lane_setting` - the panel's reader of the policy's lane setting (rig-panel-2026-10-06): where a provider's FREE models and
its PRICED models may be used, one value per price class.

The gateway's `lane_policy.py` is the one reader on its host; the panel host does not carry it, so this module reads the same file by the
same rules and must stay equal to it (tests/test_lane_setting_parity.py feeds both the same policy):

    lanes:
      <basket>:
        free: all | strong_last | last | off
        paid: ...
        order: 2                                  # place among the strong-lane / last-chance providers
        owner_set: {free: false, paid: true}      # a class a PERSON chose; a recommendation never replaces it

An unquoted `off` is YAML 1.1's False and `on` is True: False is `off`, True is `all`. A provider the block does not name is read from the
three older blocks (`paid:`, `lead:`, `last_chance:`), so a policy can migrate one provider at a time.

`lane_view` answers what one card needs - the value, who set it and what the rig recommends - and nothing here names a provider.
"""
VALUES = ("all", "strong_last", "last", "off")
KINDS = ("free", "paid")


def norm(found):
    """A class value as `VALUES` spells it, else None: False is `off`, True is `all`."""
    if found is False:
        return "off"
    if found is True:
        return "all"
    return found if found in VALUES else None


def marks_of(policy, key):
    """`{basket: order}` for the providers one old block marks on; `order` None for a bare flag. False/null/0 is off and absent."""
    out = {}
    raw = (policy or {}).get(key) or {}
    if not isinstance(raw, dict):
        return out
    for basket, value in raw.items():
        if isinstance(value, dict):
            if value.get("on") is False:
                continue
            value = value.get("order", True)
        if value is False or value is None or value == 0:
            continue
        out[str(basket)] = None if value is True else (int(value) if str(value).isdigit() else None)
    return out


def lanes_block(policy):
    """`{basket: settings}` of the policy's `lanes:` block ({} when it has none or it is not a mapping)."""
    raw = (policy or {}).get("lanes") if isinstance(policy, dict) else None
    return {str(b): c for b, c in raw.items() if isinstance(c, dict)} if isinstance(raw, dict) else {}


def explicit(policy, names):
    """The `lanes:` entry of the account `names` (its allowance basket and registry id: either spelling) names, else None."""
    lanes = lanes_block(policy)
    for basket, cfg in lanes.items():
        if basket in names:
            return cfg
    return None


def derived(policy, names, kind):
    """What a provider the policy does not name in `lanes:` is set to, read from the old blocks (the gateway's `lane_policy.derived`)."""
    mark = ("strong_last" if names & set(marks_of(policy, "lead")) else "last" if names & set(marks_of(policy, "last_chance")) else None)
    if kind == "paid":
        on = any(bool(v) for b, v in ((policy or {}).get("paid") or {}).items() if str(b) in names)
        return (mark or "all") if on else "off"
    split = bool(getattr(names, "split", False))    # an account with a free daily band keeps it in the room lanes
    return mark if mark and not split else "all"


def setting(policy, names, kind):
    """The value of class `kind` for the account `names`: `lanes:` where it names the account, else the old blocks."""
    cfg = explicit(policy, names)
    if cfg is not None:
        found = norm(cfg.get(kind))
        if found is not None:
            return found
        return "all" if kind == "free" else "off"          # a class nobody set: free models are usable, an unpriced one is paid
    return derived(policy, names, kind)


def order_of(policy, names):
    """The place among the strong-lane / last-chance providers: `lanes:` `order`, else the old blocks' (last chance first). None for none."""
    cfg = explicit(policy, names)
    if cfg is not None:
        raw = cfg.get("order")
        return int(raw) if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else None
    for key in ("last_chance", "lead"):
        found = marks_of(policy, key)
        for name in names:
            if found.get(name):
                return found[name]
    return None


class Names(set):
    """The names of one account, and whether it has a free daily band beside its paid balance (`split`: the registry's quota meters say
    so - the gateway's `provider_map.free_band`). The old blocks' rule for a split account rides along with the names it is about."""
    split = False


def names_of(item):
    """The names a registry entry may be filed under: its allowance basket, its id and its former names (`aliases`)."""
    item = item or {}
    found = Names(str(n) for n in (item.get("allowance"), item.get("id"), *(item.get("aliases") or ())) if n)
    meters = (((item.get("adapter") or {}).get("quota") or {}).get("meters") or [])
    found.split = any(isinstance(m, dict) and m.get("free_only") for m in meters)
    return found


def lane_view(policy, item, recommended=None):
    """`{named, order, free, paid, last_chance, lead}` for one registry entry.

    `free` / `paid` are `{value, owner_set, recommended, differs}`: the value in force, whether a person chose it (`owner_set`), what the
    rig recommends (`recommended`, the gateway's `lane_policy.recommend_for` as providers-state.json publishes it) and whether that is
    another value. `named` is True when `lanes:` names the account (False: read from the old blocks). `last_chance` / `lead` are the old views derived (either class `last`/`strong_last`;
    either `strong_last`) - what the usage lines and the lane list still ask - never stored."""
    names = names_of(item)
    cfg = explicit(policy, names)
    owner = cfg.get("owner_set") if isinstance((cfg or {}).get("owner_set"), dict) else {}
    out = {"named": cfg is not None, "order": order_of(policy, names)}
    for kind in KINDS:
        value = setting(policy, names, kind)
        rec = (recommended or {}).get(kind)
        out[kind] = {"value": value, "owner_set": bool(owner.get(kind)), "recommended": rec,
                     "differs": bool(rec) and rec != value}
    values = [out[kind]["value"] for kind in KINDS]
    out["last_chance"] = any(v in ("last", "strong_last") for v in values)
    out["lead"] = "strong_last" in values
    return out
