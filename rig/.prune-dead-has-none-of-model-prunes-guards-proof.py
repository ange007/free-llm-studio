#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rig-model-48, the acceptance check: prove `prune_dead` now refuses what `model-prune` refuses.

Four fixtures, each a synthetic config where the *only* candidate for removal is one of the three things
that must never be removed - a chain's last link, a keep-listed alias, the local floor - plus one ordinary
dead link that still must be removed, because a guard that refuses everything is not a guard.

Every fixture is run twice: once through the patched `model-watch` and once through the pre-patch copy
left beside it as `.bak-prune-dead-has-none-of-model-prunes-guards`. The old column is what the rig would
have done tonight; the new column is what it does now. Nothing here touches the live config: each fixture
is a temporary file, `CONFIG_PATH` is pointed at it, and the proxy reload is stubbed out and asserted
never to have been called.

Then the same two functions are run against a *copy* of the real production config with the real contents
of `__failing__` fed in as having failed twice - the harshest faithful reading of today's state - to show
the fix changes nothing that is live: the same 0 chains touched, before and after.

Last, `model-prune`'s own guard decision is compared old-against-new across every alias in the real
config. `model-prune` cannot be imported to do this - it calls `main()` at module level, so importing it
would probe and possibly prune for real - so the two expressions are evaluated side by side here, and the
file is inspected to confirm each is the one that tool actually carries.

Prints no key, reads no secret, writes nothing outside a temporary directory.
"""
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from importlib.machinery import SourceFileLoader

import yaml

sys.path.insert(0, "/usr/local/lib/free-llm")
import prune_guard                                           # noqa: E402

SLUG = "prune-dead-has-none-of-model-prunes-guards"
WATCH = "/usr/local/bin/model-watch"
WATCH_OLD = WATCH + ".bak-" + SLUG
PRUNE = "/usr/local/bin/model-prune"
PRUNE_OLD = PRUNE + ".bak-" + SLUG
REAL_CONFIG = "/etc/litellm/config.yaml"
REAL_STATE = "/var/lib/model-watch/state.json"

FAILURES = []


def check(label, condition, detail=""):
    print("  %-4s %s%s" % ("PASS" if condition else "FAIL", label, ("  -> " + detail) if detail else ""))
    if not condition:
        FAILURES.append(label)


class NoReload(object):
    """Stands in for `subprocess` inside the tool under test. A fixture never restarts the live proxy.

    It records rather than raises: `prune_dead` catches everything around its write-and-reload, so a stub
    that raised would be swallowed and the control fixture would read as a refusal - the exact false pass
    this check exists to avoid.
    """

    def __init__(self):
        self.calls = []

    def run(self, *args, **kwargs):
        self.calls.append(list(args[0] if args else kwargs.get("args") or []))
        return type("Result", (), {"returncode": 0, "stdout": b"", "stderr": b""})()


def load(name, path):
    """Import a script that has no .py on it, without running it: both tools guard `main()` on __name__."""
    loader = SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def run_prune_dead(module, config, verdicts, previously_failing, quarantine=None):
    """One prune_dead run against a throwaway config. Returns (what it removed, the config afterwards)."""
    workspace = tempfile.mkdtemp(prefix="rig-model-48-")
    try:
        config_path = os.path.join(workspace, "config.yaml")
        with io.open(config_path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(config, fh, allow_unicode=True, sort_keys=False)
        quarantine_path = os.path.join(workspace, "quarantine.yaml")
        with io.open(quarantine_path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(quarantine or {}, fh, allow_unicode=True, sort_keys=False)

        was_config, was_quarantine, was_subprocess = module.CONFIG_PATH, prune_guard.QUARANTINE, module.subprocess
        module.CONFIG_PATH = config_path
        prune_guard.QUARANTINE = quarantine_path
        guard = NoReload()
        module.subprocess = guard
        try:
            removed = module.prune_dead(dict(verdicts), {"__failing__": list(previously_failing)})
        finally:
            module.CONFIG_PATH, prune_guard.QUARANTINE, module.subprocess = was_config, was_quarantine, was_subprocess
        after = yaml.safe_load(io.open(config_path, encoding="utf-8").read()) or {}
        return removed, after, guard.calls
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def chains_of(config):
    out = {}
    for item in (config.get("router_settings") or {}).get("fallbacks") or []:
        if isinstance(item, dict):
            for alias, chain in item.items():
                out[alias] = chain
    return out


# --------------------------------------------------------------------------------------------------
# The fixtures. In each one exactly one name has failed twice.
# --------------------------------------------------------------------------------------------------

def deployment(alias, model):
    return {"model_name": alias, "litellm_params": {"model": model}}


FIXTURES = [
    {
        "name": "the last link of a chain",
        "why": "removing it leaves `solo: []` - a chain with nowhere to fall through to",
        "config": {
            "model_list": [deployment("solo", "openrouter/vendor/primary"),
                           deployment("solo-fb1", "openrouter/vendor/second")],
            "router_settings": {"fallbacks": [{"solo": ["solo-fb1"]}]},
        },
        "quarantine": {},
        "dead": "solo-fb1",
        "chain": "solo",
        "expect_after": ["solo-fb1"],
    },
    {
        "name": "an alias on the keep-list",
        "why": "`keep:` is the override for what the rules do not cover; a probe must not beat it",
        "config": {
            "model_list": [deployment("lane", "openrouter/vendor/primary"),
                           deployment("kept-fb1", "openrouter/vendor/kept"),
                           deployment("lane-fb2", "openrouter/vendor/third")],
            "router_settings": {"fallbacks": [{"lane": ["kept-fb1", "lane-fb2"]}]},
        },
        "quarantine": {"keep": ["kept-fb1"]},
        "dead": "kept-fb1",
        "chain": "lane",
        "expect_after": ["kept-fb1", "lane-fb2"],
    },
    {
        "name": "the local floor",
        "why": "ollama fails while it loads weights and answers a minute later; it is the last resort",
        "config": {
            "model_list": [deployment("code", "openrouter/vendor/primary"),
                           deployment("code-local", "ollama_chat/qwen3-coder"),
                           deployment("code-fb2", "openrouter/vendor/third")],
            "router_settings": {"fallbacks": [{"code": ["code-local", "code-fb2"]}]},
        },
        "quarantine": {},
        "dead": "code-local",
        "chain": "code",
        "expect_after": ["code-local", "code-fb2"],
    },
    {
        "name": "an ordinary dead link (the control)",
        "why": "a guard that refuses everything has not fixed anything - this one must still go",
        "config": {
            "model_list": [deployment("lane", "openrouter/vendor/primary"),
                           deployment("dead-fb1", "openrouter/vendor/gone"),
                           deployment("lane-fb2", "openrouter/vendor/third")],
            "router_settings": {"fallbacks": [{"lane": ["dead-fb1", "lane-fb2"]}]},
        },
        "quarantine": {},
        "dead": "dead-fb1",
        "chain": "lane",
        "expect_after": ["lane-fb2"],
    },
]


def main():
    before = hashlib.md5(io.open(REAL_CONFIG, "rb").read()).hexdigest()

    new = load("watch_new", WATCH)
    old = load("watch_old", WATCH_OLD)

    print("== the fixtures: one synthetic chain each, only one candidate for removal")
    for fixture in FIXTURES:
        dead, chain_name = fixture["dead"], fixture["chain"]
        verdicts = {dead: {"ok": False}}
        for entry in fixture["config"]["model_list"]:
            verdicts.setdefault(entry["model_name"], {"ok": True})
        print()
        print("  -- %s: %s" % (fixture["name"], fixture["why"]))

        removed_new, after_new, reloads = run_prune_dead(new, fixture["config"], verdicts, [dead],
                                                         fixture["quarantine"])
        removed_old, after_old, _ = run_prune_dead(old, fixture["config"], verdicts, [dead],
                                                   fixture["quarantine"])
        chain_new = chains_of(after_new).get(chain_name)
        chain_old = chains_of(after_old).get(chain_name)
        control = fixture["name"].endswith("(the control)")

        print("     before      %s" % fixture["config"]["router_settings"]["fallbacks"][0][chain_name])
        print("     old tool    %-28s removed=%s" % (chain_old, removed_old))
        print("     new tool    %-28s removed=%s" % (chain_new, removed_new))

        check("%s: the new tool %s it" % (fixture["name"], "removes" if control else "refuses"),
              chain_new == fixture["expect_after"],
              "chain is %s, expected %s" % (chain_new, fixture["expect_after"]))
        check("%s: %s" % (fixture["name"],
                          "it is reported as pruned" if control else "nothing is reported as pruned"),
              bool(removed_new) == control,
              "reported %s" % (removed_new,))
        check("%s: the live proxy was never reloaded" % fixture["name"],
              (len(reloads) == 1 and "litellm-reload" in reloads[0][0]) if control else not reloads,
              "reload calls: %s" % (reloads,))
        if not control:
            # Without this the fixture proves nothing: a chain the old tool also left alone would pass
            # the check above whether or not the guard exists.
            check("%s: the old tool would have removed it" % fixture["name"],
                  chain_old != fixture["expect_after"],
                  "the old tool left the chain as %s" % (chain_old,))
        else:
            check("%s: old and new agree" % fixture["name"], chain_old == chain_new,
                  "old %s vs new %s" % (chain_old, chain_new))

    # ----------------------------------------------------------------------------------------------
    print()
    print("== the real config, with today's `__failing__` treated as having failed twice")
    real = yaml.safe_load(io.open(REAL_CONFIG, encoding="utf-8").read()) or {}
    failing = sorted(json.load(io.open(REAL_STATE, encoding="utf-8")).get("__failing__") or [])
    total = len(chains_of(real))
    verdicts = {name: {"ok": False} for name in failing}
    print("  failing twice: %s" % ", ".join(failing))
    print("  chains in the live config: %d" % total)

    prune_guard.QUARANTINE = "/etc/litellm/quarantine.yaml"
    removed_new, after_new, reloads = run_prune_dead(new, real, verdicts, failing)
    removed_old, after_old, _ = run_prune_dead(old, real, verdicts, failing)
    print("  old tool: %d of %d chains touched" % (len(removed_old), total))
    print("  new tool: %d of %d chains touched" % (len(removed_new), total))

    check("the real config: the new tool touches 0 of %d chains" % total, not removed_new,
          "touched %s" % (removed_new,))
    check("the real config: the fix changed nothing live", removed_old == removed_new,
          "old %s vs new %s" % (removed_old, removed_new))
    check("the real config: every chain came back identical",
          chains_of(after_new) == chains_of(real))
    check("the real config: the proxy was not reloaded", not reloads)

    # ----------------------------------------------------------------------------------------------
    print()
    print("== model-prune's own guard, old decision against new, over every alias in the live config")
    counts = {}
    for entry in real.get("model_list") or []:
        counts[entry.get("model_name")] = counts.get(entry.get("model_name"), 0) + 1
    quarantine = yaml.safe_load(io.open("/etc/litellm/quarantine.yaml", encoding="utf-8").read()) or {}
    keep = prune_guard.keep_aliases(quarantine)
    local = prune_guard.local_aliases(real)
    protected = set(quarantine.get("keep") or []) | local

    disagreements = []
    for alias in sorted(counts):
        was = (alias in protected) or (counts[alias] <= 1 and len(counts) <= 1)
        now = prune_guard.refusal(alias, [name for name in counts if name != alias], keep, local) is not None
        if was != now:
            disagreements.append((alias, was, now))
    print("  aliases: %d   keep-listed: %d   local floor: %d" % (len(counts), len(keep), len(local)))
    print("  local floor is: %s" % ", ".join(sorted(local)))
    check("model-prune decides identically for all %d aliases" % len(counts), not disagreements,
          "%s" % (disagreements[:5],))

    old_source = io.open(PRUNE_OLD, encoding="utf-8").read()
    new_source = io.open(PRUNE, encoding="utf-8").read()
    check("the old expression is the one the pre-patch model-prune carried",
          "counts[alias] <= 1 and len(counts) <= 1" in old_source)
    check("the patched model-prune calls the shared function",
          "prune_guard.refusal(" in new_source
          and "elif counts[alias] <= 1 and len(counts) <= 1:" not in new_source)
    check("the local floor is defined in one place only",
          'startswith(("ollama", "openai/local", "hosted_vllm"))' not in new_source
          and "LOCAL_PREFIXES" in io.open("/usr/local/lib/free-llm/prune_guard.py", encoding="utf-8").read())

    # ----------------------------------------------------------------------------------------------
    print()
    check("the live config was never opened for writing",
          hashlib.md5(io.open(REAL_CONFIG, "rb").read()).hexdigest() == before)

    print()
    if FAILURES:
        print("%d check(s) FAILED: %s" % (len(FAILURES), "; ".join(FAILURES)))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
