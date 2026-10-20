#!/usr/bin/env python3
"""Put the configured condenser window back on the agent profile rooms actually launch from.

The measurement (2026-09-13, LXC 109 + the gateway spend log on 104):

  `GET /api/settings` and `/root/.openhands-canvas/settings.json` both report
  `condenser: {enabled, max_size 320, max_tokens 70000, keep_first 6, minimum_progress 0.3}`,
  and `bridge.py:canvas_agent_settings()` forwards that block verbatim in the create body.
  It is not what runs. The live room 14d01450 (dispatched 2026-09-13 13:22, state written
  14:28) persisted `condenser: {max_size 240, keep_first 2, minimum_progress 0.1}` with **no
  `max_tokens` at all** - every field the SDK's own `LLMSummarizingCondenser` default, because
  the conversation records `launched_agent_profile = {default, revision 79}` and the server
  builds the condenser from the *agent profile*, not from `agent_settings`.

  `/root/.openhands-canvas/agent-profiles/default.json` (rev 79) carries
  `"max_tokens": null`; its own `.bak-toolcost` (rev 19, 2026-09-06) carried 70000, and the
  three sibling profiles backend/frontend/lite (rev 74) still do. So `default` - the only
  profile `active_agent_profile_id` points at - drifted back to the stock seed, which is the
  exact regression `canvas-agent-profiles`' docstring was written about ("condensation by
  event count (240) instead of tokens").

  With `max_tokens` unset, `_effective_max_tokens()` falls back to the model's context window
  (131072 on every `reasoning`/`code`/`plan`/`review` deployment), so token-based condensation
  cannot fire on traffic whose 95th percentile is 67-107k. Only the 240-event count can, and
  that is how the single condensing room in 38 condensed.

Why 70000 and not lower, from the same 7 days of spend log (33,555 calls, 727.6M input against
2.45M output, 297.6:1):

  * 725M input tokens cost **$0.37** for the week - 600 of 33,555 calls are billed at all.
    Input volume is very nearly free here, so a lower trigger buys almost no money.
  * 78% of the 10,158 failures are `RateLimitError` (openrouter 5456, nvidia_nim 1134,
    router-level 1032, groq 153, openai 104). The binding constraint is requests per minute,
    and a condense is itself an extra request - condensing harder spends the scarce resource
    to save the free one.
  * Failure rate does not rise with request size: 30-50k fails 67.9%, 70-90k fails 2.6%.
    Oversized context is not what breaks calls.
  * 94.3% of all input (649M of 689M) is carried by 23 sessions of 60+ calls, averaging 54.5k
    and peaking at 88.8k. 70000 sits above the working size of ordinary traffic (code p75
    70402, p90 79115) and below those peaks, so it clips unbounded growth in the few rooms
    that carry the volume without thrashing the many short ones (1346 sessions under 10 calls
    average 9.4k and would never trigger).

Cost of one condense, measured from the only room that has ever run one: 7852 in / 4703 out and
7485 in / 3829 out, `cache_read_tokens: 0`, `cache_write_tokens: 0`.

Prompt caching is inert and stays that way: `caching_prompt: true` / `prompt_cache_retention:
"24h"` are set, but every deployment behind `code`/`reasoning`/`plan`/`review` reports
`supports_prompt_caching: null` under providers `openai`/`nvidia_nim`/`openrouter`, the SDK only
emits `cache_control` for Anthropic-keyed models, and `cache_hit` is never `True` in 35,873
spend rows (None 21345, False 14528). No part of the re-sent history is discounted.

Idempotent: a profile already carrying the target block is left untouched and its revision is
not bumped. Only the `condenser` key is changed - `tools`, `mcp_server_refs`, `disabled_skills`
and `system_message_suffix` on `default` are also drifted, and restoring those changes what
GUI-started conversations may reach, so they are reported rather than silently rewritten here.
"""
import json
import os
import shutil
import sys
import urllib.error
import urllib.request

BASE = "http://localhost:8000/api"
PROFILE_DIR = "/root/.openhands-canvas/agent-profiles"
PROFILES = ("default", "backend", "frontend", "lite")
SLUG = "condprofile"

# Exactly what /api/settings and settings.json already declare, so that whichever layer wins the
# answer is the same. See the docstring for why 70000 rather than a lower number.
TARGET = {
    "enabled": True,
    "max_size": 320,
    "condenser_kind": "llm_summarizing",
    "max_tokens": 70000,
    "keep_first": 6,
    "minimum_progress": 0.3,
    "hard_context_reset_max_retries": 5,
    "hard_context_reset_context_scaling": 0.8,
}


def _opener():
    opener = urllib.request.build_opener()
    opener.addheaders = [("User-Agent", "free-llm/1.0 (+https://github.com/free-llm; rig)")]
    return opener


def req(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    with _opener().open(request, timeout=60) as response:
        raw = response.read().decode() or "{}"
    return json.loads(raw)


def backup(name):
    """Copy the profile beside itself, preserving mode. Never overwrite an existing backup."""
    path = os.path.join(PROFILE_DIR, name + ".json")
    dest = path + ".bak-" + SLUG
    if not os.path.exists(path) or os.path.exists(dest):
        return None
    shutil.copy2(path, dest)                       # copy2 carries mode and times
    os.chmod(dest, os.stat(path).st_mode & 0o7777)
    return dest


def main():
    changed, already, failed = [], [], []
    for name in PROFILES:
        try:
            profile = (req("/agent-profiles/" + name) or {}).get("profile") or {}
        except Exception as error:                                        # noqa: BLE001
            print("  [!!] %-9s not read: %s" % (name, str(error)[:70]))
            failed.append(name)
            continue
        if not profile:
            print("  [--] %-9s absent" % name)
            continue
        current = profile.get("condenser") or {}
        if all(current.get(k) == v for k, v in TARGET.items()):
            print("  [ok] %-9s already 320/70000/keep6 (rev %s) - skipped"
                  % (name, profile.get("revision")))
            already.append(name)
            continue

        mode_before = None
        path = os.path.join(PROFILE_DIR, name + ".json")
        if os.path.exists(path):
            mode_before = os.stat(path).st_mode & 0o7777
        saved = backup(name)

        body = dict(profile)
        for drop in ("id", "revision"):
            body.pop(drop, None)
        body["condenser"] = dict(TARGET)
        try:
            req("/agent-profiles/" + name, "POST", body)
        except Exception as error:                                        # noqa: BLE001
            print("  [!!] %-9s not saved: %s" % (name, str(error)[:70]))
            failed.append(name)
            continue

        got = ((req("/agent-profiles/" + name) or {}).get("profile") or {})
        now = got.get("condenser") or {}
        ok = all(now.get(k) == v for k, v in TARGET.items())
        mode_after = os.stat(path).st_mode & 0o7777 if os.path.exists(path) else None
        print("  [%s] %-9s %s -> max_tokens=%s max_size=%s keep_first=%s min_progress=%s"
              " (rev %s -> %s)%s%s"
              % ("ok" if ok else "!!", name,
                 "max_tokens=%s/max_size=%s" % (current.get("max_tokens"), current.get("max_size")),
                 now.get("max_tokens"), now.get("max_size"), now.get("keep_first"),
                 now.get("minimum_progress"), profile.get("revision"), got.get("revision"),
                 "  backup=%s" % os.path.basename(saved) if saved else "",
                 "  [!!] mode %o -> %o" % (mode_before, mode_after)
                 if mode_before is not None and mode_before != mode_after else ""))
        (changed if ok else failed).append(name)

    print("\nchanged=%s already=%s failed=%s" % (changed or "-", already or "-", failed or "-"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
