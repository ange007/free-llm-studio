# -*- coding: utf-8 -*-
"""A provider out of the planning (refusing everything, or paused) heads no lane: not through its paid switch, not through a lead or a
last-chance mark.

Measured 2026-11-01 on one gateway (`model-plan --check --no-verify`, read-only): the planner printed "<provider> is refusing everything
(HTTP 403 - not available on this plan) - out of the planning until that changes", then put the provider straight back - its paid switch
was on - and its model headed `lead` (the presiding service: planning, splitting, review) and `last-chance` through the provider's marks.
Plain assertions, no pytest: `python3 tests/marked-lanes-skip-providers-out-of-planning.py`. Nothing under /etc/litellm is read: the
planner's own first phases (`gather`, `build_pool`) and the marked lanes' selection run over a scratch world.

  1. a provider marked first for `lead` and `last-chance`, paid on, refusing everything: in neither lane; the next marked provider heads both
  2. the same provider answering: it heads both again (the rule removes only what is out)
  3. paused (the policy's `paused:`) is out the same way
"""
import argparse
import contextlib
import importlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "lib"), os.path.join(HERE, "..", "litellm")]
os.environ.setdefault("PROVIDER_REGISTRY", os.path.join(HERE, "..", "litellm", "providers-registry.json"))
MODEL_PLAN_PATH = os.path.join(HERE, "..", "litellm", "model-plan")

failed = []


def check(claim, ok, detail=""):
    if ok:
        print("  ok    %s" % claim)
    else:
        failed.append(claim)
        print("  FAIL  %s%s" % (claim, "  " + str(detail) if detail else ""))


def load_model_plan(scratch):
    """A fresh `model-plan` module with every store path redirected under `scratch` (as tests/lane-heads-capacity-bound-apart.py does)."""
    for loaded in [n for n in sys.modules if n == "modelplan" or n.startswith("modelplan.")]:
        del sys.modules[loaded]
    live = os.path.join(scratch, "not-etc-litellm")
    os.makedirs(live, exist_ok=True)
    name = "model_plan_outplan_%d" % id(scratch)
    loader = importlib.machinery.SourceFileLoader(name, MODEL_PLAN_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    with open(os.path.join(HERE, "..", "litellm", "modelplan", "moves.json"), encoding="utf-8") as fh:
        owners = json.load(fh)
    for attr, filename in (("CATALOG", "model-catalog.json"), ("RELIABILITY", "reliability.json"), ("TOKENS", "tokens.json"),
                           ("HEALTH_FILE", "health.json"), ("PROVIDER_STATE_FILE", "providers-state.json"), ("USAGE", "usage.json"),
                           ("BIG_BENCH", "bench-big.json"), ("PROBE_STORE_FILE", "probe.json"), ("ENV_FILE", ".env"),
                           ("STEPPED_OFF", "stepped-off.json"), ("QUALITY_INDEX", "quality-index.json"),
                           ("OUTCOMES_FILE", "model-outcomes.json"), ("ROOM_WINDOW_FILE", "room-window.json")):
        path = os.path.join(live, filename)
        setattr(module, attr, path)
        if attr in owners:
            setattr(importlib.import_module("modelplan." + owners[attr]), attr, path)
    module.plan_limits.FILE = os.path.join(live, "model-limits.json")
    module.gateway_store.CONFIG = os.path.join(live, "config.yaml")
    module.gateway_store.POLICY = os.path.join(live, "providers.yaml")
    module.gateway_store.PLAN_LOCK = os.path.join(live, "model-plan.lock")
    return module, live


def model(id_, rating):
    return {"id": id_, "quality": rating, "context": 262144, "free": True, "tool_call": True, "tools_ok": True,
            "categories": {"overall": rating, "agentic": rating, "coding": rating, "reasoning": rating}}


# Providers of the registry, each with a key: the first marked first, the second next, the third unmarked (the room lanes' pool, which a
# run needs to plan at all). Which ones does not matter.
FIRST, NEXT, PLAIN = "modelscope", "groq", "cerebras"

scratch = tempfile.mkdtemp(prefix="out-of-planning-")
try:
    module, live = load_model_plan(scratch)
    import yaml
    state, preview = importlib.import_module("modelplan.state"), importlib.import_module("modelplan.preview")
    marked, stores = importlib.import_module("modelplan.marked"), importlib.import_module("modelplan.stores")
    with open(os.path.join(live, ".env"), "w", encoding="utf-8") as fh:
        for prov in (FIRST, NEXT, PLAIN):
            fh.write("%s=test-not-a-key\n" % stores.key_env(prov).split("/", 1)[1])
    with open(os.path.join(live, "model-catalog.json"), "w", encoding="utf-8") as fh:
        json.dump({"models": {FIRST: [dict(model("vendor/first-strong", 80.0), provider=FIRST)], NEXT: [dict(model("vendor/next-good", 70.0), provider=NEXT)],
                              PLAIN: [dict(model("vendor/room-model", 60.0), provider=PLAIN)]}}, fh)
    policy = {"enabled": [FIRST, NEXT, PLAIN], "paid": {FIRST: True}, "lead": {FIRST: 1, NEXT: 2}, "last_chance": {FIRST: 1, NEXT: 2},
              "tiers": {"code": {"want": "quality", "min_quality": 10}}}

    def run_with(provider_state, paused=None):
        """`gather` and `build_pool` over the scratch world, then the two marked lanes' selection; returns ({lane: [provider/id]}, printed)."""
        with open(os.path.join(live, "providers.yaml"), "w", encoding="utf-8") as fh:
            yaml.safe_dump(dict(policy, **({"paused": paused} if paused else {})), fh)
        with open(os.path.join(live, "providers-state.json"), "w", encoding="utf-8") as fh:
            json.dump({"providers": provider_state}, fh)
        state.reset() if hasattr(state, "reset") else None
        args = argparse.Namespace(check=True, write=False, verify=False, no_verify=True, reprobe=False, score=False)
        run = state.Run(args=args, only=set())
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            for phase in (preview.gather, preview.build_pool):
                code = phase(run)
                if code is not None:
                    return {"stopped": code}, said.getvalue()
            lead = marked.plan_lead(run.pool.models, run.pool.lead_pool, run.inputs.pol, run.pool.lead_tail)
            queue = marked.plan_last_chance(run.pool.lc_models, run.inputs.pol, run.pool.queue_tail)
        name = lambda rows: ["%s/%s" % (r.get("provider"), r.get("id")) for r in rows]
        return {"lead": name(lead), "last-chance": name(queue)}, said.getvalue()

    refusing = {FIRST: {"basket": FIRST, "state": "failing", "last_error": "HTTP 403", "answers": False}}
    print("1. the first marked provider refuses everything")
    got, said = run_with(refusing)
    check("the run says it is out of the planning", "%s is refusing everything" % FIRST in said, said[-2000:])
    check("`lead` is headed by the next marked provider", (got.get("lead") or [""])[0] == NEXT + "/vendor/next-good", got)
    check("... and the refusing provider is nowhere in it", not any(r.startswith(FIRST + "/") for r in got.get("lead") or []), got)
    check("`last-chance` too", (got.get("last-chance") or [""])[0] == NEXT + "/vendor/next-good"
          and not any(r.startswith(FIRST + "/") for r in got.get("last-chance") or []), got)

    print("2. the same provider answering")
    got, said = run_with({FIRST: {"basket": FIRST, "state": "working", "answers": True}})
    check("it heads `lead` again (marked first, rated higher)", (got.get("lead") or [""])[0] == FIRST + "/vendor/first-strong", got)
    check("... and `last-chance`", (got.get("last-chance") or [""])[0] == FIRST + "/vendor/first-strong", got)

    print("3. paused by the policy")
    got, said = run_with({}, paused={FIRST: {"retry_after": "2099-01-01", "reason": "the owner paused it"}})
    check("a paused provider heads neither lane either",
          (got.get("lead") or [""])[0] == NEXT + "/vendor/next-good" and (got.get("last-chance") or [""])[0] == NEXT + "/vendor/next-good", got)
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("")
if failed:
    print("%d check(s) failed" % len(failed))
    sys.exit(1)
print("all out-of-planning checks hold")
sys.exit(0)
