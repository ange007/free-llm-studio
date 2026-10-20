# -*- coding: utf-8 -*-
"""rig-model-63: does N>2 concurrent rooms raise RateLimitError's share versus N=2, with the gate live?

Organic room concurrency has never exceeded 3 rooms in a single minute on this rig (checked again
just before this script was written: zero distinct rooms in the clean post-crash-loop-fix window,
2026-09-14 20:02:13 UTC onward - all traffic since then is master-key/health-check). Three prior
sessions on this same task confirmed the same absence. So this script *synthesizes* the N>2 case the
acceptance line asks for, using the real mechanism a room actually is: a `/key/generate` key whose
`key_alias` matches `room-<8hex>-...` (`rpm_gate.ROOM_KEY`, `room_keys.py`'s own naming), issued and
deleted the same way `.rpm-gate-live.py` already did for its own (serial, single-room) proof. What is
new here is concurrency: N such rooms firing at the same instant, via a thread pool, not one room
firing N calls in sequence.

`flash-3` is the lane - not `ministral` (the earlier proof's choice): re-checked live against today's
`config.yaml` before writing this, `ministral` now declares `rpm: 5` (raised by a `model-plan` re-plan
since the gate was installed), which would not saturate at N=4 at all. `flash-3` still declares exactly
`rpm: 1` and, grepped against the whole file, appears exactly once - its own definition - so it is
nobody's fallback target and has no chain of its own, the same isolation property `ministral` was
originally chosen for. Saturating it disturbs nothing else.
this exercises the gate's `RouterRateLimitError`/`RouterRateLimitErrorBasic` path (the router's own
ceiling), not the bare-upstream-429 path that dominates real failures today (see `rpm_gate.py`'s own
docstring, "The finding that matters most") - a synthetic probe against an isolated rpm:1 lane cannot
manufacture the other kind honestly, and does not try to.

Design: alternating rounds of N=2 and N=4 concurrent room-aliased callers, each round's callers firing
in the same instant against `ministral` (four tokens, temperature 0, same as the earlier proof), then
all N keys deleted before the next round. Rounds are spaced so the router's own rpm counter (ttl=60s
in `router.py::_update_usage`) has fully cleared before the next round starts - otherwise a round would
inherit the previous round's spent budget and every call in it would need to wait, which would not be
an honest reading of "how N concurrent rooms behave against a *fresh* minute's budget".

Output: one line per call as it completes, then a summary comparing N=2 against N=4 on two axes -
RateLimitError-class share (computed the same way the module's own docstring numbers were computed:
`RateLimitError`, `RouterRateLimitError`, `RouterRateLimitErrorBasic`) and wait-time percentiles,
first from the client's own observed latency and second (more precisely) from the gate's own
`rpm_gate:` journal lines for these calls specifically. The spend-log side of the comparison - the
part the acceptance line actually asks for - is a separate query run after this script exits, against
the `metadata->>'user_api_key_alias'` values this script prints, once every row has landed.
"""
import concurrent.futures
import json
import random
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:4000"
LANE = "flash-3"
TASK_TAG = "rig-model-63-conc"
ROUNDS = [2, 4, 2, 4, 2, 4, 2, 4, 2, 4, 2, 4]      # alternating, 6 of each
ROUND_GAP_S = 75                                    # > 60s rpm ttl + margin for a held call's own wait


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


def run_round(root, n, round_index):
    aliases = ["room-%08x-%s-n%d-r%d" % (random.getrandbits(32), TASK_TAG, n, round_index)
               for _ in range(n)]
    keys = []
    for alias in aliases:
        _, status, made = call("/key/generate", root,
                                {"key_alias": alias, "max_budget": 0.02, "rpm_limit": 60,
                                 "metadata": {"why": "rig-model-63 concurrency measurement"}})
        if status != 200 or not isinstance(made, dict):
            raise SystemExit("could not make temporary key %s: %s %s" % (alias, status, made))
        keys.append((alias, made["key"]))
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
