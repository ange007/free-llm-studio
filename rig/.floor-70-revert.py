# -*- coding: utf-8 -*-
"""Put `code`/`review`/`reasoning` back to `min_quality: 60` after the 70 test of 2026-09-13.

70 was raised by `rig/.floor-70.py` to be measured with a room, and the plan check taken straight
afterwards said not to bother the room with it. `model-plan --check` at 70, against the same check at
60 ten minutes earlier, on the same gateway:

    tier        head at 60 (score)                     head at 70 (score)
    code        poolside/laguna-s-2.1:free   0.29      qwen3.7-max (opencode-go)          0.13
    review      z-ai/glm-5.3-flash           0.76      z-ai/glm-5.3-flash                 0.70
    reasoning   gpt-5.6-luna                 0.24      poolside/laguna-s-2.1:free         0.23

No lane went dead - every tier kept a head - but all three heads got worse by the planner's own
composite score, and the pool fell from 29 models to 20. The cause is in `model-plan`, not in the
models: `eligible()` accepts a model proven by our own measurement at our own request size only
`if proven and floor <= 60`, and `measured_agentic()` returns `min(50.0, ...)`, which even with
`quality_relief: 10` cannot reach 70. So a floor of 70 on an `agentic` tier discards every model
whose evidence is our own measurement - most of the free and NIM heads - and leaves the published
scores, which today are mostly opencode-go deployments measured at 0% reliability.

70 is a number from before that machinery existed. Restoring it does not restore the old behaviour;
it narrows the tiers onto a paid provider. This puts 60 back, and writes that where the next person
looks - `.floors-back-60.py` pointed at `rig-model-03` for this answer and now it is here rather than
in a task file nobody reads next to the policy.
"""
import io
import json
import os
import re

POLICY = "/etc/litellm/providers.yaml"
GUARD = "/etc/litellm/guard.json"
LANES = ("code", "review", "reasoning")
TARGET = 60
SLUG = "floor70revert"
OPEN = "# rig-model-03 >>"
CLOSE = "# << rig-model-03"

BODY = (
    "    # 60, and measured, not assumed. Raised to 70 on 2026-09-13 to test the restore this comment\n"
    "    # used to promise; `model-plan --check` at 70 put a worse head on all three tiers (code\n"
    "    # 0.29 -> 0.13, review 0.76 -> 0.70, reasoning 0.24 -> 0.23) and cut the pool 29 -> 20.\n"
    "    # `eligible()` counts our own measurement only while the floor is <= 60, and\n"
    "    # `measured_agentic()` is capped at 50, so 70 discards every free head proven at our request\n"
    "    # size and leaves the published scores - mostly opencode-go, measured at 0% reliability.\n"
    "    # 70 predates that scale. Do not raise this without changing the scale first.\n"
)
NOTE = "    %s\n%s    %s\n" % (OPEN, BODY, CLOSE)


def install(path, text, mode=None):
    """Write `text` over `path` atomically, keeping the file's own permission bits."""
    if mode is None:
        mode = os.stat(path).st_mode & 0o7777
    tmp = "%s.tmp-%s" % (path, SLUG)
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def rewrite(text):
    """Set the three lanes to TARGET and carry exactly one copy of NOTE above each."""
    lines, out, tier = text.splitlines(True), [], ""
    touched, fenced = [], False
    for line in lines:
        bare = line.rstrip("\n")
        if bare.startswith("  ") and not bare.startswith("    ") and bare.rstrip().endswith(":"):
            tier = bare.strip().rstrip(":")
        if tier in LANES and bare.strip() == OPEN:
            fenced = True
            continue
        if fenced:
            if bare.strip() == CLOSE:
                fenced = False
            continue
        if tier in LANES and re.match(r"^    min_quality:\s*\d+", bare):
            had = int(bare.split(":")[1].strip())
            out.append(NOTE)
            out.append("    min_quality: %d\n" % TARGET)
            touched.append((tier, had))
            continue
        out.append(line)
    return "".join(out), touched


text = io.open(POLICY, encoding="utf-8").read()
fresh, touched = rewrite(text)

if len(touched) != len(LANES):
    raise SystemExit("  [!!] found %d of %d agent floors in %s - refusing to guess"
                     % (len(touched), len(LANES), POLICY))

if fresh == text:
    print("  the three agent floors already read %d with this note - nothing to write" % TARGET)
else:
    import yaml                                                    # noqa: E402 - checked before install

    data = yaml.safe_load(fresh) or {}
    tiers = data.get("tiers") or {}
    for lane in LANES:
        if (tiers.get(lane) or {}).get("min_quality") != TARGET:
            raise SystemExit("  [!!] the rewritten policy does not parse to %s=%d" % (lane, TARGET))
    for lane, want in (("plan", 60), ("fast", 30), ("plan-paid", 80), ("bulk", 35)):
        if (tiers.get(lane) or {}).get("min_quality") != want:
            raise SystemExit("  [!!] %s moved to %s and this script must not touch it"
                             % (lane, (tiers.get(lane) or {}).get("min_quality")))

    backup = "%s.bak-%s" % (POLICY, SLUG)
    if not os.path.exists(backup):
        install(backup, text, os.stat(POLICY).st_mode & 0o7777)
    install(POLICY, fresh)
    print("  floors -> %d: %s" % (TARGET, ", ".join("%s %d->%d" % (t, h, TARGET) for t, h in touched)))

state = json.load(io.open(GUARD, encoding="utf-8"))
original = state.setdefault("floor_original", {})
if all(original.get(lane) == TARGET for lane in LANES):
    print("  the guard already treats %d as the origin for the three lanes" % TARGET)
else:
    original.update({lane: TARGET for lane in LANES})
    install(GUARD, json.dumps(state, ensure_ascii=False, indent=1))
    print("  the guard climbs back to %d for %s, not 70" % (TARGET, ", ".join(LANES)))

import yaml                                                        # noqa: E402 - after the edit on purpose

check = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
print("  on disk now: %s"
      % {lane: ((check.get("tiers") or {}).get(lane) or {}).get("min_quality")
         for lane in ("plan",) + LANES})
