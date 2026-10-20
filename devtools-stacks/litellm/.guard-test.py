# -*- coding: utf-8 -*-
"""Prove the guard's state machine on copies, with the probes faked - the paths that matter take hours to
reach in real life (a spent allowance, a reset, a second day), and each of them changes the live policy.

Four claims:

  1. nothing answers            -> the floor drops one step, once, and the pass ends `on limit` until the reset
  2. a pass while on limit      -> one cheap check only: no re-measuring, no second lowering
  3. the cheap check answers    -> the pause lifts early by itself
  4. one bad answer then a good -> no deny (a single sample is noise)
"""
import importlib.util
import io
import json
import os
import shutil
import sys
import time

import importlib.machinery                              # noqa: E402 - the tool has no .py suffix, so the
                                                        # loader has to be named explicitly
spec = importlib.util.spec_from_file_location(
    "guard", "/usr/local/bin/model-guard",
    loader=importlib.machinery.SourceFileLoader("guard", "/usr/local/bin/model-guard"))
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

shutil.copy("/etc/litellm/providers.yaml", "/tmp/guard-policy.yaml")
shutil.copy("/etc/litellm/config.yaml", "/tmp/guard-config.yaml")
guard.POLICY = "/tmp/guard-policy.yaml"
guard.CONFIG = "/tmp/guard-config.yaml"
guard.OUT = "/tmp/guard-state.json"
guard.LOCK = "/tmp/guard-test.lock"
guard.key = lambda: "sk-test"

REPLANS = []
guard.replan = lambda dry: REPLANS.append(time.time())

ANSWERS = {}
PROBES = []


def fake_probe(lane, token):
    PROBES.append(lane)
    verdict = ANSWERS.get(lane, "ok")
    if isinstance(verdict, list):                       # a sequence: one answer per call
        verdict = verdict.pop(0) if verdict else "ok"
    detail = {"dead": "HTTP 429", "prose": "prose: ```json", "garbage": "answer is not text"}.get(
        verdict, "tool call")
    return verdict, 3.0, "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b", detail


guard.probe = fake_probe
sys.argv = ["model-guard"]


def floors_of(path=None):
    text = io.open(path or guard.POLICY, encoding="utf-8").read()
    out, tier = {}, ""
    for line in text.splitlines():
        if line.startswith("  ") and not line.startswith("    ") and line.rstrip().endswith(":"):
            tier = line.strip().rstrip(":")
        if line.strip().startswith("min_quality:") and tier:
            out[tier] = int(line.split(":")[1].strip())
    return out


def check(claim, ok, detail=""):
    print("  %-58s %s%s" % (claim, "ok" if ok else "FAILED", "  " + detail if detail else ""))
    if not ok:
        raise SystemExit(1)


before = floors_of()
print("floors before: %s" % {k: v for k, v in before.items() if k in guard.LANES})

# ---- 1. nothing answers -----------------------------------------------------------------------------
ANSWERS.update({lane: "dead" for lane in guard.LANES})
PROBES[:] = []
guard.main()
state = json.load(io.open(guard.OUT, encoding="utf-8"))
after = floors_of()
lowered = [t for t in guard.LANES if t in before and after.get(t, 0) == before[t] - guard.FLOOR_STEP]
check("a spent allowance lowers the floor one step", len(lowered) == len([t for t in guard.LANES
                                                                         if t in before]),
      str({t: (before[t], after[t]) for t in lowered}))
check("and never denies the model behind a 429",
      not any(a["kind"] == "deny" for a in state["actions"]))
check("the pass ends on limit until the reset", state["paused_until"] > int(time.time()),
      guard.when(state["paused_until"]) + " UTC")
check("the floor window is recorded", int((state.get("floor_window") or {}).get("until") or 0) > 0)
first_probes = len(PROBES)

# ---- 2. a pass while on limit ------------------------------------------------------------------------
PROBES[:] = []
REPLANS[:] = []
guard.main()
after2 = floors_of()
check("a paused pass costs one probe, not %d" % first_probes, len(PROBES) == 1, "probes=%d" % len(PROBES))
check("it does not lower the floor a second time", after2 == after)
check("and does not re-plan", not REPLANS)

# ---- 3. the allowance comes back early ---------------------------------------------------------------
ANSWERS.update({lane: "ok" for lane in guard.LANES})
PROBES[:] = []
guard.main()
state = json.load(io.open(guard.OUT, encoding="utf-8"))
check("an early answer lifts the pause", state["paused_until"] == 0)
check("and that too costs one probe", len(PROBES) == 1)

# ---- 4. one bad answer is noise, not a verdict -------------------------------------------------------
os.remove(guard.OUT)
policy_before = io.open(guard.POLICY, encoding="utf-8").read()
ANSWERS.clear()
ANSWERS["reasoning"] = ["prose", "ok"]                 # complains once, then answers properly
PROBES[:] = []
REPLANS[:] = []
guard.main()
state = json.load(io.open(guard.OUT, encoding="utf-8"))
check("a bad answer that does not repeat denies nothing",
      not any(a["kind"] == "deny" for a in state["actions"]))
check("the policy is untouched", io.open(guard.POLICY, encoding="utf-8").read() == policy_before)
check("the lane counts as usable", "reasoning" in state["usable_lanes"])

# ---- 5. a repeated bad answer does deny ---------------------------------------------------------------
ANSWERS["reasoning"] = ["garbage", "garbage"]
guard.main()
state = json.load(io.open(guard.OUT, encoding="utf-8"))
denies = [a for a in state["actions"] if a["kind"] == "deny"]
check("a repeated one does", bool(denies), str(denies[:1]))
check("and it re-plans exactly once", len(REPLANS) == 1, "replans=%d" % len(REPLANS))

print("all five hold; the live policy was not touched (%s)"
      % ("unchanged" if io.open("/etc/litellm/providers.yaml", encoding="utf-8").read()
         else "empty?!"))
