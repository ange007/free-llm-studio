# -*- coding: utf-8 -*-
"""Divide the account's allowance by measured demand, not by head count.

Dividing equally was the wrong correction. Measured over 24 hours, with the health checker excluded:

    model_group        calls/day   per minute
    reasoning-fb1           5797         4.03
    reasoning               1576         1.09
    plan                    1124         0.78
    code                     730         0.51
    review                   238         0.17
    bulk / fast          27 / 25         0.02
    smart-reserve, gemma-or, omni, laguna, north-code, super-or, ...   9 each   0.01

Every standalone deployment gets **nine calls a day** - those are probes. Counting each of them as an
equal consumer gave Google's 15 a minute out as `1` to seventeen deployments, so the four lanes that
actually carry rooms got one request a minute each while thirteen probe entries held the rest.

The other half of the mistake was reading `rpm` as a reservation. It is a *ceiling*: LiteLLM's pre-call
check skips a deployment that has spent its own minute. Ceilings may be over-subscribed, because the
probe entries never spend theirs - what must not exceed the account is the sum over the consumers that
are actually busy.

So the allowance is handed out in proportion to each consumer's measured traffic, with a floor of one a
minute so a by-name probe still works and a ceiling of the account's own rate. For Google that is
`plan 7, code 5, review 1` - 13 of the 15 to the three lanes that spend it - and 1 to each probe entry.
A lane's demand is its whole chain: `reasoning` and `reasoning-fb1` are the same consumer measured in two
places, which is why the fallback's 5,797 calls count towards the lane and not towards a stranger.
"""
import ast
import io

TOOL = "/usr/local/bin/model-plan"
text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")

start = text.find("def share_account_rates(cfg, pol, plan):")
end = text.find("\ndef twin_first(")
assert start > 0 and end > start, "share_account_rates is not where it was left"

BODY = '''def share_account_rates(cfg, pol, plan):
    """Hand each provider's documented per-minute allowance to the consumers in proportion to their traffic.

    `provider_rpm` is what the *account* may send. Written whole onto every deployment of that provider it
    told the router it could send 149 a minute to Google against a documented 15, and 440 to NIM against
    40 - so the limit was learnt from 429s instead of respected, and the lanes flapped between `ok` and
    `dead HTTP 429` all evening.

    Divided equally it was just as wrong in the other direction: measured over a day, a standalone
    deployment takes nine calls (a probe) while `reasoning` takes 7,395 across its chain - so an equal
    share gave thirteen probe entries thirteen of Google's fifteen.

    `rpm` is a ceiling and not a reservation, so the shares may be over-subscribed: what must stay inside
    the account is the sum over the consumers that are busy, and the idle ones never spend their minute.
    Each consumer therefore gets its measured fraction, floored at 1 so a by-name call still works and
    capped at the account's own rate. A lane is one consumer including its fallbacks - `reasoning` and
    `reasoning-fb1` are the same traffic seen at two positions. A per-model limit from the policy is left
    untouched: that one is a statement about the model, and it is already the tighter number.
    """
    doc_rpm = pol.get("provider_rpm") or {}
    doc_tpm = pol.get("provider_tpm") or {}
    if not doc_rpm and not doc_tpm:
        return
    lanes = set(plan or {})
    usage = load_usage()

    def demand(name):
        """Calls a day for this consumer: a lane counts its whole chain, a deployment counts itself."""
        total = 0
        for alias, calls in (usage or {}).items():
            if not isinstance(calls, int):
                continue                                  # `_raw` keeps the whole document
            alias = str(alias)
            if alias == name or (name in lanes and re.match(r"^%s-fb\\d+$" % re.escape(name), alias)):
                total += calls
        return total

    def documented(params):
        # `baskets_of_entry` is the resolver the deny filter already trusts: it knows that two providers
        # share the openrouter/ prefix and that llm7 is openai/ with its own address.
        for name in sorted(baskets_of_entry(params, pol)):
            if name in doc_rpm or name in doc_tpm:
                return name
        return ""

    # {provider: {consumer: [params, ...]}} - one consumer may hold several deployments (a chain).
    fleet = {}
    for item in cfg.get("model_list") or []:
        params = item.get("litellm_params") or {}
        provider = documented(params)
        if not provider:
            continue
        name = str(item.get("model_name") or "")
        who = re.sub(r"-fb\\d+$", "", name)
        if who not in lanes:
            who = name
        fleet.setdefault(provider, {}).setdefault(who, []).append(params)

    for provider, consumers in sorted(fleet.items()):
        weights = {who: max(0, demand(who)) for who in consumers}
        total = sum(weights.values())
        shares = {}
        for who, deployments in consumers.items():
            for params in deployments:
                bare = str(params.get("model") or "").split("/")[-1]
                if provider in doc_rpm and not any(rule in bare for rule in (pol.get("model_rpm") or {})):
                    allowance = int(doc_rpm[provider])
                    if total > 0:
                        want = int(allowance * weights[who] / float(total))
                    else:
                        want = allowance // max(1, len(consumers))
                    want = max(1, min(allowance, want))
                    params["rpm"] = want
                    shares[who] = want
                if provider in doc_tpm and not any(rule in bare for rule in (pol.get("model_tpm") or {})):
                    allowance = int(doc_tpm[provider])
                    if total > 0:
                        want = int(allowance * weights[who] / float(total))
                    else:
                        want = allowance // max(1, len(consumers))
                    params["tpm"] = max(1000, min(allowance, want))
        if not shares or provider not in doc_rpm:
            continue
        busy = sorted(((who, rpm) for who, rpm in shares.items() if weights.get(who)),
                      key=lambda row: -row[1])[:6]
        quiet = len(shares) - len([1 for who in shares if weights.get(who)])
        print("   %s: %s rpm for the account -> %s%s"
              % (provider, doc_rpm[provider],
                 ", ".join("%s %d" % row for row in busy) or "nothing measured",
                 (", and 1 each to %d entry(s) with no traffic" % quiet) if quiet else ""))

'''
text = text[:start] + BODY + text[end + 1:]
ast.parse(text)
io.open(TOOL + ".bak-bydemand", "w", encoding="utf-8").write(io.open(TOOL, encoding="utf-8").read())
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  the allowance follows measured demand, floored at one a minute")
