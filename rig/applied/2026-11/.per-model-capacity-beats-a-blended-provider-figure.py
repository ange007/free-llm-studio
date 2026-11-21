#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`model-usage-json`'s `allowances[]` reads a model's own daily quota when the policy has one, instead of
its provider's blended figure. Run on the gateway (LXC 104, 192.168.1.162).

For `rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal` (the counter half; the
cooldown half was closed separately by `rig/a-cooled-out-lane-is-not-dispatched-onto.py`). Measured live
that night: `usage.json` read `google 3.7% of 14400` while every Gemini flash model behind it is capped at
20 requests a day (`model_capacity` in `providers.yaml`) - 14400 is Gemma's own ceiling, and summing every
Google model's calls against it hid a real quota exhaustion behind a nearly-untouched-looking day. Fixed
locally against synthetic `LiteLLM_SpendLogs` rows shaped like the real ones (one model at its 20-call
ceiling, another nowhere near Gemma's 14400) - the patched `allowances()` body, extracted and executed with
`rows_of` stubbed to hand it those rows, read `day_capacity 20, percent 100.0` for the exhausted model where
the unpatched body read `day_capacity 14400, percent 1.4`; the real `rig-autodispatch.budget_ok()`, imported
and run unmodified against a snapshot built each way, then went from `(True, ...)` to `(False, ...)` for the
same lane - full numbers and commands in the task file's own progress note
(`docs/TASKS/proposed/rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal.md`). No
live gateway reachable this session (ssh publickey refused, Proxmox MCP unauthorized) - this was not run
against the real installed litellm or the real Postgres; the SQL text was checked with `ast.parse` only, and
the query shape (add `model` to `GROUP BY`) is unchanged elsewhere in this file's own style, so it is
expected to run the same way the existing queries already do.

What changes, in `allowances(rules)`:
  * `PROVIDER_SQL` now also groups by `model` (already how `model-daily-cap` queries the same table), so a
    provider's calls are known per served model, not only in aggregate.
  * a new `model_cap_for(model_name)`, closured over `rules["model_capacity"]`, applies the exact substring
    rule `model-daily-cap`'s own `allowance()` already uses live: first pattern that is a substring of the
    served model name wins, in the policy file's own key order - which is why the generic `gemini` entry
    sits last under `model_capacity:`, after every dotted-version flash model it would otherwise shadow.
  * each provider row's `day_capacity`/`percent` becomes the worst (tightest) figure among its own models'
    - `model_capacity` where the policy has one, the provider's blended `capacity` otherwise - rather than
    total calls over the blended number. `budget_ok()` on the devtools host reads exactly one percent per
    service, so the number that pulls it down has to be able to do so instead of being averaged away.
  * two new fields, additive per `docs/contract.md` §2's own precedent (`cooldowns`, `failures[].message`):
    `allowances[].capacity_source` (which table produced the figure) and `allowances[].models[]` (the
    per-model breakdown itself, for a future consumer finer-grained than "one percent per provider").

Idempotent; `<file>.bak-per-model-capacity` first (only if absent); `ast.parse` before install; temp file +
fsync + `os.replace`, mode kept; asserted afterwards. `MODEL_USAGE_JSON_PATH` overrides the target path for
testing against a copy rather than the live file.
"""
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "per-model-capacity"
TARGET = os.environ.get("MODEL_USAGE_JSON_PATH", "/etc/litellm/model-usage-json")
MARK = "def model_cap_for(model_name):"

ANCHOR_SQL = '''PROVIDER_SQL = """
SELECT coalesce(nullif(custom_llm_provider,''), 'unknown') AS provider,
       coalesce(nullif(api_base,''), '') AS api_base,
       count(*) AS calls,
       count(*) FILTER (WHERE status <> 'success') AS failed,
       coalesce(sum(prompt_tokens), 0) AS tok_in
FROM "LiteLLM_SpendLogs"
WHERE "startTime" > date_trunc('day', (now() AT TIME ZONE 'UTC'))
GROUP BY 1, 2
ORDER BY calls DESC;
"""
'''

NEW_SQL = '''PROVIDER_SQL = """
SELECT coalesce(nullif(custom_llm_provider,''), 'unknown') AS provider,
       coalesce(nullif(api_base,''), '') AS api_base,
       coalesce(nullif(model,''), 'unknown') AS model,
       count(*) AS calls,
       count(*) FILTER (WHERE status <> 'success') AS failed,
       coalesce(sum(prompt_tokens), 0) AS tok_in
FROM "LiteLLM_SpendLogs"
WHERE "startTime" > date_trunc('day', (now() AT TIME ZONE 'UTC'))
GROUP BY 1, 2, 3
ORDER BY calls DESC;
"""
'''

ANCHOR_FN = '''def allowances(rules):
    """Per service: what we spent today against what the policy says a day holds.

    The providers here publish no quota endpoint we can ask - google, mistral, nim and groq answer with a 429
    and nothing else - so the denominator is the capacity written in the policy, and the page says so. The
    two services that do publish (OpenRouter, opencode) are separate rows, read from their own files.
    """
    per_day = rules.get("capacity") or {}
    request_cap = rules.get("provider_request_cap") or {}
    rpm = rules.get("provider_rpm") or {}
    free = set(rules.get("free_providers") or [])
    # The policy's top-level `enabled:` list, and nothing else: the free providers the router may pick
    # without being asked for one. It is *not* the set of lanes that are switched on - a paid
    # subscription lane is rightly absent from it while carrying the day's traffic - so the field it
    # produces is called `auto_routed` rather than `enabled` (rig-panel-83). The old name was read as
    # "is this provider on", which is what showed a live paid lane as off (rig-panel-81).
    auto_routed = set(rules.get("enabled") or [])
    # LiteLLM names a provider by its SDK (`nvidia_nim`, `gemini`, `openai`), the policy names it by the
    # service we buy from. Guessing between the two put 1741 calls under a name with no capacity and left
    # `google` reading zero, so the mapping is written down.
    AS_POLICY = {
        "gemini": "google", "google": "google", "vertex_ai": "google",
        "openai": "opencode-go",            # the subscription lane speaks the openai protocol
        "nvidia_nim": "nim", "nim": "nim",
        "ollama": "ollama", "ollama_chat": "ollama",
        "openrouter": "openrouter-free",    # one account: the free band and the paid balance share it
        "mistral": "mistral", "groq": "groq",
    }
    totals = {}
    for row in rows_of(PROVIDER_SQL, ("provider", "api_base", "calls", "failed", "tok_in")):
        # Endpoint first: it names the service. The SDK name is the fallback, and an endpoint nobody
        # has mapped keeps its SDK name rather than being folded into another service's account -
        # an unknown row is honest, a misattributed one is not.
        host = endpoint_host(row.get("api_base"))
        key = AS_POLICY_BY_HOST.get(host) or AS_POLICY.get(row["provider"], row["provider"])
        entry = totals.setdefault(key, {"calls": 0, "failed": 0, "tok_in": 0, "served": set()})
        entry["calls"] += row["calls"]
        entry["failed"] += row["failed"]
        entry["tok_in"] += row["tok_in"]
        entry["served"].add(row["provider"])

    out = []
    for key, entry in totals.items():
        cap = per_day.get(key)
        out.append({
            "provider": key,
            "served_as": sorted(entry["served"]),
            # "the policy has something to say about this basket". Until version 2 this asked only the
            # capacity table and the auto-route list, so it read `null` for `opencode-go` - a lane the
            # policy carries a `paid:` entry and a purse ceiling for. The paid map answers too.
            "policy_name": key if key in per_day or key in auto_routed or key in paid_lanes else None,
            "calls": entry["calls"],
            "failed": entry["failed"],
            "tok_in": entry["tok_in"],
            "day_capacity": cap,
            "percent": round(100.0 * entry["calls"] / cap, 1) if cap else None,
            "request_cap": request_cap.get(key),
            "rpm": rpm.get(key),
            "free": key in free,
            "auto_routed": key in auto_routed,
            "source": "counted by us (no quota endpoint)",
        })
    # A service the policy enables but that made no call today still belongs on the page: zero is a fact.
    for key in sorted(auto_routed):
        if any(row["provider"] == key for row in out):
            continue
        out.append({"provider": key, "served_as": [], "policy_name": key,
                    "calls": 0, "failed": 0, "tok_in": 0,
                    "day_capacity": per_day.get(key), "percent": 0.0,
                    "request_cap": request_cap.get(key), "rpm": rpm.get(key),
                    "free": key in free, "auto_routed": True,
                    "source": "counted by us (no quota endpoint)"})
    out.sort(key=lambda row: -row["calls"])
    return out
'''

NEW_FN = '''def allowances(rules):
    """Per service: what we spent today against what the policy says a day holds.

    The providers here publish no quota endpoint we can ask - google, mistral, nim and groq answer with a 429
    and nothing else - so the denominator is the capacity written in the policy, and the page says so. The
    two services that do publish (OpenRouter, opencode) are separate rows, read from their own files.

    rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal: a provider row used to be
    measured only against `capacity` - the provider-wide number (`google: 14400`, which is Gemma's own
    ceiling). Three rooms on `review` died on a real Google 429 the same night this read `google 3.7% of
    14400`: the flash models actually spent were capped at 20/day each (`model_capacity`), and summing them
    into Gemma's much larger number is what hid it. `model_cap_for()` below applies the same substring rule
    `model-daily-cap`'s own `allowance()` already uses live against the policy's `model_capacity` table -
    first pattern that is a substring of the served model name wins, in the file's own order, which is why
    specific entries (`gemini-3.6-flash`) sit above the generic catch-all (`gemini`) in `providers.yaml`. A
    provider's own `day_capacity`/`percent` is now the worst of its own models' figures, not calls-over-
    blended-capacity: `budget_ok()` reads one percent per service, so a model this policy caps tighter than
    its provider has to be able to pull that one number down, not be averaged away by every other model the
    same provider also serves.
    """
    per_day = rules.get("capacity") or {}
    model_caps = rules.get("model_capacity") or {}
    request_cap = rules.get("provider_request_cap") or {}
    rpm = rules.get("provider_rpm") or {}
    free = set(rules.get("free_providers") or [])
    # The policy's top-level `enabled:` list, and nothing else: the free providers the router may pick
    # without being asked for one. It is *not* the set of lanes that are switched on - a paid
    # subscription lane is rightly absent from it while carrying the day's traffic - so the field it
    # produces is called `auto_routed` rather than `enabled` (rig-panel-83). The old name was read as
    # "is this provider on", which is what showed a live paid lane as off (rig-panel-81).
    auto_routed = set(rules.get("enabled") or [])
    # LiteLLM names a provider by its SDK (`nvidia_nim`, `gemini`, `openai`), the policy names it by the
    # service we buy from. Guessing between the two put 1741 calls under a name with no capacity and left
    # `google` reading zero, so the mapping is written down.
    AS_POLICY = {
        "gemini": "google", "google": "google", "vertex_ai": "google",
        "openai": "opencode-go",            # the subscription lane speaks the openai protocol
        "nvidia_nim": "nim", "nim": "nim",
        "ollama": "ollama", "ollama_chat": "ollama",
        "openrouter": "openrouter-free",    # one account: the free band and the paid balance share it
        "mistral": "mistral", "groq": "groq",
    }

    def model_cap_for(model_name):
        """(pattern, cap) for the tightest `model_capacity` entry matching this served model name, else
        (None, None). Same rule, same order dependency, as `model-daily-cap`'s own `allowance()` - a dict
        built by `yaml.safe_load` keeps the file's own key order, so the generic `gemini` catch-all
        (placed last under `model_capacity:`) never shadows a more specific entry written above it."""
        for pattern, value in model_caps.items():
            if pattern in (model_name or ""):
                return pattern, value
        return None, None

    totals = {}
    for row in rows_of(PROVIDER_SQL, ("provider", "api_base", "model", "calls", "failed", "tok_in")):
        # Endpoint first: it names the service. The SDK name is the fallback, and an endpoint nobody
        # has mapped keeps its SDK name rather than being folded into another service's account -
        # an unknown row is honest, a misattributed one is not.
        host = endpoint_host(row.get("api_base"))
        key = AS_POLICY_BY_HOST.get(host) or AS_POLICY.get(row["provider"], row["provider"])
        entry = totals.setdefault(key, {"calls": 0, "failed": 0, "tok_in": 0, "served": set(), "models": {}})
        entry["calls"] += row["calls"]
        entry["failed"] += row["failed"]
        entry["tok_in"] += row["tok_in"]
        entry["served"].add(row["provider"])
        model_name = row.get("model") or "unknown"
        model_row = entry["models"].setdefault(model_name, {"calls": 0, "failed": 0, "tok_in": 0})
        model_row["calls"] += row["calls"]
        model_row["failed"] += row["failed"]
        model_row["tok_in"] += row["tok_in"]

    out = []
    for key, entry in totals.items():
        cap = per_day.get(key)
        models_out = []
        worst_percent, worst_cap, worst_pattern = None, None, None
        for model_name, counts in entry["models"].items():
            pattern, model_cap = model_cap_for(model_name)
            this_cap = model_cap if model_cap is not None else cap
            this_percent = round(100.0 * counts["calls"] / this_cap, 1) if this_cap else None
            models_out.append({
                "model": model_name,
                "calls": counts["calls"],
                "failed": counts["failed"],
                "tok_in": counts["tok_in"],
                "day_capacity": this_cap,
                "percent": this_percent,
                "capacity_source": ("model_capacity: %s" % pattern) if pattern else "provider capacity",
            })
            if this_percent is not None and (worst_percent is None or this_percent > worst_percent):
                worst_percent, worst_cap, worst_pattern = this_percent, this_cap, pattern
        models_out.sort(key=lambda row: -(row["percent"] or 0))
        day_capacity = worst_cap if worst_percent is not None else cap
        percent = worst_percent if worst_percent is not None else (
            round(100.0 * entry["calls"] / cap, 1) if cap else None)
        out.append({
            "provider": key,
            "served_as": sorted(entry["served"]),
            # "the policy has something to say about this basket". Until version 2 this asked only the
            # capacity table and the auto-route list, so it read `null` for `opencode-go` - a lane the
            # policy carries a `paid:` entry and a purse ceiling for. The paid map answers too.
            "policy_name": key if key in per_day or key in auto_routed or key in paid_lanes else None,
            "calls": entry["calls"],
            "failed": entry["failed"],
            "tok_in": entry["tok_in"],
            "day_capacity": day_capacity,
            "percent": percent,
            "request_cap": request_cap.get(key),
            "rpm": rpm.get(key),
            "free": key in free,
            "auto_routed": key in auto_routed,
            "source": "counted by us (no quota endpoint)",
            "capacity_source": ("model_capacity: %s" % worst_pattern) if worst_pattern else "provider capacity",
            "models": models_out,
        })
    # A service the policy enables but that made no call today still belongs on the page: zero is a fact.
    for key in sorted(auto_routed):
        if any(row["provider"] == key for row in out):
            continue
        out.append({"provider": key, "served_as": [], "policy_name": key,
                    "calls": 0, "failed": 0, "tok_in": 0,
                    "day_capacity": per_day.get(key), "percent": 0.0,
                    "request_cap": request_cap.get(key), "rpm": rpm.get(key),
                    "free": key in free, "auto_routed": True,
                    "source": "counted by us (no quota endpoint)",
                    "capacity_source": "provider capacity", "models": []})
    out.sort(key=lambda row: -row["calls"])
    return out
'''


def die(why):
    print("NOT PATCHED: " + why)
    sys.exit(1)


def main():
    text = io.open(TARGET, encoding="utf-8").read()
    new = text
    if MARK not in new:
        for anchor in (ANCHOR_SQL, ANCHOR_FN):
            if new.count(anchor) != 1:
                die("anchor found %d times, expected once: %r" % (new.count(anchor), anchor[:60]))
        new = new.replace(ANCHOR_SQL, NEW_SQL, 1).replace(ANCHOR_FN, NEW_FN, 1)
    if new == text:
        print("nothing to change (already installed)")
    else:
        ast.parse(new)
        backup = "%s.bak-%s" % (TARGET, SLUG)
        if not os.path.exists(backup):
            shutil.copy2(TARGET, backup)
        mode = os.stat(TARGET).st_mode & 0o7777
        temporary = TARGET + ".tmp-" + SLUG
        with io.open(temporary, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(new)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, TARGET)
        print("installed %s" % TARGET)
    live = io.open(TARGET, encoding="utf-8").read()
    ast.parse(live)
    if MARK not in live or "GROUP BY 1, 2, 3" not in live or '"models": models_out,' not in live:
        die("the live file does not carry the change")
    backup = "%s.bak-%s" % (TARGET, SLUG)
    if os.path.exists(backup) and io.open(backup, encoding="utf-8").read() == live:
        die("the live file is identical to its backup")
    print("ok %s md5 %s" % (TARGET, hashlib.md5(live.encode("utf-8")).hexdigest()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
