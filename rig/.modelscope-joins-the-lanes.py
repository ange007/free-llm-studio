#!/usr/bin/env python3
"""ModelScope joins the lanes: the planner says why a provider is in no lane, and a probe answers for the id it asked.

rig-model-2026-10-05-a-provider-in-no-lane-is-never-silent. After the inherited tool calling was installed (6b2d83b, 6362253) four
ModelScope models were confirmed to call tools (`model-limits.json`: `tools: true`), and `model-plan --apply` still placed none of the 33.
Cause, read on 104: `providers.yaml` holds `provider_request_cap: modelscope: 1500  # via the panel 2026-10-01`. The planner reads that key
as the largest request, in TOKENS, the provider's tier accepts, and every lane asks for 6,000 to 128,000; the panel filled the box with the
registry's `limits.our_day`, which is REQUESTS a day (cohere 100 and sambanova 800 carry the same mark and the same value). Every
(model, lane) check failed on `over_request_cap`, which printed nothing.

  gateway (104)   /usr/local/bin/model-plan       + after the lanes: every enabled provider with models and no lane prints "[!!] <p> is
                                                    enabled and none of its N models is in any lane" and the commonest reasons, by lane checks
                  /etc/litellm/plan_limits.py      tools_of reads the EXACT model id (a probe of `Qwen/Qwen3.8-27B` had confirmed the
                                                    unprobed `Qwen-Ambassador/Qwen3.8-27B` through the last-part rule meant for 429 bodies)
                  /etc/litellm/providers.yaml      the `modelscope: 1500` line of provider_request_cap is removed (only that exact line;
                                                    cohere and sambanova are reported, not touched: they are the owner's to judge)
  devtools (109)  /usr/local/share/review-panel/pages/providers.html   the box is prefilled from `limits.request_cap`, not `our_day`
                  (run the devtools half of rig/.tools-inherited-and-confirmed.py first, or this hunk is matched by context alone)

The repo's registry now labels the field "tokens per request (tier limit)", allows 1000..1000000 and carries cloudflare's 6000 as
`limits.request_cap`; it reaches the gateway through the registry carry, not through this script.

Each file is patched by exact context from the unified diff below, taken against the repo at `BASE`. The gateway half holds
/run/model-plan.lock. Nothing is restarted here.

Usage:  python3 this.py [--host gateway|devtools] [--root DIR] [--apply | --rollback]
Idempotent: a second run says "already installed". Every file it changes keeps a .bak-modelscope-joins copy.
"""
import argparse
import ast
import fcntl
import hashlib
import io
import os
import re
import sys

SLUG = "modelscope-joins"
BASE = "11a27f3"
LOCK = "/run/model-plan.lock"
POLICY = "/etc/litellm/providers.yaml"
HOSTS = {
    "gateway": {
        "devtools-stacks/litellm/plan_limits.py": ("/etc/litellm/plan_limits.py", "da4b439bd4df0fab65d8c50d7cb81bf3:c7cd54d2dd9f1b5114933e1d5d87341c"),
        "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan", "a7157edf35c8b8bfe7c2c95b49acbe3e:d3b1643348bbcc6983193f5c714e7fab"),
    },
    "devtools": {
        "devtools-stacks/review-panel/pages/providers.html": (
            "/usr/local/share/review-panel/pages/providers.html", "b59b70a631b2c869102de9a0d1bd87e3:abca3fe36363e9fdd2ce98b4ca3a8389"),
    },
}
# The one line of the policy this removes: the panel's prefill of a requests-a-day figure into a tokens-a-request cap.
CAP_LINE = re.compile(r"^(provider_request_cap:\n(?:  .*\n|\n)*?)  modelscope: 1500[ \t]+# via the panel [0-9-]+\n", re.M)

STEPS = {"gateway": """
Installed on the gateway. Next, as root on the gateway (104):

  1. model-plan --apply                                # the preview: the [!!] lines name any other provider that is in no lane
                                                       # (cohere: provider_request_cap 100, sambanova: 800 - the same panel prefill);
                                                       # ModelScope's confirmed models are in code, review, reasoning, plan, strong
  2. model-plan --apply --write                        # installs the lanes and reloads litellm
  3. provider-state
  To free cohere / sambanova the same way: delete their `provider_request_cap` lines in providers.yaml (or set the tier's real token limit).
  Rollback:  python3 this.py --host gateway --rollback --apply   (then model-plan --apply --write)
""", "devtools": """
Installed on the devtools host: the panel's "tokens per request" box is no longer prefilled with a requests-a-day figure.
  Rollback:  python3 this.py --host devtools --rollback --apply
"""}

DIFF = r'''
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 41e2034..eb47d5e 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -2543,6 +2543,51 @@ def eligible(item, tier, pol, tier_name=""):
 
 
 
+def why_not_in_lane(item, tier, pol, tier_name):
+    """One sentence for why `item` is not a candidate of lane `tier_name`: the first condition of `eligible` it fails, in words, or
+    the fact that it is a candidate that the chain did not take. For the report of a provider that is in no lane at all."""
+    row = dict(item)
+    reason = denied(row, tier_name, pol)
+    if reason:
+        return reason
+    if row.get("provider") in set((tier or {}).get("exclude_providers") or ()):
+        return "the lane excludes this provider by policy"
+    absent = missing_key_for_provider(row.get("provider"))
+    if absent:
+        return "the key it reads, %s, is not in the environment" % absent
+    if row.get("tool_call") is False and tier_name not in TOOLS_OPTIONAL_TIERS:
+        return "it cannot call tools"
+    if row.get("tools_inherited_from") and not row.get("_tools_confirmed") and tier_name not in TOOLS_OPTIONAL_TIERS:
+        return "tool calling is only inherited from %s, not yet confirmed here" % row["tools_inherited_from"]
+    need = request_tokens_for(tier, pol)
+    if row.get("context") and row["context"] < need:
+        return "its context is under the lane's %d tokens" % need
+    if over_request_cap(row, tier, pol):
+        return "the provider's request cap is under the lane's %d tokens (provider_request_cap / model_request_cap in the policy)" % need
+    if not eligible(dict(row), tier, pol, tier_name):
+        return row.get("denied_reason") or "it fails the lane's rating, capacity or modality conditions"
+    return "a candidate, but the chain took others"
+
+
+def absent_providers(names, rows, plan, tiers, pol):
+    """`[(provider, models, [(reason, lane checks)])]` for each provider of `names` that has models in `rows` and none in any lane of
+    `plan` ({lane: [row]}): why each of its models is out of each lane, the commonest reasons first. A provider that vanishes from the
+    plan used to say nothing - ModelScope's 33 models were all dropped by one 1500 that the panel had filled in (2026-10-05)."""
+    placed = {str(m.get("provider")) for picked in plan.values() for m in picked}
+    out = []
+    for provider in sorted(set(names)):
+        mine = [m for m in rows if str(m.get("provider")) == provider]
+        if not mine or provider in placed:
+            continue
+        counts = {}
+        for lane, tier in tiers:
+            for m in mine:
+                why = why_not_in_lane(m, tier, pol, lane)
+                counts[why] = counts.get(why, 0) + 1
+        out.append((provider, len(mine), sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))))
+    return out
+
+
 def clears_strict_floor(item, tier, pol, tier_name=""):
     """Does this model clear the tier's floor WITHOUT the free-model relief?
 
@@ -5511,6 +5556,13 @@ def main():
             print("   [!!] %s" % lc_note)
         print()
     # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
+    # An enabled provider whose models are in no lane is never silent: the commonest reasons, with the number of lane checks each decided.
+    if not args.tier:
+        for provider, count, reasons in absent_providers(enabled, models + lc_models + lead_pool + hope_pool, plan,
+                                                         list(ordered_tiers), pol):
+            print("  [!!] %s is enabled and none of its %d models is in any lane. Why, by lane checks:" % (provider, count))
+            for why, n in reasons[:4]:
+                print("       %5d  %s" % (n, why))
     if args.write:                                # rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment
         for lane, row in sorted(WIDEN_NOTES.items()):
             if row["short"]:
diff --git a/devtools-stacks/litellm/plan_limits.py b/devtools-stacks/litellm/plan_limits.py
index d9646c5..bfa8237 100644
--- a/devtools-stacks/litellm/plan_limits.py
+++ b/devtools-stacks/litellm/plan_limits.py
@@ -138,8 +138,9 @@ def tools_verdict(store, key, model, ok, now, provider=None):
 
 
 def tools_of(store, key, model, now):
-    """True / False when a probe showed it less than RECHECK ago, else None (never asked, or asked too long ago)."""
-    row = _find(store, key, model)
+    """True / False when a probe showed it less than RECHECK ago, else None (never asked, or asked too long ago). The EXACT model id:
+    a probe answers for the id it asked, and `vendor-a/x` is not `vendor-b/x` (the last-part rule of `row_for` is for 429 bodies)."""
+    row = (store.get("models") or {}).get("%s|%s" % (key, model))
     if row is None or row.get("tools") is None or now - float(row.get("tools_at") or 0) >= RECHECK:
         return None
     return bool(row["tools"])
diff --git a/devtools-stacks/review-panel/pages/providers.html b/devtools-stacks/review-panel/pages/providers.html
index 82e4942..c06f9d5 100644
--- a/devtools-stacks/review-panel/pages/providers.html
+++ b/devtools-stacks/review-panel/pages/providers.html
@@ -566,7 +566,7 @@ const capField = (key, row) => {
   const limits = row.limits || {};
   const theirs = key === "provider_rpm" ? limits.rpm
                : key === "provider_tpm" ? limits.tpm
-               : key === "provider_request_cap" ? limits.our_day
+               : key === "provider_request_cap" ? limits.request_cap
                : key === "capacity" ? limits.day
                : key === "usd_day" ? limits.usd_day : undefined;
   const has = theirs !== undefined && theirs !== null && theirs !== "";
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


def write(real, text, mode):
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="\n").write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, real)
    assert io.open(real, encoding="utf-8").read() == text


def hold_the_lock(root):
    path = root + LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = io.open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("%s is held: model-plan is running. Nothing was written; run again when it has finished." % path)
    return handle


def policy_plan(root):
    """(path, new text or None, state) for the policy line: "applied" when the line is there, "done" when it is not."""
    real = root + POLICY
    text = io.open(real, encoding="utf-8").read()
    found = CAP_LINE.search(text)
    if not found:
        return real, None, "done"
    new = text[:found.start()] + found.group(1) + text[found.end():]
    try:
        import yaml
        yaml.safe_load(new)
    except ImportError:
        pass
    assert "  modelscope: 1500" not in new
    return real, new, "applied"


def rollback(host, root, apply):
    done = 0
    targets = [root + live for live, _m in HOSTS[host].values()] + ([root + POLICY] if host == "gateway" else [])
    for real in sorted(targets):
        backup = real + ".bak-" + SLUG
        if os.path.exists(backup):
            print("%s: %s from %s" % (real, "restored" if apply else "would be restored", backup))
            if apply:
                os.replace(backup, real)
            done += 1
        else:
            print("%s: no backup %s - nothing to restore" % (real, backup))
    print("rolled back" if apply and done else ("nothing to roll back" if not done else "report only: add --apply to roll back"))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", choices=sorted(HOSTS), default="gateway")
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write; without it nothing is written")
    ap.add_argument("--rollback", action="store_true", help="put the backups back (with --apply)")
    args = ap.parse_args()
    lock = hold_the_lock(args.root) if args.host == "gateway" and args.apply else None
    if args.rollback:
        return rollback(args.host, args.root, args.apply)
    files = split_diff(DIFF)
    plan = []
    for repo, (live, md5s) in sorted(HOSTS[args.host].items()):
        base_md5, new_md5 = md5s.split(":")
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
        plan.append((real, text, state, os.stat(real).st_mode & 0o7777))
    if args.host == "gateway":
        real, text, state = policy_plan(args.root)
        print("%s: %s" % (real, "the modelscope cap line is there" if state == "applied" else "no modelscope cap line"))
        if state == "applied":
            plan.append((real, text, state, os.stat(real).st_mode & 0o7777))
        else:
            plan.append((real, None, "done", 0))
    if all(state == "done" for _real, _text, state, _mode in plan):
        for real, _text, _state, _mode in plan:
            print("%s: already installed" % real)
        print("already installed: nothing to do")
        return 0
    for real, text, state, mode in plan:
        if state == "done":
            print("%s: already installed" % real)
        elif not args.apply:
            print("%s: would be patched" % real)
        else:
            backup = real + ".bak-" + SLUG
            if not os.path.exists(backup):
                io.open(backup, "wb").write(io.open(real, "rb").read())
                os.chmod(backup, mode)
            write(real, text, mode)
            print("%s: patched (backup %s)" % (real, backup))
    if args.apply:
        print(STEPS[args.host])
    else:
        print("report only: nothing was written. Run again with --apply to install.")
    del lock
    return 0


if __name__ == "__main__":
    sys.exit(main())
