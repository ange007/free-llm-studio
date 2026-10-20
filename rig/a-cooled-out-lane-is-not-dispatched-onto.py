#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`rig-autodispatch` refuses a lane the router has cooled out, and names it. Run on the devtools host.

For `rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal` (and its sibling, the
nineteen-day cooldown). On 2026-09-22 three rooms dispatched onto `review` died within 20 minutes on
`No deployments available for selected model, Try again in 1710806 seconds`, while the snapshot this gate
reads said `google 3.7% of 14400`, `nim 0.2%` - every free provider almost unused. Both were true: the
allowance counts calls, and a deployment in the router's cooldown makes none.

`usage.json` now carries `cooldowns` (written by `model-usage-json` from `model-cooldowns --json`, which
reads the router's own list via `/etc/litellm/cooldown_bound.py`): `lanes_out` - model groups whose every
deployment is cooled - with `back_in` seconds measured at `checked`. This gate refuses when every alias
the lane's chain reaches (`lane_chain()`) is in `lanes_out` and still cooled now, and says which aliases
and for how long. A lane with any alias left eligible is not refused - the same "has this lane anywhere
left to go" question the headroom check asks.

An absent or unknown `cooldowns` block changes nothing (a snapshot from before this field, or a proxy
without the module): the rest of the gate is unchanged and still refuses every other unknown.

Idempotent; `<file>.bak-a-cooled-out-lane` first (only if absent); `ast.parse` before install; temp file +
fsync + `os.replace`, mode kept; asserted afterwards.
"""
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "a-cooled-out-lane"
TARGET = "/usr/local/bin/rig-autodispatch"
MARK = "def cooled_out(data, lane, links):"

ANCHOR_FN = "def budget_ok(lane, links):\n"
NEW_FN = '''def cooled_out(data, lane, links):
    """A refusal line when the router holds every alias this lane reaches in cooldown, else "".

    rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal: three rooms on `review`
    died on `No deployments available ... Try again in 1710806 seconds` while this gate read 96% of the
    day left. `usage.json` `cooldowns.lanes_out` is the router's own list (`model-cooldowns`), with
    `back_in` measured at `cooldowns.checked`. Unknown or absent says nothing either way.
    """
    cooldowns = data.get("cooldowns") or {}
    if not cooldowns.get("known"):
        return ""
    out = cooldowns.get("lanes_out") or {}
    checked = float(cooldowns.get("checked") or data.get("written") or 0)
    aliases = []
    for alias, _service in links:
        if alias not in aliases:
            aliases.append(alias)
    if not aliases:
        return ""
    left = {}
    for alias in aliases:
        row = out.get(alias)
        if not row:
            return ""
        remaining = checked + float(row.get("back_in") or 0) - time.time()
        if remaining <= 0:
            return ""
        left[alias] = remaining
    return ("lane %s is cooled out: the router holds every deployment of all %d alias(es) it reaches in "
            "cooldown (%s) - a room started now dies on `No deployments available` at its first call"
            % (lane, len(aliases), ", ".join("%s back in %.0f min" % (alias, left[alias] / 60.0)
                                             for alias in aliases)))


def budget_ok(lane, links):
'''

ANCHOR_USE = '''    if age_min > SNAPSHOT_MAX_MIN:
        return False, ("the usage snapshot is %.0f min old (limit %.0f; litellm-usage-push runs every 15) "
                       "- the day's spend is a guess, so no room starts on it" % (age_min, SNAPSHOT_MAX_MIN))
'''
NEW_USE = ANCHOR_USE + '''    cooled = cooled_out(data, lane, links)
    if cooled:
        return False, cooled
'''


def die(why):
    print("NOT PATCHED: " + why)
    sys.exit(1)


def main():
    text = io.open(TARGET, encoding="utf-8").read()
    new = text
    if MARK not in new:
        for anchor in (ANCHOR_FN, ANCHOR_USE):
            if new.count(anchor) != 1:
                die("anchor found %d times, expected once: %r" % (new.count(anchor), anchor[:60]))
        new = new.replace(ANCHOR_FN, NEW_FN, 1).replace(ANCHOR_USE, NEW_USE, 1)
    if new == text:
        print("nothing to change (already installed)")
    else:
        ast.parse(new)
        backup = "%s.bak-%s" % (TARGET, SLUG)
        if not os.path.exists(backup):
            shutil.copy2(TARGET, backup)
        mode = os.stat(TARGET).st_mode & 0o7777
        temporary = TARGET + ".tmp-" + SLUG
        with io.open(temporary, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(new)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, TARGET)
        print("installed %s" % TARGET)
    live = io.open(TARGET, encoding="utf-8").read()
    ast.parse(live)
    if MARK not in live or "cooled = cooled_out(data, lane, links)" not in live:
        die("the live file does not carry the change")
    backup = "%s.bak-%s" % (TARGET, SLUG)
    if os.path.exists(backup) and io.open(backup, encoding="utf-8").read() == live:
        die("the live file is identical to its backup")
    print("ok %s md5 %s" % (TARGET, hashlib.md5(live.encode("utf-8")).hexdigest()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
