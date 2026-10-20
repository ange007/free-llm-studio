# -*- coding: utf-8 -*-
"""rig-model-27: widen the tool-call refresh timer's reach, and stop its clock calling a legacy record fresh.

Measured 2026-09-13 (docs/TASKS/rig-model-27-the-refresh-timer-reaches-ten-of-188-records.md):
`routes_from_config()`'s `fb<=2` cap yielded single digits a night out of 188 store records (the task's own
evidence: 11, then 7 a few hours later on a live re-check, then 10 on the night this patch was written -
`model-plan` replans the tier chains nightly, so the absolute count drifts, but it never left single digits).
Three unattended nights drained 2, 1 and 2 routes against a `--limit 12` that never bound. Widening the cap
to reach every position in the 7 recognised tiers' own fallback chains - not every deployment in
`config.yaml`, which was costed at ~4x for standalone/reserve lanes that never get promoted into a tier -
was costed at roughly +15 to +30 extra small requests a night in steady state: three orders of magnitude
below the `background_health_checks` load `rig-model-12` measured and killed, and with a real reader
(`model-plan --check`) where that one had none. It closes the gap for 6 identified fallback positions, 2 of
which (`code-fb6`, `plan-paid-fb5`) had no tool-call evidence of any kind despite a clock that called them
"checked".

Second, separate fix, same file: `age_of()` judged staleness off `last_checked`, which any run touches -
`--tools-only` included, even though that mode gets no gateway verdict at all if the model can't be reached.
`mistral:codestral-2508` proved this live: `tools_path: direct (legacy, pre-2026-09-09)`, no `tools_when`
ever recorded, yet `last_checked` recent enough to read as "fresh" and be skipped for another fortnight. In
`--tools-only` mode (the only mode this timer ever runs in) the clock now reads `tools_when` instead, so a
record with no tool-call verdict reads as never-measured regardless of what else touched it; a full
(non-`--tools-only`) run is unchanged.

Two files, two independent fixes, each idempotency-checked on its own so a second run says so and changes
nothing:
  1. /usr/local/bin/model-context-bench - routes_from_config()'s fb-depth cap, and age_of()'s clock.
  2. /etc/systemd/system/model-bench-refresh.service - the unit's own comment, which promised a reach
     ("every deployment ... inside a week") the tool never had even before this fix.

Usage: python3 the-refresh-timer-reaches-ten-of-188-records.py [tool-path] [unit-path]
Defaults to the live installed paths; pass a copy of each to prove the patch before installing it.
"""
import ast
import io
import os
import subprocess
import sys

SLUG = "the-refresh-timer-reaches-ten-of-188-records"
TOOL = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/model-context-bench"
UNIT = sys.argv[2] if len(sys.argv) > 2 else "/etc/systemd/system/model-bench-refresh.service"


def write_back(path, original, text):
    backup = path + ".bak-" + SLUG
    if not os.path.exists(backup):
        with io.open(backup, "w", encoding="utf-8", newline="") as f:
            f.write(original)
    tmp = path + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# ---- 1. routes_from_config(): every position in a recognised tier's own chain, not just fb1/fb2 -----------

original = io.open(TOOL, encoding="utf-8").read()
text = original
changed = []

CAP_OLD = '''            alias = name if (base in TIER_NAMES and (not step or int(step.group(1)) <= 2)) else None'''
CAP_NEW = '''            # rig-model-27, 2026-09-13: every position in a recognised tier's own fallback chain is
            # eligible now, not only fb1/fb2 - the cost is roughly +15 to +30 extra small requests/night in
            # steady state (see the task file for the full table). Deliberately not widened to every
            # deployment in config.yaml: that option costs ~4x for standalone/reserve lanes that never get
            # promoted into a tier.
            alias = name if base in TIER_NAMES else None'''

if "alias = name if base in TIER_NAMES else None" in text:
    print("  routes_from_config(): already widened")
elif CAP_OLD in text:
    text = text.replace(CAP_OLD, CAP_NEW, 1)
    changed.append("routes_from_config widened")
else:
    raise SystemExit("routes_from_config()'s fb-cap line is not as expected - refusing to guess")

AGE_OLD = '''        def age_of(route):
            provider, _, model = route.partition(":")
            record = known.get("%s|%s" % (provider, model)) or {}
            when = str(record.get("last_checked") or record.get("when") or "")[:10]'''
AGE_NEW = '''        def age_of(route):
            provider, _, model = route.partition(":")
            record = known.get("%s|%s" % (provider, model)) or {}
            # rig-model-27, 2026-09-13: a --tools-only run (this timer's only mode) must not be judged
            # fresh by `last_checked`, which every run touches whether or not it obtained a gateway
            # verdict - `mistral:codestral-2508` was "7 days fresh" by that clock while its tools_path was
            # still a legacy direct one with no tools_when ever set. In tools-only mode the clock is
            # tools_when instead (missing = never measured = the oldest thing there is); a full run that
            # also runs the size benchmark is unchanged.
            if args.tools_only:
                when = str(record.get("tools_when") or "")[:10]
            else:
                when = str(record.get("last_checked") or record.get("when") or "")[:10]'''

if "if args.tools_only:" in text and 'record.get("tools_when")' in text:
    print("  age_of(): already reads tools_when in --tools-only mode")
elif AGE_OLD in text:
    text = text.replace(AGE_OLD, AGE_NEW, 1)
    changed.append("age_of() tools_only-aware")
else:
    raise SystemExit("age_of()'s body is not as expected - refusing to guess")

if changed:
    ast.parse(text)
    write_back(TOOL, original, text)
    try:
        os.chmod(TOOL, 0o755)
    except OSError:
        pass
    print("  patched %s: %s" % (TOOL, ", ".join(changed)))
else:
    print("  %s: nothing to do" % TOOL)

# ---- 2. the unit's own comment: state the reach it actually has, not the reach it never had ----------------

unit_original = io.open(UNIT, encoding="utf-8").read()
unit_text = unit_original

COMMENT_OLD = """# Twelve routes a night, tool call only: three small requests each. Every deployment in the config is
# re-measured inside a week, against the 14 days the planner treats as current."""
COMMENT_NEW = """# Twelve routes a night, tool call only: three small requests each. Reaches every position in the
# seven recognised tiers' own fallback chains (typically a double-digit route count, not a fixed one -
# model-plan replans nightly) - not every deployment in config.yaml; standalone/reserve lanes outside
# those chains are not measured here. See rig-model-27 for the reach and cost this was measured against."""

if "Reaches every position in the" in unit_text:
    print("  unit comment: already corrected")
elif COMMENT_OLD in unit_text:
    unit_text = unit_text.replace(COMMENT_OLD, COMMENT_NEW, 1)
    write_back(UNIT, unit_original, unit_text)
    subprocess.run(["systemctl", "daemon-reload"], check=False)
    print("  patched %s" % UNIT)
else:
    raise SystemExit("the unit's comment is not as expected - refusing to guess")
