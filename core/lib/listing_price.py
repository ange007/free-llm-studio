"""What a provider's model listing says a model costs: one reading for every tool that reads a listing (`model-catalog`, `provider-discover`).

Two shapes are in use. A flat `pricing: {prompt, completion}` of per-token figures (OpenRouter prints them as strings), and a
`pricings: {prompt: [tier, ...], completion: [...]}` of tiers, each `{value, unit, currency, conditions?}` - a long-prompt tier carries
`conditions.prompt_tokens.gte`. Both come out as USD per million tokens, or None where the listing states none.
"""
import re

UNIT_TO_MILLION = {"permtokens": 1.0, "permillion": 1.0, "pertokens": 1e6, "pertoken": 1e6, "perktokens": 1e3}


def per_million(value):
    """USD per million tokens from a per-token price printed as a string (`"0.000002"`); None when it printed none."""
    try:
        return None if value in (None, "") else float(value) * 1e6
    except (TypeError, ValueError):
        return None


def _bound(raw):
    """A tier's `gte` as a number: a listing may print it as a string; missing or unreadable is 0."""
    try:
        return float(raw or 0)
    except (TypeError, ValueError):
        return 0.0


def tiered_price(tiers):
    """USD per million tokens out of `pricings.<kind>`. The base tier (lowest `gte`, or none) is the price; a model is free only when
    EVERY tier is zero, so a zero base tier with a paid tier above it is priced at the cheapest paid tier. A tier in a unit that is not
    per token (per second, per count) states no token price and is skipped. None when nothing usable."""
    values = []
    for tier in tiers if isinstance(tiers, list) else []:
        if not isinstance(tier, dict):
            continue
        factor = UNIT_TO_MILLION.get(re.sub(r"[^a-z]", "", str(tier.get("unit") or "").lower()))
        try:
            value = float(tier["value"]) * factor
        except (KeyError, TypeError, ValueError):
            continue
        condition = (tier.get("conditions") or {}).get("prompt_tokens") if isinstance(tier.get("conditions"), dict) else None
        values.append((_bound((condition or {}).get("gte")), value))
    if not values:
        return None
    values.sort()
    paid = [value for _, value in values if value > 0]
    return values[0][1] if values[0][1] or not paid else min(paid)


def listing_prices(item):
    """`(price_in, price_out)` in USD per million tokens as the listing states them, each None when it states none."""
    flat = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
    tiers = item.get("pricings") if isinstance(item.get("pricings"), dict) else {}
    pin, pout = per_million(flat.get("prompt")), per_million(flat.get("completion"))
    if pin is None:
        pin = tiered_price(tiers.get("prompt"))
    if pout is None:
        pout = tiered_price(tiers.get("completion"))
    return pin, pout
