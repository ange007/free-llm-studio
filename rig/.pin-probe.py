# -*- coding: utf-8 -*-
"""Why is the pin still not taking? Ask `pinned_head` directly instead of reading the planner's output.

The planner printed neither "is led by the pinned" nor "is not in the config", and those are the only two
outcomes that say anything - so it returned `None` on the silent path, which is `if not want`. That means the
pin never reached `POLICY_CACHE`, or the alias it is keyed under is not the alias being planned. One call
answers which.
"""
import importlib.machinery
import importlib.util
import io

spec = importlib.util.spec_from_file_location(
    "mp", "/usr/local/bin/model-plan",
    loader=importlib.machinery.SourceFileLoader("mp", "/usr/local/bin/model-plan"))
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)

pol = mp.load_yaml(mp.POLICY)
print("POLICY   =", mp.POLICY)
print("pin_head =", pol.get("pin_head"))
mp.POLICY_CACHE.update(pol)

cfg = mp.load_yaml(mp.CONFIG)
entries = cfg.get("model_list") or []
print("entries  = %d, of which serve minimax: %s"
      % (len(entries),
         [e.get("model_name") for e in entries
          if "minimax" in str((e.get("litellm_params") or {}).get("model") or "")]))

for alias in ("plan", "code", "review", "reasoning"):
    got = mp.pinned_head(alias, entries)
    print("%-10s -> %s" % (alias, (got or {}).get("model_name")
                           or ((got or {}).get("litellm_params") or {}).get("model") or "None"))
