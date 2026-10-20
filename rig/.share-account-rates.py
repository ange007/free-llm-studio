# -*- coding: utf-8 -*-
"""The account's per-minute allowance, divided by the things that actually compete for it.

The first attempt divided a provider's rate by the number of chain positions the plan was about to write.
Measured against the config it produced, that was not enough - it only touches the lane entries, and the
standalone deployments (reachable by name, and spending the same account) kept the whole documented rate:

    provider      deployments   documented   written per entry        sum
    nvidia_nim             21           40   4 and 40                 440
    gemini                 17           15   1, 3, 5, 10, 15, 30      149
    mistral                 8           30   4, 15, 30, 120, 180      364
    groq                    6           30   15 and 30                 60

So the division moves to one place - the whole `model_list`, after the pauses and denies have removed what
they remove - and the unit of division is the **model group**, not the deployment. A chain's head and its
fallbacks are alternatives, not parallel load: `plan` and `plan-fb2` never both carry the lane's traffic,
so they may each hold the lane's share. Every standalone deployment of a provider counts as one further
consumer between them, because that is what a direct call by name is: occasional traffic, not a lane.

Google is the case that motivated this. 15 requests a minute, documented, against `code`, `plan`, `review`
and `plan-paid` all headed by Gemini plus the standalone entries - six consumers, so two a minute each.
That looks small until you notice the alternative: the router currently believes it may send 149 a minute,
learns otherwise from a 429, and `plan` has been flapping between `ok` and `dead HTTP 429` all evening.
With `enable_pre_call_checks` on, a deployment over its own limit is *skipped* and the next link answers -
a fallback instead of a failure.

A per-model limit in the policy is untouched: `model_rpm: {gemini-3.6-flash: 10}` is a statement about the
model, not about the account, and it is already the tighter of the two.
"""
import ast
import io

TOOL = "/usr/local/bin/model-plan"
text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")

# ------------------------------------------------------------- 0. one mechanism, not two: drop the first
OLD = '''    per_model_tpm = tpm is not None
    if tpm is None:'''
if OLD in text:
    text = text.replace(OLD, '''    if tpm is None:''', 1)
OLD = '''    per_model_rpm = rpm is not None
    if rpm is None:
        rpm = (pol.get("provider_rpm") or {}).get(item.get("provider"))
    # A provider limit is the account's, not each deployment's. Written whole onto every deployment it
    # permitted 45 requests a minute against Google's documented 15, and 260 against OpenRouter's 0.69.
    # A per-model limit is a statement about the model and is left alone.
    share = SHARED_RATE_SPLIT.get(str(item.get("provider") or ""), 1)
    if share > 1:
        if rpm and not per_model_rpm:
            rpm = max(1, int(rpm) // share)
        if tpm and not per_model_tpm:
            tpm = max(1000, int(tpm) // share)
    return tpm, rpm'''
if OLD in text:
    text = text.replace(OLD, '''    if rpm is None:
        rpm = (pol.get("provider_rpm") or {}).get(item.get("provider"))
    # The documented rate is written whole here and divided by `share_account_rates` once the whole
    # `model_list` is known - the account's allowance cannot be divided by looking at one entry.
    return tpm, rpm''', 1)
OLD = '''# {provider: how many deployments this plan writes for it}. Filled in `main()` once the chains are known,
# so a provider's per-minute allowance is divided rather than multiplied.
SHARED_RATE_SPLIT = {}


'''
if OLD in text:
    text = text.replace(OLD, "", 1)
OLD = '''    # How many deployments each provider is about to get, so `per_minute_limits` can divide its rate
    # instead of multiplying it. Counted from the chains, before a single entry is built.
    SHARED_RATE_SPLIT.clear()
    for _alias, _chain in (plan or {}).items():
        for _row in _chain or []:
            _provider = str((_row or {}).get("provider") or "")
            if _provider:
                SHARED_RATE_SPLIT[_provider] = SHARED_RATE_SPLIT.get(_provider, 0) + 1
    _shared = {name: count for name, count in SHARED_RATE_SPLIT.items() if count > 1}
    if _shared:
        print("   per-minute allowances split: %s"
              % ", ".join("%s/%d" % (name, count) for name, count in sorted(_shared.items())))

'''
if OLD in text:
    text = text.replace(OLD, "", 1)
assert "SHARED_RATE_SPLIT" not in text, "the first attempt is still in the file"

# ------------------------------------------------------------- 1. the pass
HELPER = '''
def share_account_rates(cfg, pol, plan):
    """Divide each provider's documented per-minute allowance among the model groups that compete for it.

    `provider_rpm` is what the *account* may send. Written whole onto every deployment of that provider it
    told the router it could send 149 a minute to Google against a documented 15, and 440 to NIM against
    40 - so the limit was learnt from 429s instead of respected, and the lanes flapped.

    The unit is the model group. A chain's head and its fallbacks are alternatives, not parallel load, so
    each may hold the lane's share; every standalone deployment counts as one more consumer, because a
    direct call by name is occasional traffic rather than a lane. A per-model limit from the policy is left
    exactly as it is: that one is a statement about the model, and it is already the tighter number.
    """
    doc_rpm = pol.get("provider_rpm") or {}
    doc_tpm = pol.get("provider_tpm") or {}
    if not doc_rpm and not doc_tpm:
        return
    lanes = set(plan or {})
    model_rules = set(pol.get("model_rpm") or {}) | set(pol.get("model_tpm") or {})

    def documented(params):
        # `baskets_of_entry` is the resolver the deny filter already trusts: it knows that two providers
        # share the openrouter/ prefix and that llm7 is openai/ with its own address.
        names = baskets_of_entry(params, pol)
        for name in sorted(names):
            if name in doc_rpm or name in doc_tpm:
                return name
        return ""

    def consumer(alias):
        bare = re.sub(r"-fb\\d+$", "", str(alias or ""))
        return bare if bare in lanes else "(by name)"

    units, rows = {}, []
    for item in cfg.get("model_list") or []:
        params = item.get("litellm_params") or {}
        provider = documented(params)
        if not provider:
            continue
        who = consumer(item.get("model_name"))
        # A standalone deployment is its own consumer; a lane is one consumer however long its chain.
        key = who if who in lanes else "%s:%s" % (who, item.get("model_name"))
        units.setdefault(provider, set()).add(key)
        rows.append((provider, who, params, str(params.get("model") or "").split("/")[-1]))

    changed = {}
    for provider, who, params, bare in rows:
        share = max(1, len(units.get(provider, ())))
        if provider in doc_rpm and not any(rule in bare for rule in (pol.get("model_rpm") or {})):
            want = max(1, int(doc_rpm[provider]) // share)
            if params.get("rpm") != want:
                params["rpm"] = want
                changed.setdefault(provider, set()).add(want)
        if provider in doc_tpm and not any(rule in bare for rule in (pol.get("model_tpm") or {})):
            want = max(1000, int(doc_tpm[provider]) // share)
            if params.get("tpm") != want:
                params["tpm"] = want
    for provider in sorted(units):
        consumers = units[provider]
        share = max(1, len(consumers))
        if share < 2 or provider not in doc_rpm:
            continue
        named = sorted(name for name in consumers if name in lanes)
        print("   %s: %s rpm for the account / %d consumer(s) = %d each%s"
              % (provider, doc_rpm[provider], share, max(1, int(doc_rpm[provider]) // share),
                 (" - lanes " + ", ".join(named)) if named else ""))


'''
assert "def share_account_rates(" not in text, "the pass is already there"
text = text.replace("\ndef twin_first(", HELPER + "\ndef twin_first(", 1)

OLD = '''    cfg.setdefault("router_settings", {})["fallbacks"] = fallbacks

    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)'''
NEW = '''    cfg.setdefault("router_settings", {})["fallbacks"] = fallbacks

    # Last, because it needs the final list: the pauses and the denies have already removed what they
    # remove, and a deployment that is gone is not competing for the allowance.
    share_account_rates(cfg, pol, plan)

    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)'''
assert OLD in text, "the dump point is not as expected"
text = text.replace(OLD, NEW, 1)

ast.parse(text)
io.open(TOOL + ".bak-accountrates", "w", encoding="utf-8").write(io.open(TOOL, encoding="utf-8").read())
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  the account allowance is divided among the model groups that compete for it")
