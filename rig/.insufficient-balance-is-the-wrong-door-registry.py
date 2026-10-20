#!/usr/bin/env python3
"""Point the registry's OpenCode `api_base` at the subscription, not at the credit wallet.

The measurement that justifies this (LXC 104, 2026-09-13 00:2x, live, same key from
`/etc/litellm/.env` for every row, same `free-llm/1.0` User-Agent, same body):

    registry base  /zen/v1     minimax-m3 no-sess : HTTP 401 - Insufficient balance. Manage your
                                                    billing here: https://opencode.ai/wo
    registry base  /zen/v1     minimax-m3 +sess   : HTTP 401 - Insufficient balance. Manage your
                                                    billing here: https://opencode.ai/wo
    config   base  /zen/go/v1  minimax-m3 +sess   : HTTP 200 answered: <think>The user is asking...

and the account the owner actually pays for, read the same minute from `GET /zen/go/v1/usage`:

    {"usage":{"rolling":{"status":"ok","percent":0, "resetsAt":"2026-09-13T02:00:03Z"},
              "weekly" :{"status":"ok","percent":36,"resetsAt":"2026-09-14T00:00:00Z"},
              "monthly":{"status":"ok","percent":0, "resetsAt":"2026-10-11T22:24:04Z"}}}

`https://opencode.ai/zen/v1` and `https://opencode.ai/zen/go/v1` are two different products on one
host. `/zen/go/v1` is the Go subscription - paid, current, 36% of the weekly window used. `/zen/v1`
is the pay-as-you-go Zen wallet, which this account has never funded, so it answers every request
with a truthful `401 Insufficient balance`. The error was never about the key and never about the
subscription: the rig was knocking on the wrong door and reporting what that door said.

`providers-registry.json:374` is the ONLY place in the whole rig that says `/zen/v1`. Every other
consumer hardcodes the subscription endpoint and has always been right:

    model-plan:51      API_BASE = {"opencode-go": "https://opencode.ai/zen/go/v1"}
    model-score:52     ("https://opencode.ai/zen/go/v1/chat/completions", "OPENCODE_API_KEY")
    model-probe:79     ("https://opencode.ai/zen/go/v1/chat/completions", "OPENCODE_API_KEY")
    model-catalog:327  get("https://opencode.ai/zen/go/v1/models", ...)
    opencode-usage:38  BASE = "https://opencode.ai/zen/go/v1/usage"

so this is the outlier being brought into line, not a new opinion about the endpoint.

What the wrong door cost: `provider-state.probe()` reads `api_base` from the registry, so it has been
scoring the wallet instead of the subscription and writing the wallet's refusal into
`/etc/litellm/providers-state.json` as

    "state": "failing", "last_error": "HTTP 401 - Insufficient balance. ..."

on every run - and it runs on every replan, because `model-plan` invokes it. `provider-state` only
probes a provider whose `calls` count is zero, and OpenCode's count is structurally zero: it resells
under the vendors' own names, so the spend log holds `poolside/...` and `cohere/...` rows that never
match the basket (`provider-state:325`). The probe therefore fires every single time.

`model-plan:724` then reads that state and classifies a 401 as permanent:

    PERMANENT_PROVIDER = (("402", "payment required"), ("401", "the key is refused"), ...)
    failing_providers() -> {"opencode-go": "HTTP 401 - the key is refused"}

which is a false statement about a working key and a paid account, and it is armed against 21
deployments - `plan`, `code`, `review`, `reasoning`, `plan-paid` and their chains. It has not fired
yet only because `model-plan:2329` re-adds the basket on the next line, `enabled |= paid_providers`,
since `paid.opencode-go` is `true`. The day `opencode-usage` flips that to `false` at its 85% ceiling
- which `rig-model-02` records it doing, at 92% - the mask goes with it and all 21 drop out. Fixing
the endpoint removes the false verdict rather than relying on the accident that hides it.

This is not `rig-model-24`. That was a stale deny plus an unloadable local floor, on the same lane,
and it touched no credential. This is the same lane's provider being probed at the wrong URL, and it
predates that work: `/zen/v1` has been the registry's only value since the repo's first commit,
b32c6fb, 2026-09-10.

No key value is read, printed or written by this script; it changes one URL.

Idempotent: re-running finds the subscription endpoint already there and writes nothing.
"""
import io
import json
import os
import shutil
import sys

# The gateway reads the first one; the other two are the repo's copies of the same file. There is no
# repo checkout on LXC 104 and no /etc/litellm on the workstation, so each host patches what it has
# and says so about the rest - one script, run in both places, rather than two that can drift.
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGETS = [
    "/etc/litellm/providers-registry.json",
    os.path.join(_REPO, "devtools-stacks", "litellm", "providers-registry.json"),
    os.path.join(_REPO, "docs", "providers-registry.json"),
]
SLUG = ".bak-insufficient-balance-is-the-wrong-door"

OLD = '"api_base": "https://opencode.ai/zen/v1",'
NEW = '"api_base": "https://opencode.ai/zen/go/v1",'


def opencode_entry(data):
    for item in data.get("providers") or []:
        if item.get("id") == "opencode":
            return item
    return None


def patch(target):
    if not os.path.exists(target):
        print("skipped, not on this host: %s" % target)
        return 0

    source = io.open(target, encoding="utf-8").read()

    before = json.loads(source)
    entry = opencode_entry(before)
    if entry is None:
        print("REFUSING: %s has no provider with id 'opencode'" % target, file=sys.stderr)
        return 1
    if entry.get("api_base") == "https://opencode.ai/zen/go/v1":
        print("already applied: %s already points at /zen/go/v1 - nothing to do" % target)
        return 0
    if entry.get("api_base") != "https://opencode.ai/zen/v1":
        print("REFUSING: %s has an api_base this patch did not expect: %r"
              % (target, entry.get("api_base")), file=sys.stderr)
        return 1

    # Text, not json.dump: the file is hand-formatted (three-space indent) and a dumper would rewrite
    # all 53 kB of it, burying one deliberate change in a whole-file diff. The same choice
    # `rig/.plan-paid-five-hundred-floor.py` documents for the YAML policy.
    if source.count(OLD) != 1:
        print("REFUSING: expected exactly one %r in %s, found %d"
              % (OLD, target, source.count(OLD)), file=sys.stderr)
        return 1
    patched = source.replace(OLD, NEW, 1)

    # It must still be the registry every reader parses, and nothing but this one URL may have moved.
    after = json.loads(patched)
    if opencode_entry(after).get("api_base") != "https://opencode.ai/zen/go/v1":
        print("REFUSING: api_base did not come back as the subscription endpoint", file=sys.stderr)
        return 1
    before_flat = json.loads(source)
    opencode_entry(before_flat)["api_base"] = "https://opencode.ai/zen/go/v1"
    if before_flat != after:
        print("REFUSING: the patch changed something besides opencode's api_base", file=sys.stderr)
        return 1
    print("%s: parses, %d provider(s), only opencode.api_base moved: %s -> %s"
          % (target, len(after.get("providers") or []),
             entry.get("api_base"), opencode_entry(after).get("api_base")))

    backup = target + SLUG
    if not os.path.exists(backup):
        shutil.copy2(target, backup)
        print("backup: %s (%d b)" % (backup, os.path.getsize(backup)))
    else:
        print("backup already exists, left alone: %s" % backup)

    temporary = target + ".new-insufficient-balance"
    with io.open(temporary, "w", encoding="utf-8") as handle:
        handle.write(patched)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(target, temporary)
    os.replace(temporary, target)
    print("installed: %s" % target)
    return 0


def main():
    worst = 0
    for target in TARGETS:
        worst = max(worst, patch(target))
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
