#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only: why four denied deployments are still in the live config, and how many others there are.

`model-plan`'s planning filter (`denied()`) resolves a deny pattern through `deny_names()` - the catalogue
id, the bare model, and the routed name a guard writes. Its *write-path* prune (the `denies` block before
the write) compares the same patterns against `model.split("/")[-1]` only. A pattern carrying a vendor
prefix - `minimaxai/minimax-m3` - can therefore never match a deployment, because the bare name it is
compared against has had that prefix cut off.

This prints, for the live config: every deny pattern, what the current prune matches, what a
`deny_names`-style prune would match, and every chain reference to each name that would be dropped - so the
blast radius is a measurement rather than an expectation. Writes nothing.
"""
import importlib.machinery
import importlib.util
import io
import sys

import yaml

loader = importlib.machinery.SourceFileLoader("mp", "/usr/local/bin/model-plan")
spec = importlib.util.spec_from_loader("mp", loader)
mp = importlib.util.module_from_spec(spec)
sys.argv = ["model-plan"]
loader.exec_module(mp)

CONFIG = "/etc/litellm/config.yaml"
cfg = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
pol = mp.load_yaml(mp.POLICY) or {}
denies = pol.get("deny") or {}
entries = cfg.get("model_list") or []
router = cfg.get("router_settings") or {}

print("policy %s: %d deny pattern(s); config %s: %d deployment(s)"
      % (mp.POLICY, len(denies), CONFIG, len(entries)))
print()
print("deny patterns that carry a vendor prefix (a '/' the bare-name compare cuts off):")
for pattern, rule in sorted(denies.items()):
    scope = rule if isinstance(rule, dict) else {}
    print("  %-28s prefix=%-5s providers=%-22s tiers=%s"
          % (pattern, "/" in str(pattern), scope.get("providers") or "-", scope.get("tiers") or "-"))
print()


def hit_bare(params):
    """Exactly the predicate the live write path uses."""
    bare = str(params.get("model") or "").split("/")[-1]
    names = mp.baskets_of_entry(params, pol)
    for pattern, rule in denies.items():
        if str(pattern) not in bare:
            continue
        scope = rule if isinstance(rule, dict) else {}
        if scope.get("tiers"):
            continue
        providers = scope.get("providers") or []
        if providers and not (names & set(providers)):
            continue
        return str(pattern)
    return ""


def hit_routed(params):
    """The same predicate, with the pattern resolved the way `deny_names()` resolves it."""
    model = str(params.get("model") or "")
    parts = model.split("/")
    candidates = {model, parts[-1], "/".join(parts[1:]) if len(parts) > 1 else model}
    names = mp.baskets_of_entry(params, pol)
    for pattern, rule in denies.items():
        if not any(str(pattern) in name for name in candidates):
            continue
        scope = rule if isinstance(rule, dict) else {}
        if scope.get("tiers"):
            continue
        providers = scope.get("providers") or []
        if providers and not (names & set(providers)):
            continue
        return str(pattern)
    return ""


now, fixed = [], []
for item in entries:
    params = item.get("litellm_params") or {}
    name = str(item.get("model_name"))
    a, b = hit_bare(params), hit_routed(params)
    if a:
        now.append((name, str(params.get("model")), a))
    if b:
        fixed.append((name, str(params.get("model")), b))

print("the live write path would drop %d deployment(s):" % len(now))
for row in now:
    print("   %-18s %-46s (%s)" % row)
print()
print("a deny_names-style compare would drop %d deployment(s):" % len(fixed))
for row in fixed:
    print("   %-18s %-46s (%s)" % row)
print()
extra = [r for r in fixed if r not in now]
print("difference - dropped only after the fix: %d" % len(extra))
for row in extra:
    print("   %-18s %-46s (%s)" % row)
print()

# Every chain reference to each name that would be dropped, and whether an alias maps onto it.
drop = {r[0] for r in fixed}
alias = router.get("model_group_alias") or {}
live = {str(e.get("model_name")) for e in entries} - drop
print("chain references to the dropped names (all three chain kinds) and alias mappings:")
found = 0
for kind in ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks"):
    for row in router.get(kind) or []:
        for head, chain in (row or {}).items():
            named = [n for n in (chain or []) if n in drop] + ([head] if head in drop else [])
            if named:
                found += 1
                print("   %-26s %s -> %s   names %s" % (kind, head, chain, sorted(set(named))))
for key, target in sorted(alias.items()):
    if key in drop or str(target) in drop:
        found += 1
        print("   model_group_alias          %s -> %s" % (key, target))
if not found:
    print("   none - no chain row and no alias names any of them")
print()

# Would removal leave a link pointing at nothing? (the rig-model-14 defect, asked the alias-aware way)
resolvable = live | set(alias)
dangling = []
for kind in ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks"):
    for row in router.get(kind) or []:
        for head, chain in (row or {}).items():
            for n in (chain or []):
                if n not in resolvable:
                    dangling.append((kind, head, n))
print("after removing them, chain links that resolve to nothing: %d %s" % (len(dangling), dangling[:8]))
print("counts now: deployments %d | fallbacks %d | content_policy %d | context_window %d | aliases %d"
      % (len(entries), len(router.get("fallbacks") or []),
         len(router.get("content_policy_fallbacks") or []),
         len(router.get("context_window_fallbacks") or []), len(alias)))
