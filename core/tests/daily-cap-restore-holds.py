# -*- coding: utf-8 -*-
"""`model-daily-cap` does not restore a parked model whose count still reaches its limit - one pass, one decision.

Measured 2026-10-24 on the reference gateway: a block dated in its provider's day (which ends 7 h after UTC midnight) was read
back through `route_for`, the first catalogue entry of that id - another provider, with the UTC day. From UTC midnight on, every
30-minute pass restored it ("blocked since" the day before) and parked it again ("21 of 20 in a day"), rewrote the policy and
re-planned with an urgent reload: 14 passes, 11 gateway restarts, until the provider's own day ended. Plain assertions, offline:
`python3 tests/daily-cap-restore-holds.py`.

  1. `still_spent`: a route of the parked id at or over the limit its provider named -> True; under it, no limit learned, another
     model, or a failed count -> False
  2. the pass: with the count still at the limit, a block whose date reads as yesterday stays (no "restored", no re-plan); with the
     count under it, the block is restored as before
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "lib"), os.path.join(HERE, "..", "litellm")]
os.environ.setdefault("PROVIDER_REGISTRY", os.path.join(HERE, "..", "litellm", "providers-registry.json"))
WORK = tempfile.mkdtemp(prefix="daily-cap-restore-")
os.environ["FREE_LLM_ETC"] = WORK

PATH = os.path.join(HERE, "..", "litellm", "model-daily-cap")
spec = importlib.util.spec_from_file_location("daily_cap_restore", PATH,
                                              loader=importlib.machinery.SourceFileLoader("daily_cap_restore", PATH))
cap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cap)

failed = []


def check(claim, ok, detail=""):
    if ok:
        print("  ok    %s" % claim)
    else:
        failed.append(claim)
        print("  FAIL  %s%s" % (claim, "  " + str(detail) if detail else ""))


# ------------------------------------------------------------------------------------------------ 1
print("1. still_spent reads the count of the parked id's routes against the limit their provider named")
said = {"model-x": 20}
check("21 of 20 on a route of the parked id: still spent", cap.still_spent("vendor/model-x", {"prov/model-x": 21}, said))
check("exactly the limit: still spent", cap.still_spent("vendor/model-x", {"prov/model-x": 20}, said))
check("under the limit: not spent", not cap.still_spent("vendor/model-x", {"prov/model-x": 19}, said))
check("no limit learned: not spent", not cap.still_spent("vendor/model-x", {"prov/model-x": 500}, {}))
check("another model's count: not spent", not cap.still_spent("vendor/model-x", {"prov/model-y": 500}, {"model-y": 20}))
check("no count at all (the query failed): not spent", not cap.still_spent("vendor/model-x", {}, said))

# ------------------------------------------------------------------------------------------------ 2
print("2. a pass keeps a block whose count still reaches the limit, and restores it once it does not")
POLICY = """enabled: [prov]
tiers: {}
deny:
  vendor/model-x:
    reason: "daily limit (2026-10-23), spent 21 of 20"
    kind: temporal
    exact: true
    until: '2026-10-24'
"""


def run_pass(count):
    """main() on POLICY with the count of the parked route `count`; returns (the notes it made, whether it re-planned)."""
    policy = os.path.join(WORK, "providers.yaml")
    with open(policy, "w", encoding="utf-8") as handle:
        handle.write(POLICY)
    cap.POLICY = policy
    planned, notes = [], []
    cap.counts_today = lambda now=None: {"prov/model-x": count}
    cap.learned_day_limits = lambda now=None: {"model-x": 20}
    cap.block_day = lambda name, now=None: "2026-10-24"          # the date it is read in: a day after the block's own
    cap.check_pauses = lambda text, today, dry_run=False, now=None: (text, [])
    cap.check_relapse = lambda text, today, dry_run=False: (text, [])
    cap.probe_primaries = lambda text, today, dry_run=False: (text, [])
    cap.refusal_storms = lambda text, today, dry_run=False: (text, [])
    cap.owner_cap_pauses = lambda text, now, dry_run=False: (text, [])
    cap.tokens_today = lambda: {}
    cap.probe_tokens_today = lambda: {}
    cap.token_caps = lambda text: {}
    cap.route_for = lambda name: None
    cap.save = lambda text, original: notes.append(text) or True
    cap.rebuild = lambda: planned.append(1) or "Proxy restart: ok"
    cap.hook.notify = lambda *a, **k: None
    cap.subprocess.run = lambda *a, **k: type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    printed = []
    cap.print = lambda *a, **k: printed.append(" ".join(str(x) for x in a))     # the module's own name shadows the builtin
    sys.argv = ["model-daily-cap"]
    try:
        cap.main()
    finally:
        del cap.print
    return printed, planned


printed, planned = run_pass(21)
check("still 21 of 20: no 'restored', no 'removed', no re-plan", not any("restored" in p or "removed" in p for p in printed)
      and not planned, printed)
printed, planned = run_pass(3)
check("3 of 20 (its day has turned): restored and re-planned once", any(p.startswith("restored vendor/model-x") for p in printed)
      and planned == [1], printed)

if failed:
    print("FAILED: %d claim(s)" % len(failed))
    sys.exit(1)
print("all claims hold")
