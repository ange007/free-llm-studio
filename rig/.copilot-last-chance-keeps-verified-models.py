#!/usr/bin/env python3
"""The `last-chance` queue judges a last-hope (Copilot) model on `lead`'s rating, so verified models stay in it.

rig-model-2026-10-04-last-chance-keeps-verified-copilot-models. After the verdicts were installed, `model-plan`
printed "last-chance: no Copilot model is usable on free_limited_copilot - Copilot is left out" although gpt-4.1
and gpt-4o were verified usable and placed in `lead`. Cause: `plan_last_chance` judged the last-hope rows on the
queue's tier - rating `agentic`, floor 50 - where gpt-4.1 is 21.2 and gpt-4o 4.7 (imputed), so `eligible()`
dropped them before `last_hope_verified` saw them; `lead` rates `overall` against a floor of 40 (49 and 47) and
keeps them. The change: `last_hope_tier()` gives the last-hope rows the queue's request size but lead's rating
and floor.

  gateway (104)   /usr/local/bin/model-plan   + `last_hope_tier`, used by `plan_last_chance` for the last-hope rows

Patched by exact context from the unified diff below, against the repo at `BASE`; the live md5 is printed against
BASE's, and a drifted file is patched only if every hunk's context is still there (a miss exits non-zero having
written nothing). Nothing is restarted here.

Usage:  python3 this.py [--root DIR] [--apply]      (no --apply: report only, nothing is written)
Idempotent: a second run says "already installed". The file keeps a .bak-copilot-last-chance-rating copy.
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "copilot-last-chance-rating"
BASE = "6b7d67c"
# repo path -> (live path, "md5 at BASE:md5 after the patch is applied to BASE")
HOSTS = {
    "gateway": {
        "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan",
                                               "a261a6c2809a9ecde13592b3060d1616:ac20ac20d0260d34b9ad8014e053b9b1"),
    },
}

STEPS = {"gateway": """
Installed. Next, as root on the gateway (104). No Copilot request is spent: the verdicts are kept.

  1. /usr/local/bin/model-plan --apply         # preview: `== last-chance` now lists gpt-4.1 and gpt-4o
                                               # and the "no Copilot model is usable" line is gone
  2. /usr/local/bin/model-plan --apply --write # installs the lanes and reloads litellm
"""}

DIFF = r'''diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 98e6b3b..49fe085 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -1626,10 +1626,11 @@ def plan_last_chance(marked, pol, hope=()):
     for row in hopeful:
         for flag in LANE_FLAGS:
             row.pop(flag, None)
-    hopeful = [row for row in hopeful if eligible(row, tier, pol, LAST_CHANCE_LANE) and row.get("tool_call")]
-    normalize_pool(hopeful, LAST_CHANCE_LANE, tier)
+    hope_tier = last_hope_tier(tier, pol)
+    hopeful = [row for row in hopeful if eligible(row, hope_tier, pol, LAST_CHANCE_LANE) and row.get("tool_call")]
+    normalize_pool(hopeful, LAST_CHANCE_LANE, hope_tier)
     for row in hopeful:
-        weighted_score(row, tier.get("want") or "quality", tier, LAST_CHANCE_LANE)
+        weighted_score(row, hope_tier.get("want") or "quality", hope_tier, LAST_CHANCE_LANE)
     hopeful = sorted(hopeful, key=lambda row: stable_key(row, LAST_CHANCE_LANE))
     hopeful = last_hope_verified(hopeful, pol, LAST_CHANCE_LANE)
     hopeful = hopeful[:int(pol.get("last_hope_per_lane") or LAST_HOPE_PER_LANE)]
@@ -1882,6 +1883,15 @@ def last_hope_capacity(prov, row, pol):
     return COPILOT.per_day_for(answer, row.get("premium_multiplier"))
 
 
+def last_hope_tier(tier, pol):
+    """The `last-chance` tier as the last-hope rows are judged by: the queue's request size, but the rating
+    and the floor of `lead` (`overall`, 40). The queue's own `agentic` rating suits the marked providers'
+    long agent loops; for a last hope it is imputed (gpt-4.1 21.2, gpt-4o 4.7, measured 2026-10-04 against a
+    floor of 50) and dropped every verified Copilot model, which `lead` at 40 on `overall` keeps."""
+    lead = lead_tier(pol)
+    return dict(tier, rating_category=lead["rating_category"], min_quality=lead["min_quality"])
+
+
 def last_hope_verified(rows, pol, lane):
     """`rows` (a lane's last-hope candidates, best first) without the Copilot models this plan refuses or has
     not been shown to allow. `/models` cannot tell them apart (kimi-k3 and gpt-5-mini read like gpt-4.1 and the
'''


def split_diff(text):
    """{repo path: [[(op, line), ...]]} from a `git diff` (modified files only, no binary files)."""
    files, hunks, hunk = {}, None, None
    for line in text.split("\n"):
        if line.startswith("diff --git "):
            hunks, hunk = [], None
            files[line.split(" b/", 1)[1].strip()] = hunks
        elif hunks is None:
            continue
        elif line.startswith("@@"):
            hunk = []
            hunks.append(hunk)
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
        elif line.startswith("\\"):
            sys.exit("a diff line without a trailing newline is not supported: " + line)
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def patch_text(src, hunks, path):
    """(new text, state): "done" when every hunk is already in, else "applied". Exits on a miss."""
    lines = src.split("\n")
    todo, done = [], 0
    for hunk in hunks:
        old = [t for op, t in hunk if op in " -"]
        new = [t for op, t in hunk if op in " +"]
        if find(lines, new):
            done += 1
        else:
            todo.append((old, new))
    if not todo:
        return src, "done"
    if done:
        sys.exit("%s: some hunks are already in and some are not - a partial install, look before going on" % path)
    for old, new in todo:
        where = find(lines, old)
        if len(where) != 1:
            sys.exit("%s: a hunk's context was found %d times (the live file has drifted from %s): %r"
                     % (path, len(where), BASE, old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines), "applied"


def check(text, real):
    first = text.split("\n", 1)[0]
    if real.endswith(".py") or (first.startswith("#!") and "python" in first):
        ast.parse(text)


def md5(data):
    return hashlib.md5(data).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", choices=sorted(HOSTS), default="gateway")
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write; without it nothing is written")
    args = ap.parse_args()
    files = split_diff(DIFF)
    plan = []
    for repo, (live, base_and_new) in sorted(HOSTS[args.host].items()):
        base_md5, new_md5 = base_and_new.split(":")
        real = args.root + live
        if repo not in files:
            sys.exit("the diff does not carry %s" % repo)
        data = io.open(real, "rb").read()
        live_md5 = md5(data)
        if live_md5 == new_md5:
            print("%s: md5 %s = the installed version" % (real, live_md5))
        elif live_md5 == base_md5:
            print("%s: md5 %s = origin/main at %s (no drift)" % (real, live_md5, BASE))
        else:
            print("%s: md5 %s DIFFERS from origin/main at %s (%s): the hunks are matched by context below; "
                  "a miss stops the install" % (real, live_md5, BASE, base_md5))
        text, state = patch_text(data.decode("utf-8"), files[repo], real)
        if state == "applied" and live_md5 == base_md5 and md5(text.encode("utf-8")) != new_md5:
            sys.exit("%s: patching %s gave md5 %s, not the expected %s - a bug in the script, nothing written"
                     % (real, BASE, md5(text.encode("utf-8")), new_md5))
        check(text, real)
        plan.append((real, text, state))
    if all(state == "done" for _real, _text, state in plan):
        for real, _text, _state in plan:
            print("%s: already installed" % real)
        print("already installed: nothing to do")
        return 0
    for real, text, state in plan:
        if state == "done":
            print("%s: already installed" % real)
        elif not args.apply:
            print("%s: would be patched" % real)
        else:
            shutil.copy2(real, real + ".bak-" + SLUG)
            tmp = real + ".tmp-" + SLUG
            io.open(tmp, "w", encoding="utf-8", newline="\n").write(text)
            shutil.copymode(real, tmp)
            os.replace(tmp, real)
            assert io.open(real, encoding="utf-8").read() == text
            print("%s: patched (backup %s.bak-%s)" % (real, real, SLUG))
    if args.apply:
        print(STEPS[args.host])
    else:
        print("report only: nothing was written. Run again with --apply to install.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
