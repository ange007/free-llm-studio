# -*- coding: utf-8 -*-
"""Turn LiteLLM's own `background_health_checks` off: nothing reads it and it is most of our traffic.

The three things `rig-model-12` said to measure before changing anything, measured (24 h to
2026-09-09 21:43 UTC, `LiteLLM_SpendLogs`, boundaries in UTC because `startTime` is naive UTC):

1. **Do a lane's 429s fall inside the check's window?** No. The check fires in 91 bursts averaging 38.0 s,
   covering 3458 s = 4.00% of the day (10.32% with a 60 s tail). Of 1110 work-traffic 429s, 56 (5.0%) fell
   inside a burst and 124 (11.2%) inside a burst+60 s - both within noise of the exposure baseline
   (1.8 sigma and 0.9 sigma). The sharper test is decisive against the check: only **12 of 1110** work
   429s (1.1%) landed in a burst that had itself touched the *same provider*, against a 10.32% baseline -
   below chance. And on tokens, which is what Google's 429 actually named
   (`free_tier_input_token_count`), the check is 181,373 of the day's 54.4M (0.33%); on gemini it is 5,746
   prompt tokens against work's 39.9M. So the check is **not** why a room gets 429.
   What it does cost, measurably: `gemini-3.5-flash` and `gemini-3.6-flash` have `model_capacity: 20` a
   day and the check spent 23 and 25 requests on them with **zero** work requests behind it, plus 24% of
   `gemini-3.5-flash-lite`'s 1000. Two small allowances are consumed entirely by liveness.

2. **What each local timer establishes, beside the proxy's check.** `model-health` (10 min) reads the
   spend log and sends **nothing**; `model-refusals` (10 min) reads it too and only probes to *lift* a
   deny; `model-guard` (15 min) asks one lane whether it answers a 46k request with a tool call;
   `model-repair` (hourly) asks each tier for a tool call in 20 s; `model-widen` and `model-bench-refresh`
   (nightly) measure tool calls and context on a handful of routes. Every one of them asks a question an
   agent's answer depends on. The proxy's check asks whether a 1-token prompt comes back - the weakest
   question available - of all 68 deployments, four times an hour.

3. **Does anything read the result?** No. `enable_health_check_routing: false`, so the router does not
   steer on it. Nothing on the gateway or in the repo reads `/health` or `LiteLLM_HealthCheckTable`; the
   only consumers - `litellm-reload`, `rig/review-server`, `.install-gateway-watch.py`, `install.ps1` -
   ask `/health/readiness`, which reports the proxy's own process and DB and is independent of this
   setting. `/health` today returns `{healthy_endpoints: 39, unhealthy_endpoints: 29}` to nobody. The
   panel's routing page reads `health.json`, which `model-health` writes.

Rows per 24 h by purpose, before: liveness 3259 (55.3%), work 2127 (36.1%), tooling/bench 508 (8.6%).

So liveness moves to the mechanisms that already know about baskets, pauses and allowances, and the
proxy's check is switched off. `health_check_interval` is left in place: it is inert while the checks are
off, and it is the number that says what would resume if anyone turned them back on.

`model-plan` loads this file with `yaml.safe_load` and writes it back with `yaml.safe_dump(cfg)` of the
whole document (model-plan:2352, 2516), so `general_settings` is carried through its rewrites untouched -
verified before choosing this place. There is no DB override: `LiteLLM_Config` holds one row,
`model_cost_map_reload_config`.
"""
import io
import os
import sys

CONFIG = "/etc/litellm/config.yaml"
SLUG = "liveness-one-voice"
WANT = "background_health_checks: false"
HAVE = "background_health_checks: true"


def main():
    text = io.open(CONFIG, encoding="utf-8").read()
    lines = text.split("\n")

    already = [i for i, line in enumerate(lines) if line.strip() == WANT]
    if already:
        print("%s: already off (line %d) - nothing to do" % (SLUG, already[0] + 1))
        return 0

    # Assert on what we found, and patch by line index.
    hits = [i for i, line in enumerate(lines) if line.strip() == HAVE]
    assert len(hits) == 1, "expected exactly one %r in %s, found %d" % (HAVE, CONFIG, len(hits))
    at = hits[0]

    # It has to be inside `general_settings`, not somewhere a future planner pass invented.
    heads = [i for i, line in enumerate(lines) if line.startswith("general_settings:")]
    assert len(heads) == 1, "expected one general_settings block, found %d" % len(heads)
    assert heads[0] < at, "background_health_checks at line %d is above general_settings" % (at + 1)

    indent = lines[at][:len(lines[at]) - len(lines[at].lstrip())]
    lines[at] = indent + WANT

    fresh = "\n".join(lines)

    import yaml
    parsed = yaml.safe_load(fresh)
    assert parsed["general_settings"]["background_health_checks"] is False, "the value did not take"
    assert len(parsed.get("model_list") or []) == len(
        yaml.safe_load(text).get("model_list") or []), "the deployment count changed - refusing"

    io.open(CONFIG + ".bak-" + SLUG, "w", encoding="utf-8", newline="\n").write(text)
    temporary = CONFIG + ".new-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(fresh)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(temporary, 0o644)
    os.replace(temporary, CONFIG)
    print("%s: %s -> %s at line %d (copy: %s.bak-%s)" % (SLUG, HAVE, WANT, at + 1, CONFIG, SLUG))
    print("%s: now run /usr/local/bin/litellm-reload --why 'liveness is not the work'" % SLUG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
