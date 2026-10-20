# -*- coding: utf-8 -*-
"""Raise `code`/`review`/`reasoning` back to `min_quality: 70`, under the measurement the drop demanded.

`rig/.floor-60.py` (2026-09-07) lowered these three from 70 to 60 while the opencode purse was over its
ceiling, and wrote the condition for putting them back: "Restore 70 and re-measure ... not by the date".
`rig/.floors-back-60.py` tightened it: "raise this only with a measurement of a room that finishes".
The owner asked for exactly that test on 2026-09-13, so this raises the floor for the run and the
verdict is written into the note below by the same script once the room is done.

`plan` is deliberately left at 60: both prior scripts moved four lanes, this task names three, and
`plan` is the lane the rooms actually run on.

The guard's `floor_original` is moved with the policy. It is the value `model-guard` climbs back to
after it lowers a spent lane; left at 60 it would quietly cap the restored floor at 60 the first time
a window ran out, which is how the 2026-09-07 drop became permanent in the first place.
"""
import io
import json
import os
import re

POLICY = "/etc/litellm/providers.yaml"
GUARD = "/etc/litellm/guard.json"
LANES = ("code", "review", "reasoning")
TARGET = 70
SLUG = "floor70"
# The note is fenced. Matching it by its first words is what made the first run of this script stack
# three copies of its own comment: the continuation lines did not start with the marker, so nothing
# removed them. Everything between the fences goes, whatever it says, so the text can change freely.
OPEN = "# rig-model-03 >>"
CLOSE = "# << rig-model-03"

BODY = (
    "    # 70, restored from the emergency 60 of 2026-09-07 and under test right now with a room that\n"
    "    # runs a real task to completion - the condition .floor-60.py and .floors-back-60.py both\n"
    "    # wrote next to the drop. The verdict replaces these lines.\n"
)
NOTE = "    %s\n%s    %s\n" % (OPEN, BODY, CLOSE)


def install(path, text, mode=None):
    """Write `text` over `path` atomically, keeping the file's own permission bits.

    `mode` is given only when `path` does not exist yet (the backup): a sibling task lost
    `review-server`'s executable bit by letting a rewrite pick the umask instead of the original.
    """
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
        # drop our own earlier note, fence and all, so re-running does not stack it up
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
    if not os.path.exists(backup):                                 # keep the genuine pre-change copy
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
    print("  the guard now climbs back to %d for %s" % (TARGET, ", ".join(LANES)))

import yaml                                                        # noqa: E402 - after the edit on purpose

check = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
print("  on disk now: %s"
      % {lane: ((check.get("tiers") or {}).get(lane) or {}).get("min_quality")
         for lane in ("plan",) + LANES})
