#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only: prove `model-plan`'s new missing-key gate actually fires on a cline candidate.

`--check` reports the *live config*. This asks the other half of the patch - the `eligible()` gate that
decides what a future pass would write - so "the next planning pass does not restore it" is a demonstrated
fact and not a reading of the diff. Prints names only, never a key's value.
"""
import importlib.machinery
import importlib.util
import sys

loader = importlib.machinery.SourceFileLoader("mp", "/usr/local/bin/model-plan")
spec = importlib.util.spec_from_loader("mp", loader)
mp = importlib.util.module_from_spec(spec)
sys.argv = ["model-plan"]
loader.exec_module(mp)

print("KEY_ENV[cline_pass]                   = %r" % mp.KEY_ENV.get("cline_pass"))
known = mp.env_names() or set()
print("env_names(): %d name(s) read from %s" % (len(known), mp.ENV_FILE))
print("  CLINE_API_KEY present               = %s" % ("CLINE_API_KEY" in known))
print("  GEMINI_API_KEY present              = %s" % ("GEMINI_API_KEY" in known))
print("missing_key_for_provider('cline_pass')= %r" % mp.missing_key_for_provider("cline_pass"))
print("missing_key_for_provider('google')    = %r" % mp.missing_key_for_provider("google"))
print()

pol = mp.load_yaml(mp.POLICY)
for provider, model in (("cline_pass", "google/gemini-3.1-flash-lite"),
                        ("cline_pass", "google/gemini-3.6-flash"),
                        ("google", "gemini-3.1-flash-lite")):
    item = {"provider": provider, "id": model, "claimed": True, "keyless": True}
    ok = mp.eligible(item, "quality", pol, "plan")
    print("eligible(%-11s %-30s) = %-5s  %s"
          % (provider, model, ok, item.get("denied_reason") or ""))
print()

# and the last gate: a cfg carrying such a deployment must not survive the write path
cfg = {"model_list": [
    {"model_name": "plan", "litellm_params": {"model": "openai/google/gemini-3.1-flash-lite",
                                              "api_key": "os.environ/CLINE_API_KEY"}},
    {"model_name": "plan", "litellm_params": {"model": "gemini/gemini-3.1-flash-lite",
                                              "api_key": "os.environ/GEMINI_API_KEY"}}],
    "router_settings": {"fallbacks": [{"plan": ["plan-fb1"]}]}}
said = []
dropped = mp.deployments_without_a_key(cfg, speak=said.append)
print("deployments_without_a_key() dropped: %r" % dropped)
for line in said:
    print("  %s" % line.strip())
print("model_list left: %d (%s)"
      % (len(cfg["model_list"]),
         ", ".join((e.get("litellm_params") or {}).get("model", "?") for e in cfg["model_list"])))

# how many catalogue candidates the gate would refuse, by basket
catalog = mp.load_json_cached(mp.CATALOG) or {}
print()
print("catalogue baskets the gate would refuse outright (their key name is absent):")
for basket in sorted((catalog.get("models") or {})):
    absent = mp.missing_key_for_provider(basket)
    if absent:
        print("  %-16s %4d model(s) in the catalogue - reads %s"
              % (basket, len((catalog["models"] or {}).get(basket) or []), absent))
