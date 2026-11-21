#!/usr/bin/env python3
"""quota_gate holds a model that answered 429 (LXC 104): rig-model-2026-10-04-gateway-quota-gate-holds-a-throttled-pool-if-429s-return.

Patches only /etc/litellm/quota_gate.py (the hold, in the existing callback: no new callback, no new wrap, `lane_wait` is
not touched) and /usr/local/bin/llm-stats (`--stall` counts the hold lines). Both are unified diffs against origin/main at
BASE, applied by exact context; a miss exits non-zero with nothing written. Each live md5 is printed against BASE's.

Writes only with `--apply`, under the planner's /run/model-plan.lock (the planner ends with a gateway reload; a restart
between this script's writes would load a half-written module). Idempotent ("already installed"); the FIRST
`.bak-quota-gate-hold` of each file is kept; Python is syntax-checked before anything is written. Nothing is restarted
here: the steps are printed at the end.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys
import time

SLUG = "quota-gate-hold"
BASE = "59bd11e"
L = "devtools-stacks/litellm/"
PATCHED = {L + "quota_gate.py": "/etc/litellm/quota_gate.py", L + "llm-stats": "/usr/local/bin/llm-stats"}
# md5 of each file at BASE (origin/main), measured equal to the live files on 2026-10-04 before this change.
BASE_MD5 = {L + "quota_gate.py": "fe93b31d345add4335d5c7fffdbc1eec", L + "llm-stats": "0996a9780d314a4e519ad80806f1d5d1"}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("QUOTA_GATE_HOLD_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted yet. As root on the gateway:
  1. litellm-reload --why "quota_gate holds a throttled model"      # waits for the drain, at most about 64 s
  2. journalctl -u litellm --since "-3min" --no-pager | grep -E "quota_gate|lane_wait: loaded|Traceback|ERROR" | tail
       want: no traceback; the proxy is up
  3. curl -s -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:4000/health/liveliness      # 200
  4. watch:  journalctl -u litellm -f --no-pager | grep -E "quota_gate: hold|lane_wait:"
             llm-stats --stall 2        # columns holds / released; the 429 share per hour; section 2: glm-5.3 under 20%
     A healthy first hour: a few `quota_gate: hold NVIDIA_NIM_API_KEY z-ai/glm-5.3 for 60 s`, then `hold released`, the
     caller-visible 429 share under 5%, glm-5.3's attempts down from 48 per 2 h to about one per hold.
Rollback:  python3 this.py --rollback --apply   then the same litellm-reload.
"""
ROLLBACK_STEPS = """
Rolled back. Next, as root on the gateway:  litellm-reload --why "rollback quota_gate hold"
"""

DIFF = r'''
diff --git a/devtools-stacks/litellm/llm-stats b/devtools-stacks/litellm/llm-stats
index 602ffad..42f7024 100644
--- a/devtools-stacks/litellm/llm-stats
+++ b/devtools-stacks/litellm/llm-stats
@@ -31,13 +31,17 @@ for line in sys.stdin:
     elif "lane_wait: gave up" in line:
         row(key)["gave"] += 1
+    elif "quota_gate: hold released" in line:
+        row(key)["released"] += 1
+    elif "quota_gate: hold " in line:
+        row(key)["hold"] += 1
     elif "router.py:6538" in line and "No deployments available" in line:
         row(key)["level"] += 1
 print("-- 1+3. caller-visible 429 per hour (access log) and lane_wait --")
-print("%-14s %8s %6s %7s %8s %9s %s" % ("hour", "posts", "429", "share", "waited", "gave up", "router 6538 (per fallback level)"))
+print("%-14s %8s %6s %7s %8s %9s %6s %9s %s" % ("hour", "posts", "429", "share", "waited", "gave up", "holds", "released", "router 6538 (per fallback level)"))
 if not hours:
     print("   no lines")
 for key, c in hours.items():
     share = ("%.1f%%" % (100.0 * c["429"] / c["all"])) if c["all"] else "no lines"
-    print("%-14s %8d %6d %7s %8d %9d %d" % (key, c["all"], c["429"], share, c["waited"], c["gave"], c["level"]))
+    print("%-14s %8d %6d %7s %8d %9d %6d %9d %d" % (key, c["all"], c["429"], share, c["waited"], c["gave"], c["hold"], c["released"], c["level"]))
 total, bad = sum(c["all"] for c in hours.values()), sum(c["429"] for c in hours.values())
 print("window: %d completions, %d answered 429 (%s)" % (total, bad, ("%.1f%%" % (100.0 * bad / total)) if total else "no lines"))
diff --git a/devtools-stacks/litellm/quota_gate.py b/devtools-stacks/litellm/quota_gate.py
index c273933..ad717dc 100644
--- a/devtools-stacks/litellm/quota_gate.py
+++ b/devtools-stacks/litellm/quota_gate.py
@@ -30,4 +30,11 @@ A provider is spent when, and only until its own reset:
     00:00 UTC. Held in memory only - a restart forgets it, which fails open.

+  * a MODEL of a provider that throttles per model (`HOLD_PROVIDERS`, NIM: measured 2026-10-04, `glm-5.3` failed 43 of 48
+    attempts with 429 while the other models on the same key failed none), held after a 429 from it: out of every lane for
+    60 s, doubling to 15 min while the 429s continue, forgotten at the first success. The pool is (key env var NAME,
+    upstream model), never the provider. In memory only - a restart forgets it, which fails open. `lane_wait` reads it
+    through `spent_now` / `provider_of` / `keep` like any other spent provider, so a lane whose every link is held waits
+    for the earliest hold end. One journal line per hold change (`quota_gate: hold ...`, counted by `llm-stats --stall`).
+
 Fails open. A file that is missing, unreadable or not what it should be gives no verdict, and a hook that
 raises returns the list it was given: the gate may only ever remove a deployment on positive evidence.
@@ -42,5 +49,7 @@ import json
 import os
 import re
+import sys
 import time
+import types

 try:
@@ -65,4 +74,15 @@ HTTP_402_RE = re.compile(r"\b402\b")
 READ_EVERY = float(os.environ.get("QUOTA_GATE_READ_EVERY", "20"))   # seconds the answer is reused

+# Providers that throttle per MODEL, not per key (a 429 on one model says nothing about its neighbours): a model is held
+# after a 429 from it, HOLD_FIRST seconds, doubling on every further 429 up to HOLD_MAX.
+HOLD_PROVIDERS = ("nvidia_nim",)
+HOLD_FIRST = 60.0
+HOLD_MAX = 900.0
+# litellm loads a callback by file path WITHOUT registering the module, so the gateway has two copies of this file (the
+# callback's, and the one `lane_wait` imports): the holds live in a module both find in sys.modules.
+HOLDS = sys.modules.setdefault("rig_quota_holds", types.ModuleType("rig_quota_holds")).__dict__.setdefault("rows", {})
+HOLD_TAG = "hold "                     # the key of a hold in `spent_now`'s answer starts with this
+_KEY_NAMES = {}                        # key value -> env var name (the value is only a dict key, never printed)
+
 # LiteLLM prefix of a deployment -> the provider name this file uses (the basket names the policy pauses).
 PREFIX_OF = {"nim": "nvidia_nim", "google": "gemini", "openrouter-free": "openrouter",
@@ -246,4 +266,58 @@ def _copilot_spent(now, policy_path):


+def _key_name(value):
+    """The NAME of the env var holding `value` (a deployment's api_key is resolved when the router loads, so the name is
+    recovered from the environment), else a short fingerprint. Never the value."""
+    value = str(value or "")
+    if not value:
+        return "-"
+    if value not in _KEY_NAMES:
+        names = sorted(name for name, held in os.environ.items() if held == value and "KEY" in name.upper())
+        _KEY_NAMES[value] = names[0] if names else "key:%08x" % (hash(value) & 0xffffffff)
+    return _KEY_NAMES[value]
+
+
+def pool_of(provider, model, api_key):
+    """`(key env name, upstream model)` of a call to a per-model-throttled provider, else None."""
+    if provider not in HOLD_PROVIDERS:
+        return None
+    model = str(model or "")
+    for prefix in (provider + "/", "nim/"):
+        if model.startswith(prefix):
+            model = model[len(prefix):]
+    return (_key_name(api_key), model) if model else None
+
+
+def hold_label(pool):
+    return "%s%s %s" % (HOLD_TAG, pool[0], pool[1])
+
+
+def hold_on_429(pool, now):
+    """Hold `pool` after a 429 from it; `(step, until)` when the hold changed, None for a 429 that was already in flight
+    when the hold began. A 429 within one step after the hold ended is the model still failing: the step doubles; a later
+    one (or the first) starts again at HOLD_FIRST."""
+    row = HOLDS.get(pool)
+    if row and now < row[0]:
+        return None
+    step = HOLD_FIRST
+    if row and now - row[0] <= row[1]:
+        step = min(row[1] * 2, HOLD_MAX)
+    HOLDS[pool] = (now + step, step)
+    return step, now + step
+
+
+def hold_released(pool):
+    """Forget `pool` after a success; True when it was held (or had a step to forget)."""
+    return HOLDS.pop(pool, None) is not None
+
+
+def holds_now(now):
+    """{label: (until, why, False)} for every hold still running; one a whole step past its end is dropped."""
+    for pool in [p for p, row in HOLDS.items() if row[0] + row[1] <= now]:
+        del HOLDS[pool]
+    return {hold_label(p): (row[0], "%s answered 429, held %d s" % (p[1], row[1]), False)
+            for p, row in list(HOLDS.items()) if now < row[0]}
+
+
 def spent_now(now=None, openrouter=None, cloudflare=None, policy=None, pstate=None, state=None):
     """{provider: (until epoch, why, free_only)} for every provider known to be out until its reset.
@@ -287,4 +361,5 @@ def spent_now(now=None, openrouter=None, cloudflare=None, policy=None, pstate=No
         if provider not in out:
             out[provider] = (row["retry_at"], "HTTP 402, an allowance spent (%s)" % row["source"], False)
+    out.update(holds_now(now))
     return out

@@ -312,5 +387,6 @@ def provider_spent(basket, model="", spent=None, now=None):

 def provider_of(deployment):
-    """(provider, is_free_route) of one router deployment, from its LiteLLM params."""
+    """(provider, is_free_route) of one router deployment, from its LiteLLM params. A deployment whose model is held
+    answers with the hold's key from `spent_now`, so `keep` drops it and `lane_wait` reads when it returns."""
     params = (deployment or {}).get("litellm_params") or {}
     model = str(params.get("model") or "")
@@ -321,4 +397,8 @@ def provider_of(deployment):
     else:
         provider = PREFIX_OF.get(head, head)
+    if HOLDS:
+        pool = pool_of(provider, model, params.get("api_key"))
+        if pool in HOLDS and time.time() < HOLDS[pool][0]:
+            return hold_label(pool), False
     free = model.endswith(":free") or model.rsplit("/", 1)[-1] == "free"
     return provider, free
@@ -354,7 +434,39 @@ class QuotaGate(CustomLogger):
                 self._learned[found[0]] = (found[1], "a 429 said the day's band is spent", True)
                 self._read_at = 0.0                          # the next request re-reads and says so once
+            self._hold_from(kwargs, params, failed=True)
         except Exception:                                   # noqa: BLE001 - learning is a bonus
             pass

+    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
+        try:
+            self._hold_from(kwargs or {}, (kwargs or {}).get("litellm_params") or {}, failed=False)
+        except Exception:                                   # noqa: BLE001
+            pass
+
+    def _hold_from(self, kwargs, params, failed):
+        """A 429 from a per-model-throttled model holds it (growing); any success from it ends the hold."""
+        model = str(kwargs.get("model") or params.get("model") or "")
+        provider = str(params.get("custom_llm_provider") or kwargs.get("custom_llm_provider") or "")
+        if not provider:
+            head = model.split("/", 1)[0]
+            provider = PREFIX_OF.get(head, head)
+        pool = pool_of(provider, model, kwargs.get("api_key") or params.get("api_key"))
+        if pool is None:
+            return
+        if not failed:
+            if hold_released(pool):
+                self._read_at = 0.0
+                print("quota_gate: hold released %s %s after a success" % pool)
+            return
+        error = kwargs.get("exception")
+        if not (getattr(error, "status_code", None) == 429 or type(error).__name__ == "RateLimitError"
+                or str(error).startswith("litellm.RateLimitError")):
+            return
+        changed = hold_on_429(pool, time.time())
+        if changed:
+            self._read_at = 0.0
+            print("quota_gate: hold %s %s for %d s until %s (429)"
+                  % (pool[0], pool[1], changed[0], time.strftime("%H:%M:%S UTC", time.gmtime(changed[1]))))
+
     def _verdict(self):
         now = time.time()
@@ -370,4 +482,6 @@ class QuotaGate(CustomLogger):
                 self._spent.setdefault(provider, row)
             for provider, (until, why, _free) in self._spent.items():
+                if provider.startswith(HOLD_TAG):            # a hold has its own journal line, when it changes
+                    continue
                 if not self._said.get(provider):
                     self._said[provider] = True
'''


def split_diff(text):
    """{repo path: [hunk, ...]} where a hunk is [(op, line), ...], from a `git diff`."""
    files, hunks, hunk = {}, None, None
    for line in text.strip("\n").split("\n"):
        if line.startswith("diff --git "):
            hunks, hunk = [], None
            files[line.split(" b/", 1)[1].strip()] = hunks
        elif hunks is None:
            continue
        elif line.startswith("@@"):
            hunk = []
            hunks.append(hunk)
        elif hunk is not None and line == "":
            hunk.append((" ", ""))                      # a blank context line (editors strip its single space)
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def sides(hunk):
    return [t for op, t in hunk if op in " -"], [t for op, t in hunk if op in " +"]


def patch_text(src, hunks, path):
    """(new text, state): "done" when every hunk is already in, else "applied". Exits on a miss."""
    lines = src.split("\n")
    todo, done = [], 0
    for hunk in hunks:
        old, new = sides(hunk)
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


def md5_of(path):
    return hashlib.md5(io.open(path, "rb").read()).hexdigest()


def read(path):
    return io.open(path, encoding="utf-8", newline="").read()


def write(real, text):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there."""
    backup = real + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(real, backup)
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    shutil.copymode(real, tmp)
    os.replace(tmp, real)


def hold_the_plan_lock(root):
    """The planner's own lock, held until this process ends: a model-plan run ends with a gateway reload, and a reload
    between two writes of this script would start a half-installed gateway. Exits with nothing written after LOCK_WAIT."""
    import fcntl
    path = root + PLAN_LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = io.open(path, "w")
    waited = 0.0
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if waited >= LOCK_WAIT:
                sys.exit("%s is held by a running model-plan (it takes up to 25 minutes): nothing was written; try again" % path)
            if not waited:
                print("waiting for %s (a model-plan run holds it) ..." % path)
            time.sleep(1.0)
            waited += 1.0


def rollback(root, apply):
    for real in sorted(root + live for live in PATCHED.values()):
        backup = real + ".bak-" + SLUG
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
    if not apply:
        print("\n(nothing was changed: add --apply)")
        return
    for live in sorted(PATCHED.values()):
        real = root + live
        if os.path.exists(real + ".bak-" + SLUG):
            shutil.copy2(real + ".bak-" + SLUG, real)
    print(ROLLBACK_STEPS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    root = args.root
    lock = hold_the_plan_lock(root) if args.apply else None          # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    files = split_diff(DIFF)
    plan = []
    for repo, live in sorted(PATCHED.items()):
        real = root + live
        if not os.path.exists(real):
            sys.exit("%s does not exist - this is not the gateway this change was written for" % real)
        have = md5_of(real)
        print("%s: md5 %s %s" % (real, have, "= origin/main at %s" % BASE if have == BASE_MD5[repo]
                                 else "differs from origin/main at %s (the hunks are matched by context below; "
                                      "a miss stops the install)" % BASE))
        text, state = patch_text(read(real), files[repo], real)
        plan.append((real, text, state))
    for real, text, state in plan:
        if state != "done" and real.endswith(".py"):
            ast.parse(text)
    for real, text, state in plan:
        if state == "done":
            print("%s: already installed" % real)
        elif not args.apply:
            print("%s: would be patched" % real)
        else:
            write(real, text)
            print("%s: patched (first backup %s.bak-%s)" % (real, real, SLUG))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")


if __name__ == "__main__":
    main()
