# -*- coding: utf-8 -*-
"""`model-bootstrap` put all 18 deployments on one provider and both agent lanes on a paid router.

Measured on LXC 127 with **seven** real provider keys present (`rig-repo-05`, fourth pass):

    18 deployments, provider counts: {'openrouter': 18}
    reasoning  openrouter/auto-beta          code  openrouter/auto
    code lane, a real tool-call request:
      402 "This request requires more credits, or fewer max_tokens. You requested up to 16384
           tokens, but can only afford 0."

Reproduced here offline against the live catalogue on 109, by importing the tool's own
`candidates()` rather than re-implementing it, with the same seven baskets allowed:

    pool 47 (tools + 32k window)
     0  openrouter-free  openrouter/auto-beta                  ctx=2000000  q=0.0
     1  openrouter-free  openrouter/auto                       ctx=2000000  q=0.0
     2  openrouter-free  thinkingmachines/inkling:free         ctx=1048576  q=60.0
    ... 14 of the first 14 rows are the same basket ...
    deployments by basket: {"openrouter-free": 18}   distinct providers: 1 of 7 possible

Three independent defects produce that, all three in `model-bootstrap` itself.

**1. "a free provider first" was never implemented.** The docstring says it; the sort key is
`(not tools, -context, -quality)` and has no price term at all. `free` in the catalogue is a
property of the *basket*, not of the model - every row in `openrouter-free` carries `free: true`,
including OpenRouter's meta-routers, whose own claim is the sentinel

    "price_claimed": {"completion": "-1", "prompt": "-1"}        openrouter/auto, auto-beta, ...
    "price_claimed": {"completion": "0",  "prompt": "0"}         every real :free model

`-1` is "whatever the model I pick costs". This rig's standing rule is that an unpriced model is
not a free one, so those are now read as not-free and set aside while anything claiming zero is
available. They reached `reasoning` and `code` only because they claim a 2 M window and the sort's
first real term is `-context`.

**2. The lane rotation shifts by one row, not by one provider.** `pool[index:] + pool[:index]`
with `index` 0..5 gives "a different head per lane", which is what its comment claims - but drawn
from a run of fourteen rows that are all one aggregator, a different head is the same provider
every time, and every `-fb1`/`-fb2` behind it too. A fallback on its head's own provider is not a
fallback. The pool is now interleaved by basket before the lanes are cut from it, and a lane's
chain takes each step from a provider it has not used yet.

**3. It read a tool-calling field that four of the seven providers never write** - and this, not
the rotation, is why the concentration was total rather than merely uneven. `candidates()` asked
for `tools_claimed or tools_ok`. `tools_ok` is a key of `bench.json` and does not occur in
`model-catalog.json` at all; `tools_claimed` is written by two baskets. Counted on the live
catalogue, models with a >=32k window:

    basket           n    tool_call  tools_claimed   reaching the pool
    nim              82      26          0                 0
    google           40      24          0                 0
    groq             14       5          0                 0
    ollama            4       4          0                 0
    mistral          46      27         35                26
    openrouter-free  27      19         21                21

So on a rig with seven keys the bootstrap had **two** providers to choose between, and no amount of
spreading could have used the other five. `tool_call` is the same kind of evidence - `model-catalog`
fills it from models.dev and LiteLLM's price table (`supports_function_calling`), both claims, which
is this tool's whole contract - so it is now read too. With that, the same seven-key rig plans

    deployments by basket: {google 3, groq 3, mistral 3, nim 3, ollama 3, openrouter-free 3}
    distinct providers: 6 of 7            (cerebras claims tool calling for none of its three)

One consequence had to be handled rather than discovered later: `configured()` adds `ollama`
unconditionally because "local needs no key". No ollama row had ever reached the pool, so that was
never tested by a lane; now it would take a sixth of every fresh host's deployments and point them
at a daemon that is not installed. `configured()` now asks whether one is listening.

None of the three changes touches when the tool writes (still only with no config present, or `--force`), what
it writes (the same `model_list`/`fallbacks`/alias shape), or the YAML re-read that refuses to leave
something unparseable behind.
"""
import argparse
import ast
import io
import os
import sys

GUARD = "def price_rank("
SLUG = ".bak-bootstrap-spreads-and-pays-nothing"


# ---------------------------------------------------------------- the new code, in one block
HELPERS = '''
OLLAMA_BASE = os.environ.get("OLLAMA_API_BASE", "http://127.0.0.1:11434")


def ollama_listening():
    """Is there a local ollama at all? Bounded, and a failure of any kind means no."""
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(OLLAMA_BASE + "/api/tags", timeout=2) as answer:
            return 200 <= getattr(answer, "status", 200) < 300
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def price_rank(item):
    """0 the provider claims nothing, 1 nothing is claimed either way, 2 it costs or might cost.

    `free` in the catalogue is the *basket's* property, not the model's: every row in
    `openrouter-free` carries `free: true`, meta-routers included. Their own price claim is the
    sentinel `-1` - "whatever the model I pick costs" - and this rig's rule is that an unpriced
    model is not a free one, so `-1`, a price we cannot parse and a real number all rank 2.
    A basket that claims no price at all (NIM, Cerebras) keeps the catalogue's `free` flag.
    """
    claim = item.get("price_claimed")
    claimed = []
    if isinstance(claim, dict):
        for key in ("prompt", "completion", "input", "output"):
            if key in claim:
                claimed.append(claim[key])
    if claimed:
        numbers = []
        for value in claimed:
            try:
                numbers.append(float(value))
            except (TypeError, ValueError):
                return 2                      # a shape we cannot read is not a price of zero
        if any(number < 0 for number in numbers):
            return 2                          # the `-1` sentinel: priced by whatever it routes to
        return 0 if all(number == 0 for number in numbers) else 2
    for key in ("price_in", "price_out"):
        value = item.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return 2
    return 0 if item.get("free") else 1


def spread_by_provider(pool):
    """The same rows, interleaved one per basket, strongest basket first.

    `pool` arrives sorted, so the first row seen for a basket is that basket's best and the order
    baskets are first seen is the order of their bests. Draining them round-robin keeps the
    strongest model at the front while making every following position a different provider.
    """
    order, buckets = [], {}
    for row in pool:
        if row["basket"] not in buckets:
            buckets[row["basket"]] = []
            order.append(row["basket"])
        buckets[row["basket"]].append(row)
    out = []
    while any(buckets[basket] for basket in order):
        for basket in order:
            if buckets[basket]:
                out.append(buckets[basket].pop(0))
    return out


def chain_for(spread, start):
    """A head and up to PER_LANE-1 fallbacks, each from a provider the chain has not used yet.

    A fallback on its head's own provider is not a fallback - that provider's bad hour, or its
    empty account, answers at every position. On a rig with fewer providers than PER_LANE a second
    model on the same provider is still worth more than no fallback, so that is the second pass
    rather than the first.
    """
    if not spread:
        return []
    size = len(spread)
    chain = [spread[start % size]]
    used = {chain[0]["basket"]}
    for step in range(1, size):
        if len(chain) >= PER_LANE:
            break
        row = spread[(start + step) % size]
        if row["basket"] in used:
            continue
        chain.append(row)
        used.add(row["basket"])
    for step in range(1, size):
        if len(chain) >= PER_LANE:
            break
        row = spread[(start + step) % size]
        if not any(row is seen for seen in chain):
            chain.append(row)
    return chain[:PER_LANE]


'''

ROW_OLD = '''                "tools": bool(item.get("tools_claimed") or item.get("tools_ok")),
                "quality": float(item.get("quality") or 0),
            })'''
ROW_NEW = '''                # `tools_ok` is a key of bench.json and appears nowhere in model-catalog.json;
                # `tools_claimed` is written by only two of the seven baskets a keyed rig has.
                # Counted on the live catalogue: nim 0 of 82, google 0 of 40, groq 0 of 14,
                # ollama 0 of 4 - against mistral 35 of 46 and openrouter-free 21 of 27. Those
                # four carry the same kind of claim under `tool_call`, which `model-catalog` fills
                # from models.dev and LiteLLM's price table (`supports_function_calling`), so
                # reading only `tools_claimed` hid 56 tool-capable models and left this tool two
                # providers to choose between however well it spread them.
                "tools": bool(item.get("tools_claimed") or item.get("tools_ok")
                              or item.get("tool_call")),
                "quality": float(item.get("quality") or 0),
                "price": price_rank(item),
            })'''

CONF_OLD = '''    out.add("ollama")                                             # local needs no key
    return out'''
CONF_NEW = '''    # Local needs no key, but it does need to be running - and until `candidates()` below learned to
    # read `tool_call`, no ollama row reached the pool at all, so this was never tested by a lane.
    # On a fresh host ollama is not installed at all, and a lane pointed at a daemon that is not
    # there is a dead lane the gateway still advertises. One bounded connect decides it.
    if ollama_listening():
        out.add("ollama")
    else:
        say("  ollama does not answer on %s - its models are left out" % OLLAMA_BASE)
    return out'''

SORT_OLD = '''    rows.sort(key=lambda row: (not row["tools"], -(row["context"] or 0), -row["quality"]))'''
SORT_NEW = '''    # Price leads the key now. It was absent entirely, which is how a paid meta-router claiming a
    # 2 M window - the largest number in the catalogue - became the head of the `reasoning` lane on
    # a host whose account had no credit, and answered 402 to the first thing the panel dispatched.
    rows.sort(key=lambda row: (row["price"], not row["tools"], -(row["context"] or 0),
                               -row["quality"]))'''

POOL_OLD = '''    with_tools = [row for row in rows if row["tools"] and row["context"] >= MIN_CONTEXT]
    big = [row for row in rows if row["context"] >= MIN_CONTEXT]
    pool = with_tools or big or rows
    say("  %d claim tools and a %dk window; using %d of them"
        % (len(with_tools), MIN_CONTEXT // 1000, len(pool)))
'''
POOL_NEW = '''    with_tools = [row for row in rows if row["tools"] and row["context"] >= MIN_CONTEXT]
    free_tools = [row for row in with_tools if row["price"] == 0]
    big = [row for row in rows if row["context"] >= MIN_CONTEXT]
    pool = free_tools or with_tools or big or rows
    say("  %d claim tools and a %dk window; using %d of them"
        % (len(with_tools), MIN_CONTEXT // 1000, len(pool)))
    set_aside = [row for row in with_tools if row["price"] != 0]
    if free_tools and set_aside:
        names = sorted({row["id"] for row in set_aside})
        say("  %d set aside because the provider does not claim a price of zero: %s%s"
            % (len(set_aside), ", ".join(names[:4]), " ..." if len(names) > 4 else ""))
    elif not free_tools:
        say("  [!!] nothing here claims a price of zero - these lanes may cost money or answer 402")

    # Interleaved by provider before the lanes are cut, so `reasoning` keeps the strongest model
    # and every position after it belongs to somebody else.
    spread = spread_by_provider(pool)
'''

LANE_OLD = '''    entries, fallbacks = [], []
    for index, (alias, why) in enumerate(LANES):
        # Give each lane a different head where there are enough candidates, so one provider's bad hour does
        # not stop everything - the same reason `model-plan` round-robins by provider.
        chosen = (pool[index:] + pool[:index])[:PER_LANE]
        if not chosen:
            continue
        entries.append(entry(chosen[0], alias))
        chain = []
        for position, row in enumerate(chosen[1:], start=1):
            name = "%s-fb%d" % (alias, position)
            entries.append(entry(row, name))
            chain.append(name)
        if chain:
            fallbacks.append({alias: chain})
        say("  %-10s %-52s %s" % (alias, chosen[0]["id"][:52], why))
'''
LANE_NEW = '''    entries, fallbacks, placed = [], [], []
    for index, (alias, why) in enumerate(LANES):
        # Give each lane a different *provider* where there is one, so one provider's bad hour - or
        # its empty account - does not stop everything. Shifting the pool by one row did not do
        # that: on a catalogue where one aggregator supplies the widest windows, all six lanes and
        # all twelve fallbacks landed on it.
        chosen = chain_for(spread, index)
        if not chosen:
            continue
        entries.append(entry(chosen[0], alias))
        placed.extend(chosen)
        chain = []
        for position, row in enumerate(chosen[1:], start=1):
            name = "%s-fb%d" % (alias, position)
            entries.append(entry(row, name))
            chain.append(name)
        if chain:
            fallbacks.append({alias: chain})
        say("  %-10s %-16s %-44s %s" % (alias, chosen[0]["basket"][:16], chosen[0]["id"][:44], why))

    tally = {}
    for row in placed:
        tally[row["basket"]] = tally.get(row["basket"], 0) + 1
    say("  %d deployment(s) across %d provider(s): %s"
        % (len(placed), len(tally),
           ", ".join("%s %d" % (basket, n) for basket, n in sorted(tally.items()))))
'''

DOC_OLD = '''by what the provider itself claims - a context window big enough for an agent step, tools advertised, and a
free provider first - as `model_list` entries with a fallback chain. Nothing here pretends to be a
measurement:'''
DOC_NEW = '''by what the provider itself claims - a context window big enough for an agent step, tools advertised, and a
provider that claims to charge nothing - as `model_list` entries with a fallback chain, spread across as many
providers as there are keys for. Nothing here pretends to be a measurement:'''


def patch(text):
    for old, new in ((DOC_OLD, DOC_NEW), (CONF_OLD, CONF_NEW), (ROW_OLD, ROW_NEW),
                     (SORT_OLD, SORT_NEW), (POOL_OLD, POOL_NEW), (LANE_OLD, LANE_NEW)):
        if old not in text:
            raise SystemExit("  [!!] anchor not found, refusing to guess:\n%s" % old.splitlines()[0])
        text = text.replace(old, new, 1)
    anchor = "def entry(row, alias):"
    if anchor not in text:
        raise SystemExit("  [!!] no `def entry(` to insert the helpers above")
    return text.replace(anchor, HELPERS.lstrip("\n") + anchor, 1)


def write(path, text):
    """Validated, then durable: a half-written model-bootstrap is a host that cannot route at all."""
    ast.parse(text)
    io.open(path + SLUG, "w", encoding="utf-8", newline="").write(
        io.open(path, encoding="utf-8", newline="").read())
    tmp = path + ".tmp-bootstrap-spread"
    handle = io.open(tmp, "w", encoding="utf-8", newline="\n")
    handle.write(text)
    handle.flush()
    os.fsync(handle.fileno())
    handle.close()
    os.replace(tmp, path)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", help="every copy of model-bootstrap to patch")
    args = parser.parse_args()
    changed = 0
    for path in args.paths:
        if not os.path.isfile(path):
            print("  [!!] %s: not here" % path)
            continue
        text = io.open(path, encoding="utf-8", newline="").read()
        if GUARD in text:
            print("  %s: already patched ('%s' present) - skipped" % (path, GUARD))
            continue
        write(path, patch(text))
        print("  %s: patched (backup at %s)" % (path, os.path.basename(path) + SLUG))
        changed += 1
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
