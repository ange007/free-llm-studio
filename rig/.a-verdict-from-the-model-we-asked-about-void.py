#!/usr/bin/env python3
"""Void the gateway verdicts that a redirected group name produced.

Measured on LXC 104, 2026-09-13, after `rig/.a-verdict-from-the-model-we-asked-about.py` was installed:
three of the twelve gateway-measured records in `/etc/litellm/bench-big.json` carry a `tools_ok` that a
different model answered, because `tool_probe.proxy_address` preferred a `<lane>-fbN` group name and
`router_settings.model_group_alias` rewrites every one of those to its lane.

    nim|poolside/laguna-xs-2.1                     true  via proxy:code-fb2
        answered by openrouter/inclusionai/ling-3.0-flash-fin:free
    openrouter|inclusionai/ling-3.0-flash-vl:free  true  via proxy:code-fb2
        answered by nvidia_nim/nvidia/nemotron-3-super-120b-a12b
    openrouter|poolside/laguna-xs-2.1:free         true  via proxy:code-fb1
        answered by nvidia_nim/poolside/laguna-xs-2.1

Each is a `true` that could put a model at the head of a tool-requiring lane on another model's evidence -
the same fault `rig-model-06` was opened for, one layer further in. They are set to `None` (unknown, not
incapable: `model-plan` needs `is True` to lead a lane and treats `None` as unproven rather than proven
bad) with the reason written into `tools_note`, exactly as the 2026-09-09 fixture voiding did.

`tools_ok_direct` and `tools_ok_guard` are left untouched: the direct call never used a group name, and
the guard names the lane deliberately and files its verdict under whoever answered, so neither is affected.

The records are re-measured immediately afterwards by the caller, through the corrected path. Voiding
first rather than overwriting means a re-measurement that cannot get an answer leaves the record honestly
unknown instead of leaving the wrong `true` in place.

Idempotent: a record already voided by this script is skipped. Writes through `tool_probe.update_store`,
so it takes the store lock and cannot lose a concurrent guard write.
"""
import io
import json
import os
import shutil
import sys

sys.path.insert(0, "/usr/local/lib/free-llm")
import tool_probe

SLUG = "a-verdict-from-the-model-we-asked-about"
REASON = ("voided 2026-09-13: measured through `%s`, a group name "
          "`router_settings.model_group_alias` rewrites, so %s answered and the verdict was not about "
          "this model. See rig-model-06.")


def main():
    store = tool_probe.load_store()
    redirected = tool_probe.group_aliases()

    targets = {}
    for key, rec in sorted(store.items()):
        path = str(rec.get("tools_path") or "")
        if not path.startswith("proxy:"):
            continue
        name = path[len("proxy:"):]
        _provider, _, model = key.partition("|")
        served = str(rec.get("tools_served") or "")
        misattributed = bool(served) and model.replace(":free", "").lower() not in served.lower()
        if name in redirected or misattributed:
            if str(rec.get("tools_note") or "").startswith("voided 2026-09-13"):
                print("already voided: %s" % key)
                continue
            targets[key] = (name, served)

    if not targets:
        print("nothing to void - no gateway verdict sits on a redirected name")
        return 0

    backup = "%s.bak-%s" % (tool_probe.BENCH_STORE, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(tool_probe.BENCH_STORE, backup)
        print("backup -> %s" % backup)

    for key, (name, served) in sorted(targets.items()):
        print("voiding %-46s (was %s via proxy:%s, answered by %s)"
              % (key, store[key].get("tools_ok"), name, served))

    def mutate(current):
        for key, (name, served) in targets.items():
            rec = current.get(key)
            if rec is None:
                continue
            rec["tools_ok"] = None
            rec["tools_rate"] = None
            rec["tools_note"] = REASON % (name, served or "another deployment")
            rec["tools_path"] = "not asked yet (voided: redirected group name)"
        return current

    tool_probe.update_store(mutate)

    after = tool_probe.load_store()
    print()
    for key in sorted(targets):
        rec = after.get(key) or {}
        print("  %-46s tools_ok=%-5s tools_ok_direct=%-5s tools_ok_guard=%-5s"
              % (key[:46], rec.get("tools_ok"), rec.get("tools_ok_direct"), rec.get("tools_ok_guard")))
    print()
    print("records %d -> %d" % (len(store), len(after)))
    print("re-measure next, through the corrected path:")
    for key in sorted(targets):
        provider, _, model = key.partition("|")
        print("   %s:%s" % (provider, model))
    return 0


if __name__ == "__main__":
    sys.exit(main())
