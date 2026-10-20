# -*- coding: utf-8 -*-
"""rig-model-63, second experiment: N concurrent rooms against a real multi-link fallback chain.

The first experiment (`rig-model-63-concurrency.py`, lane `flash-3`) deliberately used a single,
isolated `rpm: 1` deployment with no fallback chain - clean for isolating the gate's own wait
mechanics, but it is not what a real lane looks like, and it cannot honestly show "no rise in
RateLimitError share at higher N": a single deployment can serve exactly one caller per 60s no
matter how many ask, gate or no gate, so N=4 against it is mathematically guaranteed to fail 3 of 4
every round. That is a fact about the lane, not about the gate, and reporting only that experiment
would misrepresent what the acceptance line is actually asking about - which is how a *lane with a
real fallback chain* (the shape every actual agent lane has) behaves under N concurrent rooms.

`cheap` is the lane here: `cheap -> gemma26 -> flash-lite -> flash-lite-31`
(`router_settings.fallbacks`, checked live against today's `config.yaml`), four links, each declaring
exactly `rpm: 1` - four total slots per minute across the chain if the router spreads load across it,
which `enable_pre_call_checks` plus this gate's own `chain_has_budget` (walk the whole chain, not just
the head) both do. `cheap` is nobody's fallback target (grepped: it appears only at its own
definition and as a fallback *source*), so saturating it does not disturb any other lane.

N=4 is chosen deliberately to equal the chain's total declared capacity (four rpm:1 links) - the
direct, honest analogue of "the room limit raised from 2 to 4": if four concurrent rooms exactly
fill four independent one-per-minute slots, the fair expectation (fallbacks working, gate backing
them up for the sliver of timing that does not line up) is that RateLimitError share does *not* rise
between N=2 and N=4. Whether it actually holds is what this measures, not asserts.

Same mechanism as the first experiment: temporary `/key/generate` keys aliased `room-<8hex>-...`
(the exact shape `rpm_gate.ROOM_KEY` and `room_keys.py` use), fired at the same instant via a thread
pool, deleted before the next round. Rounds are spaced 75s apart - > the 60s rpm-cache ttl each link
uses (`router.py::_update_usage`) - so each round starts against a chain with a clean minute, not one
still recovering from the previous round.

## 2026-09-15 extension: N=16 was never enough to tell a rise from noise

Three prior sessions ran this exact script at 8 rounds (4xN=2, 4xN=4 - 8 and 16 calls respectively)
and got 0%/6.25%, then 0%/12.5%. Each time the finding was honestly flagged as "one or two failures
in sixteen, within plausible noise" - correct, because it is: a 95% CI on 2/16 spans roughly 2%-40%.
Rather than draw a conclusion from another N=16 sample, `ROUNDS` below is widened to 25 rounds (5
paired N=2/N=4 rounds for continuity with prior sessions' pattern, then 15 more N=4 rounds back to
back, per this task's own instruction to not just repeat N=16) - N=2: 10 calls this run, N=4: 80
calls this run. Combined with the three prior sessions' own numbers (N=2: 24 calls/0 failures, N=4:
48 calls/3 failures) that gives a pooled N=2 of 34 calls and a pooled N=4 of 128 calls, enough to tell
a real single-digit-percent rise from sampling noise. As always, cross-check the result against
`LiteLLM_SpendLogs` directly (`status = 'failure'`, `error_class`) rather than this script's own
`error_class_of()`, which a prior session found undercounts (it does not recognise the plain-text
`{"error":{"message":"No deployments available for selected model."...}}` body litellm returns for
`RouterRateLimitErrorBasic` in this exact failure mode).
"""
import concurrent.futures
import json
import random
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:4000"
LANE = "cheap"
TASK_TAG = "rig-model-63-chain"
ROUNDS = [4] * 10                                    # part 2: resume - rounds 0-14 of the original 25
ROUND_GAP_S = 75                                     # already ran clean before the gateway's residual
                                                      # shutdown-race killed round 15's own key-generate
                                                      # call outright (4x 5s retries, ~20s, was not enough
                                                      # to bridge two restarts 4.5 min apart) - resumed here
                                                      # as its own run with more retry budget (below),
                                                      # continuing the N=4 back-to-back block. Round-index
                                                      # numbering restarts at 0 for this part; aliases stay
                                                      # unique via the random 8-hex prefix, no collision risk.


def master_key():
    for line in open("/etc/litellm/.env", encoding="utf-8"):
        if line.startswith("LITELLM_MASTER_KEY="):
            return line.split("=", 1)[1].strip().strip("'\"")
    raise SystemExit("no LITELLM_MASTER_KEY in /etc/litellm/.env")


def call(path, key, body=None, timeout=90):
    data = json.dumps(body).encode()
    request = urllib.request.Request(BASE + path, data=data, method="POST",
                                     headers={"Authorization": "Bearer " + key,
                                              "Content-Type": "application/json"})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = raw[:300].decode("utf-8", "replace")
            return int((time.monotonic() - started) * 1000), response.status, parsed
    except urllib.error.HTTPError as error:
        body_text = error.read()[:300].decode("utf-8", "replace")
        return int((time.monotonic() - started) * 1000), error.code, body_text
    except Exception as error:                        # noqa: BLE001 - a failure is a result here
        return int((time.monotonic() - started) * 1000), 0, str(error)[:300]


def error_class_of(status, note):
    if status == 200:
        return "ok"
    text = note if isinstance(note, str) else json.dumps(note)
    for cls in ("RouterRateLimitErrorBasic", "RouterRateLimitError", "RateLimitError"):
        if cls in text:
            return cls
    return "other(%d)" % status


def ask(root, alias, key, n):
    ms, status, note = call("/v1/chat/completions", key,
                            {"model": LANE, "messages": [{"role": "user", "content": "hi"}],
                             "max_tokens": 4, "temperature": 0})
    cls = error_class_of(status, note)
    text = note if isinstance(note, str) else json.dumps(note)
    print("  round n=%d  %-42s %6d ms  %3d  %-24s %s" % (n, alias, ms, status, cls, text[:90]))
    return {"alias": alias, "n": n, "ms": ms, "status": status, "class": cls}


def make_key_with_retry(root, alias, tries=10, gap_s=6):
    """/key/generate is administrative, not the measured call - retrying it a few times across the
    known, bounded (~15s) residual shutdown-race window (see rig-model-63's own status history) does
    not affect the integrity of any measured latency or classification below, which only ever comes
    from the /v1/chat/completions call itself. A run this much longer than the original 8-round script
    would otherwise die on one transient connection-refused and lose the whole session's sample."""
    last = None
    for attempt in range(tries):
        _, status, made = call("/key/generate", root,
                                {"key_alias": alias, "max_budget": 0.02, "rpm_limit": 60,
                                 "metadata": {"why": "rig-model-63 chain concurrency measurement"}})
        if status == 200 and isinstance(made, dict):
            return made["key"]
        last = (status, made)
        print("  /key/generate retry %d/%d for %s: %s %s" % (attempt + 1, tries, alias, status, made))
        time.sleep(gap_s)
    raise SystemExit("could not make temporary key %s after %d tries: %s" % (alias, tries, last))


def run_round(root, n, round_index):
    aliases = ["room-%08x-%s-n%d-r%d" % (random.getrandbits(32), TASK_TAG, n, round_index)
               for _ in range(n)]
    keys = []
    for alias in aliases:
        keys.append((alias, make_key_with_retry(root, alias)))
    print("round %d: n=%d, keys made: %s" % (round_index, n, [a for a, _ in keys]))
    try:
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=n) as pool:
            futures = [pool.submit(ask, root, alias, key, n) for alias, key in keys]
            for future in concurrent.futures.as_completed(futures):
                results.append(future.result())
        return results
    finally:
        call("/key/delete", root, {"keys": [key for _, key in keys]})


def percentile(values, fraction):
    if not values:
        return 0
    values = sorted(values)
    index = int(round(fraction * (len(values) - 1)))
    return values[max(0, min(index, len(values) - 1))]


def main():
    root = master_key()
    all_results = []
    for round_index, n in enumerate(ROUNDS):
        all_results.extend(run_round(root, n, round_index))
        if round_index < len(ROUNDS) - 1:
            print("... sleeping %ds before the next round (rpm window clears) ..." % ROUND_GAP_S)
            time.sleep(ROUND_GAP_S)

    print("\n=== summary, client-observed ===")
    for n in sorted(set(ROUNDS)):
        group = [r for r in all_results if r["n"] == n]
        total = len(group)
        rl = [r for r in group if r["class"] in ("RateLimitError", "RouterRateLimitError",
                                                  "RouterRateLimitErrorBasic")]
        waits = sorted(r["ms"] for r in group)
        share = 100.0 * len(rl) / total if total else 0.0
        print("n=%d: %d calls, %d rate-limit-class (%.1f%%), latency p50 %d ms p95 %d ms"
              % (n, total, len(rl), share, percentile(waits, 0.50), percentile(waits, 0.95)))

    print("\naliases used this run (for the follow-up LiteLLM_SpendLogs query):")
    for r in all_results:
        print(" ", r["alias"])


if __name__ == "__main__":
    main()
